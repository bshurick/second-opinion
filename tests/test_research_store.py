"""research_store.py: an accession-addressed research store that remembers what cannot change."""

from __future__ import annotations

import datetime as dt

import pytest

from second_opinion import edgar, research_store

TODAY = dt.date(2026, 9, 27)


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SECOND_OPINION_DATA", str(tmp_path))
    return tmp_path


def test_an_immutable_body_is_stored_once_and_comes_back_identical(tmp_path) -> None:
    store = research_store.Store(tmp_path / "research")
    assert store.get("filing", "0000320193-26-000001") is None
    store.put("filing", "0000320193-26-000001", b"<html>10-K</html>", {"symbol": "AAPL", "accession": "0000320193-26-000001",
                                                                      "source_date": "2026-02-20", "freshness": "immutable"})
    assert store.get("filing", "0000320193-26-000001") == b"<html>10-K</html>"
    manifest = store.manifest()
    entry = manifest["filing"]["0000320193-26-000001"]
    assert entry["hash"].startswith("sha256:") and entry["freshness"] == "immutable"
    assert entry["missing"] == []


def test_a_run_entry_expires_and_an_immutable_one_never_does(tmp_path) -> None:
    store = research_store.Store(tmp_path / "research")
    store.put("quote", "AAPL", b'{"price": 200}', {"freshness": "run", "fetched": TODAY.isoformat()})
    store.put("filing", "acc-1", b"body", {"freshness": "immutable", "fetched": TODAY.isoformat()})
    assert store.get("quote", "AAPL", today=TODAY) is not None
    assert store.get("quote", "AAPL", today=TODAY + dt.timedelta(days=1)) is None
    assert store.get("filing", "acc-1", today=TODAY + dt.timedelta(days=900)) == b"body"


def test_a_corrupt_entry_is_a_miss_not_a_wrong_answer(tmp_path) -> None:
    store = research_store.Store(tmp_path / "research")
    store.put("filing", "acc-2", b"body", {"freshness": "immutable"})
    store.path("filing", "acc-2").write_bytes(b"changed on disk")
    assert store.get("filing", "acc-2") is None


def test_a_manifest_records_what_is_missing(tmp_path) -> None:
    store = research_store.Store(tmp_path / "research")
    store.put("filing", "acc-3", b"body", {"freshness": "immutable", "missing": ["exhibit 10.1"]})
    assert store.manifest()["filing"]["acc-3"]["missing"] == ["exhibit 10.1"]


def test_the_edgar_library_serves_a_filing_body_from_the_store(monkeypatch, tmp_path) -> None:
    calls = []

    def fetch(url, user_agent):
        calls.append(url)
        return b"filing body"

    monkeypatch.setattr(edgar, "_fetch", fetch)
    url = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/aapl-20260220.htm"
    assert edgar._cached_bytes(url, "aapl.htm") == b"filing body"
    assert edgar._cached_bytes(url, "aapl.htm") == b"filing body"
    assert calls == [url]  # an accession-addressed body is fetched once ever
