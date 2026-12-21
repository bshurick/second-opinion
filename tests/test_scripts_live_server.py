from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import urllib.request

import pytest

from scripts_util import load_script, run_json

BUILT = "2026-12-15T14:00:00+00:00"


@pytest.fixture
def mod():
    return load_script("get-started/scripts/live_server.py")


@pytest.fixture
def env(tmp_path, monkeypatch, mod):
    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("SECOND_OPINION_LIVE_FAKE_QUOTES", "1")
    yield tmp_path
    state = tmp_path / "data" / "live" / "server.json"
    try:
        pid = json.loads(state.read_text())["pid"]
    except (OSError, ValueError, KeyError):
        return
    mod.main(["stop"])
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def _brief(tmp_path, tag):
    frag = tmp_path / f"brief-{tag}.html"
    frag.write_text(f"<main>brief {tag}</main>")
    inp = tmp_path / f"brief-{tag}.json"
    inp.write_text(json.dumps({"built_at": BUILT, "params": {"accounts": [], "quotes": {}}, "proxies": {}}))
    return frag, inp


def _get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read().decode()


def test_ensure_starts_then_reuses(env, mod, capsys) -> None:
    f1, i1 = _brief(env, "one")
    rc, first = run_json(mod, ["ensure", "--page", f"brief={f1}", "--brief-input", str(i1), "--no-open"], capsys)
    assert rc == 0 and first["started"] is True
    assert "brief one" in _get(first["url"]["brief"])

    f2, i2 = _brief(env, "two")
    rc, second = run_json(mod, ["ensure", "--page", f"brief={f2}", "--brief-input", str(i2), "--no-open"], capsys)
    assert rc == 0 and second["started"] is False
    assert second["port"] == first["port"] and second["pid"] == first["pid"]
    assert "brief two" in _get(second["url"]["brief"])

    rc, st = run_json(mod, ["status"], capsys)
    assert st["running"] is True and st["pages"] == ["brief"]

    rc, out = run_json(mod, ["stop"], capsys)
    assert rc == 0 and out["stopped"] is True


def test_ensure_restarts_a_server_running_older_code(env, mod, capsys) -> None:
    """A reinstall changes the code on disk, not the running process: ensure restarts a server whose code differs."""
    f1, i1 = _brief(env, "one")
    rc, first = run_json(mod, ["ensure", "--page", f"brief={f1}", "--brief-input", str(i1), "--no-open"], capsys)
    state = env / "data" / "live" / "server.json"
    st = json.loads(state.read_text())
    assert rc == 0 and st["code"] == mod._code_digest()

    rc, again = run_json(mod, ["ensure", "--page", f"brief={f1}", "--brief-input", str(i1), "--no-open"], capsys)
    assert again["started"] is False and again["pid"] == first["pid"]  # same code: reused

    del st["code"]  # as a server started before the digest existed records it
    state.write_text(json.dumps(st))
    f2, i2 = _brief(env, "two")
    rc, second = run_json(mod, ["ensure", "--page", f"brief={f2}", "--brief-input", str(i2), "--no-open"], capsys)
    assert rc == 0 and second["started"] is True and second["pid"] != first["pid"]
    assert "brief two" in _get(second["url"]["brief"])
    assert not mod._alive(first["pid"])  # the old server ended, not left beside the new one


def test_ensure_rejects_missing_input(env, mod, capsys) -> None:
    f, _ = _brief(env, "x")
    rc, out = run_json(mod, ["ensure", "--page", f"brief={f}", "--brief-input", str(env / "nope.json"), "--no-open"], capsys)
    assert rc == 2 and "error" in out
    rc, _ = run_json(mod, ["ensure", "--page", f"brief={env / 'nope.html'}", "--brief-input", str(_brief(env, "y")[1]), "--no-open"], capsys)
    assert rc == 2


def test_stop_only_recorded_pid(env, mod, capsys, monkeypatch) -> None:
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    state = env / "data" / "live" / "server.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"pid": done.pid, "port": 1, "token": "t"}))
    sent = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)) if sig else (_ for _ in ()).throw(ProcessLookupError()))
    rc, out = run_json(mod, ["stop"], capsys)
    assert rc == 0 and out["stopped"] is False
    assert not state.exists() and sent == []


def test_state_file_permissions(env, mod, capsys) -> None:
    f, i = _brief(env, "p")
    rc, _ = run_json(mod, ["ensure", "--page", f"brief={f}", "--brief-input", str(i), "--no-open"], capsys)
    assert rc == 0
    assert (env / "data" / "live" / "server.json").stat().st_mode & 0o777 == 0o600


