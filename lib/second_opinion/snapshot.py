"""One store of quotes and price histories for every screen in a run.

The deep picker runs four screens whose price pools overlap. Each one used to ask Yahoo for its own
quotes and histories, so a name in three pools was fetched three times. This module is the small
file-backed store they share: ``screen.py --snapshot FILE`` reads it, fetches only what is missing,
and writes it back, so the union of the pools is fetched once.

Live prices are short-lived — a run, not a day — so a snapshot older than ``PRICE_TTL_HOURS`` is
not used. A missing quote is never stored as if it were one.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PRICE_TTL_HOURS = 12


def load(path: Path) -> dict[str, Any]:
    """The store at ``path``, or an empty one. A corrupt file starts a fresh store, not a crash."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("as_of", None)
    data.setdefault("quotes", {})
    data.setdefault("history", {})
    return data


def stamped(data: dict[str, Any], today: date) -> dict[str, Any]:
    """The store marked as fetched on ``today``."""
    return {**data, "as_of": today.isoformat()}


def save(path: Path, data: dict[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, default=str) + "\n", encoding="utf-8")
    return path


def fresh(data: dict[str, Any], today: date) -> bool:
    """Whether the store's prices are from within ``PRICE_TTL_HOURS`` of ``today``."""
    raw = data.get("as_of")
    if not raw:
        return False
    try:
        when = datetime.fromisoformat(str(raw)[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    now = datetime.combine(today, datetime.min.time()).replace(tzinfo=timezone.utc)
    return now - when < timedelta(hours=PRICE_TTL_HOURS)


def quote_from(data: dict[str, Any], fetch: Callable[[str], dict | None]) -> Callable[[str], dict | None]:
    """A quoter that serves ``data["quotes"]`` and records a miss, so the run fetches a name once."""
    def quote(ticker: str) -> dict | None:
        symbol = str(ticker or "").upper()
        if symbol and symbol in data["quotes"]:
            return data["quotes"][symbol]
        value = fetch(ticker)
        if value:
            data["quotes"][symbol] = value
        return value
    return quote


def signals_from(data: dict[str, Any], fetch: Callable[[list[str], date], dict]) -> Callable[[list[str], date], dict]:
    """A price-signals reader that serves ``data["history"]`` and records what it had to fetch."""
    def signals(tickers: list[str], today: date) -> dict:
        wanted = [str(t or "").upper() for t in tickers]
        missing = [t for t in wanted if t and t not in data["history"]]
        if missing:
            for symbol, bars in (fetch(missing, today) or {}).items():
                data["history"][str(symbol).upper()] = bars
        return {t: data["history"][t] for t in wanted if t in data["history"]}
    return signals
