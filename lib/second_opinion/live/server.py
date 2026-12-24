"""Local quote server for live pages: serves registered pages and streams ticks over server-sent events.

One poller thread shared by every open page polls the union of symbols they need (15 s in the
US session, 60 s outside it for the off-session set only). Binds 127.0.0.1; every route sits
under a random token path segment and anything else gets 404.
"""
from __future__ import annotations

import hmac
import html
import json
import logging
import queue
import re
import socketserver
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Literal
from urllib.parse import parse_qs, urlsplit

from second_opinion import config, market
from second_opinion import page as page_mod
from second_opinion.brokers import router
from second_opinion.live import clock, derive
from second_opinion.live.chat import CHAT_ID, Busy, ChatPage, ChatRunner, ChatStore, aws_env

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SESSION_EVERY = 15  # seconds between polls in the session
OFF_EVERY = 60  # seconds between polls outside it
IDLE_LIMIT = timedelta(minutes=30)
PREV_RETRY = timedelta(minutes=5)  # a symbol whose previous close did not come back is asked again after this
HEARTBEAT = 25  # seconds between ": ping" comment lines on an idle stream
MAX_BODY = 64 * 1024
OFF_SESSION = ("BTC-USD", "DX-Y.NYB", "GC=F", "CL=F", "^VIX", "^VIX3M")
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_RESERVED = {"stream", "register", "chat"}
MAX_QUESTION = 4000  # characters in one chat question
_CARD_TAG = re.compile(r"<(?:section|div)\b([^>]*)>", re.I)
_CARD_CLASS = re.compile(r"""\bclass\s*=\s*["']card(?:\s[^"']*)?["']""", re.I)
_CARD_ID = re.compile(r"""\bid\s*=\s*["']([^"']+)["']""", re.I)
_H2 = re.compile(r"<h2\b[^>]*>(.*?)</h2>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")


@dataclass
class Page:
    name: str
    fragment_path: Path
    kind: Literal["market", "brief", "page"]
    input_path: Path | None  # None only for a "page" page with no data file
    built_at: datetime
    session_id: str | None = None  # the Claude Code session that built the page
    session_cwd: str | None = None  # that session's working directory
    claude_path: str | None = None  # the claude CLI that session ran
    aws_env: dict[str, str] = field(default_factory=dict, repr=False)  # that session's AWS sign-in; in memory only
    symbols: list[str] = field(default_factory=list)  # a "page" page's symbols to tick; market and brief derive theirs


def card_titles(fragment: str) -> dict[str, str]:
    """Each card's id mapped to its first <h2> title, as plain text, or its name in CHAT_NAMED_CARDS."""
    cards = [(m, _CARD_ID.search(m.group(1))) for m in _CARD_TAG.finditer(fragment)
             if _CARD_CLASS.search(m.group(1))]
    out: dict[str, str] = {}
    for i, (m, ident) in enumerate(cards):
        if ident is None:
            continue
        end = cards[i + 1][0].start() if i + 1 < len(cards) else len(fragment)
        h2 = _H2.search(fragment, m.end(), end)
        title = " ".join(html.unescape(_TAG.sub("", h2.group(1))).split()) if h2 else ""
        title = title or page_mod.CHAT_NAMED_CARDS.get(ident.group(1), "")
        if title:
            out.setdefault(ident.group(1), title)
    return out


def _parse_time(value: Any) -> datetime:
    t = datetime.fromisoformat(str(value))
    if t.tzinfo is None:
        raise ValueError(f"built_at must carry a time zone: {value!r}")
    return t


def page_from_input(name: str, kind: str, fragment_path: str | Path, input_path: str | Path) -> Page:
    """A Page whose ``built_at`` comes from its input: the kept ``built_at`` (brief) or ``as_of`` (market)."""
    data = json.loads(Path(input_path).read_text(encoding="utf-8"))
    stamp = data.get("built_at") if kind == "brief" else data.get("as_of")
    return Page(name, Path(fragment_path), kind, Path(input_path), _parse_time(stamp))  # type: ignore[arg-type]


