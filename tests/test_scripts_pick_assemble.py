"""pick_assemble.py: the gate, pick.json and the picks page from a run folder and the finalists'
deep-valuation folders. Pure file work; every figure is invented."""

from __future__ import annotations

import json
import shlex
import shutil

import pytest
from case_fixtures import rerun, write_case
from scripts_util import load_script, run_json

assemble = load_script("stock-screener/scripts/pick_assemble.py")
GATE = load_script("stock-screener/scripts/gate.py")
SELECT = load_script("stock-screener/scripts/pick_select.py")

THESIS = 'Steady rail volumes; a $100M buyback at 9x "owner earnings" — it\'s cheap & dull <b>.'
URLS = {s: f"https://claude.ai/artifact/{s.lower()}-0001" for s in ("SAFE", "ABOVE", "LOSS")}
# (name, value_per_share) at a price of 50: the engine's annual return is (value / 50) ** 0.2 - 1,
# so SAFE earns 12.5% a year with a 0.8% downside, ABOVE clears every test, and LOSS loses 2.1%.
# A valuation needs a best case above its central one as well as a downside, so each finalist has
# three: the central value, the severest single story, and the dated best case.
SCEN = {"SAFE": [("Base", 90.0), ("Bear", 52.0), ("Bull", 120.0)],
        "ABOVE": [("Base", 95.0), ("Bear", 60.0), ("Bull", 130.0)],
        "LOSS": [("Base", 85.0), ("Bear", 45.0), ("Bull", 110.0)]}


def write_selection(run, include=("SAFE", "ABOVE", "LOSS")) -> None:
    """Write the run's selection.json the way the coordinator does, after the cards exist."""
    SELECT.run(["--run", str(run), "--include", ",".join(include), "--as-of", "2026-11-10"])


def card(ticker, **over) -> dict:
    c = {"ticker": ticker, "name": f"{ticker} Inc", "industry": "Railroads", "origin": "industry",
         "scores": {"quality": 4, "direction": 3, "tailwind": 4, "value": 3}, "reasons": {k: f"{k}: a $2.9B backlog" for k in ("quality", "direction", "tailwind", "value")},
         "missing": "Market misses X.", "bad_pick": "If Y.", "health": "passed", "quick_value": {"fair_value": 60.0, "irr_5y": 0.1}, "red_flags": [],
         "evidence": [{"claim": "c", "source": "10-K Item 7", "date": "2026-02-20"}]}
    c.update(over)
    return c


def industry(name, verdict="favored") -> dict:
    return {"sector": "Industrials", "industry": name, "verdict": verdict, "contrarian": False, "temperature": "t", "growth": "g", "sentiment": "s",
            "leaders": [{"ticker": "UNP", "name": "Union Pacific", "trend": "gaining"}],
            "prospects": [{"ticker": "SAFE", "name": "Safe Rail", "market_cap": 2.1e9, "why": "P/E 11; a $300M market value floor"}],
            "evidence": [{"claim": "Carloads +3%", "source": "AAR", "date": "2026-09-30"}]}


