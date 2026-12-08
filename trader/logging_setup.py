"""Structured (JSON) logging for every ARIA service.

Each log line is one JSON object on stdout, e.g.

  {"ts": "2026-12-08T14:35:02.120Z", "level": "INFO", "service": "trader",
   "logger": "aria.events", "msg": "order", "event": "order", "symbol": "AAPL"}

Why: containers write logs to stdout, and Kubernetes / log tools collect them.
JSON lines can be filtered by field (symbol, event, level) instead of grepped.

Pass structured fields with `extra`:
    log.info("order", extra={"symbol": "AAPL", "side": "BUY"})

LOG_FORMAT=text gives plain human-readable lines for local debugging.
LOG_LEVEL sets the minimum level (default INFO).
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone

# Attributes every LogRecord has; anything else came from `extra=`.
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc)
                  .isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD and not key.startswith("_"):
                out[key] = value
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def setup_logging(service: str) -> None:
    """Call once at process start. Safe to call again (replaces handlers)."""
    handler = logging.StreamHandler(sys.stdout)
    if os.getenv("LOG_FORMAT", "json").lower() == "text":
        handler.setFormatter(logging.Formatter(
            f"%(asctime)s %(levelname)s [{service}] %(name)s: %(message)s"))
    else:
        handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    # Third-party libraries are chatty at INFO.
    for noisy in ("urllib3", "httpx", "anthropic", "werkzeug"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
