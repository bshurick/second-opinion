import http.client
import json
import socket
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from second_opinion.live import server as srv
from second_opinion.live.server import OFF_SESSION, LiveApp, Page

NY = ZoneInfo("America/New_York")
TOKEN = "tok-abc"


def ny(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=NY)


def _pos(symbol, units, price):
    return {"symbol": {"symbol": {"symbol": symbol, "description": symbol}}, "units": units, "price": price}


def _kept(built_at, aapl_units=10):
    params = {
        "accounts": [
            {"account_id": "a", "positions": [_pos("AAPL", aapl_units, 110.0), _pos("MSFT", 20, 200.0)],
             "balances": [{"currency": {"code": "USD"}, "cash": 500.0, "buying_power": 500.0}]},
            {"account_id": "b", "positions": [_pos("QBN5", 10, 400.0)],
             "balances": [{"currency": {"code": "USD"}, "cash": 0.0, "buying_power": 0.0}]},
        ],
        "quotes": {
            "AAPL": {"price": 110.0, "previous_close": 100.0},
            "MSFT": {"price": 200.0, "previous_close": 205.0},
            "QBN5": {"day_change_pct": 0.004, "proxy": "VOO"},
        },
    }
    return {"built_at": built_at.isoformat(), "params": params, "proxies": {"QBN5": "VOO"}}


def _row(sym, last):
    return {"symbol": sym, "name": sym, "last": last, "day_change_pct": 1.0, "week_change_pct": 2.0}


def _indices(as_of):
    return {
        "as_of": as_of.isoformat(),
        "indices": [_row("^GSPC", 6000.0)],
        "sectors": [_row("XLK", 250.0)],
        "rates": [_row("^TNX", 4.2), _row("^IRX", 3.9)],
        "macro": {"vix": _row("^VIX", 15.0), "btc": _row("BTC-USD", 90000.0), "gold": _row("GC=F", 2600.0)},
    }


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class FakeQuotes:
    """``market.live_quotes`` stand-in: realtime when the hub answers, Yahoo-delayed otherwise."""

    def __init__(self):
        self.calls = []

    def __call__(self, symbols, hub, prev):
        self.calls.append(list(symbols))
        out = {}
        for s in symbols:
            direct = hub.quote(s) if hub is not None else None
            price = direct if direct is not None else 101.0
            out[s] = {"price": price, "previous_close": 100.0, "change_pct": round(price - 100.0, 4),
                      "source": "etrade" if direct is not None else "yahoo",
                      "realtime": direct is not None, "as_of": "2026-12-15T15:00:00+00:00"}
        return out


class Hub:
    def __init__(self, price):
        self.price = price

    def quote(self, sym):
        return self.price


def _page(tmp_path, name, kind, payload, built_at):
    inp = tmp_path / f"{name}-{len(list(tmp_path.iterdir()))}.json"
    inp.write_text(json.dumps(payload))
    frag = tmp_path / f"{name}.html"
    frag.write_text(f"<main id='{name}'>fragment</main>")
    return Page(name, frag, kind, inp, built_at)


def _app(now, quotes=None, hub=None, prev_calls=None, chat=None):
    def prev(symbols, today):
        if prev_calls is not None:
            prev_calls.append((list(symbols), today))
        return {s: 100.0 for s in symbols}

    return LiveApp(TOKEN, now, quotes=quotes or FakeQuotes(), hub_loader=lambda: hub, prev_loader=prev, chat=chat)


@pytest.fixture
def running():
    started = []

    def start(app):
        server = app.serve(port=0)
        t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        t.start()
        started.append((app, server, t))
        return server

    yield start
    for app, server, t in started:
        app.close()
        server.shutdown()
        server.server_close()
        t.join(5)


def _get(server, path):
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    return resp.status, body


def _first_event(server, name):
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    conn.request("GET", f"/{TOKEN}/stream?page={name}")
    resp = conn.getresponse()
    assert resp.status == 200
    assert resp.getheader("Content-Type") == "text/event-stream"
    line = resp.fp.readline()
    conn.close()
    assert line.startswith(b"data: ")
    return json.loads(line[6:])


