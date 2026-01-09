from __future__ import annotations

import time as time_mod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, time
from typing import Dict, Any, Optional, List

from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter
from tradeflow_ai.brokers.zerodha.instruments import get_nearest_nifty_future

from tradeflow_ai.strategies.base import Candle, Instrument, InstrumentType
from tradeflow_ai.execution.paper_broker import PaperBroker
from tradeflow_ai.execution.position_manager import PositionManager, ExitConfig
from tradeflow_ai.execution.paper_engine import PaperTradingEngine, PaperEngineConfig
from tradeflow_ai.execution.event_bus import EventBus, BusEvent
from tradeflow_ai.live.shared_state import SharedState, SymbolState
from tradeflow_ai.live.strategy_registry import get_strategy
from tradeflow_ai.reporting.eod_exporter import EODExporter

# ✅ NEW: runtime writer for Streamlit
from tradeflow_ai.live.runtime_writer import RuntimeWriter


IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class LiveSymbolConfig:
    key: str
    ltp_symbol: str
    underlying: str


@dataclass
class LiveRunnerConfig:
    poll_seconds: float = 2.0
    stale_seconds: int = 30
    ltp_retries: int = 3

    risk_per_trade_inr: float = 10000.0

    stop_loss_pct: float = 0.002
    take_profit_pct: float = 0.0035
    trailing_stop_pct: float = 0.0015

    strategy_key: str = "ORB"
    strategy_cfg: Dict[str, Any] = None


def now_ist() -> datetime:
    return datetime.now(IST)


def _market_closed(ts: datetime) -> bool:
    return ts.time() > time(15, 30)


def _market_opened(ts: datetime) -> bool:
    return ts.time() >= time(9, 15)


def _build_opening_range(
    adapter: ZerodhaKiteAdapter,
    instrument_token: int,
    market_day,
    opening_range_minutes: int,
    retries: int = 3,
) -> List[Dict[str, Any]]:
    """
    Fetch OR candles with retries (DO NOT pass retries into adapter.historical_candles unless it supports it).
    """
    or_from = datetime.combine(market_day, time(9, 15), tzinfo=IST)
    or_to = or_from + timedelta(minutes=opening_range_minutes)

    for i in range(max(1, retries)):
        try:
            return adapter.historical_candles(
                instrument_token=instrument_token,
                from_dt=or_from,
                to_dt=or_to,
                interval="minute",
            )
        except Exception:
            time_mod.sleep(1.0 + i)

    return []


def _find_nearest_future(adapter: ZerodhaKiteAdapter, underlying: str) -> Dict[str, Any]:
    if underlying.upper() == "NIFTY":
        return get_nearest_nifty_future(adapter)

    inst = adapter.kite.instruments("NFO")
    futures = [x for x in inst if x.get("name", "").upper() == "BANKNIFTY" and x.get("instrument_type") == "FUT"]

    if not futures:
        raise RuntimeError("Could not find BANKNIFTY futures in NFO instruments.")

    futures.sort(key=lambda r: r.get("expiry"))
    f = futures[0]
    return {
        "instrument_token": int(f["instrument_token"]),
        "tradingsymbol": f["tradingsymbol"],
        "lot_size": int(f.get("lot_size") or f.get("lot") or 1),
        "expiry": str(f["expiry"]),
    }


