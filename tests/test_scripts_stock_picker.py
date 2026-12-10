"""Deep picker: gate.py (the downside gate on deep valuations) and render_pick.py (the picks page)."""

from __future__ import annotations

import copy
import io
import json
import sys
from pathlib import Path

import pytest
from page_dom import assert_page_help, render_and_audit, requires_chrome
from scripts_util import PLUGIN_ROOT, load_script, run_json

GATE = "stock-screener/scripts/gate.py"


def run_stdin(rel, payload, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    load_script(rel).main()
    return json.loads(capsys.readouterr().out)


def run_stdin_error(rel, payload, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    with pytest.raises(SystemExit) as exc:
        load_script(rel).main()
    return exc.value.code, json.loads(capsys.readouterr().out)


def finalist(symbol, price, scen):
    """scen: [(name, value_per_share, irr)], first is central."""
    return {"symbol": symbol, "price": price, "page": f"https://example/{symbol}",
            "model": {"scenarios": [{"name": n, "value_per_share": v} for n, v, _ in scen], "implied": {"field": "margin_shift", "value": -0.01}},
            "returns": {"scenarios": [{"name": n, "irr": r} for n, _, r in scen]}}


def test_gate_verdicts_and_order(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [
        finalist("LOSS", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)]),
        finalist("SAFE", 50, [("Base", 62, 0.11), ("Bear", 45, 0.03)]),
        finalist("ABOVE", 50, [("Base", 70, 0.15), ("Bear", 55, 0.08)]),
        finalist("LOW", 50, [("Base", 52, 0.08), ("Bear", 47, 0.02)]),
    ]}, capsys, monkeypatch)
    assert [r["symbol"] for r in out["results"]] == ["SAFE", "ABOVE", "LOSS", "LOW"]
    by = {r["symbol"]: r for r in out["results"]}
    assert by["SAFE"]["verdict"] == "pass" and by["ABOVE"]["verdict"] == "pass_flagged"
    assert by["LOSS"]["verdict"] == "fail" and "loses 2.0% a year" in by["LOSS"]["reasons"][0]
    assert by["LOW"]["verdict"] == "fail" and "below the 10.0% hurdle" in by["LOW"]["reasons"][0]
    assert by["ABOVE"]["reasons"] == ["Every scenario is worth more than the price; a downside case may be missing."]
    assert by["SAFE"]["worst"] == {"name": "Bear", "irr": 0.03, "value_per_share": 45}
    assert out["counts"] == {"pass": 1, "pass_flagged": 1, "fail": 2}
    assert by["SAFE"]["implied"] == {"field": "margin_shift", "value": -0.01}


def test_gate_custom_hurdle_and_floor(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"hurdle": 0.07, "floor": -0.01, "finalists": [finalist("LOW", 50, [("Base", 52, 0.08), ("Bear", 47, -0.005)])]}, capsys, monkeypatch)
    assert out["results"][0]["verdict"] == "pass"


def test_gate_null_irr_fails(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, None)])]}, capsys, monkeypatch)
    r = out["results"][0]
    assert r["verdict"] == "fail" and any("could not be computed" in s for s in r["reasons"])


def test_gate_unmatched_scenario_fails(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, 0.02)])
    f["returns"]["scenarios"] = [{"name": "Base", "irr": 0.12}]
    out = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)
    assert out["results"][0]["verdict"] == "fail" and "'Bear'" in out["results"][0]["reasons"][0]


def test_gate_total_loss_fails(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [finalist("X", 50, [("Base", 60, 0.12), ("Bust", 0, -1.0)])]}, capsys, monkeypatch)
    assert out["results"][0]["verdict"] == "fail" and "loses 100.0% a year" in out["results"][0]["reasons"][0]


@pytest.mark.parametrize("payload, needle", [
    ({"finalists": []}, "finalists"),
    ({"hurdle": "x", "finalists": [finalist("X", 50, [("B", 60, 0.1)])]}, "hurdle"),
    ({"finalists": [finalist("X", 0, [("B", 60, 0.1)])]}, "price"),
    ({"finalists": [{"symbol": "X", "price": 5}]}, "model"),
])
def test_gate_validation(payload, needle, capsys, monkeypatch) -> None:
    rc, out = run_stdin_error(GATE, payload, capsys, monkeypatch)
    assert rc == 2 and needle in out["error"]


