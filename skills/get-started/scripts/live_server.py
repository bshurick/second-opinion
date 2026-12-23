#!/usr/bin/env python3
"""Usage: live_server.py ensure --page NAME=FRAGMENT [--page ...] [--market-input INDICES.json]
                         [--brief-input KEEP.json] [--input NAME=JSON] [--live NAME=SYM,SYM] [--no-open]
       live_server.py show  (the same arguments as ensure)
       live_server.py status
       live_server.py stop

Runs the local live-pages server (127.0.0.1 only, random token in every URL). ``ensure`` registers the
rendered pages (``market`` takes --market-input, ``brief`` takes --brief-input) on the running server, or
starts a detached one first, then opens the first page in the browser unless --no-open. A second run on the
same day replaces the registered page and its input, and tabs already open on it reload; no new tab opens
when one is already connected to that page. Paths are resolved to absolute paths before they are
registered. State lives in ``<data dir>/live/``: ``server.json`` (pid, port, token; mode 0600) and
``server.log``. ``status`` reports whether the server answers; ``stop`` signals only the pid recorded in
``server.json``, and only while that process is alive and answering.

``ensure`` serves at any hour. From 20:00 to 04:00 New York the server polls nothing, so a page shows
its prices as of the last close; the server stops after 30 minutes with no open tab, as it does outside
the session by day.

``serve`` is internal (``ensure`` starts it). Test-only: SECOND_OPINION_LIVE_FAKE_QUOTES=1 makes the server
return no quotes, load no broker hub, and read the clock as 10:00 New York on 2026-12-15,
so it touches no network.

Any page name other than ``market`` and ``brief`` (lowercase letters, digits, - and _, up to 32) is a generic
page: ``--input NAME=JSON`` is its data file, read by the page's chat, and ``--live NAME=SYM,SYM`` the symbols
whose quotes it receives during the session. A generic page with no symbols is served for its chat alone.

``show`` is how a skill delivers a page: with ``pages.mode`` static it prints {"static": true, "why":
"pages.mode is static"} and starts nothing; otherwise it runs ``ensure``, and when the server fails it prints
{"static": true, "why": <the error>}, exit 0, so the skill publishes the artifact instead.

Prints {"url": {"market", "brief", <other page names>}, "pid", "port", "started"} for ensure.
Exit codes: 0, 2 (bad arguments, a missing or unreadable input file), 5 (the server did not start in 5 s, or
did not answer a page registration).
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

# the server process: a start that stalls, even in the imports below, writes where it stalled to
# server.log, which a failed start quotes (START_WAIT is 10 s; the dump comes at 6 s)
_STALL_DUMP = sys.argv[1:2] == ["serve"]
if _STALL_DUMP:
    import faulthandler  # noqa: PLC0415
    faulthandler.dump_traceback_later(6.0, exit=False)

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))

from second_opinion import config, output  # noqa: E402
from second_opinion.errors import ApiError, InvalidInput  # noqa: E402
from second_opinion.live.chat import aws_env  # noqa: E402

USAGE = ("usage: live_server.py ensure|show --page NAME=FRAGMENT ... [--market-input F] [--brief-input F] "
         "[--input NAME=JSON] [--live NAME=SYM,SYM] [--no-open] | status | stop")
START_WAIT = 10.0  # a cold start on a busy machine (a CI runner) can take several seconds
KINDS = ("market", "brief")  # pages with a kind of their own; any other name is a generic page
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")  # as the server checks them
_RESERVED = {"stream", "register", "chat"}
_SYMBOL = re.compile(r"^[A-Za-z0-9^=._-]{1,15}$")
MAX_SYMBOLS = 50  # as the server caps a page
FAKE_ENV = "SECOND_OPINION_LIVE_FAKE_QUOTES"
FAKE_NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)  # 10:00 New York


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"{USAGE} ({message})")


def _live_dir() -> Path:
    return config.data_dir() / "live"


def _code_digest() -> str:
    """The code a server serves the pages with: this script, the page toolkit and the live package.
    A server keeps running the code it started with, so a reinstall shows only after a restart."""
    lib = Path(__file__).resolve().parents[3] / "lib" / "second_opinion"
    h = hashlib.sha256()
    for f in [Path(__file__).resolve(), lib / "page.py", *sorted((lib / "live").glob("*.py"))]:
        h.update(f.name.encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def _state_path() -> Path:
    return _live_dir() / "server.json"


def _read_state() -> dict | None:
    try:
        st = json.loads(_state_path().read_text(encoding="utf-8"))
        return {"pid": int(st["pid"]), "port": int(st["port"]), "token": str(st["token"]), "code": st.get("code")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return not _ps(pid, "stat=").startswith("Z")


def _ps(pid: int, field: str) -> str:
    try:
        out = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", field], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip()


def _ours(pid: int) -> bool:
    return "live_server.py serve" in _ps(pid, "command=")


def _drop_state() -> None:
    try:
        _state_path().unlink()
    except FileNotFoundError:
        pass


def _terminate(pid: int) -> None:
    """SIGTERM, wait up to 3 s, then SIGKILL."""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and _alive(pid):
        time.sleep(0.05)
    if _alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _reclaim(st: dict) -> bool:
    """Clear a recorded server that is not answering. True when a live process of ours was terminated."""
    ended = False
    if _alive(st["pid"]) and _ours(st["pid"]):
        _terminate(st["pid"])
        ended = True
    _drop_state()
    return ended


@contextlib.contextmanager
def _lock():
    _live_dir().mkdir(parents=True, exist_ok=True)
    with open(_live_dir() / "ensure.lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# The server is on 127.0.0.1: never route to it through a proxy (macOS hands urllib the system proxy).
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _open(req, timeout: float):
    return _LOCAL.open(req, timeout=timeout)


def _base(st: dict) -> str:
    return f"http://127.0.0.1:{st['port']}/{st['token']}"


def _answers(st: dict) -> bool:
    try:
        with _open(_base(st) + "/", timeout=2) as r:
            return r.status == 200
    except (OSError, urllib.error.URLError):
        return False


def _running() -> dict | None:
    st = _read_state()
    if st and _alive(st["pid"]) and _answers(st):
        return st
    return None


def _post_register(st: dict, body: dict) -> dict:
    """The server's answer: {"ok", "pages", "replaced", "connected"}."""
    req = urllib.request.Request(
        _base(st) + "/register", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with _open(req, timeout=5) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise InvalidInput(f"the server refused page {body['name']}: {detail}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ApiError(f"the live server did not answer while registering page {body['name']}: {exc}",
                       code="SERVER_UNREACHABLE", exit_code=5) from exc


def _start() -> dict:
    live = _live_dir()
    live.mkdir(parents=True, exist_ok=True)
    old = _read_state()
    if old:
        _reclaim(old)
    else:
        _drop_state()
    with open(live / "server.log", "ab") as log:
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "serve"],
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, close_fds=True,
        )
    deadline = time.monotonic() + START_WAIT
    while time.monotonic() < deadline:
        st = _read_state()
        if st and st["pid"] == proc.pid and _answers(st):
            return st
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    hung = proc.poll() is None
    if hung:   # a server that never answered is ended, not left to hold the port or the log
        proc.kill()
        proc.wait()
    state = "; the process was still running and was ended" if hung else f"; the process exited with {proc.returncode}"
    raise ApiError(f"the live server did not start within {START_WAIT:.0f} s{state} (see {live / 'server.log'}){_log_tail(live / 'server.log')}",
                   code="SERVER_START_FAILED", exit_code=5)


