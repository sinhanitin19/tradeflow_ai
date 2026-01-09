from __future__ import annotations
from dataclasses import dataclass
from math import floor
from typing import Optional


@dataclass(frozen=True)
class RiskConfig:
    risk_per_trade_inr: float = 1000.0
    min_qty: int = 1


class PositionSizer:
    def __init__(self, cfg: RiskConfig):
        self.cfg = cfg

    def size_futures_qty(
        self,
        *,
        entry_price: float,
        stop_loss_price: float,
        lot_size: int,
    ) -> int:
        risk_points = abs(entry_price - stop_loss_price)
        if risk_points <= 0:
            return 0

        raw_qty = floor(self.cfg.risk_per_trade_inr / risk_points)
        if raw_qty < self.cfg.min_qty:
            return 0

        # Round down to lot multiple (important for NIFTY FUT)
        qty = (raw_qty // lot_size) * lot_size
        return qty
