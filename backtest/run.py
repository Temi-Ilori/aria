"""Backtester for the same strategy the live engine uses.

It reuses trader.strategies.technical so what you test is exactly what trades.
Walks one bar at a time with NO lookahead: at bar i it only sees bars[:i+1],
decides on the close of bar i, and fills at the OPEN of bar i+1 (realistic -
you can't trade on a close you haven't seen yet). Models slippage, enforces the
same position cap, and benchmarks against buy-and-hold.

Live parity: the engine (trader/engine.py) follows the same rules - decides
once per day on completed bars, acts at the session open, takes one entry of
order_notional_pct per symbol (no adding), and SELL only closes a held
position. Not modelled here: the LLM news veto and the daily-loss kill switch.

Data source: Alpaca daily bars (needs your keys in .env). If keys are absent it
falls back to a local CSV per symbol at data/<SYMBOL>.csv with a 'close' column
(and optionally 'open').

Usage:
  python3 -m backtest.run                 # uses config.yaml symbols + strategy
  python3 -m backtest.run --years 5 --symbol SPY
  python3 -m backtest.run --strategy v2   # compare the trend-state signal
"""
from __future__ import annotations

import argparse
import math
import os
import statistics
from datetime import datetime, timedelta, timezone

import pandas as pd

from trader.config import base_dir, load_config
from trader.strategies.technical import (
    compute_indicators,
    technical_signal,
    technical_signal_v2,
)


# ---------- data ----------
def load_bars_alpaca(symbol: str, years: int, keys: dict) -> pd.DataFrame:
    from alpaca.data.enums import Adjustment
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    client = StockHistoricalDataClient(keys["alpaca_key"], keys["alpaca_secret"])
    start = datetime.now(timezone.utc) - timedelta(days=int(years * 365.25) + 10)
    req = StockBarsRequest(
        symbol_or_symbols=symbol, timeframe=TimeFrame.Day, start=start,
        adjustment=Adjustment.ALL,  # split/dividend-adjusted prices
    )
    df = client.get_stock_bars(req).df
    if df.empty:
        return df
    if "symbol" in df.index.names:
        df = df.xs(symbol, level="symbol")
    return df.reset_index()[["timestamp", "open", "close"]]


def load_bars_csv(symbol: str) -> pd.DataFrame:
    path = os.path.join(base_dir(), "data", f"{symbol}.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"No Alpaca keys and no CSV at {path}. "
            f"Add keys to .env or drop a CSV with a 'close' column there."
        )
    df = pd.read_csv(path)
    df.columns = [c.lower() for c in df.columns]
    if "open" not in df.columns:
        df["open"] = df["close"]
    return df[["open", "close"]]


def get_bars(symbol: str, years: int, cfg: dict) -> pd.DataFrame:
    keys = cfg["_keys"]
    if keys.get("alpaca_key") and keys.get("alpaca_secret"):
        try:
            return load_bars_alpaca(symbol, years, keys)
        except Exception as e:
            print(f"  (Alpaca fetch failed: {e}; trying local CSV)")
    return load_bars_csv(symbol)


# ---------- engine ----------
def signal_function(strategy_name: str):
    if strategy_name == "v2":
        return technical_signal_v2
    if strategy_name != "v1":
        raise ValueError(f"unknown strategy version: {strategy_name}")
    return technical_signal


def backtest_symbol(
    symbol,
    df,
    sp,
    risk,
    signal_func,
    starting_cash=100_000.0,
    slippage_bps=5,
):
    """Single-symbol long-only backtest. Returns a result dict."""
    cash = starting_cash
    shares = 0.0
    equity_curve = []
    trades = []
    entry_price = None
    slip = slippage_bps / 10_000.0

    need = sp["slow_ma"] + 2
    closes = df["close"].reset_index(drop=True)
    opens = df["open"].reset_index(drop=True)

    for i in range(len(df) - 1):
        window = closes.iloc[: i + 1]
        if len(window) < need:
            equity_curve.append(cash + shares * closes.iloc[i])
            continue

        ind = compute_indicators(pd.DataFrame({"close": window}), sp)
        sig = signal_func(ind, sp)
        fill = opens.iloc[i + 1]  # fill next bar's open (no lookahead)

        # Mirror live engine: size orders against current equity, not starting cash
        current_equity = cash + shares * closes.iloc[i]
        order_value = current_equity * risk["order_notional_pct"]
        max_pos_value = current_equity * risk["max_position_pct"]

        if sig == "BUY" and shares == 0:
            buy_price = fill * (1 + slip)
            spend = min(order_value, cash, max_pos_value)
            if spend > 0:
                qty = spend / buy_price
                shares += qty
                cash -= qty * buy_price
                entry_price = buy_price

        elif sig == "SELL" and shares > 0:
            sell_price = fill * (1 - slip)
            cash += shares * sell_price
            trades.append((sell_price - entry_price) / entry_price)
            shares = 0.0
            entry_price = None

        equity_curve.append(cash + shares * closes.iloc[i])

    # close any open position at the last close
    final_close = closes.iloc[-1]
    if shares > 0:
        cash += shares * final_close
        trades.append((final_close - entry_price) / entry_price)
        shares = 0.0
    equity_curve.append(cash)

    return summarize(symbol, equity_curve, trades, closes, starting_cash)


