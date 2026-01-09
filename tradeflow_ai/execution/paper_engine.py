from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from math import floor
from typing import Optional, List

from tradeflow_ai.strategies.base import (
    Candle, Signal, SignalType, Side,
    Instrument,
    OrderIntent, OrderSide, OrderType,
    Position
)

from .paper_broker import PaperBroker
from .position_manager import PositionManager


log = logging.getLogger("tradeflow_ai.paper_engine")


@dataclass
class PaperEngineConfig:
    user_id: int = 1

    # If risk_per_trade_inr is set, engine will compute quantity from SL distance.
    # Otherwise, it will use fixed quantity.
    quantity: int = 1

    # ₹ risk per trade (enable sizing by setting this)
    risk_per_trade_inr: float = 0.0

    # For futures/options lot rounding
    lot_size: int = 1

    # Needed to compute SL distance *before* entry (so sizing happens before placing paper order)
    stop_loss_pct_for_sizing: float = 0.0

    correlation_prefix: str = "ORB"


@dataclass
class Event:
    ts: datetime
    type: str
    symbol: str
    details: dict


class PaperTradingEngine:
    """
    Runs 1 strategy for 1 symbol (v1).
    Safe: uses PaperBroker only.
    """

    def __init__(
        self,
        strategy,
        symbol: str,
        instrument: Instrument,
        broker: PaperBroker,
        position_mgr: PositionManager,
        cfg: PaperEngineConfig,
    ):
        self.strategy = strategy
        self.symbol = symbol
        self.instrument = instrument
        self.broker = broker
        self.position_mgr = position_mgr
        self.cfg = cfg

        self.position: Optional[Position] = None
        self.events: List[Event] = []
        self._seq = 0

        # Safety guard: ensure paper mode
        if broker.__class__.__name__ != "PaperBroker":
            raise RuntimeError("Safety check: PaperTradingEngine must use PaperBroker only.")

    def _cid(self) -> str:
        self._seq += 1
        return f"{self.cfg.correlation_prefix}-{self.symbol}-{self._seq:06d}"

    def on_candle(self, candle: Candle) -> None:
        # 1) If position exists -> update MTM + check exits
        if self.position is not None:
            self.position_mgr.update_mark_to_market(self.position, candle.close)

            reason = self.position_mgr.should_exit(self.position, candle.ts)
            if reason:
                self._exit_position(candle.ts, candle.close, reason)
            return

        # 2) If no position -> ask strategy for entry
        sig = self.strategy.on_candle(self.symbol, candle)
        if sig is None:
            return

        if sig.signal_type != SignalType.ENTRY:
            return

        log.info("SIGNAL_ENTRY", extra={"signal": {
            "ts": sig.ts.isoformat(),
            "symbol": sig.symbol,
            "side": sig.side.value,
            "reason": sig.reason,
            "ref": sig.ref,
        }})

        # Convert signal -> paper order -> position
        self._enter_position(sig, candle.close)

    def _compute_qty_from_risk(self, *, side: OrderSide, entry_price: float) -> int:
        """
        Compute futures quantity based on:
          qty = floor(risk_inr / abs(entry - SL))
          then rounded down to lot multiple.

        Uses cfg.stop_loss_pct_for_sizing (must be set).
        """
        risk_inr = float(self.cfg.risk_per_trade_inr or 0.0)
        if risk_inr <= 0:
            return int(self.cfg.quantity)

        sl_pct = float(self.cfg.stop_loss_pct_for_sizing or 0.0)
        if sl_pct <= 0:
            # fallback: cannot size without SL distance
            return int(self.cfg.quantity)

        if side == OrderSide.BUY:
            sl_price = entry_price * (1.0 - sl_pct)
        else:
            sl_price = entry_price * (1.0 + sl_pct)

        risk_points = abs(entry_price - sl_price)
        if risk_points <= 0:
            return 0

        raw_qty = floor(risk_inr / risk_points)
        if raw_qty <= 0:
            return 0

        lot = max(int(self.cfg.lot_size or 1), 1)
        qty = (raw_qty // lot) * lot
        return int(qty)

    def _enter_position(self, sig: Signal, market_price: float) -> None:
        side = OrderSide.BUY if sig.side == Side.LONG else OrderSide.SELL

        # ✅ Risk sizing BEFORE placing paper order
        qty = self._compute_qty_from_risk(side=side, entry_price=market_price)
        if qty <= 0:
            self.events.append(Event(sig.ts, "skipped_risk_sizing", self.symbol, {
                "reason": "risk_per_trade too small for SL distance / lot rounding",
                "risk_per_trade_inr": self.cfg.risk_per_trade_inr,
                "stop_loss_pct_for_sizing": self.cfg.stop_loss_pct_for_sizing,
                "lot_size": self.cfg.lot_size,
                "market_price": market_price,
                "side": side.value,
                "signal_reason": sig.reason,
            }))
            log.warning("SKIPPED_RISK_SIZING", extra={"skip": self.events[-1].details})
            return

        intent = OrderIntent(
            ts=sig.ts,
            user_id=self.cfg.user_id,
            symbol=sig.symbol,
            instrument=self.instrument,
            side=side,
            quantity=qty,
            order_type=OrderType.MARKET,
            strategy=self.strategy.name,
            correlation_id=self._cid(),
            reason=sig.reason,
            meta={"signal_ref": sig.ref},
        )

        log.info("ORDER_INTENT", extra={"order_intent": {
            "correlation_id": intent.correlation_id,
            "symbol": intent.symbol,
            "side": intent.side.value,
            "qty": intent.quantity,
            "order_type": intent.order_type.value,
            "strategy": intent.strategy,
            "reason": intent.reason,
        }})

        try:
            res = self.broker.place_order(intent, market_price=market_price)
        except Exception:
            log.exception("BROKER_PLACE_ORDER_FAILED", extra={"order_intent": {"correlation_id": intent.correlation_id}})
            self.events.append(Event(sig.ts, "order_error", self.symbol, {"intent": intent.__dict__}))
            return

        if res.status.name != "FILLED" or res.avg_fill_price is None:
            self.events.append(Event(sig.ts, "order_rejected", self.symbol, {
                "intent": intent.__dict__,
                "result": res.__dict__,
            }))
            log.warning("ORDER_REJECTED", extra={"order_result": res.__dict__})
            return

        pos_side = Side.LONG if side == OrderSide.BUY else Side.SHORT
        self.position = Position(
            user_id=self.cfg.user_id,
            symbol=self.symbol,
            instrument=self.instrument,
            side=pos_side,
            quantity=intent.quantity,
            entry_price=res.avg_fill_price,
            entry_ts=sig.ts,
            last_price=market_price,
            meta={"correlation_id": res.correlation_id, "entry_reason": sig.reason},
        )

        # Risk levels (SL/TP/Trail) based on PositionManager rules
        self.position_mgr.initialize_risk_levels(self.position)

        entered_details = {
            "entry_price": self.position.entry_price,
            "side": self.position.side.value,
            "qty": self.position.quantity,
            "sl": self.position.stop_loss,
            "tp": self.position.take_profit,
            "trail": self.position.trailing_stop,
            "reason": sig.reason,
            "correlation_id": res.correlation_id,
        }
        self.events.append(Event(sig.ts, "entered", self.symbol, entered_details))
        log.info("POSITION_ENTERED", extra={"position": entered_details})

    def _exit_position(self, ts: datetime, market_price: float, reason: str) -> None:
        assert self.position is not None

        # Realize pnl
        self.position_mgr.update_mark_to_market(self.position, market_price)
        realized = self.position.unrealized_pnl
        self.position.realized_pnl += realized
        self.position.unrealized_pnl = 0.0

        exited_details = {
            "exit_price": market_price,
            "reason": reason,
            "realized_pnl": realized,
            "entry_price": self.position.entry_price,
            "side": self.position.side.value,
            "qty": self.position.quantity,
            "correlation_id": (self.position.meta or {}).get("correlation_id"),
        }
        self.events.append(Event(ts, "exited", self.symbol, exited_details))
        log.info("POSITION_EXITED", extra={"position": exited_details})

        self.position = None
