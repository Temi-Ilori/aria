"""ARIA dashboard: a read-only view of the trading database.

It never places orders and never runs the strategy. The trader runs on its
own schedule (a Kubernetes CronJob) and writes to the same database; this app
only reads it. To pause trading in Kubernetes, suspend the CronJob.

Endpoints:
  /              status page (polls /api/state)
  /api/state     account, positions, risk limits, recent events
  /api/journal   latest journal markdown (or ?day=YYYY-MM-DD)
  /api/backtests recent backtest results
  /healthz       liveness: the process is up and answering
  /readyz        readiness: the database is reachable

Production:  gunicorn "dashboard.app:create_app()"
Local dev:   python -m dashboard.app
"""
from __future__ import annotations

import logging
import os

from flask import Flask, jsonify, render_template, request

from trader import store
from trader.config import load_config
from trader.logging_setup import setup_logging

log = logging.getLogger("aria.dashboard")


def create_app(cfg: dict | None = None) -> Flask:
    setup_logging("dashboard")
    cfg = cfg or load_config()
    app = Flask(__name__)

    # Create tables if this is the first service to start. If the database
    # isn't up yet, /readyz reports it and Kubernetes holds traffic back.
    try:
        store.init_db()
    except Exception:
        log.exception("database not reachable at startup")

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/state")
    def api_state():
        account = store.get_state("last_account") or {}
        anchor = store.get_state("equity_anchor") or {}
        start_eq = anchor.get("equity")
        equity = account.get("equity")
        day_pl = day_pl_pct = None
        if start_eq and equity is not None:
            day_pl = equity - start_eq
            day_pl_pct = day_pl / start_eq * 100
        return jsonify({
            "mode": store.get_state("mode") or "paper",
            "strategy_version": store.get_state("strategy_version"),
            "market_open": store.get_state("market_open"),
            "last_tick_ok": store.get_state("last_tick_ok"),
            "last_tick_at": store.get_state("last_tick_at"),
            "account": account,
            "day_pl": day_pl,
            "day_pl_pct": day_pl_pct,
            "positions": store.get_state("last_positions") or {},
            "symbols": cfg["symbols"],
            "events": store.recent_events(60),
            "risk": cfg["risk"],
        })

    @app.get("/api/journal")
    def api_journal():
        day = request.args.get("day")
        if not day:
            days = store.journal_days(1)
            day = days[0] if days else None
        markdown = store.get_journal(day) if day else None
        return jsonify({"day": day, "markdown": markdown})

    @app.get("/api/backtests")
    def api_backtests():
        return jsonify(store.recent_backtest_results(50))

    @app.get("/healthz")
    def healthz():
        # Deliberately does NOT touch the database: if Postgres is down,
        # restarting the dashboard wouldn't fix it, just cause a restart loop.
        return jsonify({"status": "ok"})

    @app.get("/readyz")
    def readyz():
        if store.ping():
            return jsonify({"status": "ready"})
        return jsonify({"status": "database unreachable"}), 503

    return app


if __name__ == "__main__":
    # Local development only; containers run gunicorn.
    port = int(os.getenv("PORT", "5000"))
    host = os.getenv("HOST", "127.0.0.1")
    create_app().run(host=host, port=port, debug=False, use_reloader=False)
