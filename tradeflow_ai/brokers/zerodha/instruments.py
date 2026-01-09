from __future__ import annotations
from datetime import datetime
import pandas as pd

from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter


def get_nearest_nifty_future(adapter: ZerodhaKiteAdapter) -> dict:
    """
    Returns dict with:
      instrument_token, tradingsymbol, lot_size, expiry
    """
    instruments = adapter.kite.instruments("NFO")
    df = pd.DataFrame(instruments)

    fut = df[
        (df["name"] == "NIFTY") &
        (df["instrument_type"] == "FUT")
    ].copy()

    if fut.empty:
        raise RuntimeError("No NIFTY FUT found in NFO instruments")

    fut["expiry"] = pd.to_datetime(fut["expiry"])
    fut = fut.sort_values("expiry")

    row = fut.iloc[0]
    return {
        "instrument_token": int(row["instrument_token"]),
        "tradingsymbol": row["tradingsymbol"],
        "lot_size": int(row["lot_size"]),
        "expiry": row["expiry"].date().isoformat(),
    }
