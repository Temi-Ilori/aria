"""Engine: signal -> risk check -> order, driven by a fake broker.

Each test sets up the fake broker's world (prices, account, positions),
runs one tick, and checks which orders the engine placed.
"""
from __future__ import annotations

import pytest
from conftest import downtrend_bars, uptrend_bars

from trader.store import recent_events

pytestmark = pytest.mark.risk


def only(engine, symbol):
    """Restrict the engine to one symbol to keep tests readable."""
    engine.symbols = [symbol]


def buys(broker):
    return [o for o in broker.orders if o["side"] == "BUY"]


def sells(broker):
    return [o for o in broker.orders if o["side"] == "SELL"]


def test_buy_signal_places_one_5pct_order(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    engine.tick()
    assert len(buys(broker)) == 1
    assert buys(broker)[0]["notional"] == 5_000.0


def test_no_orders_when_market_closed(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    broker.is_open = False
    engine.tick()
    assert broker.orders == []


def test_each_symbol_evaluated_once_per_day(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    engine.tick()
    engine.tick()
    engine.tick()
    assert len(buys(broker)) == 1


def test_no_buy_when_already_holding(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    broker.positions_data = {"AAPL": {"qty": 10.0, "market_value": 5_000.0}}
    engine.tick()
    assert buys(broker) == []


def test_no_order_while_one_is_pending(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    broker.pending = {"AAPL"}
    engine.tick()
    assert broker.orders == []


def test_buy_vetoed_at_max_open_positions(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    broker.positions_data = {s: {"qty": 1.0, "market_value": 1_000.0} for s in "ABCD"}
    engine.tick()
    assert buys(broker) == []
    assert any(e["kind"] == "veto" and "max open positions" in e["detail"]
               for e in recent_events())


def test_kill_switch_blocks_new_buys(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars()
    engine.risk.kill_switch_tripped({"equity": 100_000.0})  # anchor the day at 100k
    broker.account_data.update(equity=96_000.0, cash=96_000.0)  # down 4%
    engine.tick()
    assert buys(broker) == []


def test_sell_signal_closes_held_position(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = downtrend_bars()
    broker.positions_data = {"AAPL": {"qty": 10.0, "market_value": 5_000.0}}
    engine.tick()
    assert len(sells(broker)) == 1


def test_sell_signal_without_position_does_nothing(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = downtrend_bars()
    engine.tick()
    assert broker.orders == []


def test_not_enough_bars_means_no_trade(engine, broker):
    only(engine, "AAPL")
    broker.bars["AAPL"] = uptrend_bars(n=30)  # slow MA needs 50+
    engine.tick()
    assert broker.orders == []


def test_engine_never_exceeds_caps_across_all_symbols(engine, broker):
    """Every symbol signals BUY at once. Each order must be 5% of equity,
    and no more orders than max_open_positions allows."""
    for s in engine.symbols:
        broker.bars[s] = uptrend_bars()
    engine.tick()
    assert len(buys(broker)) <= engine.risk.max_open_positions
    for o in buys(broker):
        assert o["notional"] <= 100_000.0 * engine.risk.max_position_pct