def make_run(tmp_path, symbols=("SAFE", "ABOVE", "LOSS"), notes=True, budget=True, case_used=None, selection_for=None):
    run = tmp_path / "pick-2026-11-10"
    for sub in ("industries", "cards", "screen", "context"):
        (run / sub).mkdir(parents=True)
    (run / "industries" / "group2.json").write_text(json.dumps([industry("Banks", "neutral")]))
    (run / "industries" / "group3.json").write_text(json.dumps([industry("Railroads"), industry("Steel", "unfavored")]))
    (run / "industries" / "group3.md").write_text("notes")
    for t in ("SAFE", "ABOVE", "LOSS", "OTHER"):
        (run / "cards" / f"{t}.json").write_text(json.dumps(card(t)))
        (run / "cards" / f"{t}.data.json").write_text(json.dumps({
            "ticker": t, "name": f"{t} Inc", "origin": "both", "held": t == "LOSS", "industry": "Railroads",
            "value_hint": 3, "quick_value": {"basis": "dcf", "base": 60.0, "irr_5y": 0.1},
            "leverage": {"ok": True, "why": "net debt 0.8x EBITDA", "net_debt_to_ebitda": 0.8},
            "analysts": {"count": 12}, "flags": [], "missing": []}))
        (run / "cards" / f"{t}.md").write_text("notes")
        (run / "cards" / t).mkdir()
    names = [{"ticker": t, "held": t == "LOSS", "origin": "both", "industry": "Railroads"} for t in ("SAFE", "ABOVE", "LOSS", "OTHER", "UNREAD")]
    (run / "pool.json").write_text(json.dumps({"names": names, "dropped": [{"ticker": "BAD"}], "batches": [],
                                               "counts": {"industries": 3, "prospects": 9, "screen_survivors": 61, "candidates": 66, "trimmed": 26, "merged": 40, "kept": 37, "dropped": 3,
                                                          "health": {"passed": 30, "judge_in_quick_read": 2, "financial": 3, "incomplete": 2, "failed": 3}}}))
    if budget:
        (run / "budget.json").write_text(json.dumps({"plan": "picker-3", "caps": {"scanners": 18, "quick_reads": 30, "valuations": 69},
                                                     "used": {"scanners": 14, "quick_reads": 22, "valuations": 0}}))
    if notes:
        (run / "picks-notes.json").write_text(json.dumps({
            "picks": {"SAFE": {"thesis": THESIS, "bad_pick": "A freight recession that cuts $100M of volume."}, "ABOVE": {"thesis": "Cheap builder.", "bad_pick": "Rates to 8%."}},
            "missing_roles": ["ABOVE Red team"], "notes": ["Quick reads were capped at 1 search each."], "profile": "value · years · moderate risk"}, ensure_ascii=False))
    for s in symbols:
        write_case(tmp_path, s, SCEN[s], used=(case_used or {}).get(s))
    write_selection(run, selection_for or symbols or ("SAFE", "ABOVE", "LOSS"))
    return run


def finalists_arg(symbols=("SAFE", "ABOVE", "LOSS"), urls=URLS) -> str:
    return ",".join(f"{s}={urls[s]}" for s in symbols)


