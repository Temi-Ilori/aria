from __future__ import annotations

import json
import logging

from dashboard.access_log import AccessLogFilter
from trader.logging_setup import JsonFormatter


def access_record(path, status="200"):
    atoms = {"m": "GET", "U": path, "s": status, "M": 4, "h": "10.0.0.7"}
    return logging.LogRecord("gunicorn.access", logging.INFO, __file__, 1,
                             "%(m)s %(U)s %(s)s", atoms, None)


def test_request_becomes_structured_json():
    rec = access_record("/api/state")
    assert AccessLogFilter().filter(rec)
    line = json.loads(JsonFormatter("dashboard").format(rec))
    assert line["msg"] == "GET /api/state 200"
    assert (line["method"], line["path"], line["status"], line["duration_ms"]) == \
        ("GET", "/api/state", 200, 4)


def test_probe_requests_are_dropped():
    assert not AccessLogFilter().filter(access_record("/healthz"))
    assert not AccessLogFilter().filter(access_record("/readyz"))
