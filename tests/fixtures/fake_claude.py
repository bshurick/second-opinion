#!/usr/bin/env python3
"""A stand-in `claude` CLI for the page-chat tests.

FAKE_CLAUDE_SCRIPT names a JSON file of {"fork"|"resume"|"fresh": {"lines": [...], "sleep_before": s,
"exit": n, "spawn": pidfile}}; the key is picked from argv (--fork-session, else --resume, else fresh). A line that is a
string is printed as-is, a dict {"sleep": s} pauses, any other dict is printed as JSON. Each run appends
{"argv", "cwd", "env", "stdin"} as one JSON line to FAKE_CLAUDE_LOG. With "spawn", it first starts a
`sleep 30` grandchild (as a tool call would) and writes its pid to that file.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time


def main() -> int:
    argv = sys.argv[1:]
    mode = "fork" if "--fork-session" in argv else "resume" if "--resume" in argv else "fresh"
    stdin = sys.stdin.read()
    log = os.environ.get("FAKE_CLAUDE_LOG")
    if log:
        with open(log, "a") as fh:
            fh.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "env": sorted(os.environ),
                                 "stdin": stdin}) + "\n")
    with open(os.environ["FAKE_CLAUDE_SCRIPT"]) as fh:
        script = json.load(fh)[mode]
    if script.get("spawn"):
        child = subprocess.Popen(["sleep", "30"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(script["spawn"], "w") as fh:
            fh.write(str(child.pid))
    time.sleep(script.get("sleep_before", 0))
    for line in script.get("lines", []):
        if isinstance(line, dict) and "sleep" in line:
            time.sleep(line["sleep"])
            continue
        print(line if isinstance(line, str) else json.dumps(line), flush=True)
    return int(script.get("exit", 0))


if __name__ == "__main__":
    sys.exit(main())
