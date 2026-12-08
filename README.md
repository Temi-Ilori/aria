# AI Trader (Alpaca, paper-first)

A live-trading-capable stock/ETF bot that starts in **paper mode**. It combines
technical indicators (the deterministic core) with an optional LLM news/sentiment
overlay, and routes every signal through a hard risk manager before any order
reaches the broker.

## Design principles

1. **Paper first, always.** `live: false` in config is the default. Going live is a
   one-flag change *after* you've watched it behave.
2. **The LLM never pulls the trigger.** Technical signals decide entries/exits. The
   LLM can only *veto* or *dampen* a trade via sentiment — it cannot create one.
3. **The risk manager can veto anything.** Max position size, max open positions,
   daily loss limit, and a kill switch sit between signals and execution.
4. **Everything is logged.** Every signal, veto, and order goes to `trades.db`.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then fill in keys
```

Get free paper-trading keys at https://alpaca.markets (Paper Trading section).
The LLM overlay is optional — leave the Anthropic key blank to disable it.

## Run

```bash
# Start the dashboard (also runs the trading loop in the background)
python -m dashboard.app
# open http://localhost:5000
```

If port 5000 is already in use:

```bash
PORT=5001 python -m dashboard.app
```

## Backtest And Journal

```bash
python -m backtest.run
python -m trader.journal
```

The journal command writes `journal/YYYY-MM-DD.md` from the logged signals,
orders, vetos, errors, and latest portfolio state.

## Always-On Mode On macOS

```bash
scripts/install_launch_agents.sh
```

This installs two user LaunchAgents:

- `com.temiilori.ai-trader.dashboard`: keeps the dashboard/trading loop running
  at `http://127.0.0.1:5001`.
- `com.temiilori.ai-trader.journal`: writes a compact daily journal file at
  `journal/YYYY-MM-DD.md`.

To remove them:

```bash
scripts/uninstall_launch_agents.sh
```

## Going live (later, deliberately)

Only after weeks of paper results you trust:
1. Swap your paper keys for live keys in `.env`.
2. Set `live: true` in `config.yaml`.
3. Keep the risk caps small at first.

There is no warranty here. You can lose money. Read the code before you fund it.