def gfinal(symbol, price, scen, horizon=5, stress=None):
    """Growth finalist: scen [(name, value, irr)], first is central; stress is an optional (name, value, irr)."""
    f = finalist(symbol, price, scen + ([stress] if stress else []))
    if stress:
        f["model"]["scenarios"][-1].update({"stress": True, "risk_ids": ["rate", "credit"]})
    if horizon is not None:
        f["model"]["horizon"] = horizon
    return f


def _grow(finalists, capsys, monkeypatch, **extra):
    return run_stdin(GATE, {"profile": "growth", "finalists": finalists, **extra}, capsys, monkeypatch)


GROW = [("Central", 130, 0.06), ("Bull", 260, 0.21), ("Bear", 40, -0.17)]


def test_growth_pass(capsys, monkeypatch) -> None:
    out = _grow([gfinal("G", 100, GROW)], capsys, monkeypatch)
    r = out["results"][0]
    assert out["profile"] == "growth" and out["min_upside"] == 2.0 and "hurdle" not in out
    assert r["verdict"] == "pass" and r["best"]["name"] == "Bull" and r["best_multiple"] == round(1.21 ** 5, 2)
    assert r["worst"]["name"] == "Bear" and r["reasons"] == []
    assert r["checks"] == {"best_ok": True, "central_above_price": True, "all_above_price": False}


def test_growth_fails_low_best(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 130, 0.06), ("Bull", 200, 0.12)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and r["checks"]["best_ok"] is False
    assert r["reasons"][0] == "Best scenario 'Bull' earns 12.0% a year, below the 14.9% a year that doubles the money (2.0x) over 5 years."


def test_growth_fails_central_below_price(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 95, 0.06), ("Bull", 260, 0.21)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and r["checks"]["central_above_price"] is False


def test_growth_best_irr_missing_fails(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 130, None), ("Bull", 260, None)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and r["best"] is None and r["best_multiple"] is None and r["reasons"]


def test_growth_central_irr_missing_fails(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 130, None), ("Bull", 260, 0.21)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and "'Central' could not be computed" in " ".join(r["reasons"])


def test_growth_other_scenario_irr_missing_fails(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 130, 0.06), ("Bull", 260, 0.21), ("Bear", 40, None)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and r["reasons"] == ["The return for scenario 'Bear' could not be computed."]


def test_growth_best_value_missing_fails(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 130, 0.06), ("Bull", None, 0.21)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and any("no value per share" in x for x in r["reasons"])


@pytest.mark.parametrize("horizon", [None, 0, 2.5, "5", True])
def test_growth_no_horizon_fails(horizon, capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, GROW, horizon=horizon)], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "fail" and "horizon" in r["reasons"][0]


def test_growth_stress_not_best(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("Central", 130, 0.06), ("Bull", 200, 0.12)], stress=("Storm", 900, 0.5))], capsys, monkeypatch)["results"][0]
    assert r["best"]["name"] == "Bull" and r["stress"]["name"] == "Storm" and r["verdict"] == "fail"
    assert r["value_range"] == [130, 900]


def _with_reference(f: dict, name: str, value: float, irr: float) -> dict:
    f["model"]["scenarios"].append({"name": name, "value_per_share": value, "reference": True})
    f["returns"]["scenarios"].append({"name": name, "irr": irr})
    return f


def test_growth_reference_scenario_is_never_best(capsys, monkeypatch) -> None:
    # A reference is the scenario the price implies, so its value sits at the price (100 here).
    f = _with_reference(gfinal("G", 100, [("Central", 130, 0.06), ("Bull", 200, 0.12)]), "Price-implied", 100.5, 0.35)
    r = _grow([f], capsys, monkeypatch)["results"][0]
    assert r["best"]["name"] == "Bull" and r["verdict"] == "fail"
    assert r["reference"] == [{"name": "Price-implied", "irr": 0.35, "value_per_share": 100.5}]
    assert r["value_range"] == [130, 200] and r["unsupported_labels"] == []


def test_value_reference_scenario_is_not_gated(capsys, monkeypatch) -> None:
    # Worth the price, so it carries no information about the downside and is left out of the gate.
    f = _with_reference(finalist("V", 50, [("Base", 62, 0.11), ("Bear", 45, 0.03)]), "Price-implied", 50, 0.0)
    r = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "pass" and r["worst"]["name"] == "Bear" and r["reference"][0]["name"] == "Price-implied"
    assert r["unsupported_labels"] == []