def test_requests_without_token_404(tmp_path, running):
    app = _app(Clock(ny(2026, 12, 15, 10)))
    app.register(_page(tmp_path, "brief", "brief", _kept(ny(2026, 12, 15, 9)), ny(2026, 12, 15, 9)))
    server = running(app)
    for path in ("/", "/brief", "/stream?page=brief", "/wrong/brief", f"/{TOKEN}x/brief"):
        assert _get(server, path)[0] == 404
    status, body = _get(server, f"/{TOKEN}/brief")
    assert status == 200
    assert b"fragment" in body and f"/{TOKEN}/stream?page=brief".encode() in body
    assert f'"chat_url":"/{TOKEN}/chat?page=brief"'.encode() in body and b'id="chat-bar"' in body
    status, body = _get(server, f"/{TOKEN}/")
    assert status == 200 and b"brief" in body
    assert _get(server, f"/{TOKEN}/nope")[0] == 404


def test_binds_localhost_only():
    server = _app(Clock(ny(2026, 12, 15, 10))).serve(port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_port_taken_falls_back():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        taken = s.getsockname()[1]
        server = _app(Clock(ny(2026, 12, 15, 10))).serve(port=taken)
        try:
            assert server.server_address[1] not in (taken, 0)
        finally:
            server.server_close()


def test_session_tick_streams_derived(tmp_path, running):
    clk, fq = Clock(ny(2026, 12, 15, 10)), FakeQuotes()
    prev_calls = []
    app = _app(clk, fq, prev_calls=prev_calls)
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    app.register(_page(tmp_path, "market", "market", _indices(built), built))
    events = app.tick()
    assert set(fq.calls[0]) == {"AAPL", "MSFT", "VOO", "^GSPC", "XLK", "^TNX", "^IRX", "^VIX", "BTC-USD", "GC=F"}
    b, m = events["brief"], events["market"]
    assert b["phase"] == "session" and b["frozen"] is False and b["source"] == "delayed"
    assert "totals" in b["derived"] and set(b["quotes"]) == {"AAPL", "MSFT", "VOO"}
    assert m["derived"]["indices"][0]["last"] == 101.0
    # previous closes are fetched once per session date
    app.tick()
    assert len(prev_calls) == 1 and prev_calls[0][1] == built.date()
    # an open stream gets the latest event, then the next tick
    server = running(app)
    assert _first_event(server, "market")["derived"]["indices"][0]["last"] == 101.0


def test_off_session_polls_only_off_set(tmp_path):
    clk, fq = Clock(ny(2026, 12, 15, 17)), FakeQuotes()
    app = _app(clk, fq)
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    app.register(_page(tmp_path, "market", "market", _indices(built), built))
    events = app.tick()
    assert len(fq.calls) == 1
    assert set(fq.calls[0]) <= set(OFF_SESSION)
    assert set(fq.calls[0]) == {"^VIX", "BTC-USD", "GC=F"}
    assert "brief" not in events
    assert events["market"]["phase"] == "off"


def test_frozen_page_never_polled(tmp_path, running):
    clk, fq = Clock(ny(2026, 12, 15, 10)), FakeQuotes()
    app = _app(clk, fq)
    built = ny(2026, 12, 14, 15)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    assert app.tick() == {}
    assert fq.calls == []
    server = running(app)
    ev = _first_event(server, "brief")
    assert ev["frozen"] is True
    assert fq.calls == []
    assert app.connected() == 0


def test_token_lapse_flips_to_delayed(tmp_path):
    hubs = [Hub(150.0), Hub(None)]
    clk, fq = Clock(ny(2026, 12, 15, 10)), FakeQuotes()
    app = LiveApp(TOKEN, clk, quotes=fq, hub_loader=lambda: hubs.pop(0), prev_loader=lambda s, d: {})
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    assert app.tick()["brief"]["source"] == "live"
    ev = app.tick()["brief"]
    assert ev["source"] == "delayed"
    assert ev["quotes"]["AAPL"]["realtime"] is False


def test_weekend_off(tmp_path):
    clk, fq = Clock(ny(2026, 12, 19, 11)), FakeQuotes()
    app = _app(clk, fq)
    built = ny(2026, 12, 19, 10)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    assert app.tick() == {}
    assert fq.calls == []
    app.register(_page(tmp_path, "market", "market", _indices(built), built))
    events = app.tick()
    assert events["market"]["phase"] == "off" and "brief" not in events
    assert set(fq.calls[0]) <= set(OFF_SESSION)


def test_overnight_serves_until_idle(tmp_path):
    """From 20:00 to 04:00 New York nothing is polled, but the app keeps serving open pages."""
    clk, fq = Clock(ny(2026, 12, 15, 21)), FakeQuotes()
    app = _app(clk, fq)
    built = ny(2026, 12, 15, 20, 30)
    app.register(_page(tmp_path, "market", "market", _indices(built), built))
    assert app.tick() == {} and fq.calls == []
    assert not app.should_stop()
    q, first = app._subscribe("market")
    assert first["phase"] == "off"
    clk.t += timedelta(hours=2)
    assert not app.should_stop()          # a connected tab keeps it up overnight
    app._unsubscribe("market", q)
    clk.t += timedelta(minutes=29)
    assert not app.should_stop()
    clk.t += timedelta(minutes=1)
    assert app.should_stop()              # 30 idle minutes, as off-session by day


def test_idle_stop():
    clk = Clock(ny(2026, 12, 15, 17))
    app = _app(clk)
    assert not app.should_stop()
    clk.t += timedelta(minutes=29)
    assert not app.should_stop()
    clk.t += timedelta(minutes=1)
    assert app.should_stop()
    clk = Clock(ny(2026, 12, 15, 11))
    app = _app(clk)
    clk.t += timedelta(hours=2)
    assert not app.should_stop()


def test_run_overnight_exits_when_idle():
    clk = Clock(ny(2026, 12, 15, 20, 1))
    app = _app(clk)
    server = app.serve(port=0)
    t = threading.Thread(target=app.run, args=(server,))
    t.start()
    t.join(0.5)
    assert t.is_alive()                   # 20:00 no longer ends the app
    clk.t += timedelta(minutes=31)
    app._wake.set()
    t.join(5)
    assert not t.is_alive()


def test_register_replaces_page(tmp_path):
    clk = Clock(ny(2026, 12, 15, 10))
    app = _app(clk)
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built, aapl_units=10), built))
    first = app.tick()["brief"]["derived"]["totals"]["total_value"]
    app.register(_page(tmp_path, "brief", "brief", _kept(built, aapl_units=20), built))
    assert app.pages() == ["brief"]
    second = app.tick()["brief"]["derived"]["totals"]["total_value"]
    assert second == pytest.approx(first + 10 * 101.0)


