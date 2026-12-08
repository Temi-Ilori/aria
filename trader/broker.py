from __future__ import annotations
"""Thin wrapper over alpaca-py. Paper trading only, by design."""
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetOrdersRequest
from alpaca.trading.enums import OrderSide, TimeInForce, QueryOrderStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import Adjustment

MARKET_TZ = ZoneInfo("America/New_York")

# Network hiccups ("Connection reset by peer", timeouts) are common and
# harmless for read-only calls, so those are retried with a short backoff.
_TRANSIENT = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    ConnectionError,
    TimeoutError,
)


def _retry(fn, *args, attempts: int = 3, base_delay: float = 1.0, **kwargs):
    for i in range(attempts):
        try:
            return fn(*args, **kwargs)
        except _TRANSIENT:
            if i == attempts - 1:
                raise
            time.sleep(base_delay * 2 ** i)


def market_today():
    """Current calendar date in the exchange's timezone."""
    return datetime.now(MARKET_TZ).date()


class Broker:
    def __init__(self, cfg: dict):
        keys = cfg["_keys"]
        # Paper-only: this is hardcoded on purpose and never read from config.
        self.live = False
        self.enabled = bool(keys["alpaca_key"] and keys["alpaca_secret"])
        if not self.enabled:
            self.trading = None
            self.data = None
            return
        self.trading = TradingClient(
            keys["alpaca_key"], keys["alpaca_secret"], paper=True
        )
        self.data = StockHistoricalDataClient(
            keys["alpaca_key"], keys["alpaca_secret"]
        )

    # ---- account ----
    def account(self):
        if not self.enabled:
            return {}
        a = _retry(self.trading.get_account)
        return {
            "equity": float(a.equity),
            "cash": float(a.cash),
            "buying_power": float(a.buying_power),
            "last_equity": float(a.last_equity),
        }

    def positions(self):
        if not self.enabled:
            return {}
        out = {}
        for p in _retry(self.trading.get_all_positions):
            out[p.symbol] = {
                "qty": float(p.qty),
                "avg_entry": float(p.avg_entry_price),
                "market_value": float(p.market_value),
                "unrealized_pl": float(p.unrealized_pl),
                "unrealized_plpc": float(p.unrealized_plpc),
            }
        return out

    def open_order_symbols(self) -> set[str]:
        """Symbols with an order that has been sent but not yet filled.

        Pending orders don't show up in positions, so without this check the
        engine would keep re-buying a symbol whose first order hasn't filled.
        """
        if not self.enabled:
            return set()
        req = GetOrdersRequest(status=QueryOrderStatus.OPEN)
        return {o.symbol for o in _retry(self.trading.get_orders, filter=req)}

    def market_open(self) -> bool:
        if not self.enabled:
            return False
        return bool(_retry(self.trading.get_clock).is_open)

    # ---- data ----
    def daily_bars(self, symbol: str, lookback: int):
        """Completed daily bars only (today's still-forming bar is dropped),
        matching the backtest, which decides on finished closes."""
        start = datetime.now(timezone.utc) - timedelta(days=lookback * 2 + 10)
        req = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=TimeFrame.Day,
            start=start,
            adjustment=Adjustment.ALL,  # split/dividend-adjusted prices
        )
        df = _retry(self.data.get_stock_bars, req).df
        if df.empty:
            return df
        # multi-index (symbol, timestamp) -> just this symbol
        if "symbol" in df.index.names:
            df = df.xs(symbol, level="symbol")
        bar_dates = df.index.tz_convert(MARKET_TZ).date
        df = df[bar_dates < market_today()]
        return df.tail(lookback)

    # ---- execution ----
    # Orders are NOT retried: if the connection drops mid-submit we can't tell
    # whether the order went through, and resending could double-buy.
    def market_buy(self, symbol: str, notional: float):
        order = MarketOrderRequest(
            symbol=symbol,
            notional=round(notional, 2),
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
        )
        return self.trading.submit_order(order)

    def market_sell_all(self, symbol: str):
        return self.trading.close_position(symbol)

    def market_sell_qty(self, symbol: str, qty: float):
        order = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.SELL,
            time_in_force=TimeInForce.DAY,
        )
        return self.trading.submit_order(order)
