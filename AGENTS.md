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

- Keep `live: false` unless the user explicitly asks to discuss live mode.
- Do not print secrets from `.env`.
- Do not overwrite `.env` or `trades.db`.
- Treat backtest results as evidence to inspect, not as proof of future returns.

## Useful Commands

```bash
python3 -m dashboard.app
PORT=5001 python3 -m dashboard.app
python3 -m backtest.run
python3 -m trader.journal
```

## Architecture Notes

- `trader/engine.py`: orchestrates account, positions, technical signals, risk,
  optional LLM sentiment, orders, and event logging.
- `trader/risk.py`: hard risk gates.
- `trader/store.py`: SQLite events and state.
- `trader/journal.py`: converts logged events into daily markdown.
- `backtest/run.py`: tests the same technical strategy against historical data.