def _post(server, path, body):
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, data


def test_register_route(tmp_path, running):
    clk = Clock(ny(2026, 12, 15, 10))
    app = _app(clk)
    server = running(app)
    built = ny(2026, 12, 15, 9)
    pg = _page(tmp_path, "market", "market", _indices(built), built)
    body = json.dumps({"name": "market", "kind": "market",
                       "fragment_path": str(pg.fragment_path), "input_path": str(pg.input_path)})
    assert _post(server, "/register", body)[0] == 404
    assert _post(server, f"/{TOKEN}/register", "x" * (srv.MAX_BODY + 1))[0] == 413
    missing = json.dumps({"name": "market", "kind": "market",
                          "fragment_path": str(tmp_path / "nope.html"), "input_path": str(pg.input_path)})
    assert _post(server, f"/{TOKEN}/register", missing)[0] == 400
    status, data = _post(server, f"/{TOKEN}/register", body)
    assert status == 200 and json.loads(data)["pages"] == ["market"]
    assert app._pages["market"].page.built_at == built


def test_idle_stream_sends_heartbeat_and_close_ends_it(tmp_path, running):
    clk = Clock(ny(2026, 12, 15, 10))
    app = _app(clk)
    app.heartbeat = 0.05
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    server = running(app)
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    conn.request("GET", f"/{TOKEN}/stream?page=brief")
    resp = conn.getresponse()
    assert resp.fp.readline() == b": ping\n"
    assert app.connected() == 1
    app.tick()
    line = resp.fp.readline()
    while line in (b"\n", b": ping\n"):
        line = resp.fp.readline()
    assert json.loads(line[6:])["phase"] == "session"
    app.close()
    assert resp.read() in (b"", b"\n")
    conn.close()


