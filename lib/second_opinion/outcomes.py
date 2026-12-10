"""The forward record of every deep-picker finalist, failures and a control sample included.

``<plugin data dir>/outcomes.json`` holds ``{"version": 1, "records": [...]}`` — its own file, never
the picks store (``picks.json``) and never the watchlist: this is the picker's evidence about
itself, not the person's holdings.

A record is one candidate taken forward from the day its run was assembled::

    {"id", "added", "symbol", "kind": "finalist"|"control", "verdict", "price", "horizon",
     "model_digest", "scenarios": {"central": {"name", "irr", "value"},
                                   "worst": {...}, "best": {...} | null},
     "observations": [{"as_of", "days", "total_return", "benchmark_return"}],
     "unobservable": true}

``kind`` is fixed when the record is made. A control is chosen by ``pick_outcomes.py add`` by the
mechanical rank the selection recorded — a rule that never sees an outcome — so the report can ask
whether selecting beat not selecting.

Nothing here claims an accuracy improvement. The records accumulate; the report only says what has
been observed so far.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from second_opinion import config as _config
from second_opinion.errors import ApiError

OUTCOMES_FILE = "outcomes.json"
OBSERVATION_DAYS = 30  # an open record is observed again this often
WINDOW_GAP_DAYS = 120  # an observation this far past a window does not stand in for it


def outcomes_path() -> Path:
    return Path(str(_config.data_dir())) / OUTCOMES_FILE


def load(path: Path | None = None) -> dict[str, Any]:
    path = path or outcomes_path()
    if not path.is_file():
        return {"version": 1, "records": []}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ApiError(f"the outcome store at {path} is not valid JSON: {exc}", code="OUTCOMES_CORRUPT",
                       hint=f"move or delete {path}; the next add starts a fresh store") from exc
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise ApiError(f"the outcome store at {path} has an unexpected shape", code="OUTCOMES_CORRUPT",
                       hint=f"move or delete {path}; the next add starts a fresh store")
    data.setdefault("version", 1)
    return data


def save(book: dict[str, Any], path: Path | None = None) -> Path:
    path = path or outcomes_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(book, indent=1))
    return path


def record_id(record: dict[str, Any]) -> str:
    """One record per run, candidate and kind: adding the same run twice records nothing."""
    return f"{record.get('run') or record.get('added')}:{record.get('symbol')}:{record.get('kind')}"


def add(book: dict[str, Any], record: dict[str, Any]) -> bool:
    """Append a record unless one with its id is already there. True when it was added."""
    rid = record.get("id") or record_id(record)
    if any(r.get("id") == rid for r in book["records"]):
        return False
    book["records"].append({**record, "id": rid})
    return True


def open_records(book: dict[str, Any], as_of: date, every_days: int = OBSERVATION_DAYS) -> list[dict[str, Any]]:
    """Records due an observation: not yet seen at ``as_of``, or last seen ``every_days`` ago."""
    out = []
    for r in book["records"]:
        if not isinstance(r, dict):
            continue
        last = (r.get("observations") or [{}])[-1].get("as_of")
        if last is None:
            out.append(r)
            continue
        try:
            if (as_of - date.fromisoformat(str(last)[:10])).days >= every_days:
                out.append(r)
        except ValueError:
            out.append(r)
    return out


def annualized(total: float, days: int) -> float | None:
    """A total return over ``days`` as a yearly rate, or None when the time is too short to say."""
    if days < 1:
        return None
    if total <= -1:
        return -1.0
    return (1 + total) ** (365.25 / days) - 1


def window_of(record: dict[str, Any], as_of: date, years: int) -> dict[str, Any] | None:
    """One record at a ``years`` window, from the observation nearest that window, or None."""
    target = record.get("added")
    if not target:
        return None
    try:
        added = date.fromisoformat(str(target)[:10])
    except ValueError:
        return None
    want = added + timedelta(days=round(365.25 * years))
    if want > as_of:
        return None
    best = None
    for obs in record.get("observations") or []:
        try:
            when = date.fromisoformat(str(obs.get("as_of"))[:10])
        except ValueError:
            continue
        if when < want:
            continue
        gap = (when - want).days
        if gap > WINDOW_GAP_DAYS:
            continue  # too long after the window to stand in for it: a six-year return is not a one-year one
        if best is None or gap < best[0]:
            best = (gap, obs)
    if best is None:
        return None
    obs = best[1]
    days = int(obs.get("days") or 0)
    realized = annualized(float(obs.get("total_return") or 0.0), days)
    bench = annualized(float(obs.get("benchmark_return") or 0.0), days) if obs.get("benchmark_return") is not None else None
    sc = record.get("scenarios") or {}
    central = (sc.get("central") or {}).get("irr")
    worst = (sc.get("worst") or {}).get("irr")
    best_irr = (sc.get("best") or {}).get("irr")
    return {"symbol": record.get("symbol"), "kind": record.get("kind"), "verdict": record.get("verdict"),
            "realized": realized, "benchmark": bench, "central": central, "worst": worst, "best": best_irr,
            "inside_envelope": None if realized is None or worst is None or best_irr is None else worst <= realized <= best_irr}
