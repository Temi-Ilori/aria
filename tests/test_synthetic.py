"""Synthetic scenarios must be deterministic and shaped as advertised."""
from __future__ import annotations

import pytest

import backtest.run as bt
from backtest import synthetic


@pytest.mark.parametrize("name", sorted(synthetic.SCENARIOS))
def test_scenarios_are_deterministic(name):
    a, b = synthetic.bars(name, 2), synthetic.bars(name, 2)
    assert a.equals(b)
    assert len(a) == 2 * synthetic.TRADING_DAYS
    assert (a["close"] > 0).all() and (a["open"] > 0).all()


def test_scenarios_have_the_advertised_shape():
    up, down, crash = (synthetic.bars(s, 3)["close"] for s in ("uptrend", "downtrend", "crash"))
    assert up.iloc[-1] > up.iloc[0] * 1.5
    assert down.iloc[-1] < down.iloc[0] * 0.7
    assert crash.min() < crash.max() * 0.5          # the crash is a >50% fall


def test_unknown_scenario_is_an_error():
    with pytest.raises(KeyError):
        synthetic.bars("moon")


def test_cli_synthetic_runs_all_scenarios_without_keys():
    assert bt.main(["--data", "synthetic", "--years", "2", "--run-id", "ci"]) == 0
    from trader import store
    rows = store.recent_backtest_results()
    assert {r["symbol"] for r in rows} == set(synthetic.SCENARIOS)
    assert {r["data_source"] for r in rows} == {"synthetic"}
