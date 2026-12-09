"""RiskManager: the hard limits that sit between a signal and an order.

Limits under test (from config.yaml):
  order_notional_pct  0.05  each buy is 5% of equity
  max_position_pct    0.10  never more than 10% of equity in one symbol
  max_open_positions  4
  max_daily_loss_pct  0.03  kill switch: no new buys once down 3% on the day
  allow_shorting      false
"""
from __future__ import annotations

from datetime import date

import pytest

from trader.risk import RiskManager

pytestmark = pytest.mark.risk

ACCOUNT = {"equity": 100_000.0, "cash": 100_000.0}


def pos(value: float, qty: float = 10.0) -> dict:
    return {"qty": qty, "market_value": value}


def test_config_limits_are_what_the_readme_says(cfg):
    r = cfg["risk"]
    assert r["order_notional_pct"] == 0.05
    assert r["max_position_pct"] == 0.10
    assert r["max_open_positions"] == 4
    assert r["max_daily_loss_pct"] == 0.03
    assert r["allow_shorting"] is False


def test_buy_allowed_when_within_all_limits(cfg):
    ok, reason = RiskManager(cfg).check_buy("AAPL", ACCOUNT, {})
    assert ok, reason


def test_buy_size_is_5pct_of_equity(cfg):
    assert RiskManager(cfg).buy_notional(ACCOUNT) == 5_000.0


def test_buy_blocked_at_max_open_positions(cfg):
    held = {s: pos(1_000) for s in ["A", "B", "C", "D"]}
    ok, reason = RiskManager(cfg).check_buy("AAPL", ACCOUNT, held)
    assert not ok and "max open positions" in reason


def test_buy_blocked_when_position_would_exceed_10pct(cfg):
    # 6% already held + 5% new order = 11% > 10% cap
    ok, reason = RiskManager(cfg).check_buy("AAPL", ACCOUNT, {"AAPL": pos(6_000)})
    assert not ok and "max position size" in reason


def test_buy_allowed_right_at_10pct(cfg):
    # 5% held + 5% new = exactly 10%: allowed
    ok, _ = RiskManager(cfg).check_buy("AAPL", ACCOUNT, {"AAPL": pos(5_000)})
    assert ok


def test_buy_blocked_without_enough_cash(cfg):
    ok, reason = RiskManager(cfg).check_buy("AAPL", {"equity": 100_000.0, "cash": 4_999.0}, {})
    assert not ok and "insufficient cash" in reason


def test_kill_switch_trips_at_3pct_daily_loss(cfg):
    rm = RiskManager(cfg)
    assert not rm.kill_switch_tripped({"equity": 100_000.0})  # sets today's anchor
    assert not rm.kill_switch_tripped({"equity": 97_100.0})   # -2.9%
    assert rm.kill_switch_tripped({"equity": 97_000.0})       # -3.0%


def test_kill_switch_blocks_buys(cfg):
    rm = RiskManager(cfg)
    rm.kill_switch_tripped({"equity": 100_000.0})
    ok, reason = rm.check_buy("AAPL", {"equity": 96_000.0, "cash": 96_000.0}, {})
    assert not ok and "kill switch" in reason


def test_sell_blocked_without_position_since_shorting_disabled(cfg):
    ok, reason = RiskManager(cfg).check_sell("AAPL", {})
    assert not ok and "shorting disabled" in reason


def test_sell_allowed_with_position(cfg):
    ok, _ = RiskManager(cfg).check_sell("AAPL", {"AAPL": pos(5_000)})
    assert ok


def test_kill_switch_day_is_the_new_york_trading_date(cfg, monkeypatch):
    """The daily anchor resets on the exchange's date, not the server's."""
    import trader.risk as risk_mod
    from trader.store import get_state

    monkeypatch.setattr(risk_mod, "market_today", lambda: date(2026, 12, 7))
    rm = RiskManager(cfg)
    rm.kill_switch_tripped({"equity": 100_000.0})
    assert get_state("equity_anchor") == {"date": "2026-12-07", "equity": 100_000.0}

    # Same NY day: anchor is kept, so a 4% drop trips the switch.
    assert rm.kill_switch_tripped({"equity": 96_000.0})

    # Next NY day: anchor resets to the new morning equity.
    monkeypatch.setattr(risk_mod, "market_today", lambda: date(2026, 12, 8))
    assert not rm.kill_switch_tripped({"equity": 96_000.0})
