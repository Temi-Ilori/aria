# ARIA

[![CI](https://github.com/Temi-Ilori/aria/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Temi-Ilori/aria/actions/workflows/ci.yml)

A paper-trading stock bot built as separate services: a scheduled trader, a
read-only dashboard, a backtester, and Postgres. Technical indicators make
every decision, an optional LLM can only veto a buy, and a hard risk manager
sits between every signal and the broker.

> **Paper trading only.** ARIA refuses to start if `live` is set to anything
> but `false`, and the Alpaca client is hardcoded to the paper endpoint.
> There is no live mode to switch on.

## Architecture

```
                  ┌──────────────────────────┐
  CronJob 9:35 ET │ trader  (run_once)       │──► Alpaca paper API
  weekdays        │ clock → signals → risk   │──► Anthropic (optional veto)
                  │ → orders → journal       │
                  └────────────┬─────────────┘
                               │ writes
                               ▼
  ┌───────────────┐      ┌──────────┐      ┌────────────────────────┐
  │ dashboard     │─────►│ Postgres │◄─────│ backtester (Jobs)      │
  │ read-only UI  │ reads│ events,  │writes│ one per ticker/strategy│
  │ /healthz      │      │ state,   │      └────────────────────────┘
  │ /readyz       │      │ journals,│
  └───────────────┘      │ results  │
                         └──────────┘
```

| Service | Entry point | Runs as |
|---|---|---|
| trader | `python -m trader.run_once` | one pass then exit (CronJob) |
| dashboard | `gunicorn "dashboard.app:create_app()"` | always-on web server |
| backtester | `python -m backtest.run` | one-off job, results saved to DB |
| journal | `python -m trader.journal` | also runs at the end of each trader pass |

All services share one database chosen by `DATABASE_URL`
(`postgresql+psycopg://...`). If it's unset, a local SQLite file is used.

## Strategy and risk limits

**Strategy** (`trader/strategies/technical.py`, active version `v2`):
on completed daily bars, BUY when the 20-day MA is above the 50-day MA, price
is above the 50-day MA, and RSI(14) is between 40 and 65. SELL when the fast
MA drops below the slow MA, price breaks 2% below the slow MA, or RSI ≥ 75.
Each symbol is evaluated once per trading day. Universe: AAPL, MSFT, SPY, NVDA.

**LLM overlay** (optional): Claude scores recent headlines from −1 to 1. A
BUY is vetoed if the score is below −0.2. The LLM can never create a trade.

**Risk limits** (`config.yaml`, enforced in `trader/risk.py` before every order):

| Limit | Value | What it means |
|---|---|---|
| Order size | 5% of equity | every buy is 5% of current equity |
| Max position | 10% of equity | never more than 10% in one symbol |
| Max open positions | 4 | with the 10% cap, at most ~40% invested |
| Daily loss kill switch | 3% | no new buys once equity is down 3% from the first reading of the trading day (America/New_York date) |
| Shorting | disabled | SELL only closes a position you hold |

There is no separate cap on total spending per day; exposure is bounded by
the order size, position cap, and position count above.

**Duplicate-order protection:** every order carries a deterministic
`client_order_id` (`aria-<date>-<symbol>-<side>`). Alpaca rejects a reused ID,
so a retried run can never place the same order twice.

## Run with Docker (recommended)

Requires Docker Desktop (or any Docker with Compose v2).

```bash
cp .env.example .env
# edit .env: Alpaca PAPER keys, and a POSTGRES_PASSWORD
#   (letters/digits only; e.g. `openssl rand -hex 24`)

docker compose up -d --build     # Postgres + dashboard
open http://127.0.0.1:5000
```

The trader and backtester are jobs, not servers, so `up` doesn't start them.
Run them on demand:

```bash
docker compose run --rm trader                                   # one trading pass
docker compose run --rm backtester --symbol SPY --years 2        # saved to Postgres
docker compose logs -f dashboard                                 # JSON logs
docker compose down          # stop; data kept in the pgdata volume
docker compose down -v       # stop and delete the database
```

What compose sets up:

- **Postgres 17** with a `pg_isready` healthcheck. It isn't published to your
  machine; only containers on the compose network can reach it.
- **Dashboard** waits for Postgres to be *healthy*, not just started. It's
  bound to `127.0.0.1:5000` only and receives no API keys, just `DATABASE_URL`.
- **trader / backtester** load `.env` for the keys. They're in the `jobs`
  profile, so they only run when asked.
- All app containers run as a non-root user with a read-only filesystem, no
  Linux capabilities, and `no-new-privileges`.

### Images

One multi-stage `Dockerfile` builds three images (`--target`):

| Image | Contains | Pull size* | Runs |
|---|---|---|---|
| `aria-dashboard` | Flask, gunicorn, SQLAlchemy. **No broker or LLM SDKs** | ~64 MB | `gunicorn` on :8000 |
| `aria-trader` | strategy, alpaca-py, pandas, anthropic | ~115 MB | `python -m trader.run_once` |
| `aria-backtester` | trader image + `backtest/` | ~115 MB | `python -m backtest.run` |

\*compressed, per platform.

- Base image pinned by version **and** digest (`python:3.12.16-slim-trixie@sha256:…`).
- Dependencies are installed in separate build stages; final images copy only
  the finished virtualenv. Every package version is locked in
  `constraints.txt` (regenerate with `scripts/lock-deps.sh`).
- Runs as UID 10001; application code is owned by root and read-only.
- `.dockerignore` is an allowlist, so `.env`, `trades.db`, and `.git` never
  enter the build.

Multi-platform builds (amd64 for the cloud, arm64 for Apple Silicon) are
defined in `docker-bake.hcl`:

```bash
docker buildx bake -f docker-bake.hcl          # all three, both platforms
docker buildx bake -f docker-bake.hcl --load   # and load into local Docker
```

## Run on Kubernetes (kind)

The same images on a local Kubernetes cluster
([kind](https://kind.sigs.k8s.io) runs one inside Docker). Requires Docker,
`kind` and `kubectl`, plus a filled-in `.env`.

```bash
scripts/kind-up.sh                                      # cluster, images, secrets, deploy
kubectl -n aria port-forward svc/dashboard 8080:80      # http://127.0.0.1:8080
kubectl -n aria create job --from=cronjob/trader trader-manual-$(date +%s)        # trade now
kubectl -n aria create job --from=cronjob/backtester backtest-$(date +%s)         # backtest
kubectl -n aria get pods
kind delete cluster --name aria                          # tear it all down
```

| Piece | Kubernetes object | Why |
|---|---|---|
| Postgres | StatefulSet + PersistentVolumeClaim | stable name and its own disk that survives restarts |
| dashboard | Deployment + Service, readiness `/readyz`, liveness `/healthz` | kept running; gets traffic only when the DB is reachable |
| trader | CronJob `35 9 * * 1-5`, `timeZone: America/New_York` | one pass per trading day, DST-aware, `concurrencyPolicy: Forbid` |
| backtester | suspended CronJob used as a template for an Indexed Job | one pod per symbol in parallel, sharing one run ID |
| credentials | Secrets `aria-postgres`, `aria-broker` | created from `.env` by the script, never committed |
| network | NetworkPolicies | deny incoming by default; only pods labeled `aria/db-client=true` reach Postgres |

Layout: `k8s/base/` is cluster-agnostic (images point at GHCR);
`k8s/overlays/kind/` swaps in the locally built `:local` images. Phase 5 adds
an overlay for a managed cluster.

Security: the namespace enforces the **restricted** Pod Security Standard,
so the API server rejects any pod that runs as root or can escalate
privileges. Every container has a read-only root filesystem, drops all Linux
capabilities, and has CPU/memory requests and memory limits. The dashboard
gets only the database password; only the trader and backtester get the
Alpaca keys.

Trader retries (`backoffLimit: 2`) are safe because each order's
`client_order_id` is deterministic, so Alpaca rejects a duplicate.

## Run without Docker

Requires Python 3.12.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt -c constraints.txt
cp .env.example .env     # add your Alpaca PAPER keys
```

Free paper keys: https://alpaca.markets (Paper Trading section). The
Anthropic key is optional; leave it blank to disable the LLM veto.

```bash
python -m trader.run_once                      # one trading pass (exits if market closed)
python -m backtest.run --years 2 --symbol SPY  # backtest, saved to the DB
python -m dashboard.app                        # http://127.0.0.1:5000
```

With no `DATABASE_URL`, everything uses `trades.db` (SQLite) in the project
folder. To use Postgres, set e.g.
`DATABASE_URL=postgresql+psycopg://aria:pw@localhost:5432/aria` in `.env`.

Logs are JSON lines on stdout. For human-readable logs: `LOG_FORMAT=text`.

### Dashboard endpoints

| Path | Purpose |
|---|---|
| `/` | status page |
| `/api/state`, `/api/journal`, `/api/backtests` | read-only JSON |
| `/healthz` | liveness: process is up (does not check the DB, to avoid restart loops) |
| `/readyz` | readiness: 503 if the database is unreachable |

The dashboard cannot trade, pause, or trigger the trader. **To pause trading
in Kubernetes, suspend the CronJob** (Phase 4):

```bash
kubectl -n aria patch cronjob trader -p '{"spec":{"suspend":true}}'   # pause
kubectl -n aria patch cronjob trader -p '{"spec":{"suspend":false}}'  # resume
```

## Tests and lint

```bash
ruff check .
pytest
```

No API keys or network needed: Alpaca and Anthropic are replaced by a fake
broker and deterministic synthetic prices. To run the same suite against a
real Postgres:

```bash
TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/aria_test pytest
```

The suite covers every risk limit, the kill switch's New York date, the
paper-only guard, duplicate-order protection on retry, the trader's exit
codes, the storage layer, and the dashboard's health endpoints.

## CI/CD (GitHub Actions)

`.github/workflows/ci.yml` runs on every push and every PR into `main`:

```
            ┌── Lint (ruff)
push / PR ──┼── Tests (SQLite) ─┐
            ├── Tests (Postgres)├──► PR:   Build images  (amd64 + arm64, no push)
            └── Risk gate ──────┘    main: Publish images → ghcr.io/temi-ilori/aria-*:<sha>, :latest
```

| Job | What it proves |
|---|---|
| **Lint** | `ruff check .` is clean |
| **Tests** (sqlite, postgres) | full suite against both databases; Postgres is a service container |
| **Risk gate** | `pytest -m risk` (risk limits, kill switch, paper-only guard, duplicate orders) plus the real backtester over deterministic synthetic scenarios: no entry above 5% of equity or the 10% cap, crash losses within the cap, strategy still trades |
| **Build images** | PRs: all three images build for amd64 and arm64 |
| **Publish images** | merges to `main` only: push to GHCR tagged with the commit SHA and `latest` |

Run the gate locally with `pytest -m risk` and
`python -m backtest.run --data synthetic --no-save`.

Design choices:
- **No API keys in CI.** A fake broker and synthetic market data
  (`backtest/synthetic.py`, no randomness) replace Alpaca and Anthropic.
- **Least privilege.** The workflow defaults to no permissions; each job
  gets `contents: read`, and only *Publish images* gets `packages: write`,
  using the short-lived `GITHUB_TOKEN` (no stored credentials).
- **Pinned everything.** Actions are pinned to commit SHAs, images to
  digests; Dependabot opens weekly PRs to update them. (The Postgres
  digest in `ci.yml` is not covered by Dependabot. Keep it in step with
  `docker-compose.yml`.)
- **Fast.** pip cache keyed on `constraints.txt`; BuildKit layer cache in
  the GitHub Actions cache; outdated runs on a branch are cancelled.
- **Nothing broken ships.** Image jobs run only after every check passes.

Published images: https://github.com/Temi-Ilori?tab=packages

## Trader exit codes

| Code | Meaning | CronJob behavior |
|---|---|---|
| 0 | success, or market closed (after hours, weekend, holiday) | done |
| 1 | a pass or symbol failed | retried; finished symbols are skipped |
| 2 | missing Alpaca keys | fails visibly |

## Project layout

```
trader/       engine, strategy, risk, broker, store, journal, run_once
dashboard/    read-only Flask app
backtest/     backtester
tests/        pytest suite (fake broker, synthetic data; `-m risk` = CI gate)
.github/      CI workflow and Dependabot
requirements/ per-image dependencies (dashboard.txt, trader.txt)
k8s/          Kubernetes manifests: base/ + overlays/kind/
scripts/      lock-deps.sh (regenerates constraints.txt), kind-up.sh (deploy to kind)
Dockerfile, docker-compose.yml, docker-bake.hcl, gunicorn.conf.py
journal/      historical journal markdown (new journals live in the DB)
legacy/       old macOS launchd scripts, removed after Phase 4
```

## Roadmap

- [x] Phase 0: secrets audit, `.gitignore`, `.env.example`
- [x] Phase 1: separate services, Postgres, health checks, JSON logs, tests
- [x] Phase 2: Docker images (multi-stage, non-root, amd64 + arm64) and `docker compose`
- [x] Phase 3: GitHub Actions CI (lint, tests on SQLite + Postgres, risk gate) and GHCR images
- [x] Phase 4: Kubernetes on kind (CronJob, StatefulSet, Secrets, Indexed Jobs, NetworkPolicy)
- [ ] Phase 5: managed cluster with automated rollouts

There is no warranty here. Backtest results are evidence to inspect, not a
promise of future returns.
