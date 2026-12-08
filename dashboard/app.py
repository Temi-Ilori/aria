"""Dashboard + background trading loop.

Starts the engine in a background thread and serves a live status page.
The page polls /api/state. Controls let you pause/resume the loop and run a
single tick on demand.
"""
from __future__ import annotations

import logging
import os
import sys
import warnings

from flask import Flask, abort, jsonify, render_template, request

warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL.*")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
DASHBOARD_ROOT = os.path.dirname(os.path.abspath(__file__))

from trader.config import load_config
from trader.engine import Engine
from trader.store import get_state, recent_events

app = Flask(
    __name__,
    template_folder=os.path.join(DASHBOARD_ROOT, "templates"),
    static_folder=os.path.join(DASHBOARD_ROOT, "static"),
)
cfg = load_config()
engine = Engine(cfg)

# Only autostart the loop if Alpaca keys are present.
_keys_ok = bool(cfg["_keys"]["alpaca_key"] and cfg["_keys"]["alpaca_secret"])
if _keys_ok:
    engine.start_background()


def _require_local():
    """Block control endpoints from non-localhost callers."""
    if request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/state")
def api_state():
    account = get_state("last_account") or {}
    anchor = get_state("equity_anchor") or {}
    start_eq = anchor.get("equity")
    equity = account.get("equity")
    day_pl = day_pl_pct = None
    if start_eq and equity is not None:
        day_pl = equity - start_eq
        day_pl_pct = (day_pl / start_eq * 100) if start_eq else 0

    positions = get_state("last_positions") or {}

    return jsonify({
        "mode": get_state("mode"),
        "market_open": get_state("market_open"),
        "keys_ok": _keys_ok,
        "running": engine.is_running(),
        "last_tick_ok": get_state("last_tick_ok"),
        "account": account,
        "day_pl": day_pl,
        "day_pl_pct": day_pl_pct,
        "positions": positions,
        "symbols": cfg["symbols"],
        "events": recent_events(60),
        "risk": cfg["risk"],
    })


@app.route("/api/pause", methods=["POST"])
def api_pause():
    _require_local()
    engine.stop()
    return jsonify({"running": False})


@app.route("/api/resume", methods=["POST"])
def api_resume():
    _require_local()
    if _keys_ok:
        engine.start_background()
    return jsonify({"running": engine.is_running()})


@app.route("/api/tick", methods=["POST"])
def api_tick():
    _require_local()
    if not _keys_ok:
        return jsonify({"ok": False, "reason": "missing Alpaca keys"})
    engine.tick(force=True)
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    logging.getLogger("werkzeug").disabled = True
    print(f"Dashboard running at http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
