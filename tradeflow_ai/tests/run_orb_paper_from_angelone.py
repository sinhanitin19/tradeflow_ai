from __future__ import annotations

from datetime import datetime, timedelta, timezone, time
import json
import pandas as pd

from tradeflow_ai.brokers.angelone.adapter import AngelOneSmartAPIAdapter
from tradeflow_ai.strategies.base import Candle, Instrument, InstrumentType
from tradeflow_ai.strategies.orb import ORBStrategy, ORBConfig
from tradeflow_ai.execution.paper_broker import PaperBroker
from tradeflow_ai.execution.position_manager import PositionManager, ExitConfig
from tradeflow_ai.execution.paper_engine import PaperTradingEngine, PaperEngineConfig


IST = timezone(timedelta(hours=5, minutes=30))


def pick_nearest_nifty_fut_token(scrip_master_json_path: str) -> tuple[str, str]:
    """
    Returns (tradingsymbol, token) for nearest NIFTY FUT in NFO segment.
    Uses scrip master fields commonly present:
      exch_seg, instrumenttype, name, symbol, expiry, token
    """
    df = pd.read_json(scrip_master_json_path)

    # FUTIDX for index futures is common in scrip master.
    # Filter: NFO + FUTIDX + name == NIFTY
    fut = df[
        (df["exch_seg"] == "NFO") &
        (df["instrumenttype"].astype(str).str.contains("FUT", na=False)) &
        (df["name"].astype(str).str.upper() == "NIFTY")
    ].copy()

    if fut.empty:
        raise RuntimeError("No NIFTY futures found in scrip master. Check filters/fields.")

    # expiry is like "28DEC2025" in many files; parse robustly
    fut["expiry_dt"] = pd.to_datetime(fut["expiry"], errors="coerce", format="%d%b%Y")
    fut = fut.dropna(subset=["expiry_dt"]).sort_values("expiry_dt")

    row = fut.iloc[0]
    return str(row["symbol"]), str(row["token"])


def main():
    # ---- Put your real secrets here (DO NOT COMMIT) ----
    API_KEY = "YOUR_API_KEY"
    CLIENT_CODE = "YOUR_CLIENT_CODE"
    PIN = "YOUR_PIN"
    TOTP_SECRET = "YOUR_TOTP_SECRET"  # from authenticator setup

    # ---- Date to test (pick any past trading day) ----
    # Example: 2025-12-10
    trade_date = "2025-12-10"
    from_dt = f"{trade_date} 09:15"
    to_dt = f"{trade_date} 15:30"

    adapter = AngelOneSmartAPIAdapter(API_KEY, CLIENT_CODE, PIN, TOTP_SECRET)
    adapter.login()

    # 1) Download scrip master
    scrip_path = "OpenAPIScripMaster.json"
    adapter.download_scrip_master(scrip_path)

    # 2) Pick nearest NIFTY FUT token
    tradingsymbol, token = pick_nearest_nifty_fut_token(scrip_path)
    print("Using FUT:", tradingsymbol, "token:", token)

    # 3) Fetch 1-min candles
    rows = adapter.get_candles(
        exchange="NFO",
        symboltoken=token,
        interval="ONE_MINUTE",
        fromdate=from_dt,
        todate=to_dt,
    )

    # rows: [timestamp, open, high, low, close, volume]
    candles = []
    for r in rows:
        ts = datetime.fromisoformat(r[0]).replace(tzinfo=IST) if "T" in r[0] else datetime.strptime(r[0], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        candles.append(Candle(ts=ts, open=float(r[1]), high=float(r[2]), low=float(r[3]), close=float(r[4]), volume=float(r[5]) if len(r) > 5 else None))

    # 4) Setup ORB + Paper Engine
    strat = ORBStrategy(ORBConfig(opening_range_minutes=15, breakout_buffer_pct=0.0005, max_trades_per_day=1))
    instrument = Instrument(symbol="NIFTY", instrument_type=InstrumentType.FUT, tradingsymbol=tradingsymbol, exchange="NFO")

    engine = PaperTradingEngine(
        strategy=strat,
        symbol="NIFTY",
        instrument=instrument,
        broker=PaperBroker(),
        position_mgr=PositionManager(ExitConfig()),
        cfg=PaperEngineConfig(user_id=1, quantity=1),
    )

    # 5) Run candles through engine
    for c in candles:
        engine.on_candle(c)

    print("\n=== EVENTS (AngelOne candles -> ORB paper) ===")
    for e in engine.events:
        print(e.ts, e.type, e.symbol, e.details)


if __name__ == "__main__":
    main()
