"""pick_compare.py: the three selectors compared on the same stored candidates."""

from __future__ import annotations

import json

from scripts_util import load_script, run_json

compare = load_script("stock-screener/scripts/pick_compare.py")


def record(root, name, rows):
    """rows: [(ticker, score, mechanical_rank, included_rank or None, preflight_central)]"""
    run = root / name
    run.mkdir(parents=True)
    cands = [{"ticker": t, "score": s, "mechanical_rank": m, "rank": r, "included": r is not None,
              "preflight": {"central": p, "bear": None, "bull": None},
              "features": {"preflight": {"central": p}}} for t, s, m, r, p in rows]
    (run / "selection.json").write_text(json.dumps({"version": 1, "as_of": "2026-11-10", "candidates": cands}))
    return run


def test_the_three_selectors_are_compared_over_the_same_candidates(tmp_path, capsys) -> None:
    run = record(tmp_path, "pick-a", [
        ("AAA", 5, 2, 1, 0.20), ("BBB", 5, 1, 2, 0.10), ("CCC", 3, 3, None, 0.28),
        ("DDD", 2, 4, None, 0.05), ("EEE", 1, 5, None, -0.02)])
    rc, out = run_json(compare, ["--runs", str(run)], capsys)
    assert rc == 0, out
    per = out["runs"][0]
    assert per["candidates"] == 5
    # the coordinator put AAA (rank 1) first; the price-first baseline follows the score, then the
    # mechanical rank; the evidence selector breaks a score tie on the preflight
    assert per["order"]["coordinator"] == ["AAA", "BBB", "CCC", "DDD", "EEE"]
    assert per["order"]["deterministic"] == ["BBB", "AAA", "CCC", "DDD", "EEE"]
    assert per["order"]["evidence"] == ["AAA", "BBB", "CCC", "DDD", "EEE"]
    assert per["agreement"]["coordinator_vs_deterministic"] is not None
    assert per["top_n_overlap"]["evidence_vs_coordinator"]["shared"] == ["AAA", "BBB"]


def test_a_record_from_before_the_preflight_is_flagged_not_scored(tmp_path, capsys) -> None:
    run = record(tmp_path, "pick-b", [(f"T{i}", 3, i + 1, 1 if i == 0 else None, None) for i in range(6)])
    rc, out = run_json(compare, ["--runs", str(run)], capsys)
    assert rc == 0 and "NO_PREFLIGHT" in {f["code"] for f in out["flags"]}
    assert out["runs"][0]["agreement"].get("coordinator_vs_evidence") is None


def test_a_small_candidate_set_is_flagged(tmp_path, capsys) -> None:
    run = record(tmp_path, "pick-c", [("AAA", 4, 1, 1, 0.1), ("BBB", 3, 2, None, 0.05)])
    rc, out = run_json(compare, ["--runs", str(run)], capsys)
    assert rc == 0 and "SMALL_SAMPLE" in {f["code"] for f in out["flags"]}


def test_a_run_without_a_selection_is_exit_2(tmp_path, capsys) -> None:
    (tmp_path / "pick-empty").mkdir()
    rc, out = run_json(compare, ["--runs", str(tmp_path / "pick-empty")], capsys)
    assert rc == 2 and "selection.json" in out["error"]
