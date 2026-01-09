from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


@dataclass
class TradeRow:
    date: str
    symbol: str
    strategy: str
    side: str

    entry_time: str
    entry_price: float
    qty: int

    exit_time: str
    exit_price: float
    exit_reason: str

    stop_loss: Optional[float]
    take_profit: Optional[float]
    trailing_stop: Optional[float]

    gross_pnl: float
    fees: float
    slippage: float
    net_pnl: float

    risk_inr: float
    r_multiple: Optional[float]


class TradeLedger:
    def __init__(self, out_dir: str = "reports"):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def write_excel(self, *, trades: List[TradeRow], run_meta: Dict[str, Any], filename: str) -> Path:
        out_path = self.out_dir / filename

        df_trades = pd.DataFrame([t.__dict__ for t in trades]) if trades else pd.DataFrame()
        df_meta = pd.DataFrame([{"key": k, "value": str(v)} for k, v in run_meta.items()])

        # Daily summary
        if not df_trades.empty:
            wins = (df_trades["net_pnl"] > 0).sum()
            losses = (df_trades["net_pnl"] < 0).sum()
            total = len(df_trades)
            win_rate = (wins / total) if total else 0.0

            gross_profit = df_trades.loc[df_trades["net_pnl"] > 0, "net_pnl"].sum()
            gross_loss = -df_trades.loc[df_trades["net_pnl"] < 0, "net_pnl"].sum()
            profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else None

            summary = {
                "total_trades": total,
                "wins": int(wins),
                "losses": int(losses),
                "win_rate": round(win_rate, 4),
                "net_pnl_total": float(df_trades["net_pnl"].sum()),
                "avg_win": float(df_trades.loc[df_trades["net_pnl"] > 0, "net_pnl"].mean()) if wins else 0.0,
                "avg_loss": float(df_trades.loc[df_trades["net_pnl"] < 0, "net_pnl"].mean()) if losses else 0.0,
                "profit_factor": float(profit_factor) if profit_factor is not None else None,
                "best_trade": float(df_trades["net_pnl"].max()),
                "worst_trade": float(df_trades["net_pnl"].min()),
            }
            df_summary = pd.DataFrame([summary])
        else:
            df_summary = pd.DataFrame([{"total_trades": 0}])

        with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
            df_meta.to_excel(writer, sheet_name="RunMeta", index=False)
            df_trades.to_excel(writer, sheet_name="Trades", index=False)
            df_summary.to_excel(writer, sheet_name="DailySummary", index=False)

        return out_path
