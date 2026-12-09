"""Pulls recent headlines per symbol from Alpaca's news endpoint.
Returns [] on any failure so the overlay degrades to neutral.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

try:
    from alpaca.data.historical.news import NewsClient
    from alpaca.data.requests import NewsRequest
except ImportError:
    NewsClient = None

_log = logging.getLogger(__name__)


class News:
    def __init__(self, cfg: dict):
        keys = cfg["_keys"]
        if NewsClient and keys["alpaca_key"]:
            self.client = NewsClient(keys["alpaca_key"], keys["alpaca_secret"])
        else:
            self.client = None

    def headlines(self, symbol: str, limit: int = 10) -> list[str]:
        if not self.client:
            return []
        try:
            req = NewsRequest(
                symbols=symbol,
                start=datetime.now(timezone.utc) - timedelta(days=3),
                limit=limit,
            )
            news = self.client.get_news(req)
            return [n.headline for n in news.data.get("news", [])]
        except Exception as e:
            _log.warning("news fetch failed for %s: %s", symbol, e)
            return []