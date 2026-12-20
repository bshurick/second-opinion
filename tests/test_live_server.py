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


def _app(now, quotes=None, hub=None, prev_calls=None):
    def prev(symbols, today):
        if prev_calls is not None:
            prev_calls.append((list(symbols), today))
        return {s: 100.0 for s in symbols}

    return LiveApp(TOKEN, now, quotes=quotes or FakeQuotes(), hub_loader=lambda: hub, prev_loader=prev)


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


def test_stop_at_20_and_idle():
    clk = Clock(ny(2026, 12, 15, 20))
    assert _app(clk).should_stop()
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


def test_run_exits_at_stop_time():
    app = _app(Clock(ny(2026, 12, 15, 20, 1)))
    server = app.serve(port=0)
    t = threading.Thread(target=app.run, args=(server,))
    t.start()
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
