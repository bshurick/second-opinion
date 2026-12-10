"""pick_select.py: the deep picker's selection record, written between the quick reads and the
deep valuations. Pure file work; every figure is invented."""

from __future__ import annotations

import json

import pytest
from scripts_util import load_script, run_json

select = load_script("stock-screener/scripts/pick_select.py")

SCORES = {"CHEAP": 5, "MID": 3, "DEAR": 2, "OTHER": 3}


def _card(ticker: str, score: int, industries: dict, quick_value: dict, evidence: list | None = None,
          field: str = "value") -> dict:
    return {"ticker": ticker, "name": f"{ticker} Inc", "industry": industries.get(ticker, "Railroads"), "origin": "industry",
            "scores": {"quality": 3, "direction": 3, "tailwind": 3, field: score},
            "reasons": {k: f"{k}: a $2.9B backlog" for k in ("quality", "direction", "tailwind", field)},
            "missing": "Market misses X.", "bad_pick": "If Y.", "health": "passed",
            "quick_value": quick_value, "red_flags": [],
            "evidence": evidence if evidence is not None else [{"claim": "c", "source": "10-K Item 7", "date": "2026-02-20"}]}


def make_run_with_cards(tmp_path, *, industries=None, leverage=None, card_quick_value=None, hints=None,
                        analysts=None, market_caps=None, themes=None, contrarian=None, evidence=None, profile="value"):
    """A run folder holding one scored card and one data file per ticker, plus pool.json and run.json."""
    industries = industries if industries is not None else {}
    tickers = list(industries) or list(SCORES)
    run = tmp_path / "pick-2026-11-10"
    for sub in ("cards", "industries", "context"):
        (run / sub).mkdir(parents=True, exist_ok=True)
    field = "upside" if profile == "growth" else "value"
    hint_field = "upside_hint" if profile == "growth" else "value_hint"
    names = []
    for t in tickers:
        score = SCORES.get(t, 3)
        qv = {"fair_value": 60.0, "irr_5y": 0.1}
        qv.update((card_quick_value or {}).get(t, {}))
        hint = (hints or {}).get(t, score)
        (run / "cards" / f"{t}.json").write_text(json.dumps(_card(t, score, industries, qv, (evidence or {}).get(t), field)))
        (run / "cards" / f"{t}.data.json").write_text(json.dumps({
            "ticker": t, "name": f"{t} Inc", "industry": industries.get(t, "Railroads"), "origin": "industry",
            "held": False, "themes": (themes or {}).get(t, []),
            hint_field: hint, "quick_value": {"basis": "dcf", "base": 60.0, "irr_5y": 0.1},
            "leverage": {**(leverage or {}).get(t, {"ok": True, "why": "net debt 0.8x EBITDA"}),
                         "net_debt_to_ebitda": 0.8},
            "analysts": {"count": (analysts or {}).get(t, 12), "target_mean": 70.0},
            "flags": [], "missing": []}))
        names.append({"ticker": t, "held": False, "origin": "industry", "industry": industries.get(t, "Railroads"),
                      "themes": (themes or {}).get(t, []), "contrarian": (contrarian or {}).get(t, False),
                      "market_cap": (market_caps or {}).get(t, 5e9)})
    (run / "pool.json").write_text(json.dumps({"names": names, "dropped": [], "batches": [], "counts": {"kept": len(names)}}))
    if profile != "value":
        (run / "run.json").write_text(json.dumps({"profile": profile}))
    return run


def _record(run) -> dict:
    return json.loads((run / "selection.json").read_text())


def test_the_record_ranks_by_price_first_then_records_the_coordinators_order(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)  # value scores: CHEAP 5, MID 3, DEAR 2, OTHER 3
    rc, out = run_json(select, ["--run", str(run), "--include", "MID,CHEAP"], capsys)
    rec = _record(run)
    assert rc == 0, out
    assert rec["version"] == 1 and rec["profile"] == "value" and rec["as_of"]
    by = {c["ticker"]: c for c in rec["candidates"]}
    assert by["CHEAP"]["mechanical_rank"] == 1 and by["MID"]["mechanical_rank"] == 2 and by["OTHER"]["mechanical_rank"] == 3
    assert by["MID"]["rank"] == 1 and by["CHEAP"]["rank"] == 2 and by["DEAR"]["rank"] is None
    assert by["MID"]["included"] is True and by["DEAR"]["included"] is False and by["DEAR"]["reason"]
    assert out["included"] == ["MID", "CHEAP"] and out["excluded"] == ["OTHER", "DEAR"]


