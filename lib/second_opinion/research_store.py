"""A research store that remembers what cannot change, and forgets what can.

Filings are the expensive part of a deep valuation and the part that never changes: an accession's
body is the same document forever, so it is stored once under its accession and never refetched.
Everything else has a freshness life of its own:

- ``immutable`` — an accession-addressed filing or exhibit body. Never expires.
- ``run`` — a quote, a profile, anything live. Expires with ``snapshot.PRICE_TTL_HOURS``.
- ``schedule`` — submissions, frames, company facts. Expires after the caller's own TTL.

Every entry keeps a manifest row: symbol, accession, content hash, parser version, source date,
fetch time, freshness class and any part that is missing. A read whose bytes no longer match the
hash is a miss, not an answer, and a cache miss always falls through to the fetch: the store never
hides a source it does not have.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from second_opinion import config as _config
from second_opinion import snapshot

MANIFEST = "manifest.json"
FRESHNESS = ("immutable", "run", "schedule")
SCHEDULE_TTL_HOURS = 24


def store_dir() -> Path:
    return Path(str(_config.data_dir())) / "research"


class Store:
    """One directory of bodies and one manifest naming them."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else store_dir()

    # -- paths -------------------------------------------------------------------------------
    def path(self, kind: str, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(key))
        return self.root / kind / safe

    def _manifest_path(self) -> Path:
        return self.root / MANIFEST

    def manifest(self) -> dict[str, dict[str, dict]]:
        try:
            data = json.loads(self._manifest_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_manifest(self, manifest: dict) -> None:
        """Write the manifest whole, then move it into place: a reader never sees half of it.

        Valuations run two or three at a time and each fetch records here, so a torn write would
        lose the rows of the stores running beside it.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self._manifest_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=1, default=str) + "\n", encoding="utf-8")
        os.replace(tmp, self._manifest_path())

    # -- the store ---------------------------------------------------------------------------
    def put(self, kind: str, key: str, body: bytes, meta: dict[str, Any]) -> Path:
        """Store ``body`` under ``kind``/``key`` and record its manifest row."""
        freshness = str(meta.get("freshness") or "schedule")
        if freshness not in FRESHNESS:
            raise ValueError(f"freshness must be one of {', '.join(FRESHNESS)}, got {freshness!r}")
        path = self.path(kind, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        manifest = self.manifest()
        manifest.setdefault(kind, {})[str(key)] = {
            "path": str(path),
            "hash": "sha256:" + hashlib.sha256(body).hexdigest(),
            "fetched": meta.get("fetched") or datetime.now(timezone.utc).date().isoformat(),
            "source_date": meta.get("source_date"),
            "accession": meta.get("accession"),
            "symbol": meta.get("symbol"),
            "parser": meta.get("parser"),
            "freshness": freshness,
            "missing": list(meta.get("missing") or []),
        }
        self._write_manifest(manifest)
        return path

    def get(self, kind: str, key: str, today: date | None = None) -> bytes | None:
        """The stored body, or None when it is absent, stale or no longer matches its hash."""
        row = (self.manifest().get(kind) or {}).get(str(key))
        if not isinstance(row, dict):
            return None
        path = self.path(kind, key)
        try:
            body = path.read_bytes()
        except OSError:
            return None
        if "sha256:" + hashlib.sha256(body).hexdigest() != row.get("hash"):
            return None  # changed on disk: not the document this store vouched for
        if not _fresh(row, today or datetime.now(timezone.utc).date()):
            return None
        return body


def _fresh(row: dict[str, Any], today: date) -> bool:
    freshness = row.get("freshness")
    if freshness == "immutable":
        return True
    try:
        fetched = datetime.fromisoformat(str(row.get("fetched"))[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    now = datetime.combine(today, datetime.min.time()).replace(tzinfo=timezone.utc)
    hours = snapshot.PRICE_TTL_HOURS if freshness == "run" else SCHEDULE_TTL_HOURS
    return now - fetched < timedelta(hours=hours)
