from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, Protocol, Literal, Dict, Any


# -----------------------------
# Market data types
# -----------------------------
@dataclass(frozen=True)
class Candle:
    """
    Standard 1-min (or N-min) candle.
    ts must be timezone-aware (IST recommended for Indian markets).
    """
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None


@dataclass(frozen=True)
class Tick:
    """
    Tick-level quote (or LTP snapshot) used for second-by-second monitoring.
    """
    ts: datetime
    symbol: str
    ltp: float
    bid: Optional[float] = None
    ask: Optional[float] = None
    volume: Optional[float] = None


# -----------------------------
# Strategy signal types
# -----------------------------
class Side(str, Enum):
    LONG = "long"
    SHORT = "short"
    FLAT = "flat"


class SignalType(str, Enum):
    ENTRY = "entry"
    EXIT = "exit"


@dataclass(frozen=True)
class Signal:
    """
    Strategy output. The execution engine converts this to an order.
    """
    ts: datetime
    symbol: str                  # e.g. "NIFTY", "BANKNIFTY"
    side: Side                   # long/short
    signal_type: SignalType      # entry/exit
    strength: float = 1.0        # 0..1 (optional ranking / confidence)
    reason: str = ""             # human-readable explanation
    ref: Dict[str, Any] = field(default_factory=dict)  # OR-high/low, thresholds, etc.


# -----------------------------
# Execution / trading types
# -----------------------------
class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class InstrumentType(str, Enum):
    FUT = "fut"     # Index futures
    OPT = "opt"     # Index options (CE/PE)
    ETF = "etf"     # ETF like NIFTYBEES


@dataclass(frozen=True)
class Instrument:
    """
    What actually gets traded at broker.
    Example:
      - FUT:  symbol="NIFTY", tradingsymbol="NIFTY28DEC25FUT"
      - OPT:  symbol="NIFTY", tradingsymbol="NIFTY28DEC25 25000 CE"
      - ETF:  symbol="NIFTY", tradingsymbol="NIFTYBEES"
    """
    symbol: str
    instrument_type: InstrumentType
    tradingsymbol: str
    exchange: str = "NSE"                 # NSE/BSE
    expiry: Optional[str] = None          # "2025-12-26"
    strike: Optional[float] = None
    option_right: Optional[Literal["CE", "PE"]] = None


@dataclass
class OrderIntent:
    """
    An order request created from a Signal after risk/position sizing.
    """
    ts: datetime
    user_id: int
    symbol: str
    instrument: Instrument
    side: OrderSide
    quantity: int
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None

    # Traceability
    strategy: str = ""
    correlation_id: str = ""     # consistent id across signal->order->fill->exit
    reason: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)


class OrderStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class OrderResult:
    """
    Broker response (real broker or paper broker).
    """
    ts: datetime
    correlation_id: str
    broker_order_id: str
    status: OrderStatus
    avg_fill_price: Optional[float] = None
    message: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Position:
    """
    Current open position state.
    """
    user_id: int
    symbol: str
    instrument: Instrument
    side: Side                      # LONG or SHORT
    quantity: int
    entry_price: float
    entry_ts: datetime

    # Dynamic fields updated live
    last_price: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0

    # Risk/exits
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    trailing_stop: Optional[float] = None

    meta: Dict[str, Any] = field(default_factory=dict)


# -----------------------------
# Strategy contract
# -----------------------------
class Strategy(Protocol):
    """
    Strategy interface.

    - on_candle() produces ENTRY signals (and optionally EXIT signals).
    - exit decisions can also be centralized in ExitEngine for consistency.
    """
    name: str

    def on_candle(self, symbol: str, candle: Candle) -> Optional[Signal]:
        ...

    def on_tick(self, tick: Tick) -> Optional[Signal]:
        """
        Optional: strategies that need tick-level logic can implement this.
        ORB can ignore ticks and rely on candles.
        """
        return None