def test_growth_order_by_best(capsys, monkeypatch) -> None:
    out = _grow([gfinal("LO", 100, [("C", 130, 0.06), ("B", 230, 0.17)]), gfinal("HI", 100, GROW)], capsys, monkeypatch)
    assert [r["symbol"] for r in out["results"]] == ["HI", "LO"]


def test_growth_flagged(capsys, monkeypatch) -> None:
    r = _grow([gfinal("G", 100, [("C", 130, 0.06), ("B", 260, 0.21), ("Low", 110, 0.02)])], capsys, monkeypatch)["results"][0]
    assert r["verdict"] == "pass_flagged"


@pytest.mark.parametrize("key", ["hurdle", "floor"])
def test_growth_rejects_hurdle_floor(key, capsys, monkeypatch) -> None:
    rc, out = run_stdin_error(GATE, {"profile": "growth", key: 0.1, "finalists": [gfinal("G", 100, GROW)]}, capsys, monkeypatch)
    assert rc == 2 and key in out["error"]


def test_min_upside_three(capsys, monkeypatch) -> None:
    out = _grow([gfinal("G", 100, GROW)], capsys, monkeypatch, min_upside=3.0)
    r = out["results"][0]
    assert out["min_upside"] == 3.0 and r["verdict"] == "fail" and "(3.0x)" in r["reasons"][0]


def test_value_output_has_no_profile_key(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [finalist("S", 50, [("Base", 62, 0.11), ("Bear", 45, 0.03)])]}, capsys, monkeypatch)
    assert "profile" not in out and "best" not in out["results"][0]


RENDER = "stock-screener/scripts/render_pick.py"
SAMPLE = PLUGIN_ROOT / "docs/samples/stock-picker.json"


def pick_selection(tickers) -> dict:
    """The selection record the page orders by: SAFE, ABOVE and LOSS as finalists in that order."""
    order = ["SAFE", "ABOVE", "LOSS"]
    rows = []
    for i, ticker in enumerate(tickers):
        included = ticker in order
        rows.append({"ticker": ticker, "mechanical_rank": i + 1, "included": included,
                     "rank": order.index(ticker) + 1 if included else None,
                     "reason": "a finalist, in the coordinator's order" if included else "not a finalist: its price score is 3"})
    return {"version": 1, "as_of": "2026-10-05", "profile": "value",
            "policy": {"rank": "coordinator", "mechanical": "price-first", "rubric": "quick-read-v1"},
            "candidates": rows, "checks": []}


def pick_input() -> dict:
    gate = load_script(GATE).run_gate({"finalists": [
        finalist("SAFE", 50, [("Base", 62, 0.11), ("Bear", 45, 0.03)]),
        finalist("ABOVE", 50, [("Base", 70, 0.15), ("Bear", 55, 0.08)]),
        finalist("LOSS", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)]),
    ]})
    ev = [{"claim": "Orders up 6%", "source": "10-Q Item 2", "date": "2026-08-01"}]
    return {
        "as_of": "2026-10-05", "profile": "value · years · moderate risk", "gate": json.loads(json.dumps(gate)),
        "funnel": [{"stage": "Industries scanned", "count": 40}, {"stage": "Merged pool", "count": 24}, {"stage": "Finalists", "count": 3}, {"stage": "Picks", "count": 2}],
        "industries": [
            {"sector": "Industrials", "industry": "Railroads", "verdict": "favored", "contrarian": False, "temperature": "Volumes recovering.",
             "growth": "Carloads +3% (AAR, 2026-09-30)", "sentiment": "Neutral.", "leaders": [{"ticker": "SAFE", "name": "Safe Rail", "trend": "gaining"}],
             "prospects": [{"ticker": "OTHER", "name": "OTHER Inc", "market_cap": 2.1e9, "why": "Revenue up 10 of 12 quarters; FCF 4 of 4 years; 3 analysts."}], "evidence": ev},
            {"sector": "Consumer Discretionary", "industry": "Homebuilders", "verdict": "unfavored", "contrarian": True, "temperature": "Rates bite.",
             "growth": "Starts -2% (Census, 2026-09-17)", "sentiment": "Gloomy.", "leaders": [{"ticker": "ABOVE", "name": "Above Homes", "trend": "steady"}], "evidence": ev},
        ],
        "candidates": [
            {"ticker": t, "name": f"{t} Inc", "industry": "Railroads", "origin": o, "held": t == "LOSS",
             "scores": {"quality": 4, "direction": 3, "tailwind": 4, "value": 3}, "reasons": {k: f"{k} reason" for k in ("quality", "direction", "tailwind", "value")},
             "missing": "Market misses X.", "bad_pick": "If Y.", "health": "passed", "finalist": t in ("SAFE", "ABOVE", "LOSS")}
            for t, o in (("SAFE", "both"), ("ABOVE", "industry"), ("LOSS", "screen"), ("OTHER", "screen"))
        ],
        "picks": {"SAFE": {"thesis": "Steady rail volumes at a fair price.", "bad_pick": "A freight recession."},
                  "ABOVE": {"thesis": "Cheap builder.", "bad_pick": "Rates to 8%."}},
        "missing_roles": [], "notes": ["Sample built from invented figures."],
        "selection": pick_selection(["SAFE", "ABOVE", "LOSS", "OTHER"]),
    }