def _record(env, pid):
    state = env / "data" / "live" / "server.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"pid": pid, "port": 1, "token": "t"}))
    return state


def test_concurrent_ensure_starts_one_server(env, mod) -> None:
    import threading

    f, i = _brief(env, "c")
    args = ["--page", f"brief={f}", "--brief-input", str(i), "--no-open"]
    results, errors = [], []

    def go():
        try:
            results.append(mod.ensure(list(args)))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and len(results) == 2
    assert sorted(r["started"] for r in results) == [False, True]
    assert results[0]["port"] == results[1]["port"] and results[0]["pid"] == results[1]["pid"]


def test_stop_terminates_unresponsive_server_of_ours(env, mod, capsys) -> None:
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "live_server.py", "serve"])
    try:
        state = _record(env, proc.pid)
        rc, out = run_json(mod, ["stop"], capsys)
        assert rc == 0 and out["stopped"] is True
        assert proc.wait(timeout=5) is not None
        assert not state.exists()
    finally:
        proc.kill()
        proc.wait()


def test_stop_leaves_a_foreign_process_alone(env, mod, capsys) -> None:
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        state = _record(env, proc.pid)
        rc, out = run_json(mod, ["stop"], capsys)
        assert rc == 0 and out["stopped"] is False
        assert not state.exists() and proc.poll() is None
    finally:
        proc.kill()
        proc.wait()


def test_ensure_after_8pm_is_live_off(env, mod, capsys, monkeypatch) -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    monkeypatch.setattr(mod, "_now", lambda: datetime(2026, 12, 15, 21, 30, tzinfo=ZoneInfo("America/New_York")))
    f, i = _brief(env, "late")
    rc, out = run_json(mod, ["ensure", "--page", f"brief={f}", "--brief-input", str(i), "--no-open"], capsys)
    assert rc == 0 and out == {"live_off": True, "until": "2026-12-16T04:00:00-05:00"}
    assert not (env / "data" / "live" / "server.json").exists()


def test_register_unreachable_exits_5(env, mod, capsys, monkeypatch) -> None:
    import urllib.error

    def boom(*a, **kw):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(mod, "_running", lambda: {"pid": 1, "port": 1, "token": "t", "code": mod._code_digest()})
    monkeypatch.setattr(mod.urllib.request, "urlopen", boom)
    f, i = _brief(env, "u")
    rc, out = run_json(mod, ["ensure", "--page", f"brief={f}", "--brief-input", str(i), "--no-open"], capsys)
    assert rc == 5 and out["code"] == "SERVER_UNREACHABLE"


def test_second_ensure_with_open_tab_does_not_open_another(env, mod, capsys, monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(mod.webbrowser, "open", lambda url: opened.append(url))
    f1, i1 = _brief(env, "one")
    rc, first = run_json(mod, ["ensure", "--page", f"brief={f1}", "--brief-input", str(i1)], capsys)
    assert rc == 0 and opened == [first["url"]["brief"]]
    stream = urllib.request.urlopen(first["url"]["brief"].rsplit("/", 1)[0] + "/stream?page=brief", timeout=5)
    try:
        # the response headers arrive only after the server has subscribed the stream
        f2, i2 = _brief(env, "two")
        rc, second = run_json(mod, ["ensure", "--page", f"brief={f2}", "--brief-input", str(i2)], capsys)
        assert rc == 0 and second["url"]["brief"] == first["url"]["brief"]
        assert opened == [first["url"]["brief"]]
        line = stream.readline()
        while line in (b"\n", b": ping\n"):
            line = stream.readline()
        assert json.loads(line[6:]) == {"reload": True}
    finally:
        stream.close()


def test_ensure_sends_the_session_fields(env, mod, capsys, monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(mod, "_running", lambda: {"pid": 1, "port": 1, "token": "t", "code": mod._code_digest()})
    monkeypatch.setattr(mod, "_post_register", lambda st, body: sent.append(body) or {"ok": True})
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/opt/bin/claude" if name == "claude" else None)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "sess-42")
    monkeypatch.chdir(env)
    f, i = _brief(env, "s")
    rc, _ = run_json(mod, ["ensure", "--page", f"brief={f}", "--brief-input", str(i), "--no-open"], capsys)
    assert rc == 0
    assert sent[0]["session_id"] == "sess-42"
    assert sent[0]["session_cwd"] == os.getcwd()
    assert sent[0]["claude_path"] == "/opt/bin/claude"

    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    rc, _ = run_json(mod, ["ensure", "--page", f"brief={f}", "--brief-input", str(i), "--no-open"], capsys)
    assert rc == 0 and "session_id" not in sent[1]
