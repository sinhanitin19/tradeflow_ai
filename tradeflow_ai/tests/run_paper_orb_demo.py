from datetime import datetime, timedelta, timezone, time

from tradeflow_ai.strategies.base import Candle, Instrument, InstrumentType
from tradeflow_ai.strategies.orb import ORBStrategy, ORBConfig
from tradeflow_ai.execution.paper_broker import PaperBroker
from tradeflow_ai.execution.position_manager import PositionManager, ExitConfig
from tradeflow_ai.execution.paper_engine import PaperTradingEngine, PaperEngineConfig


def main():
    IST = timezone(timedelta(hours=5, minutes=30))

    # ORB config
    strat = ORBStrategy(ORBConfig(opening_range_minutes=15, breakout_buffer_pct=0.0005, max_trades_per_day=1))

    # Instrument (paper). For now just a label; later we’ll pick real contract.
    instrument = Instrument(symbol="NIFTY", instrument_type=InstrumentType.FUT, tradingsymbol="NIFTY-PAPER-FUT", exchange="NSE")

    broker = PaperBroker()
    pos_mgr = PositionManager(ExitConfig(stop_loss_pct=0.002, take_profit_pct=0.0035, trailing_stop_pct=0.0015))

    engine = PaperTradingEngine(
        strategy=strat,
        symbol="NIFTY",
        instrument=instrument,
        broker=broker,
        position_mgr=pos_mgr,
        cfg=PaperEngineConfig(user_id=1, quantity=1),
    )

    day = datetime(2025, 12, 10, 9, 15, tzinfo=IST)

    # 15 opening candles: OR high 100 low 90
    for i in range(15):
        ts = day + timedelta(minutes=i)
        engine.on_candle(Candle(ts=ts, open=95, high=100, low=90, close=95))

    # breakout candle
    ts = day + timedelta(minutes=15)
    engine.on_candle(Candle(ts=ts, open=100, high=101, low=99, close=100.6))

    # simulate price movement so exits trigger
    price = 100.6
    for i in range(16, 60):
        ts2 = day + timedelta(minutes=i)
        price += 0.05  # slow rise
        engine.on_candle(Candle(ts=ts2, open=price-0.1, high=price+0.1, low=price-0.2, close=price))

    print("\n=== EVENTS ===")
    for e in engine.events:
        print(e.ts, e.type, e.symbol, e.details)


if __name__ == "__main__":
    main()
