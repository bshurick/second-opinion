"""deep_resume.py: what a deep rerun has to redo, from what the case already holds."""

from __future__ import annotations

import json

from scripts_util import load_script, run_json

resume = load_script("valuation/scripts/deep_resume.py")


def make_case(tmp_path, *, roles=("forensic", "segments", "claims", "industry"), ledger=None, runs=True):
    case = tmp_path / "deep-SAFE"
    (case / "research").mkdir(parents=True)
    (case / "threads").mkdir()
    for role in roles:
        (case / "research" / f"{role}.md").write_text(f"# {role}\nfindings\n", encoding="utf-8")
        (case / "research" / f"{role}.md").touch()
    (case / "model.json").write_text(json.dumps({"central": "Base", "segments": []}))
    if ledger is not None:
        (case / "ledger.json").write_text(json.dumps({"entries": ledger}))
    if runs:
        (case / "runs.json").write_text(json.dumps([{"run": 1, "label": "baseline", "model_digest": "sha256:abc",
                                                     "at": "2026-11-10T10:00:00+00:00"}]))
    # every findings file is from the day the model was valued
    import os
    import time
    stamp = time.mktime((2026, 11, 10, 12, 0, 0, 0, 0, -1))
    for path in (case / "research").glob("*.md"):
        os.utime(path, (stamp, stamp))
    return case


def test_a_complete_case_reuses_every_role(tmp_path, capsys) -> None:
    case = make_case(tmp_path)
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0, out
    state = out["state"]
    assert state["todo"] == [] and sorted(state["reused"]) == ["claims", "forensic", "industry", "segments"]
    assert state["last_run"] == "2026-11-10T10:00:00+00:00" and "ROLES_MISSING" not in {f["code"] for f in out["flags"]}


def test_a_missing_findings_file_is_back_in_the_queue(tmp_path, capsys) -> None:
    case = make_case(tmp_path, roles=("segments", "claims", "industry"))
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0 and out["state"]["todo"] == ["forensic"] and "ROLES_MISSING" in {f["code"] for f in out["flags"]}


def test_a_belief_contradicted_after_a_role_wrote_puts_it_back(tmp_path, capsys) -> None:
    ledger = [{"id": "b-1", "headline": "Margins hold", "stakes": "high", "verdict": "contradicted",
               "for": [{"claim": "margin fell", "source": "10-Q", "date": "2026-12-01"}], "roles": ["forensic"]}]
    case = make_case(tmp_path, ledger=ledger)
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0 and out["state"]["todo"] == ["forensic"] and out["state"]["contradicted"] == ["b-1"]


def test_a_case_without_runs_is_still_reported(tmp_path, capsys) -> None:
    case = make_case(tmp_path, runs=False)
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0 and out["state"]["last_run"] is None


def test_a_belief_recorded_before_the_role_wrote_is_not_news(tmp_path, capsys) -> None:
    ledger = [{"id": "b-2", "stakes": "high", "verdict": "doubtful",
               "for": [{"claim": "old", "source": "10-K", "date": "2026-11-01"}], "roles": ["forensic"]}]
    case = make_case(tmp_path, ledger=ledger)  # findings are from 2026-11-10, after the evidence
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0 and out["state"]["todo"] == []


def test_a_medium_stake_doubt_does_not_repeat_every_role(tmp_path, capsys) -> None:
    ledger = [{"id": "b-3", "stakes": "medium", "verdict": "doubtful",
               "for": [{"claim": "newer", "source": "10-Q", "date": "2026-12-01"}], "roles": ["segments"]}]
    case = make_case(tmp_path, ledger=ledger)
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0 and out["state"]["todo"] == [] and out["state"]["contradicted"] == []


def test_a_contradicted_belief_puts_its_thread_back_in_the_queue(tmp_path, capsys) -> None:
    ledger = [{"id": "b-4", "stakes": "high", "verdict": "contradicted", "thread": "threads/2-pricing.md",
               "for": [{"claim": "pricing broke", "source": "8-K", "date": "2026-12-01"}]}]
    case = make_case(tmp_path, ledger=ledger)
    rc, out = run_json(resume, ["--case", str(case)], capsys)
    assert rc == 0 and out["state"]["todo"] == ["threads/2-pricing.md"]
    assert out["state"]["threads"]["threads/2-pricing.md"] == {"present": False, "belief": "b-4"}
