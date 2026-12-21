"""Kind-of-card edges and raw-quote ticks shared by every page (page.py)."""
from __future__ import annotations

import json

from second_opinion import page, summary_card

from page_dom import requires_chrome
from scripts_util import load_script
from test_page_live import STREAM, BUILT, T, _run

BODY = (
    '<section class="card" id="a" data-edge="analysis"><h2>Reading</h2><p>text</p></section>'
    '<section class="card" id="n" data-edge="news"><h2>News</h2></section>'
    '<section class="card" id="p"><h2>Plain</h2></section>'
    '<section class="card" id="q" data-live-card><h2>Price</h2><span id="px" data-live="AAPL" data-field="price"></span></section>'
)
SCRIPT = "PAGE.add({draw() { document.getElementById('px').textContent = FA.money(FA.livePrice('AAPL', 100)); }});"
CLASSES = "Object.fromEntries(['a','n','p','q'].map(i => [i, [...document.getElementById(i).classList].filter(c => c !== 'card').sort()]))"


def _frag() -> str:
    return page.render("Edges", {}, BODY, SCRIPT)


def _live_doc() -> str:
    return page.live_document(_frag(), stream_url=STREAM, built_at=BUILT, holdings_as_of=None)


def _event(quotes: dict, phase: str = "session") -> dict:
    return {"t": T, "phase": phase, "frozen": False, "source": "delayed", "quotes": quotes, "derived": {"quotes": quotes}}


def test_summary_card_is_analysis() -> None:
    html = summary_card.card_html({"headline": "Nothing stands out today", "stands_out": "Prices held.", "look_into": "Rates."})
    assert 'data-edge="analysis"' in html


@requires_chrome
def test_render_marks_analysis_and_news_edges(tmp_path) -> None:
    doc = page.standalone(_frag())
    r = _run(doc, tmp_path, f"return {CLASSES};")
    assert r == {"a": ["edge-analysis"], "n": ["edge-news"], "p": [], "q": []}


@requires_chrome
def test_live_pass_leaves_edged_cards(tmp_path) -> None:
    probe = f"LIVE.apply({json.dumps(_event({'AAPL': {'price': 101, 'as_of': T}}))}); return {CLASSES};"
    r = _run(_live_doc(), tmp_path, probe)
    assert r["a"] == ["edge-analysis"] and r["n"] == ["edge-news"]
    assert r["p"] == ["is-fixed"] and r["q"] == ["is-live"]


@requires_chrome
def test_live_price_falls_back_without_quotes(tmp_path) -> None:
    r = _run(page.standalone(_frag()), tmp_path, "return document.getElementById('px').textContent;")
    assert r == "$100.00"


@requires_chrome
def test_live_price_ignores_unusable_quote(tmp_path) -> None:
    probe = ("const out = [];"
             f"LIVE.apply({json.dumps(_event({'AAPL': {'price': None}}))}); out.push(document.getElementById('px').textContent);"
             f"LIVE.apply({json.dumps(_event({'AAPL': {'price': 0}}))}); out.push(document.getElementById('px').textContent);"
             "await new Promise(r => setTimeout(r, 600)); return out;")
    assert _run(_live_doc(), tmp_path, probe) == ["$100.00", "$100.00"]


@requires_chrome
def test_live_event_quotes_redraw(tmp_path) -> None:
    probe = (f"LIVE.apply({json.dumps(_event({'AAPL': {'price': 101, 'as_of': T}}))});"
             "await new Promise(r => setTimeout(r, 600)); return document.getElementById('px').textContent;")
    assert _run(_live_doc(), tmp_path, probe) == "$101.00"


@requires_chrome
def test_chat_only_page_hides_the_bar_and_keeps_its_layout(tmp_path) -> None:
    doc = page.live_document(_frag(), stream_url=STREAM, built_at=BUILT, holdings_as_of=None,
                             arrange=False, rerun="the skill that built it")
    ev = {"t": T, "phase": "session", "static": True, "frozen": False, "quotes": {}, "derived": {}}
    probe = (f"LIVE.apply({json.dumps(ev)});"
             "return {bar: document.getElementById('live-status').hidden, arranged: !!document.querySelector('.arranged'),"
             f" order: [...document.querySelectorAll('.card')].map(c => c.id), cls: {CLASSES}}};")
    r = _run(doc, tmp_path, probe)
    assert r["bar"] is True and r["arranged"] is False and r["order"] == ["a", "n", "p", "q"]
    assert r["cls"]["p"] == [] and r["cls"]["q"] == []


@requires_chrome
def test_generic_frozen_banner_names_the_skill(tmp_path) -> None:
    doc = page.live_document(_frag(), stream_url=STREAM, built_at=BUILT, holdings_as_of=None,
                             arrange=False, rerun="the skill that built it")
    probe = (f"LIVE.apply({json.dumps({'t': T, 'phase': 'off', 'frozen': True, 'quotes': {}, 'derived': {}})});"
             "return document.querySelector('#live-status [data-k=banner]').textContent;")
    assert _run(doc, tmp_path, probe) == "Built Dec 14. Run the skill that built it to go live again."


# write-up cards: Claude's own reading carries the blue edge on every page ----------------------------
def _body(rel: str) -> str:
    return load_script(rel).BODY


def test_review_and_case_write_ups_are_analysis() -> None:
    assert 'id="found-card" data-edge="analysis"' in _body("portfolio-analysis/scripts/render_review.py")
    assert 'id="ev-card" data-edge="analysis"' in _body("real-estate/scripts/render_case.py")


@requires_chrome
def test_deep_valuation_research_cards_are_analysis(tmp_path) -> None:
    from test_live_renderers import _deep
    probe = ("return [...document.querySelectorAll('.card.edge-analysis h2')].map(h => h.textContent.trim());")
    titles = _run(page.standalone(_deep()), tmp_path, probe)
    assert "Belief ledger" in " ".join(titles)
