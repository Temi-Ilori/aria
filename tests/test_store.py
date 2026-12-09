"""Storage layer. Runs on SQLite by default and on Postgres in CI."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from trader import store


def test_state_roundtrip_and_overwrite():
    store.set_state("k", {"a": 1})
    assert store.get_state("k") == {"a": 1}
    store.set_state("k", {"a": 2})  # upsert, not a duplicate-key error
    assert store.get_state("k") == {"a": 2}
    assert store.get_state("missing", "default") == "default"


def test_events_are_utc_iso_and_newest_first():
    store.log_event("info", None, "first")
    store.log_event("signal", "AAPL", {"signal": "BUY"})
    ev = store.recent_events()
    assert [e["kind"] for e in ev] == ["signal", "info"]
    assert datetime.fromisoformat(ev[0]["ts"]).utcoffset() == timedelta(0)
    assert ev[0]["detail"] == '{"signal": "BUY"}'


def test_events_between_filters_by_time():
    store.log_event("info", None, "now")
    now = datetime.now(timezone.utc)
    hour = timedelta(hours=1)
    assert len(store.events_between((now - hour).isoformat(), (now + hour).isoformat())) == 1
    assert store.events_between((now + hour).isoformat(), (now + 2 * hour).isoformat()) == []


def test_backtest_results_saved():
    result = {"symbol": "SPY", "bars": 500, "total_return": 0.12, "buy_hold_return": 0.2,
              "max_drawdown": -0.08, "sharpe": 1.1, "num_trades": 7, "win_rate": 0.57,
              "avg_trade": 0.015, "final_equity": 112_000.0}
    store.save_backtest_result("run-1", "v2", 5, "synthetic", result)
    [row] = store.recent_backtest_results()
    assert row["run_id"] == "run-1" and row["symbol"] == "SPY" and row["num_trades"] == 7


def test_journal_upsert():
    store.save_journal("2026-12-08", "# v1")
    store.save_journal("2026-12-08", "# v2")
    assert store.get_journal("2026-12-08") == "# v2"
    assert store.journal_days() == ["2026-12-08"]
    assert store.get_journal("2026-01-01") is None


def test_ping():
    assert store.ping()
