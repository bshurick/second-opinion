"""Building blocks for asking Claude about a live page through the user's own session."""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from second_opinion.config import data_dir

log = logging.getLogger(__name__)

_READ_ONLY_SCRIPTS = {
    "market-analysis": ("indices", "indicators", "earnings", "flows"),
    "portfolio-analysis": ("quote", "accounts", "portfolio", "balance", "allocation", "summary"),
    "trading": ("history", "signals", "orders"),
    "fundamental-research": ("fundamentals", "earnings", "edgar", "filing", "filing_sections", "holdings"),
    "fixed-income": ("rates", "bond", "fund", "horizon", "gravity"),
    "valuation": ("dcf", "comps", "ddm", "peers", "returns"),
    "risk-analysis": ("risk", "stress"),
    "options": ("chain", "options"),
    "dividend-income": ("dividends", "income"),
}

# Scripts that write (data files, settings, connections, pages); denied by name wherever they run.
# settings.py is denied by subcommand so that `settings.py get` stays usable.
_WRITE_SCRIPTS = (
    "watchlist", "alerts", "journal", "configure", "profile", "connect", "disconnect", "picks",
    "record-statement", "import-csv", "import-spending", "sync-broker", "history_report",
    "review_store", "plan_store", "case_store", "decision_store", "local_page",
)

PLUGIN_ROOT = Path(__file__).resolve().parents[3]  # lib/second_opinion/live/chat.py -> the plugin root


def allowed_tools(python: str, root: Path) -> tuple[str, ...]:
    """The allow rules: read-only tools, and each read-only script only in its exact form
    `<python> <root>/skills/<skill>/scripts/<script>.py ...` (with `python` or plain `python3`)."""
    pythons = tuple(dict.fromkeys((python, "python3")))
    scripts = [(skill, script) for skill, names in _READ_ONLY_SCRIPTS.items() for script in names]
    scripts.append(("get-started", "settings"))
    rules = ["Read", "Grep", "Glob", "WebSearch", "WebFetch"]
    for py in pythons:
        for skill, script in scripts:
            tail = " get" if script == "settings" else ""
            rules.append(f"Bash({py} {root}/skills/{skill}/scripts/{script}.py{tail}*)")
    return tuple(rules)


DISALLOWED_TOOLS: tuple[str, ...] = (
    "Edit", "Write", "NotebookEdit", "mcp__*",
    "Bash(*place-order.py*)", "Bash(*cancel-order.py*)", "Bash(*preview-order.py*)",
    "Bash(*settings.py set*)", "Bash(*settings.py unset*)", "Bash(*settings.py reset*)",
    "Bash(*live_server.py*)", "Bash(*etrade-login.py*)",
    *(f"Bash(*{script}.py*)" for script in _WRITE_SCRIPTS),
    "Bash(git *)", "Bash(rm *)",
)

_DROPPED_ENV = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_VERTEX",
    # The parent Claude Code session's own wiring, which the child must not attach to.
    "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_ENTRYPOINT",
)


# What makes a Claude Code session run on an AWS account, and the variables that go with it.
_AWS_SELECTORS = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_AWS")
_AWS_PREFIXES = (
    "AWS_", "ANTHROPIC_BEDROCK_", "ANTHROPIC_AWS_",
    "CLAUDE_CODE_SKIP_BEDROCK_", "CLAUDE_CODE_SKIP_MANTLE_", "CLAUDE_CODE_SKIP_ANTHROPIC_AWS_",
)
_MODEL_PREFIXES = ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_", "ANTHROPIC_SMALL_FAST_MODEL")  # AWS has its own model ids


def _uses_aws(env: Mapping[str, str]) -> bool:
    return any(env.get(k, "").strip().lower() in ("1", "true", "yes", "on") for k in _AWS_SELECTORS)


def aws_env(env: Mapping[str, str]) -> dict[str, str]:
    """The AWS sign-in and model choice of a session that runs Claude on an AWS account; {} for any other."""
    if not _uses_aws(env):
        return {}
    return {k: v for k, v in env.items() if k in _AWS_SELECTORS or k.startswith(_AWS_PREFIXES + _MODEL_PREFIXES)}