class MultiIndexLiveRunner:
    """
    Runs multiple PaperTradingEngine instances in one process:
    - One Zerodha adapter
    - One event bus
    - One shared state
    - Live runtime writer for Streamlit (runtime/state.json + runtime/events.jsonl)
    - Auto EOD export (Excel/CSV/JSON)
    """

    def __init__(self, cfg: LiveRunnerConfig, symbols: List[LiveSymbolConfig]):
        self.cfg = cfg
        self.symbols_cfg = symbols

        self.settings = Settings()
        self.adapter = ZerodhaKiteAdapter(self.settings)

        self.bus = EventBus()
        self.state = SharedState()

        self.exporter = EODExporter(out_dir="reports")
        self.writer = RuntimeWriter(runtime_dir="runtime")   # ✅ NEW

        self.engines: Dict[str, PaperTradingEngine] = {}
        self._last_price: Dict[str, float] = {}
        self._last_ok_ts: Dict[str, datetime] = {}
        self._fail_count: int = 0

        self._events: List[BusEvent] = []

    def _publish(self, ev: BusEvent) -> None:
        """Publish + store + write to runtime events file."""
        self._events.append(ev)
        self.bus.publish(ev)
        self.writer.append_event(ev)  # ✅ NEW: runtime/events.jsonl

    def initialize(self) -> None:
        ts = now_ist()
        self.state.set_meta(started_at=ts.isoformat(), market_day=str(ts.date()), status="INIT")

        strategy_cfg = self.cfg.strategy_cfg or {}
        opening_range_minutes = int(strategy_cfg.get("opening_range_minutes", 15))
        breakout_buffer_pct = float(strategy_cfg.get("breakout_buffer_pct", 0.0005))

        for sc in self.symbols_cfg:
            fut = _find_nearest_future(self.adapter, sc.underlying)

            instrument = Instrument(
                symbol=sc.key,
                instrument_type=InstrumentType.FUT,
                tradingsymbol=fut["tradingsymbol"],
                exchange="NFO",
                expiry=fut["expiry"],
            )

            strategy = get_strategy(self.cfg.strategy_key, strategy_cfg)

            engine = PaperTradingEngine(
                strategy=strategy,
                symbol=sc.key,
                instrument=instrument,
                broker=PaperBroker(),
                position_mgr=PositionManager(
                    ExitConfig(
                        stop_loss_pct=self.cfg.stop_loss_pct,
                        take_profit_pct=self.cfg.take_profit_pct,
                        trailing_stop_pct=self.cfg.trailing_stop_pct,
                    )
                ),
                cfg=PaperEngineConfig(
                    user_id=1,
                    quantity=int(fut["lot_size"]),
                    risk_per_trade_inr=self.cfg.risk_per_trade_inr,
                    lot_size=int(fut["lot_size"]),
                    stop_loss_pct_for_sizing=self.cfg.stop_loss_pct,
                ),
            )

            self.engines[sc.key] = engine

            market_day = now_ist().date()
            candles_raw = _build_opening_range(
                self.adapter,
                fut["instrument_token"],
                market_day,
                opening_range_minutes,
                retries=self.cfg.ltp_retries,
            )

            for row in candles_raw:
                c = Candle(
                    ts=row["date"].replace(tzinfo=IST),
                    open=row["open"],
                    high=row["high"],
                    low=row["low"],
                    close=row["close"],
                    volume=row.get("volume"),
                )
                engine.on_candle(c)

            or_high = max((r["high"] for r in candles_raw), default=None)
            or_low = min((r["low"] for r in candles_raw), default=None)
            long_level = (or_high * (1 + breakout_buffer_pct)) if or_high else None
            short_level = (or_low * (1 - breakout_buffer_pct)) if or_low else None

            self.state.upsert_symbol(sc.key, SymbolState(
                symbol=sc.key,
                ltp_symbol=sc.ltp_symbol,
                fut_tradingsymbol=fut["tradingsymbol"],
                lot_size=int(fut["lot_size"]),
                or_high=or_high,
                or_low=or_low,
                long_level=long_level,
                short_level=short_level,
                position={},
                stats={"trades": 0, "wins": 0, "losses": 0, "net_pnl": 0.0},
            ))

            self._publish(BusEvent(ts=now_ist(), type="info", symbol=sc.key, payload={
                "msg": "initialized",
                "future": fut,
                "or_candles": len(candles_raw),
            }))

        self.state.set_meta(status="READY")

        # ✅ NEW: write initial runtime state so Streamlit has something immediately
        self.writer.write_state(self.state.snapshot())

    def _poll_prices(self) -> Dict[str, float]:
        ltp_symbols = [sc.ltp_symbol for sc in self.symbols_cfg]
        out = self.adapter.kite.ltp(ltp_symbols)
        return {sc.key: float(out[sc.ltp_symbol]["last_price"]) for sc in self.symbols_cfg}

    def run_forever(self) -> None:
        self.initialize()
        self.state.set_meta(status="RUNNING")

        try:
            while True:
                ts = now_ist()
                self.state.set_meta(last_tick_at=ts.isoformat())

                if _market_closed(ts):
                    self.state.set_meta(status="CLOSED")
                    break

                if not _market_opened(ts):
                    self._publish(BusEvent(ts=ts, type="heartbeat", symbol="SYSTEM", payload={"ok": True, "note": "waiting_for_market_open"}))
                    self.writer.write_state(self.state.snapshot())  # ✅ NEW
                    time_mod.sleep(self.cfg.poll_seconds)
                    continue

                try:
                    prices = self._poll_prices()
                    self._fail_count = 0
                    for k, p in prices.items():
                        self._last_price[k] = p
                        self._last_ok_ts[k] = ts
                except Exception as e:
                    self._fail_count += 1
                    self._publish(BusEvent(ts=ts, type="error", symbol="SYSTEM", payload={
                        "msg": "ltp_poll_failed",
                        "error": str(e),
                        "fail_count": self._fail_count,
                    }))
                    self.writer.write_state(self.state.snapshot())  # ✅ NEW
                    time_mod.sleep(min(10.0, self.cfg.poll_seconds * (1 + self._fail_count)))
                    continue

                for sc in self.symbols_cfg:
                    sym = sc.key
                    price = self._last_price.get(sym)
                    if price is None:
                        continue

                    ok_ts = self._last_ok_ts.get(sym)
                    if ok_ts and (ts - ok_ts).total_seconds() > self.cfg.stale_seconds:
                        continue

                    candle = Candle(ts=ts, open=price, high=price, low=price, close=price, volume=None)

                    engine = self.engines[sym]
                    before_len = len(engine.events)
                    engine.on_candle(candle)

                    if engine.position is not None:
                        self.state.update_symbol_dict(sym, "position",
                            status="OPEN",
                            side=engine.position.side.value,
                            qty=engine.position.quantity,
                            entry_price=engine.position.entry_price,
                            sl=engine.position.stop_loss,
                            tp=engine.position.take_profit,
                            trail=engine.position.trailing_stop,
                            last_price=engine.position.last_price,
                            unrealized_pnl=engine.position.unrealized_pnl,
                        )
                    else:
                        self.state.update_symbol_dict(sym, "position", status="FLAT")

                    if len(engine.events) > before_len:
                        new_events = engine.events[before_len:]
                        for ev in new_events:
                            self._publish(BusEvent(ts=ev.ts, type=ev.type, symbol=sym, payload=ev.details))

                            if ev.type == "exited":
                                pnl = float(ev.details.get("realized_pnl", 0.0))
                                snap = self.state.snapshot()
                                st = snap["symbols"][sym]["stats"]
                                trades = int(st.get("trades", 0)) + 1
                                wins = int(st.get("wins", 0)) + (1 if pnl > 0 else 0)
                                losses = int(st.get("losses", 0)) + (1 if pnl <= 0 else 0)
                                net = float(st.get("net_pnl", 0.0)) + pnl
                                self.state.update_symbol_dict(sym, "stats", trades=trades, wins=wins, losses=losses, net_pnl=net)

                self._publish(BusEvent(ts=ts, type="heartbeat", symbol="SYSTEM", payload={"ok": True}))

                # ✅ NEW: write runtime snapshot every tick
                self.writer.write_state(self.state.snapshot())

                time_mod.sleep(self.cfg.poll_seconds)

        except KeyboardInterrupt:
            self.state.set_meta(status="STOPPED")
            self.writer.write_state(self.state.snapshot())  # ✅ NEW

        finally:
            # ✅ Always export EOD report
            try:
                snap = self.state.snapshot()
                meta = snap.get("meta", {})

                run_meta = {
                    "market_day": meta.get("market_day"),
                    "started_at": meta.get("started_at"),
                    "ended_at": now_ist().isoformat(),
                    "status": meta.get("status"),
                    "strategy": self.cfg.strategy_key,
                    "risk_per_trade_inr": self.cfg.risk_per_trade_inr,
                    "poll_seconds": self.cfg.poll_seconds,
                    "symbols": list(snap.get("symbols", {}).keys()),
                }

                paths = self.exporter.export(
                    events=self._events,
                    run_meta=run_meta,
                    risk_per_trade_inr=self.cfg.risk_per_trade_inr,
                    strategy_name=f"{self.cfg.strategy_key}_v1",
                    filename_prefix="live_paper",
                )

                print("\n✅ EOD Reports written:")
                print(" - XLSX:", paths["xlsx"])
                print(" - CSV :", paths["csv"])
                print(" - JSON:", paths["json"])
            except Exception as e:
                print("\n❌ EOD export failed:", e)

    def get_shared_state(self) -> SharedState:
        return self.state

    def get_event_bus(self) -> EventBus:
        return self.bus