def _render(data, tmp_path, capsys):
    src = tmp_path / "pick.json"
    src.write_text(json.dumps(data))
    return run_json(load_script(RENDER), ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)


def test_render_pick_every_section(tmp_path, capsys) -> None:
    rc, res = _render(pick_input(), tmp_path, capsys)
    assert rc == 0, res
    assert res["picks"] == ["SAFE", "ABOVE"] and res["near_misses"] == ["LOSS"] and res["industries"] == 2 and res["candidates"] == 4
    html = (tmp_path / "p.html").read_text()
    assert "SAFE" in html and "Revenue up 10 of 12 quarters" in html


def test_render_pick_no_passes(tmp_path, capsys) -> None:
    data = pick_input()
    data["gate"] = json.loads(json.dumps(load_script(GATE).run_gate({"finalists": [finalist("LOSS", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)])]})))
    data["picks"] = {}
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 0 and res["picks"] == [] and res["near_misses"] == ["LOSS"]


@pytest.mark.parametrize("mutate, needle", [
    (lambda d: d.pop("gate"), "gate"),
    (lambda d: d["industries"][0].update(verdict="great"), "verdict"),
    (lambda d: d["candidates"][0]["scores"].update(quality=6), "score"),
    (lambda d: d["picks"].update(LOSS={"thesis": "x", "bad_pick": "y"}), "LOSS"),
])
def test_render_pick_validation(mutate, needle, tmp_path, capsys) -> None:
    data = pick_input()
    mutate(data)
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 2 and needle in res["error"]


def test_render_pick_rejects_undated_evidence(tmp_path, capsys) -> None:
    data = pick_input()
    del data["industries"][0]["evidence"][0]["date"]
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 2 and "Railroads" in res["error"] and "date" in res["error"]


def test_render_pick_sample_is_current() -> None:
    """docs/samples/stock-picker.json is pick_input() as committed; regenerate it when this fails."""
    assert json.loads(SAMPLE.read_text()) == pick_input()


def test_render_pick_body_intros() -> None:
    import re
    from second_opinion import page
    body = load_script(RENDER).BODY
    for m in re.finditer(r'<section([^>]*)>\s*<h2[^>]*>(.*?)</h2>\s*(<p class="sub)?', body, re.S):
        assert m.group(3), f"section {m.group(2)!r} has no intro line"
    assert page.FLAGS_INTRO in body


@requires_chrome
def test_render_pick_every_card_explains_itself(tmp_path, capsys) -> None:
    a = render_and_audit(RENDER, ["--in", str(SAMPLE)], tmp_path, capsys)
    assert_page_help(a)
    assert {"Picks", "Near misses", "Industry map", "Candidates"} <= {c["h2"] for c in a["cards"] if not c["hidden"]}


# --- final-review fixes -----------------------------------------------------------------------------


