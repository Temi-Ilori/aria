"""Retries must never create duplicate orders.

A Kubernetes CronJob retries a failed run. If a run sent an order and then
crashed before recording it, the retry must not buy again.
"""
from __future__ import annotations

import json
from datetime import date

import pytest
from alpaca.common.exceptions import APIError
from conftest import uptrend_bars

from trader import broker as broker_mod
from trader.broker import Broker, DuplicateOrder, client_order_id
from trader.store import set_state

pytestmark = pytest.mark.risk


def test_client_order_id_is_deterministic():
    d = date(2026, 12, 8)
    assert client_order_id("AAPL", "BUY", d) == "aria-2026-12-08-AAPL-buy"
    assert client_order_id("AAPL", "BUY", d) == client_order_id("AAPL", "BUY", d)
    assert client_order_id("AAPL", "SELL", d) != client_order_id("AAPL", "BUY", d)
    assert client_order_id("AAPL", "BUY", date(2026, 12, 9)) != client_order_id("AAPL", "BUY", d)


def test_engine_orders_carry_todays_client_order_id(engine, broker):
    engine.symbols = ["AAPL"]
    broker.bars["AAPL"] = uptrend_bars()
    engine.tick()
    assert broker.orders[0]["client_order_id"] == client_order_id("AAPL", "BUY")


def test_retry_after_crash_does_not_duplicate_order(engine, broker):
    engine.symbols = ["AAPL"]
    broker.bars["AAPL"] = uptrend_bars()
    engine.tick()
    assert len(broker.orders) == 1

    # Simulate a crash between "order sent" and "state saved": the run's
    # memory is lost and Alpaca doesn't report the order as pending yet.
    set_state("evaluated:AAPL", None)
    broker.pending.clear()

    engine.tick()  # the retry
    assert len(broker.orders) == 1


def test_real_broker_turns_alpaca_duplicate_error_into_DuplicateOrder(cfg, monkeypatch):
    cfg["_keys"] = {"alpaca_key": "PKTEST", "alpaca_secret": "s", "anthropic_key": ""}
    b = Broker(cfg)
    err = json.dumps({"code": 40010001, "message": "client_order_id must be unique"})

    def reject(order):
        raise APIError(err)

    monkeypatch.setattr(b.trading, "submit_order", reject)
    with pytest.raises(DuplicateOrder):
        b.market_buy("AAPL", 5_000.0, client_order_id="aria-2026-12-08-AAPL-buy")


def test_real_broker_reraises_other_alpaca_errors(cfg, monkeypatch):
    cfg["_keys"] = {"alpaca_key": "PKTEST", "alpaca_secret": "s", "anthropic_key": ""}
    b = Broker(cfg)

    def reject(order):
        raise APIError(json.dumps({"code": 40310000, "message": "insufficient buying power"}))

    monkeypatch.setattr(b.trading, "submit_order", reject)
    with pytest.raises(APIError):
        b.market_buy("AAPL", 5_000.0, client_order_id="x")


def test_market_today_is_new_york_date():
    assert broker_mod.MARKET_TZ.key == "America/New_York"