def _next_event(resp):
    line = resp.fp.readline()
    while line in (b"\n", b": ping\n"):
        line = resp.fp.readline()
    return json.loads(line[6:])


def test_brief_hears_the_close(tmp_path, running):
    clk, fq = Clock(ny(2026, 12, 15, 15, 59)), FakeQuotes()
    app = _app(clk, fq)
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    server = running(app)
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    conn.request("GET", f"/{TOKEN}/stream?page=brief")
    resp = conn.getresponse()
    assert resp.status == 200
    session = app.tick()["brief"]
    assert _next_event(resp)["phase"] == "session"
    clk.t = ny(2026, 12, 15, 17)
    calls = len(fq.calls)
    events = app.tick()
    assert len(fq.calls) == calls  # nothing polled for the brief
    ev = _next_event(resp)
    assert ev["phase"] == "off" and ev["t"] == clk.t.isoformat(timespec="seconds")
    assert ev["close"] == ny(2026, 12, 15, 16).isoformat(timespec="seconds")  # the page says which close its prices are from
    assert ev["derived"] == session["derived"] and ev["quotes"] == session["quotes"]
    assert events["brief"] == ev
    assert app.tick() == {}  # only once
    conn.close()
    # a tab opened after the close starts as off, with the last prices
    app._last["brief"] = session
    first = _first_event(server, "brief")
    assert first["phase"] == "off" and first["derived"] == session["derived"] and first["close"] == ev["close"]


def test_failed_previous_closes_are_retried_after_5_minutes(tmp_path):
    clk = Clock(ny(2026, 12, 15, 10))
    calls = []

    def prev(symbols, today):
        calls.append(list(symbols))
        if len(calls) == 1:
            raise OSError("yahoo down")
        return {s: 100.0 for s in symbols if s != "MSFT"}

    def quotes(symbols, hub, prev):
        return {s: {"price": 101.0, "previous_close": prev[s], "change_pct": 1.0, "source": "yahoo",
                    "realtime": False, "as_of": "2026-12-15T15:00:00+00:00"} for s in symbols if s in prev}

    app = LiveApp(TOKEN, clk, quotes=quotes, hub_loader=lambda: None, prev_loader=prev)
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "brief", "brief", _kept(built), built))
    assert app.tick()["brief"]["quotes"] == {}
    clk.t += timedelta(minutes=4)
    assert app.tick()["brief"]["quotes"] == {} and len(calls) == 1  # not yet
    clk.t += timedelta(minutes=1)
    ev = app.tick()["brief"]
    assert set(ev["quotes"]) == {"AAPL", "VOO"} and len(calls) == 2
    # only the symbol that did not come back is asked again, and not before another 5 minutes
    app.tick()
    assert len(calls) == 2
    clk.t += timedelta(minutes=5)
    app.tick()
    assert calls[-1] == ["MSFT"]


def test_reregister_sends_reload_to_open_streams(tmp_path, running):
    clk = Clock(ny(2026, 12, 15, 10))
    app = _app(clk)
    built = ny(2026, 12, 15, 9)
    assert app.register(_page(tmp_path, "brief", "brief", _kept(built), built)) == {"replaced": False, "connected": 0}
    server = running(app)
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    conn.request("GET", f"/{TOKEN}/stream?page=brief")
    resp = conn.getresponse()
    app.tick()
    assert _next_event(resp)["phase"] == "session"
    pg = _page(tmp_path, "brief", "brief", _kept(built, aapl_units=20), built)
    body = json.dumps({"name": "brief", "kind": "brief", "fragment_path": str(pg.fragment_path), "input_path": str(pg.input_path)})
    status, data = _post(server, f"/{TOKEN}/register", body)
    assert status == 200 and json.loads(data)["replaced"] is True and json.loads(data)["connected"] == 1
    assert _next_event(resp) == {"reload": True}
    conn.close()


# chat ----------------------------------------------------------------------