@pytest.mark.parametrize("mutate, needle", [
    (lambda d: d.update(industries=["oops"]), "industries"),
    (lambda d: d["industries"][0].update(evidence="a string"), "evidence"),
    (lambda d: d.update(candidates=[7]), "candidates"),
    (lambda d: d.update(funnel=[{"stage": "Pool", "remaining": 24}]), "count"),
    (lambda d: d["industries"][0].update(prospects="OTHER"), "prospects"),
    (lambda d: d["industries"][0]["prospects"][0].pop("ticker"), "prospect has no ticker"),
    (lambda d: d["gate"]["results"][0].update(page="javascript:alert(1)"), "https"),
])
def test_render_pick_rejects_malformed_input_with_exit_2(mutate, needle, tmp_path, capsys) -> None:
    data = pick_input()
    mutate(data)
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 2 and needle in res["error"], res


# --- deferred minors -------------------------------------------------------------------------------


def test_gate_nan_irr_counts_as_not_computed(capsys, monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"finalists": [{"symbol": "X", "price": 50, "model": {"scenarios": [{"name": "Base", "value_per_share": 60}, {"name": "Bear", "value_per_share": 45}]}, "returns": {"scenarios": [{"name": "Base", "irr": 0.12}, {"name": "Bear", "irr": NaN}]}}]}'))
    load_script(GATE).main()
    raw = capsys.readouterr().out
    assert "NaN" not in raw
    r = json.loads(raw)["results"][0]
    assert r["verdict"] == "fail" and any("'Bear' could not be computed" in s for s in r["reasons"])


@pytest.mark.parametrize("floor, irr, text", [
    (0.0, -0.02, "Worst scenario 'Bear' loses 2.0% a year, below the 0.0% floor."),
    (-0.05, -0.10, "Worst scenario 'Bear' loses 10.0% a year, below the -5.0% floor."),
    (0.03, 0.01, "Worst scenario 'Bear' earns 1.0% a year, below the 3.0% floor."),
])
def test_gate_floor_reason_always_names_the_floor(floor, irr, text, capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"floor": floor, "finalists": [finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, irr)])]}, capsys, monkeypatch)
    assert out["results"][0]["reasons"][0] == text


def test_gate_uses_the_price_the_returns_used(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 62, 0.11), ("Bear", 52, 0.03)])
    f["returns"]["price"] = 50.2
    out = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)
    assert out["results"][0]["price"] == 50.2
    f["returns"]["price"] = 60
    rc, err = run_stdin_error(GATE, {"finalists": [f]}, capsys, monkeypatch)
    assert rc == 2 and "price" in err["error"] and "returns" in err["error"]


def test_gate_reports_the_value_range(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [finalist("X", 50, [("Base", 62, 0.11), ("Bull", 80, 0.2), ("Bear", 45, 0.03)])]}, capsys, monkeypatch)
    assert out["results"][0]["value_range"] == [45, 80]


def _dom_text(data, tmp_path, capsys) -> str:
    """The page's visible text after its script runs (headless Chrome)."""
    import re
    import subprocess
    from page_dom import chrome_cmd
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 0, res
    doc = tmp_path / "full.html"
    doc.write_text(f'<!doctype html><html><head><meta charset="utf-8"></head><body>{(tmp_path / "p.html").read_text()}</body></html>')
    out = subprocess.run([*chrome_cmd(tmp_path, budget_ms=2000), "--dump-dom", doc.as_uri()],
                         capture_output=True, text=True, timeout=90).stdout
    body = out[out.find("<body"):]
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", body, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


@requires_chrome
def test_render_pick_no_passes_shows_the_message_and_near_misses(tmp_path, capsys) -> None:
    data = pick_input()
    data["gate"] = json.loads(json.dumps(load_script(GATE).run_gate({"finalists": [finalist("LOSS", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)])]})))
    data["picks"] = {}
    text = _dom_text(data, tmp_path, capsys)
    assert "No finalist passed the downside gate." in text
    assert "LOSS" in text and "Worst scenario 'Bear' loses 2.0% a year" in text


@requires_chrome
def test_render_pick_card_shows_the_value_range(tmp_path, capsys) -> None:
    text = _dom_text(pick_input(), tmp_path, capsys)
    assert "value $45.00 – $62.00" in text


@requires_chrome
def test_render_pick_leads_with_the_central_value(tmp_path, capsys) -> None:
    text = _dom_text(pick_input(), tmp_path, capsys)
    assert "Central value $62.00 vs price $50.00 · +11.0% a year" in text
    assert text.index("Central value $62.00") < text.index("worst Bear")
    assert "central $60.00 · +12.0% a year · worst" in text  # near-miss row (LOSS)
    assert "first scenario of the deep valuation" in (tmp_path / "p.html").read_text() and "not averaged" in (tmp_path / "p.html").read_text()


