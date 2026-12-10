"""A deep pack seeded from the quick reader's card pack: its complete common files are reused."""

from __future__ import annotations

import json

from test_pack import make_runner  # the pack suite's own script stand-in

from second_opinion import pack


def card_pack(tmp_path, *, with_edgar=True):
    card = tmp_path / "cards" / "GROW"
    (card / "releases").mkdir(parents=True)
    if with_edgar:
        (card / "edgar.json").write_text(json.dumps({"symbol": "GROW", "annual": [{"fiscal_year": y, "revenue": 1e6 * y} for y in range(2021, 2026)],
                                                     "flags": []}))
    (card / "earnings.json").write_text(json.dumps({"releases": []}))
    (card / "releases" / "2026-02-20.txt").write_text("an earnings release")
    (card / "sentiment.json").write_text(json.dumps({"news": []}))
    return card


def test_seed_files_copies_what_the_card_has(tmp_path) -> None:
    card = card_pack(tmp_path)
    out = tmp_path / "deep"
    out.mkdir()
    copied = pack.seed_files(card, out)
    assert copied == {"edgar.json", "earnings.json", "releases/2026-02-20.txt", "sentiment.json"}
    assert (out / "edgar.json").read_text() == (card / "edgar.json").read_text()
    assert (out / "releases" / "2026-02-20.txt").is_file()


def test_a_seeded_deep_pack_does_not_ask_the_sec_or_earnings_again(monkeypatch, tmp_path) -> None:
    card = card_pack(tmp_path)
    calls = []
    monkeypatch.setattr(pack, "_run", make_runner(calls=calls))
    out = tmp_path / "deep"
    built = pack.build("GROW", out, level="deep", seed=card)
    scripts = [c[0] for c in calls]
    assert "edgar.py" not in scripts and "earnings.py" not in scripts
    assert built["files"]["edgar.json"]["seeded"] is True and built["files"]["earnings.json"]["seeded"] is True
    assert built["missing"] == []  # the reused files are present, not missing


def test_a_card_without_edgar_still_fetches_it(monkeypatch, tmp_path) -> None:
    card = card_pack(tmp_path, with_edgar=False)
    calls = []
    monkeypatch.setattr(pack, "_run", make_runner(calls=calls))
    built = pack.build("GROW", tmp_path / "deep", level="deep", seed=card)
    assert "edgar.py" in [c[0] for c in calls]
    assert "seeded" not in built["files"]["edgar.json"]


def test_deep_prep_copies_the_scored_card_into_the_baseline(tmp_path) -> None:
    from scripts_util import load_script

    deep_prep = load_script("valuation/scripts/deep_prep.py")
    card = card_pack(tmp_path)
    (card.parent / "GROW.json").write_text('{"ticker": "GROW", "scores": {"value": 4}}')
    (card.parent / "GROW.md").write_text("the reader's notes")
    case = tmp_path / "deep-GROW"
    case.mkdir()
    (case / "baseline").mkdir()
    (case / "baseline" / "INDEX.md").write_text("# index\n")
    assert deep_prep._copy_card(card, case / "baseline", case / "baseline" / "INDEX.md") is True
    assert (case / "baseline" / "card.json").read_text() == '{"ticker": "GROW", "scores": {"value": 4}}'
    assert "the reader's notes" in (case / "baseline" / "card.md").read_text()
    index = (case / "baseline" / "INDEX.md").read_text()
    assert "Seeded from the card" in index and "not a valuation figure" in index


def test_no_card_seed_copies_nothing(tmp_path) -> None:
    from scripts_util import load_script

    deep_prep = load_script("valuation/scripts/deep_prep.py")
    assert deep_prep._copy_card(None, tmp_path, tmp_path / "INDEX.md") is False


def test_a_seeded_sentiment_is_not_refetched_or_lost_when_yahoo_fails(monkeypatch, tmp_path) -> None:
    card = card_pack(tmp_path)
    calls = []

    def runner(script, args, stdin=None, timeout=None):
        calls.append(script)
        if script == "sentiment.py":
            return 5, {"error": "Yahoo is down"}, ""
        return make_runner()(script, args, stdin=stdin, timeout=timeout)

    monkeypatch.setattr(pack, "_run", runner)
    built = pack.build("GROW", tmp_path / "deep", level="deep", seed=card)
    assert "sentiment.py" not in calls
    assert built["files"]["sentiment.json"]["seeded"] is True
    assert (tmp_path / "deep" / "sentiment.json").read_text() == (card / "sentiment.json").read_text()


def test_a_filing_index_only_edgar_is_not_seeded(monkeypatch, tmp_path) -> None:
    card = card_pack(tmp_path)
    (card / "edgar.json").write_text('{"symbol": "GROW", "filings": [{"form": "10-K"}], "annual": []}')
    calls = []
    monkeypatch.setattr(pack, "_run", make_runner(calls=calls))
    built = pack.build("GROW", tmp_path / "deep", level="deep", seed=card)
    assert "edgar.py" in [c[0] for c in calls] and "seeded" not in built["files"]["edgar.json"]