class FakeChat:
    """``ChatRunner`` stand-in: records calls and emits a scripted answer (or raises)."""

    def __init__(self, events=None, raises=None):
        self.events = events if events is not None else [
            {"type": "text", "text": "Because "}, {"type": "text", "text": "rates."}, {"type": "done", "mode": "session"}]
        self.raises = raises
        self.asked = []
        self.cancelled = []
        self.saved = {}

    def ask(self, page, question, card, chat_id, emit):
        self.asked.append((page, question, card, chat_id))
        if self.raises is not None:
            raise self.raises
        for ev in self.events:
            emit(ev)

    def cancel(self, name):
        self.cancelled.append(name)
        return True

    def chats(self, name):
        return [{"id": i} for n, i in self.saved if n == name]

    def chat(self, name, ident):
        return self.saved.get((name, ident))

    def delete(self, name, ident):
        return self.saved.pop((name, ident), None) is not None


def _origin(server):
    return f"http://127.0.0.1:{server.server_address[1]}"


def _chat(server, method, path, body=None, origin=None, ctype="application/json"):
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    headers = {"Origin": origin if origin is not None else _origin(server)}
    if ctype:
        headers["Content-Type"] = ctype
    data = json.dumps(body) if isinstance(body, dict) else body
    conn.request(method, path, body=data, headers=headers)
    resp = conn.getresponse()
    out = resp.read()
    conn.close()
    return resp.status, resp.getheader("Content-Type"), out


def _chat_app(tmp_path, chat):
    app = _app(Clock(ny(2026, 12, 15, 10)), chat=chat)
    built = ny(2026, 12, 15, 9)
    pg = _page(tmp_path, "market", "market", _indices(built), built)
    pg.fragment_path.write_text(
        '<main><section class="card" id="idx-card" data-live-card><h2>Indices &amp; rates</h2></section>'
        '<div class="card wide" id="pos-card"><p>x</p><h2 id="pos-h">Positioning</h2></div>'
        '<section class="card" id="no-title"><p>none</p></section></main>')
    pg.session_id, pg.session_cwd, pg.claude_path = "sess-1", "/work", "/bin/claude"
    app.register(pg)
    return app, pg


def test_chat_route_streams_events(tmp_path, running):
    chat = FakeChat()
    app, pg = _chat_app(tmp_path, chat)
    server = running(app)
    status, ctype, data = _chat(server, "POST", f"/{TOKEN}/chat?page=market",
                                {"question": "why?", "card": None, "chat": "chat-0001"})
    assert status == 200 and ctype == "text/event-stream"
    lines = [ln for ln in data.decode().split("\n\n") if ln]
    assert all(ln.startswith("data: ") for ln in lines)
    events = [json.loads(ln[6:]) for ln in lines]
    assert events == chat.events
    page, question, card, chat_id = chat.asked[0]
    assert (question, card, chat_id) == ("why?", None, "chat-0001")
    assert page.name == "market" and page.built_at == pg.built_at.isoformat()
    assert (page.session_id, page.session_cwd, page.claude_path) == ("sess-1", "/work", "/bin/claude")
    assert page.input_paths == [str(pg.fragment_path), str(pg.input_path)]
    assert page.card_titles == {"idx-card": "Indices & rates", "pos-card": "Positioning"}


def test_chat_route_turns_a_failure_into_an_error_event(tmp_path, running):
    class Boom(FakeChat):
        def ask(self, page, question, card, chat_id, emit):
            emit({"type": "text", "text": "half"})
            raise RuntimeError("kaput")

    app, _ = _chat_app(tmp_path, Boom())
    server = running(app)
    status, _, data = _chat(server, "POST", f"/{TOKEN}/chat?page=market", {"question": "q", "card": "idx-card"})
    events = [json.loads(ln[6:]) for ln in data.decode().split("\n\n") if ln]
    assert status == 200 and events[0] == {"type": "text", "text": "half"}
    assert events[-1]["type"] == "error" and events[-1]["message"]
    app.chat = FakeChat(raises=RuntimeError("before anything"))
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", {"question": "q"})[0] == 500


