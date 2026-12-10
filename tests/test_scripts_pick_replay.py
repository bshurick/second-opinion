"""pick_replay.py: an engineering comparison of two deep-picker run folders. Pure file work."""

from __future__ import annotations

import json

import pytest
from scripts_util import load_script, run_json

replay = load_script("stock-screener/scripts/pick_replay.py")


def run_folder(root, name, *, searches, missing, finalists, verdicts, evidence=2, ranks=None, budget=True, selection=True):
    run = root / name
    for sub in ("cards", "industries"):
        (run / sub).mkdir(parents=True)
    if budget:
        (run / "budget.json").write_text(json.dumps({"plan": "picker-3", "caps": {"scanners": 18, "quick_reads": 30, "valuations": 69},
                                                     "used": searches}))
    industries = [{"industry": "Railroads", "verdict": "favored",
                   "evidence": [{"claim": f"claim {i}", "source": "AAR", "date": "2026-09-30"} for i in range(evidence)]}]
    tickers = ["SAFE", "ABOVE", "LOSS", "OTHER"]
    candidates = [{"ticker": t, "scores": {"quality": 3, "direction": 3, "tailwind": 3, "value": 3},
                   "evidence": [{"claim": "c", "source": "10-K", "date": "2026-02-20"}] * evidence} for t in tickers]
    gate = {"hurdle": 0.1, "floor": 0.0, "counts": {"pass": 0, "pass_flagged": 0, "fail": 0},
            "results": [{"symbol": s, "verdict": v, "reasons": [], "central": {"name": "Base", "irr": 0.11, "value_per_share": 60},
                         "worst": {"name": "Bear", "irr": 0.03, "value_per_share": 52}, "stress": None} for s, v in verdicts.items()]}
    for v in verdicts.values():
        gate["counts"]["pass" if v == "pass" else v] = gate["counts"].get("pass" if v == "pass" else v, 0) + 1
    (run / "pick.json").write_text(json.dumps({"gate": gate, "industries": industries, "themes": [], "candidates": candidates,
                                               "missing_roles": missing, "notes": []}))
    (run / "gate.out.json").write_text(json.dumps(gate))
    if selection:
        rows = []
        for i, t in enumerate(tickers):
            included = t in finalists
            rows.append({"ticker": t, "mechanical_rank": (ranks or {}).get(t, i + 1), "included": included,
                         "rank": finalists.index(t) + 1 if included else None, "reason": "r"})
        (run / "selection.json").write_text(json.dumps({"version": 1, "as_of": "2026-11-10", "candidates": rows}))
    return run


def test_the_replay_measures_searches_evidence_and_agreement(tmp_path, capsys) -> None:
    old = run_folder(tmp_path, "old", searches={"scanners": 18, "quick_reads": 30, "valuations": 69}, missing=["ABOVE Red team"],
                     finalists=["SAFE", "ABOVE", "LOSS"], verdicts={"SAFE": "pass", "ABOVE": "pass_flagged", "LOSS": "fail", "OTHER": "fail"})
    new = run_folder(tmp_path, "new", searches={"scanners": 6, "quick_reads": 12, "valuations": 24}, missing=[],
                     finalists=["SAFE", "ABOVE", "OTHER"], verdicts={"SAFE": "pass", "ABOVE": "pass_flagged", "LOSS": "fail", "OTHER": "pass"},
                     evidence=3)
    rc, out = run_json(replay, ["--old", str(old), "--new", str(new)], capsys)
    assert rc == 0, out
    assert out["measures"]["old"]["searches"]["total"] == 117 and out["measures"]["new"]["searches"]["total"] == 42
    assert out["measures"]["old"]["roles_missing"] == ["ABOVE Red team"] and out["measures"]["new"]["roles_missing"] == []
    assert out["measures"]["new"]["dated_evidence"] > out["measures"]["old"]["dated_evidence"]
    assert out["agreement"]["finalists_shared"] == pytest.approx(2 / 4, abs=1e-6)
    assert out["agreement"]["verdict_changes"] == {"OTHER": ["fail", "pass"]}
    assert out["agreement"]["rank_stability"] is None  # identical ranks: no spread
    assert out["measures"]["old"]["agents"] is None and "NO_META" in {f["code"] for f in out["flags"]}


def test_meta_files_supply_the_counts_the_folders_cannot(tmp_path, capsys) -> None:
    old = run_folder(tmp_path, "old", searches={"scanners": 1}, missing=[], finalists=["SAFE"],
                     verdicts={"SAFE": "pass", "ABOVE": "pass", "LOSS": "fail", "OTHER": "fail"})
    new = run_folder(tmp_path, "new", searches={"scanners": 1}, missing=[], finalists=["SAFE"],
                     verdicts={"SAFE": "pass", "ABOVE": "pass", "LOSS": "fail", "OTHER": "fail"})
    (tmp_path / "old-meta.json").write_text(json.dumps({"agents": 31, "wall_seconds": 900, "tokens": 250000}))
    (tmp_path / "new-meta.json").write_text(json.dumps({"agents": 14, "wall_seconds": 300, "tokens": 90000}))
    rc, out = run_json(replay, ["--old", str(old), "--new", str(new), "--meta", str(tmp_path / "old-meta.json"),
                                "--meta-new", str(tmp_path / "new-meta.json")], capsys)
    assert rc == 0 and out["measures"]["new"]["agents"] == 14 and out["measures"]["old"]["tokens"] == 250000
    assert "NO_META" not in {f["code"] for f in out["flags"]}


@pytest.mark.parametrize("what, needle", [("budget", "BUDGET_MISSING"), ("selection", "SELECTION_MISSING")])
def test_a_missing_artifact_raises_a_flag_not_a_crash(what, needle, tmp_path, capsys) -> None:
    old = run_folder(tmp_path, "old", searches={"scanners": 1}, missing=[], finalists=["SAFE"],
                     verdicts={"SAFE": "pass", "ABOVE": "pass", "LOSS": "fail", "OTHER": "fail"},
                     budget=what != "budget", selection=what != "selection")
    new = run_folder(tmp_path, "new", searches={"scanners": 1}, missing=[], finalists=["SAFE"],
                     verdicts={"SAFE": "pass", "ABOVE": "pass", "LOSS": "fail", "OTHER": "fail"})
    rc, out = run_json(replay, ["--old", str(old), "--new", str(new)], capsys)
    assert rc == 0 and needle in {f["code"] for f in out["flags"]}
