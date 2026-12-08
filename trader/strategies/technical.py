"""Deterministic technical signal core. This decides entries and exits.

Signal = MA crossover gated by RSI:
  BUY  when fast MA crosses above slow MA AND RSI is not overbought
  SELL when fast MA crosses below slow MA OR  RSI is overbought
Otherwise HOLD.

Signal v2 = trend state gated by RSI:
  BUY  when fast MA is above slow MA, price is above slow MA, and RSI is 40-65
  SELL when fast MA is below slow MA, price breaks below slow MA, or RSI is high
Otherwise HOLD.
"""
from __future__ import annotations

import math

import pandas as pd


def _rsi(close: pd.Series, period: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, 1e-9)
    return 100 - (100 / (1 + rs))


def compute_indicators(df: pd.DataFrame, p: dict) -> dict:
    close = df["close"]
    fast = close.rolling(p["fast_ma"]).mean()
    slow = close.rolling(p["slow_ma"]).mean()
    rsi = _rsi(close, p["rsi_period"])
    return {
        "price": float(close.iloc[-1]),
        "fast_ma": float(fast.iloc[-1]),
        "slow_ma": float(slow.iloc[-1]),
        "fast_ma_prev": float(fast.iloc[-2]),
        "slow_ma_prev": float(slow.iloc[-2]),
        "rsi": float(rsi.iloc[-1]),
    }


def technical_signal(ind: dict, p: dict) -> str:
    # Never trade on incomplete data (not enough bars for an indicator).
    if any(isinstance(v, float) and math.isnan(v) for v in ind.values()):
        return "HOLD"
    crossed_up = (
        ind["fast_ma_prev"] <= ind["slow_ma_prev"]
        and ind["fast_ma"] > ind["slow_ma"]
    )
    crossed_down = (
        ind["fast_ma_prev"] >= ind["slow_ma_prev"]
        and ind["fast_ma"] < ind["slow_ma"]
    )
    if crossed_up and p["rsi_oversold"] <= ind["rsi"] < p["rsi_overbought"]:
        return "BUY"
    if crossed_down or ind["rsi"] >= p["rsi_overbought"]:
        return "SELL"
    return "HOLD"


def technical_signal_v2(ind: dict, p: dict) -> str:
    # Never trade on incomplete data (not enough bars for an indicator).
    if any(isinstance(v, float) and math.isnan(v) for v in ind.values()):
        return "HOLD"
    if (
        ind["fast_ma"] > ind["slow_ma"]
        and ind["price"] > ind["slow_ma"]
        and 40 <= ind["rsi"] <= 65
    ):
        return "BUY"
    if (
        ind["fast_ma"] < ind["slow_ma"]
        or ind["price"] < ind["slow_ma"] * 0.98
        or ind["rsi"] >= 75
    ):
        return "SELL"
    return "HOLD"
