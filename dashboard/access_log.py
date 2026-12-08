"""Turn gunicorn access-log lines into structured JSON fields.

Gunicorn calls its access logger with a dict of request "atoms" as the log
record's args (m=method, U=path, s=status, M=duration in ms). This filter
copies them onto the record as fields, so JsonFormatter emits e.g.

  {"msg": "GET /api/state 200", "method": "GET", "path": "/api/state",
   "status": 200, "duration_ms": 4, ...}

It also drops /healthz and /readyz: Kubernetes probes hit them every few
seconds and would otherwise bury the real traffic.
"""
from __future__ import annotations

import logging

PROBE_PATHS = {"/healthz", "/readyz"}


class AccessLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        atoms = record.args
        if not hasattr(atoms, "__getitem__") or isinstance(atoms, tuple):
            return True
        try:
            path = atoms["U"]
            if path in PROBE_PATHS:
                return False
            record.method = atoms["m"]
            record.path = path
            record.status = int(atoms["s"])
            record.duration_ms = int(atoms["M"])
            record.remote_addr = atoms["h"]
        except (KeyError, TypeError, ValueError):
            pass
        return True
