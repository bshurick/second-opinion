#!/usr/bin/env python3
"""Usage: deep_resume.py --case DIR

What a deep rerun of this case has to redo. Reads only the case folder: each research role's
findings file (`research/forensic.md`, `segments.md`, `claims.md`, `industry.md`), the belief ledger
and the run history. A role is reused when its file is there and no belief it owns was marked
contradicted or doubtful after; otherwise it is in `todo`, with the beliefs that sent it back.

The ledger is a list of entries or `{"entries": [...]}`; an entry counts when its `verdict` is
`contradicted` or `doubtful`, it lists the roles it touches in `roles` (else every role that reads
the filings), and its evidence (`for` entries) carries a date.

Output: {"case", "state": {"roles": {role: {"file", "present", "date", "contradicted"}},
"todo": [...], "reused": [...], "contradicted": [belief ids], "model_digest", "last_run"},
"flags": [{"code", "message"}]}. `ROLES_MISSING` names the findings files that are absent.
Exit 2 with {"error"} when the case folder does not exist. stdin is unused.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

from second_opinion import output, resume  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"deep_resume.py: {message}")


def run(args: list[str]) -> dict:
    p = _Parser(prog="deep_resume.py", add_help=False)
    p.add_argument("--case", required=True)
    ns = p.parse_args(args)
    case = Path(ns.case).expanduser()
    if not case.is_dir():
        raise InvalidInput(f"{case} is not a case folder")
    state = resume.state(case)
    flags = []
    missing = [state["roles"][r]["file"] for r in state["roles"] if not state["roles"][r]["present"]]
    if missing:
        flags.append({"code": "ROLES_MISSING", "message": f"no findings for {', '.join(missing)}; those roles are in todo"})
    if state["contradicted"]:
        flags.append({"code": "BELIEFS_CONTRADICTED", "message": f"contradicted or doubtful: {', '.join(str(b) for b in state['contradicted'])}"})
    return {"case": str(case), "state": state, "flags": flags}


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
