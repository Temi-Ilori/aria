"""Shared test fixtures.

Nothing here talks to Alpaca or Anthropic. API keys are blanked out, the
database is a throwaway SQLite file per test, and the broker is a fake that
records what it was asked to do.
"""
from __future__ import annotations

import copy
import math
import os

import pandas as pd
import pytest

from trader import store
from trader.broker import DuplicateOrder
from trader.config import load_config


# ---------- synthetic price series ----------
# Deterministic (no randomness), so every test run sees identical data.
def uptrend_bars(n: int = 120) -> pd.DataFrame:
    """Steady uptrend with gentle wiggles: strategy v2 says BUY."""
    return pd.DataFrame({"close": [100 + 0.15 * i + 2.0 * math.sin(i / 2.0) for i in range(n)]})


def downtrend_bars(n: int = 120) -> pd.DataFrame:
    """Steady downtrend: strategy v2 says SELL."""
    return pd.DataFrame({"close": [200 - 0.4 * i + 1.0 * math.sin(i / 2.0) for i in range(n)]})


# ---------- fake broker ----------
class FakeBroker:
    """Same interface as trader.broker.Broker, but in memory.

    Tests set `account`, `positions_data`, `bars`, `is_open` and `pending`,
    then inspect `orders` to see exactly what the engine tried to do.
    """

    def __init__(self):
        self.live = False
        self.enabled = True
        self.is_open = True
        self.account_data = {"equity": 100_000.0, "cash": 100_000.0,
                             "buying_power": 100_000.0, "last_equity": 100_000.0}
        self.positions_data: dict = {}
        self.pending: set[str] = set()
        self.bars: dict[str, pd.DataFrame] = {}
        self.orders: list[dict] = []

    def account(self):
        return dict(self.account_data)

    def positions(self):
        return copy.deepcopy(self.positions_data)

    def open_order_symbols(self):
        return set(self.pending)

    def market_open(self):
        return self.is_open

    def daily_bars(self, symbol, lookback):
        return self.bars.get(symbol, pd.DataFrame({"close": []}))

    # Like Alpaca, reject a client_order_id that was already used.
    def _accept(self, order):
        if any(o["client_order_id"] == order["client_order_id"] for o in self.orders):
            raise DuplicateOrder(order["client_order_id"])
        self.orders.append(order)

    def market_buy(self, symbol, notional, client_order_id):
        self._accept({"side": "BUY", "symbol": symbol, "notional": notional,
                      "client_order_id": client_order_id})

    def market_sell_all(self, symbol, qty, client_order_id):
        self._accept({"side": "SELL", "symbol": symbol, "qty": qty,
                      "client_order_id": client_order_id})


# ---------- fixtures ----------
@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Every test gets its own empty database.

    SQLite by default. Set TEST_DATABASE_URL to run the same suite against a
    real Postgres (CI does this); tables are wiped before each test.
    """
    url = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    store.reset_engine()
    store.metadata.drop_all(store.get_engine())
    store.init_db()
    yield
    store.reset_engine()


@pytest.fixture
def cfg():
    """The real config.yaml, with all API keys removed."""
    c = load_config()
    c["_keys"] = {"alpaca_key": "", "alpaca_secret": "", "anthropic_key": ""}
    c["live"] = False
    return c


@pytest.fixture
def broker():
    return FakeBroker()


@pytest.fixture
def engine(cfg, broker):
    from trader.engine import Engine
    e = Engine(cfg)
    e.broker = broker
    return e