def test_three_finalists_make_the_gate_the_pick_and_the_page(tmp_path, capsys) -> None:
    run = make_run(tmp_path, case_used={"SAFE": 8, "ABOVE": 6, "LOSS": 7})
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    assert rc == 0, out
    gate_in = json.loads((run / "gate.json").read_text())
    assert [f["symbol"] for f in gate_in["finalists"]] == ["SAFE", "ABOVE", "LOSS"]
    assert gate_in["finalists"][0]["page"] == URLS["SAFE"] and gate_in["finalists"][0]["price"] == 50.0
    assert gate_in["finalists"][0]["model"] == json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    direct = json.loads(json.dumps(GATE.run_gate(gate_in)))  # the same verdicts as gate.py run on gate.json
    assert json.loads((run / "gate.out.json").read_text()) == direct
    # No distributions in these fixtures, so "clears the floor" and "value at or above the price" are
    # the same test: a passing fixture is always flagged for a downside case that sits above the price.
    assert {r["symbol"]: r["verdict"] for r in direct["results"]} == {"SAFE": "pass_flagged", "ABOVE": "pass_flagged", "LOSS": "fail"}
    # both passes are flagged, so the gate orders them by central return: ABOVE (13.7%) before SAFE (12.5%)
    assert out["gate"] == {"pass": 0, "pass_flagged": 2, "fail": 1} and out["picks"] == ["ABOVE", "SAFE"] and out["near_misses"] == ["LOSS"]
    assert out["out"] == str(run / "page.html") and out["pick"] == str(run / "pick.json")

    raw = (run / "pick.json").read_text(encoding="utf-8")
    assert THESIS in json.loads(raw)["picks"]["SAFE"]["thesis"] and json.loads(raw)["picks"]["SAFE"]["thesis"] == THESIS
    assert "a $100M buyback at 9x" in raw and "A freight recession that cuts $100M of volume." in raw and "a $2.9B backlog" in raw
    pick = json.loads(raw)
    assert pick["gate"] == direct and pick["as_of"] == "2026-11-10" and pick["profile"] == "value · years · moderate risk"
    assert pick["funnel"] == [{"stage": "Industries scanned", "count": 3}, {"stage": "Screen survivors", "count": 61}, {"stage": "Merged pool", "count": 40},
                              {"stage": "Health check passed", "count": 30}, {"stage": "Kept for quick read", "count": 37}, {"stage": "Quick reads", "count": 4}, {"stage": "Finalists", "count": 3}, {"stage": "Picks", "count": 2}]
    assert [i["industry"] for i in pick["industries"]] == ["Banks", "Railroads", "Steel"]
    assert pick["industries"][1]["prospects"][0]["why"] == "P/E 11; a $300M market value floor"
    cands = {c["ticker"]: c for c in pick["candidates"]}
    assert set(cands) == {"SAFE", "ABOVE", "LOSS", "OTHER"}  # the .data.json files are not cards
    assert cands["LOSS"]["held"] is True and cands["SAFE"]["held"] is False
    assert cands["SAFE"]["finalist"] is True and cands["OTHER"]["finalist"] is False
    assert cands["SAFE"]["reasons"]["quality"] == "quality: a $2.9B backlog" and cands["SAFE"]["quick_value"] == {"fair_value": 60.0, "irr_5y": 0.1}
    assert set(pick["picks"]) == {"SAFE", "ABOVE"} and pick["missing_roles"] == ["ABOVE Red team"]
    assert pick["notes"][0] == "Quick reads were capped at 1 search each."
    searches = next(n for n in pick["notes"] if n.startswith("Searches"))
    assert "57 used of 117 planned" in searches and "scanners 14 of 18" in searches and "quick reads 22 of 30" in searches and "valuations 21 of 69" in searches

    html = (run / "page.html").read_text(encoding="utf-8")
    assert "a $100M buyback at 9x" in html and "Deep picks" in html and URLS["SAFE"] in html

    assert len(out["save_commands"]) == 2
    words = shlex.split(out["save_commands"][1])  # SAFE: ABOVE, with the higher central return, comes first
    assert words[1].endswith("picks.py") and words[2:4] == ["save-deep", "SAFE"]
    assert words[words.index("--case") + 1] == str(tmp_path / "deep-SAFE")
    assert words[words.index("--thesis") + 1] == THESIS and words[words.index("--source") + 1] == URLS["SAFE"]
    assert shlex.split(out["save_commands"][0])[3] == "ABOVE"
    assert out["flags"] == []


def test_missing_model_output_is_exit_2_and_nothing_is_written(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (tmp_path / "deep-ABOVE" / "model.out.json").unlink()
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "ABOVE" in out["error"] and "model.out.json" in out["error"]
    for name in ("gate.json", "gate.out.json", "pick.json", "page.html"):
        assert not (run / name).exists()
    (tmp_path / "deep-ABOVE" / "model.out.json").write_text("{half")
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "ABOVE" in out["error"] and not (run / "gate.json").exists()
    (tmp_path / "deep-SAFE" / "returns.out.json").unlink()
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "returns.out.json" in out["error"] and not (run / "gate.json").exists()


@pytest.mark.parametrize("finalists", [
    "SAFE=http://claude.ai/artifact/x", "SAFE=javascript:alert(1)", "SAFE", "SAFE=", "=https://x.example/a",
    f"SAFE={URLS['SAFE']},SAFE={URLS['SAFE']}", "not a ticker!=https://x.example/a",
])
def test_bad_finalists_are_exit_2_before_anything_is_written(finalists, tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists], capsys)
    assert rc == 2 and "error" in out
    assert not (run / "gate.json").exists() and not (run / "pick.json").exists() and not (run / "page.html").exists()


