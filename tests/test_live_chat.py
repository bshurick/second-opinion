"""Building blocks for the page chat: env, wrapper, argv, tool lists, stream parsing."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import types
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

from second_opinion.live import chat

LAUNCH_FLAGS = [
    "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
    "--permission-mode", "dontAsk", "--permission-prompts", "none", "--strict-mcp-config",
]


def test_child_env_drops_api_billing_keys():
    env = {
        "ANTHROPIC_API_KEY": "k", "ANTHROPIC_AUTH_TOKEN": "t",
        "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1",
        "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_MESSAGING_SOCKET": "/s",
        "CLAUDE_CODE_MESSAGING_TOKEN": "t", "CLAUDE_CODE_ENTRYPOINT": "cli",
        "PATH": "/bin", "HOME": "/h",
    }
    assert chat.child_env(env) == {"PATH": "/bin", "HOME": "/h"}


def test_wrap_question_matches_the_spec_copy():
    head = "Question from the market page built 2026-12-20 10:00 (live chat panel; answer briefly in plain language; read-only, take no actions): "
    assert chat.wrap_question("market", "2026-12-20 10:00", "Why?", None) == head + "Why?"
    assert chat.wrap_question("market", "2026-12-20 10:00", "Why?", "Positioning") == (
        head + "About the Positioning card. Why?"
    )


def test_build_argv_session_fork_and_followup():
    joined_allowed = ",".join(chat.allowed_tools(sys.executable, chat.PLUGIN_ROOT))
    joined_denied = ",".join(chat.DISALLOWED_TOOLS)
    fork = chat.build_argv("claude", resume="S1", fork=True, system_prompt=None)
    follow = chat.build_argv("claude", resume="F1", fork=False, system_prompt=None)
    page = chat.build_argv("claude", resume=None, fork=False, system_prompt="P")
    assert fork[0] == "claude"
    i = fork.index("--resume")
    assert fork[i + 1] == "S1" and "--fork-session" in fork
    assert follow[follow.index("--resume") + 1] == "F1" and "--fork-session" not in follow
    assert "--resume" not in page
    assert page[page.index("--append-system-prompt") + 1] == "P"
    for argv in (fork, follow, page):
        for flag in LAUNCH_FLAGS:
            assert flag in argv
        assert argv[argv.index("--allowedTools") + 1] == joined_allowed
        assert argv[argv.index("--disallowedTools") + 1] == joined_denied


def test_disallowed_tools_cover_every_action():
    denied = chat.DISALLOWED_TOOLS
    for needle in ("place-order.py", "cancel-order.py", "preview-order.py",
                   "settings.py set", "live_server.py", "etrade-login.py", "git", "rm"):
        assert any(needle in d for d in denied), needle
    for exact in ("Edit", "Write", "NotebookEdit", "mcp__*"):
        assert exact in denied
    for allowed in chat.allowed_tools("python3", Path("/plug")):
        for script in ("place-order.py", "cancel-order.py", "preview-order.py",
                       "live_server.py", "etrade-login.py", "settings.py set"):
            assert script not in allowed


PY = "/opt/py/bin/python3"
ROOT = Path("/plug")


def _bash(patterns):
    return [p[len("Bash("):-1] for p in patterns if p.startswith("Bash(")]


def test_plugin_root_is_the_folder_holding_the_skills():
    assert (chat.PLUGIN_ROOT / "skills" / "market-analysis" / "scripts" / "indices.py").is_file()
    assert (chat.PLUGIN_ROOT / "lib" / "second_opinion" / "live" / "chat.py").is_file()


def test_allowed_bash_rules_are_anchored_to_the_exact_script_command():
    allowed = chat.allowed_tools(PY, ROOT)
    bash = _bash(allowed)
    assert bash and all(not b.startswith("*") for b in bash)
    for skill, scripts in chat._READ_ONLY_SCRIPTS.items():
        for script in scripts:
            for py in (PY, "python3"):
                assert f"{py} /plug/skills/{skill}/scripts/{script}.py*" in bash
    assert "python3 /plug/skills/get-started/scripts/settings.py get*" in bash
    assert f"{PY} /plug/skills/get-started/scripts/settings.py get*" in bash
    for other in ("Read", "Grep", "Glob", "WebSearch", "WebFetch"):
        assert other in allowed

    def allows(cmd):
        return any(fnmatchcase(cmd, b) for b in bash)

    assert allows(f"{PY} /plug/skills/market-analysis/scripts/indices.py --json")
    assert allows("python3 /plug/skills/market-analysis/scripts/flows.py")
    # A prefix-smuggled command that merely ends in a read-only script path is not allowed.
    assert not allows('python3 -c "print(1)" /plug/skills/market-analysis/scripts/flows.py')
    assert not allows("sh -c x /plug/skills/market-analysis/scripts/flows.py")
    assert not allows("python3 /elsewhere/skills/market-analysis/scripts/flows.py")


WRITE_SCRIPTS = {
    "watchlist": "watchlist", "watchlist ": "alerts", "trade-journal": "journal",
    "get-started": "configure", "get-started ": "profile", "connect": "connect",
    "connect ": "disconnect", "stock-screener": "picks", "personal-finance": "record-statement",
    "statement-import": "import-csv", "spending": "import-spending", "statement-import ": "sync-broker",
    "portfolio-analysis": "history_report", "portfolio-analysis ": "review_store",
    "tax-aware": "plan_store", "real-estate": "case_store", "trade-review": "decision_store",
    "get-started  ": "local_page",
}


def test_every_write_capable_script_is_denied_by_name():
    deny = _bash(chat.DISALLOWED_TOOLS)

    def denied(cmd):
        return any(fnmatchcase(cmd, d) for d in deny)

    for skill, script in WRITE_SCRIPTS.items():
        for py in (PY, "python3"):
            assert denied(f"{py} /plug/skills/{skill.strip()}/scripts/{script}.py add X"), script
    for sub in ("set", "unset", "reset"):
        assert denied(f"python3 /plug/skills/get-started/scripts/settings.py {sub} k v"), sub
    # The reads stay allowed: no deny rule touches settings.py get or a read-only script.
    assert not denied(f"{PY} /plug/skills/get-started/scripts/settings.py get depth")
    for skill, scripts in chat._READ_ONLY_SCRIPTS.items():
        for script in scripts:
            assert not denied(f"{PY} /plug/skills/{skill}/scripts/{script}.py --json"), script
    # Every denied write script exists in this plugin (no stale names).
    for skill, script in WRITE_SCRIPTS.items():
        assert (chat.PLUGIN_ROOT / "skills" / skill.strip() / "scripts" / f"{script}.py").is_file(), script


def test_build_argv_uses_the_given_interpreter_and_root():
    argv = chat.build_argv("claude", resume=None, fork=False, system_prompt=None, python=PY, root=ROOT)
    assert argv[argv.index("--allowedTools") + 1] == ",".join(chat.allowed_tools(PY, ROOT))


def test_script_hint_names_the_exact_form():
    hint = chat.script_hint(PY, ROOT)
    assert f"`{PY} /plug/skills/<skill>/scripts/<script>.py ARGS`" in hint
    p = chat.page_prompt("market", "2026-12-20 10:00", ["/a/x.json"], python=PY, root=ROOT)
    assert hint in p


def test_page_prompt_names_page_time_and_paths():
    p = chat.page_prompt("market", "2026-12-20 10:00", ["/a/x.json", "/a/y.json"])
    for part in ("market", "2026-12-20 10:00", "/a/x.json", "/a/y.json", chat.CHART_HINT):
        assert part in p


def _ev(event):
    return json.dumps({"type": "stream_event", "event": event})


def test_parse_line_maps_stream_json():
    p = chat.parse_line
    assert p(json.dumps({"type": "system", "subtype": "init", "session_id": "abc"})) == [
        {"type": "session", "id": "abc"}]
    assert p(_ev({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hel"}})) == [
        {"type": "text", "text": "Hel"}]
    assert p(_ev({"type": "content_block_start", "content_block": {"type": "tool_use", "name": "Read"}})) == [
        {"type": "tool"}]
    assert p(json.dumps({"type": "result", "is_error": False, "result": "done"})) == [
        {"type": "result", "error": False, "message": ""}]
    assert p(json.dumps({"type": "result", "is_error": True, "result": "No conversation found"})) == [
        {"type": "result", "error": True, "message": "No conversation found"}]
    assert p(json.dumps({"type": "result", "is_error": True, "result": None})) == [
        {"type": "result", "error": True, "message": ""}]
    assert p(json.dumps({"type": "stream_event", "event": "oops"})) == []
    assert p(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": "x"}})) == []
    assert p(json.dumps({"type": "stream_event",
                         "event": {"type": "content_block_start", "content_block": 3}})) == []
    assert p("not json") == []
    assert p(json.dumps({"type": "assistant"})) == []


def _saved(id, **over):
    return {"id": id, "build": "B1", "started": "t", "session": "s-" + id, "mode": "session", "cwd": "/w", "expired": False,
            "msgs": [{"q": "Why  is\n" + id + "?", "about": None}, {"a": "Because.", "note": None, "error": None}], **over}


def test_chat_store_lists_reads_and_deletes_each_pages_chats(tmp_path):
    folder = tmp_path / "live" / "chats"
    s = chat.ChatStore(folder)
    assert s.list("market") == [] and s.get("market", "chat-one") is None
    s.put("market", _saved("chat-one"))
    s.put("market", _saved("chat-two", build="B2", expired=True))
    s.put("brief", _saved("chat-three"))
    s = chat.ChatStore(folder)   # another process
    assert [(c["id"], c["title"], c["questions"], c["build"], c["expired"]) for c in s.list("market")] == [
        ("chat-two", "Why is chat-two?", 1, "B2", True), ("chat-one", "Why is chat-one?", 1, "B1", False)]
    s.put("market", s.get("market", "chat-one"))   # used again: first in the list, not twice
    assert [c["id"] for c in s.list("market")] == ["chat-one", "chat-two"]
    assert ((folder / "market.json").stat().st_mode & 0o777) == 0o600
    assert s.delete("market", "chat-one") and not s.delete("market", "chat-one")
    assert [c["id"] for c in s.list("market")] == ["chat-two"] and len(s.list("brief")) == 1


def test_chat_store_keeps_the_most_recent_and_tolerates_a_corrupt_file(tmp_path):
    s = chat.ChatStore(tmp_path)
    (tmp_path / "market.json").write_text("{not json")
    assert s.list("market") == []
    for i in range(chat.MAX_CHATS + 2):
        s.put("market", _saved(f"chat-{i:04}"))
    ids = [c["id"] for c in s.list("market")]
    assert len(ids) == chat.MAX_CHATS and ids[0] == f"chat-{chat.MAX_CHATS + 1:04}" and "chat-0001" not in ids


FAKE = Path(__file__).parent / "fixtures" / "fake_claude.py"
CHAT_ID = "chat-0001"
NOTE = "Answering from the page's data; the session that built it could not be resumed."


def _init(sid):
    return {"type": "system", "subtype": "init", "session_id": sid}


def _text(t):
    return {"type": "stream_event", "event": {"type": "content_block_delta",
                                              "delta": {"type": "text_delta", "text": t}}}


def _tool():
    return {"type": "stream_event", "event": {"type": "content_block_start",
                                              "content_block": {"type": "tool_use", "name": "Read"}}}


def _result(error=False, message="ok"):
    return {"type": "result", "is_error": error, "result": message}


class Rig:
    """A fake claude on disk, its script, its log, and a runner wired to them."""

    def __init__(self, tmp_path, script, env=None, **runner_kw):
        self.tmp = tmp_path
        self.log = tmp_path / "calls.jsonl"
        (tmp_path / "script.json").write_text(json.dumps(script))
        self.claude = tmp_path / "claude"
        self.claude.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
        self.claude.chmod(0o755)
        self.store = chat.ChatStore(tmp_path / "chats")
        self.logins = []
        base = {"PATH": "/usr/bin:/bin", "FAKE_CLAUDE_SCRIPT": str(tmp_path / "script.json"),
                "FAKE_CLAUDE_LOG": str(self.log)}
        base.update(env or {})
        runner_kw.setdefault("login", self._login)
        self.runner = chat.ChatRunner(self.store, env=base, **runner_kw)
        self.method = "claude.ai"

    def _login(self, claude, env):
        self.logins.append(claude)
        self.login_env = env
        return self.method

    def page(self, session_id="S1", aws_env=None):
        return chat.ChatPage(
            name="market", built_at="2026-12-20 10:00", session_id=session_id,
            session_cwd=str(self.tmp), claude_path=str(self.claude),
            input_paths=["/d/market.html", "/d/market.json"], card_titles={"flows": "Flows"},
            aws_env=aws_env or {},
        )

    def ask(self, question="Why?", card=None, chat_id=CHAT_ID, page=None):
        events = []
        self.runner.ask(page or self.page(), question, card, chat_id, events.append)
        return events

    def session(self, chat_id=CHAT_ID):
        rec = self.store.get("market", chat_id)
        return rec["session"], rec["mode"], rec["build"]

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]


def _ends(events):
    finals = [e for e in events if e["type"] in ("done", "error")]
    assert len(finals) == 1 and events[-1] is finals[0], events
    return finals[0]


def test_first_question_forks_then_follow_up_resumes(tmp_path):
    rig = Rig(tmp_path, {
        "fork": {"lines": [_init("F1"), _text("Hel"), _text("lo"), _result()]},
        "resume": {"lines": [_init("F1"), _tool(), _text("Again"), _result()]},
    })
    first = rig.ask(card="flows")
    assert [e["text"] for e in first if e["type"] == "text"] == ["Hel", "lo"]
    assert _ends(first) == {"type": "done", "mode": "session"}
    assert rig.session() == ("F1", "session", "2026-12-20 10:00")
    second = rig.ask("And?")
    assert {"type": "status", "text": "Looking something up…"} in second
    assert _ends(second) == {"type": "done", "mode": "session"}
    a, b = rig.calls()
    assert a["argv"][a["argv"].index("--resume") + 1] == "S1" and "--fork-session" in a["argv"]
    assert b["argv"][b["argv"].index("--resume") + 1] == "F1" and "--fork-session" not in b["argv"]
    assert a["cwd"] == b["cwd"] == str(Path(tmp_path).resolve())
    assert a["stdin"] == chat.wrap_question("market", "2026-12-20 10:00", "Why?", "Flows")
    assert rig.logins == [str(rig.claude)]  # only before the chat session's first question


def test_unresumable_session_falls_back_to_page_mode(tmp_path):
    rig = Rig(tmp_path, {
        "fork": {"lines": [_result(True, "No conversation found")], "exit": 1},
        "fresh": {"lines": [_init("P1"), _text("From the page"), _result()]},
    })
    events = rig.ask()
    kinds = [e["type"] for e in events]
    assert events[0] == {"type": "status", "text": NOTE}
    assert kinds[1:] == ["text", "done"]
    assert events[-1] == {"type": "done", "mode": "page"}
    assert rig.session() == ("P1", "page", "2026-12-20 10:00")
    second = rig.calls()[1]["argv"]
    assert "--resume" not in second
    prompt = second[second.index("--append-system-prompt") + 1]
    assert "/d/market.html" in prompt and "/d/market.json" in prompt


def test_page_without_a_session_id_runs_in_page_mode(tmp_path):
    rig = Rig(tmp_path, {"fresh": {"lines": [_init("P1"), _text("x"), _result()]}})
    events = rig.ask(page=rig.page(session_id=None))
    assert events == [{"type": "text", "text": "x"}, {"type": "done", "mode": "page"}]
    (call,) = rig.calls()
    assert call["cwd"] == str(Path(chat.data_dir()).resolve())


def test_first_text_timeout_retries_in_page_mode(tmp_path):
    rig = Rig(tmp_path, {
        "fork": {"sleep_before": 2, "lines": [_init("F1"), _text("late"), _result()]},
        "fresh": {"lines": [_init("P1"), _text("quick"), _result()]},
    }, first_text_s=0.5)
    start = time.monotonic()
    events = rig.ask()
    assert time.monotonic() - start < 1.8
    assert events[0] == {"type": "status", "text": NOTE}
    assert {"type": "text", "text": "quick"} in events
    assert {"type": "text", "text": "late"} not in events
    assert _ends(events) == {"type": "done", "mode": "page"}


def test_total_timeout_reports_an_error(tmp_path):
    rig = Rig(tmp_path, {
        "fresh": {"lines": [_init("P1"), _text("part"), {"sleep": 5}, _result()]},
    }, total_s=1)
    start = time.monotonic()
    events = rig.ask(page=rig.page(session_id=None))
    assert time.monotonic() - start < 3
    assert events[0] == {"type": "text", "text": "part"}
    end = _ends(events)
    assert end["type"] == "error" and "1 second" in end["message"]


def test_refuses_without_a_claude_ai_login(tmp_path):
    rig = Rig(tmp_path, {})
    rig.method = "apiKey"
    events = rig.ask()
    assert len(events) == 1 and events[0]["type"] == "error"
    assert events[0]["message"] == (
        "Chat needs the Claude app signed in with your claude.ai account; found apiKey. "
        "Run claude auth login.")
    rig.method = None
    assert "found no login" in rig.ask()[0]["message"]
    assert rig.calls() == []


def test_child_never_sees_api_keys(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("x"), _result()]}},
              env={"ANTHROPIC_API_KEY": "x", "CLAUDE_CODE_USE_BEDROCK": "1", "KEEP_ME": "1"})
    rig.ask()
    (call,) = rig.calls()
    assert "ANTHROPIC_API_KEY" not in call["env"] and "CLAUDE_CODE_USE_BEDROCK" not in call["env"]
    assert "KEEP_ME" in call["env"]


AWS = {"CLAUDE_CODE_USE_BEDROCK": "1", "AWS_PROFILE": "dev", "AWS_REGION": "us-west-2"}


def test_aws_env_takes_only_the_aws_sign_in_and_only_when_selected():
    env = {**AWS, "ANTHROPIC_MODEL": "m", "ANTHROPIC_BEDROCK_BASE_URL": "u", "ANTHROPIC_API_KEY": "k",
           "CLAUDE_CODE_USE_VERTEX": "1", "HOME": "/h"}
    assert chat.aws_env(env) == {**AWS, "ANTHROPIC_MODEL": "m", "ANTHROPIC_BEDROCK_BASE_URL": "u"}
    for off in ("", "0", "false"):
        assert chat.aws_env({**env, "CLAUDE_CODE_USE_BEDROCK": off}) == {}
    assert chat.aws_env({"AWS_PROFILE": "dev"}) == {}
    for selector in ("CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_AWS"):
        assert chat.aws_env({selector: "1"}) == {selector: "1"}


def test_child_env_follows_the_page_not_the_server():
    server = {"HOME": "/h", "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_PROFILE": "other",
              "AWS_ACCESS_KEY_ID": "old", "ANTHROPIC_MODEL": "aws-model", "ANTHROPIC_API_KEY": "k"}
    assert chat.child_env(server) == {"HOME": "/h"}
    assert chat.child_env(server, AWS) == {"HOME": "/h", **AWS}
    # a claude.ai server keeps the model the person chose
    assert chat.child_env({"ANTHROPIC_MODEL": "opus"}) == {"ANTHROPIC_MODEL": "opus"}


def test_an_aws_session_chats_through_its_own_sign_in(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("x"), _result()]}},
              env={"ANTHROPIC_API_KEY": "k"})
    rig.method = "third_party"
    assert _ends(rig.ask(page=rig.page(aws_env=AWS)))["type"] == "done"
    assert {k: rig.login_env.get(k) for k in AWS} == AWS   # checked with the environment the child gets
    (call,) = rig.calls()
    assert set(AWS) <= set(call["env"]) and "ANTHROPIC_API_KEY" not in call["env"]


def test_third_party_without_an_aws_page_and_api_keys_on_one_are_refused(tmp_path):
    rig = Rig(tmp_path, {})
    rig.method = "third_party"
    assert "found third_party" in _ends(rig.ask())["message"]
    rig.method = "apiKey"
    message = _ends(rig.ask(page=rig.page(aws_env=AWS)))["message"]
    assert "AWS" in message and "found apiKey" in message and "claude auth login" not in message
    assert rig.calls() == []


def test_an_aws_login_failure_does_not_suggest_claude_auth_login(tmp_path):
    rig = Rig(tmp_path, {"fresh": {"lines": [_init("P1"), _result(True, "Token expired, login again")]}})
    rig.method = "third_party"
    message = _ends(rig.ask(page=rig.page(session_id=None, aws_env=AWS)))["message"]
    assert "claude auth login" not in message and "aws sso login" in message


def _wait_for_call(rig, n=1):
    deadline = time.monotonic() + 5
    while len(rig.calls()) < n:
        assert time.monotonic() < deadline, "fake claude never started"
        time.sleep(0.02)


def test_busy_and_cancel(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("a"), {"sleep": 10}, _result()]}})
    events = []
    t = threading.Thread(target=rig.runner.ask, args=(rig.page(), "Why?", None, CHAT_ID, events.append))
    t.start()
    _wait_for_call(rig)
    with pytest.raises(chat.Busy):
        rig.ask()
    start = time.monotonic()
    assert rig.runner.cancel("market") is True
    t.join(5)
    assert not t.is_alive() and time.monotonic() - start < 2
    assert _ends(events) == {"type": "error", "message": "Stopped."}
    assert rig.runner.cancel("market") is False


def test_broken_pipe_kills_the_process_and_releases_the_page(tmp_path):
    rig = Rig(tmp_path, {
        "fork": {"lines": [_init("F1"), _text("a"), {"sleep": 10}, _result()]},
        "resume": {"lines": [_init("F1"), _text("b"), _result()]},
    })

    def emit(event):
        raise BrokenPipeError

    start = time.monotonic()
    rig.runner.ask(rig.page(), "Why?", None, CHAT_ID, emit)
    assert time.monotonic() - start < 2
    assert rig.runner.chat("market", CHAT_ID)["msgs"][-1] == {"a": "a", "note": None, "error": chat.CLOSED}
    assert _ends(rig.ask()) == {"type": "done", "mode": "session"}


def test_garbage_and_early_exit_end_in_one_error(tmp_path):
    rig = Rig(tmp_path, {"fresh": {"lines": ["oops"], "exit": 1}})
    events = rig.ask(page=rig.page(session_id=None))
    assert _ends(events)["type"] == "error"
    assert [e["type"] for e in events] == ["error"]
    (tmp_path / "script.json").write_text(json.dumps(
        {"fresh": {"lines": [_init("P2"), _text("ok"), _result()]}}))
    assert _ends(rig.ask(page=rig.page(session_id=None))) == {"type": "done", "mode": "page"}


def test_each_chat_has_its_own_session_and_transcript(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("x **y**"), _result()]},
                         "resume": {"lines": [_init("F1"), _text("z"), _result()]}})
    rig.ask(card="flows")
    rig.ask("Another", chat_id="chat-0002")
    assert "--fork-session" in rig.calls()[1]["argv"]
    rig.ask("Back to the first")
    assert "--fork-session" not in rig.calls()[2]["argv"]
    assert [c["id"] for c in rig.runner.chats("market")] == [CHAT_ID, "chat-0002"]
    got = rig.runner.chat("market", CHAT_ID)
    assert got["msgs"] == [
        {"q": "Why?", "about": "Flows"}, {"a": "x **y**", "note": None, "error": None},
        {"q": "Back to the first", "about": None}, {"a": "z", "note": None, "error": None}]
    assert "session" not in got and "cwd" not in got   # the page has no use for them


def test_a_refused_first_question_saves_no_chat(tmp_path):
    rig = Rig(tmp_path, {})
    rig.method = None
    assert _ends(rig.ask())["type"] == "error"
    assert rig.runner.chats("market") == []


def test_deleting_a_running_chat_stops_it_and_it_stays_deleted(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("a"), {"sleep": 10}, _result()]}})
    events = []
    t = threading.Thread(target=rig.runner.ask, args=(rig.page(), "Why?", None, CHAT_ID, events.append))
    t.start()
    deadline = time.monotonic() + 5
    while not events:
        assert time.monotonic() < deadline, "no answer text"
        time.sleep(0.02)
    assert rig.runner.delete("market", CHAT_ID) is True
    t.join(5)
    assert not t.is_alive() and _ends(events)["message"] == "Stopped."
    assert rig.runner.chats("market") == [] and rig.runner.delete("market", CHAT_ID) is False


def test_session_mode_is_told_how_to_run_scripts(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("x"), _result()]}})
    rig.ask()
    (call,) = rig.calls()
    argv = call["argv"]
    assert argv[argv.index("--append-system-prompt") + 1] == chat.script_hint(sys.executable, chat.PLUGIN_ROOT) + "\n" + chat.CHART_HINT
    assert call["stdin"] == chat.wrap_question("market", "2026-12-20 10:00", "Why?", None)


def test_page_mode_prompt_says_how_to_run_scripts(tmp_path):
    rig = Rig(tmp_path, {"fresh": {"lines": [_init("P1"), _text("x"), _result()]}})
    rig.ask(page=rig.page(session_id=None))
    argv = rig.calls()[0]["argv"]
    assert chat.script_hint(sys.executable, chat.PLUGIN_ROOT) in argv[argv.index("--append-system-prompt") + 1]


def test_slow_tool_work_after_the_session_starts_is_not_a_resume_failure(tmp_path):
    rig = Rig(tmp_path, {
        "fork": {"lines": [_init("F1"), {"sleep": 0.4}, _tool(), {"sleep": 0.4}, _tool(),
                           {"sleep": 0.4}, _text("slow answer"), _result()]},
        "fresh": {"lines": [_init("P1"), _text("page"), _result()]},
    }, first_text_s=0.5)
    events = rig.ask()
    assert {"type": "status", "text": NOTE} not in events
    assert {"type": "text", "text": "slow answer"} in events
    assert _ends(events) == {"type": "done", "mode": "session"}
    assert len(rig.calls()) == 1
    assert rig.session() == ("F1", "session", "2026-12-20 10:00")


def test_an_error_after_the_session_starts_does_not_fall_back(tmp_path):
    rig = Rig(tmp_path, {
        "fork": {"lines": [_init("F1"), _result(True, "Overloaded")], "exit": 1},
        "fresh": {"lines": [_init("P1"), _text("page"), _result()]},
    })
    events = rig.ask()
    assert events == [{"type": "error", "message": "Overloaded"}]
    assert len(rig.calls()) == 1
    assert rig.session() == ("F1", "session", "2026-12-20 10:00")


def test_error_result_without_a_message_says_claude_could_not_answer(tmp_path):
    rig = Rig(tmp_path, {"fresh": {"lines": [_init("P1"), _result(True, None)], "exit": 1}})
    events = rig.ask(page=rig.page(session_id=None))
    assert events == [{"type": "error", "message": "Claude could not answer."}]


def _old_chat(rig, **over):
    rig.store.put("market", _saved("chat-old1", build="2026-12-19 10:00", session="OLD", cwd=str(rig.tmp), **over))


def test_a_chat_about_an_earlier_build_continues_its_own_session(tmp_path):
    rig = Rig(tmp_path, {"resume": {"lines": [_init("OLD"), _text("still"), _result()]}})
    _old_chat(rig)
    page = rig.page()
    page.session_cwd = "/nowhere"   # the new build's folder; the old session resumes from its own
    assert _ends(rig.ask(chat_id="chat-old1", page=page)) == {"type": "done", "mode": "session"}
    (call,) = rig.calls()
    assert call["argv"][call["argv"].index("--resume") + 1] == "OLD" and "--fork-session" not in call["argv"]
    assert call["cwd"] == str(Path(tmp_path).resolve())
    assert "built 2026-12-19 10:00" in call["stdin"] and "rebuilt 2026-12-20 10:00" in call["stdin"]
    assert rig.logins == [str(rig.claude)]   # possibly days later: the login is checked again
    assert rig.runner.chat("market", "chat-old1")["build"] == "2026-12-19 10:00"


def test_an_earlier_chat_whose_session_is_gone_becomes_read_only(tmp_path):
    # what claude 2.x prints for --resume with a session it no longer has
    gone = {"type": "result", "is_error": True, "errors": ["No conversation found with session ID: OLD"]}
    rig = Rig(tmp_path, {"resume": {"lines": [gone], "exit": 1}, "fresh": {"lines": [_init("P1"), _text("no"), _result()]}})
    _old_chat(rig)
    for _ in range(2):
        assert rig.ask(chat_id="chat-old1") == [{"type": "error", "message": chat.EXPIRED, "expired": True}]
    assert len(rig.calls()) == 1   # never answered from the new build, and not tried again
    assert rig.runner.chat("market", "chat-old1")["expired"] is True


def test_another_failure_leaves_an_earlier_chat_open(tmp_path):
    rig = Rig(tmp_path, {"resume": {"lines": [_result(True, "Overloaded")], "exit": 1}})
    _old_chat(rig)
    assert rig.ask(chat_id="chat-old1") == [{"type": "error", "message": "Overloaded"}]
    assert rig.runner.chat("market", "chat-old1")["expired"] is False


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_tool_grandchildren_die_even_when_claude_already_exited(tmp_path):
    pidfile = tmp_path / "grandchild.pid"
    rig = Rig(tmp_path, {"fresh": {"spawn": str(pidfile), "lines": [_init("P1"), _text("x"), _result()]}})
    assert _ends(rig.ask(page=rig.page(session_id=None))) == {"type": "done", "mode": "page"}
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 3
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        assert not _alive(pid), "the tool grandchild outlived the answer"
    finally:
        if _alive(pid):
            os.kill(pid, 9)


def test_wrap_question_names_a_tile():
    head = chat.wrap_question("market", "2026-12-20 10:00", "", None)
    assert chat.wrap_question("market", "2026-12-20 10:00", "Why?", "S&P 500", kind="tile") == (
        head + "About the S&P 500 tile. Why?"
    )


def test_tile_subject_is_cleaned_and_capped():
    assert chat.subject("tile:S&P 500", {}) == ("S&P 500", "tile")
    assert chat.subject("tile:  10y\n  yield ", {}) == ("10y yield", "tile")
    assert chat.subject("tile:" + "x" * 100, {}) == ("x" * 40, "tile")
    assert chat.subject("tile:   ", {}) is None
    assert chat.subject("pos-card", {"pos-card": "Positioning"}) == ("Positioning", "card")
    assert chat.subject("card:Income by\n month", {}) == ("Income by month", "card")
    assert chat.subject("card:" + "x" * 100, {}) == ("x" * 80, "card") and chat.subject("card: ", {}) is None
    assert chat.subject("nope", {"pos-card": "Positioning"}) is None
    assert chat.subject(None, {}) is None


def test_a_tile_question_reaches_claude_about_the_tile(tmp_path):
    rig = Rig(tmp_path, {"fork": {"lines": [_init("F1"), _text("Hi"), _result()]}})
    _ends(rig.ask(card="tile:S&P 500"))
    (a,) = rig.calls()
    assert a["stdin"] == chat.wrap_question("market", "2026-12-20 10:00", "Why?", "S&P 500", kind="tile")
