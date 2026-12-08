"""Persistence for events, state, backtest results, and journals.

The database is chosen by the DATABASE_URL environment variable:

  postgresql+psycopg://user:pass@host:5432/aria   (Docker / Kubernetes)
  sqlite:////absolute/path/to/file.db              (local dev and tests)

If DATABASE_URL is unset, a local SQLite file (trades.db) is used so the
project still runs with zero setup. SQLAlchemy Core generates SQL that works
on both; the only dialect-specific piece is the upsert in set_state().

Tables are created on startup with create_all(). That only adds missing
tables, never alters existing ones; a migration tool (Alembic) is the
upgrade path once the schema starts changing.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    select,
)
from sqlalchemy.engine import Engine

from .config import base_dir

_events_log = logging.getLogger("aria.events")
_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

metadata = MetaData()

events = Table(
    "events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", DateTime(timezone=True), nullable=False, index=True),
    Column("kind", String(16), nullable=False),  # signal | order | veto | info | error
    Column("symbol", String(16)),
    Column("detail", Text),
)

state = Table(
    "state", metadata,
    Column("key", String(128), primary_key=True),
    Column("value", Text),
)

backtest_results = Table(
    "backtest_results", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(64), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("strategy", String(16), nullable=False),
    Column("symbol", String(16), nullable=False),
    Column("years", Integer),
    Column("data_source", String(32)),
    Column("bars", Integer),
    Column("total_return", Float),
    Column("buy_hold_return", Float),
    Column("max_drawdown", Float),
    Column("sharpe", Float),
    Column("num_trades", Integer),
    Column("win_rate", Float),
    Column("avg_trade", Float),
    Column("final_equity", Float),
)

journals = Table(
    "journals", metadata,
    Column("day", String(10), primary_key=True),  # YYYY-MM-DD (journal timezone)
    Column("markdown", Text, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

_engine: Engine | None = None


def database_url() -> str:
    return os.getenv("DATABASE_URL") or f"sqlite:///{os.path.join(base_dir(), 'trades.db')}"


def get_engine() -> Engine:
    """Create the connection pool once per process, on first use."""
    global _engine
    if _engine is None:
        # pool_pre_ping: test a pooled connection before using it, so a
        # Postgres restart doesn't surface as a one-off error in the app.
        _engine = create_engine(database_url(), pool_pre_ping=True, future=True)
    return _engine


def reset_engine():
    """Drop the pool so the next call re-reads DATABASE_URL (used by tests)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def init_db():
    metadata.create_all(get_engine())


def ping() -> bool:
    """True if the database answers. Used by the dashboard's /readyz."""
    try:
        with get_engine().connect() as c:
            c.execute(select(1))
        return True
    except Exception:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(ts: datetime) -> str:
    """Always return UTC. SQLite hands back naive datetimes (stored as UTC);
    Postgres hands back the session's timezone (e.g. -06:00 on a laptop)."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat()


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _upsert(table: Table, key: str, values: dict):
    """Insert a row, or update it if the primary key already exists.

    Postgres and SQLite both support INSERT ... ON CONFLICT DO UPDATE, but
    SQLAlchemy exposes it per dialect, so pick the right one.
    """
    eng = get_engine()
    if eng.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    update = {k: v for k, v in values.items() if k != key}
    stmt = insert(table).values(**values).on_conflict_do_update(
        index_elements=[key], set_=update)
    with eng.begin() as c:
        c.execute(stmt)


def _event_row(r) -> dict:
    return {"ts": _iso(r.ts), "kind": r.kind, "symbol": r.symbol, "detail": r.detail}


# ---------- events ----------
def log_event(kind: str, symbol: str | None = None, detail=None):
    """Record an audit event in the database AND as a structured log line."""
    level = logging.ERROR if kind == "error" else logging.INFO
    fields = detail if isinstance(detail, dict) else {"detail": detail}
    # logging refuses extra keys that clash with LogRecord's own attributes
    # (msg, name, args...); prefix those so logging can never crash a trade.
    fields = {(f"detail_{k}" if k in _RESERVED else k): v for k, v in fields.items()}
    _events_log.log(level, kind, extra={"event": kind, "symbol": symbol, **fields})
    if not isinstance(detail, str):
        detail = json.dumps(detail, default=str)
    with get_engine().begin() as c:
        c.execute(events.insert().values(ts=_now(), kind=kind, symbol=symbol, detail=detail))


def recent_events(limit: int = 100) -> list[dict]:
    q = select(events).order_by(events.c.id.desc()).limit(limit)
    with get_engine().connect() as c:
        return [_event_row(r) for r in c.execute(q)]


def events_between(start_ts: str, end_ts: str) -> list[dict]:
    q = (select(events)
         .where(events.c.ts >= _parse(start_ts), events.c.ts < _parse(end_ts))
         .order_by(events.c.id.asc()))
    with get_engine().connect() as c:
        return [_event_row(r) for r in c.execute(q)]


# ---------- key/value state ----------
def set_state(key: str, value):
    if not isinstance(value, str):
        value = json.dumps(value, default=str)
    _upsert(state, "key", {"key": key, "value": value})


def get_state(key: str, default=None):
    with get_engine().connect() as c:
        row = c.execute(select(state.c.value).where(state.c.key == key)).first()
    if row is None:
        return default
    try:
        return json.loads(row.value)
    except (json.JSONDecodeError, TypeError):
        return row.value


# ---------- backtest results ----------
_RESULT_FIELDS = ("bars", "total_return", "buy_hold_return", "max_drawdown", "sharpe",
                  "num_trades", "win_rate", "avg_trade", "final_equity")


def save_backtest_result(run_id: str, strategy: str, years: int, data_source: str,
                         result: dict):
    row = {f: (float(result[f]) if isinstance(result[f], float) else result[f])
           for f in _RESULT_FIELDS}
    with get_engine().begin() as c:
        c.execute(backtest_results.insert().values(
            run_id=run_id, created_at=_now(), strategy=strategy, symbol=result["symbol"],
            years=years, data_source=data_source, **row))


def recent_backtest_results(limit: int = 50) -> list[dict]:
    q = select(backtest_results).order_by(backtest_results.c.id.desc()).limit(limit)
    with get_engine().connect() as c:
        rows = [dict(r._mapping) for r in c.execute(q)]
    for r in rows:
        r["created_at"] = _iso(r["created_at"])
    return rows


# ---------- journals ----------
def save_journal(day: str, markdown: str):
    _upsert(journals, "day", {"day": day, "markdown": markdown, "updated_at": _now()})


def get_journal(day: str) -> str | None:
    with get_engine().connect() as c:
        row = c.execute(select(journals.c.markdown).where(journals.c.day == day)).first()
    return row.markdown if row else None


def journal_days(limit: int = 30) -> list[str]:
    q = select(journals.c.day).order_by(journals.c.day.desc()).limit(limit)
    with get_engine().connect() as c:
        return [r.day for r in c.execute(q)]
