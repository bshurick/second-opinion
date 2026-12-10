#!/usr/bin/env python3
"""Usage: pick_replay.py --old DIR --new DIR [--meta FILE] [--meta-new FILE]

Compares two deep-picker run folders on the same company set: what two runs of different wiring
spent, and whether they reached the same answer. Pure file work, nothing fetched. This is an
ENGINEERING comparison, not an investment backtest: it says what a run cost and how far its output
moved, never whether its picks will do well.

Reads from each run folder: ``budget.json`` (the searches each role used), ``pick.json`` (missing
roles, the funnel's candidates and the dated evidence behind them) or ``picks-notes.json``,
``gate.out.json`` (the verdicts) and ``selection.json`` (the finalists and their mechanical ranks).
A run folder that cannot supply one of these is reported in ``flags``, not an error: a replay is
most useful when a stage is missing.

``--meta`` and ``--meta-new`` take what the run folder cannot hold — the session's own record::

    {"agents": 31, "wall_seconds": 900, "tokens": 250000, "searches": 127}

Any key left out is null in the output, and a replay with no meta raises ``NO_META``: those
counts come from the session, not from the artifacts.

Output::

    {"old": DIR, "new": DIR,
     "measures": {"old": {"searches": {"by_role": {...}, "total": N}, "roles_missing": [...],
                          "dated_evidence": N, "selection": {"included": [...], "size": N},
                          "gate": {"pass", "pass_flagged", "fail"}, "valuations": N,
                          "valuations_per_pass": R | null,
                          "agents": N | null, "wall_seconds": N | null, "tokens": N | null},
                  "new": {...}},
     "agreement": {"finalists_shared": F | null, "rank_stability": R | null,
                   "verdict_changes": {"SYM": ["old", "new"]}},
     "flags": [{"code", "message"}]}

``finalists_shared`` is the Jaccard overlap of the two selections' finalists; ``rank_stability``
is ``ranks.spearman`` over the candidates both runs read, by mechanical rank (null when fewer than
five are shared or either side has no spread). Exit 2 with ``{"error"}`` only when a folder does
not exist. stdin is unused.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

from second_opinion import output, ranks  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"pick_replay.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="pick_replay.py", add_help=False)
    p.add_argument("--old", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--meta")
    p.add_argument("--meta-new", dest="meta_new")
    return p


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _evidence(items: object) -> int:
    """Dated evidence items: a claim with a source and a date, as the page shows them."""
    if not isinstance(items, list):
        return 0
    return sum(1 for e in items if isinstance(e, dict) and e.get("claim") and e.get("source") and e.get("date"))


def _side(run: Path, meta: dict | None, flags: list[dict]) -> dict:
    budget = _read(run / "budget.json")
    searches: dict = {"by_role": {}, "total": None}
    if isinstance(budget, dict) and isinstance(budget.get("used"), dict):
        used = {str(k): v for k, v in budget["used"].items() if _num(v)}
        searches = {"by_role": used, "total": int(sum(used.values()))}
    else:
        flags.append({"code": "BUDGET_MISSING", "message": f"{run.name} has no budget.json: the searches it used are unknown"})

    pick = _read(run / "pick.json")
    pick = pick if isinstance(pick, dict) else {}
    notes = _read(run / "picks-notes.json")
    notes = notes if isinstance(notes, dict) else {}
    missing = pick.get("missing_roles", notes.get("missing_roles")) or []

    evidence = sum(_evidence(i.get("evidence")) for i in pick.get("industries") or [] if isinstance(i, dict))
    evidence += sum(_evidence(t.get("evidence")) for t in pick.get("themes") or [] if isinstance(t, dict))
    evidence += sum(_evidence(c.get("evidence")) for c in pick.get("candidates") or [] if isinstance(c, dict))

    selection = _read(run / "selection.json")
    included: list[str] = []
    mech: dict[str, int] = {}
    if isinstance(selection, dict) and isinstance(selection.get("candidates"), list):
        for row in selection["candidates"]:
            if not isinstance(row, dict) or not row.get("ticker"):
                continue
            if row.get("included"):
                included.append(str(row["ticker"]))
            if _num(row.get("mechanical_rank")):
                mech[str(row["ticker"])] = int(row["mechanical_rank"])
    else:
        flags.append({"code": "SELECTION_MISSING", "message": f"{run.name} has no selection.json: the finalists and their ranks are unknown"})

    gate = _read(run / "gate.out.json") or (pick.get("gate") if isinstance(pick.get("gate"), dict) else None)
    verdicts = {}
    counts = {"pass": 0, "pass_flagged": 0, "fail": 0}
    if isinstance(gate, dict) and isinstance(gate.get("results"), list):
        for r in gate["results"]:
            if isinstance(r, dict) and r.get("symbol"):
                verdicts[str(r["symbol"])] = r.get("verdict")
        for v in verdicts.values():
            if v in counts:
                counts[v] += 1
    else:
        flags.append({"code": "GATE_MISSING", "message": f"{run.name} has no gate.out.json: the verdicts are unknown"})

    # each finalist has its own deep-SYM case beside the run: that is a valuation, not the
    # search budget's role of the same name (whose figure is a count of searches)
    valuations = sum(1 for path in run.parent.glob("deep-*") if path.is_dir())
    passes = counts["pass"] + counts["pass_flagged"]
    meta = meta if isinstance(meta, dict) else {}
    return {"searches": searches, "roles_missing": missing, "dated_evidence": evidence,
            "selection": {"included": included, "size": len(included)}, "gate": counts,
            "valuations": valuations, "valuations_per_pass": round(valuations / passes, 2) if passes else None,
            "agents": meta.get("agents"), "wall_seconds": meta.get("wall_seconds"), "tokens": meta.get("tokens"),
            "ranks": mech, "verdicts": verdicts}


def run(args: list[str]) -> dict:
    ns = parser().parse_args(args)
    flags: list[dict] = []
    sides = {}
    for name, raw in (("old", ns.old), ("new", ns.new)):
        folder = Path(raw).expanduser()
        if not folder.is_dir():
            raise InvalidInput(f"{folder} is not a run folder")
        meta_path = Path(ns.meta if name == "old" else ns.meta_new).expanduser() if (ns.meta if name == "old" else ns.meta_new) else None
        sides[name] = _side(folder, _read(meta_path) if meta_path else None, flags)

    shared = set(sides["old"]["selection"]["included"]) & set(sides["new"]["selection"]["included"])
    union = set(sides["old"]["selection"]["included"]) | set(sides["new"]["selection"]["included"])
    jaccard = round(len(shared) / len(union), 4) if union else None

    common = sorted(set(sides["old"]["ranks"]) & set(sides["new"]["ranks"]))
    stability = ranks.spearman([sides["old"]["ranks"][t] for t in common], [sides["new"]["ranks"][t] for t in common]) if common else None

    changes = {s: [sides["old"]["verdicts"].get(s), sides["new"]["verdicts"].get(s)]
               for s in sorted(set(sides["old"]["verdicts"]) | set(sides["new"]["verdicts"]))
               if sides["old"]["verdicts"].get(s) != sides["new"]["verdicts"].get(s)}

    if not (ns.meta or ns.meta_new):
        flags.append({"code": "NO_META", "message": "--meta/--meta-new carry the subagent count, wall time and tokens; without them those measures are null"})

    measures = {name: {k: v for k, v in side.items() if k not in ("ranks", "verdicts")} for name, side in sides.items()}
    return {"old": str(Path(ns.old).expanduser()), "new": str(Path(ns.new).expanduser()),
            "measures": measures,
            "agreement": {"finalists_shared": jaccard, "rank_stability": stability,
                          "shared": sorted(shared), "verdict_changes": changes},
            "flags": flags}


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
