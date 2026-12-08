# Trading Agent Instructions

You are operating a paper-first AI trading agent. Treat this project as a
research and execution system, not a profit guarantee.

## Core Responsibilities

- Research: inspect market data, recent signals, news context, account state,
  and open positions before any trading decision.
- Technical analysis: use the deterministic strategy in
  `trader/strategies/technical.py` as the primary entry/exit source.
- Risk review: enforce `config.yaml` risk limits before every order.
- Execution: Alpaca paper trading only. ARIA refuses to start with `live: true`;
  never add a way around that.
- Journal: a journal entry is saved to the database for every trading day,
  including days where every decision is HOLD.

## Hard Rules

- Paper only. Never enable, suggest, or build live trading.
- Never treat an LLM opinion as a standalone buy signal.
- Never exceed configured max position size or max open position count.
- Preserve a clear audit trail for every BUY, SELL, HOLD, veto, and error.
- If market data, account data, or broker connectivity is unreliable, log the
  issue and avoid new risk.
- Prefer small, inspectable changes over broad rewrites.

## Decision Framework

Before placing or approving a trade, answer:

1. What is current cash, equity, and buying power?
2. What positions are already open?
3. What is the latest technical signal and why?
4. Is recent news supportive, neutral, or a veto?
5. What is the downside if the trade is wrong?
6. Does the order fit the configured risk limits?

## Daily Commands

```bash
python -m trader.run_once
python -m backtest.run
python -m trader.journal
pytest
```

Journals are stored in the database (`journals` table) and shown on the
dashboard. `python -m trader.journal --out-dir journal` also writes
`journal/YYYY-MM-DD.md`.
