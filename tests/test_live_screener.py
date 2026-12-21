"""Stock-screener pages on the live app: the deep picks' price and gap to central value, and the screen's price
column, follow the tick; every other figure stays as built. Claude's write-ups carry the blue analysis edge."""
from __future__ import annotations

import json

from second_opinion import page

from page_dom import requires_chrome
from scripts_util import PLUGIN_ROOT, load_script, run_json
from test_live_renderers import IDEMPOTENT, LIVE_PRICE, _run, _tick
from test_scripts_stock_screener import _fake_frames, _run as _screen_run

PICK = "stock-screener/scripts/render_pick.py"
SCREEN = "stock-screener/scripts/render.py"
PICK_SAMPLE = PLUGIN_ROOT / "docs/samples/stock-picker.json"
GAP = "[...document.querySelectorAll('[data-live][data-field=gap]')].map(n => n.textContent)"


def _pick_data() -> dict:
    return json.loads(PICK_SAMPLE.read_text(encoding="utf-8"))


def _screen_data() -> dict:
    data = _fake_frames()
    return _screen_run(lambda concept, period, unit="USD", taxonomy="us-gaap": data.get((concept, period), []))


def _pick() -> str:
    return load_script(PICK).build(_pick_data())[1]


def _screen() -> str:
    return load_script(SCREEN).build(_screen_data())[1]


@requires_chrome
def test_pick_price_and_gap_follow_the_tick(tmp_path) -> None:
    read = ("({price: " + LIVE_PRICE + ", gap: " + GAP + ","
            " live: !!document.querySelector('#picks-card[data-live-card]'), fixed: !!document.querySelector('#near-card[data-static]'),"
            " head: document.querySelector('#picks .pickc .r').textContent})")
    r = _tick(_pick(), tmp_path, "SAFE", 55.0, read)
    assert r["before"]["price"] == ["$50.00", "$50.00"] and r["after"]["price"] == ["$55.00", "$50.00"]
    assert r["before"]["gap"] == ["+24.0%", "+40.0%"] and r["after"]["gap"] == ["+12.7%", "+40.0%"]
    assert r["after"]["live"] and r["after"]["fixed"]
    assert "a year from $50.00" in r["after"]["head"]   # the return was worked out at the build price, and says so


@requires_chrome
def test_pick_static_page_draws_the_build_price(tmp_path) -> None:
    r = _run(page.standalone(_pick()), tmp_path, f"return {{price: {LIVE_PRICE}, gap: {GAP}, head: document.querySelector('#picks .pickc .r').textContent}};")
    assert r["price"] == ["$50.00", "$50.00"] and r["gap"] == ["+24.0%", "+40.0%"]
    assert "Central value $62.00 vs price $50.00 · +11.0% a year ·" in r["head"] and "from $50.00" not in r["head"]


@requires_chrome
def test_pick_write_ups_carry_the_analysis_edge(tmp_path) -> None:
    probe = ("return {cards: [...document.querySelectorAll('section.card[data-edge=analysis]')].map(n => n.id),"
             " theses: document.querySelectorAll('#picks .pickc [data-edge=analysis].edge-analysis').length};")
    r = _run(page.standalone(_pick()), tmp_path, probe)
    assert {"ind-card", "cand-card", "theme-card"} <= set(r["cards"]) and "picks-card" not in r["cards"]
    assert r["theses"] == 2


@requires_chrome
def test_screen_price_column_follows_the_tick(tmp_path) -> None:
    read = ("({price: " + LIVE_PRICE + ", live: !!document.querySelector('#surv-card[data-live-card]'),"
            " gap: [...document.querySelectorAll('#surv tbody tr')].map(r => r.children[[...document.querySelectorAll('#surv th')].findIndex(t => t.textContent === 'Gap')].textContent)})")
    r = _tick(_screen(), tmp_path, "GROW", 33.0, read)
    assert r["before"]["price"] == ["$30.00"] and r["after"]["price"] == ["$33.00"]
    assert r["after"]["live"] and r["before"]["gap"] == r["after"]["gap"] == ["24%"]   # growth gap is not a price gap: it stays as screened


@requires_chrome
def test_screen_static_page_draws_the_build_price(tmp_path) -> None:
    assert _run(page.standalone(_screen()), tmp_path, f"return {LIVE_PRICE};") == ["$30.00"]


@requires_chrome
def test_screener_pages_redraw_idempotently(tmp_path) -> None:
    for frag in (_pick(), _screen()):
        r = _run(page.standalone(frag), tmp_path, IDEMPOTENT)
        assert r["same"] and r["parts"] >= 1


def test_cli_results_name_the_symbols_to_tick(tmp_path, capsys) -> None:
    rc, out = run_json(load_script(PICK), ["--in", str(PICK_SAMPLE), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 0 and out["live"] == "SAFE,ABOVE"
    src = tmp_path / "screen.json"
    src.write_text(json.dumps(_screen_data()))
    rc, out = run_json(load_script(SCREEN), ["--in", str(src), "--out", str(tmp_path / "s.html")], capsys)
    assert rc == 0 and out["live"] == "GROW"
    empty = {**_screen_data(), "survivors": []}
    src.write_text(json.dumps(empty))
    rc, out = run_json(load_script(SCREEN), ["--in", str(src), "--out", str(tmp_path / "s.html")], capsys)
    assert rc == 0 and out["live"] == ""
