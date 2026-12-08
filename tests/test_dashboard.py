"""Dashboard: read-only API plus Kubernetes health endpoints."""
from __future__ import annotations

import pytest

from dashboard.app import create_app
from trader import store


@pytest.fixture
def client(cfg):
    return create_app(cfg).test_client()


def test_index_renders(client):
    r = client.get("/")
    assert r.status_code == 200 and b"ARIA" in r.data


def test_healthz_is_ok_even_if_database_is_down(client, monkeypatch):
    monkeypatch.setattr(store, "ping", lambda: False)
    assert client.get("/healthz").status_code == 200


def test_readyz_reflects_database(client, monkeypatch):
    assert client.get("/readyz").status_code == 200
    monkeypatch.setattr(store, "ping", lambda: False)
    assert client.get("/readyz").status_code == 503


def test_api_state_reads_what_the_trader_wrote(client):
    store.set_state("last_account", {"equity": 101_000.0, "cash": 90_000.0})
    store.set_state("equity_anchor", {"date": "2026-12-08", "equity": 100_000.0})
    store.log_event("order", "AAPL", {"side": "BUY"})
    s = client.get("/api/state").get_json()
    assert s["mode"] == "paper"
    assert s["day_pl"] == 1_000.0
    assert s["events"][0]["symbol"] == "AAPL"
    assert s["risk"]["max_position_pct"] == 0.10


def test_journal_and_backtests_endpoints(client):
    assert client.get("/api/journal").get_json() == {"day": None, "markdown": None}
    store.save_journal("2026-12-08", "# hi")
    assert client.get("/api/journal").get_json()["markdown"] == "# hi"
    assert client.get("/api/backtests").get_json() == []


@pytest.mark.parametrize("path", ["/api/tick", "/api/pause", "/api/resume"])
def test_control_endpoints_are_gone(client, path):
    assert client.post(path).status_code in (404, 405)