def test_chat_route_guards(tmp_path, running):
    from second_opinion.live.chat import Busy

    chat = FakeChat()
    app, _ = _chat_app(tmp_path, chat)
    server = running(app)
    ok = {"question": "why?", "card": None, "chat": "chat-0001"}
    assert _chat(server, "POST", "/chat?page=market", ok)[0] == 404
    assert _chat(server, "POST", f"/{TOKEN}x/chat?page=market", ok)[0] == 404
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=nope", ok)[0] == 404
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", ok, origin="http://evil.example")[0] == 403
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", ok,
                 origin=f"http://localhost:{server.server_address[1]}")[0] == 403
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", ok, ctype="text/plain")[0] == 403
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", ok, ctype=None)[0] == 403
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", {**ok, "question": "x" * 4001})[0] == 413
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", {**ok, "question": ""})[0] == 400
    for bad in (7, "short", "../../etc/passwd"):
        assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", {**ok, "chat": bad})[0] == 400
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", "not json")[0] == 400
    assert chat.asked == []
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", {**ok, "question": "x" * 4000})[0] == 200
    chat.raises = Busy("market")
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", ok)[0] == 409
    assert _chat(server, "DELETE", f"/{TOKEN}/chat?page=market", origin="http://evil.example")[0] == 403
    assert chat.cancelled == []
    status, _, data = _chat(server, "DELETE", f"/{TOKEN}/chat?page=market")
    assert status == 200 and json.loads(data)["ok"] is True
    assert chat.cancelled == ["market"]
    assert _chat(server, "DELETE", f"/{TOKEN}/chat?page=nope")[0] == 404


def test_register_with_session_fields_and_replace_stops_the_running_question(tmp_path, running):
    chat = FakeChat()
    app = _app(Clock(ny(2026, 12, 15, 10)), chat=chat)
    server = running(app)
    built = ny(2026, 12, 15, 9)
    pg = _page(tmp_path, "market", "market", _indices(built), built)
    body = {"name": "market", "kind": "market", "fragment_path": str(pg.fragment_path),
            "input_path": str(pg.input_path), "session_id": "sess-9", "session_cwd": "/proj",
            "claude_path": "/usr/local/bin/claude"}
    assert _post(server, f"/{TOKEN}/register", json.dumps(body))[0] == 200
    got = app._pages["market"].page
    assert (got.session_id, got.session_cwd, got.claude_path) == ("sess-9", "/proj", "/usr/local/bin/claude")
    assert chat.cancelled == []
    bare = {k: body[k] for k in ("name", "kind", "fragment_path", "input_path")}
    assert _post(server, f"/{TOKEN}/register", json.dumps(bare))[0] == 200
    assert chat.cancelled == ["market"]   # the replaced page's running question stops
    assert app._pages["market"].page.session_id is None
    assert _post(server, f"/{TOKEN}/register", json.dumps({**body, "session_id": 7}))[0] == 400


def test_register_keeps_the_sessions_aws_sign_in_for_its_chat(tmp_path, running):
    chat = FakeChat()
    app = _app(Clock(ny(2026, 12, 15, 10)), chat=chat)
    server = running(app)
    built = ny(2026, 12, 15, 9)
    pg = _page(tmp_path, "market", "market", _indices(built), built)
    body = {"name": "market", "kind": "market", "fragment_path": str(pg.fragment_path),
            "input_path": str(pg.input_path)}
    aws = {"CLAUDE_CODE_USE_BEDROCK": "1", "AWS_PROFILE": "dev", "AWS_SECRET_ACCESS_KEY": "hush"}
    sent = {**body, "aws_env": {**aws, "PATH": "/evil"}}
    assert _post(server, f"/{TOKEN}/register", json.dumps(sent))[0] == 200
    page = app._pages["market"].page
    assert page.aws_env == aws and "hush" not in repr(page)
    assert _chat(server, "POST", f"/{TOKEN}/chat?page=market", {"question": "Why?"})[0] == 200
    asked = chat.asked[0][0]
    assert asked.aws_env == aws and "hush" not in repr(asked)
    for bad in ("x", {"AWS_PROFILE": 7}):
        assert _post(server, f"/{TOKEN}/register", json.dumps({**body, "aws_env": bad}))[0] == 400
    assert _post(server, f"/{TOKEN}/register", json.dumps(body))[0] == 200
    assert app._pages["market"].page.aws_env == {}


