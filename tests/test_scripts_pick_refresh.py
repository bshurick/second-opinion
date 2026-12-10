"""pick_refresh.py: what a rerun of a saved run has to redo, and price-only repricing."""

from __future__ import annotations

import datetime as dt
import json

from case_fixtures import write_case
from scripts_util import load_script, run_json

refresh = load_script("stock-screener/scripts/pick_refresh.py")

WHEN = dt.date(2026, 11, 10)
LATER = dt.date(2027, 2, 10)


def make_run(tmp_path, *, model=True):
    run = tmp_path / "pick-2026-11-10"
    run.mkdir(parents=True)
    (run / "selection.json").write_text(json.dumps({"version": 1, "as_of": "2026-11-10", "candidates": [
        {"ticker": "SAFE", "included": True, "rank": 1, "mechanical_rank": 1}]}))
    (run / "gate.out.json").write_text(json.dumps({"results": [
        {"symbol": "SAFE", "verdict": "pass", "price": 50.0, "central": {"name": "Base", "irr": 0.12, "value_per_share": 90.0},
         "worst": {"name": "Bear", "irr": 0.01, "value_per_share": 52.0}, "best": None, "stress": None}], "counts": {}}))
    if model:
        write_case(tmp_path, "SAFE", [("Base", 90.0), ("Bear", 52.0), ("Bull", 120.0)])
        runs = json.loads((tmp_path / "deep-SAFE" / "runs.json").read_text())
        for entry in runs:
            entry["at"] = "2026-11-10T12:00:00+00:00"
        (tmp_path / "deep-SAFE" / "runs.json").write_text(json.dumps(runs))
    return run


def flat(symbols, start, end=60.0):
    return {s: [{"date": start, "close": 50.0, "adj_close": 50.0}, {"date": "2027-02-10", "close": end, "adj_close": end}] for s in symbols}


def test_a_new_filing_means_research_not_repricing(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(refresh, ["--run", str(run), "--cases", str(tmp_path), "--as-of", LATER.isoformat(),
                                 "--filings", "injected"], capsys) if False else (None, None)
    refresh.filings_of = lambda symbol, since, until=None: [{"form": "10-Q", "filingDate": "2027-01-15", "accessionNumber": "a-1"}]
    refresh.history = lambda symbols, start: flat(symbols, start)
    rc, out = run_json(refresh, ["--run", str(run), "--cases", str(tmp_path), "--as-of", LATER.isoformat()], capsys)
    assert rc == 0, out
    assert out["finalists"]["SAFE"]["status"] == "research" and "10-Q" in out["finalists"]["SAFE"]["why"]
    assert out["new"] == ["SAFE"] and out["changed"] == []


def test_a_price_move_alone_reprices_without_an_agent(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    refresh.filings_of = lambda symbol, since, until=None: []
    refresh.history = lambda symbols, start: flat(symbols, start, end=75.0)  # +50%
    rc, out = run_json(refresh, ["--run", str(run), "--cases", str(tmp_path), "--as-of", LATER.isoformat(), "--repricing"], capsys)
    assert rc == 0, out
    assert out["finalists"]["SAFE"]["status"] == "repricing" and out["changed"] == ["SAFE"]
    runs = json.loads((tmp_path / "deep-SAFE" / "runs.json").read_text())
    assert runs[-1]["label"] == "refresh" and out["repricing"]["SAFE"]["run"] == len(runs)
    # the valuation now uses the price it measured: the central return moved
    assert json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())["price"] == 75.0
    central = next(s for s in out["repricing"]["SAFE"]["scenarios"] if s["value_per_share"])
    assert central["irr"] is not None and central["irr"] != 0.12


def test_an_unchanged_finalist_is_reused(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    refresh.filings_of = lambda symbol, since, until=None: []
    refresh.history = lambda symbols, start: flat(symbols, start, end=50.5)  # within the threshold
    rc, out = run_json(refresh, ["--run", str(run), "--cases", str(tmp_path), "--as-of", LATER.isoformat()], capsys)
    assert rc == 0 and out["finalists"]["SAFE"]["status"] == "current" and out["reused"] == ["SAFE"]


def test_an_unreadable_filing_index_calls_nothing_current(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    def broken(symbol, since, until=None):
        raise RuntimeError("EDGAR is down")
    refresh.filings_of = broken
    refresh.history = lambda symbols, start: flat(symbols, start)
    rc, out = run_json(refresh, ["--run", str(run), "--cases", str(tmp_path), "--as-of", LATER.isoformat()], capsys)
    assert rc == 0 and "NO_FILINGS" in {f["code"] for f in out["flags"]}
    assert out["reused"] == [] and out["finalists"]["SAFE"]["status"] == "research"


def test_a_finalist_with_no_model_is_invalidated(tmp_path, capsys) -> None:
    run = make_run(tmp_path, model=False)
    refresh.filings_of = lambda symbol, since, until=None: []
    refresh.history = lambda symbols, start: flat(symbols, start)
    rc, out = run_json(refresh, ["--run", str(run), "--cases", str(tmp_path), "--as-of", LATER.isoformat()], capsys)
    assert rc == 0 and out["finalists"]["SAFE"]["status"] == "research" and out["invalidated"] == ["SAFE"]