def test_the_record_carries_every_field_the_later_steps_read(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)
    rc, _ = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    row = {c["ticker"]: c for c in _record(run)["candidates"]}["CHEAP"]
    assert rc == 0
    assert row["card_version"].startswith("sha256:") and row["rubric_version"] == "quick-read-v1"
    assert row["reader"] == "unrecorded"
    assert row["hint"] == {"field": "value_hint", "value": 5} and row["score"] == 5 and row["score_delta"] == 0
    assert row["adjusted_return"] == 0.1
    assert row["evidence"] == {"supports": [{"claim": "c", "source": "10-K Item 7", "date": "2026-02-20"}], "contradicts": []}
    assert row["eligibility"] == {"card": "ok", "leverage": "ok", "data": "ok"}
    assert row["override"] is None
    assert row["features"]["value"] == 5 and row["features"]["total"] == 14 and row["features"]["net_debt_to_ebitda"] == 0.8


def test_a_score_raised_above_its_hint_needs_a_dated_reason(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, hints={"CHEAP": 3})
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "override" in out["error"] and not (run / "selection.json").exists()
    (run / "selection-in.json").write_text(json.dumps({"overrides": {"CHEAP": {
        "reason": "2026-12-08: the 8-K shows the backlog converting", "adjusted_return": 0.14, "delta": 2}}}))
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 0, out
    row = {c["ticker"]: c for c in _record(run)["candidates"]}["CHEAP"]
    assert row["score_delta"] == 2 and row["adjusted_return"] == 0.14
    assert row["override"] == {"reason": "2026-12-08: the 8-K shows the backlog converting",
                              "adjusted_return": 0.14, "delta": 2}


@pytest.mark.parametrize("override, needle", [
    ({"reason": "the backlog converts", "adjusted_return": 0.14, "delta": 2}, "dated"),
    ({"reason": "2026-12-08: the backlog converts", "delta": 2}, "adjusted"),
    ({"reason": "2026-12-08: the backlog converts", "adjusted_return": 0.14, "delta": 1}, "delta"),
])
def test_an_override_missing_its_evidence_is_exit_2(override, needle, tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, hints={"CHEAP": 3})
    (run / "selection-in.json").write_text(json.dumps({"overrides": {"CHEAP": override}}))
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and needle in out["error"].lower()


def test_a_lower_score_needs_no_override(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, hints={"MID": 5})
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    assert rc == 0, out
    row = {c["ticker"]: c for c in _record(run)["candidates"]}["MID"]
    assert row["score_delta"] == -2


@pytest.mark.parametrize("include, needle", [
    ("CHEAP,NOPE", "NOPE"), ("CHEAP,CHEAP", "twice"), ("", "include"),
])
def test_bad_include_lists_are_exit_2(include, needle, tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)
    rc, out = run_json(select, ["--run", str(run), "--include", include], capsys)
    assert rc == 2 and needle.lower() in out["error"].lower() and not (run / "selection.json").exists()


def test_a_levered_name_cannot_be_included(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, leverage={"CHEAP": {"ok": False, "why": "net debt 3.1x EBITDA"}})
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "leverage" in out["error"]
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    assert rc == 0, out  # a levered name that is not a finalist only matters to its own row
    assert {c["ticker"]: c for c in _record(run)["candidates"]}["CHEAP"]["eligibility"]["leverage"] == "high"


def test_a_card_that_disagrees_with_its_data_file_is_exit_2(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, card_quick_value={"CHEAP": {"fair_value": 99.0, "irr_5y": 0.9}})
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "quick value" in out["error"]


def test_an_invalid_card_is_exit_2(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, evidence={"CHEAP": [{"claim": "no date", "source": "10-K"}]})
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    assert rc == 2 and "CHEAP" in out["error"] and "evidence" in out["error"]


def test_a_run_folder_with_no_cards_is_exit_2(tmp_path, capsys) -> None:
    run = tmp_path / "pick-empty"
    run.mkdir()
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and "cards" in out["error"]


def test_the_composition_rules_are_checked_in_their_conditional_form(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, industries={"A": "Banks", "B": "Banks", "C": "Banks"})
    rc, out = run_json(select, ["--run", str(run), "--include", "A,B,C"], capsys)
    assert rc == 0, out
    assert out["checks"][0] == {"rule": "industry-diversity", "status": "fail",
                                "detail": "3 finalists in Banks; at most 2 from one industry"}
    assert {c["rule"]: c["status"] for c in out["checks"]}["theme-concentration"] == "pass"


def test_a_theme_shared_by_three_finalists_fails_its_check(tmp_path, capsys) -> None:
    themes = {"A": ["AI data-center spending"], "B": ["AI data-center spending"], "C": ["AI data-center spending"]}
    run = make_run_with_cards(tmp_path, industries={"A": "Banks", "B": "Steel", "C": "Railroads"}, themes=themes)
    rc, out = run_json(select, ["--run", str(run), "--include", "A,B,C"], capsys)
    assert rc == 0 and {c["rule"]: c for c in out["checks"]}["theme-concentration"]["status"] == "fail"


def test_a_contrarian_that_survives_must_be_a_finalist(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, contrarian={"DEAR": True})
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 0 and {c["rule"]: c for c in out["checks"]}["contrarian"]["status"] == "fail"
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP,DEAR"], capsys)
    assert rc == 0 and {c["rule"]: c for c in out["checks"]}["contrarian"]["status"] == "pass"


