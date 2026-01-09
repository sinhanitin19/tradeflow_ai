from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter
from tradeflow_ai.brokers.zerodha.instruments import get_nearest_nifty_future

from tradeflow_ai.strategies.base import Candle, Instrument, InstrumentType
from tradeflow_ai.strategies.orb import ORBStrategy, ORBConfig

from tradeflow_ai.execution.paper_broker import PaperBroker
from tradeflow_ai.execution.position_manager import PositionManager, ExitConfig
from tradeflow_ai.execution.paper_engine import PaperTradingEngine, PaperEngineConfig

from tradeflow_ai.reporting.trade_ledger import TradeLedger, TradeRow

IST = timezone(timedelta(hours=5, minutes=30))


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=str, default=None, help="Trade date in YYYY-MM-DD (default: today IST)")
    p.add_argument("--symbol", type=str, default="NIFTY", choices=["NIFTY", "BANKNIFTY"])
    p.add_argument("--risk", type=float, default=10000.0, help="Risk per trade in INR")
    return p.parse_args()


def main():
    args = parse_args()

    # default: today IST
    if args.date:
        trade_date = datetime.fromisoformat(args.date).replace(tzinfo=IST)
    else:
        now = datetime.now(IST)
        trade_date = datetime(now.year, now.month, now.day, tzinfo=IST)

    settings = Settings()
    adapter = ZerodhaKiteAdapter(settings)

    # Instrument selection
    if args.symbol == "NIFTY":
        fut = get_nearest_nifty_future(adapter)
        ltp_symbol = "NSE:NIFTY 50"
        underlying = "NIFTY"
    else:
        # If you have a helper for banknifty, use it; else keep NIFTY for now and we’ll add it next.
        # For now, this keeps the script usable immediately.
        fut = get_nearest_nifty_future(adapter)  # TODO: replace with get_nearest_banknifty_future
        ltp_symbol = "NSE:NIFTY BANK"
        underlying = "BANKNIFTY"

    print("Using FUT:", fut)

    candles_raw = adapter.historical_candles(
        instrument_token=fut["instrument_token"],
        from_dt=trade_date.replace(hour=9, minute=15),
        to_dt=trade_date.replace(hour=15, minute=30),
        interval="minute",
    )

    candles = [
        Candle(
            ts=row["date"].replace(tzinfo=IST),
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row.get("volume"),
        )
        for row in candles_raw
    ]

    print(f"Loaded {len(candles)} candles for {trade_date.date()} ({args.symbol})")

    strategy = ORBStrategy(
        ORBConfig(
            opening_range_minutes=15,
            breakout_buffer_pct=0.0005,
            max_trades_per_day=1,
        )
    )

    instrument = Instrument(
        symbol=underlying,
        instrument_type=InstrumentType.FUT,
        tradingsymbol=fut["tradingsymbol"],
        exchange="NFO",
        expiry=fut["expiry"],
    )

    engine = PaperTradingEngine(
        strategy=strategy,
        symbol=underlying,
        instrument=instrument,
        broker=PaperBroker(),
        position_mgr=PositionManager(
            ExitConfig(
                stop_loss_pct=0.002,
                take_profit_pct=0.0035,
                trailing_stop_pct=0.0015,
            )
        ),
        cfg=PaperEngineConfig(
            user_id=1,
            quantity=int(fut["lot_size"]),      # fallback
            risk_per_trade_inr=float(args.risk),
            lot_size=int(fut["lot_size"]),
            stop_loss_pct_for_sizing=0.002,
        ),
    )

    for c in candles:
        engine.on_candle(c)

    print("\n===== EVENTS =====")
    for e in engine.events:
        print(e.ts, e.type, e.symbol, e.details)

    # Build report rows
    entered = [e for e in engine.events if e.type == "entered"]
    exited = [e for e in engine.events if e.type == "exited"]

    trades = []
    if entered and exited:
        en = entered[0]
        ex = exited[0]
        trades.append(
            TradeRow(
                date=str(en.ts.date()),
                symbol=underlying,
                strategy="ORB_v1",
                side=str(en.details.get("side")),
                entry_time=str(en.ts),
                entry_price=float(en.details["entry_price"]),
                qty=int(engine.cfg.quantity),
                exit_time=str(ex.ts),
                exit_price=float(ex.details["exit_price"]),
                exit_reason=str(ex.details.get("reason", "")),
                stop_loss=float(en.details["sl"]) if en.details.get("sl") is not None else None,
                take_profit=float(en.details["tp"]) if en.details.get("tp") is not None else None,
                trailing_stop=float(en.details["trail"]) if en.details.get("trail") is not None else None,
                gross_pnl=float(ex.details.get("realized_pnl", 0.0)),
                fees=0.0,
                slippage=0.0,
                net_pnl=float(ex.details.get("realized_pnl", 0.0)),
                risk_inr=float(args.risk),
                r_multiple=(float(ex.details.get("realized_pnl", 0.0)) / float(args.risk)) if float(args.risk) else None,
            )
        )

    ledger = TradeLedger(out_dir="reports")
    path = ledger.write_excel(
        trades=trades,
        run_meta={
            "date": str(trade_date.date()),
            "symbol": underlying,
            "instrument": fut["tradingsymbol"],
            "expiry": fut["expiry"],
            "lot_size": fut["lot_size"],
            "risk_per_trade_inr": float(args.risk),
        },
        filename=f"paper_trades_{underlying}_{trade_date.date()}_zerodha.xlsx",
    )
    print(f"\n✅ Excel report written: {path}")


if __name__ == "__main__":
    main()
