"""New York market clock: session phase, trading days, page date."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")

OPEN = time(9, 30)
CLOSE = time(16, 0)
STOP = time(20, 0)
START = time(4, 0)  # the stop window is STOP..START overnight

# NYSE early closes: the session ends at 1:00 PM New York.
EARLY_CLOSE = time(13, 0)
NYSE_EARLY_CLOSES = frozenset(
    date(y, m, d) for y, m, d in [(2026, 11, 27), (2026, 12, 24), (2027, 11, 26)]
)

# Full NYSE closures.
NYSE_HOLIDAYS = frozenset(
    date(y, m, d)
    for y, m, d in [
        (2026, 1, 1), (2026, 1, 19), (2026, 2, 16), (2026, 4, 3), (2026, 5, 25),
        (2026, 6, 19), (2026, 7, 3), (2026, 9, 7), (2026, 11, 26), (2026, 12, 25),
        (2027, 1, 1), (2027, 1, 18), (2027, 2, 15), (2027, 3, 26), (2027, 5, 31),
        (2027, 6, 18), (2027, 7, 5), (2027, 9, 6), (2027, 11, 25), (2027, 12, 24),
    ]
)


def _to_ny(now: datetime) -> datetime:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return now.astimezone(NY)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def sessions_behind(data_date: date, price_date: date) -> int:
    """Trading days after ``data_date`` up to and including ``price_date``; 0 when the data is not older."""
    n, d = 0, data_date + timedelta(days=1)
    while d <= price_date:
        n += is_trading_day(d)
        d += timedelta(days=1)
    return n


def session_date(now: datetime) -> date:
    return _to_ny(now).date()


def phase(now: datetime) -> Literal["session", "off", "stop"]:
    t = _to_ny(now)
    if t.time() >= STOP or t.time() < START:
        return "stop"
    if is_trading_day(t.date()) and OPEN <= t.time() < close_time(t.date()):
        return "session"
    return "off"


def close_time(d: date) -> time:
    return EARLY_CLOSE if d in NYSE_EARLY_CLOSES else CLOSE


def last_close(now: datetime) -> datetime:
    """The most recent session end at or before ``now``: the close a page's prices are from when off."""
    t = _to_ny(now)
    d = t.date()
    if not (is_trading_day(d) and t.time() >= close_time(d)):
        d -= timedelta(days=1)
        while not is_trading_day(d):
            d -= timedelta(days=1)
    return datetime.combine(d, close_time(d), tzinfo=NY)


def next_start(now: datetime) -> datetime:
    """The next 04:00 New York at or after ``now`` (end of the overnight stop window)."""
    t = _to_ny(now)
    d = t.date() if t.time() < START else t.date() + timedelta(days=1)
    return datetime.combine(d, START, tzinfo=NY)