def _with_stress(f: dict, name: str) -> dict:
    for s in f["model"]["scenarios"]:
        if s["name"] == name:
            s["stress"] = True
            s["risk_ids"] = ["rate", "credit"]  # the compound test names the two risks landing at once
    return f


def test_gate_judges_the_severest_single_story_not_the_stress_test(capsys, monkeypatch) -> None:
    """A compound 'everything at once' case is reported, not gated: CVS failed on one at -12.7%."""
    out = run_stdin(GATE, {"finalists": [_with_stress(finalist("CMP", 50, [("Base", 66, 0.12), ("Squeeze", 48, 0.02), ("All at once", 20, -0.13)]), "All at once")]}, capsys, monkeypatch)
    r = out["results"][0]
    assert r["verdict"] == "pass" and r["worst"]["name"] == "Squeeze"
    assert r["stress"] == {"name": "All at once", "irr": -0.13, "value_per_share": 20}
    assert r["value_range"] == [20, 66]
    assert any("Stress test 'All at once'" in x and "not gated" in x and "13.0%" in x for x in r["reasons"])


def test_gate_still_fails_a_single_story_that_loses_money(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [_with_stress(finalist("CMP", 50, [("Base", 66, 0.12), ("Squeeze", 40, -0.03), ("All at once", 20, -0.13)]), "All at once")]}, capsys, monkeypatch)
    r = out["results"][0]
    assert r["verdict"] == "fail" and r["worst"]["name"] == "Squeeze"
    assert r["reasons"][0].startswith("Worst scenario 'Squeeze' loses 3.0%")


def test_gate_pass_flagged_looks_at_the_gated_scenarios(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [_with_stress(finalist("UP", 50, [("Base", 70, 0.15), ("Bear", 55, 0.08), ("All at once", 30, -0.05)]), "All at once")]}, capsys, monkeypatch)
    assert out["results"][0]["verdict"] == "pass_flagged"


def test_gate_never_treats_the_central_case_as_the_stress_test(capsys, monkeypatch) -> None:
    out = run_stdin(GATE, {"finalists": [_with_stress(finalist("C", 50, [("Base", 40, -0.02), ("Bear", 35, -0.04)]), "Base")]}, capsys, monkeypatch)
    r = out["results"][0]
    assert r["verdict"] == "fail" and r["stress"] is None and r["central"]["name"] == "Base"


def _growth_pick_input(capsys, monkeypatch) -> dict:
    gate = _grow([gfinal("GROW", 100, GROW), gfinal("MISS", 100, [("Central", 130, 0.06), ("Bull", 150, 0.08)])], capsys, monkeypatch)
    data = pick_input()
    data["profile"] = "growth"
    data["gate"] = gate
    data["picks"] = {"GROW": {"thesis": "A category leader early in its growth.", "bad_pick": "Growth stalls."}}
    for c in data["candidates"]:
        c["scores"] = {"quality": 4, "direction": 3, "tailwind": 4, "upside": 3}
        c["reasons"] = {k: f"{k} reason" for k in c["scores"]}
    return data


def test_growth_page_source_words_the_best_case(tmp_path, capsys, monkeypatch) -> None:
    rc, res = _render(_growth_pick_input(capsys, monkeypatch), tmp_path, capsys)
    assert rc == 0, res
    assert res["picks"] == ["GROW"] and res["near_misses"] == ["MISS"]
    html = (tmp_path / "p.html").read_text()
    assert "Best case" in html and "(not gated)" in html and "best case at least" in html and "growth gate" in html


@requires_chrome
def test_render_growth_page(tmp_path, capsys, monkeypatch) -> None:
    text = _dom_text(_growth_pick_input(capsys, monkeypatch), tmp_path, capsys)
    assert "As of 2026-10-05 · growth · best case at least 2x" in text
    assert "1 of 2 finalists passed the growth gate" in text
    assert "Best case 2.59x (Bull, +21.0% a year)" in text and "worst Bear -17.0% (not gated)" in text
    assert "hurdle" not in text.lower() and "floor" not in text.lower()
    assert "upside to the best case (U)" in text


