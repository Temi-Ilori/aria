"""backtest.run as a job: saves results, sets exit codes."""
from __future__ import annotations

from conftest import uptrend_bars

import backtest.run as bt
from trader import store


def fake_bars(symbol, years, cfg, data="auto"):
    df = uptrend_bars(300)
    df["open"] = df["close"]
    return df, "synthetic"


def test_results_saved_with_run_id(monkeypatch):
    monkeypatch.setattr(bt, "get_bars", fake_bars)
    assert bt.main(["--symbol", "SPY", "--run-id", "job-1", "--strategy", "v2"]) == 0
    [row] = store.recent_backtest_results()
    assert (row["run_id"], row["symbol"], row["strategy"], row["data_source"]) == \
        ("job-1", "SPY", "v2", "synthetic")


def test_no_save_writes_nothing(monkeypatch):
    monkeypatch.setattr(bt, "get_bars", fake_bars)
    assert bt.main(["--symbol", "SPY", "--no-save"]) == 0
    assert store.recent_backtest_results() == []


def test_no_data_exits_1(monkeypatch):
    def no_data(symbol, years, cfg, data="auto"):
        raise FileNotFoundError("no CSV")
    monkeypatch.setattr(bt, "get_bars", no_data)
    assert bt.main(["--symbol", "SPY"]) == 1
