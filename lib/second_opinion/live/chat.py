"""Building blocks for asking Claude about a live page through the user's own session."""
from __future__ import annotations

import json
import logging
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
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


def subject(card: str | None, titles: Mapping[str, str]) -> tuple[str, str] | None:
    """What a question is about: a card the page was built with, by its title, or a stat tile, by its label.

    A tile's label comes from the page as ``tile:<label>`` (tiles are drawn after load, so the built page
    cannot name them); it is cleaned to one line and capped, so it carries no more than the question can."""
    if not card:
        return None
    if card.startswith("tile:"):
        label = " ".join(card[5:].split())[:TILE_LABEL_MAX].strip()
        return (label, "tile") if label else None
    title = titles.get(card)
    return (title, "card") if title else None


def wrap_question(page: str, built_at: str, question: str, card_title: str | None, kind: str = "card") -> str:
    """Frame a typed question with the page it came from."""
    about = f"About the {card_title} {kind}. " if card_title else ""
    return (
        f"Question from the {page} page built {built_at} (live chat panel; "
        f"answer briefly in plain language; read-only, take no actions): {about}{question}"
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


def page_prompt(page: str, built_at: str, paths: list[str], *, python: str | None = None,
                root: Path | None = None) -> str:
    """System prompt for page mode: the page, when it was built, its input files, and how to run scripts."""
    files = "\n".join(f"- {p}" for p in paths)
    return (
        f"You are answering questions about the {page} page of the Second Opinion plugin, "
        f"built {built_at}. Its input data files are:\n{files}\n"
        "Read them to answer. Stay read-only and take no actions.\n"
        + script_hint(python or sys.executable, root or PLUGIN_ROOT)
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
        return [{"type": "result", "error": error, "message": str(msg.get("result") or "") if error else ""}]
    return []


class ChatStore:
    """Each page's chat session id, mode and the build it was about, kept in a 0600 JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            data = {}
        self._data: dict[str, dict] = data if isinstance(data, dict) else {}

    def get(self, page: str) -> dict | None:
        entry = self._data.get(page)
        return dict(entry) if isinstance(entry, dict) else None

    def set(self, page: str, id: str, mode: str, build: str | None = None) -> None:
        entry = {"id": id, "mode": mode}
        if build is not None:
            entry["build"] = build
        self._data[page] = entry
        self._save()

    def clear(self, page: str) -> None:
        if self._data.pop(page, None) is not None:
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".chat-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(json.dumps(self._data, indent=1) + "\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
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
    """One running question: its process, and whether it was cancelled."""

    def __init__(self) -> None:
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

    def ask(self, page: ChatPage, question: str, card: str | None, new: bool,
            emit: Callable[[dict], None]) -> None:
        """Answer one question, emitting text/status events and then one done or error event."""
        with self._mu:
            if page.name in self._runs:
                raise Busy(page.name)
            run = self._runs[page.name] = _Run()

        def send(event: dict) -> None:
            try:
                emit(event)
            except ConnectionError:  # BrokenPipeError, ConnectionResetError
                raise _Gone from None

        try:
            self._ask(run, page, question, card, new, send)
        except _Gone:
            pass
        finally:
            _kill(run.proc)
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

    def stored_build(self, page_name: str) -> tuple[bool, str | None]:
        """(whether a chat session is kept for the page, the build time it was about)."""
        with self._mu:
            entry = self.store.get(page_name)
        return entry is not None, (entry or {}).get("build")

    def forget(self, page_name: str) -> None:
        """Stop any running question and drop the page's chat session (the page was re-registered)."""
        self.cancel(page_name)
        self._clear(page_name)

    # --- internals ---

    def _ask(self, run: _Run, page: ChatPage, question: str, card: str | None, new: bool,
             send: Callable[[dict], None]) -> None:
        if new:
            self._clear(page.name)
        with self._mu:
            stored = self.store.get(page.name)
        if stored and stored.get("build") != page.built_at:
            stored = None  # about another build of the page (a re-register raced this question)
        if not stored or not stored.get("id"):
            stored = None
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
        about = subject(card, page.card_titles)
        prompt = wrap_question(page.name, page.built_at, question, *(about or (None,)))
        system = page_prompt(page.name, page.built_at, page.input_paths, python=self.python, root=self.root)
        hint = script_hint(self.python, self.root)

        if stored:
            mode = "page" if stored.get("mode") == "page" else "session"
            resume, fork = stored["id"], False
        elif page.session_id:
            mode, resume, fork = "session", page.session_id, True
        else:
            mode, resume, fork = "page", None, False

        outcome, message = self._attempt(run, page, prompt, deadline, send, mode=mode,
                                         resume=resume, fork=fork, system=system if mode == "page" else hint)
        if outcome == "early" and resume is not None:
            # The resume failed before the session started: drop it and answer from the page instead.
            self._clear(page.name, run)
            if mode == "session":
                send({"type": "status", "text": PAGE_NOTE})
            mode = "page"
            outcome, message = self._attempt(run, page, prompt, deadline, send, mode=mode,
                                             resume=None, fork=False, system=system)
        if outcome == "done":
            send({"type": "done", "mode": mode})
        else:
            send({"type": "error", "message": message})

    def _attempt(self, run: _Run, page: ChatPage, prompt: str, deadline: float,
                 send: Callable[[dict], None], *, mode: str, resume: str | None, fork: bool,
                 system: str) -> tuple[str, str]:
        """Run claude once. Returns ("done"|"early"|"error", message). "early" means the run failed before
        its session started: an error or exit before any session event, or no event within first_text_s."""
        if run.cancelled:
            return "error", STOPPED
        argv = build_argv(page.claude_path, resume=resume, fork=fork, system_prompt=system,
                          python=self.python, root=self.root)
        if mode == "session":
            cwd = page.session_cwd
        else:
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
                    self._remember(run, page.name, event["id"], mode, page.built_at)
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

    def _remember(self, run: _Run, page_name: str, session: str, mode: str, build: str) -> None:
        with self._mu:
            if run.cancelled:
                return
            try:
                self.store.set(page_name, session, mode, build)
            except OSError:
                log.warning("could not save the chat session for %s", page_name, exc_info=True)

    def _clear(self, page_name: str, run: _Run | None = None) -> None:
        with self._mu:
            if run is not None and run.cancelled:
                return
            try:
                self.store.clear(page_name)
            except OSError:
                log.warning("could not clear the chat session for %s", page_name, exc_info=True)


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
