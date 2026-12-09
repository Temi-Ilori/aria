"""Deterministic synthetic price histories for CI and tests.

No randomness: prices are built from trends plus overlapping sine waves, so
the same scenario produces the same bars on every machine, every run. That
makes the CI backtest gate reproducible and lets it run without API keys.

Scenarios (use the name as the symbol):
  uptrend    steady climb with wiggles     -> strategy should trade
  downtrend  steady fall                   -> strategy should stay out / exit
  crash      rally, then a 60% collapse    -> losses bounded by position cap
  chop       sideways noise, no trend      -> no runaway trading

  python -m backtest.run --data synthetic                # all scenarios
  python -m backtest.run --data synthetic --symbol crash
"""
from __future__ import annotations

import math

import pandas as pd

TRADING_DAYS = 252


def _wiggle(i: int) -> float:
    """Pseudo-noise from three incommensurate sine waves (deterministic)."""
    return (0.6 * math.sin(i / 2.3) + 0.3 * math.sin(i / 5.7 + 1.0)
            + 0.15 * math.sin(i / 13.1 + 2.0))


def _uptrend(n: int) -> list[float]:
    return [100 * (1 + 0.0008) ** i * (1 + 0.012 * _wiggle(i)) for i in range(n)]


def _downtrend(n: int) -> list[float]:
    return [100 * (1 - 0.0008) ** i * (1 + 0.012 * _wiggle(i)) for i in range(n)]


def _crash(n: int) -> list[float]:
    rally_end, crash_len = int(n * 0.6), 20
    out = []
    for i in range(n):
        base = 100 * (1 + 0.0010) ** min(i, rally_end)
        if i > rally_end:
            # Fall 60% over crash_len days, then stay down.
            frac = min(i - rally_end, crash_len) / crash_len
            base *= 1 - 0.6 * frac
        out.append(base * (1 + 0.010 * _wiggle(i)))
    return out


def _chop(n: int) -> list[float]:
    return [100 * (1 + 0.04 * math.sin(i / 9.0) + 0.015 * _wiggle(i)) for i in range(n)]


SCENARIOS = {
    "uptrend": _uptrend,
    "downtrend": _downtrend,
    "crash": _crash,
    "chop": _chop,
}


def bars(scenario: str, years: int = 3) -> pd.DataFrame:
    """Daily bars with 'open' and 'close' columns for a named scenario."""
    if scenario not in SCENARIOS:
        raise KeyError(f"unknown synthetic scenario {scenario!r}; "
                       f"choose from {sorted(SCENARIOS)}")
    closes = SCENARIOS[scenario](years * TRADING_DAYS)
    # Open = previous close with a tiny deterministic gap.
    opens = [closes[0]] + [c * (1 + 0.002 * math.sin(i * 1.7))
                           for i, c in enumerate(closes[:-1], start=1)]
    return pd.DataFrame({"open": opens, "close": closes})