def test_http_link_names_https(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", f"SAFE={URLS['SAFE']},LOSS=http://claude.ai/artifact/loss"], capsys)
    assert rc == 2 and "https" in out["error"] and "LOSS" in out["error"]


def test_thesis_for_a_gate_failure_is_dropped_with_a_note(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    notes = json.loads((run / "picks-notes.json").read_text())
    notes["picks"]["LOSS"] = {"thesis": "It was cheap.", "bad_pick": "It stays cheap."}
    notes["picks"]["GHOST"] = {"thesis": "Never valued.", "bad_pick": "n/a"}
    del notes["picks"]["ABOVE"]
    custom = tmp_path / "my-notes.json"
    custom.write_text(json.dumps(notes))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--notes", str(custom)], capsys)
    assert rc == 0, out
    pick = json.loads((run / "pick.json").read_text())
    assert set(pick["picks"]) == {"SAFE"}
    assert any("LOSS" in n and "did not pass the gate" in n for n in pick["notes"])
    assert any("GHOST" in n and "not a finalist" in n for n in pick["notes"])
    assert "It was cheap." not in (run / "pick.json").read_text()
    codes = {f["code"] for f in out["flags"]}
    assert codes == {"PICK_NOTE_DROPPED", "THESIS_MISSING"}
    commands = out["save_commands"]
    with_thesis = [c for c in commands if "--thesis" in c]
    assert len(commands) == 2 and len(with_thesis) == 1 and "SAFE" in with_thesis[0]  # ABOVE passed without a thesis


def test_invalid_card_fails_validation_and_writes_nothing(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "cards" / "OTHER.json").write_text(json.dumps(card("OTHER", scores={"quality": 6, "direction": 3, "tailwind": 4, "value": 3})))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    # the card changed under the record, which is the first thing assembly can see
    assert rc == 2 and "OTHER" in out["error"] and "selection" in out["error"] or "pick_select.py" in out["error"]
    for name in ("gate.json", "gate.out.json", "pick.json", "page.html"):
        assert not (run / name).exists()


def test_hurdle_floor_cases_and_missing_extras(tmp_path, capsys) -> None:
    run = make_run(tmp_path, symbols=(), notes=False, budget=False, selection_for=("LOSS",))
    cases = tmp_path / "elsewhere"
    write_case(cases, "LOSS", SCEN["LOSS"])
    (cases / "deep-LOSS" / "page.json").unlink()
    (run / "pool.json").unlink()
    (run / "cards" / "ABOVE.json").write_text("{half")
    write_selection(run, ("LOSS",))  # the unreadable card drops out of the record; the page still skips it
    (run / "industries" / "scan3-scratch.json").write_text(json.dumps({"not": "a list"}))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", "loss=" + URLS["LOSS"], "--cases", str(cases), "--hurdle", "0.07", "--floor", "-0.03"], capsys)
    assert rc == 0, out
    gate_in = json.loads((run / "gate.json").read_text())
    assert gate_in["hurdle"] == 0.07 and gate_in["floor"] == -0.03
    assert out["picks"] == ["LOSS"] and out["gate"]["pass"] == 1
    pick = json.loads((run / "pick.json").read_text())
    assert [s["stage"] for s in pick["funnel"]] == ["Industries scanned", "Quick reads", "Finalists", "Picks"]
    assert pick["picks"] == {} and pick["missing_roles"] == [] and len(pick["as_of"]) == 10
    assert {c["ticker"] for c in pick["candidates"]} == {"SAFE", "LOSS", "OTHER"} and all(c["held"] is False for c in pick["candidates"])
    assert {f["code"] for f in out["flags"]} == {"POOL_MISSING", "BUDGET_UNAVAILABLE", "CARD_SKIPPED", "INDUSTRY_FILE_SKIPPED", "THESIS_MISSING", "CASE_PAGE_MISSING"}
    assert str(cases / "deep-LOSS") in out["save_commands"][0]


def test_bad_notes_file_and_run_folder_are_exit_2(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--notes", str(tmp_path / "nope.json")], capsys)
    assert rc == 2 and "nope.json" in out["error"]
    (run / "picks-notes.json").write_text(json.dumps({"picks": ["SAFE"]}))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "picks" in out["error"]
    rc, out = run_json(assemble, ["--run", str(tmp_path / "nope"), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "error" in out
    assert not (run / "gate.json").exists()


def test_run_budget_counts_valuations_itself_without_case_budgets(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "budget.json").write_text(json.dumps({"plan": "picker-3", "caps": {"scanners": 18, "quick_reads": 30, "valuations": 69},
                                                 "used": {"scanners": 10, "quick_reads": 20, "valuations": 40}}))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 0
    searches = next(n for n in json.loads((run / "pick.json").read_text())["notes"] if n.startswith("Searches"))
    assert "70 used of 117 planned" in searches and "valuations 40 of 69" in searches


def _set_pool(run, counts, names=None):
    pool = json.loads((run / "pool.json").read_text())
    pool["counts"] = counts
    if names is not None:
        pool["names"] = names
    (run / "pool.json").write_text(json.dumps(pool))


def _funnel(run, tmp_path, capsys):
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    assert rc == 0, out
    return {s["stage"]: s["count"] for s in json.loads((run / "pick.json").read_text())["funnel"]}, out


def test_health_stage_counts_only_passed_names(tmp_path, capsys) -> None:
    """kept includes financial, incomplete, not-found and judge-in-quick-read names: they did not pass."""
    run = make_run(tmp_path)
    _set_pool(run, {"screen_survivors": 20, "merged": 12, "kept": 10, "dropped": 2,
                    "health": {"passed": 4, "judge_in_quick_read": 1, "financial": 2, "not_found": 1, "incomplete": 2, "failed": 2}})
    funnel, out = _funnel(run, tmp_path, capsys)
    assert funnel["Health check passed"] == 4 and funnel["Kept for quick read"] == 10
    assert list(funnel) == ["Industries scanned", "Screen survivors", "Merged pool", "Health check passed", "Kept for quick read", "Quick reads", "Finalists", "Picks"]
    assert "HEALTH_NOT_CHECKED" not in {f["code"] for f in out["flags"]}


def test_health_check_that_did_not_run_shows_no_name_as_passed(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    _set_pool(run, {"screen_survivors": 20, "merged": 12, "kept": 12, "dropped": 0, "health": {"unchecked": 12}})
    funnel, out = _funnel(run, tmp_path, capsys)
    assert "Health check passed" not in funnel and funnel["Kept for quick read"] == 12
    assert "HEALTH_NOT_CHECKED" in {f["code"] for f in out["flags"]}
    assert any("health check did not run" in n for n in json.loads((run / "pick.json").read_text())["notes"])


def test_health_stage_from_the_pool_rows_when_counts_has_no_health(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rows = [{"ticker": t, "held": False, "health": h} for t, h in (("SAFE", "passed"), ("ABOVE", "passed"), ("LOSS", "financial"), ("OTHER", "incomplete"))]
    _set_pool(run, {"screen_survivors": 20, "merged": 5, "kept": 4, "dropped": 1}, names=rows)
    funnel, _ = _funnel(run, tmp_path, capsys)
    assert funnel["Health check passed"] == 2 and funnel["Kept for quick read"] == 4

    _set_pool(run, {"screen_survivors": 20, "merged": 5, "kept": 4, "dropped": 1}, names=[{"ticker": "SAFE", "held": False}])  # nothing says who passed
    funnel, _ = _funnel(run, tmp_path, capsys)
    assert "Health check passed" not in funnel and funnel["Kept for quick read"] == 4


def test_a_card_written_with_a_dotted_ticker_finds_its_pool_row(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "cards" / "BRK.B.json").write_text(json.dumps(card("BRK.B")))
    pool = json.loads((run / "pool.json").read_text())
    pool["names"].append({"ticker": "BRK-B", "held": True})
    (run / "pool.json").write_text(json.dumps(pool))
    (run / "cards" / "BRK.B.data.json").write_text(json.dumps({"ticker": "BRK.B", "value_hint": 3, "leverage": {"ok": True}}))
    write_selection(run)  # a card added after the selection is recorded needs the record rewritten
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    assert rc == 0, out
    assert {c["ticker"]: c["held"] for c in json.loads((run / "pick.json").read_text())["candidates"]}["BRK.B"] is True


def _growth_card(ticker, scores):
    return card(ticker, scores=scores, reasons={k: f"{k}: a $2.9B backlog" for k in scores})


def test_assemble_accepts_upside_score(tmp_path, capsys) -> None:
    run = _growth_run(tmp_path)                                    # run.json growth: the gate is a growth gate
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 0, out
    (run / "cards" / "OTHER.json").write_text(json.dumps(_growth_card("OTHER", {"quality": 4, "direction": 3, "tailwind": 4, "value": 3})))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "OTHER" in out["error"] and "upside" in out["error"]


def test_old_folder_with_growth_notes_and_a_value_gate_scores_value(tmp_path, capsys) -> None:
    run = make_run(tmp_path)                                       # no run.json: a value run, whatever the notes say
    notes = json.loads((run / "picks-notes.json").read_text())
    notes["profile"] = "growth"
    (run / "picks-notes.json").write_text(json.dumps(notes))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 0, out
    assert "<title>Deep Picks</title>" in (run / "page.html").read_text()


def _growth_run(tmp_path, with_run_json=True, notes_profile=None):
    run = make_run(tmp_path, symbols=())
    scen = {"SAFE": [("Base", 70.0), ("Bull", 140.0)], "ABOVE": [("Base", 70.0), ("Bull", 90.0)], "LOSS": [("Base", 40.0), ("Bull", 150.0)]}
    for s, rows in scen.items():
        write_case(tmp_path, s, rows)
    if with_run_json:
        (run / "run.json").write_text(json.dumps({"profile": "growth"}))
    if notes_profile:
        notes = json.loads((run / "picks-notes.json").read_text())
        notes["profile"] = notes_profile
        (run / "picks-notes.json").write_text(json.dumps(notes))
    for t in ("SAFE", "ABOVE", "LOSS", "OTHER"):
        (run / "cards" / f"{t}.json").write_text(json.dumps(_growth_card(t, {"quality": 4, "direction": 3, "tailwind": 4, "upside": 3})))
    write_selection(run)
    return run


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv("SECOND_OPINION_DATA", str(d))
    return d


def test_assemble_growth_passes_profile(tmp_path, data_dir, capsys) -> None:
    run = _growth_run(tmp_path, notes_profile="value · years · moderate risk")
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    assert rc == 0, out
    gate_in = json.loads((run / "gate.json").read_text())
    assert gate_in["profile"] == "growth" and gate_in["min_upside"] == 2.0 and "hurdle" not in gate_in and "floor" not in gate_in
    gate_out = json.loads((run / "gate.out.json").read_text())
    assert gate_out["profile"] == "growth" and gate_out["min_upside"] == 2.0
    # the run's profile wins over the notes file's free text
    assert json.loads((run / "pick.json").read_text())["profile"] == "growth"
    assert out["picks"] == ["SAFE"] and sorted(out["near_misses"]) == ["ABOVE", "LOSS"]

    (data_dir / "settings.json").write_text(json.dumps({"schema": 2, "picker": {"growth": {"min_upside": 1.5}}}))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 0, out
    assert json.loads((run / "gate.json").read_text())["min_upside"] == 1.5
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--min-upside", "2.5"], capsys)
    assert rc == 0, out
    assert json.loads((run / "gate.json").read_text())["min_upside"] == 2.5
    assert json.loads((run / "pick.json").read_text())["gate"]["min_upside"] == 2.5


def test_assemble_growth_rejects_hurdle(tmp_path, data_dir, capsys) -> None:
    run = _growth_run(tmp_path)
    for flag in ("--hurdle", "--floor"):
        rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), flag, "0.12"], capsys)
        assert rc == 2 and "growth" in out["error"], out
        assert not any((run / n).exists() for n in ("gate.json", "gate.out.json", "pick.json", "page.html"))


def test_assemble_value_run_rejects_min_upside(tmp_path, data_dir, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--min-upside", "2"], capsys)
    assert rc == 2 and "value run" in out["error"]
    assert not (run / "gate.json").exists()


def test_run_json_value_profile_overrides_notes_text(tmp_path, data_dir, capsys) -> None:
    run = make_run(tmp_path)
    (run / "run.json").write_text(json.dumps({"profile": "value"}))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 0, out
    assert json.loads((run / "pick.json").read_text())["profile"] == "value"
    assert "profile" not in json.loads((run / "gate.out.json").read_text())


def test_save_commands_carry_style(tmp_path, data_dir, capsys) -> None:
    run = _growth_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 0, out
    assert out["save_commands"] and all(shlex.split(c)[-2:] == ["--style", "growth"] for c in out["save_commands"])

    value_tmp = tmp_path / "v"
    value_tmp.mkdir()
    vrun = make_run(value_tmp)
    rc, out = run_json(assemble, ["--run", str(vrun), "--finalists", finalists_arg()], capsys)
    assert rc == 0, out
    assert out["save_commands"] and all(shlex.split(c)[-2:] == ["--style", "value"] for c in out["save_commands"])


def test_themes_reach_the_page_and_the_funnel(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "context").mkdir(exist_ok=True)
    (run / "context" / "themes.json").write_text(json.dumps({"as_of": "2026-11-10", "themes": [
        {"theme": "Grid buildout", "crowding": "crowded", "why_now": "w", "segments": ["Electrical Equipment"],
         "prospects": [{"ticker": "SAFE", "name": "Safe", "market_cap": 2e9, "why": "trajectory"}],
         "evidence": [{"claim": "c", "source": "EIA", "date": "2026-11-01"}]}]}))
    pool = json.loads((run / "pool.json").read_text())
    pool["names"].append({"ticker": "SAFE", "held": False, "themes": ["Grid buildout"]})
    (run / "pool.json").write_text(json.dumps(pool))
    funnel, out = _funnel(run, tmp_path, capsys)
    assert list(funnel)[:2] == ["Themes scouted", "Industries scanned"] and funnel["Themes scouted"] == 1
    pick = json.loads((run / "pick.json").read_text())
    assert pick["themes"][0]["theme"] == "Grid buildout"
    assert {c["ticker"]: c["themes"] for c in pick["candidates"]}["SAFE"] == ["Grid buildout"]


def test_a_malformed_theme_file_is_left_off_the_page(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "context").mkdir(exist_ok=True)
    (run / "context" / "themes.json").write_text("[]")
    funnel, out = _funnel(run, tmp_path, capsys)
    assert "Themes scouted" not in funnel and "THEME_FILE_SKIPPED" in {f["code"] for f in out["flags"]}


def test_a_case_is_built_by_the_engine(tmp_path) -> None:
    write_case(tmp_path, "SAFE", [("Base", 90.0), ("Bear", 40.0)])
    model = json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    rets = json.loads((tmp_path / "deep-SAFE" / "returns.out.json").read_text())
    assert [s["value_per_share"] for s in model["scenarios"]] == [90.0, 40.0]
    assert rets["scenarios"][0]["irr"] == pytest.approx((90.0 / 50.0) ** 0.2 - 1, abs=1e-6)
    assert json.loads((tmp_path / "deep-SAFE" / "runs.json").read_text())[-1]["label"] == "red-team"
    assert json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())["central"] == "Base"


# --- Assembly reads the selection record ---


def test_a_run_without_a_selection_record_is_exit_2(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "selection.json").unlink()
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "selection.json" in out["error"] and not (run / "gate.json").exists()


def test_finalists_must_follow_the_selection_order(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(("LOSS", "SAFE", "ABOVE"))], capsys)
    assert rc == 2 and "selection order" in out["error"] and "LOSS" in out["error"]
    assert not (run / "gate.json").exists()


def test_an_included_name_without_a_valuation_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    shutil.rmtree(tmp_path / "deep-ABOVE")
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", "SAFE=" + URLS["SAFE"]], capsys)
    assert rc == 2 and "ABOVE" in out["error"] and "no deep valuation" in out["error"]


def test_a_card_rescored_after_the_selection_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "cards" / "SAFE.json").write_text(json.dumps(card("SAFE", scores={"quality": 5, "direction": 3, "tailwind": 4, "value": 3})))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "pick_select.py" in out["error"]


def test_the_record_reaches_the_page_input(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, _ = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    pick = json.loads((run / "pick.json").read_text())
    assert rc == 0 and pick["selection"] == json.loads((run / "selection.json").read_text())


def test_an_unsupported_label_reaches_the_notes(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    params = json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())
    params["scenarios"].append({"name": "Price implies", "value_per_share": 12.0, "reference": True})
    (tmp_path / "deep-SAFE" / "model.json").write_text(json.dumps(params))
    rerun(tmp_path / "deep-SAFE", "baseline")
    rerun(tmp_path / "deep-SAFE", "red-team")
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg(), "--as-of", "2026-11-10"], capsys)
    notes = json.loads((run / "pick.json").read_text())["notes"]
    assert rc == 0, out
    assert any("SAFE" in n and "reference" in n and "judged like any other scenario" in n for n in notes)


# --- Assembly re-runs the valuation before it gates it ---


def test_a_model_output_that_does_not_match_its_input_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    model = json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    model["scenarios"][0]["value_per_share"] = 99.0
    (tmp_path / "deep-SAFE" / "model.out.json").write_text(json.dumps(model))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "model.json" in out["error"]
    assert not (run / "gate.json").exists()


def test_a_model_edited_after_the_run_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    params = json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())
    params["segments"][0]["value"] = 123.0
    (tmp_path / "deep-SAFE" / "model.json").write_text(json.dumps(params))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "digest" in out["error"].lower()


