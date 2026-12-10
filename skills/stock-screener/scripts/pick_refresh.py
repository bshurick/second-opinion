#!/usr/bin/env python3
"""Usage: pick_refresh.py --run DIR [--cases DIR] [--as-of DATE] [--price-move R] [--repricing]

What a rerun of a saved picker run has to redo, and the cheap part of it done without an agent.
Nothing is scheduled: this is a command the coordinator runs when the person asks for a refresh.

For each finalist in the run's ``selection.json`` and ``gate.out.json`` it asks two questions: has
a filing that can change the story arrived since the case's last model run (a 10-K, a 10-Q, or an
8-K Item 2.02), and has the price moved more than ``--price-move`` (default 5%) since the valuation
used it. A finalist with neither is ``current`` and its research is reused.

A finalist is classified one of three ways:

- ``research`` — a new filing, a high-stakes belief the case's own ``deep_resume.py`` says is
  contradicted, or no valuation at all. Its research has to be redone; ``--repricing`` does not
  touch it.
- ``repricing`` — only the price moved. With ``--repricing`` the model is re-run through
  ``deep_run.py --label refresh`` in its case folder: the valuation engine, no research agent.
- ``current`` — nothing changed that can move the value.

Output: {"as_of", "new": [SYM], "changed": [SYM], "reused": [SYM], "invalidated": [SYM],
"finalists": {SYM: {"status", "why", "last_run", "price_move"}}, "repricing": {SYM: <deep_run
output>}, "flags": [...]}. ``NO_FILINGS`` means the filing index could not be read, so nothing is
called current; ``PRICES_UNAVAILABLE`` means a price could not be fetched; ``NO_SELECTION`` names a
run folder without a selection record.

Exit 2 with {"error"} on a folder that is not a run folder or a bad date. stdin is unused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import importlib.util
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

from second_opinion import edgar, output, resume  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402

RESEARCH_FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A")
RESULTS_ITEM = "2.02"  # an 8-K's earnings release


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"pick_refresh.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="pick_refresh.py", add_help=False)
    p.add_argument("--run", required=True)
    p.add_argument("--cases")
    p.add_argument("--as-of", dest="as_of")
    p.add_argument("--price-move", dest="price_move", type=float, default=0.05)
    p.add_argument("--repricing", action="store_true")
    return p


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def filings_of(symbol: str, since: str | None, until: str | None = None) -> list[dict]:
    """The filings that can change a story, filed after ``since`` and on or before ``until``."""
    cik, _ = edgar.cik_for(symbol)
    rows = edgar.submissions(cik).get("filings") or []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        form = str(row.get("form") or "")
        date = str(row.get("filingDate") or "")[:10]
        if since and date <= since:
            continue
        if until and date > until:
            continue
        if form in RESEARCH_FORMS or (form == "8-K" and RESULTS_ITEM in str(row.get("items") or "")):
            out.append({"form": form, "filingDate": date, "accessionNumber": row.get("accessionNumber")})
    return out


def history(symbols: list[str], start: str) -> dict:
    from second_opinion import market

    return market.close_histories(symbols, start)


def _price_move(bars: list[dict], since: str, until: str | None = None) -> float | None:
    """The last close on or before ``until`` against the close at the valuation date, as a fraction."""
    bars = [b for b in bars if not until or str(b.get("date"))[:10] <= until]
    if not bars:
        return None
    at = next((b for b in bars if str(b.get("date"))[:10] >= since), None)
    last = bars[-1]
    if not at or not at.get("adj_close") or not last.get("adj_close"):
        return None
    return float(last["adj_close"]) / float(at["adj_close"]) - 1


def _last_run(case: Path) -> tuple[str | None, str | None]:
    runs = _read(case / "runs.json")
    if not isinstance(runs, list) or not runs or not isinstance(runs[-1], dict):
        return None, None
    return str(runs[-1].get("at") or "")[:10] or None, runs[-1].get("model_digest")


def _reprice(case: Path, price: float | None) -> dict:
    """Re-run the valuation engine in the case at the price now, no research.

    The price is an input: writing it into ``model.json`` before ``deep_run.py --label refresh``
    is what makes the run a re-price. Without it the engine would value the company at the old
    price and report the same returns.
    """
    if price is not None and price > 0:
        params = _read(case / "model.json")
        if isinstance(params, dict) and params.get("price") != price:
            params["price"] = round(float(price), 4)
            (case / "model.json").write_text(json.dumps(params, indent=2) + "\n", encoding="utf-8")
    path = _HERE.parents[1] / "valuation" / "scripts" / "deep_run.py"
    spec = importlib.util.spec_from_file_location("pick_refresh_deep_run", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    import contextlib
    import io

    buf, stdout = io.StringIO(), sys.stdout
    sys.stdout = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = mod.main(["--case", str(case), "--label", "refresh"])
    finally:
        sys.stdout = stdout
    if code != 0:
        raise InvalidInput(f"{case.name}: deep_run.py exited {code} on the refresh")
    return json.loads(buf.getvalue())


def run(args: list[str]) -> dict:
    ns = parser().parse_args(args)
    run_dir = Path(ns.run).expanduser()
    if not run_dir.is_dir():
        raise InvalidInput(f"{run_dir} is not a run folder")
    as_of = ns.as_of or dt.date.today().isoformat()
    try:
        as_of_date = dt.date.fromisoformat(as_of)
    except ValueError as exc:
        raise InvalidInput(f"--as-of must be YYYY-MM-DD, got {as_of!r}") from exc
    selection = _read(run_dir / "selection.json")
    gate = _read(run_dir / "gate.out.json")
    flags: list[dict] = []
    if not isinstance(selection, dict) or not isinstance(selection.get("candidates"), list):
        flags.append({"code": "NO_SELECTION", "message": f"{run_dir} has no selection.json; there is nothing to refresh"})
        selection = {"candidates": []}
    cases = Path(ns.cases).expanduser() if ns.cases else run_dir.resolve().parent
    results = {str(r.get("symbol")): r for r in (gate or {}).get("results") or [] if isinstance(r, dict)}
    finalists = [str(r["ticker"]) for r in selection["candidates"]
                 if isinstance(r, dict) and r.get("included") and r.get("ticker")]

    detail: dict[str, dict] = {}
    new, changed, reused, invalidated = [], [], [], []
    filings_down = False
    for symbol in finalists:
        case = cases / f"deep-{symbol}"
        last_run, _ = _last_run(case)
        model = (case / "model.json").is_file()
        why, status = "", ""
        try:
            fresh = filings_of(symbol, last_run, as_of)
        except Exception:  # noqa: BLE001 - an unreadable index must not pass for quiet
            filings_down = True
            fresh, why = [], "the filing index could not be read"
        believed = resume.contradicted(case)
        since = (results.get(symbol) or {}).get("as_of") or last_run or "2020-01-01"
        move, last_price, measured = None, None, False
        try:
            bars = history([symbol], since).get(symbol) or []
            move = _price_move(bars, since, as_of)
            last_price = float(bars[-1]["adj_close"]) if bars and bars[-1].get("adj_close") else None
            measured = move is not None
        except Exception:  # noqa: BLE001 - a price that cannot be fetched is reported, not fatal
            bars = []
        if not measured:
            # nothing was measured, so nothing about this finalist is known to be unchanged
            flags.append({"code": "PRICES_UNAVAILABLE", "message": f"{symbol}: no price history since {since}, so its move is unknown and it is not called current"})
            status, why = "research", f"no price history since {since}, so a re-price cannot be judged"
            new.append(symbol)
            detail[symbol] = {"status": status, "why": why, "last_run": last_run, "price_move": None, "price": None}
            continue
        moved = move is not None and abs(move) >= ns.price_move
        if not model:
            status, why = "research", "no valuation to re-price"
            invalidated.append(symbol)
        elif fresh:
            status, why = "research", "new filing: " + ", ".join(f"{f['form']} {f['filingDate']}" for f in fresh[:3])
            new.append(symbol)
        elif believed:
            status, why = "research", "contradicted belief: " + ", ".join(str(b["id"]) for b in believed[:3])
            new.append(symbol)
        elif moved:
            status, why = "repricing", f"price moved {move:+.1%} with no new filing"
            changed.append(symbol)
        else:
            status, why = "current", "no new filing and no material price move"
            reused.append(symbol)
        detail[symbol] = {"status": status, "why": why or "the filing index could not be read",
                          "last_run": last_run, "price_move": None if move is None else round(move, 4),
                          "price": None if last_price is None else round(last_price, 4)}
        if filings_down and status != "research":
            # a filing may exist that the index could not show, so nothing is called current
            detail[symbol]["status"], detail[symbol]["why"] = "research", "the filing index could not be read"
            (reused if status == "current" else changed).remove(symbol)
            new.append(symbol)

    repriced: dict[str, dict] = {}
    if ns.repricing:
        for symbol in changed:
            case = cases / f"deep-{symbol}"
            try:
                repriced[symbol] = _reprice(case, detail[symbol].get("price"))
            except (InvalidInput, OSError, ValueError) as exc:
                flags.append({"code": "REPRICING_FAILED", "message": f"{symbol}: {exc}"})
    if filings_down:
        flags.append({"code": "NO_FILINGS", "message": "the filing index could not be read for at least one finalist, so nothing is called current"})
    return {"as_of": as_of_date.isoformat(), "new": new, "changed": changed, "reused": reused,
            "invalidated": invalidated, "finalists": detail, "repricing": repriced, "flags": flags}


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
