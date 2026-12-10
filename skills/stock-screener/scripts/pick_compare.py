#!/usr/bin/env python3
"""Usage: pick_compare.py --runs DIR[,DIR...] [--as-of YYYY-MM-DD]

Compares the deep picker's selectors on the same stored candidates, from the selection records the
runs already keep. Nothing is fetched and nothing is ranked for the person: it answers "would
another rule have chosen differently from the coordinator, and by how much?" so a selector can be
promoted on evidence instead of assertion.

The three selectors, over every candidate in a run's record:

- ``coordinator`` — the recorded order: the finalists by their ``rank``, then the rest by the
  record's ``mechanical_rank``.
- ``deterministic`` — the price-first baseline: the recorded price score, then the mechanical rank.
- ``evidence`` — the same, with the quick value's central annual return (the preflight) breaking a
  tie the score leaves: one deterministic figure, applied to every candidate alike, so scores from
  different batches are compared on something other than the reader's own scale.

Reports per run, and pooled: each selector's order; the pairwise Spearman correlation of those
orders (tie-aware, so an equal score does not invent a difference); the overlap of each selector's
top N with the coordinator's finalists, where N is how many the coordinator chose; and how many
candidates each selector would add that the coordinator passed on. A run whose record predates the
preflight is flagged ``NO_PREFLIGHT`` and its evidence comparison is null rather than scored;
fewer than five candidates raises ``SMALL_SAMPLE``.

This decides nothing. Its docstring and the skill's step say so: a selector is promoted only after
the comparison has been run on data the selector was not tuned on, and no winner is named here.

Output: {"runs": [{"run", "candidates", "order": {selector: [tickers]}, "finalists": [tickers],
"agreement": {"<a>_vs_<b>": r | null}, "top_n_overlap": {"<a>_vs_<b>": {"n", "shared", "jaccard"}},
"would_add": {selector: [tickers]}}], "pooled": {"runs", "agreement": {...}}, "flags": [...]}.
Exit 2 with {"error"} on a folder without a selection record. stdin is unused.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

from second_opinion import output, ranks  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402

SELECTORS = ("coordinator", "deterministic", "evidence")
MIN_CANDIDATES = 5


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"pick_compare.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="pick_compare.py", add_help=False)
    p.add_argument("--runs", required=True, metavar="DIR[,DIR...]")
    p.add_argument("--as-of", dest="as_of")
    return p


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _central(row: dict) -> float | None:
    pre = row.get("preflight") if isinstance(row.get("preflight"), dict) else {}
    value = pre.get("central")
    return float(value) if _num(value) else None


def _order(rows: list[dict], selector: str) -> list[str]:
    """The tickers in one selector's order."""
    def key(row: dict):
        included = bool(row.get("included"))
        rank = row.get("rank") if _num(row.get("rank")) else 10 ** 6
        mech = row.get("mechanical_rank") if _num(row.get("mechanical_rank")) else 10 ** 6
        score = row.get("score") if _num(row.get("score")) else -1
        central = _central(row)
        if selector == "coordinator":
            return (0 if included else 1, rank if included else mech, str(row.get("ticker")))
        if selector == "deterministic":
            return (-score, mech, str(row.get("ticker")))
        return (-score, -(central if central is not None else -9), mech, str(row.get("ticker")))

    return [str(r.get("ticker")) for r in sorted(rows, key=key)]


def _spearman(a: list[str], b: list[str]) -> float | None:
    common = [t for t in a if t in set(b)]
    if len(common) < MIN_CANDIDATES:
        return None
    return ranks.spearman([float(a.index(t)) for t in common], [float(b.index(t)) for t in common])


def _overlap(a: list[str], b: list[str], n: int) -> dict:
    left, right = set(a[:n]), set(b[:n])
    shared = sorted(left & right)
    union = left | right
    return {"n": n, "shared": shared, "jaccard": round(len(shared) / len(union), 4) if union else None}


def _side(folder: Path, flags: list[dict]) -> dict:
    data = _read(folder / "selection.json")
    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        raise InvalidInput(f"{folder} has no selection.json; run pick_select.py --run {folder} first")
    rows = [r for r in data["candidates"] if isinstance(r, dict) and r.get("ticker")]
    if not any(_central(r) is not None for r in rows):
        flags.append({"code": "NO_PREFLIGHT", "message": f"{folder.name}: the record predates the preflight, so the evidence selector is not scored"})
    if len(rows) < MIN_CANDIDATES:
        flags.append({"code": "SMALL_SAMPLE", "message": f"{folder.name}: {len(rows)} candidates; a correlation over these turns on one or two"})
    order = {s: _order(rows, s) for s in SELECTORS}
    finalists = [str(r["ticker"]) for r in sorted((r for r in rows if r.get("included")),
                                                  key=lambda r: r.get("rank") if _num(r.get("rank")) else 10 ** 6)]
    n = max(1, len(finalists))
    evidence_ok = any(_central(r) is not None for r in rows)
    agreement = {}
    for i, a in enumerate(SELECTORS):
        for b in SELECTORS[i + 1:]:
            key = f"{a}_vs_{b}"
            agreement[key] = None if (b == "evidence" and not evidence_ok) else _spearman(order[a], order[b])
    return {"run": folder.name, "candidates": len(rows), "order": order, "finalists": finalists,
            "agreement": agreement,
            "top_n_overlap": {f"{s}_vs_coordinator": _overlap(order[s], order["coordinator"], n) for s in SELECTORS if s != "coordinator"},
            "would_add": {s: [t for t in order[s][:n] if t not in finalists] for s in SELECTORS if s != "coordinator"}}


def run(args: list[str]) -> dict:
    ns = parser().parse_args(args)
    flags: list[dict] = []
    folders = [Path(p.strip()).expanduser() for p in str(ns.runs).split(",") if p.strip()]
    if not folders:
        raise InvalidInput("--runs names no run folder")
    sides = [_side(f, flags) for f in folders]
    pooled: dict[str, list[float]] = {}
    for side in sides:
        for key, value in side["agreement"].items():
            if value is not None:
                pooled.setdefault(key, []).append(value)
    summary = {key: {"median": round(statistics.median(vals), 4), "runs": len(vals)} for key, vals in pooled.items()}
    return {"runs": sides, "pooled": {"runs": len(sides), "agreement": summary}, "flags": flags}


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