def test_past_chats_are_listed_read_and_deleted(tmp_path, running):
    chat = FakeChat()
    app, _ = _chat_app(tmp_path, chat)
    server = running(app)
    chat.saved = {("market", "chat-0001"): {"id": "chat-0001", "msgs": [{"q": "why?"}]}}
    url = f"/{TOKEN}/chat?page=market"
    status, ctype, data = _chat(server, "GET", url)
    assert status == 200 and ctype == "application/json" and json.loads(data) == {"chats": [{"id": "chat-0001"}]}
    assert json.loads(_chat(server, "GET", url + "&id=chat-0001")[2])["msgs"] == [{"q": "why?"}]
    assert _chat(server, "GET", url + "&id=chat-0002")[0] == 404
    assert _chat(server, "GET", f"/{TOKEN}/chat?page=nope")[0] == 404
    assert _chat(server, "GET", f"/{TOKEN}x/chat?page=market")[0] == 404
    assert _chat(server, "DELETE", url + "&id=chat-0001", origin="http://evil.example")[0] == 403
    assert chat.saved
    assert _chat(server, "DELETE", url + "&id=chat-0001")[0] == 200
    assert chat.saved == {} and chat.cancelled == []
    assert _chat(server, "DELETE", url + "&id=chat-0001")[0] == 404


def test_chat_is_a_reserved_page_name(tmp_path):
    app = _app(Clock(ny(2026, 12, 15, 10)), chat=FakeChat())
    built = ny(2026, 12, 15, 9)
    with pytest.raises(ValueError):
        app.register(_page(tmp_path, "chat", "market", _indices(built), built))


def test_default_chat_runner_keeps_sessions_in_the_live_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path / "data"))
    app = LiveApp(TOKEN, Clock(ny(2026, 12, 15, 10)))
    assert app.chat.store.folder == tmp_path / "data" / "live" / "chats"


def test_a_restart_and_a_newer_build_keep_past_chats(tmp_path, monkeypatch):
    from second_opinion.live.chat import ChatStore

    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path / "data"))
    old = ny(2026, 12, 14, 9).isoformat()
    ChatStore(tmp_path / "data" / "live" / "chats").put(
        "market", {"id": "chat-0001", "build": old, "session": "sess-old", "msgs": [{"q": "why?"}]})
    app = LiveApp(TOKEN, Clock(ny(2026, 12, 15, 10)), quotes=FakeQuotes(), hub_loader=lambda: None,
                  prev_loader=lambda s, t: {})
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "market", "market", _indices(built), built))
    (kept,) = app.chat.chats("market")
    assert (kept["id"], kept["title"], kept["build"]) == ("chat-0001", "why?", old)


def test_card_titles_name_the_headline_card_that_has_no_h2() -> None:
    from second_opinion.live.server import card_titles
    frag = ('<section class="card summary-card" id="summary-card"><div><p class="summary-head">S&amp;P rose</p></div></section>'
            '<section class="card" id="pos-card"><h2>Positioning</h2></section>')
    assert card_titles(frag) == {"summary-card": "Headline analysis", "pos-card": "Positioning"}


# generic pages: any rendered page, chat always, raw quotes for the symbols it names ------------------
def _generic(tmp_path, name, symbols=(), built_at=None, with_input=True):
    frag = tmp_path / f"{name}.html"
    frag.write_text(f"<main><section class='card' id='val-card'><h2>Fair value</h2></section>{name}</main>")
    inp = None
    if with_input:
        inp = tmp_path / f"{name}.json"
        inp.write_text(json.dumps({"symbol": "AAPL"}))
    return Page(name, frag, "page", inp, built_at or ny(2026, 12, 15, 9), symbols=list(symbols))


def test_generic_page_ticks_its_symbols(tmp_path):
    app = _app(Clock(ny(2026, 12, 15, 10)))
    app.register(_generic(tmp_path, "valuation-aapl", ["AAPL"]))
    ev = app.tick()["valuation-aapl"]
    assert ev["phase"] == "session" and set(ev["quotes"]) == {"AAPL"}
    assert ev["derived"] == {"quotes": ev["quotes"]} and ev["quotes"]["AAPL"]["price"] == 101.0


def test_generic_page_off_session_polls_nothing(tmp_path):
    fq = FakeQuotes()
    app = _app(Clock(ny(2026, 12, 15, 17)), fq)
    app.register(_generic(tmp_path, "trading-aapl", ["AAPL"]))
    assert "trading-aapl" not in app.tick() and fq.calls == []


