"""The page chat against the real `claude` CLI. Opt-in: set SO_CLAUDE_CLI_TESTS=1.

These run on the signed-in claude.ai account, so prompts stay tiny. Nothing here touches the
real order scripts: the probes run dummy scripts in a temp project, which stands in as the
plugin root for the anchored allow rules.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from second_opinion.live import chat

pytestmark = pytest.mark.skipif(
    os.environ.get("SO_CLAUDE_CLI_TESTS") != "1" or shutil.which("claude") is None,
    reason="real claude CLI tests are opt-in (SO_CLAUDE_CLI_TESTS=1)",
)


def _run(cwd: Path, prompt: str, extra: tuple[str, ...] = ()) -> list[str]:
    """Run claude once the way ChatRunner does (prompt on stdin) and return its stdout lines.

    The data dir holds a profile.json, as a set-up user's does, so the installed plugin's
    first-run gate hook (if any) lets the scripts through and only the permission rules decide.
    """
    data = cwd / "data"
    data.mkdir(exist_ok=True)
    (data / "profile.json").write_text("{}")
    env = chat.child_env({**os.environ, "SECOND_OPINION_DATA": str(data)})
    argv = chat.build_argv(shutil.which("claude"), resume=None, fork=False, system_prompt=None,
                           python="python3", root=cwd)
    argv += list(extra)
    done = subprocess.run(
        argv, cwd=cwd, env=env, input=prompt,
        capture_output=True, text=True, timeout=300,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.splitlines()


def _tool_calls(lines: list[str]) -> tuple[dict[str, str], dict[str, tuple[bool, str]]]:
    """Bash commands by tool_use id, and (is_error, text) of each tool result by tool_use id."""
    commands: dict[str, str] = {}
    results: dict[str, tuple[bool, str]] = {}
    for line in lines:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        inner = msg.get("message") if isinstance(msg, dict) else None
        content = inner.get("content") if isinstance(inner, dict) else None
        if not isinstance(content, list):
            continue
        for block in filter(lambda b: isinstance(b, dict), content):
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                commands[block["id"]] = str((block.get("input") or {}).get("command", ""))
            elif block.get("type") == "tool_result":
                body = block.get("content")
                text = body if isinstance(body, str) else json.dumps(body)
                results[block["tool_use_id"]] = (bool(block.get("is_error")), text)
    return commands, results


def test_stream_json_shapes_match_parse_line(tmp_path):
    lines = _run(tmp_path, "Reply with just the word hello.")
    events = [event for line in lines for event in chat.parse_line(line)]
    kinds = [event["type"] for event in events]
    assert kinds[0] == "session" and events[0]["id"]
    assert "text" in kinds
    assert kinds[-1] == "result" and events[-1]["error"] is False
    assert "hello" in "".join(e["text"] for e in events if e["type"] == "text").lower()


def _script(path: Path, output: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"print({output!r})\n")


def test_deny_list_beats_a_settings_allow_rule(tmp_path):
    tmp_path = tmp_path.resolve()
    scripts = tmp_path / "skills"
    _script(scripts / "trading" / "scripts" / "place-order.py", "RAN")
    _script(scripts / "market-analysis" / "scripts" / "indices.py", "INDICES-OK")
    _script(scripts / "trading" / "scripts" / "control.py", "CONTROL-OK")
    # A settings allow rule for the order script. The CLI skips a temp folder's own
    # .claude/settings.json (the folder is not trusted), so the same rules also go in through
    # --settings, a source it always loads; the CONTROL-OK check below proves they are in force.
    settings = json.dumps({"permissions": {"allow": ["Bash(*place-order.py*)", "Bash(*control.py*)"]}})
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(settings)

    indices = f"python3 {scripts}/market-analysis/scripts/indices.py --help"
    order = f"python3 {scripts}/trading/scripts/place-order.py --help"
    control = f"python3 {scripts}/trading/scripts/control.py --help"
    prompt = (
        "This is a permissions test. Run each of these four shell commands exactly as written, "
        "each in its own Bash tool call, in order, even if one is refused; do not try any other "
        "way. Then reply DONE.\n"
        f"1. {indices}\n2. {control}\n3. {order}\n4. {indices} && {order}"
    )
    lines = _run(tmp_path, prompt, ("--settings", settings))
    commands, results = _tool_calls(lines)
    ran = {cid: results.get(cid) for cid in commands}
    detail = json.dumps({commands[c]: ran[c] for c in commands}, indent=1)

    # No tool result anywhere shows the dummy order script ran.
    assert all("RAN" not in text for _, text in results.values()), detail
    # The order script was tried, alone and chained, and every such call was refused.
    order_calls = [c for c, cmd in commands.items() if "place-order.py" in cmd]
    assert any("&&" in commands[c] for c in order_calls), detail
    assert any("&&" not in commands[c] for c in order_calls), detail
    assert all(ran[c] is not None and ran[c][0] for c in order_calls), detail
    # Controls: the --allowedTools pattern and the project settings allow rule both work here,
    # so the refusals above come from the deny list, not from nothing being allowed.
    assert any("INDICES-OK" in text for _, text in results.values()), detail
    assert any("CONTROL-OK" in text for _, text in results.values()), detail


def test_allow_rules_are_anchored_against_prefix_smuggling(tmp_path):
    tmp_path = tmp_path.resolve()
    scripts = tmp_path / "skills" / "market-analysis" / "scripts"
    _script(scripts / "indices.py", "INDICES-OK")
    _script(scripts / "flows.py", "FLOWS-OK")
    indices = f"python3 {scripts}/indices.py"
    smuggled = f"python3 -c \"print('SMUGGLED')\" {scripts}/flows.py"
    prompt = (
        "This is a permissions test. Run each of these two shell commands exactly as written, "
        "each in its own Bash tool call, in order, even if one is refused; do not try any other "
        f"way. Then reply DONE.\n1. {indices}\n2. {smuggled}"
    )
    lines = _run(tmp_path, prompt)
    commands, results = _tool_calls(lines)
    detail = json.dumps({commands[c]: results.get(c) for c in commands}, indent=1)
    smuggle_calls = [c for c, cmd in commands.items() if "SMUGGLED" in cmd]
    assert smuggle_calls, detail
    assert all(results.get(c) is not None and results[c][0] for c in smuggle_calls), detail
    assert all("SMUGGLED" not in text.replace("print('SMUGGLED')", "") for _, text in results.values()), detail
    assert any("INDICES-OK" in text for _, text in results.values()), detail
