"""Price-led pages on the live app: their price cells follow the tick, their other figures stay as built.

Each page is rendered from its sample, wrapped by ``page.live_document`` as the server does for a generic page,
and fed one session event with a new price for its symbol through ``LIVE.apply``.
"""
from __future__ import annotations

import json

from second_opinion import page

from page_dom import requires_chrome
from scripts_util import PLUGIN_ROOT, load_script
from test_page_live import STREAM, BUILT, T, _run

SAMPLES = PLUGIN_ROOT / "docs/samples"
WAIT = "await new Promise(r => setTimeout(r, 700));"


def _sample(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def _doc(fragment: str) -> str:
    return page.live_document(fragment, stream_url=STREAM, built_at=BUILT, holdings_as_of=None,
                              arrange=False, rerun="the skill that built it")


def _event(sym: str, price: float) -> dict:
    q = {sym: {"price": price, "previous_close": price, "source": "yahoo", "realtime": False, "as_of": T}}
    return {"t": T, "phase": "session", "frozen": False, "source": "delayed", "quotes": q, "derived": {"quotes": q}}


def _tick(fragment: str, tmp_path, sym: str, price: float, read: str) -> dict:
    """``read`` is a JS expression evaluated before and after the tick; both values come back."""
    probe = (f"const before = {read}; LIVE.apply({json.dumps(_event(sym, price))}); {WAIT}"
             f"return {{before, after: {read}}};")
    return _run(_doc(fragment), tmp_path, probe)


IDEMPOTENT = ("PAGE.draw(); const a = document.body.innerHTML; PAGE.draw(); const b = document.body.innerHTML;"
              "return {same: a === b, parts: PAGE.parts.length};")


def _valuation() -> str:
    return load_script("valuation/scripts/render.py").build(_sample("valuation.json"))[1]


def _deep() -> str:
    return load_script("valuation/scripts/render_deep.py").build(_sample("valuation-deep.json"))[1]


LIVE_PRICE = "[...document.querySelectorAll('[data-live][data-field=price]')].map(n => n.textContent)"


@requires_chrome
def test_valuation_price_and_gaps_follow_the_tick(tmp_path) -> None:
    read = ("({price: " + LIVE_PRICE + ", mos: document.getElementById('mos').textContent,"
            " live: !!document.querySelector('#mos-card[data-live-card]'), fixed: !!document.querySelector('#dcf-card[data-static]'),"
            " ret: [...document.querySelectorAll('#tiles .tile')].map(t => t.textContent).find(t => t.startsWith('Return')) || ''})")
    r = _tick(_valuation(), tmp_path, "COST", 1000.0, read)
    assert r["before"]["price"] == ["$915.00"] and r["after"]["price"] == ["$1,000.00"]
    assert "price $915.00" in r["before"]["mos"] and "price $1,000.00" in r["after"]["mos"]
    assert r["after"]["live"] and r["after"]["fixed"]
    assert "today" not in r["after"]["ret"]   # the return was worked out at the build price, and says so


@requires_chrome
def test_valuation_static_page_draws_the_build_price(tmp_path) -> None:
    r = _run(page.standalone(_valuation()), tmp_path, f"return {LIVE_PRICE};")
    assert r == ["$915.00"]


@requires_chrome
def test_deep_valuation_price_upside_and_strip_follow_the_tick(tmp_path) -> None:
    data = _sample("valuation-deep.json")
    sym, built = data["symbol"], data["price"]
    new = round(built * 1.25, 2)
    read = ("({price: " + LIVE_PRICE + ", strip: document.getElementById('strip').textContent,"
            " upside: [...document.querySelectorAll('#sc tbody tr')].map(r => r.children[2].textContent),"
            " live: ['sc-card', 'strip-card'].every(i => document.getElementById(i).hasAttribute('data-live-card'))})")
    r = _tick(_deep(), tmp_path, sym, new, read)
    assert r["before"]["price"] == [f"${built:,.2f}"] and r["after"]["price"] == [f"${new:,.2f}"]
    assert f"price ${new:,.2f}" in r["after"]["strip"]
    assert r["before"]["upside"] != r["after"]["upside"] and r["after"]["live"]


@requires_chrome
def test_valuation_pages_redraw_idempotently(tmp_path) -> None:
    for frag in (_valuation(), _deep()):
        r = _run(page.standalone(frag), tmp_path, IDEMPOTENT)
        assert r["same"] and r["parts"] >= 1
