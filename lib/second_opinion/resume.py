"""What a deep rerun has to redo: the roles whose evidence is missing or has been contradicted.

A deep valuation's case folder already holds what each research role concluded (``research/*.md``),
the beliefs the value rests on (``ledger.json``) and every model run (``runs.json``). A rerun does
not need to repeat a role whose findings are present and untouched; it does need one whose file is
missing, or whose belief a later dated entry contradicted. This module says which, so the rerun
targets changed beliefs instead of repeating every role.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

ROLES = ("forensic", "segments", "claims", "industry")
ROLE_FILES = {role: f"research/{role}.md" for role in ROLES}
# A belief returns work to the role that wrote about it (a ledger entry may name them in `roles`),
# and to the thread that examined it when the entry carries one. Only a high-stakes belief does:
# a doubtful medium-stake one is a reason to look again, not a reason to repeat every role.
RETURNING_STAKES = ("high",)
# A belief that names no role and has no thread of its own sends back the roles that read the
# filings; one with a thread sends only that thread back.
FILING_ROLES = ("forensic", "segments", "claims")


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _written(role: str, case: Path) -> tuple[bool, str | None]:
    path = case / ROLE_FILES[role]
    try:
        return True, date.fromtimestamp(path.stat().st_mtime).isoformat()
    except OSError:
        return False, None


def _after(belief: dict, written: str | None) -> bool:
    """Whether a belief's newest evidence is later than the findings file that answered it.

    A belief recorded before the role wrote, and never touched since, is what that role already
    considered; one whose evidence is dated after is news the role has not seen.
    """
    if not belief.get("when") or not written:
        return bool(belief.get("when"))  # an undated findings file cannot claim to have answered it
    return str(belief["when"]) > str(written)


def _days(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def contradicted(case: Path) -> list[dict]:
    """High-stakes beliefs a dated entry marked contradicted or doubtful, newest evidence first."""
    ledger = _read(case / "ledger.json")
    entries = ledger.get("entries") if isinstance(ledger, dict) else ledger
    out = []
    for entry in entries or []:
        if not isinstance(entry, dict) or entry.get("verdict") not in ("contradicted", "doubtful"):
            continue
        if str(entry.get("stakes") or "").lower() not in RETURNING_STAKES:
            continue
        dates = [d for d in (_days(e.get("date")) for e in entry.get("for") or [] if isinstance(e, dict)) if d]
        out.append({"id": entry.get("id") or entry.get("belief"), "verdict": entry.get("verdict"),
                    "stakes": entry.get("stakes"), "when": max(dates).isoformat() if dates else None,
                    "roles": [str(r) for r in entry.get("roles") or []],
                    "thread": entry.get("thread")})
    return sorted(out, key=lambda b: (b["when"] or "", b["id"] or ""), reverse=True)


def state(case: Path) -> dict:
    """The roles to redo and the roles to reuse, with the beliefs that sent each one back."""
    runs = _read(case / "runs.json")
    last = runs[-1].get("at") if isinstance(runs, list) and runs and isinstance(runs[-1], dict) else None
    model = _read(case / "model.json")
    roles: dict[str, dict] = {}
    bad = contradicted(case)
    todo: list[str] = []
    reused: list[str] = []
    for role in ROLES:
        present, written = _written(role, case)
        hit = [b["id"] for b in bad
               if _after(b, written) and ((b["roles"] and role in b["roles"])
                                          or (not b["roles"] and not b["thread"] and role in FILING_ROLES))]
        if not present:
            hit = hit or ["role findings absent"]
        roles[role] = {"file": ROLE_FILES[role], "present": present, "date": written,
                       "contradicted": hit}
        (todo if hit else reused).append(role)
    # the thread that examined a belief is part of the rerun when that belief came back
    threads = {}
    for belief in bad:
        name = belief.get("thread")
        if not name:
            continue
        path = Path(name) if Path(str(name)).suffix else Path("threads") / f"{name}.md"
        present = (case / path).is_file()
        threads[str(path)] = {"present": present, "belief": belief["id"]}
    todo += [t for t, row in threads.items() if not row["present"]]
    reused += [t for t, row in threads.items() if row["present"]]
    return {"roles": roles, "threads": threads, "todo": todo, "reused": reused,
            "contradicted": [b["id"] for b in bad],
            "model_digest": (model or {}).get("input_digest") if isinstance(model, dict) else None,
            "last_run": last}
