from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Any, Optional
import threading


@dataclass
class SymbolState:
    symbol: str
    ltp_symbol: str
    fut_tradingsymbol: str
    lot_size: int
    or_high: Optional[float] = None
    or_low: Optional[float] = None
    long_level: Optional[float] = None
    short_level: Optional[float] = None

    position: Dict[str, Any] = field(default_factory=dict)     # entry/sl/tp/trail/qty/side
    stats: Dict[str, Any] = field(default_factory=dict)        # pnl/trades/wins/losses


class SharedState:
    """
    Thread-safe state for UI.
    Runner updates state; Streamlit reads snapshots.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._meta: Dict[str, Any] = {
            "started_at": None,
            "last_tick_at": None,
            "market_day": None,
            "status": "INIT",
        }
        self._symbols: Dict[str, SymbolState] = {}

    def set_meta(self, **kwargs) -> None:
        with self._lock:
            self._meta.update(kwargs)

    def upsert_symbol(self, key: str, st: SymbolState) -> None:
        with self._lock:
            self._symbols[key] = st

    def update_symbol(self, key: str, **kwargs) -> None:
        with self._lock:
            s = self._symbols.get(key)
            if not s:
                return
            for k, v in kwargs.items():
                setattr(s, k, v)

    def update_symbol_dict(self, key: str, field_name: str, **kwargs) -> None:
        with self._lock:
            s = self._symbols.get(key)
            if not s:
                return
            d = getattr(s, field_name)
            if not isinstance(d, dict):
                return
            d.update(kwargs)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "meta": dict(self._meta),
                "symbols": {k: s.__dict__.copy() for k, s in self._symbols.items()},
            }
