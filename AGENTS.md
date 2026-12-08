# AI Trader Agent Guide

Use this file as the local operating guide for coding agents working in this
repo.

## Mission

Build a paper-first trading assistant with a strong audit trail:

- Research and technical signals are visible.
- Risk checks are deterministic.
- Orders are logged.
- Daily journals summarize what happened and why.

## Safety

- ARIA is paper-only: `live` must stay `false` (the code refuses anything else).
- Do not print secrets from `.env`.
- Do not overwrite `.env` or `trades.db`. Tests use their own temporary database.
- Treat backtest results as evidence to inspect, not as proof of future returns.

## Useful Commands

```bash
python -m trader.run_once
python -m dashboard.app
python -m backtest.run
python -m trader.journal
ruff check . && pytest
```

## Architecture Notes

- `trader/engine.py`: orchestrates account, positions, technical signals, risk,
  optional LLM sentiment, orders, and event logging.
- `trader/risk.py`: hard risk gates.
- `trader/store.py`: events, state, journals, backtest results (Postgres via
  `DATABASE_URL`, SQLite fallback).
- `trader/run_once.py`: one trading pass then exit (the CronJob entry point).
- `trader/journal.py`: converts logged events into daily markdown in the DB.
- `dashboard/app.py`: read-only Flask app with `/healthz` and `/readyz`.
- `backtest/run.py`: tests the same technical strategy against historical data.
