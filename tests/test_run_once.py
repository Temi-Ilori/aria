"""trader.run_once: the CronJob entry point and its exit codes."""
from __future__ import annotations

from conftest import uptrend_bars

from trader import run_once


def test_market_closed_exits_0_without_trading(engine, broker):
    broker.is_open = False
    for s in engine.symbols:
        broker.bars[s] = uptrend_bars()
    assert run_once.main(engine) == 0
    assert broker.orders == []


def test_normal_day_trades_and_exits_0(engine, broker):
    engine.symbols = ["AAPL"]
    broker.bars["AAPL"] = uptrend_bars()
    assert run_once.main(engine) == 0
    assert len(broker.orders) == 1


def test_symbol_error_exits_1_so_cronjob_retries(engine, broker):
    engine.symbols = ["AAPL"]

    def boom(symbol, lookback):
        raise ConnectionError("reset by peer")

    broker.daily_bars = boom
    assert run_once.main(engine) == 1


def test_retry_after_failure_only_redoes_failed_symbols(engine, broker):
    engine.symbols = ["AAPL", "MSFT"]
    broker.bars["AAPL"] = uptrend_bars()
    real = broker.daily_bars

    def msft_fails(symbol, lookback):
        if symbol == "MSFT":
            raise ConnectionError("reset by peer")
        return real(symbol, lookback)

    broker.daily_bars = msft_fails
    assert run_once.main(engine) == 1          # MSFT failed
    broker.daily_bars = real
    broker.bars["MSFT"] = uptrend_bars()
    assert run_once.main(engine) == 0          # retry: MSFT only
    assert sorted(o["symbol"] for o in broker.orders) == ["AAPL", "MSFT"]


def test_missing_keys_exits_2(monkeypatch):
    monkeypatch.setenv("ALPACA_PAPER_KEY", "")
    monkeypatch.setenv("ALPACA_API_KEY", "")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "")
    assert run_once.main() == 2