def test_value_page_words_the_candidate_order(tmp_path, capsys) -> None:
    rc, res = _render(pick_input(), tmp_path, capsys)
    assert rc == 0, res
    html = (tmp_path / "p.html").read_text()
    sub = ("Every company in the merged pool, scored 1 to 5 on business quality (Q), direction (D), industry tailwind (T) "
           "and price against value (V), in the order the selection recorded.</p>")
    # the page's help names the ranking and says it is not a sum of the scores
    assert sub in html
    assert "saved in selection.json" in html and "not by the sum of the scores" in html and "#N its place" in html


def test_growth_page_is_titled_growth_picks(tmp_path, capsys, monkeypatch) -> None:
    rc, res = _render(_growth_pick_input(capsys, monkeypatch), tmp_path, capsys)
    assert rc == 0 and res["title"] == "Deep Growth Picks", res
    html = (tmp_path / "p.html").read_text()
    assert "<title>Deep Growth Picks</title>" in html and "'Deep growth picks'" in html


def test_value_page_title_is_unchanged(tmp_path, capsys) -> None:
    rc, res = _render(pick_input(), tmp_path, capsys)
    assert rc == 0 and res["title"] == "Deep Picks", res
    html = (tmp_path / "p.html").read_text()
    assert "<title>Deep Picks</title>" in html and '<h1 id="h1">Deep picks</h1>' in html


def test_growth_profile_with_a_value_gate_renders_as_value(tmp_path, capsys) -> None:
    data = pick_input()                       # an old folder: notes say growth, the gate is a value gate
    data["profile"] = "growth"
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 0 and res["title"] == "Deep Picks", res
    assert "<title>Deep Picks</title>" in (tmp_path / "p.html").read_text()


@requires_chrome
def test_growth_profile_with_a_value_gate_page_is_the_value_page(tmp_path, capsys) -> None:
    data = pick_input()
    data["profile"] = "growth"
    text = _dom_text(data, tmp_path, capsys)
    assert "Deep picks" in text and "Deep growth picks" not in text
    assert "price against value (V)" in text and "upside to the best case (U)" not in text


def _themed() -> dict:
    data = pick_input()
    data["themes"] = [{"theme": "Clinic software", "crowding": "overlooked", "crowding_why": "4 analysts on the median name.", "why_now": "A 2027 rule change.",
                       "segments": ["Health Information Services"], "prospects": [{"ticker": "OTHER", "name": "OTHER Inc", "market_cap": 2.1e9, "why": "trajectory: 7 of 8 quarters up"}],
                       "evidence": [{"claim": "CMS final rule", "source": "CMS, Federal Register", "date": "2026-11-02"}]}]
    data["candidates"][3].update(origin="theme", themes=["Clinic software"])
    return data


def test_render_pick_shows_themes_when_there_are_any(tmp_path, capsys) -> None:
    rc, res = _render(_themed(), tmp_path, capsys)
    assert rc == 0 and res["themes"] == 1
    html = (tmp_path / "p.html").read_text()
    assert "Clinic software" in html and "CMS final rule" in html
    rc, res = _render(pick_input(), tmp_path, capsys)
    assert rc == 0 and res["themes"] == 0


@pytest.mark.parametrize("mutate, needle", [
    (lambda d: d["themes"][0].update(crowding="hot"), "crowding"),
    (lambda d: d["themes"][0].pop("theme"), "theme has no name"),
    (lambda d: d["themes"][0]["evidence"][0].pop("source"), "source"),
    (lambda d: d["themes"][0]["prospects"][0].pop("ticker"), "prospect has no ticker"),
])
def test_render_pick_validates_themes(mutate, needle, tmp_path, capsys) -> None:
    data = _themed()
    mutate(data)
    rc, res = _render(data, tmp_path, capsys)
    assert rc == 2 and needle in res["error"], res


# --- A label counts only when the model carries its evidence (scenarios.split, strict) ---


def test_an_unsupported_reference_label_cannot_change_a_verdict(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)])
    plain = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    labelled = copy.deepcopy(f)
    labelled["model"]["scenarios"][1]["reference"] = True
    got = run_stdin(GATE, {"finalists": [labelled]}, capsys, monkeypatch)["results"][0]
    assert plain["verdict"] == got["verdict"] == "fail"
    assert got["unsupported_labels"] == [{"name": "Bear", "label": "reference",
                                          "why": "value 40.00 against a price of 50.00 is not what the price implies"}]


