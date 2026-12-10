#!/usr/bin/env python3
"""Usage: pick_outcomes.py add --run DIR [--cases DIR] [--controls N] [--as-of DATE]
       pick_outcomes.py update [--as-of DATE] [--every-days N] [--benchmark SYMBOL]
       pick_outcomes.py report [--as-of DATE]
       pick_outcomes.py list

The forward record of the deep picker: what happened to every finalist, failures included, and to
a predetermined control sample of the candidates it passed on. The store is
``<plugin data dir>/outcomes.json``, its own file — never the picks store and never the watchlist.

``add`` reads a run folder's ``selection.json`` and ``gate.out.json`` (with ``--cases``, each
finalist's ``model.out.json`` for its horizon and model digest) and records one entry per gate
result — pass, pass_flagged and fail — plus ``--controls`` (default 3) candidates the selection
excluded, taken in the order of the mechanical rank it recorded. That rule never sees an outcome,
which is what makes the control a comparison rather than a post-hoc pick. Running ``add`` twice on
the same run records nothing the second time.

``update`` appends one observation to every open record: the total return (adjusted closes) and
the benchmark's from the day the run was assembled to ``--as-of``, with the days elapsed. A record
is due again after ``--every-days`` (default 30). A symbol with no price history is left open and
marked ``unobservable``; it is counted, never dropped.

``report`` compares each record's realized annualized return with the scenario it was valued under
at one, three and five years (whichever the elapsed time reaches): the error against the central,
worst and best cases, whether the result landed inside the scenario envelope, the excess over the
benchmark, the medians by gate verdict, and selected against control. It reports what has been
observed and claims nothing about accuracy: with a handful of records those figures say nothing yet,
and ``SMALL_SAMPLE`` says so.

Output: ``add`` {"out", "recorded", "finalists", "controls", "flags"}; ``update`` {"out",
"observed", "unobservable", "records", "flags"}; ``report`` {"as_of", "records", "coverage",
"windows", "flags"}; ``list`` {"out", "records"} as plain rows. Exit 2 with ``{"error"}`` on a run
folder without a selection or gate, a bad date, or a corrupt store. Exit 5 when a price source
fails. stdin is unused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import statistics
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

from second_opinion import outcomes, output  # noqa: E402
from second_opinion.errors import ApiError, InvalidInput  # noqa: E402

WINDOWS = (1, 3, 5)
SMALL_SAMPLE = 15


def history(tickers: list[str], start: str) -> dict[str, list[dict]]:
    from second_opinion import market

    return market.close_histories(tickers, start)


def _load() -> dict:
    """The store, with a corrupt file reported as bad input (exit 2) rather than a runtime fault."""
    try:
        return outcomes.load()
    except ApiError as exc:
        raise InvalidInput(str(exc)) from exc


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"pick_outcomes.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="pick_outcomes.py", add_help=False)
    sub = p.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", add_help=False)
    add.add_argument("--run", required=True)
    add.add_argument("--cases")
    add.add_argument("--controls", type=int, default=3)
    add.add_argument("--as-of", dest="as_of")
    upd = sub.add_parser("update", add_help=False)
    upd.add_argument("--as-of", dest="as_of")
    upd.add_argument("--every-days", dest="every_days", type=int, default=outcomes.OBSERVATION_DAYS)
    upd.add_argument("--benchmark", default="SPY")
    rep = sub.add_parser("report", add_help=False)
    rep.add_argument("--as-of", dest="as_of")
    sub.add_parser("list", add_help=False)
    return p


def _read(path: Path):
    import json

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _date(value: str | None, what: str) -> dt.date:
    raw = value or dt.date.today().isoformat()
    try:
        return dt.date.fromisoformat(raw)
    except ValueError as exc:
        raise InvalidInput(f"{what} must be YYYY-MM-DD, got {raw!r}") from exc


def _scenarios(result: dict) -> dict:
    def one(key: str) -> dict | None:
        row = result.get(key)
        if not isinstance(row, dict):
            return None
        return {"name": row.get("name"), "irr": row.get("irr"), "value": row.get("value_per_share")}

    return {"central": one("central"), "worst": one("worst"), "best": one("best")}


def _prices(tickers: list[str], start: str) -> dict[str, list[dict]]:
    """Daily closes for the records; a source that fails is exit 5, not a quiet empty map."""
    return history(_unique(tickers), start)


def _unique(tickers: list[str]) -> list[str]:
    return list(dict.fromkeys(t for t in tickers if t))


def _close_on(bars: list[dict], when: dt.date) -> dict | None:
    for bar in bars:
        try:
            if dt.date.fromisoformat(str(bar.get("date"))[:10]) >= when:
                return bar
        except ValueError:
            continue
    return None


def do_add(ns, capsys) -> dict:
    run_dir = Path(ns.run).expanduser()
    selection = _read(run_dir / "selection.json")
    gate = _read(run_dir / "gate.out.json")
    if not isinstance(selection, dict) or not isinstance(selection.get("candidates"), list):
        raise InvalidInput(f"{run_dir} has no selection.json; run pick_select.py --run {run_dir} first")
    if not isinstance(gate, dict) or not isinstance(gate.get("results"), list):
        raise InvalidInput(f"{run_dir} has no gate.out.json; run pick_assemble.py --run {run_dir} first")
    # The record starts when the run was assembled, not when add happened to be called: the
    # scenarios were valued at that date's price, and the realized return is measured from it.
    assembled = str(selection.get("as_of") or "")[:10]
    added = _date(ns.as_of or assembled or None, "--as-of")
    cases = Path(ns.cases).expanduser() if ns.cases else run_dir.resolve().parent
    book = _load()
    flags: list[dict] = []

    records = []
    for result in gate["results"]:
        symbol = str(result.get("symbol") or "")
        if not symbol:
            continue
        model = _read(cases / f"deep-{symbol}" / "model.out.json")
        model = model if isinstance(model, dict) else {}
        records.append({"added": added.isoformat(), "run": str(run_dir.name), "symbol": symbol, "kind": "finalist",
                        "verdict": result.get("verdict"), "price": result.get("price"),
                        "horizon": model.get("horizon"), "model_digest": model.get("input_digest"),
                        "scenarios": _scenarios(result), "observations": []})

    finalist_symbols = {r["symbol"] for r in records}
    excluded = sorted((row for row in selection["candidates"]
                       if isinstance(row, dict) and row.get("ticker") and not row.get("included")
                       and str(row["ticker"]) not in finalist_symbols),
                      key=lambda row: (row.get("mechanical_rank") if isinstance(row.get("mechanical_rank"), int) else 10 ** 6,
                                       str(row["ticker"])))
    for row in excluded[: max(0, int(ns.controls))]:
        records.append({"added": added.isoformat(), "run": str(run_dir.name), "symbol": str(row["ticker"]), "kind": "control",
                        "verdict": None, "price": None, "horizon": None, "model_digest": None,
                        "scenarios": {"central": None, "worst": None, "best": None}, "observations": []})

    written = [r for r in records if outcomes.add(book, r)]
    if written:
        path = outcomes.save(book)
    else:
        path = outcomes.outcomes_path()
    if ns.controls and not excluded:
        flags.append({"code": "NO_CONTROLS", "message": "the selection excluded nobody, so there is no control sample to compare against"})
    return {"out": str(path), "recorded": len(written), "finalists": sum(1 for r in written if r["kind"] == "finalist"),
            "controls": sum(1 for r in written if r["kind"] == "control"), "flags": flags}


def do_update(ns, capsys) -> dict:
    as_of = _date(ns.as_of, "--as-of")
    book = _load()
    due = outcomes.open_records(book, as_of, max(0, int(ns.every_days)))
    if not due:
        return {"out": str(outcomes.outcomes_path()), "observed": 0, "unobservable": [], "records": len(book["records"]), "flags": []}
    start = min(str(r.get("added"))[:10] for r in due)
    try:
        bars = _prices([str(r.get("symbol")) for r in due] + [ns.benchmark], start)
    except Exception as exc:  # noqa: BLE001 - the documented exit 5 for a price source that fails
        raise ApiError(f"the price source failed: {exc}", code="PRICES_UNAVAILABLE") from exc
    observed, unobservable = 0, []
    for record in due:
        added = dt.date.fromisoformat(str(record.get("added"))[:10])
        move = _then(bars.get(str(record.get("symbol")).upper()) or [], added, as_of) if added <= as_of else None
        if move is None:
            record["unobservable"] = True
            unobservable.append(record["symbol"])
            continue
        record.pop("unobservable", None)
        bench = _then(bars.get(ns.benchmark.upper()) or [], added, as_of)
        record.setdefault("observations", []).append({"as_of": as_of.isoformat(), "days": move["days"],
                                                      "total_return": round(move["total"], 4),
                                                      "benchmark_return": None if bench is None else round(bench["total"], 4)})
        observed += 1
    outcomes.save(book)
    flags = [{"code": "PRICES_UNAVAILABLE", "message": f"no price history for {', '.join(sorted(unobservable))}; they stay open"}] if unobservable else []
    return {"out": str(outcomes.outcomes_path()), "observed": observed, "unobservable": sorted(unobservable),
            "records": len(book["records"]), "flags": flags}


def _then(bars: list[dict], added: dt.date, as_of: dt.date) -> dict | None:
    """Total return from the first close on or after ``added`` to the last close on or before ``as_of``."""
    if not bars:
        return None
    first = _close_on(bars, added)
    last = None
    for bar in bars:
        try:
            if dt.date.fromisoformat(str(bar.get("date"))[:10]) <= as_of:
                last = bar
        except ValueError:
            continue
    if first is None or last is None or not first.get("adj_close") or not last.get("adj_close"):
        return None
    days = (_dt(last["date"]) - _dt(first["date"])).days
    if days < 1:
        return None
    return {"total": last["adj_close"] / first["adj_close"] - 1, "days": days}


def _dt(value: object) -> dt.date:
    return dt.date.fromisoformat(str(value)[:10])


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 4) if values else None


def _block(rows: list[dict], key: str) -> dict:
    vals = [r[key] for r in rows if isinstance(r.get(key), float)]
    return {"median": _median(vals), "records": len(vals)}


def do_report(ns, capsys) -> dict:
    as_of = _date(ns.as_of, "--as-of")
    book = _load()
    flags: list[dict] = []
    windows = []
    for years in WINDOWS:
        rows = [w for w in (outcomes.window_of(r, as_of, years) for r in book["records"]) if w is not None and w["realized"] is not None]
        if not rows:
            continue
        errors = [r["realized"] - r["central"] for r in rows if r["central"] is not None]
        vs_worst = [r["realized"] - r["worst"] for r in rows if r["worst"] is not None]
        vs_best = [r["realized"] - r["best"] for r in rows if r["best"] is not None]
        inside = [r for r in rows if r["inside_envelope"] is not None]
        by_verdict: dict[str, dict] = {}
        for r in rows:
            key = r.get("verdict") or "control"
            by_verdict.setdefault(key, {"records": 0, "excess": []})
            by_verdict[key]["records"] += 1
            if r["benchmark"] is not None:
                by_verdict[key]["excess"].append(r["realized"] - r["benchmark"])
        selected = [r["realized"] for r in rows if r["kind"] == "finalist"]
        control = [r["realized"] for r in rows if r["kind"] == "control"]
        windows.append({
            "years": years, "records": len(rows),
            "realized_vs_central": {"median": _median(errors), "records": len(errors)},
            "realized_vs_worst": {"median": _median(vs_worst), "records": len(vs_worst)},
            "realized_vs_best": {"median": _median(vs_best), "records": len(vs_best)},
            "envelope_share": round(sum(1 for r in inside if r["inside_envelope"]) / len(inside), 4) if inside else None,
            "benchmark_excess": _block([{**r, "excess": r["realized"] - r["benchmark"]} if r["benchmark"] is not None else r
                                        for r in rows], "excess"),
            "by_verdict": {k: {"records": v["records"], "benchmark_excess_median": _median(v["excess"])} for k, v in sorted(by_verdict.items())},
            "selected_vs_control": {"selected": _median(selected), "control": _median(control),
                                    "selected_records": len(selected), "control_records": len(control)},
        })
    recorded = [r for r in book["records"] if isinstance(r, dict)]
    observed = [r for r in recorded if r.get("observations")]
    coverage = {"recorded": len(recorded), "observed": len(observed), "unobservable": sum(1 for r in recorded if r.get("unobservable"))}
    if not recorded:
        flags.append({"code": "NO_RECORDS", "message": "no forward records yet; run pick_outcomes.py add after a picker run"})
    elif len(observed) < SMALL_SAMPLE:
        flags.append({"code": "SMALL_SAMPLE", "message": f"{len(observed)} records observed: these figures say nothing about accuracy yet, and are not a claim that they will"})
    if observed and not windows:
        flags.append({"code": "NO_WINDOW_REACHED", "message": "no record has been observed for a full year yet"})
    return {"as_of": as_of.isoformat(), "records": len(recorded), "coverage": coverage, "windows": windows, "flags": flags}


def do_list(ns, capsys) -> dict:
    book = _load()
    rows = [{"symbol": r.get("symbol"), "kind": r.get("kind"), "verdict": r.get("verdict"), "added": r.get("added"),
             "observations": len(r.get("observations") or []), "unobservable": bool(r.get("unobservable"))}
            for r in book["records"] if isinstance(r, dict)]
    return {"out": str(outcomes.outcomes_path()), "records": rows}


def run(args: list[str]) -> dict:
    ns = parser().parse_args(args)
    if ns.command == "add":
        return do_add(ns, None)
    if ns.command == "update":
        return do_update(ns, None)
    if ns.command == "report":
        return do_report(ns, None)
    return do_list(ns, None)


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