def test_a_valuation_without_a_red_team_run_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    # a different model, so the old red-team run does not cover it
    write_case(tmp_path, "SAFE", [("Base", 91.0), ("Bear", 52.0), ("Bull", 121.0)], red_team=False)
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "red team" in out["error"].lower()


def test_an_unresolved_no_best_case_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    write_case(tmp_path, "SAFE", [("Base", 95.0), ("Bear", 90.0)])  # no scenario beats the central one
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "NO_BEST_CASE" in out["error"]


def test_a_model_without_a_declared_central_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    params = json.loads((tmp_path / "deep-SAFE" / "model.json").read_text())
    params.pop("central")
    (tmp_path / "deep-SAFE" / "model.json").write_text(json.dumps(params))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "central" in out["error"]


def test_a_valuation_without_its_model_input_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (tmp_path / "deep-SAFE" / "model.json").unlink()
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "model.json" in out["error"]


# --- Review fixes: the record and the files on disk cannot disagree ---


def test_a_label_edited_in_the_saved_output_is_refused(tmp_path, capsys) -> None:
    """The gate's verdict must be reproducible from model.json: a label only in model.out.json is not."""
    run = make_run(tmp_path)
    model = json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    model["scenarios"][1].update({"stress": True, "risk_ids": ["rate", "credit"]})  # Bear, the downside
    (tmp_path / "deep-SAFE" / "model.out.json").write_text(json.dumps(model))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "model.json" in out["error"]