def _log_tail(path: Path, limit: int = 800) -> str:
    """The end of the server log, so a failed start says why where it is reported."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    return f"; server log: ...{text[-limit:]}" if text else ""


def _file(path: str, what: str) -> Path:
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise InvalidInput(f"{what} not found: {p}")
    return p


def _session_fields() -> dict:
    """The Claude Code session running ensure, so a page's chat can resume it on the same account."""
    fields = {"session_cwd": os.getcwd(), "claude_path": shutil.which("claude")}
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if session:
        fields["session_id"] = session
    aws = aws_env(os.environ)
    if aws:
        fields["aws_env"] = aws
    return fields


def _pairs(specs: list[str], flag: str) -> dict[str, str]:
    """``NAME=VALUE`` flags as a dict; a name given twice keeps the last value."""
    out: dict[str, str] = {}
    for spec in specs:
        name, sep, value = spec.partition("=")
        if not sep or not name or (not value and flag != "--live"):   # a renderer prints an empty "live" when nothing ticks
            raise InvalidInput(f"{flag} takes NAME=VALUE, got {spec!r}")
        out[name] = value
    return out


def _slug(name: str) -> str:
    """A page name the server takes: the skills name pages after tickers and managers (deep-BRK.B)."""
    if name in KINDS:
        return name
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")
    if slug and not slug[0].isalpha():
        slug = "p-" + slug
    slug = slug[:32].rstrip("-_")
    if slug in _RESERVED:
        slug += "-page"
    if not _NAME.match(slug):
        raise InvalidInput(f"page names need a letter or digit, got {name!r}")
    return slug


