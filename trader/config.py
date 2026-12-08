from __future__ import annotations

import os

import yaml
from dotenv import load_dotenv

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_BASE, ".env"))


class LiveTradingRefused(RuntimeError):
    """ARIA is paper-only. Raised if any config asks for live trading."""


def load_config(path: str | None = None) -> dict:
    path = path or os.path.join(_BASE, "config.yaml")
    with open(path) as f:
        cfg = yaml.safe_load(f)
    # Hard guard: ARIA never trades real money. Refuse to start rather than
    # silently ignoring the flag, so a misconfiguration is loud and obvious.
    if cfg.get("live", False) is not False:
        raise LiveTradingRefused(
            "config has live set to a non-false value. ARIA is paper-only "
            "and will not start. Remove it or set live: false."
        )
    cfg["live"] = False
    cfg["_keys"] = {
        "alpaca_key": os.getenv("ALPACA_API_KEY") or os.getenv("ALPACA_PAPER_KEY", ""),
        "alpaca_secret": os.getenv("ALPACA_SECRET_KEY", ""),
        "anthropic_key": os.getenv("ANTHROPIC_API_KEY", ""),
    }
    return cfg


def base_dir() -> str:
    return _BASE