def test_a_growth_run_scores_upside_and_wants_a_less_watched_finalist(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, profile="growth")
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 0, out
    rec = _record(run)
    assert rec["profile"] == "growth"
    row = {c["ticker"]: c for c in rec["candidates"]}["CHEAP"]
    assert row["hint"]["field"] == "upside_hint"
    assert {c["rule"]: c["status"] for c in out["checks"]}["less-watched"] == "pass"  # 12 analysts


def test_one_finalist_on_a_crowded_theme_is_allowed(tmp_path, capsys) -> None:
    themes = {"CHEAP": ["AI data-center spending"]}
    crowded = ('{"themes": [{"theme": "AI data-center spending", "crowding": "crowded"}]}')
    run = make_run_with_cards(tmp_path, themes=themes, profile="growth")
    (run / "context" / "themes.json").write_text(crowded)
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 0, out
    assert {c["rule"]: c["status"] for c in out["checks"]}["theme-concentration"] == "pass"


def test_two_finalists_on_a_crowded_theme_fail_the_check(tmp_path, capsys) -> None:
    themes = {"CHEAP": ["AI data-center spending"], "MID": ["AI data-center spending"]}
    run = make_run_with_cards(tmp_path, themes=themes, profile="growth")
    (run / "context" / "themes.json").write_text('{"themes": [{"theme": "AI data-center spending", "crowding": "crowded"}]}')
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP,MID"], capsys)
    check = {c["rule"]: c for c in out["checks"]}["theme-concentration"]
    assert rc == 0 and check["status"] == "fail" and "at most one" in check["detail"]


def test_a_raised_score_outside_the_finalists_is_recorded_without_an_override(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, hints={"CHEAP": 3})  # CHEAP scores 5 against a hint of 3, and is not a finalist
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    row = {c["ticker"]: c for c in _record(run)["candidates"]}["CHEAP"]
    assert rc == 0 and row["score_delta"] == 2 and row["override"] is None


def test_an_invalid_score_is_reported_before_the_override(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path, hints={"CHEAP": 3})
    bad = _card("CHEAP", 6, {}, {"fair_value": 60.0, "irr_5y": 0.1})
    (run / "cards" / "CHEAP.json").write_text(json.dumps(bad))
    rc, out = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    assert rc == 2 and "score value must be a whole number from 1 to 5" in out["error"]
    assert "override" not in out["error"]


# --- The preflight and the comparison table (Phase 4) ---


def test_the_preflight_turns_each_quick_value_case_into_an_annual_return(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)
    data = json.loads((run / "cards" / "CHEAP.data.json").read_text())
    data["price"] = 50.0
    data["quick_value"] = {"basis": "dcf", "bear": 40.0, "base": 60.0, "bull": 90.0, "irr_5y": 0.1}
    (run / "cards" / "CHEAP.data.json").write_text(json.dumps(data))
    rc, _ = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    row = {c["ticker"]: c for c in _record(run)["candidates"]}["CHEAP"]
    assert rc == 0
    assert row["preflight"]["bear"] == pytest.approx((40 / 50) ** 0.2 - 1, abs=1e-4)
    assert row["preflight"]["central"] == pytest.approx((60 / 50) ** 0.2 - 1, abs=1e-4)
    assert row["preflight"]["bull"] == pytest.approx((90 / 50) ** 0.2 - 1, abs=1e-4)
    assert row["features"]["preflight"] == row["preflight"]


def test_a_bank_with_no_quick_value_has_no_preflight_and_is_still_selectable(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)
    data = json.loads((run / "cards" / "CHEAP.data.json").read_text())
    data["quick_value"] = {"basis": "book_value"}
    (run / "cards" / "CHEAP.data.json").write_text(json.dumps(data))
    card = json.loads((run / "cards" / "CHEAP.json").read_text())
    card["quick_value"] = {"fair_value": None, "irr_5y": None}
    (run / "cards" / "CHEAP.json").write_text(json.dumps(card))
    rc, _ = run_json(select, ["--run", str(run), "--include", "CHEAP"], capsys)
    row = {c["ticker"]: c for c in _record(run)["candidates"]}["CHEAP"]
    assert rc == 0 and row["included"] is True and row["preflight"] == {"bear": None, "central": None, "bull": None}


def test_the_comparison_table_covers_every_candidate_in_rank_order(tmp_path, capsys) -> None:
    run = make_run_with_cards(tmp_path)
    rc, out = run_json(select, ["--run", str(run), "--include", "MID"], capsys)
    table = out["comparison"]
    assert rc == 0 and [r["mechanical_rank"] for r in table] == sorted(r["mechanical_rank"] for r in table)
    assert {r["ticker"] for r in table} == {"CHEAP", "MID", "DEAR", "OTHER"}
    mid = next(r for r in table if r["ticker"] == "MID")
    assert mid["included"] is True and mid["rank"] == 1 and "preflight_central" in mid and "prospects_passed" in mid
