"""industry.py: one canonical, dated evidence artifact per run and industry."""

from __future__ import annotations

import pytest

from second_opinion import industry


def claim(topic, text, date="2026-09-30", source="AAR"):
    return {"topic": topic, "claim": text, "source": source, "date": date, "added_by": "scanner-1"}


def test_an_industry_object_becomes_a_dated_artifact() -> None:
    obj = {"industry": "Railroads", "evidence": [{"claim": "Carloads up 3%", "source": "AAR", "date": "2026-09-30"}]}
    art = industry.artifact(obj, "2026-11-10", "scanner-1", {"market-size": "Carloads up 3%"})
    assert art["industry"] == "Railroads" and art["as_of"] == "2026-11-10"
    assert art["claims"] == [claim("market-size", "Carloads up 3%")]


def test_two_updates_are_merged_without_losing_either() -> None:
    first = industry.artifact({"industry": "Railroads", "evidence": []}, "2026-11-10", "scanner-1",
                              {"market-size": "Carloads up 3%", "competitors": "Two Class I railroads merge"})
    second = industry.artifact({"industry": "Railroads", "evidence": []}, "2026-11-11", "finalist-SAFE",
                               {"competitors": "A third cuts guidance", "regulation": "A new crew rule"})
    merged = industry.merge(first, second)
    topics = [c["topic"] for c in merged["claims"]]
    assert topics == ["market-size", "competitors", "competitors", "regulation"]
    assert merged["as_of"] == "2026-11-11" and merged["updated"] == ["scanner-1", "finalist-SAFE"]


def test_the_same_claim_twice_appears_once() -> None:
    one = industry.artifact({"industry": "Banks", "evidence": []}, "2026-11-10", "scanner-1", {"regulation": "Capital rules eased"})
    again = industry.artifact({"industry": "Banks", "evidence": []}, "2026-11-11", "finalist-MID", {"regulation": "Capital rules eased"})
    assert len(industry.merge(one, again)["claims"]) == 1


def test_an_empty_update_leaves_the_artifact_as_it_was() -> None:
    first = industry.artifact({"industry": "Banks", "evidence": []}, "2026-11-10", "scanner-1", {"regulation": "Capital rules eased"})
    assert industry.merge(first, {"industry": "Banks", "claims": [], "updated": []})["claims"] == first["claims"]


@pytest.mark.parametrize("broken", [{"claims": "no"}, {"claims": [{"topic": "x"}]}, "not an object"])
def test_a_malformed_artifact_raises_rather_than_overwriting(broken) -> None:
    with pytest.raises(ValueError):
        industry.merge(broken, {"industry": "Banks", "claims": []})
