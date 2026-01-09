from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Optional

from tradeflow_ai.strategies.base import Position, Side


@dataclass
class ExitConfig:
    stop_loss_pct: float = 0.0020       # 0.20%
    take_profit_pct: float = 0.0035     # 0.35%
    trailing_stop_pct: float = 0.0015   # 0.15%
    time_exit: time = time(15, 20)      # 3:20 PM IST


class PositionManager:
    """
    Handles PnL + exit checks for a single position.
    """

    def __init__(self, cfg: ExitConfig):
        self.cfg = cfg

    def initialize_risk_levels(self, pos: Position) -> Position:
        entry = pos.entry_price

        if pos.side == Side.LONG:
            pos.stop_loss = entry * (1.0 - self.cfg.stop_loss_pct)
            pos.take_profit = entry * (1.0 + self.cfg.take_profit_pct)
            pos.trailing_stop = pos.stop_loss
        else:
            pos.stop_loss = entry * (1.0 + self.cfg.stop_loss_pct)
            pos.take_profit = entry * (1.0 - self.cfg.take_profit_pct)
            pos.trailing_stop = pos.stop_loss

        return pos

    def update_mark_to_market(self, pos: Position, last_price: float) -> Position:
        pos.last_price = last_price

        if pos.side == Side.LONG:
            pos.unrealized_pnl = (last_price - pos.entry_price) * pos.quantity
        else:
            pos.unrealized_pnl = (pos.entry_price - last_price) * pos.quantity

        # update trailing stop (only move in favorable direction)
        if pos.side == Side.LONG:
            new_trail = last_price * (1.0 - self.cfg.trailing_stop_pct)
            if pos.trailing_stop is None or new_trail > pos.trailing_stop:
                pos.trailing_stop = new_trail
        else:
            new_trail = last_price * (1.0 + self.cfg.trailing_stop_pct)
            if pos.trailing_stop is None or new_trail < pos.trailing_stop:
                pos.trailing_stop = new_trail

        return pos

    def should_exit(self, pos: Position, now_ts: datetime) -> Optional[str]:
        lp = pos.last_price

        # time exit
        if now_ts.time() >= self.cfg.time_exit:
            return "time_exit"

        # stop loss / trailing stop
        if pos.side == Side.LONG:
            if pos.trailing_stop is not None and lp <= pos.trailing_stop:
                return "trailing_stop_hit"
            if pos.stop_loss is not None and lp <= pos.stop_loss:
                return "stop_loss_hit"
            if pos.take_profit is not None and lp >= pos.take_profit:
                return "take_profit_hit"
        else:
            if pos.trailing_stop is not None and lp >= pos.trailing_stop:
                return "trailing_stop_hit"
            if pos.stop_loss is not None and lp >= pos.stop_loss:
                return "stop_loss_hit"
            if pos.take_profit is not None and lp <= pos.take_profit:
                return "take_profit_hit"

        return None