def test_an_unsupported_stress_label_cannot_change_a_verdict(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, 0.03), ("Storm", 10, -0.5)])
    plain = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    labelled = copy.deepcopy(f)
    labelled["model"]["scenarios"][2].update({"stress": True, "risk_ids": ["rate"]})
    got = run_stdin(GATE, {"finalists": [labelled]}, capsys, monkeypatch)["results"][0]
    assert plain["verdict"] == got["verdict"] == "fail"
    assert plain["worst"]["name"] == got["worst"]["name"] == "Storm"
    assert got["stress"] is None and got["unsupported_labels"][0]["label"] == "stress"


def test_a_stress_label_with_two_risk_ids_is_honoured(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 45, 0.03), ("Storm", 10, -0.5)])
    f["model"]["scenarios"][2].update({"stress": True, "risk_ids": ["rate", "credit"]})
    got = run_stdin(GATE, {"finalists": [f]}, capsys, monkeypatch)["results"][0]
    assert got["verdict"] == "pass" and got["stress"]["name"] == "Storm"
    assert got["unsupported_labels"] == [] and got["worst"]["name"] == "Bear"
    assert got["value_range"] == [10, 60]


def test_legacy_label_policy_keeps_the_old_reading_of_labels(capsys, monkeypatch) -> None:
    f = finalist("X", 50, [("Base", 60, 0.12), ("Bear", 40, -0.02)])
    f["model"]["scenarios"][1]["reference"] = True
    got = run_stdin(GATE, {"label_policy": "legacy", "finalists": [f]}, capsys, monkeypatch)["results"][0]
    assert got["verdict"] == "pass_flagged" and got["unsupported_labels"] == []


def test_an_unknown_label_policy_is_exit_2(capsys, monkeypatch) -> None:
    rc, out = run_stdin_error(GATE, {"label_policy": "loose", "finalists": [finalist("X", 50, [("B", 60, 0.1)])]}, capsys, monkeypatch)
    assert rc == 2 and "label_policy" in out["error"]


# --- The page's candidate order is the selection record's ---


def _write(data: dict, tmp_path) -> Path:
    src = tmp_path / "in.json"
    src.write_text(json.dumps(data))
    return src


def _render_to(data: dict, out: Path, tmp_path, capsys) -> None:
    run_json(load_script(RENDER), ["--in", str(_write(data, tmp_path)), "--out", str(out)], capsys)


def test_the_page_order_is_the_records_order_whatever_the_input_order(tmp_path, capsys) -> None:
    data = pick_input()
    shuffled = copy.deepcopy(data)
    shuffled["candidates"] = list(reversed(shuffled["candidates"]))
    _render_to(data, tmp_path / "a.html", tmp_path, capsys)
    _render_to(shuffled, tmp_path / "b.html", tmp_path, capsys)
    assert (tmp_path / "a.html").read_text() == (tmp_path / "b.html").read_text()


def test_a_candidate_missing_from_the_selection_is_exit_2(tmp_path, capsys) -> None:
    data = pick_input()
    data["candidates"].append({"ticker": "GHOST", "scores": {"quality": 3, "direction": 3, "tailwind": 3, "value": 3}})
    rc, out = run_json(load_script(RENDER), ["--in", str(_write(data, tmp_path)), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 2 and "GHOST" in out["error"] and "selection" in out["error"]


def test_a_pick_input_without_a_selection_is_exit_2(tmp_path, capsys) -> None:
    data = pick_input()
    del data["selection"]
    rc, out = run_json(load_script(RENDER), ["--in", str(_write(data, tmp_path)), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 2 and "selection" in out["error"]


def test_the_page_shows_the_recorded_rank_and_reason(tmp_path, capsys) -> None:
    data = pick_input()
    _render_to(data, tmp_path / "p.html", tmp_path, capsys)
    html = (tmp_path / "p.html").read_text()
    assert "#1" in html and "#3" in html and "a finalist, in the coordinator's order" in html


@requires_chrome
def test_every_candidate_shows_a_total_and_nothing_is_undefined(tmp_path, capsys) -> None:
    """Caught a shipped page defect: the row template still read a total the server no longer sent."""
    text = _dom_text(pick_input(), tmp_path, capsys)
    assert "undefined" not in text
    assert "14" in text  # each sample candidate scores 4 + 3 + 4 + 3
