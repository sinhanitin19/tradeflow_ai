from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict

from tradeflow_ai.strategies.base import (
    OrderIntent, OrderResult, OrderStatus, Position,
    Side, Instrument, InstrumentType, OrderSide
)


@dataclass
class PaperFillPolicy:
    """
    How the paper broker fills orders.
    - slippage_bps: 1 bp = 0.01%
    """
    slippage_bps: float = 2.0  # default 2 bps
    fee_bps: float = 1.0       # default 1 bp (rough simulation)


class PaperBroker:
    """
    A deterministic paper broker:
    - market orders fill immediately at (market_price +/- slippage)
    - returns OrderResult with avg_fill_price
    """

    def __init__(self, fill_policy: PaperFillPolicy | None = None):
        self.policy = fill_policy or PaperFillPolicy()
        self._seq = 0

    def _next_order_id(self) -> str:
        self._seq += 1
        return f"PAPER-{self._seq:08d}"

    def place_order(self, intent: OrderIntent, market_price: float) -> OrderResult:
        side_mult = 1.0 if intent.side == OrderSide.BUY else -1.0
        slip = (self.policy.slippage_bps / 10000.0) * market_price * side_mult
        fill_price = market_price + slip

        return OrderResult(
            ts=intent.ts,
            correlation_id=intent.correlation_id,
            broker_order_id=self._next_order_id(),
            status=OrderStatus.FILLED,
            avg_fill_price=fill_price,
            message="paper fill",
            raw={"market_price": market_price, "slippage_bps": self.policy.slippage_bps},
        )
