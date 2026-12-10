#!/usr/bin/env python3
"""Usage: industry_artifact.py from-scan --industries DIR [--as-of DATE]
       industry_artifact.py merge --path FILE --update FILE

The deep picker's canonical industry evidence: one dated artifact per industry for the run, so a
finalist's Industry role adds what is new instead of restating what the run already knows, and the
coordinator merges accepted updates back into one file (no two agents write it at once).

``from-scan`` turns each industry object in ``DIR/*.json`` into ``DIR/canonical-<slug>.json``: its
``topics`` ({"market-size", "competitors", "pricing-and-costs", "regulation",
"structural-threats"} to a claim) become dated claims, each matched to the scan's own ``evidence``
for its source and date. An industry object without ``topics`` still yields an artifact, with no
claims and the flag ``NO_TOPICS``: the scanner has to say which finding answers which question
before anyone can rely on it.

``merge`` folds ``--update`` (a file holding an artifact-shaped object) into ``--path``, keeping
every claim neither already holds, deduplicated on its topic, text and source. The file is written
whole, so the artifact is never half-updated.

Output: {"written": [paths], "artifacts": [{"industry", "claims", "path"}], "flags": [...]} for
``from-scan``; {"out", "industry", "claims", "added", "flags"} for ``merge``. Exit 2 with
``{"error"}`` on a malformed object, an artifact that is not an artifact, or a missing folder.
stdin is unused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / "lib"))

from second_opinion import industry, output  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"industry_artifact.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="industry_artifact.py", add_help=False)
    sub = p.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("from-scan", add_help=False)
    scan.add_argument("--industries", required=True)
    scan.add_argument("--as-of", dest="as_of")
    m = sub.add_parser("merge", add_help=False)
    m.add_argument("--path", required=True)
    m.add_argument("--update", required=True)
    return p


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-") or "industry"


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def do_from_scan(ns) -> dict:
    folder = Path(ns.industries).expanduser()
    if not folder.is_dir():
        raise InvalidInput(f"{folder} is not a folder of industry files")
    as_of = ns.as_of or dt.date.today().isoformat()
    written, artifacts, flags = [], [], []
    for path in sorted(folder.glob("*.json")):
        if path.name.startswith("canonical-"):
            continue
        data = _read(path)
        rows = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
        for obj in rows:
            if not isinstance(obj, dict) or not obj.get("industry"):
                continue
            topics = obj.get("topics") if isinstance(obj.get("topics"), dict) else {}
            if not topics:
                flags.append({"code": "NO_TOPICS", "message": f"{obj['industry']}: the scan gives no topics, so its artifact has no claims yet"})
            try:
                art = industry.artifact(obj, as_of, "industry scan", topics)
            except ValueError as exc:
                raise InvalidInput(f"{path.name}: {exc}") from exc
            out = folder / f"canonical-{slug(obj['industry'])}.json"
            existing = _read(out)
            if out.is_file() and not isinstance(existing, dict):
                raise InvalidInput(f"{out.name} is not readable as an artifact; fix or move it rather than lose its claims")
            if isinstance(existing, dict) and isinstance(existing.get("claims"), list):
                art = industry.merge(existing, art)
            out.write_text(json.dumps(art, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            written.append(str(out))
            artifacts.append({"industry": art["industry"], "claims": len(art["claims"]), "path": str(out)})
    return {"written": written, "artifacts": artifacts, "flags": flags}


def do_merge(ns) -> dict:
    path = Path(ns.path).expanduser()
    update = _read(Path(ns.update).expanduser())
    if not isinstance(update, dict):
        raise InvalidInput(f"{ns.update} is not an artifact-shaped JSON object")
    existing = _read(path)
    if path.is_file() and existing is None:
        raise InvalidInput(f"{path} is not readable as an artifact; fix or move it rather than lose its claims")
    if existing is None:
        new = update
        added = len(new.get("claims") or [])
    else:
        before = len(existing.get("claims") or [])
        try:
            new = industry.merge(existing, update)
        except ValueError as exc:
            raise InvalidInput(f"{path}: {exc}") from exc
        added = len(new["claims"]) - before
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"out": str(path), "industry": new.get("industry"), "claims": len(new.get("claims") or []), "added": added, "flags": []}


def run(args: list[str]) -> dict:
    ns = parser().parse_args(args)
    return do_from_scan(ns) if ns.command == "from-scan" else do_merge(ns)


def main(argv: list[str] | None = None) -> int:
    return output.run(run, argv)


if __name__ == "__main__":
    sys.exit(main())