def _parse_pages(args: list[str], prog: str) -> tuple[list[dict], bool, list[str]]:
    """The register bodies the arguments name, and --no-open. ``market`` and ``brief`` take their own inputs;
    any other name is a generic page with an optional --input data file and optional --live symbols."""
    p = _Parser(prog=prog, add_help=False)
    p.add_argument("--page", action="append", default=[])
    p.add_argument("--market-input")
    p.add_argument("--brief-input")
    p.add_argument("--input", action="append", default=[])
    p.add_argument("--live", action="append", default=[])
    p.add_argument("--no-open", action="store_true")
    ns = p.parse_args(args)
    named = {"market": ns.market_input, "brief": ns.brief_input}
    frags, inputs, live = _pairs(ns.page, "--page"), _pairs(ns.input, "--input"), _pairs(ns.live, "--live")
    for flag, extra in (("--input", inputs), ("--live", live)):
        stray = sorted(set(extra) - set(frags))
        if stray:
            raise InvalidInput(f"{flag} names no --page: {', '.join(stray)}")
    pages: list[dict] = []
    not_live: list[str] = []
    for name, frag in frags.items():
        body = {"name": _slug(name), "given": name, "fragment_path": str(_file(frag, f"{name} page")), **_session_fields()}
        if name in KINDS:
            if not named[name]:
                raise InvalidInput(f"--page {name} needs --{name}-input")
            body.update(kind=name, input_path=str(_file(named[name], f"{name} input")))
        else:
            # a symbol that cannot tick (an odd broker form, or past the cap) stays at its build price
            symbols: list[str] = []
            for x in (x.strip() for x in (live.get(name) or "").split(",")):
                if not x:
                    continue
                if _SYMBOL.match(x) and len(symbols) < MAX_SYMBOLS and x.upper() not in symbols:
                    symbols.append(x.upper())
                elif not _SYMBOL.match(x) or len(symbols) >= MAX_SYMBOLS:
                    not_live.append(x)
            body.update(kind="page", symbols=symbols)
            if name in inputs:
                body["input_path"] = str(_file(inputs[name], f"{name} input"))
        pages.append(body)
    if not pages:
        raise InvalidInput(f"{USAGE} (give at least one --page)")
    return pages, ns.no_open, not_live


def ensure(args: list[str]) -> dict:
    pages, no_open, not_live = _parse_pages(args, "live_server.py ensure")
    return _ensure(pages, no_open, not_live)


