from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Optional, Dict

from .base import Candle, Signal, Side, SignalType


@dataclass
class ORBConfig:
    opening_range_minutes: int = 15
    breakout_buffer_pct: float = 0.0005  # 0.05%
    max_trades_per_day: int = 1

    # avoid late entries
    last_entry_time: time = time(14, 45)  # 2:45 PM IST


class ORBStrategy:
    """
    Opening Range Breakout (ORB) on 1-min candles:
    - Build OR high/low using first N minutes from market open
    - After OR is set:
        LONG if close breaks above OR_high * (1 + buffer)
        SHORT if close breaks below OR_low  * (1 - buffer)
    - Max trades per day per symbol
    """

    name = "ORB"

    def __init__(self, config: ORBConfig, market_open: time = time(9, 15)):
        self.cfg = config
        self.market_open = market_open
        self._state: Dict[str, dict] = {}

    def _day_key(self, ts: datetime) -> str:
        return ts.date().isoformat()

    def on_candle(self, symbol: str, candle: Candle) -> Optional[Signal]:
        ts = candle.ts
        day = self._day_key(ts)

        st = self._state.get(symbol)
        if st is None or st["day"] != day:
            st = {
                "day": day,
                "or_start": None,
                "or_end": None,
                "or_high": None,
                "or_low": None,
                "or_done": False,
                "trades": 0,
            }
            self._state[symbol] = st

        # establish OR window start/end (timezone-aware)
        if st["or_start"] is None:
            st["or_start"] = datetime.combine(ts.date(), self.market_open, tzinfo=ts.tzinfo)
            from datetime import timedelta
            st["or_end"] = st["or_start"] + timedelta(minutes=self.cfg.opening_range_minutes)

        # within opening range -> update OR levels
        if st["or_start"] <= ts < st["or_end"]:
            st["or_high"] = candle.high if st["or_high"] is None else max(st["or_high"], candle.high)
            st["or_low"] = candle.low if st["or_low"] is None else min(st["or_low"], candle.low)
            return None

        # mark OR done once we pass the OR window
        if (not st["or_done"]) and ts >= st["or_end"]:
            st["or_done"] = True

        # not ready
        if not st["or_done"] or st["or_high"] is None or st["or_low"] is None:
            return None

        # trade limits
        if st["trades"] >= self.cfg.max_trades_per_day:
            return None

        # late entry filter
        if ts.time() > self.cfg.last_entry_time:
            return None

        # breakout levels
        buffer = self.cfg.breakout_buffer_pct
        long_level = st["or_high"] * (1.0 + buffer)
        short_level = st["or_low"] * (1.0 - buffer)

        # entry decisions
        if candle.close >= long_level:
            st["trades"] += 1
            return Signal(
                ts=ts,
                symbol=symbol,
                side=Side.LONG,
                signal_type=SignalType.ENTRY,
                strength=1.0,
                reason=f"ORB breakout long: close {candle.close:.2f} >= {long_level:.2f}",
                ref={"or_high": st["or_high"], "or_low": st["or_low"], "buffer_pct": buffer},
            )

        if candle.close <= short_level:
            st["trades"] += 1
            return Signal(
                ts=ts,
                symbol=symbol,
                side=Side.SHORT,
                signal_type=SignalType.ENTRY,
                strength=1.0,
                reason=f"ORB breakdown short: close {candle.close:.2f} <= {short_level:.2f}",
                ref={"or_high": st["or_high"], "or_low": st["or_low"], "buffer_pct": buffer},
            )

        return None