def summarize(symbol, equity_curve, trades, closes, starting_cash):
    eq = pd.Series(equity_curve)
    total_return = eq.iloc[-1] / starting_cash - 1

    # max drawdown
    running_max = eq.cummax()
    drawdown = (eq - running_max) / running_max
    max_dd = drawdown.min()

    # daily returns -> annualized Sharpe (rf=0)
    rets = eq.pct_change().dropna()
    if len(rets) > 1 and rets.std() > 0:
        sharpe = (rets.mean() / rets.std()) * math.sqrt(252)
    else:
        sharpe = 0.0

    wins = [t for t in trades if t > 0]
    win_rate = len(wins) / len(trades) if trades else 0.0
    avg_trade = statistics.mean(trades) if trades else 0.0

    # buy & hold benchmark over same window
    bh_return = closes.iloc[-1] / closes.iloc[0] - 1

    return {
        "symbol": symbol,
        "bars": len(closes),
        "total_return": total_return,
        "buy_hold_return": bh_return,
        "max_drawdown": max_dd,
        "sharpe": sharpe,
        "num_trades": len(trades),
        "win_rate": win_rate,
        "avg_trade": avg_trade,
        "final_equity": eq.iloc[-1],
    }


def fmt_pct(x):
    return f"{x * 100:+.2f}%"


def print_report(results, years, strategy_name):
    print("\n" + "=" * 72)
    labels = {
        "v1": "MA crossover + RSI",
        "v2": "trend state + RSI",
    }
    print(f"BACKTEST  ·  {years}y daily  ·  strategy: {labels[strategy_name]}")
    print("=" * 72)
    header = (
        f"{'SYM':<6}{'Return':>11}{'Buy&Hold':>11}{'MaxDD':>10}"
        f"{'Sharpe':>9}{'Trades':>8}{'Win%':>7}"
    )
    print(header)
    print("-" * 72)
    for r in results:
        print(
            f"{r['symbol']:<6}"
            f"{fmt_pct(r['total_return']):>11}"
            f"{fmt_pct(r['buy_hold_return']):>11}"
            f"{fmt_pct(r['max_drawdown']):>10}"
            f"{r['sharpe']:>9.2f}"
            f"{r['num_trades']:>8}"
            f"{r['win_rate'] * 100:>6.0f}%"
        )
    print("-" * 72)
    print("Reading it: 'Return' is the strategy. 'Buy&Hold' is doing nothing but")
    print("holding the stock over the same period. If the strategy can't beat")
    print("Buy&Hold (and survive the drawdown), it has no edge worth risking money on.")
    print("=" * 72 + "\n")


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="single symbol; default = all in config.yaml",
    )
    ap.add_argument("--cash", type=float, default=100_000.0)
    ap.add_argument(
        "--strategy",
        choices=["v1", "v2"],
        default=None,
        help="signal formula to test; default = strategy.version in config.yaml",
    )
    args = ap.parse_args()

    symbols = [args.symbol] if args.symbol else cfg["symbols"]
    sp = cfg["strategy"]
    risk = cfg["risk"]
    strategy_name = args.strategy or sp.get("version", "v1")
    signal_func = signal_function(strategy_name)

    results = []
    for sym in symbols:
        print(f"Fetching {sym} ...")
        try:
            df = get_bars(sym, args.years, cfg)
        except Exception as e:
            print(f"  skip {sym}: {e}")
            continue
        if df.empty or len(df) < sp["slow_ma"] + 5:
            print(f"  skip {sym}: not enough data")
            continue
        results.append(backtest_symbol(sym, df, sp, risk, signal_func, args.cash))

    if results:
        print_report(results, args.years, strategy_name)
    else:
        print("No results. Add Alpaca keys to .env or CSVs under data/.")


if __name__ == "__main__":
    main()
