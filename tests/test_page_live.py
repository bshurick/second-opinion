"""The live layer: repeatable draw in the Market and Brief renderers, live cells, and LIVE_JS."""
from __future__ import annotations

import copy
import html as html_mod
import json
import re
import subprocess

from second_opinion import page
from second_opinion.live import derive

from page_dom import chrome_cmd, requires_chrome
from scripts_util import PLUGIN_ROOT, load_script

SAMPLES = PLUGIN_ROOT / "docs/samples"
STREAM = "http://127.0.0.1:9/never"   # nothing listens: the source fails, LIVE.apply feeds the events
BUILT = "2026-12-14T12:00:00-05:00"
T = "2026-12-15T15:00:00+00:00"       # 10:00 in New York


def _sample(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def _market(summary: bool = False) -> str:
    return load_script("market-analysis/scripts/render.py").build(
        _sample("market-flows.json"), _sample("market-indices.json"), _sample("market-summary.json") if summary else None)


def _brief(summary: bool = False, history: bool = False) -> str:
    return load_script("portfolio-analysis/scripts/render_brief.py").build(
        _sample("portfolio-brief.json"), _sample("portfolio-brief-summary.json") if summary else None,
        _sample("portfolio-brief-history.json") if history else None)


def _live(fragment: str, holdings_as_of: str | None = None, chat_url: str | None = None) -> str:
    return page.live_document(fragment, stream_url=STREAM, built_at=BUILT, holdings_as_of=holdings_as_of, chat_url=chat_url)


def _run(doc: str, tmp_path, probe: str, pre: str = "", budget: int = 6000):
    """Open ``doc`` in headless Chrome; ``pre`` runs before the page scripts, ``probe`` (an async
    function body) after load; its JSON result comes back."""
    doc = doc.replace("<body>\n", f"<body>\n<script>{pre}</script>\n", 1)
    runner = ('<script>window.addEventListener("load",()=>setTimeout(async()=>{let r;try{r=await (async()=>{' + probe +
              '})();}catch(e){r={error:String(e&&e.stack||e)};}const s=document.createElement("pre");s.id="probe";'
              's.textContent=JSON.stringify(r);document.body.appendChild(s);},100));</script>')
    i = doc.rindex("</body>")
    p = tmp_path / "live.html"
    p.write_text(doc[:i] + runner + doc[i:], encoding="utf-8")
    out = subprocess.run([*chrome_cmd(tmp_path, budget_ms=budget), "--window-size=1280,2000", "--dump-dom", p.as_uri()],
                         capture_output=True, text=True, timeout=120)
    m = re.search(r'<pre id="probe">(.*?)</pre>', out.stdout, re.S)
    assert m, out.stderr[-800:]
    r = json.loads(html_mod.unescape(m.group(1)))
    assert not (isinstance(r, dict) and "error" in r), r
    return r


def _spx_event(**over) -> dict:
    """A session event raising the S&P 500 one percent, its derived block from derive.market_derived."""
    ind = _sample("market-indices.json")
    spx = next(r for r in ind["indices"] if r["symbol"] == "^GSPC")
    prev = spx["last"] / (1 + spx["day_change_pct"] / 100)
    q = {"price": round(spx["last"] * 1.01, 2), "previous_close": prev, "change_pct": None, "source": "etrade", "realtime": True, "as_of": T}
    q.update(over)
    quotes = {"^GSPC": q}
    ev = {"t": T, "phase": "session", "frozen": False, "source": "live", "quotes": quotes,
          "derived": derive.market_derived(ind, derive.market_base(ind), quotes)}
    return ev


def _aapl_event() -> dict:
    """A Brief event raising AAPL's price; the derived block is the sample's own with AAPL and the total moved."""
    snap = _sample("portfolio-brief.json")
    d = {k: copy.deepcopy(snap[k]) for k in derive.BRIEF_KEYS if k in snap}
    a = next(p for p in d["positions"] if p["symbol"] == "AAPL")
    a["price"] = round(a["price"] + 5, 2)
    a["market_value"] = round(a["units"] * a["price"], 2)
    d["totals"]["total_value"] = round(d["totals"]["total_value"] + a["units"] * 5, 2)
    return {"t": T, "phase": "session", "frozen": False, "source": "live",
            "quotes": {"AAPL": {"price": a["price"], "previous_close": a["price"] - 6, "change_pct": None, "source": "etrade", "realtime": True, "as_of": T}},
            "derived": d}


SPX_LAST = "document.querySelector('#indices [data-live=\"^GSPC\"][data-field=last]')"
WAIT = "await new Promise(r => setTimeout(r, 600));"


def test_static_render_has_no_live_script() -> None:
    for html in (_market(), _brief(), _market(True), _brief(True)):
        assert "EventSource" not in html and "LIVE_CONFIG" not in html
        assert html.rstrip().endswith("PAGE.bind(); PAGE.draw();</script>")


def test_live_document_is_the_standalone_page_plus_the_live_layer() -> None:
    frag = _brief()
    doc = page.live_document(frag, stream_url="/tok/stream/brief", built_at=BUILT, holdings_as_of="2026-12-14T14:40:00+00:00")
    base = page.standalone(frag)
    head = base[:base.rindex("</body>")].replace('<html lang="en">', '<html lang="en" data-live>', 1)
    assert doc.startswith(head) and doc.rstrip().endswith("</body>\n</html>")
    assert "data-live>" not in base   # the flag the brief's read-time line keys on is the live layer's alone
    assert "EventSource" in doc and 'id="live-status"' in doc and '"/tok/stream/brief"' in doc
    # a hostile config string cannot close the script
    doc = page.live_document(frag, stream_url="/x</script><b>", built_at=BUILT, holdings_as_of=None)
    assert "/x</script><b>" not in doc


@requires_chrome
def test_draw_is_idempotent(tmp_path) -> None:
    # counts document click handlers, and listeners on the elements the page had before the redraws
    pre = ("window.__n={doc:0,m:new WeakMap()};const ael=EventTarget.prototype.addEventListener;"
           "EventTarget.prototype.addEventListener=function(t,f,o){if(this===document&&t==='click')__n.doc++;"
           "__n.m.set(this,(__n.m.get(this)||0)+1);return ael.call(this,t,f,o);};")
    # the first load drew before layout settled (a chart takes its card's width), so compare two redraws
    probe = ("const els=[...document.querySelectorAll('*')],count=()=>[__n.doc,els.reduce((a,e)=>a+(__n.m.get(e)||0),0)].join('/');"
             "const n1=count();PAGE.draw();const a=document.body.innerHTML,n2=count();"
             "PAGE.draw();const b=document.body.innerHTML,n3=count();"
             "return {same:a===b,counts:[n1,n2,n3],len:a.length,parts:PAGE.parts.length};")
    for frag in (_market(True), _brief(True), _brief(True, history=True)):
        r = _run(page.standalone(frag), tmp_path, probe, pre)
        assert r["parts"] >= 2 and r["len"] > 1000
        assert r["same"], "a second draw changed the page"
        assert r["counts"][0] == r["counts"][1] == r["counts"][2], r["counts"]


@requires_chrome
def test_draw_keeps_sort_filter_and_range_choices(tmp_path) -> None:
    probe = ("document.querySelector('#holdings th[data-key=symbol]').click();"
             "const s=document.getElementById('acct');s.value=s.options[1].value;s.dispatchEvent(new Event('change'));"
             "const before=[...document.querySelectorAll('#holdings tbody tr')].map(t=>t.textContent);PAGE.draw();"
             "const after=[...document.querySelectorAll('#holdings tbody tr')].map(t=>t.textContent);"
             "return {before,after,sort:document.querySelector('#holdings th[data-key=symbol]').getAttribute('aria-sort')};")
    r = _run(page.standalone(_brief()), tmp_path, probe)
    assert r["before"] == r["after"] and r["sort"] != "none"
    probe = ("const chip=[...document.querySelectorAll('#trend-chart .controls button')].find(b=>b.textContent==='1 month');chip.click();"
             "PAGE.draw();return [...document.querySelectorAll('#trend-chart .controls button')].filter(b=>b.getAttribute('aria-pressed')==='true').map(b=>b.textContent);")
    assert _run(page.standalone(_market()), tmp_path, probe) == ["1 month"]


@requires_chrome
def test_live_markers_cover_tiles_and_positions(tmp_path) -> None:
    probe = ("const tiles=[...document.querySelectorAll('#indices .mt')];"
             "return {tiles:tiles.length,marked:tiles.filter(t=>t.querySelector('[data-live][data-field=last]')&&t.querySelector('[data-field=day]')&&t.querySelector('[data-field=week]')).length,"
             "syms:tiles.map(t=>t.querySelector('[data-live]').dataset.live),spx:!!document.querySelector('#tiles [data-live=\"^GSPC\"][data-field=last]')};")
    r = _run(page.standalone(_market()), tmp_path, probe)
    assert r["tiles"] >= 14 and r["marked"] == r["tiles"] and r["spx"]
    assert {"^GSPC", "^TNX", "GC=F", "BTC-USD"} <= set(r["syms"])
    probe = ("const rows=[...document.querySelectorAll('#holdings tbody tr')];"
             "return {rows:rows.length,marked:rows.filter(t=>['price','value','day'].every(f=>t.querySelector(`[data-live][data-field=${f}]`))).length,"
             "total:!!document.querySelector('#tiles [data-live][data-field=total]'),day:!!document.querySelector('#tiles [data-live][data-field=day_change]'),"
             "accts:document.querySelectorAll('#accounts [data-live][data-field=total]').length,acctRows:document.querySelectorAll('#accounts .acct-row').length};")
    r = _run(page.standalone(_brief()), tmp_path, probe)
    assert r["rows"] == 9 and r["marked"] == 9 and r["total"] and r["day"]
    assert r["accts"] == r["acctRows"] >= 1


@requires_chrome
def test_live_event_updates_and_flashes(tmp_path) -> None:
    ev = _spx_event()
    want = f"{ev['quotes']['^GSPC']['price']:,.2f}"
    probe = (f"const n0={SPX_LAST}.textContent;LIVE.apply({json.dumps(ev)});const c={SPX_LAST};const up=c.classList.contains('tick-up');"
             f"{WAIT}const c2={SPX_LAST};"
             "return {n0,up,text:c2.textContent,tile:document.querySelector('#tiles [data-live=\"^GSPC\"]').textContent,"
             "status:document.querySelector('#live-status [data-k=msg]').textContent};")
    r = _run(_live(_market(True)), tmp_path, probe)
    assert r["n0"] != want and r["up"] and r["text"] == want and r["tile"] == want
    ev = _aapl_event()
    a = next(p for p in ev["derived"]["positions"] if p["symbol"] == "AAPL")
    probe = (f"LIVE.apply({json.dumps(ev)});const up=document.querySelector('#holdings [data-live=AAPL][data-field=price]').classList.contains('tick-up');{WAIT}"
             "return {up,price:document.querySelector('#holdings [data-live=AAPL][data-field=price]').textContent,"
             "total:document.querySelector('#tiles [data-field=total]').textContent,"
             "status:document.querySelector('#live-status').textContent,stamp:(document.querySelector('#summary-card .live-stamp')||{}).textContent};")
    r = _run(_live(_brief(True), holdings_as_of="2026-12-14T14:40:00+00:00"), tmp_path, probe)
    assert r["up"] and r["price"] == f"${a['price']:,.2f}"
    assert r["total"] == f"${ev['derived']['totals']['total_value']:,.2f}"
    assert re.search(r"^Live ?Prices updated \d{1,2}:\d{2}:\d{2} (AM|PM) \(E\*Trade real-time \+ Yahoo, 1–15 min behind\)", r["status"]), r["status"]
    assert re.search(r"Accounts read Dec 14 \d{1,2}:\d{2} (AM|PM)", r["status"]), r["status"]
    assert re.fullmatch(r"Analysis written \d{1,2}:\d{2} (AM|PM); its figures don't update while prices do", r["stamp"] or ""), r["stamp"]


@requires_chrome
def test_open_modal_survives_tick(tmp_path) -> None:
    ev = _spx_event()
    want = f"{ev['quotes']['^GSPC']['price']:,.2f}"
    probe = ("document.querySelector('#indices button[data-sym=\"^GSPC\"]').click();"
             "const chip=[...document.querySelectorAll('.overlay .controls button')].find(b=>b.textContent==='1 month');chip.click();"
             f"const n0={SPX_LAST}.textContent;LIVE.apply({json.dumps(ev)});{WAIT}"
             "const open=!!document.querySelector('.overlay'),pressed=chip.isConnected&&chip.getAttribute('aria-pressed'),"
             f"during={SPX_LAST}.textContent;document.querySelector('.overlay .x').click();{WAIT}"
             f"return {{open,pressed,n0,during,after:{SPX_LAST}.textContent,closed:!document.querySelector('.overlay')}};")
    r = _run(_live(_market()), tmp_path, probe)
    assert r["open"] and r["pressed"] == "true"
    assert r["during"] == r["n0"], "the tick redrew under the open chart"
    assert r["closed"] and r["after"] == want, "closing the chart did not apply the held tick"
    ev = _aapl_event()
    a = next(p for p in ev["derived"]["positions"] if p["symbol"] == "AAPL")
    cell = "document.querySelector('#holdings [data-live=AAPL][data-field=price]')"
    probe = (f"{cell}.closest('tr').click();const box=document.querySelector('.overlay .modal');LIVE.apply({json.dumps(ev)});{WAIT}"
             f"const open=box.isConnected,during={cell}.textContent;box.querySelector('.x').click();{WAIT}return {{open,during,after:{cell}.textContent}};")
    r = _run(_live(_brief()), tmp_path, probe)
    assert r["open"] and r["during"] != r["after"] and r["after"] == f"${a['price']:,.2f}"


@requires_chrome
def test_source_time_and_stale_marks(tmp_path) -> None:
    """The status bar names the source and the update time; a price's source and time are its hover text, never
    text beside it, so nothing shifts when quotes land."""
    delayed = _spx_event(realtime=False, source="yahoo")
    delayed["source"] = "delayed"
    mixed = _spx_event(realtime=False, source="yahoo")
    mixed["quotes"]["^DJI"] = {**mixed["quotes"]["^GSPC"], "source": "etrade", "realtime": True}
    # stale is a quote whose time stopped advancing for 3 minutes, not an old one: Yahoo serves VIX and yields 15 min late
    late = "2026-12-15T14:45:00+00:00"
    fresh = {**_spx_event(as_of=late), "t": T}
    stuck = {**_spx_event(as_of=late), "t": "2026-12-15T15:03:30+00:00"}    # same bar 210 s later
    moving = {**_spx_event(as_of="2026-12-15T14:49:00+00:00"), "t": "2026-12-15T15:03:45+00:00"}   # 15 min late, advancing
    closed = {**stuck, "t": "2026-12-15T15:10:00+00:00", "phase": "closed"}   # after the close nothing dims
    dji = "document.querySelector('[data-live=\"^DJI\"][data-field=last]')"
    probe = (f"LIVE.apply({json.dumps(delayed)});"
             "const d={msg:document.querySelector('#live-status [data-k=msg]').textContent,"
             "upd:document.querySelector('#live-status [data-k=upd]').textContent,"
             "tagged:document.querySelectorAll('.delayed').length,"
             f"text:{SPX_LAST}.textContent,title:{SPX_LAST}.title}};"
             f"LIVE.apply({json.dumps(mixed)});const m={{spx:{SPX_LAST}.title,dji:{dji}.title}};"
             f"LIVE.apply({json.dumps(fresh)});const f={SPX_LAST}.classList.contains('stale');"
             f"LIVE.apply({json.dumps(stuck)});const s={SPX_LAST}.classList.contains('stale');"
             f"LIVE.apply({json.dumps(moving)});const mv={SPX_LAST}.classList.contains('stale');"
             f"LIVE.apply({json.dumps(closed)});const c={SPX_LAST}.classList.contains('stale');"
             "return {d,m,fresh:f,stale:s,moving:mv,closed:c,updClosed:document.querySelector('#live-status [data-k=upd]').hidden};")
    r = _run(_live(_market()), tmp_path, probe)
    d = r["d"]
    assert d["msg"] == "Delayed"
    assert re.fullmatch(r"Prices updated \d{1,2}:\d{2}:\d{2} (AM|PM) \(Yahoo, 1–15 min behind\)", d["upd"]), d["upd"]
    assert d["tagged"] == 0 and "delayed" not in d["text"]
    assert re.fullmatch(r"Yahoo, delayed · \d{1,2}:\d{2} (AM|PM)", d["title"]), d["title"]
    assert r["m"]["spx"].startswith("Yahoo, delayed · ") and r["m"]["dji"].startswith("E*Trade real-time · ")
    assert not r["fresh"] and r["stale"] and not r["moving"] and not r["closed"]
    assert r["updClosed"]


@requires_chrome
def test_fixed_cards_say_they_are_not_live_during_the_session(tmp_path) -> None:
    """A card whose figures were read at build time carries a chip while prices are live, and loses it after the close."""
    chips = ("[...document.querySelectorAll('.static-chip')].filter(c => !c.hidden)"
             ".map(c => c.closest('[data-static]').id + '|' + c.textContent)")
    probe = (f"LIVE.apply({json.dumps(_aapl_event())});const on={chips};"
             f"LIVE.apply({json.dumps({**_aapl_event(), 'phase': 'off'})});const off={chips};"
             "return {on,off,asof:document.getElementById('asof').textContent,live:document.querySelectorAll('#tiles .static-chip, #accounts-card .static-chip, #holdings-card .static-chip').length};")
    r = _run(_live(_brief()), tmp_path, probe)
    on = dict(x.split("|", 1) for x in r["on"])
    assert re.fullmatch(r"News as of \d{1,2}:\d{2} (AM|PM)", on.get("movers-card", "")), on
    assert re.fullmatch(r"Not live · read \d{1,2}:\d{2} (AM|PM)", on.get("flags-section", "")), on
    assert r["off"] == [] and r["live"] == 0
    assert r["asof"].startswith("Read at ") and "real-time" not in r["asof"]
    live = "[...document.querySelectorAll('.live-chip')].filter(c => !c.hidden).map(c => c.closest('[data-live-card]').id + '|' + c.textContent)"
    edge = "[...document.querySelectorAll('.card.is-live')].map(n => n.id).sort()"
    tiles = "[...document.querySelectorAll('#tiles > .tile')].map(t => t.classList.contains('is-live') ? 'live' : t.classList.contains('is-fixed') ? 'fixed' : '')"
    bare = "document.querySelectorAll('.card:not(.summary-card):not(.is-live):not(.is-fixed):not(.is-news):not(.edge-news)').length"
    news = "[...document.querySelectorAll('.is-news, .edge-news')].map(n => n.id)"
    first = "document.querySelector('#movers-card h2').querySelector('.live-chip, .static-chip').className"
    probe = (f"LIVE.apply({json.dumps(_aapl_event())});const on={live},edgeOn={edge},first={first},tilesOn={tiles},bare={bare},news={news},tip=document.querySelector('.live-chip').title;"
             f"LIVE.apply({json.dumps({**_aapl_event(), 'phase': 'off'})});"
             f"return {{on,edgeOn,first,tilesOn,bare,news,tip,off:{live},edgeOff:{edge},tilesOff:{tiles}}};")
    r = _run(_live(_brief()), tmp_path, probe)
    ids = ["accounts-card", "alloc-card", "holdings-card", "movers-card", "sector-card"]
    assert sorted(r["on"]) == [f"{i}|Live" for i in ids] and r["edgeOn"] == ids
    assert r["first"].startswith("live-chip")   # Live leads; movers' "News as of" follows
    assert r["tip"].startswith("Prices refresh every 15 seconds. E*Trade quotes are real-time")
    # every card and top tile has an edge in the session: green when it moves, grey when fixed; none after the close
    assert r["bare"] == 0 and r["news"] == ["headlines-card"]   # headlines take amber
    assert r["tilesOn"] == ["live", "fixed", "live", "live"]   # total, cash, day change, unrealized
    assert r["off"] == [] and r["edgeOff"] == [] and set(r["tilesOff"]) == {""}


@requires_chrome
def test_session_event_without_quotes_says_no_fresh_quotes(tmp_path) -> None:
    ev = {"t": T, "phase": "session", "frozen": False, "source": "delayed", "quotes": {}, "derived": {}}
    probe = f"LIVE.apply({json.dumps(ev)});return document.querySelector('#live-status [data-k=msg]').textContent;"
    assert _run(_live(_market()), tmp_path, probe) == "Delayed · no fresh quotes"


@requires_chrome
def test_reload_event_reloads_the_page(tmp_path) -> None:
    pre = "if (!sessionStorage.getItem('loads')) sessionStorage.setItem('loads', '0'); sessionStorage.setItem('loads', String(+sessionStorage.getItem('loads') + 1));"
    probe = ("if (sessionStorage.getItem('loads') === '1') { LIVE.apply({reload: true}); await new Promise(r => setTimeout(r, 5000)); }"
             "return sessionStorage.getItem('loads');")
    assert _run(_live(_market()), tmp_path, probe, pre, budget=12000) == "2"


@requires_chrome
def test_frozen_banner(tmp_path) -> None:
    ev = {"t": T, "phase": "session", "frozen": True, "source": "live", "quotes": {}, "derived": {}}
    tick = _spx_event()
    probe = (f"const n0={SPX_LAST}.textContent;LIVE.apply({json.dumps(ev)});LIVE.apply({json.dumps(tick)});{WAIT}"
             f"return {{banner:document.querySelector('#live-status [data-k=banner]').textContent,n0,n1:{SPX_LAST}.textContent,"
             "stamp:!!document.querySelector('.live-stamp')};")
    r = _run(_live(_market(True)), tmp_path, probe)
    assert r["banner"] == "Built Dec 14. Run the brief (or market analysis) to go live again."
    assert r["n1"] == r["n0"] and not r["stamp"]


@requires_chrome
def test_status_bar_reads_as_a_warning_outside_a_live_session(tmp_path) -> None:
    session = _spx_event()
    off = {**session, "phase": "off"}
    empty = {**session, "quotes": {}, "source": "delayed"}
    bar = "document.querySelector('#live-status')"
    look = f"[{bar}.classList.contains('alert'), getComputedStyle({bar}).borderLeftColor]"
    probe = (f"LIVE.apply({json.dumps(session)});const a={look};LIVE.apply({json.dumps(off)});const b={look};"
             f"LIVE.apply({json.dumps(empty)});const c={look};return {{a,b,c}};")
    r = _run(_live(_market()), tmp_path, probe)
    assert r["a"][0] is False and r["b"][0] is True and r["c"][0] is True
    assert r["a"][1] != r["b"][1]  # the warning edge shows


@requires_chrome
def test_market_closed_and_stopped_copy(tmp_path) -> None:
    session = _spx_event()
    ev = {**session, "phase": "off"}
    msg = "document.querySelector('#live-status [data-k=msg]').textContent"
    stamp = "(document.querySelector('#summary-card .live-stamp')||{}).textContent"
    closed = {**ev, "close": "2026-12-15T21:00:00+00:00"}
    probe = f"LIVE.apply({json.dumps(closed)});return {msg};"
    assert re.fullmatch(r"Market closed · prices as of the \d{1,2}:\d{2} (AM|PM) close", _run(_live(_market()), tmp_path, probe))
    probe = f"LIVE.apply({json.dumps(ev)});return {{msg:{msg},stamp:{stamp}}};"
    r = _run(_live(_market(True)), tmp_path, probe)
    assert r["msg"] == "Market closed"   # no session tick seen: no time
    assert re.fullmatch(r"Analysis written \d{1,2}:\d{2} (AM|PM); prices as of the close", r["stamp"] or ""), r["stamp"]
    probe = f"LIVE.apply({json.dumps(session)});LIVE.apply({json.dumps(ev)});return {msg};"
    assert re.fullmatch(r"Market closed · last tick \d{1,2}:\d{2} (AM|PM)", _run(_live(_market()), tmp_path, probe))
    # nothing listens on the stream port: after three failed reconnects the page stops trying
    probe = "await new Promise(r => setTimeout(r, 15000));return document.querySelector('#live-status [data-k=msg]').textContent;"
    assert _run(_live(_market()), tmp_path, probe, budget=30000) == "Server stopped. Run the brief to restart."


@requires_chrome
def test_concentration_fields_are_escaped(tmp_path) -> None:
    snap = _sample("portfolio-brief.json")
    c = snap["concentration"]
    c["largest_position"]["symbol"] = "<b>x</b>"
    c["largest_position"]["asset_class"] = "<i>fund</i>"
    c["single_stock"]["largest"]["symbol"] = "<b>y</b>"
    c["hhi_interpretation"] = "<u>hi</u>"
    c["single_stock"]["hhi_interpretation"] = "<s>lo</s>"
    frag = load_script("portfolio-analysis/scripts/render_brief.py").build(snap, None, None)
    probe = "const c=document.getElementById('conc');return {tags:c.querySelectorAll('b,i,u,s').length,text:c.textContent};"
    r = _run(page.standalone(frag), tmp_path, probe)
    assert r["tags"] == 0
    for raw in ("<b>x</b>", "<i>fund</i>", "<b>y</b>", "<u>hi</u>", "<s>lo</s>"):
        assert raw in r["text"]


@requires_chrome
def test_short_volume_table_keeps_its_sort_across_draws(tmp_path) -> None:
    flows = _sample("market-flows.json")
    rows = [{"symbol": s, "date": "2026-12-14", "short_ratio": r, "short_ratio_avg": 40.0, "ratio_vs_avg": r - 40.0,
             "short_volume": 1000, "total_volume": 2000, "days": 20} for s, r in (("AAA", 45.0), ("BBB", 35.0), ("CCC", 50.0))]
    flows["short_volume"] = {"days": 20, "symbols": rows}
    frag = load_script("market-analysis/scripts/render.py").build(flows, _sample("market-indices.json"), None)
    probe = ("document.querySelector('#short th[data-key=symbol]').click();"
             "const order=()=>[...document.querySelectorAll('#short tbody tr')].map(t=>t.cells[0].textContent);"
             "const before=order();PAGE.draw();return {before,after:order()};")
    r = _run(page.standalone(frag), tmp_path, probe)
    assert r["before"] == r["after"] and r["before"][0] in ("AAA", "CCC")


@requires_chrome
def test_cards_arrange_once_by_group_then_the_analysis_order(tmp_path) -> None:
    """In the session: headlines, live cards, fixed cards; outside it headlines, then the rest together. Inside a group
    the summary's order ranks first. Cards pair within their group; wide ones take a row. Set once, on the first event."""
    frag = _brief(True)
    frag = frag.replace('id="summary-card"', 'id="summary-card" data-order="events-card sector-card"', 1)
    assert 'data-order="events-card' in frag
    rows = ("[...document.querySelector('.arranged').children].map(n => n.classList.contains('pair') ? "
            "[...n.children].map(c => c.id).join('+') : n.id)")
    session = _aapl_event()
    probe = (f"LIVE.apply({json.dumps(session)});const s={rows};"
             f"LIVE.apply({json.dumps({**session, 'phase': 'off'})});const again={rows};"
             "return {s,again,old:document.querySelectorAll('.grid2:not(.pair)').length};")
    r = _run(_live(frag), tmp_path, probe)
    visible = [x for x in r["s"] if x != "compare-card"]   # hidden cards sit last, alone
    head, rest = visible[0], visible[1:]
    assert head == "headlines-card"
    # the ranked sector card leads the live group, the rest in page order; wide cards take their own row and the odd
    # narrow card (allocation) ends the group; events, ranked, leads the fixed group
    assert rest[:4] == ["sector-card+accounts-card", "movers-card", "holdings-card", "alloc-card"], rest
    assert rest[4].split("+")[0] == "events-card", rest
    assert r["again"] == r["s"] and r["old"] == 0   # nothing moves on later events

    probe = f"LIVE.apply({json.dumps({**session, 'phase': 'off'})});return {rows};"
    off = [c for row in _run(_live(frag), tmp_path, probe) for c in row.split("+")]
    assert off[0] == "headlines-card" and off[1:3] == ["events-card", "sector-card"]   # one mixed group after the close


@requires_chrome
def test_stale_cards_sort_below_current_ones_oldest_last(tmp_path) -> None:
    """A card marked as running sessions behind the prices sorts below every current card in its group, the oldest
    last, even when the analysis ranks it first."""
    frag = re.sub(r'\s?data-(order|stale-sessions)="[^"]*"', "", _market(True))
    frag = frag.replace('id="summary-card"', 'id="summary-card" data-order="pos-card cash-card trend-card"', 1)
    frag = frag.replace('id="pos-card"', 'id="pos-card" data-stale-sessions="2"', 1).replace('id="cash-card"', 'id="cash-card" data-stale-sessions="5"', 1)
    rows = ("[...document.querySelector('.arranged').children].filter(n => !n.hidden).map(n => n.classList.contains('pair') ? "
            "[...n.children].filter(c => !c.hidden).map(c => c.id).join('+') : n.id)")
    probe = f"LIVE.apply({json.dumps({**_spx_event(), 'phase': 'off'})});return {rows};"
    order = [c for row in _run(_live(frag), tmp_path, probe) for c in row.split("+") if c]
    assert order.index("trend-card") < order.index("pos-card") < order.index("cash-card"), order
    assert order[-1] == "cash-card", order


@requires_chrome
def test_walkthrough_highlights_each_part_in_page_order(tmp_path) -> None:
    """The tour outlines a part of the page at every step, in the order the arranged page shows them, and the live
    layer adds the status bar and a legend of the kinds of card."""
    probe = (f"LIVE.apply({json.dumps(_aapl_event())});document.querySelector('#explain .btn').click();"
             "const out=[];for(let k=0;k<30;k++){const c=document.querySelector('.tour-card');if(!c)break;"
             "const lit=document.querySelector('.tour-on');out.push({title:c.querySelector('h3').textContent,lit:lit?(lit.id||lit.className):null,"
             "y:lit?lit.getBoundingClientRect().top+scrollY:null,legend:!!c.querySelector('.tour-legend .live-chip')});"
             "c.querySelector('[data-a=next]').click();}return out;")
    steps = _run(_live(_brief(True)), tmp_path, probe)
    titles = [s["title"] for s in steps]
    assert titles[0] == "Live prices" and "Kinds of card" in titles and titles[-1] == "Flags", titles
    assert all(s["lit"] for s in steps), steps   # every step outlines something
    ys = [s["y"] for s in steps]
    assert ys == sorted(ys), list(zip(titles, ys))   # down the page, as arranged
    assert next(s for s in steps if s["title"] == "Kinds of card")["legend"]


# chat ----------------------------------------------------------------------

CHAT = "/tok/chat?page=market"
PAGE_NOTE = "Answering from the page's data; the session that built it could not be resumed."
# Stands in for the chat route: records each request on window.__req and answers a POST with window.__events as
# server-sent events. With window.__hang the answer waits for a DELETE, then ends with the server's "Stopped." error.
FETCH = (
    "window.__req=[];window.__events=[{type:'done',mode:'session'}];"
    "window.fetch=async(url,o={})=>{const m=o.method||'GET';__req.push({url:String(url),method:m,body:o.body||null,headers:o.headers||{}});"
    "if(m==='DELETE'){if(window.__stop)window.__stop();return new Response(null,{status:204});}"
    "const enc=new TextEncoder(),evs=window.__events,hang=window.__hang;"
    "return new Response(new ReadableStream({async start(c){const put=e=>c.enqueue(enc.encode('data: '+JSON.stringify(e)+'\\n\\n'));"
    "for(const e of evs){await new Promise(r=>setTimeout(r,5));put(e);}"
    "if(hang){await new Promise(r=>{window.__stop=r;});put({type:'error',message:'Stopped.'});}c.close();}}),"
    "{status:200,headers:{'Content-Type':'text/event-stream'}});};"
)


def _chat_doc(chat_url: str | None = CHAT) -> str:
    return _live(_market(True), chat_url=chat_url)


@requires_chrome
def test_chat_bar_and_panel_copy(tmp_path) -> None:
    probe = ("const i=document.getElementById('chat-input'),b=document.getElementById('chat-bar');"
             "return {bar:!!b,text:b&&b.textContent,ph:i&&i.placeholder,disabled:i&&i.disabled,"
             "panel:!!document.getElementById('chat-panel'),open:!!b&&!document.getElementById('chat-panel').hidden};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["bar"] and r["panel"] and not r["open"] and not r["disabled"]
    assert r["ph"] == "Ask Claude about this page"
    probe = "return {bar:!!document.getElementById('chat-bar'),panel:!!document.getElementById('chat-panel'),chat:'CHAT' in window};"
    assert _run(_chat_doc(None), tmp_path, probe) == {"bar": False, "panel": False, "chat": False}
    doc = _chat_doc(None)
    assert "chat-bar" not in doc and "CHAT" not in doc


@requires_chrome
def test_double_click_on_a_card_opens_panel_about_it_unless_it_selected_text(tmp_path) -> None:
    dbl = "n=>n.dispatchEvent(new MouseEvent('dblclick',{bubbles:true,cancelable:true}))"
    panel = "!document.getElementById('chat-panel').hidden"
    probe = (f"const dbl={dbl};const p=document.getElementById('pos-card');"
             # a field and a button inside the card, as the cards with controls have
             "const field=document.createElement('input'),btn=document.createElement('button');btn.textContent='x';p.append(field,btn);"
             f"dbl(field);const a={panel};dbl(btn);const b={panel};"
             # a double-click that selected a word (as the browser does before dblclick fires): no panel, the word stays selected
             "const sub=p.querySelector('p.sub'),pick=n=>{const r=document.createRange();r.selectNodeContents(n);"
             "getSelection().removeAllRanges();getSelection().addRange(r);};"
             f"pick(sub);dbl(sub);const body={panel},kept=getSelection().toString().length>0;getSelection().removeAllRanges();"
             # the card's background, and a chart inside a card, open the panel about that card
             f"dbl(p);const bg={panel},bga=document.getElementById('chat-about').textContent;"
             "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));"
             "const svg=document.querySelector('.card[id] svg'),sc=svg&&svg.closest('.card[id]');"
             f"if(svg)dbl(svg);const ch={panel},cha=document.getElementById('chat-about').textContent,"
             "chw=sc?'About: '+sc.querySelector('h2').textContent.split(' · ')[0].replace(/ⓘ/g,'').trim():null;"
             "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));"
             "const h=p.querySelector('h2'),tip=h.title;"
             f"dbl(h);const c={panel},about=document.getElementById('chat-about').textContent,"
             "focused=document.activeElement&&document.activeElement.id;"
             "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));"
             f"const d={panel};"
             # a modal open: no panel from a double-click under it
             "document.querySelector('#indices button[data-sym=\"^GSPC\"]').click();"
             f"const ov=document.querySelector('.overlay .modal');dbl(ov.querySelector('p, h3, div')||ov);const e={panel};"
             "return {field:!!field,btn:!!btn,a,b,body,kept,bg,bga,svg:!!svg,ch,cha,chw,tip,c,about,focused,d,e};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["field"] and r["btn"]
    assert not r["a"] and not r["b"], "a double-click on a field or button opened the panel"
    assert not r["body"] and r["kept"], "a double-click that selected a word opened the panel"
    assert r["bg"] and r["bga"] == "About: Positioning", "a double-click on the card's background did not open it"
    assert r["svg"] and r["ch"] and r["cha"] == r["chw"], "a double-click on a chart did not open the panel about its card"
    assert r["tip"] == "Double-click to ask Claude about this card"
    assert r["c"] and r["about"] == "About: Positioning" and r["focused"] == "chat-input"
    assert not r["d"], "Esc did not close the panel"
    assert not r["e"], "a double-click inside a modal opened the panel"


@requires_chrome
def test_send_streams_answer_as_escaped_text(tmp_path) -> None:
    events = [{"type": "text", "text": "<img src=x onerror=alert(1)>"}, {"type": "text", "text": " **bold**\n\n- one\n- two"},
              {"type": "done", "mode": "session"}]
    probe = (f"window.__events={json.dumps(events)};CHAT.open('pos-card');await CHAT.send('What is crowded?');"
             "const log=document.getElementById('chat-log'),q=__req[0];"
             "return {imgs:log.querySelectorAll('img').length,strong:[...log.querySelectorAll('strong')].map(s=>s.textContent),"
             "lis:[...log.querySelectorAll('li')].map(s=>s.textContent),text:log.textContent,method:q.method,url:q.url,"
             "ctype:q.headers['Content-Type'],body:JSON.parse(q.body),stop:document.getElementById('chat-stop').hidden,"
             "open:!document.getElementById('chat-panel').hidden};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["imgs"] == 0 and r["strong"] == ["bold"] and r["lis"] == ["one", "two"]
    assert "<img src=x onerror=alert(1)>" in r["text"] and "What is crowded?" in r["text"]
    assert r["method"] == "POST" and r["url"] == CHAT and r["ctype"] == "application/json"
    assert re.fullmatch(r"[0-9a-f]{32}", r["body"].pop("chat"))
    assert r["body"] == {"question": "What is crowded?", "card": "pos-card"}
    assert r["stop"] and r["open"]


@requires_chrome
def test_page_mode_note_and_error_and_stop(tmp_path) -> None:
    events = [{"type": "status", "text": PAGE_NOTE}, {"type": "text", "text": "From the page."}, {"type": "done", "mode": "page"}]
    probe = (f"window.__events={json.dumps(events)};await CHAT.send('q1');"
             "const note=document.getElementById('chat-log').textContent;"
             "window.__events=[{type:'error',message:'Chat needs the Claude app signed in.'}];await CHAT.send('q2');"
             "const err=document.getElementById('chat-log').textContent;"
             "window.__events=[{type:'text',text:'partial'}];window.__hang=true;const run=CHAT.send('q3');"
             "await new Promise(r=>setTimeout(r,100));const stop=document.getElementById('chat-stop'),shown=!stop.hidden;stop.click();await run;"
             "const del=__req.find(x=>x.method==='DELETE');"
             "return {note,err,shown,del:del&&{url:del.url,ctype:del.headers['Content-Type']},hidden:stop.hidden,"
             "last:document.getElementById('chat-log').lastElementChild.textContent,"
             "ids:__req.filter(x=>x.method==='POST').map(x=>JSON.parse(x.body).chat)};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert PAGE_NOTE in r["note"] and "From the page." in r["note"]
    assert "Chat needs the Claude app signed in." in r["err"]
    assert r["shown"] and r["hidden"]
    assert r["del"] == {"url": CHAT, "ctype": "application/json"}
    assert "partial" in r["last"] and "Stopped." in r["last"]
    assert len(r["ids"]) == 3 and len(set(r["ids"])) == 1   # one conversation


@requires_chrome
def test_conversation_survives_reload(tmp_path) -> None:
    pre = FETCH + "sessionStorage.setItem('loads', String(+(sessionStorage.getItem('loads') || 0) + 1));"
    probe = ("if (sessionStorage.getItem('loads') === '1') { window.__events=[{type:'text',text:'Kept **answer**'},{type:'done',mode:'session'}];"
             "await CHAT.send('kept question'); sessionStorage.setItem('first', JSON.parse(__req[0].body).chat); location.reload(); await new Promise(r => setTimeout(r, 5000)); }"
             "const log=document.getElementById('chat-log'),kept=log.textContent,strong=log.querySelectorAll('strong').length;"
             "document.getElementById('chat-new').click();const cleared=log.textContent,stored=JSON.stringify(sessionStorage);"
             "await CHAT.send('fresh');return {kept,strong,cleared,stored,first:sessionStorage.getItem('first'),body:JSON.parse(__req[__req.length-1].body)};")
    r = _run(_chat_doc(), tmp_path, probe, pre, budget=12000)
    assert "kept question" in r["kept"] and "Kept answer" in r["kept"] and r["strong"] == 1
    assert "kept question" not in r["cleared"] and "kept question" not in r["stored"]
    assert r["body"]["chat"] != r["first"] and r["body"]["question"] == "fresh"


@requires_chrome
def test_chat_off_when_server_gone(tmp_path) -> None:
    # the stream fails three times at once: the live layer marks the server stopped
    pre = FETCH + ("window.EventSource=class{static CLOSED=2;constructor(){this.readyState=0;let n=0;"
                   "const t=setInterval(()=>{if(this.onerror)this.onerror();if(++n>=3)clearInterval(t);},10);}close(){}};")
    probe = ("await new Promise(r=>setTimeout(r,200));const i=document.getElementById('chat-input');"
             "i.value='hello';i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));"
             "await new Promise(r=>setTimeout(r,50));"
             "return {msg:document.querySelector('#live-status [data-k=msg]').textContent,disabled:i.disabled,ph:i.placeholder,"
             "bar:document.getElementById('chat-bar').textContent,posts:__req.length};")
    r = _run(_chat_doc(), tmp_path, probe, pre)
    assert r["msg"] == "Server stopped. Run the brief to restart."
    assert r["disabled"] and r["ph"] == "Chat is off while the live server is off" and r["posts"] == 0


@requires_chrome
def test_double_click_on_the_headline_card_or_a_tile_opens_panel_about_it(tmp_path) -> None:
    dbl = "n=>n.dispatchEvent(new MouseEvent('dblclick',{bubbles:true,cancelable:true}))"
    panel = "!document.getElementById('chat-panel').hidden"
    esc = "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));"
    probe = (f"const dbl={dbl},about=()=>document.getElementById('chat-about').textContent;"
             "const head=document.querySelector('#summary-card .summary-head');"
             f"dbl(head);const h={panel},ha=about(),htip=head.title;{esc}"
             "const tile=document.querySelector('#tiles .tile'),k=tile.querySelector('.k'),v=tile.querySelector('.v');"
             "const r0=document.createRange();r0.selectNodeContents(v);getSelection().removeAllRanges();getSelection().addRange(r0);"
             f"dbl(v);const tv={panel};getSelection().removeAllRanges();"
             f"dbl(tile);const tb={panel},tba=about();{esc}"
             # tiles are redrawn as prices tick, so a tile label's tooltip is set when the pointer reaches it
             "k.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));"
             f"dbl(k);const tk={panel},ka=about(),ktip=k.title,label=k.textContent.trim();"
             "await CHAT.send('Why?');const body=JSON.parse(__req.filter(r=>r.method==='POST').pop().body);"
             "return {h,ha,htip,tv,tb,tba,tk,ka,ktip,label,card:body.card};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["h"] and r["ha"] == "About: Headline analysis"
    assert r["htip"] == "Double-click to ask Claude about this card"
    assert not r["tv"], "a double-click that selected a tile's number opened the panel"
    assert r["tb"] and r["tba"] == "About: " + r["label"], "a double-click on a tile's background did not open it"
    assert r["tk"] and r["label"] and r["ka"] == "About: " + r["label"]
    assert r["ktip"] == "Double-click to ask Claude about this tile"
    assert r["card"] == "tile:" + r["label"]


@requires_chrome
def test_dots_show_from_send_until_the_answer_ends(tmp_path) -> None:
    probe = ("window.__events=[];window.__hang=true;const run=CHAT.send('q');const log=document.getElementById('chat-log');"
             "const work=()=>log.lastElementChild.querySelector('.chat-work'),state=()=>({on:!work().hidden&&work().getClientRects().length>0,"
             "dots:work().querySelectorAll('.chat-dots i').length,label:work().querySelector('.chat-dots').getAttribute('aria-label'),busy:log.getAttribute('aria-busy')});"
             "const sent=state(),node=work(),anim=getComputedStyle(node.querySelector('i')).animationName;"
             "await new Promise(r=>setTimeout(r,50));window.__stop();await run;const ended=state();"
             "window.__hang=false;window.__events=[{type:'status',text:'Looking something up…'},{type:'text',text:'a'},{type:'text',text:'b'}];"
             "window.__hang=true;const again=CHAT.send('q2'),n2=work();await new Promise(r=>setTimeout(r,100));"
             "const mid=state(),same=work()===n2,text=log.lastElementChild.textContent;window.__stop();await again;"
             "return {sent,anim,ended,mid,same,text,past:document.getElementById('chat-past-btn').disabled};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["sent"] == {"on": True, "dots": 3, "label": "Claude is working", "busy": "true"}
    assert r["anim"] == "fa-chat-dot"
    assert not r["ended"]["on"] and r["ended"]["busy"] == "false"
    assert r["mid"]["on"] and r["same"] and r["text"] == "ab", "the dots were redrawn, which restarts their animation"
    assert not r["past"]


MARKDOWN = """# Rates
Plain *it* and __bold__ and ***both*** and ~~old~~ with `x < 1`.
Costs $5 * 3 * 2, snake_case_name, \\*literal\\*.

1. first
   - nested **one**
   - nested two
2. second

3. third

| Name | Move |
|:-----|-----:|
| A \\| B | **1%** |
| <b>C</b> | 2% |

> quoted
> more

```python
if a < b:
    print("**raw**")
```
---
[site](https://example.com/a_(b)) [bad](javascript:alert(1)) ![pic](https://example.com/p.png) https://example.com/x.
"""


@requires_chrome
def test_answers_render_markdown_as_elements_without_markup(tmp_path) -> None:
    probe = (f"window.__events=[{{type:'text',text:{json.dumps(MARKDOWN.replace(chr(92) * 2, chr(92)))}}},{{type:'done',mode:'session'}}];await CHAT.send('q');"
             "const b=document.querySelector('#chat-log .chat-msg.a .md'),t=q=>[...b.querySelectorAll(q)].map(n=>n.textContent);"
             "return {h:t('h4'),em:t('em'),strong:t('strong'),del:t('del'),code:t('p code'),pre:t('pre code'),ol:t(':scope > ol').length,"
             "top:[...b.querySelectorAll(':scope > ol > li')].map(n=>n.firstChild.textContent),nested:t('ol > li > ul > li'),"
             "th:t('th'),td:t('td'),align:[...b.querySelectorAll('td')].map(n=>n.style.textAlign),quote:t('blockquote'),hr:t('hr').length,"
             "p:t(':scope > p'),links:[...b.querySelectorAll('a')].map(a=>[a.textContent,a.getAttribute('href'),a.rel,a.target]),"
             "bad:t('img, script, td b').length,cost:t('p')[0]};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["h"] == ["Rates"] and r["em"] == ["it", "both"] and r["del"] == ["old"] and r["code"] == ["x < 1"]
    assert r["strong"] == ["bold", "both", "one", "1%"]
    assert "Costs $5 * 3 * 2, snake_case_name, *literal*." in r["cost"]
    assert r["ol"] == 1 and r["top"] == ["first", "second", "third"] and r["nested"] == ["nested one", "nested two"]
    assert r["th"] == ["Name", "Move"] and r["td"] == ["A | B", "1%", "<b>C</b>", "2%"] and r["align"] == ["", "right"] * 2
    assert r["quote"] == ["quotedmore"] and r["hr"] == 1 and r["pre"] == ['if a < b:\n    print("**raw**")']
    rel = ["noopener noreferrer", "_blank"]
    assert r["links"] == [["site", "https://example.com/a_(b)", *rel], ["pic", "https://example.com/p.png", *rel],
                          ["https://example.com/x", "https://example.com/x", *rel]]
    assert r["bad"] == 0


@requires_chrome
def test_unfinished_markdown_renders_at_every_length(tmp_path) -> None:
    # an answer is redrawn as it streams, so every prefix must parse, and quickly
    text = MARKDOWN.replace(chr(92) * 2, chr(92))
    probe = (f"const T={json.dumps(text)};let bad=null;"
             "for(let i=1;i<=T.length;i+=3){window.__events=[{type:'text',text:T.slice(0,i)},{type:'done',mode:'session'}];"
             "if(i%60===1){document.getElementById('chat-new').click();await CHAT.send('q');"
             "const e=document.querySelector('#chat-log .err');if(e){bad=[i,e.textContent];break;}}}"
             "const hard='**'.repeat(2000)+'['.repeat(2000)+'*a'.repeat(2000);window.__events=[{type:'text',text:hard},{type:'done',mode:'session'}];"
             "const t0=Date.now();await CHAT.send('q');return {bad,shown:document.querySelector('#chat-log').textContent.length>4000};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH, budget=20000)
    assert r == {"bad": None, "shown": True}


DRAG = ("const $=i=>document.getElementById(i),P=$('chat-panel'),box=()=>{const r=P.getBoundingClientRect();return {x:r.left,y:r.top,w:r.width,h:r.height};};"
        "const ev=(t,x,y)=>P.querySelector('.chat-head .t').dispatchEvent(new PointerEvent(t,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:0,pointerId:1}));"
        "const drag=(dx,dy)=>{const r=P.querySelector('.chat-head .t').getBoundingClientRect(),x=r.left+5,y=r.top+5;"
        "ev('pointerdown',x,y);ev('pointermove',x+dx/2,y+dy/2);ev('pointermove',x+dx,y+dy);ev('pointerup',x+dx,y+dy);};")


@requires_chrome
def test_the_panel_drags_anywhere_in_the_window_and_docks_again(tmp_path) -> None:
    probe = (DRAG + "CHAT.open();$('chat-input').value='half typed';const docked=box();drag(2,1);const still=P.classList.contains('float');"
             "drag(-200,-500);const a=box(),inside=P.contains($('chat-bar'));drag(60,40);const b=box();"
             "drag(9000,9000);const c=box();$('chat-move').focus();$('chat-move').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));const n=box();"
             "$('chat-close').click();const shut={bar:$('chat-bar').parentElement===document.body,seen:$('chat-bar').getClientRects().length>0};"
             "CHAT.open();const back=box(),kept=JSON.parse(localStorage.getItem('fa-chat-float'));const label=$('chat-move').textContent;"
             "$('chat-move').click();const d=box();return {docked,still,a,inside,b,c,n,shut,back,kept,label,d,out:!P.contains($('chat-bar')),"
             "typed:$('chat-input').value,W:innerWidth,H:innerHeight};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert not r["still"], "a click on the header moved the panel"
    assert r["inside"] and r["a"]["w"] < r["docked"]["w"]
    assert (r["b"]["x"] - r["a"]["x"], r["b"]["y"] - r["a"]["y"]) == (60, 40)
    assert (r["b"]["w"], r["b"]["h"]) == (r["a"]["w"], r["a"]["h"]), "the panel changed size as it moved"
    assert r["c"]["x"] + r["c"]["w"] == r["W"] - 8 and r["c"]["y"] + r["c"]["h"] == r["H"] - 8, "it left the window"
    assert r["n"]["x"] == r["c"]["x"] - 24
    assert r["shut"] == {"bar": True, "seen": True}, "closing the panel hid the question bar"
    assert r["back"] == r["n"] and r["kept"]["on"] is True and r["label"] == "Dock"
    assert r["out"] and r["d"]["w"] == r["docked"]["w"] and r["typed"] == "half typed"


# The chat route with saved chats: GET lists or reads them, DELETE with an id removes one, POST is FETCH's.
SAVED = FETCH + (
    "window.__chats=[{id:'chat-old1',title:'Old <b>question</b>',questions:2,build:'2026-12-10T09:00:00-05:00',updated:'2026-12-10T15:00:00Z',expired:false}];"
    "window.__full={id:'chat-old1',build:'2026-12-10T09:00:00-05:00',expired:false,msgs:[{q:'Old question',about:'Rates'},{a:'Old **answer**',note:null,error:null}]};"
    "const __post=window.fetch;window.fetch=async(u,o={})=>{const m=o.method||'GET',id=(/&id=(.+)$/.exec(u)||[])[1];if(m==='POST'||(m==='DELETE'&&!id))return __post(u,o);"
    "__req.push({url:String(u),method:m});if(m==='DELETE'){__chats=__chats.filter(c=>c.id!==id);return new Response('{\"ok\":true}');}"
    "return new Response(JSON.stringify(id?__full:{chats:__chats}));};"
    "window.tick=()=>new Promise(r=>setTimeout(r,30));")


@requires_chrome
def test_past_chats_open_continue_and_delete(tmp_path) -> None:
    probe = ("const $=i=>document.getElementById(i),B=$('chat-past-btn'),L=$('chat-past'),log=$('chat-log');"
             "$('chat-input').focus();const opened=!$('chat-panel').hidden;"
             "B.click();await tick();const list=L.textContent,label=B.textContent,swapped=log.hidden&&!L.hidden,tags=L.querySelectorAll('.go b b').length;"
             "L.querySelector('.go').click();await tick();const text=log.textContent,strong=log.querySelectorAll('strong').length,shut=L.hidden;"
             "await CHAT.send('More?');const body=JSON.parse(__req.filter(r=>r.method==='POST').pop().body);"
             # a card on the page now showing starts a new chat rather than joining the old build's
             "CHAT.open('pos-card');const fresh=!log.textContent.includes('Old question');"
             "B.click();await tick();const del=L.querySelector('.del');del.click();const armed=del.textContent,early=__req.some(r=>r.method==='DELETE');"
             "del.click();await tick();const gone=__req.find(r=>r.method==='DELETE');const empty=L.textContent;B.click();"
             "return {opened,list,label,swapped,tags,text,strong,shut,id:body.chat,fresh,armed,early,gone:gone&&gone.url,empty,back:!log.hidden};")
    r = _run(_chat_doc(), tmp_path, probe, SAVED)
    assert r["opened"], "focusing the question box did not open the panel, so Past chats is out of reach"
    assert "Old <b>question</b>" in r["list"] and "2 questions" in r["list"] and "page built Dec 10" in r["list"] and r["tags"] == 0
    assert r["label"] == "Back" and r["swapped"] and r["shut"]
    assert "From the page built Dec 10" in r["text"] and "Old answer" in r["text"] and "About: Rates" in r["text"] and r["strong"] == 1
    assert r["id"] == "chat-old1" and r["fresh"]
    assert r["armed"] == "Delete?" and not r["early"], "one click deleted a chat"
    assert r["gone"] == CHAT + "&id=chat-old1" and r["empty"] == "No past chats on this page yet." and r["back"]


@requires_chrome
def test_a_past_chat_whose_session_is_gone_is_read_only(tmp_path) -> None:
    probe = ("const $=i=>document.getElementById(i),i=$('chat-input');$('chat-input').focus();$('chat-past-btn').click();await tick();"
             "document.querySelector('#chat-past .go').click();await tick();const before=i.disabled;"
             "window.__events=[{type:'error',message:'Gone.',expired:true}];await CHAT.send('More?');"
             "const ro={disabled:i.disabled,ph:i.placeholder,err:$('chat-log').textContent.includes('Gone.')};"
             "$('chat-new').click();return {before,ro,after:i.disabled};")
    r = _run(_chat_doc(), tmp_path, probe, SAVED)
    assert not r["before"] and not r["after"]
    assert r["ro"] == {"disabled": True, "ph": "This chat is read-only. Start a new chat to ask.", "err": True}


@requires_chrome
def test_a_rebuilt_page_starts_a_new_chat(tmp_path) -> None:
    old = json.dumps({"seen": "2026-12-01T00:00:00Z", "chat": {"id": "x", "build": "2026-12-01T00:00:00Z", "msgs": [{"q": "stale"}]}})
    half = json.dumps({"seen": BUILT, "chat": {"id": "y", "build": BUILT, "msgs": [{"q": "cut off"}, {"a": "", "open": True}]}})
    probe = ("const l=document.getElementById('chat-log');return {text:l.textContent,"
             "dots:[...l.querySelectorAll('.chat-work')].filter(n=>!n.hidden).length};")
    key = json.dumps("fa-chat:" + CHAT)
    r = _run(_chat_doc(), tmp_path, probe, FETCH + f"sessionStorage.setItem({key},{json.dumps(old)});")
    assert r["text"] == ""
    r = _run(_chat_doc(), tmp_path, probe, FETCH + f"sessionStorage.setItem({key},{json.dumps(half)});")
    assert "cut off" in r["text"] and "closed or reloaded before this answer finished" in r["text"] and r["dots"] == 0


DAYS = [f"2026-12-{d:02d}" for d in (14, 15, 16, 17, 18, 21)]
SPECS = {
    "line": {"type": "line", "title": "Funds <b>", "format": "percent", "zero": True,
             "series": [{"name": "VOO", "points": [[d, i - 2] for i, d in enumerate(DAYS)]},
                        {"name": "<img src=x>", "points": [[d, None if i == 2 else i / 2] for i, d in enumerate(DAYS)]}],
             "bands": [{"name": "range", "points": [[d, i - 3, i] for i, d in enumerate(DAYS)]}]},
    "bar": {"type": "bar", "title": "Sectors", "format": "percent", "items": [["Energy <i>", 1.5], ["Utilities", -0.4]]},
    "donut": {"type": "donut", "title": "Mix", "format": "usd", "items": [["Stocks", 60000], ["Bonds", 40000]]},
    "heatmap": {"type": "heatmap", "title": "Correlation", "rows": ["A", "B"], "cols": ["A", "B"], "values": [[1, 0.4], [0.4, None]], "diverging": True},
}


def _block(spec) -> str:
    return "```chart\n" + (spec if isinstance(spec, str) else json.dumps(spec)) + "\n```"


def _answer(text: str) -> str:
    events = json.dumps([{"type": "text", "text": text}, {"type": "done", "mode": "session"}]).replace("</", "<\\/")
    return f"window.__events={events};await CHAT.send('q');"


def test_the_prompt_examples_are_valid_json_of_every_type_the_panel_draws() -> None:
    from second_opinion.live import chat
    for kind in SPECS:
        assert f'"type":"{kind}"' in chat.CHART_HINT and f"    {kind}: (box, s, fmt" in page.CHAT_JS


@requires_chrome
def test_each_chart_type_draws_from_data_without_markup(tmp_path) -> None:
    text = "Here it is.\n\n" + "\n\n".join(_block(SPECS[k]) for k in SPECS) + "\n\nAfter."
    probe = (_answer(text) + "const b=document.querySelector('#chat-log .chat-msg.a .md'),f=[...b.querySelectorAll('figure')],t=(n,q)=>[...n.querySelectorAll(q)].map(x=>x.textContent);"
             "const hit=f[0].querySelector('#hit'),r=hit.getBoundingClientRect();"
             "hit.dispatchEvent(new MouseEvent('mousemove',{clientX:r.right-1,clientY:r.top+5,bubbles:true}));const tip=document.querySelector('.tip'),z=[getComputedStyle(tip).zIndex,getComputedStyle(document.getElementById('chat-panel')).zIndex];"
             "return {n:f.length,cap:t(b,'figcaption'),bad:b.querySelectorAll('img, figcaption b, .bar i, script').length,"
             "legend:t(f[0],'.legend > span'),paths:f[0].querySelectorAll('svg[role=img] path').length,tip:tip.textContent,z,"
             "bars:t(f[1],'.bar .n'),labels:t(f[1],'.bar .l'),slices:f[2].querySelectorAll('path').length,share:t(f[2],'.legend > span'),"
             "cells:t(f[3],'td[data-r]'),wide:f.every(x=>x.scrollWidth<=x.clientWidth+1),pre:b.querySelectorAll('pre').length,after:b.lastElementChild.textContent};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r["n"] == 4 and r["pre"] == 0 and r["bad"] == 0 and r["after"] == "After."
    assert r["cap"] == ["Funds <b>", "Sectors", "Mix", "Correlation"]
    assert r["legend"] == ["VOO", "<img src=x>", "range"] and r["paths"] == 3
    assert "Dec 21, 2026" in r["tip"] and "3.00%" in r["tip"] and int(r["z"][0]) > int(r["z"][1])
    assert r["bars"] == ["1.50%", "-0.40%"] and r["labels"][0] == "Energy <i>"
    assert r["slices"] == 2 and r["share"] == ["Stocks 60.0%", "Bonds 40.0%"]
    assert r["cells"] == ["1", "0.4", "0.4", "—"] and r["wide"]


@requires_chrome
def test_a_chart_block_that_breaks_a_rule_stays_a_code_block(tmp_path) -> None:
    line = SPECS["line"]
    bad = ["{not json", "[]", "null", {"type": "pie", "title": "x", "items": [["a", 1], ["b", 2]]}, {"type": "constructor", "title": "x"},
           {**SPECS["bar"], "title": ""}, {**SPECS["bar"], "format": "eur"}, {**SPECS["bar"], "items": [["a", "1"]]}, {**SPECS["bar"], "items": []},
           {**SPECS["donut"], "items": [["a", 5], ["b", -1]]}, {**SPECS["donut"], "items": [["a", 5], ["b", 0]]},
           {**SPECS["heatmap"], "values": [[1, 2]]}, {**SPECS["heatmap"], "values": [[None, None], [None, None]]},
           {**line, "series": []}, {**line, "series": [{"name": "a", "points": [["2026-02-31", 1], ["2026-03-01", 2]]}]},
           {**line, "bands": [], "series": [{"name": "a", "points": [["2026-03-01", 1], [5, 2]]}]},
           {**line, "bands": [], "series": [{"name": "a", "points": [[1, 1], [1, 2]]}]}]
    r = _run(_chat_doc(), tmp_path, _answer("\n\n".join(map(_block, bad))) + "const b=document.querySelector('#chat-log .md');"
             "return {f:b.querySelectorAll('figure').length,pre:b.querySelectorAll('pre').length,err:!!document.querySelector('#chat-log .err')};", FETCH)
    assert r == {"f": 0, "pre": len(bad), "err": False}


@requires_chrome
def test_a_streaming_chart_waits_for_its_block_and_is_drawn_once(tmp_path) -> None:
    whole = _block(SPECS["line"])
    events = [{"type": "text", "text": whole[:60]}, {"type": "text", "text": whole[60:]}, {"type": "text", "text": "\n\nmore"}, {"type": "text", "text": " words"},
              {"type": "done", "mode": "session"}]
    probe = (f"window.__events={json.dumps(events)};const log=document.getElementById('chat-log'),seen=[],figs=new Set();"
             "new MutationObserver(()=>{const m=log.querySelector('.md');if(!m)return;seen.push(m.textContent.slice(0,18));m.querySelectorAll('figure').forEach(f=>figs.add(f));}).observe(log,{childList:true,subtree:true});"
             "await CHAT.send('q');await new Promise(r=>setTimeout(r,50));"
             "return {wait:seen.includes('Drawing a chart…'),raw:seen.some(t=>t.includes('type')),figs:figs.size,text:log.querySelector('.md').lastElementChild.textContent};")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    assert r == {"wait": True, "raw": False, "figs": 1, "text": "more words"}


@requires_chrome
def test_the_question_box_names_the_card_it_will_ask_about(tmp_path) -> None:
    probe = ("const $=i=>document.getElementById(i),dbl=n=>n.dispatchEvent(new MouseEvent('dblclick',{bubbles:true,cancelable:true})),"
             "esc=()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})),ph=()=>$('chat-input').placeholder,"
             "lit=()=>[...document.querySelectorAll('.chat-about')].map(c=>c.id||c.querySelector('h2').textContent),open=()=>!$('chat-panel').hidden;"
             "const p=$('pos-card'),out={};"
             # a double-click on a word: it stays selected, the panel stays shut, and the box is ready
             "const w=document.createRange();w.selectNodeContents(p.querySelector('p.sub'));getSelection().addRange(w);dbl(p.querySelector('p.sub'));"
             "out.word=[open(),ph(),lit(),getSelection().toString().length>0,$('chat-bar').classList.contains('about')];"
             "$('chat-input').focus();out.focus=[open(),$('chat-about').textContent];getSelection().removeAllRanges();"
             "esc();out.shut=[open(),ph()];esc();out.dropped=[ph(),lit(),$('chat-bar').classList.contains('about')];"
             # a card with no id, as the pages of most skills have
             "const c=document.createElement('section');c.className='card';c.innerHTML='<h2>Income by month</h2><p>x</p>';p.after(c);dbl(c);out.plain=[open(),ph(),lit()];"
             "await CHAT.send('Why?');out.sent=JSON.parse(__req.filter(r=>r.method==='POST').pop().body).card;"
             "$('chat-unabout').click();out.cleared=[ph(),lit()];return out;")
    r = _run(_chat_doc(), tmp_path, probe, FETCH)
    ask = "Ask a question about “Positioning”"
    assert r["word"] == [False, ask, ["pos-card"], True, True] and r["focus"] == [True, "About: Positioning"]
    assert r["shut"] == [False, ask] and r["dropped"] == ["Ask Claude about this page", [], False]
    assert r["plain"] == [True, "Ask a question about “Income by month”", ["Income by month"]] and r["sent"] == "card:Income by month"
    assert r["cleared"] == ["Ask Claude about this page", []]
