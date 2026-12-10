"""industry_artifact.py: the run's canonical industry evidence, created and merged."""

from __future__ import annotations

import json

from scripts_util import load_script, run_json

artifact_cli = load_script("stock-screener/scripts/industry_artifact.py")


def test_from_scan_writes_one_artifact_per_industry(tmp_path, capsys) -> None:
    folder = tmp_path / "industries"
    folder.mkdir()
    (folder / "group1.json").write_text(json.dumps([
        {"industry": "Railroads", "topics": {"market-size": "Carloads up 3%", "regulation": "A new crew rule"},
         "evidence": [{"claim": "Carloads up 3%", "source": "AAR", "date": "2026-09-30"}, {"claim": "A new crew rule", "source": "STB", "date": "2026-10-02"}]},
        {"industry": "Banks", "evidence": [{"claim": "Capital rules eased", "source": "Fed", "date": "2026-09-01"}]}]))
    rc, out = run_json(artifact_cli, ["from-scan", "--industries", str(folder), "--as-of", "2026-11-10"], capsys)
    assert rc == 0, out
    art = json.loads((folder / "canonical-railroads.json").read_text())
    assert art["industry"] == "Railroads" and art["as_of"] == "2026-11-10"
    assert [c["topic"] for c in art["claims"]] == ["market-size", "regulation"]
    assert art["claims"][0]["source"] == "AAR" and art["claims"][0]["date"] == "2026-09-30"
    banks = json.loads((folder / "canonical-banks.json").read_text())
    assert banks["claims"] == [] and "NO_TOPICS" in {f["code"] for f in out["flags"]}


def test_a_second_scan_merges_into_the_existing_artifact(tmp_path, capsys) -> None:
    folder = tmp_path / "industries"
    folder.mkdir()
    (folder / "group1.json").write_text(json.dumps([{"industry": "Railroads", "topics": {"market-size": "Carloads up 3%"}, "evidence": []}]))
    run_json(artifact_cli, ["from-scan", "--industries", str(folder), "--as-of", "2026-11-10"], capsys)
    (folder / "group1.json").write_text(json.dumps([{"industry": "Railroads", "topics": {"competitors": "One merge cleared"}, "evidence": []}]))
    run_json(artifact_cli, ["from-scan", "--industries", str(folder), "--as-of", "2026-11-11"], capsys)
    art = json.loads((folder / "canonical-railroads.json").read_text())
    assert [c["topic"] for c in art["claims"]] == ["market-size", "competitors"] and art["as_of"] == "2026-11-11"


def test_merge_adds_only_what_is_new(tmp_path, capsys) -> None:
    path = tmp_path / "canonical-banks.json"
    path.write_text(json.dumps({"industry": "Banks", "as_of": "2026-11-10", "updated": ["scanner-1"],
                                "claims": [{"topic": "regulation", "claim": "Capital rules eased", "source": "Fed", "date": "2026-09-01", "added_by": "scanner-1"}]}))
    update = tmp_path / "update.json"
    update.write_text(json.dumps({"industry": "Banks", "as_of": "2026-11-12", "updated": ["finalist-MID"],
                                  "claims": [{"topic": "regulation", "claim": "Capital rules eased", "source": "Fed", "date": "2026-09-01", "added_by": "finalist-MID"},
                                             {"topic": "competitors", "claim": "A regional bank exits", "source": "10-Q", "date": "2026-11-01", "added_by": "finalist-MID"}]}))
    rc, out = run_json(artifact_cli, ["merge", "--path", str(path), "--update", str(update)], capsys)
    assert rc == 0 and out["claims"] == 2 and out["added"] == 1
    art = json.loads(path.read_text())
    assert art["updated"] == ["scanner-1", "finalist-MID"] and art["as_of"] == "2026-11-12"


def test_a_malformed_update_is_exit_2_and_nothing_is_written(tmp_path, capsys) -> None:
    path = tmp_path / "canonical-banks.json"
    path.write_text(json.dumps({"industry": "Banks", "claims": []}))
    before = path.read_text()
    update = tmp_path / "update.json"
    update.write_text(json.dumps({"industry": "Banks", "claims": [{"topic": "x"}]}))
    rc, out = run_json(artifact_cli, ["merge", "--path", str(path), "--update", str(update)], capsys)
    assert rc == 2 and "claim needs" in out["error"] and path.read_text() == before


def test_an_unreadable_existing_artifact_is_never_overwritten(tmp_path, capsys) -> None:
    folder = tmp_path / "industries"
    folder.mkdir()
    (folder / "group1.json").write_text(json.dumps([{"industry": "Railroads", "topics": {"market-size": "x"}, "evidence": []}]))
    broken = folder / "canonical-railroads.json"
    broken.write_text("{half")
    rc, out = run_json(artifact_cli, ["from-scan", "--industries", str(folder), "--as-of", "2026-11-10"], capsys)
    assert rc == 2 and "not readable" in out["error"] and broken.read_text() == "{half"
