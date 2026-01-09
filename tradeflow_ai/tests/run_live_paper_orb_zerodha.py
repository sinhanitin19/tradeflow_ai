import logging
import time as time_mod
from datetime import datetime, timedelta, timezone, time

from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter
from tradeflow_ai.brokers.zerodha.instruments import get_nearest_nifty_future

from tradeflow_ai.strategies.base import Candle, Instrument, InstrumentType
from tradeflow_ai.strategies.orb import ORBStrategy, ORBConfig

from tradeflow_ai.execution.paper_broker import PaperBroker
from tradeflow_ai.execution.position_manager import PositionManager, ExitConfig
from tradeflow_ai.execution.paper_engine import PaperTradingEngine, PaperEngineConfig


IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST)


def main():
    logging.basicConfig(level=logging.INFO)

    # -----------------------
    # LIVE PAPER CONFIG
    # -----------------------
    POLL_SECONDS = 2.0

    OPENING_RANGE_MIN = 15
    ENTRY_BUFFER_PCT = 0.0005
    MAX_TRADES_PER_DAY = 1
    LAST_ENTRY_TIME = time(14, 30)

    # exit config (percent-based for now)
    STOP_LOSS_PCT = 0.002
    TAKE_PROFIT_PCT = 0.0035
    TRAILING_STOP_PCT = 0.0015

    # risk sizing
    RISK_PER_TRADE_INR = 1000.0

    # LTP symbol to poll (index is easiest)
    LTP_SYMBOL = "NSE:NIFTY 50"

    # Robustness controls
    LTP_RETRIES = 3
    STALE_SECONDS = 30          # if last good LTP older than this, stop making decisions
    MAX_FAILS_BEFORE_SLOW = 5   # after N consecutive failures, slow down polling

    print("\n=== LIVE PAPER ORB (Zerodha LTP every 2s) ===")
    print("SAFE MODE: PaperBroker only. No real orders will be placed.\n")

    # -----------------------
    # Zerodha adapter (with hardened retry/timeout inside adapter.py)
    # -----------------------
    settings = Settings()
    adapter = ZerodhaKiteAdapter(settings)

    # Nearest NIFTY future (we use its token for candles)
    fut = get_nearest_nifty_future(adapter)
    print("Using FUT:", fut)

    instrument = Instrument(
        symbol="NIFTY",
        instrument_type=InstrumentType.FUT,
        tradingsymbol=fut["tradingsymbol"],
        exchange="NFO",
        expiry=fut["expiry"],
    )

    # -----------------------
    # Strategy + engine
    # -----------------------
    strategy = ORBStrategy(
        ORBConfig(
            opening_range_minutes=OPENING_RANGE_MIN,
            breakout_buffer_pct=ENTRY_BUFFER_PCT,
            max_trades_per_day=MAX_TRADES_PER_DAY,
            last_entry_time=LAST_ENTRY_TIME,
        )
    )

    engine = PaperTradingEngine(
        strategy=strategy,
        symbol="NIFTY",
        instrument=instrument,
        broker=PaperBroker(),
        position_mgr=PositionManager(
            ExitConfig(
                stop_loss_pct=STOP_LOSS_PCT,
                take_profit_pct=TAKE_PROFIT_PCT,
                trailing_stop_pct=TRAILING_STOP_PCT,
            )
        ),
        cfg=PaperEngineConfig(
            user_id=1,
            quantity=int(fut["lot_size"]),              # fallback only
            risk_per_trade_inr=RISK_PER_TRADE_INR,      # ✅ enable ₹ sizing
            lot_size=int(fut["lot_size"]),              # ✅ lot rounding
            stop_loss_pct_for_sizing=STOP_LOSS_PCT,     # ✅ must match SL pct
        ),
    )

    # -----------------------
    # Build opening range from minute candles (today)
    # -----------------------
    ts_now = now_ist()
    market_day = ts_now.date()

    or_from = datetime.combine(market_day, time(9, 15), tzinfo=IST)
    or_to = or_from + timedelta(minutes=OPENING_RANGE_MIN)

    print(f"\nBuilding Opening Range from {or_from} to {or_to} ...")

    try:
        candles_raw = adapter.historical_candles(
            instrument_token=fut["instrument_token"],
            from_dt=or_from,
            to_dt=or_to,
            interval="minute",
            retries=3,   # ✅ retry candles too
        )
    except Exception as e:
        print("\n❌ Failed fetching opening range candles:", e)
        print("Tip: run this after 09:31 IST so the OR candles exist.")
        return

    if not candles_raw:
        print("\n❌ No candles returned for opening range.")
        print("Tip: run this after 09:31 IST.")
        return

    for row in candles_raw:
        c = Candle(
            ts=row["date"].replace(tzinfo=IST),
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row.get("volume"),
        )
        engine.on_candle(c)

    print(f"✅ Opening range built ({len(candles_raw)} candles).")
    print(f"Now polling LTP every {POLL_SECONDS} seconds: {LTP_SYMBOL}\n")

    # -----------------------
    # LIVE LOOP: LTP poll -> tick candle -> engine.on_candle()
    # Exits happen every 2 seconds (seller engine)
    # -----------------------
    last_price = None
    last_ok_ts = None
    fail_count = 0

    try:
        while True:
            ts = now_ist()

            # stop after market close
            if ts.time() > time(15, 30):
                print("\nMarket closed. Stopping loop.")
                break

            # Fetch LTP with retries (adapter handles timeout + backoff)
            try:
                price = adapter.ltp(LTP_SYMBOL, retries=LTP_RETRIES)
                last_price = price
                last_ok_ts = ts
                fail_count = 0
            except Exception as e:
                fail_count += 1
                print(f"[{ts}] LTP fetch failed (#{fail_count}): {e}")

                # If we have a recent last_price, we can still run EXIT checks only
                if last_price is not None and last_ok_ts is not None:
                    age = (ts - last_ok_ts).total_seconds()
                    if age <= STALE_SECONDS:
                        price = last_price
                    else:
                        # stale too long: pause harder
                        sleep_s = min(10.0, POLL_SECONDS * (1 + fail_count))
                        time_mod.sleep(sleep_s)
                        continue
                else:
                    sleep_s = min(10.0, POLL_SECONDS * (1 + fail_count))
                    time_mod.sleep(sleep_s)
                    continue

            # If data is stale and no position, do NOT allow new entries
            if engine.position is None and last_ok_ts is not None:
                age = (ts - last_ok_ts).total_seconds()
                if age > (2 * POLL_SECONDS):
                    # skip entry decisions on stale ticks
                    # (still safe; once price is fresh again, entries resume)
                    time_mod.sleep(POLL_SECONDS)
                    continue

            tick = Candle(
                ts=ts,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=None,
            )

            engine.on_candle(tick)

            # print key events immediately
            if engine.events:
                last = engine.events[-1]
                if last.type in ("entered", "exited", "skipped_risk_sizing", "order_rejected", "order_error"):
                    print(last.ts, last.type, last.symbol, last.details)

            # If repeated failures are happening, slow down slightly to reduce pressure
            if fail_count >= MAX_FAILS_BEFORE_SLOW:
                time_mod.sleep(POLL_SECONDS * 2)
            else:
                time_mod.sleep(POLL_SECONDS)

    except KeyboardInterrupt:
        print("\nStopped by user (Ctrl+C).")

    # -----------------------
    # Final events dump
    # -----------------------
    print("\n===== FINAL EVENTS =====")
    for e in engine.events:
        print(e.ts, e.type, e.symbol, e.details)


if __name__ == "__main__":
    main()