@dataclass
class _Entry:
    page: Page
    data: dict
    symbols: list[str]
    base: dict


def _unique(items) -> list[str]:
    return list(dict.fromkeys(s for s in items if s))


KINDS = ("market", "brief", "page")
_SYMBOL = re.compile(r"^[A-Za-z0-9^=._-]{1,15}$")
MAX_SYMBOLS = 50
GENERIC_RERUN = "the skill that built it"


def _load(page: Page) -> _Entry:
    if page.kind not in KINDS:
        raise ValueError(f"unknown page kind: {page.kind!r}")
    if not _NAME.match(page.name) or page.name in _RESERVED:
        raise ValueError(f"bad page name: {page.name!r}")
    if page.built_at.tzinfo is None:
        raise ValueError("built_at must carry a time zone")
    if page.kind == "page":
        bad = [s for s in page.symbols if not isinstance(s, str) or not _SYMBOL.match(s)]
        if bad or len(page.symbols) > MAX_SYMBOLS:
            raise ValueError(f"symbols must be up to {MAX_SYMBOLS} ticker strings, got {bad or len(page.symbols)}")
        # a generic page's input is read only by chat, as text: it need not be JSON
        return _Entry(page, {}, _unique(page.symbols), {})
    data = json.loads(Path(page.input_path).read_text(encoding="utf-8"))
    if page.kind == "brief":
        return _Entry(page, data, derive.brief_symbols(data), {})
    syms = _unique(r.get("symbol") for r in derive._rows(data) if isinstance(r, dict))
    return _Entry(page, data, syms, derive.market_base(data))


