from __future__ import annotations

import json
import logging
import os
import sys
import traceback
from contextvars import ContextVar
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, Optional


# Context variables (propagate across async/tasks)
correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")
user_id_var: ContextVar[str] = ContextVar("user_id", default="-")
component_var: ContextVar[str] = ContextVar("component", default="app")


SENSITIVE_KEYS = {"api_key", "api_secret", "access_token", "password", "pin", "totp", "secret"}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _redact(d: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in d.items():
        if k.lower() in SENSITIVE_KEYS:
            out[k] = "***REDACTED***"
        elif isinstance(v, dict):
            out[k] = _redact(v)
        else:
            out[k] = v
    return out


class JsonFormatter(logging.Formatter):
    """
    Produces one JSON object per line.
    Perfect for ELK / Datadog / Cloud Logging.
    """

    def format(self, record: logging.LogRecord) -> str:
        base: Dict[str, Any] = {
            "ts": _utc_iso(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "component": component_var.get(),
            "correlation_id": correlation_id_var.get(),
            "user_id": user_id_var.get(),
        }

        # Attach structured extras if present
        extra = getattr(record, "extra", None)
        if isinstance(extra, dict) and extra:
            base.update(_redact(extra))

        if record.exc_info:
            base["exception"] = {
                "type": str(record.exc_info[0].__name__) if record.exc_info[0] else "Exception",
                "message": str(record.exc_info[1]) if record.exc_info[1] else "",
                "stacktrace": "".join(traceback.format_exception(*record.exc_info))[-8000:],  # cap size
            }

        return json.dumps(base, ensure_ascii=False)


def configure_logging(
    *,
    level: str = "INFO",
    log_dir: str = "logs",
    log_file: str = "tradeflow_ai.jsonl",
) -> None:
    os.makedirs(log_dir, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Avoid duplicate handlers in reloads/tests
    root.handlers.clear()

    formatter = JsonFormatter()

    # Console handler (developer friendly)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(formatter)
    ch.setLevel(root.level)
    root.addHandler(ch)

    # Rotating file (production safe)
    fh = RotatingFileHandler(
        filename=os.path.join(log_dir, log_file),
        maxBytes=20 * 1024 * 1024,  # 20MB
        backupCount=10,
        encoding="utf-8",
    )
    fh.setFormatter(formatter)
    fh.setLevel(root.level)
    root.addHandler(fh)

    # Capture unhandled exceptions
    def _excepthook(exc_type, exc, tb):
        logging.getLogger("crash").critical(
            "Unhandled exception",
            extra={"extra": {"exc_type": str(exc_type), "where": "sys.excepthook"}},
            exc_info=(exc_type, exc, tb),
        )

    sys.excepthook = _excepthook


def set_context(*, correlation_id: Optional[str] = None, user_id: Optional[str] = None, component: Optional[str] = None):
    if correlation_id is not None:
        correlation_id_var.set(correlation_id)
    if user_id is not None:
        user_id_var.set(str(user_id))
    if component is not None:
        component_var.set(component)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
