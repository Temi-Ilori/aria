"""CI risk gate: run the real backtester over deterministic scenarios and
check that the strategy works and the risk caps hold.

Fails the PR if the strategy stops trading, if any entry exceeds the order
size or position cap, or if a crash causes losses beyond the position cap.
"""
from __future__ import annotations

import math

import pytest

from backtest import synthetic
from backtest.run import backtest_symbol, signal_function

pytestmark = pytest.mark.risk

YEARS = 3
EPS = 1e-9


def run(cfg, scenario, strategy):
    return backtest_symbol(scenario, synthetic.bars(scenario, YEARS), cfg["strategy"],
                           cfg["risk"], signal_function(strategy))


@pytest.mark.parametrize("strategy", ["v1", "v2"])
@pytest.mark.parametrize("scenario", sorted(synthetic.SCENARIOS))
def test_no_entry_exceeds_order_size_or_position_cap(cfg, scenario, strategy):
    r = run(cfg, scenario, strategy)
    risk = cfg["risk"]
    assert r["max_entry_exposure"] <= risk["order_notional_pct"] + EPS
    assert r["max_entry_exposure"] <= risk["max_position_pct"] + EPS
    assert math.isfinite(r["final_equity"]) and r["final_equity"] > 0


@pytest.mark.parametrize("strategy", ["v1", "v2"])
def test_crash_losses_bounded_by_position_cap(cfg, strategy):
    bars = synthetic.bars("crash", YEARS)["close"]
    buy_hold_drawdown = ((bars - bars.cummax()) / bars.cummax()).min()
    assert buy_hold_drawdown < -0.5  # the scenario really is a crash
    r = run(cfg, "crash", strategy)
    assert r["max_drawdown"] >= -cfg["risk"]["max_position_pct"]


def test_active_strategy_still_trades_in_an_uptrend(cfg):
    r = run(cfg, "uptrend", cfg["strategy"]["version"])
    assert r["num_trades"] >= 1, "strategy produced no trades: signal logic may be broken"


def test_active_strategy_stays_out_of_a_downtrend(cfg):
    r = run(cfg, "downtrend", cfg["strategy"]["version"])
    assert r["total_return"] >= -cfg["risk"]["max_position_pct"]


def test_backtest_is_deterministic(cfg):
    v = cfg["strategy"]["version"]
    assert run(cfg, "chop", v) == run(cfg, "chop", v)
