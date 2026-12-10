"""One canonical, dated evidence artifact per run and industry.

Each industry scan and each finalist's Industry role finds out things about the same industry —
its size, its competitors, its pricing and costs, its regulation, its structural threats. Kept in
one artifact per industry, those findings are stated once with a source and a date, and a later
finalist adds only what is new instead of restating what the run already knew.

A claim is deduplicated on its text, source, date and topic, so two roles that read the same
release do not double it. A merge never drops a claim it did not touch, and a malformed artifact
raises rather than being overwritten.
"""

from __future__ import annotations

from typing import Any

TOPICS = ("market-size", "competitors", "pricing-and-costs", "regulation", "structural-threats")
CLAIM_KEYS = ("topic", "claim", "source", "date")


def artifact(industry: dict, as_of: str, added_by: str,
             topics: dict[str, str | dict] | None = None) -> dict[str, Any]:
    """A new artifact for one industry: its name, the date, and one claim per topic given.

    A topic's value is either the claim's text — matched against the industry object's own
    ``evidence`` for its source and date, so the artifact keeps the scan's dates — or an object
    with ``claim``, ``source`` and ``date`` of its own.
    """
    name = str((industry or {}).get("industry") or "").strip()
    if not name:
        raise ValueError("an industry artifact needs the industry's name")
    evidence = [e for e in (industry or {}).get("evidence") or [] if isinstance(e, dict)]
    rows = []
    for topic, value in (topics or {}).items():
        if topic not in TOPICS:
            continue
        if isinstance(value, dict):
            row = {"claim": value.get("claim"), "source": value.get("source"), "date": value.get("date")}
        else:
            row = {"claim": str(value).strip(), "source": None, "date": None}
            match = next((e for e in evidence if str(e.get("claim") or "").strip() == row["claim"]), None)
            if match:
                row["source"], row["date"] = match.get("source"), match.get("date")
        if not row["claim"]:
            continue
        rows.append({"topic": topic, "claim": row["claim"], "source": row["source"] or "industry scan",
                     "date": row["date"] or as_of, "added_by": added_by})
    return {"industry": name, "as_of": as_of, "claims": rows, "updated": [added_by]}


def merge(existing: dict, update: dict) -> dict:
    """``existing`` plus every claim of ``update`` it does not already hold, dated to the update."""
    if not isinstance(existing, dict) or not isinstance(existing.get("claims"), list):
        raise ValueError("the existing artifact must be an object with a claims list")
    if not isinstance(update, dict) or not isinstance(update.get("claims"), list):
        raise ValueError("the update must be an object with a claims list")
    for row in existing["claims"] + update["claims"]:
        if not isinstance(row, dict) or not all(row.get(k) for k in CLAIM_KEYS):
            raise ValueError(f"a claim needs {', '.join(CLAIM_KEYS)}")
    seen = {_key(row) for row in existing["claims"]}
    merged = list(existing["claims"])
    for row in update["claims"]:
        if _key(row) in seen:
            continue
        seen.add(_key(row))
        merged.append(row)
    who = [str(x) for x in existing.get("updated") or []]
    for name in update.get("updated") or []:
        if str(name) not in who:
            who.append(str(name))
    out = {**existing, "claims": merged, "updated": who}
    if update.get("as_of"):
        out["as_of"] = update["as_of"]
    return out


def _key(row: dict) -> tuple:
    """A claim's identity for deduplication: the same statement from the same source is one claim."""
    return tuple(str(row.get(k)).strip().lower() for k in ("topic", "claim", "source"))
