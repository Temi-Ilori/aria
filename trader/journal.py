"""Write a markdown journal from the event/state database.

The journal is saved to the database (journals table), where the dashboard
reads it. Containers have no durable disk, so files are optional:

  python -m trader.journal                      # today -> database
  python -m trader.journal --date 2026-12-05    # a past day
  python -m trader.journal --out-dir journal    # also write journal/<day>.md
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .config import load_config
from .store import events_between, get_state, save_journal


def _local_tz() -> ZoneInfo:
    cfg = load_config()
    tz_name = cfg.get("journal", {}).get("timezone", "America/Chicago")
    return ZoneInfo(tz_name)


def _parse_ts(ts: str, tz: ZoneInfo) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz)


def _detail(detail: str):
    try:
        return json.loads(detail)
    except (json.JSONDecodeError, TypeError):
        return detail


def _fmt_usd(value):
    if value is None:
        return "-"
    return f"${float(value):,.2f}"


def events_for_day(day: str) -> list[dict]:
    local_tz = _local_tz()
    local_day = datetime.fromisoformat(day).date()
    start_local = datetime.combine(local_day, time.min, tzinfo=local_tz)
    end_local = start_local + timedelta(days=1)
    start_ts = start_local.astimezone(timezone.utc).isoformat()
    end_ts = end_local.astimezone(timezone.utc).isoformat()

    out = []
    for event in events_between(start_ts, end_ts):
        try:
            local_ts = _parse_ts(event["ts"], local_tz)
        except (KeyError, ValueError):
            continue
        item = dict(event)
        item["local_ts"] = local_ts
        item["parsed_detail"] = _detail(event.get("detail"))
        out.append(item)
    return sorted(out, key=lambda e: e["local_ts"])


def _grouped(events: list[dict]) -> list[str]:
    """Collapse repeated (symbol, detail) events into one line with a count."""
    counts = Counter()
    for event in events:
        detail = event["parsed_detail"]
        if isinstance(detail, dict):
            detail = detail.get("reason", detail)
        counts[(event.get("symbol") or "-", str(detail))] += 1
    lines = []
    for (symbol, detail), n in counts.most_common():
        suffix = f" (x{n})" if n > 1 else ""
        lines.append(f"- {symbol}: {detail}{suffix}")
    return lines


def render_journal(day: str, events: list[dict], is_today: bool = True) -> str:
    mode = get_state("mode") or "unknown"
    counts = Counter(e["kind"] for e in events)

    signals_by_symbol = defaultdict(list)
    orders = []
    vetos = []
    errors = []
    infos = []
    for event in events:
        kind = event["kind"]
        if kind == "signal" and event.get("symbol"):
            signals_by_symbol[event["symbol"]].append(event)
        elif kind == "order":
            orders.append(event)
        elif kind == "veto":
            vetos.append(event)
        elif kind == "error":
            errors.append(event)
        elif kind == "info":
            infos.append(event)

    lines = [f"# Trade Journal - {day}", "", "## Snapshot"]
    if is_today:
        # Account state is only stored as "latest", so it is only accurate
        # for a journal written on the day itself.
        account = get_state("last_account") or {}
        positions = get_state("last_positions") or {}
        lines.append(
            f"- Mode: {mode} | Equity: {_fmt_usd(account.get('equity'))} | "
            f"Cash: {_fmt_usd(account.get('cash'))} | Positions: {len(positions)}"
        )
        if positions:
            held = ", ".join(
                f"{sym} {_fmt_usd(p.get('market_value'))}"
                for sym, p in sorted(positions.items())
            )
            lines.append(f"- Holding: {held}")
    else:
        lines.append("- Account snapshot not recorded for past dates (journal regenerated later).")
    lines.extend([
        f"- Events: {counts.get('signal', 0)} signals, "
        f"{counts.get('order', 0)} orders, {counts.get('veto', 0)} vetos, "
        f"{counts.get('error', 0)} errors",
        "",
        "## Latest Signals",
    ])

    if signals_by_symbol:
        for symbol, rows in sorted(signals_by_symbol.items()):
            last = rows[-1]
            detail = last["parsed_detail"]
            if isinstance(detail, dict):
                signal = detail.get("signal", "-")
                action = detail.get("action")
                shown = f"{signal} -> {action}" if action and action != signal else signal
                lines.append(
                    f"- {symbol}: {shown} | price {_fmt_usd(detail.get('price'))} | "
                    f"RSI {detail.get('rsi')} | MA {detail.get('fast_ma')}/{detail.get('slow_ma')}"
                )
            else:
                lines.append(f"- {symbol}: {detail}")
    else:
        lines.append("- No signals logged for this date.")

    lines.extend(["", "## Actions"])
    if orders:
        lines.append("| Time | Symbol | Detail |")
        lines.append("|------|--------|--------|")
        for event in orders:
            lines.append(
                f"| {event['local_ts'].strftime('%H:%M:%S')} "
                f"| {event.get('symbol') or '-'} | {event['parsed_detail']} |"
            )
    else:
        lines.append("- No orders.")

    if vetos:
        lines.extend(["", "## Vetos"])
        lines.extend(_grouped(vetos))

    if errors:
        lines.extend(["", "## Errors"])
        lines.extend(_grouped(errors))

    lines.extend(["", "## Note"])
    if orders:
        lines.append("- Review whether each order followed the technical signal and risk limits.")
    elif signals_by_symbol:
        lines.append("- No trades were placed.")
    else:
        lines.append("- No trading activity was logged for this date.")
    if infos:
        lines.append(f"- System notes logged: {len(infos)}.")

    lines.append("")
    return "\n".join(lines)


def write_journal(day: str | None = None, out_dir: str | None = None) -> str:
    """Render the journal for `day` (default today) and save it to the
    database. If out_dir is given, also write <out_dir>/<day>.md.
    Returns the day written."""
    today = datetime.now(_local_tz()).date().isoformat()
    day = day or today
    events = events_for_day(day)
    text = render_journal(day, events, is_today=(day == today))
    save_journal(day, text)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, f"{day}.md"), "w", encoding="utf-8") as f:
            f.write(text)
    return day


def main():
    from .logging_setup import setup_logging
    setup_logging("journal")
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="local date, YYYY-MM-DD")
    parser.add_argument("--out-dir", help="also write <out-dir>/<date>.md")
    args = parser.parse_args()
    day = write_journal(args.date, args.out_dir)
    logging.getLogger("aria.journal").info("journal written", extra={"day": day})


if __name__ == "__main__":
    main()
