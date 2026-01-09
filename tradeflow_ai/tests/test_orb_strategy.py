from __future__ import annotations
from datetime import datetime, timedelta, timezone, time

from tradeflow_ai.strategies.base import Candle
from tradeflow_ai.strategies.orb import ORBStrategy, ORBConfig


def test_orb_generates_signal_after_opening_range():
    IST = timezone(timedelta(hours=5, minutes=30))
    market_open = time(9, 15)

    cfg = ORBConfig(opening_range_minutes=15, breakout_buffer_pct=0.0005, max_trades_per_day=1)
    strat = ORBStrategy(cfg, market_open=market_open)

    day = datetime(2025, 12, 10, 9, 15, tzinfo=IST)

    # Build 15-minute opening range with high=100, low=90
    price = 95.0
    for i in range(15):
        ts = day + timedelta(minutes=i)
        c = Candle(ts=ts, open=price, high=100.0, low=90.0, close=95.0)
        sig = strat.on_candle("NIFTY", c)
        assert sig is None

    # Next candle closes above OR-high*(1+buffer) => long signal
    ts = day + timedelta(minutes=15)
    breakout_close = 100.0 * (1 + cfg.breakout_buffer_pct) + 0.1
    c2 = Candle(ts=ts, open=100.0, high=101.0, low=99.0, close=breakout_close)
    sig2 = strat.on_candle("NIFTY", c2)

    assert sig2 is not None
    assert sig2.side == "long"
    assert "ORB breakout long" in sig2.reason