def test_shared_symbol_polled_once(tmp_path):
    fq = FakeQuotes()
    app = _app(Clock(ny(2026, 12, 15, 10)), fq)
    built = ny(2026, 12, 15, 9)
    app.register(_page(tmp_path, "market", "market", _indices(built), built))
    app.register(_generic(tmp_path, "options-spx", ["^GSPC"]))
    app.tick()
    assert fq.calls[0].count("^GSPC") == 1


def test_generic_page_without_symbols_serves_and_chats(tmp_path, running):
    chat = FakeChat()
    app = _app(Clock(ny(2026, 12, 15, 10)), chat=chat)
    pg = _generic(tmp_path, "retirement", with_input=False)
    app.register(pg)
    assert app.tick() == {}
    server = running(app)
    status, body = _get(server, f"/{TOKEN}/retirement")
    assert status == 200 and b'id="chat-bar"' in body and b"retirement" in body
    status, _, _ = _chat(server, "POST", f"/{TOKEN}/chat?page=retirement", {"question": "what?", "card": "val-card"})
    assert status == 200
    page, _, card, _ = chat.asked[0]
    assert page.input_paths == [str(pg.fragment_path)] and page.card_titles == {"val-card": "Fair value"}
    assert _first_event(server, "retirement")["phase"] == "session"


def test_generic_page_from_earlier_day_keeps_chat(tmp_path, running):
    chat = FakeChat()
    app = _app(Clock(ny(2026, 12, 16, 10)), chat=chat)
    app.register(_generic(tmp_path, "valuation-aapl", ["AAPL"], built_at=ny(2026, 12, 15, 9)))
    server = running(app)
    assert _first_event(server, "valuation-aapl")["frozen"] is True
    status, _, _ = _chat(server, "POST", f"/{TOKEN}/chat?page=valuation-aapl", {"question": "why?"})
    assert status == 200 and chat.asked


def test_register_route_generic_page(tmp_path, running):
    app = _app(Clock(ny(2026, 12, 15, 10)))
    server = running(app)
    pg = _generic(tmp_path, "valuation-aapl")
    body = {"name": "valuation-aapl", "kind": "page", "fragment_path": str(pg.fragment_path),
            "input_path": str(pg.input_path), "symbols": ["AAPL", "MSFT"]}
    status, data = _post(server, f"/{TOKEN}/register", json.dumps(body))
    assert status == 200 and json.loads(data)["pages"] == ["valuation-aapl"]
    entry = app._pages["valuation-aapl"]
    assert entry.symbols == ["AAPL", "MSFT"] and entry.page.built_at.tzinfo is not None
    del body["input_path"]
    body["name"] = "spending"
    body["symbols"] = []
    assert _post(server, f"/{TOKEN}/register", json.dumps(body))[0] == 200
    for bad in ({"symbols": "AAPL"}, {"symbols": ["bad symbol!"]}, {"kind": "nope"}):
        assert _post(server, f"/{TOKEN}/register", json.dumps({**body, **bad}))[0] == 400


def test_generic_page_input_need_not_be_json(tmp_path) -> None:
    """A generic page's input is read only by chat, as text; a non-JSON file must not refuse the page."""
    from second_opinion.live import server
    frag = tmp_path / "f.html"; frag.write_text("<main>x</main>")
    inp = tmp_path / "notes.md"; inp.write_text("# not json")
    from datetime import datetime, timezone
    page = server.Page(name="notes", kind="page", fragment_path=frag, input_path=inp, built_at=datetime.now(timezone.utc))
    assert server._load(page).page.name == "notes"


def test_binding_does_no_reverse_dns(monkeypatch) -> None:
    """HTTPServer.server_bind looks up 127.0.0.1's name, which stalls for seconds on some hosts (macOS CI)."""
    import socket
    from second_opinion.live import server

    def no_dns(*a, **k):
        raise AssertionError("reverse DNS lookup on bind")

    monkeypatch.setattr(socket, "getfqdn", no_dns)
    srv = server._Server(("127.0.0.1", 0), server.BaseHTTPRequestHandler)
    try:
        assert srv.server_port > 0 and srv.server_name == "127.0.0.1"
    finally:
        srv.server_close()
