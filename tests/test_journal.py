from __future__ import annotations

import os

from conftest import uptrend_bars

from trader import store
from trader.journal import write_journal


def test_journal_saved_to_database_not_disk(engine, broker, tmp_path, monkeypatch):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    engine.symbols = ["AAPL"]
    broker.bars["AAPL"] = uptrend_bars()
    engine.tick()
    day = write_journal()
    md = store.get_journal(day)
    assert md.startswith(f"# Trade Journal - {day}")
    assert "AAPL" in md and "1 orders" in md
    assert os.listdir(workdir) == []  # nothing written to disk


def test_journal_out_dir_also_writes_file(tmp_path):
    day = write_journal("2026-12-05", out_dir=str(tmp_path))
    assert (tmp_path / f"{day}.md").read_text() == store.get_journal(day)