def child_env(env: Mapping[str, str], aws: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment for the claude child, without API-billing credentials or the parent session's wiring.

    ``env`` is the server's, from whichever session started it; ``aws`` is the AWS sign-in of the session that
    built the page. Only the page's applies, so one session's account never answers for another's page."""
    aws = aws or {}
    drop = _AWS_PREFIXES + (_MODEL_PREFIXES if aws or _uses_aws(env) else ())
    kept = {k: v for k, v in env.items()
            if k not in _DROPPED_ENV and k not in _AWS_SELECTORS and not k.startswith(drop)}
    return {**kept, **aws}


TILE_LABEL_MAX = 40
CARD_TITLE_MAX = 80


def subject(card: str | None, titles: Mapping[str, str]) -> tuple[str, str] | None:
    """What a question is about: a card the page was built with, by its title, or a stat tile, by its label.

    A tile's label comes from the page as ``tile:<label>`` (tiles are drawn after load, so the built page
    cannot name them), and a card with no id as ``card:<title>``; each is cleaned to one line and capped, so it
    carries no more than the question can."""
    if not card:
        return None
    for kind, cap in (("tile", TILE_LABEL_MAX), ("card", CARD_TITLE_MAX)):
        if card.startswith(kind + ":"):
            label = " ".join(card[5:].split())[:cap].strip()
            return (label, kind) if label else None
    title = titles.get(card)
    return (title, "card") if title else None


def wrap_question(page: str, built_at: str, question: str, card_title: str | None, kind: str = "card",
                  rebuilt_at: str | None = None) -> str:
    """Frame a typed question with the page it came from. ``rebuilt_at`` is the build now on screen, when the
    chat is about an earlier one."""
    about = f"About the {card_title} {kind}. " if card_title else ""
    newer = (f"This chat is about that build; the page was rebuilt {rebuilt_at}, so its figures may have changed. "
             if rebuilt_at else "")
    return (
        f"Question from the {page} page built {built_at} (live chat panel; "
        f"answer briefly in plain language; read-only, take no actions): {newer}{about}{question}"
    )


def build_argv(claude: str, *, resume: str | None, fork: bool, system_prompt: str | None,
               python: str | None = None, root: Path | None = None) -> list[str]:
    """The claude command line for one question; scripts are allowed as `python root/skills/...`."""
    allowed = allowed_tools(python or sys.executable, root or PLUGIN_ROOT)
    argv = [
        claude, "-p", "--output-format", "stream-json", "--verbose",
        "--include-partial-messages", "--permission-mode", "dontAsk",
        "--permission-prompts", "none", "--strict-mcp-config",
        "--allowedTools", ",".join(allowed),
        "--disallowedTools", ",".join(DISALLOWED_TOOLS),
    ]
    if resume:
        argv += ["--resume", resume]
        if fork:
            argv.append("--fork-session")
    if system_prompt:
        argv += ["--append-system-prompt", system_prompt]
    return argv


def script_hint(python: str, root: Path) -> str:
    """How the chat must call plugin scripts: only this exact form is allowed."""
    return (
        f"Run plugin scripts exactly as `{python} {root}/skills/<skill>/scripts/<script>.py ARGS`, "
        "with nothing before it and no quoting of the path; any other form is refused."
    )


# What the panel's DRAW (CHAT_JS in page.py) accepts; keep the two in step.
CHART_HINT = """\
The panel can draw charts. When a chart answers better than words, or the person asks for one, write a fenced code \
block with the language `chart` holding one JSON object, and no other chart, image, SVG or HTML:
- line: {"type":"line","title":"...","format":"usd","series":[{"name":"...","points":[["2026-01-02",101.5],...]}]}. \
x is a YYYY-MM-DD date or a number, the same kind throughout; y is a number or null. 1 to 8 series. Optional: \
"area":true, "zero":true (a line at zero), "log":true, "bands":[{"name":"...","points":[[x,low,high],...]}].
- bar (horizontal): {"type":"bar","title":"...","format":"percent","items":[["Energy",1.5],["Utilities",-0.4]]}. 1 to 30 items.
- donut (parts of a whole): {"type":"donut","title":"...","format":"usd","items":[["Stocks",60000],["Bonds",40000]]}. \
2 to 8 parts, none negative.
- heatmap: {"type":"heatmap","title":"...","rows":["A","B"],"cols":["A","B"],"values":[[1,0.4],[0.4,1]],"diverging":true}. \
Up to 20 by 20; "diverging" colours around zero.
"format" is usd, percent (1.5 means 1.5%, so multiply a ratio by 100) or number. Every value comes from the page's data \
files or a script's output, never an estimate from memory. Thin a long series evenly to at most 150 points, keeping the \
first and last, and say so. Give the main point in a sentence beside the chart. For any other kind of chart, say the \
panel cannot draw it and use a table."""


def page_prompt(page: str, built_at: str, paths: list[str], *, python: str | None = None,
                root: Path | None = None) -> str:
    """System prompt for page mode: the page, when it was built, its input files, and how to run scripts."""
    files = "\n".join(f"- {p}" for p in paths)
    return (
        f"You are answering questions about the {page} page of the Second Opinion plugin, "
        f"built {built_at}. Its input data files are:\n{files}\n"
        "Read them to answer. Stay read-only and take no actions.\n"
        + script_hint(python or sys.executable, root or PLUGIN_ROOT) + "\n" + CHART_HINT
    )


def parse_line(line: str) -> list[dict]:
    """Map one stream-json line to zero or more chat events."""
    try:
        msg = json.loads(line)
    except ValueError:
        return []
    if not isinstance(msg, dict):
        return []
    kind = msg.get("type")
    if kind == "system" and msg.get("subtype") == "init":
        return [{"type": "session", "id": msg.get("session_id", "")}]
    if kind == "stream_event":
        event = msg.get("event")
        event = event if isinstance(event, dict) else {}
        if event.get("type") == "content_block_delta":
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                return [{"type": "text", "text": str(delta.get("text") or "")}]
        elif event.get("type") == "content_block_start":
            block = event.get("content_block")
            if isinstance(block, dict) and block.get("type") == "tool_use":
                return [{"type": "tool"}]
        return []
    if kind == "result":
        error = bool(msg.get("is_error"))
        errors = msg.get("errors")
        text = msg.get("result") or ("; ".join(map(str, errors)) if isinstance(errors, list) else "")
        return [{"type": "result", "error": error, "message": str(text) if error else ""}]
    return []


CHAT_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
MAX_CHATS = 50  # kept per page; the least recently used go first
TITLE_MAX = 120


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class ChatStore:
    """Each page's chats, in one 0600 JSON file a page under ``folder``.

    A chat is ``{id, build, started, updated, session, mode, cwd, expired, msgs}``: ``build`` is the page build it is
    about, ``session`` the Claude session that continues it (run from ``cwd``), and ``msgs`` what the panel shows,
    ``{q, about}`` questions and ``{a, note, error}`` answers in turn."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)

    def _read(self, page: str) -> list[dict]:
        try:
            data = json.loads((self.folder / f"{page}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [c for c in data if isinstance(c, dict) and isinstance(c.get("id"), str)
                and isinstance(c.get("msgs"), list)] if isinstance(data, list) else []

    def get(self, page: str, id: str) -> dict | None:
        return next((c for c in self._read(page) if c["id"] == id), None)

    def list(self, page: str) -> list[dict]:
        """What the panel lists, most recently used first."""
        out = []
        for c in self._read(page):
            asked = [str(m.get("q") or "") for m in c["msgs"] if isinstance(m, dict) and "q" in m]
            out.append({"id": c["id"], "title": " ".join((asked or [""])[0].split())[:TITLE_MAX],
                        "questions": len(asked), "build": c.get("build"), "updated": c.get("updated"),
                        "expired": bool(c.get("expired"))})
        return out

    def put(self, page: str, chat: dict) -> None:
        """Save a chat as the page's most recently used one."""
        chat["updated"] = _now()
        self._write(page, [chat, *(c for c in self._read(page) if c["id"] != chat["id"])][:MAX_CHATS])

    def delete(self, page: str, id: str) -> bool:
        chats = self._read(page)
        kept = [c for c in chats if c["id"] != id]
        if len(kept) == len(chats):
            return False
        self._write(page, kept)
        return True

    def _write(self, page: str, chats: list[dict]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=".chat-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(chats, indent=1) + "\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.folder / f"{page}.json")
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def login_method(run: Callable = subprocess.run, claude: str = "claude",
                 env: Mapping[str, str] | None = None) -> str | None:
    """The authMethod from `claude auth status` in ``env``, or None when it fails or is not logged in."""
    try:
        done = run([claude, "auth", "status"], capture_output=True, text=True, timeout=15, env=env)
        if done.returncode != 0:
            return None
        status = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(status, dict) or not status.get("loggedIn"):
        return None
    method = status.get("authMethod")
    return method if isinstance(method, str) and method else None


PAGE_NOTE = "Answering from the page's data; the session that built it could not be resumed."
TOOL_STATUS = "Looking something up…"
STOPPED = "Stopped."
CLOSED = "The page was closed or reloaded before this answer finished."
EXPIRED = ("Claude no longer has the session behind this chat, so it can only be read. "
           "Start a new chat to ask about the page.")
_NO_SESSION = "no conversation found"  # what `claude --resume` says of a session it no longer has


class Busy(Exception):
    """A question is already running for this page."""


@dataclass
class ChatPage:
    """What the runner needs to know about one live page."""

    name: str
    built_at: str
    session_id: str | None
    session_cwd: str | None
    claude_path: str
    input_paths: list[str] = field(default_factory=list)
    card_titles: dict[str, str] = field(default_factory=dict)
    aws_env: dict[str, str] = field(default_factory=dict, repr=False)  # aws_env() of that session; may hold keys


class _Gone(Exception):
    """The listener went away (the browser tab closed)."""


class _Run:
    """One running question: its chat and process, and whether it was cancelled or its chat deleted."""

    def __init__(self, chat_id: str) -> None:
        self.chat_id = chat_id
        self.deleted = False
        self.proc: subprocess.Popen | None = None
        self.cancelled = False


def _seconds(n: float) -> str:
    return f"{n:g} second" + ("" if n == 1 else "s")


def _killpg(proc: subprocess.Popen) -> None:
    """SIGKILL the child's process group (its own session), even after the leader exited, so tool
    grandchildren die with it; falls back to the leader alone."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:  # ProcessLookupError (group gone), PermissionError
        if proc.poll() is None:
            proc.kill()


def _kill(proc: subprocess.Popen | None) -> None:
    """Kill the child and everything it started, then reap it."""
    if proc is None:
        return
    _killpg(proc)
    proc.wait()


class ChatRunner:
    """Run one question at a time per page through the `claude` CLI and stream its answer as events."""

    def __init__(
        self,
        store: ChatStore,
        *,
        first_text_s: float = 120,
        total_s: float = 300,
        login: Callable[[str, Mapping[str, str]], str | None] | None = None,
        env: Mapping[str, str] = os.environ,
        python: str = sys.executable,
        root: Path = PLUGIN_ROOT,
    ) -> None:
        self.store = store
        self.python = python
        self.root = Path(root)
        self.first_text_s = first_text_s
        self.total_s = total_s
        self._login = login or (lambda claude, env: login_method(claude=claude, env=env))
        self._env = env
        self._mu = threading.Lock()
        self._runs: dict[str, _Run] = {}

    # --- public ---

    def ask(self, page: ChatPage, question: str, card: str | None, chat_id: str | None,
            emit: Callable[[dict], None]) -> None:
        """Answer one question, emitting text/status events and then one done or error event.

        ``chat_id`` is the page's name for the conversation: a saved chat is continued, any other id starts one.
        A chat is saved once Claude's session starts, and again with the answer when the question ends."""
        chat_id = chat_id or uuid.uuid4().hex
        with self._mu:
            if page.name in self._runs:
                raise Busy(page.name)
            run = self._runs[page.name] = _Run(chat_id)
            rec = self.store.get(page.name, chat_id)
        if rec is None:
            rec = {"id": chat_id, "build": page.built_at, "started": _now(), "session": None, "mode": None,
                   "cwd": None, "expired": False, "msgs": []}
        about = subject(card, page.card_titles)
        noted = any(m.get("note") for m in rec["msgs"])
        answer = {"a": "", "note": None, "error": CLOSED}  # the error stands until the question ends
        rec["msgs"] += [{"q": question, "about": about[0] if about else None}, answer]

        def send(event: dict) -> None:
            kind = event["type"]
            if kind == "text":
                answer["a"] += event["text"]
            elif kind == "status" and event["text"] == PAGE_NOTE:
                answer["note"] = PAGE_NOTE
            elif kind == "done":
                answer["error"] = None
                if event["mode"] == "page" and not noted:
                    answer["note"] = PAGE_NOTE
            elif kind == "error":
                answer["error"] = event["message"]
            try:
                emit(event)
            except ConnectionError:  # BrokenPipeError, ConnectionResetError
                raise _Gone from None

        try:
            self._ask(run, page, rec, question, about, send)
        except _Gone:
            pass
        finally:
            _kill(run.proc)
            if rec["session"] or rec["expired"] or answer["a"]:
                self._save(run, page.name, rec)
            with self._mu:
                if self._runs.get(page.name) is run:
                    del self._runs[page.name]

    def cancel(self, page_name: str) -> bool:
        """Kill the question running for this page; False when none is."""
        with self._mu:
            run = self._runs.get(page_name)
            if run is None:
                return False
            run.cancelled = True
            proc = run.proc
        if proc is not None:
            _killpg(proc)
        return True

    def chats(self, page_name: str) -> list[dict]:
        with self._mu:
            return self.store.list(page_name)

    def chat(self, page_name: str, chat_id: str) -> dict | None:
        """One saved chat, as the panel needs it."""
        with self._mu:
            rec = self.store.get(page_name, chat_id)
        return rec and {k: rec.get(k) for k in ("id", "build", "updated", "expired", "msgs")}

    def delete(self, page_name: str, chat_id: str) -> bool:
        """Delete a saved chat for good, stopping its question if one is running."""
        with self._mu:
            run = self._runs.get(page_name)
            running = run is not None and run.chat_id == chat_id
            if running:
                run.deleted = True
            found = self.store.delete(page_name, chat_id)
        if running:
            self.cancel(page_name)
        return found or running

    # --- internals ---

    def _ask(self, run: _Run, page: ChatPage, rec: dict, question: str, about: tuple[str, str] | None,
             send: Callable[[dict], None]) -> None:
        older = rec["build"] != page.built_at  # about an earlier build: only its own session can answer
        if older and (rec["expired"] or not rec["session"]):
            send({"type": "error", "message": EXPIRED, "expired": True})
            return
        if older or not rec["session"]:
            method = self._login(page.claude_path, child_env(self._env, page.aws_env))
            if page.aws_env and method != "third_party":
                send({"type": "error", "message": (
                    "Chat needs the AWS sign-in of the session that built this page; "
                    f"found {method or 'no login'}. Check that session's AWS profile, then build the page again.")})
                return
            if not page.aws_env and method != "claude.ai":
                send({"type": "error", "message": (
                    "Chat needs the Claude app signed in with your claude.ai account; "
                    f"found {method or 'no login'}. Run claude auth login.")})
                return

        deadline = time.monotonic() + self.total_s
        prompt = wrap_question(page.name, rec["build"], question, *(about or (None,)),
                               rebuilt_at=page.built_at if older else None)
        system = page_prompt(page.name, page.built_at, page.input_paths, python=self.python, root=self.root)
        hint = script_hint(self.python, self.root) + "\n" + CHART_HINT
        if rec["session"]:
            mode = "page" if rec["mode"] == "page" else "session"
            resume, fork, cwd = rec["session"], False, rec["cwd"]
        elif page.session_id:
            mode, resume, fork, cwd = "session", page.session_id, True, page.session_cwd
        else:
            mode, resume, fork, cwd = "page", None, False, None

        outcome, message = self._attempt(run, page, rec, prompt, deadline, send, mode=mode, resume=resume,
                                         fork=fork, cwd=cwd, system=system if mode == "page" else hint)
        if outcome == "early" and older:
            if _NO_SESSION in message.lower():
                rec["expired"] = True
                send({"type": "error", "message": EXPIRED, "expired": True})
            else:
                send({"type": "error", "message": message})
            return
        if outcome == "early" and resume is not None:
            # The resume failed before the session started: drop it and answer from the page instead.
            rec["session"] = None
            if mode == "session":
                send({"type": "status", "text": PAGE_NOTE})
            mode = "page"
            outcome, message = self._attempt(run, page, rec, prompt, deadline, send, mode=mode,
                                             resume=None, fork=False, cwd=None, system=system)
        if outcome == "done":
            send({"type": "done", "mode": mode})
        else:
            send({"type": "error", "message": message})

    def _attempt(self, run: _Run, page: ChatPage, rec: dict, prompt: str, deadline: float,
                 send: Callable[[dict], None], *, mode: str, resume: str | None, fork: bool,
                 cwd: str | None, system: str) -> tuple[str, str]:
        """Run claude once. Returns ("done"|"early"|"error", message). "early" means the run failed before
        its session started: an error or exit before any session event, or no event within first_text_s."""
        if run.cancelled:
            return "error", STOPPED
        argv = build_argv(page.claude_path, resume=resume, fork=fork, system_prompt=system,
                          python=self.python, root=self.root)
        if mode == "page":
            cwd = str(data_dir())
            try:
                os.makedirs(cwd, exist_ok=True)
            except OSError:
                pass
        try:
            proc = subprocess.Popen(
                argv, cwd=cwd, env=child_env(self._env, page.aws_env), stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                start_new_session=True,
            )
        except OSError as exc:
            return "early", f"Could not start claude: {exc.strerror or exc}."
        with self._mu:
            run.proc = proc
            cancelled = run.cancelled
        if cancelled:
            _kill(proc)
            return "error", STOPPED

        lines: queue.Queue[str | None] = queue.Queue()
        errors: list[str] = []
        threading.Thread(target=_pump, args=(proc.stdout, lines.put, True), daemon=True).start()
        err_reader = threading.Thread(target=_pump, args=(proc.stderr, errors.append), daemon=True)
        err_reader.start()
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass

        # Any event (session, tool, text) shows the run is alive; until one arrives, first_text_s applies.
        first_deadline = time.monotonic() + self.first_text_s
        got_event = got_session = got_text = False
        result: dict | None = None
        timed_out: str | None = None
        while True:
            limit = deadline if got_event else min(deadline, first_deadline)
            wait = limit - time.monotonic()
            if wait <= 0:
                timed_out = "total" if time.monotonic() >= deadline else "first"
                break
            try:
                line = lines.get(timeout=wait)
            except queue.Empty:
                continue
            if line is None:
                break
            for event in parse_line(line):
                got_event = True
                kind = event["type"]
                if kind == "session" and event["id"]:
                    got_session = True
                    if rec["session"] != event["id"]:
                        rec.update(session=event["id"], mode=mode, cwd=cwd)
                        self._save(run, page.name, rec)
                elif kind == "text" and event["text"]:
                    got_text = True
                    send({"type": "text", "text": event["text"]})
                elif kind == "tool":
                    send({"type": "status", "text": TOOL_STATUS})
                elif kind == "result":
                    result = event
            if result is not None:
                break

        if timed_out:
            _kill(proc)
        else:
            try:
                proc.wait(timeout=max(0.1, min(5.0, deadline - time.monotonic())))
            except subprocess.TimeoutExpired:
                _kill(proc)
        err_reader.join(1)

        if run.cancelled:
            return "error", STOPPED
        if timed_out == "total":
            return "error", f"Claude took longer than {_seconds(self.total_s)} to answer, so it was stopped."
        if timed_out == "first":
            return "early", f"Claude did not start answering within {_seconds(self.first_text_s)}."
        started = got_session or got_text
        if result is not None and result["error"]:
            message = result["message"] or "Claude could not answer."
            if "log in" in message.lower() or "login" in message.lower():
                message += (" Refresh your AWS sign-in (with SSO: aws sso login)." if page.aws_env
                            else " Run claude auth login.")
            return ("error" if started else "early"), message
        if result is not None or (got_text and proc.returncode == 0):
            return "done", ""
        tail = "".join(errors).strip().splitlines()
        detail = f": {tail[-1]}" if tail else "."
        return ("error" if started else "early"), (
            f"Claude stopped before finishing its answer (exit {proc.returncode}){detail}")

    def _save(self, run: _Run, page_name: str, rec: dict) -> None:
        with self._mu:
            if run.deleted:
                return
            try:
                self.store.put(page_name, rec)
            except OSError:
                log.warning("could not save the chat for %s", page_name, exc_info=True)


def _pump(stream, put: Callable, end: bool = False) -> None:
    """Copy a child's stream line by line into `put`; with `end`, put None when it closes."""
    try:
        for line in stream:
            put(line)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass
        if end:
            put(None)
