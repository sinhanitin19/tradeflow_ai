from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
import threading


@dataclass(frozen=True)
class BusEvent:
    ts: datetime
    type: str               # entered/exited/info/error/heartbeat
    symbol: str             # NIFTY / BANKNIFTY
    payload: Dict[str, Any]


class EventBus:
    """
    Thread-safe in-memory bus. Good for local paper-trading + Streamlit.
    Later we can swap to Redis/Kafka without changing producers.
    """
    def __init__(self, max_events: int = 2000):
        self._lock = threading.Lock()
        self._events: List[BusEvent] = []
        self._max = max_events

    def publish(self, ev: BusEvent) -> None:
        with self._lock:
            self._events.append(ev)
            if len(self._events) > self._max:
                self._events = self._events[-self._max :]

    def snapshot(self) -> List[BusEvent]:
        with self._lock:
            return list(self._events)

    def last(self) -> Optional[BusEvent]:
        with self._lock:
            return self._events[-1] if self._events else None
