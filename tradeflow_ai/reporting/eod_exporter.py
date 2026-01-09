from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from tradeflow_ai.execution.event_bus import BusEvent
from tradeflow_ai.reporting.trade_ledger import TradeLedger, TradeRow


def _safe_float(x, default=0.0) -> float:
    try:
        return float(x)
    except Exception:
        return float(default)


def _ts(x) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, datetime):
        return x.isoformat()
    return str(x)


def build_trades_from_events(
    events: List[BusEvent],
    risk_per_trade_inr: float,
    strategy_name: str,
) -> List[TradeRow]:
    """
    Convert entered/exited events into TradeRow(s).
    Assumes 1 position at a time per symbol (your engine design).
    """
    # group events by symbol, keep ordering
    by_symbol: Dict[str, List[BusEvent]] = {}
    for ev in events:
        if ev.symbol in ("SYSTEM", None):
            continue
        by_symbol.setdefault(ev.symbol, []).append(ev)

    trades: List[TradeRow] = []

    for symbol, evs in by_symbol.items():
        current_entry: Optional[BusEvent] = None

        for ev in evs:
            if ev.type == "entered":
                current_entry = ev

            elif ev.type == "exited" and current_entry is not None:
                en = current_entry
                ex = ev

                enp = en.payload
                exp = ex.payload

                entry_price = _safe_float(enp.get("entry_price"))
                exit_price = _safe_float(exp.get("exit_price"))
                qty = int(enp.get("qty") or enp.get("quantity") or 0)  # depends on your payload
                side = str(enp.get("side", "")).lower()

                sl = enp.get("sl")
                tp = enp.get("tp")
                trail = enp.get("trail")

                gross = _safe_float(exp.get("realized_pnl"))
                fees = 0.0
                slippage = 0.0
                net = gross - fees - slippage
                r_mult = (net / risk_per_trade_inr) if risk_per_trade_inr else None

                trades.append(
                    TradeRow(
                        date=str(datetime.fromisoformat(_ts(en.ts)).date()) if "T" in _ts(en.ts) else str(en.ts)[:10],
                        symbol=symbol,
                        strategy=strategy_name,
                        side=side,
                        entry_time=_ts(en.ts),
                        entry_price=entry_price,
                        qty=qty,
                        exit_time=_ts(ex.ts),
                        exit_price=exit_price,
                        exit_reason=str(exp.get("reason", "")),
                        stop_loss=_safe_float(sl) if sl is not None else None,
                        take_profit=_safe_float(tp) if tp is not None else None,
                        trailing_stop=_safe_float(trail) if trail is not None else None,
                        gross_pnl=gross,
                        fees=fees,
                        slippage=slippage,
                        net_pnl=net,
                        risk_inr=float(risk_per_trade_inr),
                        r_multiple=r_mult,
                    )
                )

                current_entry = None  # reset

    return trades


class EODExporter:
    def __init__(self, out_dir: str = "reports"):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def export(
        self,
        *,
        events: List[BusEvent],
        run_meta: Dict[str, Any],
        risk_per_trade_inr: float,
        strategy_name: str,
        filename_prefix: str,
    ) -> Dict[str, str]:
        """
        Writes xlsx/csv/json. Returns paths.
        """
        trades = build_trades_from_events(
            events=events,
            risk_per_trade_inr=risk_per_trade_inr,
            strategy_name=strategy_name,
        )

        day = run_meta.get("market_day") or datetime.now().date().isoformat()

        # 1) Excel using existing ledger
        ledger = TradeLedger(out_dir=str(self.out_dir))
        xlsx_path = ledger.write_excel(
            trades=trades,
            run_meta=run_meta,
            filename=f"{filename_prefix}_{day}.xlsx",
        )

        # 2) CSV
        csv_path = str(self.out_dir / f"{filename_prefix}_{day}.csv")
        df = pd.DataFrame([asdict(t) for t in trades]) if trades else pd.DataFrame()
        df.to_csv(csv_path, index=False)

        # 3) JSON
        json_path = str(self.out_dir / f"{filename_prefix}_{day}.json")
        payload = {
            "run_meta": run_meta,
            "trades": [asdict(t) for t in trades],
            "events_count": len(events),
        }
        Path(json_path).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

        return {"xlsx": xlsx_path, "csv": csv_path, "json": json_path}