def test_a_finalist_card_written_with_a_dot_is_found(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "cards" / "BRK.B.json").write_text(json.dumps(card("BRK.B")))
    (run / "cards" / "BRK-B.data.json").write_text(json.dumps({"ticker": "BRK.B", "value_hint": 3, "leverage": {"ok": True},
                                                                "quick_value": {"basis": "dcf", "base": 60.0, "irr_5y": 0.1}}))
    pool = json.loads((run / "pool.json").read_text())
    pool["names"].append({"ticker": "BRK-B", "held": True})
    (run / "pool.json").write_text(json.dumps(pool))
    write_case(tmp_path, "BRK-B", SCEN["SAFE"])
    write_selection(run, ("SAFE", "ABOVE", "LOSS", "BRK-B"))
    urls = f"{finalists_arg()},BRK-B=https://claude.ai/artifact/brk-b-0001"
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", urls, "--as-of", "2026-11-10"], capsys)
    assert rc == 0, out
    assert "BRK-B" in out["picks"] or "BRK-B" in out["near_misses"]


def test_a_non_finalist_card_rescored_after_the_selection_stops_the_run(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    (run / "cards" / "OTHER.json").write_text(json.dumps(card("OTHER", scores={"quality": 5, "direction": 3, "tailwind": 4, "value": 5})))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "OTHER" in out["error"] and "pick_select.py" in out["error"]


def test_a_saved_value_that_is_not_a_number_is_exit_2(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    model = json.loads((tmp_path / "deep-SAFE" / "model.out.json").read_text())
    model["scenarios"][0]["value_per_share"] = "ninety"
    (tmp_path / "deep-SAFE" / "model.out.json").write_text(json.dumps(model))
    rc, out = run_json(assemble, ["--run", str(run), "--finalists", finalists_arg()], capsys)
    assert rc == 2 and "SAFE" in out["error"] and "error" in out
