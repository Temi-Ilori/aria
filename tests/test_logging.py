from __future__ import annotations

import json
import logging

from trader.logging_setup import JsonFormatter


def test_json_formatter_includes_extra_fields():
    rec = logging.LogRecord("aria.events", logging.INFO, __file__, 1, "order", None, None)
    rec.symbol = "AAPL"
    rec.event = "order"
    line = json.loads(JsonFormatter("trader").format(rec))
    assert line["service"] == "trader"
    assert line["level"] == "INFO"
    assert line["msg"] == "order"
    assert line["symbol"] == "AAPL"
    assert line["ts"].endswith("Z")


def test_log_event_emits_structured_record(caplog):
    from trader.store import log_event
    with caplog.at_level(logging.INFO, logger="aria.events"):
        log_event("veto", "SPY", {"reason": "max open positions"})
    [rec] = caplog.records
    assert rec.event == "veto" and rec.symbol == "SPY" and rec.reason == "max open positions"


def test_log_event_survives_reserved_key_names():
    from trader.store import log_event, recent_events
    log_event("info", None, {"msg": "x", "name": "y", "args": 1})
    assert recent_events(1)[0]["kind"] == "info"
