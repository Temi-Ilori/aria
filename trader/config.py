from __future__ import annotations
import os
import yaml
from dotenv import load_dotenv

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_BASE, ".env"))


def load_config(path: str | None = None) -> dict:
    path = path or os.path.join(_BASE, "config.yaml")
    with open(path) as f:
        cfg = yaml.safe_load(f)
    cfg["_keys"] = {
        "alpaca_key": os.getenv("ALPACA_API_KEY") or os.getenv("ALPACA_PAPER_KEY", ""),
        "alpaca_secret": os.getenv("ALPACA_SECRET_KEY", ""),
        "anthropic_key": os.getenv("ANTHROPIC_API_KEY", ""),
    }
    return cfg


def base_dir() -> str:
    return _BASE
