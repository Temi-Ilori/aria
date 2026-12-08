"""One trading pass, then exit. This is what the Kubernetes CronJob runs.

    python -m trader.run_once

Exit codes (Kubernetes uses them to decide whether to retry):
  0  success, OR market closed right now (after hours, weekend, holiday)
  1  the pass failed or some symbols errored: retry is safe, because
     symbols already handled today are skipped and every order carries a
     deterministic client_order_id that Alpaca won't accept twice
  2  misconfiguration (missing Alpaca keys): retrying won't help, but a
     non-zero exit makes the failure visible

After trading, today's journal is written to the database. A journal
failure is logged but does not fail the run (the trades already happened).
"""
from __future__ import annotations

import logging
import sys

from .config import load_config
from .logging_setup import setup_logging

log = logging.getLogger("aria.trader")


def main(engine=None) -> int:
    setup_logging("trader")
    if engine is None:
        from .engine import Engine
        cfg = load_config()
        if not (cfg["_keys"]["alpaca_key"] and cfg["_keys"]["alpaca_secret"]):
            log.error("missing Alpaca paper keys (ALPACA_PAPER_KEY / ALPACA_SECRET_KEY)")
            return 2
        engine = Engine(cfg)

    # Alpaca's clock knows weekends, holidays, and early closes, so the
    # CronJob can simply fire every weekday and let this decide.
    if not engine.broker.market_open():
        log.info("market closed (after hours, weekend, or holiday); nothing to do",
                 extra={"market_open": False})
        return 0

    result = engine.tick()
    log.info("tick finished", extra=result)

    try:
        from .journal import write_journal
        write_journal()
    except Exception:
        log.exception("journal write failed (trading run itself is unaffected)")

    return 0 if result["ok"] and not result["failed"] else 1


if __name__ == "__main__":
    sys.exit(main())