class LiveApp:
    def __init__(
        self,
        token: str,
        now: Callable[[], datetime],
        quotes: Callable[[list[str], Any, dict], dict] = market.live_quotes,
        hub_loader: Callable[[], Any] = router.try_load,
        prev_loader: Callable[..., dict] = market.previous_closes,
        chat: ChatRunner | None = None,
    ):
        self.token = token
        self.now = now
        self.quotes = quotes
        self.hub_loader = hub_loader
        self.prev_loader = prev_loader
        self.chat = chat if chat is not None else ChatRunner(ChatStore(config.data_dir() / "live" / "chats"))
        self.heartbeat = HEARTBEAT
        self._lock = threading.Lock()
        self._pages: dict[str, _Entry] = {}
        self._last: dict[str, dict] = {}
        self._subs: dict[str, set[queue.Queue]] = {}
        self._cache: dict[str, dict] = {}
        self._cache_date = None
        self._prev: dict[str, float] = {}
        self._prev_tried: dict[str, datetime] = {}
        self._prev_date = None
        self._idle_since = now()
        self._wake = threading.Event()
        self._closed = threading.Event()

    # pages -------------------------------------------------------------
    def register(self, page: Page) -> dict:
        """Add or replace a page. A replaced page's open streams get ``{"reload": true}`` so its tabs load the new build.

        A replaced page's running question stops. Its chats are kept: each records the build it is about.

        Returns ``{"replaced": bool, "connected": <open streams on that page before the reload>}``.
        """
        entry = _load(page)
        with self._lock:
            replaced = page.name in self._pages
            self._pages[page.name] = entry
            self._last.pop(page.name, None)
            subs = self._subs.get(page.name, ())
            if replaced:
                for q in subs:
                    q.put({"reload": True})
            connected = len(subs)
        if replaced:
            self.chat.cancel(page.name)
        self._wake.set()
        return {"replaced": replaced, "connected": connected}

    def pages(self) -> list[str]:
        with self._lock:
            return sorted(self._pages)

    def _frozen(self, page: Page, today) -> bool:
        return clock.session_date(page.built_at) < today

    # polling -----------------------------------------------------------
    def _prev_for(self, symbols: list[str], today, now: datetime) -> dict[str, float]:
        """Previous closes, fetched once per session date; a symbol that did not come back is retried after PREV_RETRY."""
        if self._prev_date != today:
            self._prev, self._prev_tried, self._prev_date = {}, {}, today
        missing = [
            s for s in symbols
            if s not in self._prev and (s not in self._prev_tried or now - self._prev_tried[s] >= PREV_RETRY)
        ]
        if missing:
            for s in missing:
                self._prev_tried[s] = now
            try:
                self._prev.update(self.prev_loader(missing, today) or {})
            except Exception:
                log.exception("previous closes failed")
        return dict(self._prev)

    def _hub(self):
        try:
            return self.hub_loader()
        except Exception:
            log.exception("hub load failed")
            return None

    def tick(self) -> dict[str, dict]:
        """One poll. Returns the event published to each page that got one."""
        now = self.now()
        ph = clock.phase(now)
        if ph == "stop":
            return {}
        today = clock.session_date(now)
        stamp = now.isoformat(timespec="seconds")
        with self._lock:
            entries = [e for e in self._pages.values() if not self._frozen(e.page, today)]
            # pages not polled now still hear that the session ended, once, with their last prices
            closing = {
                e.page.name: {**last, "t": stamp, "phase": "off"}
                for e in entries
                if ph == "off" and (last := self._last.get(e.page.name)) and last.get("phase") == "session"
            }
        if ph == "off":
            entries = [e for e in entries if e.page.kind == "market"]
        polled = {
            e.page.name: e.symbols if ph == "session" else [s for s in e.symbols if s in OFF_SESSION]
            for e in entries
        }
        union = _unique(s for syms in polled.values() for s in syms)
        if not union:
            self._publish(closing)
            return closing
        prev = self._prev_for(union, today, now)
        try:
            fresh = self.quotes(union, self._hub(), prev) or {}
        except Exception:
            log.exception("quote poll failed")
            fresh = {}
        with self._lock:
            if self._cache_date != today:
                self._cache, self._cache_date = {}, today
            self._cache.update(fresh)
            cache = dict(self._cache)
        events: dict[str, dict] = dict(closing)
        for e in entries:
            page_q = {s: cache[s] for s in e.symbols if s in cache}
            try:
                if e.page.kind == "page":
                    derived = {"quotes": page_q}
                elif e.page.kind == "brief":
                    derived = derive.brief_derived(e.data, page_q)
                else:
                    derived = derive.market_derived(e.data, e.base, page_q)
            except Exception:
                log.exception("derive failed for %s", e.page.name)
                continue
            realtime = any((fresh.get(s) or {}).get("realtime") for s in polled[e.page.name])
            events[e.page.name] = {
                "t": stamp, "phase": ph, "frozen": False,
                "source": "live" if realtime else "delayed",
                "quotes": page_q, "derived": derived,
            }
        self._publish(events)
        return events

    def _with_close(self, ev: dict | None, now: datetime) -> dict | None:
        """An off-session event names the close its prices are from."""
        if ev is None or ev.get("phase") != "off":
            return ev
        return {**ev, "close": clock.last_close(now).isoformat(timespec="seconds")}

    def _publish(self, events: dict[str, dict]) -> None:
        now = self.now()
        for k in list(events):   # in place: tick() returns the same dict it publishes
            events[k] = self._with_close(events[k], now)
        with self._lock:
            for name, ev in events.items():
                if name not in self._pages:
                    continue
                self._last[name] = ev
                for q in self._subs.get(name, ()):
                    q.put(ev)

    # streams -----------------------------------------------------------
    def _subscribe(self, name: str):
        """(queue, first event) for a new stream, or None for an unknown page."""
        now = self.now()
        with self._lock:
            entry = self._pages.get(name)
            if entry is None:
                return None
            if entry.page.kind == "page" and not entry.symbols:   # nothing live: the page is served for its chat
                q: queue.Queue = queue.Queue()
                self._subs.setdefault(name, set()).add(q)
                return q, {"t": now.isoformat(timespec="seconds"), "phase": clock.phase(now), "static": True,
                           "frozen": False, "source": "delayed", "quotes": {}, "derived": {}}
            if self._frozen(entry.page, clock.session_date(now)):
                first = {"t": now.isoformat(timespec="seconds"), "phase": "off", "frozen": True,
                         "source": "delayed", "quotes": {}, "derived": {}}
                return None, first
            first = self._last.get(name)
            off = clock.phase(now) != "session"
            if first is not None and off and first.get("phase") == "session":
                first = {**first, "t": now.isoformat(timespec="seconds"), "phase": "off"}
            if first is None and off:
                first = {"t": now.isoformat(timespec="seconds"), "phase": "off", "frozen": False,
                         "source": "delayed", "quotes": {}, "derived": {}}
            q: queue.Queue = queue.Queue()
            self._subs.setdefault(name, set()).add(q)
            return q, self._with_close(first, now)

    def _unsubscribe(self, name: str, q: queue.Queue) -> None:
        with self._lock:
            subs = self._subs.get(name)
            if subs is not None:
                subs.discard(q)
                if not subs:
                    del self._subs[name]
            if not self._subs:
                self._idle_since = self.now()

    def connected(self) -> int:
        with self._lock:
            return sum(len(s) for s in self._subs.values())

    # lifetime ----------------------------------------------------------
    def should_stop(self) -> bool:
        now = self.now()
        ph = clock.phase(now)
        with self._lock:
            if ph == "session" or self._subs:
                self._idle_since = now
                return False
            return now - self._idle_since >= IDLE_LIMIT

    def close(self) -> None:
        """End every open stream and the poller."""
        self._closed.set()
        self._wake.set()
        with self._lock:
            for subs in self._subs.values():
                for q in subs:
                    q.put(None)

    def _poll_loop(self, server: ThreadingHTTPServer) -> None:
        while not self._closed.is_set():
            if self.should_stop():
                break
            try:
                self.tick()
            except Exception:
                log.exception("tick failed")
            every = SESSION_EVERY if clock.phase(self.now()) == "session" else OFF_EVERY
            self._wake.wait(every)
            self._wake.clear()
        server.shutdown()

    def serve(self, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
        """A bound (not yet running) server on 127.0.0.1; a free port when ``port`` is taken."""
        handler = _handler(self)
        try:
            return _Server((HOST, port), handler)
        except OSError:
            return _Server((HOST, 0), handler)

    def run(self, server: ThreadingHTTPServer) -> None:
        """Serve with the poller until ``should_stop`` (30 idle minutes outside the session, overnight included)."""
        poller = threading.Thread(target=self._poll_loop, args=(server,), name="live-poller", daemon=True)
        poller.start()
        try:
            server.serve_forever(poll_interval=0.5)
        finally:
            self.close()
            poller.join()
            server.server_close()


def _named_page(body: dict) -> Page:
    """A market or brief page from a register body."""
    fragment, inp = Path(body["fragment_path"]), Path(body["input_path"])
    if not fragment.is_file() or not inp.is_file():
        raise ValueError("paths must be existing files")
    if body.get("built_at"):
        return Page(body["name"], fragment, body["kind"], inp, _parse_time(body["built_at"]))
    return page_from_input(body["name"], body["kind"], fragment, inp)


def _generic_page(body: dict, now: datetime) -> Page:
    """A "page" page from a register body: optional input_path and symbols; built_at defaults to now."""
    fragment = Path(body["fragment_path"])
    inp = Path(body["input_path"]) if body.get("input_path") else None
    if not fragment.is_file() or (inp is not None and not inp.is_file()):
        raise ValueError("paths must be existing files")
    symbols = body.get("symbols") or []
    if not isinstance(symbols, list):
        raise ValueError("symbols must be a list")
    built = _parse_time(body["built_at"]) if body.get("built_at") else now
    return Page(body["name"], fragment, "page", inp, built, symbols=list(symbols))


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # HTTPServer.server_bind names the host with socket.getfqdn, a reverse DNS lookup that can
        # stall for many seconds (it did on the macOS CI runners); the name is only 127.0.0.1
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = str(self.server_address[0]), int(self.server_address[1])


def _handler(app: LiveApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SecondOpinionLive"

        def log_message(self, fmt, *args):  # quiet
            log.debug(fmt, *args)

        def _route(self) -> tuple[str, dict] | None:
            parts = urlsplit(self.path)
            seg = parts.path.split("/")
            if len(seg) < 3 or seg[0] != "" or not hmac.compare_digest(seg[1].encode(), app.token.encode()):
                return None
            return "/".join(seg[2:]), parse_qs(parts.query)

        def _send(self, code: int, body: str, ctype: str = "text/plain; charset=utf-8") -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _not_found(self) -> None:
            self._send(404, "not found")

        def do_GET(self):
            r = self._route()
            if r is None:
                return self._not_found()
            rest, query = r
            if rest == "":
                return self._index()
            if rest == "stream":
                return self._stream((query.get("page") or [""])[0])
            if rest == "chat":
                return self._past_chats(query)
            with app._lock:
                entry = app._pages.get(rest)
            if entry is None:
                return self._not_found()
            return self._page(entry)

        def _index(self) -> None:
            items = "".join(
                f'<li><a href="/{app.token}/{n}">{html.escape(n)}</a></li>' for n in app.pages()
            )
            self._send(200, f"<!DOCTYPE html><title>Live pages</title><ul>{items}</ul>", "text/html; charset=utf-8")

        def _page(self, entry: _Entry) -> None:
            p = entry.page
            try:
                fragment = Path(p.fragment_path).read_text(encoding="utf-8")
            except OSError:
                return self._not_found()
            holdings = entry.data.get("built_at") if p.kind == "brief" else None
            generic = p.kind == "page"
            doc = page_mod.live_document(
                fragment, stream_url=f"/{app.token}/stream?page={p.name}",
                built_at=p.built_at.isoformat(), holdings_as_of=holdings, every=SESSION_EVERY,
                chat_url=f"/{app.token}/chat?page={p.name}",
                arrange=not generic, rerun=GENERIC_RERUN if generic else None,
            )
            self._send(200, doc, "text/html; charset=utf-8")

        def _stream(self, name: str) -> None:
            sub = app._subscribe(name)
            if sub is None:
                return self._not_found()
            q, first = sub
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if first is not None:
                    self._event(first)
                while q is not None:
                    try:
                        ev = q.get(timeout=app.heartbeat)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue
                    if ev is None:
                        break
                    self._event(ev)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                if q is not None:
                    app._unsubscribe(name, q)

        def _event(self, ev: dict) -> None:
            self.wfile.write(b"data: " + json.dumps(ev, separators=(",", ":")).encode() + b"\n\n")
            self.wfile.flush()

        def do_POST(self):
            r = self._route()
            if r is not None and r[0] == "chat":
                return self._chat((r[1].get("page") or [""])[0])
            if r is None or r[0] != "register":
                return self._not_found()
            try:
                length = int(self.headers.get("Content-Length") or "")
            except ValueError:
                return self._send(411, "length required")
            if length < 0 or length > MAX_BODY:
                return self._send(413, "body too large")
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if body.get("kind") == "page":
                    pg = _generic_page(body, app.now())
                else:
                    pg = _named_page(body)
                for key in ("session_id", "session_cwd", "claude_path"):
                    value = body.get(key)
                    if value is not None and not isinstance(value, str):
                        raise ValueError(f"{key} must be a string")
                    setattr(pg, key, value or None)
                aws = body.get("aws_env") or {}
                if not isinstance(aws, dict) or not all(isinstance(v, str) for v in aws.values()):
                    raise ValueError("aws_env must map names to strings")
                pg.aws_env = aws_env(aws)
                result = app.register(pg)
            except (KeyError, TypeError, ValueError, OSError) as exc:
                return self._send(400, f"bad page: {exc}")
            self._send(200, json.dumps({"ok": True, "pages": app.pages(), **result}), "application/json")

        # chat --------------------------------------------------------------
        def _chat_entry(self, name: str) -> _Entry | None:
            """The page a chat request names, after the origin and type checks; None when a reply was sent."""
            with app._lock:
                entry = app._pages.get(name)
            if entry is None:
                self._not_found()
                return None
            origin = self.headers.get("Origin") or ""
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if origin != f"http://{HOST}:{self.server.server_address[1]}" or ctype != "application/json":
                self._send(403, "forbidden")
                return None
            return entry

        def _past_chats(self, query: dict) -> None:
            """The page's saved chats, or with ``id`` the messages of one."""
            name, ident = ((query.get(k) or [""])[0] for k in ("page", "id"))
            with app._lock:
                known = name in app._pages
            found = known and (app.chat.chat(name, ident) if ident else {"chats": app.chat.chats(name)})
            if not found:
                return self._not_found()
            self._send(200, json.dumps(found), "application/json")

        def _chat(self, name: str) -> None:
            entry = self._chat_entry(name)
            if entry is None:
                return
            try:
                length = int(self.headers.get("Content-Length") or "")
            except ValueError:
                return self._send(411, "length required")
            if length < 0 or length > MAX_BODY:
                return self._send(413, "body too large")
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                question, card, chat_id = body["question"], body.get("card"), body.get("chat")
                if not isinstance(question, str) or not question.strip():
                    raise ValueError("question must be a non-empty string")
                if card is not None and not isinstance(card, str):
                    raise ValueError("card must be a string or null")
                if chat_id is not None and not (isinstance(chat_id, str) and CHAT_ID.match(chat_id)):
                    raise ValueError("chat must be 8 to 64 letters, digits or hyphens")
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                return self._send(400, f"bad question: {exc}")
            if len(question) > MAX_QUESTION:
                return self._send(413, f"question longer than {MAX_QUESTION} characters")

            p = entry.page
            try:
                titles = card_titles(Path(p.fragment_path).read_text(encoding="utf-8"))
            except OSError:
                titles = {}
            page = ChatPage(
                name=p.name, built_at=p.built_at.isoformat(), session_id=p.session_id,
                session_cwd=p.session_cwd, claude_path=p.claude_path or "claude",
                input_paths=[str(x) for x in (p.fragment_path, p.input_path) if x], card_titles=titles,
                aws_env=p.aws_env,
            )
            started = False

            def emit(ev: dict) -> None:   # a closed tab raises BrokenPipeError here, and the runner stops
                nonlocal started
                if not started:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    started = True
                self._event(ev)

            try:
                app.chat.ask(page, question, card, chat_id, emit)
            except Busy:
                if not started:
                    self._send(409, "a question is already running for this page")
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # noqa: BLE001 — any failure ends the answer with an error event
                log.exception("chat failed for %s", name)
                if not started:
                    return self._send(500, "chat failed")
                try:
                    self._event({"type": "error", "message": f"The chat failed: {exc}"})
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def do_DELETE(self):
            r = self._route()
            if r is None or r[0] != "chat":
                return self._not_found()
            name = (r[1].get("page") or [""])[0]
            if self._chat_entry(name) is None:
                return
            ident = (r[1].get("id") or [""])[0]
            if ident:   # delete that saved chat; without an id, stop the running question
                if not app.chat.delete(name, ident):
                    return self._not_found()
                return self._send(200, json.dumps({"ok": True}), "application/json")
            cancelled = app.chat.cancel(name)
            self._send(200, json.dumps({"ok": True, "cancelled": cancelled}), "application/json")

    return Handler
