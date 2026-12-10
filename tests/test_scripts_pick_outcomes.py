"""pick_outcomes.py: the forward record of what happened to every finalist, failures included."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from scripts_util import load_script, run_json

outcomes = load_script("stock-screener/scripts/pick_outcomes.py")


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """The store is its own file under the plugin data dir."""
    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path))
    return tmp_path


def bars(start: dt.date, days: int, first: float, last: float) -> list[dict]:
    step = (last - first) / max(days - 1, 1)
    return [{"date": (start + dt.timedelta(days=i)).isoformat(), "close": round(first + step * i, 4),
             "adj_close": round(first + step * i, 4), "volume": 1} for i in range(days)]


def make_run(tmp_path, *, verdicts=None, included=("SAFE", "ABOVE"), excluded=("LOSS", "OTHER", "DEAR")):
    run = tmp_path / "pick-2026-11-10"
    run.mkdir(parents=True)
    verdicts = verdicts or {"SAFE": "pass", "ABOVE": "pass_flagged", "LOSS": "fail"}
    rows = []
    for i, t in enumerate(list(included) + list(excluded)):
        rows.append({"ticker": t, "mechanical_rank": i + 1, "included": t in included,
                     "rank": list(included).index(t) + 1 if t in included else None, "reason": "r"})
    (run / "selection.json").write_text(json.dumps({"version": 1, "as_of": "2026-11-10", "candidates": rows}))
    results = []
    for t, v in verdicts.items():
        results.append({"symbol": t, "verdict": v, "price": 50.0,
                        "central": {"name": "Base", "irr": 0.12, "value_per_share": 90.0},
                        "worst": {"name": "Bear", "irr": -0.02, "value_per_share": 45.0},
                        "best": {"name": "Bull", "irr": 0.19, "value_per_share": 120.0}, "stress": None, "reasons": []})
    (run / "gate.out.json").write_text(json.dumps({"hurdle": 0.1, "floor": 0.0, "results": results, "counts": {}}))
    for t in verdicts:
        case = tmp_path / f"deep-{t}"
        case.mkdir(exist_ok=True)
        (case / "returns.out.json").write_text(json.dumps({"price": 50.0, "horizon": 5, "scenarios": []}))
        (case / "model.out.json").write_text(json.dumps({"horizon": 5, "input_digest": "sha256:abc"}))
    return run


def add(run, tmp_path, capsys, *extra):
    return run_json(outcomes, ["add", "--run", str(run), "--cases", str(tmp_path), "--as-of", "2026-11-10", *extra], capsys)


def test_add_records_every_finalist_including_failures_and_a_predetermined_control(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    rc, out = add(run, tmp_path, capsys, "--controls", "2")
    assert rc == 0, out
    book = json.loads((tmp_path / "outcomes.json").read_text())
    kinds = {r["symbol"]: r["kind"] for r in book["records"]}
    assert kinds == {"SAFE": "finalist", "ABOVE": "finalist", "LOSS": "finalist", "OTHER": "control", "DEAR": "control"}
    loss = next(r for r in book["records"] if r["symbol"] == "LOSS")
    assert loss["verdict"] == "fail" and loss["price"] == 50.0 and loss["observations"] == []
    assert loss["scenarios"]["central"] == {"name": "Base", "irr": 0.12, "value": 90.0}
    assert loss["scenarios"]["worst"]["irr"] == -0.02 and loss["scenarios"]["best"]["irr"] == 0.19
    assert out["recorded"] == 5 and out["controls"] == 2


def test_adding_the_same_run_twice_changes_nothing(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    add(run, tmp_path, capsys)
    first = (tmp_path / "outcomes.json").read_text()
    rc, out = add(run, tmp_path, capsys)
    assert rc == 0 and (tmp_path / "outcomes.json").read_text() == first and out["recorded"] == 0


def test_the_store_is_its_own_file(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    add(run, tmp_path, capsys)
    assert (tmp_path / "outcomes.json").is_file() and not (tmp_path / "picks.json").exists()


def test_update_appends_one_observation_per_priceable_record(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    add(run, tmp_path, capsys)
    start = dt.date(2026, 11, 10)
    hist = {"SAFE": bars(start, 366, 50.0, 60.0), "ABOVE": bars(start, 366, 50.0, 45.0),
            "LOSS": bars(start, 366, 50.0, 55.0), "SPY": bars(start, 366, 100.0, 110.0)}
    rc, out = outcomes.run(["update", "--as-of", "2027-11-10", "--history", "injected?"]) if False else (0, None)
    # the history is injected through the module's own hook
    outcomes.history = lambda tickers, since: hist  # type: ignore[attr-defined]
    rc, out = run_json(outcomes, ["update", "--as-of", "2027-11-10"], capsys)
    book = json.loads((tmp_path / "outcomes.json").read_text())
    safe = next(r for r in book["records"] if r["symbol"] == "SAFE")
    assert rc == 0 and len(safe["observations"]) == 1
    obs = safe["observations"][0]
    assert obs["as_of"] == "2027-11-10" and obs["total_return"] == pytest.approx(60 / 50 - 1, abs=1e-4)
    assert obs["benchmark_return"] == pytest.approx(110 / 100 - 1, abs=1e-4)
    assert out["observed"] == 3 and "DEAR" in out["unobservable"]
    dear = next(r for r in book["records"] if r["symbol"] == "DEAR")
    assert dear["observations"] == [] and dear["unobservable"] is True


def test_report_measures_the_error_against_the_scenarios(tmp_path, capsys) -> None:
    run = make_run(tmp_path)
    add(run, tmp_path, capsys)
    start = dt.date(2026, 11, 10)
    # SAFE returns 20% in total over a year, against a central case that claims 12% a year
    hist = {"SAFE": bars(start, 366, 50.0, 60.0), "ABOVE": bars(start, 366, 50.0, 55.0),
            "LOSS": bars(start, 366, 50.0, 52.5), "OTHER": bars(start, 366, 50.0, 40.0),
            "DEAR": bars(start, 366, 50.0, 45.0), "SPY": bars(start, 366, 100.0, 110.0)}
    outcomes.history = lambda tickers, since: hist  # type: ignore[attr-defined]
    run_json(outcomes, ["update", "--as-of", "2027-11-10", "--every-days", "0"], capsys)
    rc, out = run_json(outcomes, ["report", "--as-of", "2027-11-10"], capsys)
    assert rc == 0, out
    window = out["windows"][0]
    assert window["years"] == 1 and window["records"] == 5
    # SAFE +20%, ABOVE +10%, LOSS +5% over a year against a 12% central case; the two controls
    # have no valuation, so they count in the coverage and the control median, not the errors.
    assert window["realized_vs_central"]["records"] == 3
    assert window["realized_vs_central"]["median"] == pytest.approx(-0.02, abs=2e-3)
    assert window["envelope_share"] == pytest.approx(0.6667, abs=1e-4)  # rounded to 4 dp in the report   # ABOVE and LOSS; SAFE beat the best case
    assert window["benchmark_excess"]["median"] is not None
    assert {k: v["records"] for k, v in window["by_verdict"].items() if k != "control"} == {"pass": 1, "pass_flagged": 1, "fail": 1}
    assert window["selected_vs_control"]["selected"] == pytest.approx(0.1001, abs=2e-3)
    assert window["selected_vs_control"]["control"] == pytest.approx(-0.15, abs=5e-3)
    assert out["coverage"] == {"recorded": 5, "observed": 5, "unobservable": 0}


def test_an_empty_store_reports_nothing_and_says_so(tmp_path, capsys) -> None:
    rc, out = run_json(outcomes, ["report", "--as-of", "2027-11-10"], capsys)
    assert rc == 0 and out["windows"] == [] and "NO_RECORDS" in {f["code"] for f in out["flags"]}
