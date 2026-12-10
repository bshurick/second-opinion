"""pool.py joins the scanners' saved prospect tests into each candidate row."""

from __future__ import annotations

import json

from scripts_util import load_script

POOL = load_script("stock-screener/scripts/pool.py")


def make_run(tmp_path):
    run = tmp_path / "pick-2026-11-10"
    for sub in ("industries", "screen", "context"):
        (run / sub).mkdir(parents=True)
    (run / "industries" / "group1.json").write_text(json.dumps([
        {"sector": "Industrials", "industry": "Railroads", "verdict": "favored", "contrarian": False,
         "leaders": [{"ticker": "UNP", "trend": "gaining"}],
         "prospects": [{"ticker": "SAFE", "name": "Safe Rail", "market_cap": 2e9, "why": "cheap"},
                       {"ticker": "OTHER", "name": "Other Rail", "market_cap": 1e9, "why": "cheap"}],
         "evidence": [{"claim": "c", "source": "AAR", "date": "2026-09-30"}]}]))
    (run / "context" / "prospects.json").write_text(json.dumps({
        "as_of": "2026-11-09",
        "prospects": [{"ticker": "SAFE", "tests": {"trajectory": True, "cash": True, "price": False, "overlooked": None},
                       "tests_passed": 2, "size_ok": True, "flags": ["PROFIT_ABOVE_OPERATING_PROFIT"]}]}))
    (run / "screen" / "value.json").write_text(json.dumps({"survivors": [{"ticker": "OTHER", "market": {"market_cap": 1e9}}], "flags": [], "criteria": {}, "preset": "value",
                                                           "funnel": [], "universe": 1, "counts": {}}))
    return run


def test_a_saved_prospect_row_joins_the_pool(tmp_path, monkeypatch) -> None:
    run = make_run(tmp_path)
    monkeypatch.setattr(POOL, "run_health", lambda symbols, held, preset="health": (0, {"names": {}, "counts": {}}))
    POOL.run(["--run", str(run)])
    data = json.loads((run / "pool.json").read_text())
    rows = {r["ticker"]: r for r in data["names"]}
    assert rows["SAFE"]["prospects"] == {"tests": {"trajectory": True, "cash": True, "price": False, "overlooked": None},
                                         "tests_passed": 2, "size_ok": True, "flags": ["PROFIT_ABOVE_OPERATING_PROFIT"],
                                         "as_of": "2026-11-09"}
    assert rows["OTHER"]["prospects"] is None  # no saved row: nothing invented


def test_a_screen_survivor_also_gets_its_saved_prospect_row(tmp_path, monkeypatch) -> None:
    run = make_run(tmp_path)
    # a row for a name the scanner tested but did not list among its industry's prospects
    (run / "context" / "scan2-prospects.json").write_text(json.dumps({
        "as_of": "2026-11-09",
        "prospects": [{"ticker": "OTHER", "tests": {"trajectory": True}, "tests_passed": 1, "size_ok": False, "flags": []}]}))
    monkeypatch.setattr(POOL, "run_health", lambda symbols, held, preset="health": (0, {"names": {}, "counts": {}}))
    POOL.run(["--run", str(run)])
    rows = {r["ticker"]: r for r in json.loads((run / "pool.json").read_text())["names"]}
    assert rows["OTHER"]["prospects"]["tests_passed"] == 1  # it survives a screen, and its row was saved


def test_the_snapshot_and_canonical_files_are_not_read_as_screens_or_industries(tmp_path, monkeypatch) -> None:
    run = make_run(tmp_path)
    (run / "screen" / "prices.json").write_text(json.dumps({"as_of": "2026-11-10", "quotes": {}, "history": {}}))
    (run / "industries" / "canonical-railroads.json").write_text(json.dumps({"industry": "Railroads", "claims": []}))
    monkeypatch.setattr(POOL, "run_health", lambda symbols, held, preset="health": (0, {"names": {}, "counts": {}}))
    out = POOL.run(["--run", str(run)])
    codes = {f["code"] for f in out["flags"]}
    assert "SCREEN_FILE_SKIPPED" not in codes and "INDUSTRY_FILE_SKIPPED" not in codes
