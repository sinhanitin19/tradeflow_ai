from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from tradeflow_ai.execution.event_bus import BusEvent


class RuntimeWriter:
    """
    Simple file-based IPC for Streamlit:
      - runtime/state.json  (overwrite)
      - runtime/events.jsonl (append)
    """

    def __init__(self, runtime_dir: str = "runtime"):
        self.runtime_dir = Path(runtime_dir)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.runtime_dir / "state.json"
        self.events_path = self.runtime_dir / "events.jsonl"

    def write_state(self, snapshot: Dict[str, Any]) -> None:
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
        tmp.replace(self.state_path)

    def append_event(self, ev: BusEvent) -> None:
        row = {
            "ts": ev.ts.isoformat() if hasattr(ev.ts, "isoformat") else str(ev.ts),
            "type": ev.type,
            "symbol": ev.symbol,
            "payload": ev.payload,
        }
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