def show(args: list[str]) -> dict:
    """Deliver pages by the saved mode: the live app's URLs, or {"static": true, "why"} for the artifact flow."""
    pages, no_open, not_live = _parse_pages(args, "live_server.py show")
    try:
        from second_opinion import settings
        mode = settings.pages_mode()
    except Exception:  # noqa: BLE001 — unreadable settings: the live app is still the default
        mode = "live"
    if mode == "static":
        return {"static": True, "why": "pages.mode is static"}
    try:
        return _ensure(pages, no_open, not_live)
    except (ApiError, InvalidInput) as exc:   # the app did not start, or refused a page: the artifact flow takes it
        return {"static": True, "why": str(exc)}


def _ensure(pages: list[dict], no_open: bool, not_live: list[str] | None = None) -> dict:
    with _lock():
        st = _running()
        if st is not None and st.get("code") != _code_digest():   # started before a reinstall: old code in memory
            _reclaim(st)
            st = None
        started = st is None
        if st is None:
            st = _start()
        answers = {body["name"]: _post_register(st, {k: v for k, v in body.items() if k != "given"}) for body in pages}
    urls = {b["given"]: f"{_base(st)}/{b['name']}" for b in pages}   # keyed by the name the skill gave
    first = answers[pages[0]["name"]]
    # a tab already showing this page reloads itself on the re-register; don't open a second one
    already_open = bool(first.get("replaced")) and int(first.get("connected") or 0) > 0
    if not no_open and not already_open:
        try:
            webbrowser.open(urls[pages[0]["given"]])
        except Exception:  # noqa: BLE001 — a host with no browser still gets the URL
            pass
    out = {"url": {**{k: urls.get(k) for k in KINDS}, **urls}, "pid": st["pid"], "port": st["port"], "started": started}
    if not_live:
        out["not_live"] = not_live
    return out


def status(args: list[str]) -> dict:
    st = _running()
    if st is None:
        return {"running": False, "pid": None, "port": None, "pages": []}
    pages: list[str] = []
    try:
        with _open(_base(st) + "/", timeout=2) as r:
            pages = re.findall(rf'href="/{re.escape(st["token"])}/([^"]+)"', r.read().decode())
    except (OSError, urllib.error.URLError):
        pass
    return {"running": True, "pid": st["pid"], "port": st["port"], "pages": sorted(pages)}


def stop(args: list[str]) -> dict:
    st = _read_state()
    if st is None:
        return {"stopped": False}
    if not _alive(st["pid"]):
        _drop_state()
        return {"stopped": False, "stale": True}
    if _answers(st):
        _terminate(st["pid"])
        _drop_state()
        return {"stopped": True, "pid": st["pid"]}
    ended = _reclaim(st)
    return {"stopped": ended, "pid": st["pid"] if ended else None, "stale": not ended}


def serve(args: list[str]) -> int:
    from second_opinion.live.server import LiveApp

    if os.environ.get(FAKE_ENV):
        app = LiveApp(secrets.token_urlsafe(16), lambda: FAKE_NOW, quotes=lambda s, h, p: {},
                      hub_loader=lambda: None, prev_loader=lambda s, t: {})
    else:
        app = LiveApp(secrets.token_urlsafe(16), lambda: datetime.now(timezone.utc))
    server = app.serve()
    live = _live_dir()
    live.mkdir(parents=True, exist_ok=True)
    state = {"pid": os.getpid(), "port": server.server_address[1], "token": app.token, "code": _code_digest()}
    fd = os.open(_state_path(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(state))
    os.chmod(_state_path(), 0o600)
    if _STALL_DUMP:
        import faulthandler
        faulthandler.cancel_dump_traceback_later()

    def _term(signum, frame):  # shutdown() blocks until serve_forever returns, so not on this thread
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)
    try:
        app.run(server)
    finally:
        try:
            if _read_state() and _read_state()["pid"] == os.getpid():
                _state_path().unlink()
        except OSError:
            pass
    return 0


def run(args: list[str]):
    cmds = {"ensure": ensure, "show": show, "status": status, "stop": stop, "serve": serve}
    if not args or args[0] not in cmds:
        raise InvalidInput(USAGE)
    return cmds[args[0]](args[1:])


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
