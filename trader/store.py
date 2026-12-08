from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

from .config import base_dir

_LOCK = threading.Lock()
_DB_PATH = os.path.join(base_dir(), "trades.db")


def _conn():
    c = sqlite3.connect(_DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with _LOCK, _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                kind TEXT NOT NULL,        -- signal | order | veto | info | error
                symbol TEXT,
                detail TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS state (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)


def log_event(kind: str, symbol: str | None = None, detail=None):
    ts = datetime.now(timezone.utc).isoformat()
    if not isinstance(detail, str):
        detail = json.dumps(detail, default=str)
    with _LOCK, _conn() as c:
        c.execute(
            "INSERT INTO events (ts, kind, symbol, detail) VALUES (?,?,?,?)",
            (ts, kind, symbol, detail),
        )


def recent_events(limit: int = 100):
    with _LOCK, _conn() as c:
        rows = c.execute(
            "SELECT ts, kind, symbol, detail FROM events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def events_between(start_ts: str, end_ts: str):
    with _LOCK, _conn() as c:
        rows = c.execute(
            "SELECT ts, kind, symbol, detail FROM events "
            "WHERE ts >= ? AND ts < ? ORDER BY id ASC",
            (start_ts, end_ts),
        ).fetchall()
    return [dict(r) for r in rows]


def set_state(key: str, value):
    if not isinstance(value, str):
        value = json.dumps(value, default=str)
    with _LOCK, _conn() as c:
        c.execute(
            "INSERT INTO state (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_state(key: str, default=None):
    with _LOCK, _conn() as c:
        row = c.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except (json.JSONDecodeError, TypeError):
        return row["value"]
