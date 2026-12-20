"""Intraday live quotes: previous official closes and the last minute bar."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo
from types import SimpleNamespace

import pytest
from second_opinion import market

pd = pytest.importorskip("pandas")
nan = float("nan")
NOW = datetime(2026, 12, 15, 10, 16, tzinfo=ZoneInfo("America/New_York"))


def _patch(monkeypatch, download) -> None:
    monkeypatch.setattr(market, "_yf", lambda: SimpleNamespace(download=download))


def _minute_frame(closes: dict[str, list[float]]):
    idx = pd.to_datetime(["2026-12-15 10:13", "2026-12-15 10:14", "2026-12-15 10:15"]).tz_localize("America/New_York")
    cols = pd.MultiIndex.from_product([list(closes), ["Close"]])
    df = pd.DataFrame(index=idx, columns=cols, dtype=float)
    for s, v in closes.items():
        df[(s, "Close")] = v
    return df


def test_previous_closes_skips_todays_row(monkeypatch) -> None:
    calls: list[dict] = []

    def download(tickers, **kw):
        calls.append({"tickers": tickers, **kw})
        idx = pd.to_datetime(["2026-12-12", "2026-12-14", "2026-12-15"])
        cols = pd.MultiIndex.from_product([["AAPL"], ["Close"]])
        return pd.DataFrame([[100.0], [101.5], [nan]], index=idx, columns=cols)

    _patch(monkeypatch, download)
    out = market.previous_closes(["aapl"], date(2026, 12, 15))
    assert out == {"AAPL": 101.5}
    assert len(calls) == 1 and calls[0]["period"] == "7d" and calls[0]["interval"] == "1d"


def test_previous_closes_ignores_a_priced_row_dated_today(monkeypatch) -> None:
    idx = pd.to_datetime(["2026-12-14", "2026-12-15"])
    df = pd.DataFrame({"Close": [50.0, 55.0]}, index=idx)
    _patch(monkeypatch, lambda tickers, **kw: df)
    assert market.previous_closes(["VTI"], date(2026, 12, 15)) == {"VTI": 50.0}


def test_live_quotes_uses_last_minute_bar(monkeypatch) -> None:
    calls: list[dict] = []

    def download(tickers, **kw):
        calls.append({"tickers": tickers, **kw})
        return _minute_frame({"^GSPC": [6980.0, 6990.0, nan]})

    _patch(monkeypatch, download)
    prev = {"^GSPC": 6900.0}
    out = market.live_quotes(["^GSPC"], None, prev, now=NOW)
    q = out["^GSPC"]
    assert q["price"] == 6990.0 and q["previous_close"] == 6900.0
    assert q["change_pct"] == round((6990.0 / 6900.0 - 1) * 100, 4)
    assert q["source"] == "yahoo" and q["realtime"] is False
    assert q["as_of"].startswith("2026-12-15T10:15:00") and q["as_of"].endswith("-05:00")
    assert calls[0]["period"] == "1d" and calls[0]["interval"] == "1m" and calls[0]["prepost"] is False


def test_live_quotes_prefers_hub(monkeypatch) -> None:
    calls: list[dict] = []

    def download(tickers, **kw):
        calls.append({"tickers": list(tickers)})
        return _minute_frame({"^GSPC": [1.0, 2.0, 3.0]})

    _patch(monkeypatch, download)
    hub = SimpleNamespace(quote=lambda syms: [{"symbol": "ADBE", "price": 400, "previous_close": 395, "source": "etrade", "realtime": True}])
    out = market.live_quotes(["ADBE", "^GSPC"], hub, {"ADBE": 390.0, "^GSPC": 2.0}, now=NOW)
    assert "ADBE" not in calls[0]["tickers"]
    assert out["ADBE"]["realtime"] is True and out["ADBE"]["source"] == "etrade" and out["ADBE"]["price"] == 400.0
    assert out["ADBE"]["previous_close"] == 395.0
    assert out["^GSPC"]["source"] == "yahoo"


def test_live_quotes_hub_none_falls_back(monkeypatch) -> None:
    _patch(monkeypatch, lambda tickers, **kw: _minute_frame({"AAPL": [1.0, 2.0, 3.0], "MSFT": [4.0, 5.0, 6.0]}))
    hub = SimpleNamespace(quote=lambda syms: None)
    out = market.live_quotes(["AAPL", "MSFT"], hub, {"AAPL": 2.0, "MSFT": 5.0}, now=NOW)
    assert out["AAPL"]["price"] == 3.0 and out["MSFT"]["source"] == "yahoo"


def test_live_quotes_omits_unpriced(monkeypatch) -> None:
    _patch(monkeypatch, lambda tickers, **kw: _minute_frame({"AAPL": [1.0, 2.0, 3.0]}))
    out = market.live_quotes(["AAPL", "ZZZZ", "MSFT"], None, {"AAPL": 2.0, "ZZZZ": 1.0}, now=NOW)
    assert set(out) == {"AAPL"}


def test_previous_closes_utc_stamped_daily_bars_use_own_date(monkeypatch) -> None:
    idx = pd.to_datetime(["2026-12-14 00:00", "2026-12-15 00:00"]).tz_localize("UTC")
    df = pd.DataFrame({"Close": [90000.0, 91000.0]}, index=idx)
    _patch(monkeypatch, lambda tickers, **kw: df)
    assert market.previous_closes(["BTC-USD"], date(2026, 12, 15)) == {"BTC-USD": 90000.0}


def test_live_quotes_hub_row_without_previous_close_uses_prev(monkeypatch) -> None:
    _patch(monkeypatch, lambda tickers, **kw: _minute_frame({"X": [1.0, 2.0, 3.0]}))
    hub = SimpleNamespace(quote=lambda syms: [{"symbol": "ADBE", "price": 400, "source": "etrade", "realtime": True}])
    out = market.live_quotes(["ADBE"], hub, {"ADBE": 390.0}, now=NOW)
    assert out["ADBE"]["previous_close"] == 390.0 and out["ADBE"]["change_pct"] == round((400 / 390 - 1) * 100, 4)


def test_live_quotes_drops_a_yahoo_bar_from_an_earlier_day(monkeypatch) -> None:
    # Saturday: Yahoo's 1d/1m frame is Friday's session, so its last bar is the previous close itself.
    idx = pd.to_datetime(["2026-12-11 15:58", "2026-12-11 15:59"]).tz_localize("America/New_York")
    cols = pd.MultiIndex.from_product([["GC=F", "BTC-USD"], ["Close"]])
    df = pd.DataFrame([[4000.0, 90000.0], [4001.0, 90100.0]], index=idx, columns=cols)
    btc_idx = pd.to_datetime(["2026-12-12 11:00"]).tz_localize("America/New_York")
    _patch(monkeypatch, lambda tickers, **kw: pd.concat([df[["GC=F"]], pd.DataFrame([[90500.0]], index=btc_idx, columns=pd.MultiIndex.from_product([["BTC-USD"], ["Close"]]))], axis=1))
    sat = datetime(2026, 12, 12, 11, 5, tzinfo=ZoneInfo("America/New_York"))
    out = market.live_quotes(["GC=F", "BTC-USD"], None, {"GC=F": 4001.0, "BTC-USD": 90000.0}, now=sat)
    assert "GC=F" not in out
    assert out["BTC-USD"]["price"] == 90500.0


def test_live_quotes_asks_the_hub_for_plain_tickers_only(monkeypatch) -> None:
    asked: list[list[str]] = []
    _patch(monkeypatch, lambda tickers, **kw: _minute_frame({s: [1.0, 2.0, 3.0] for s in tickers}))

    def quote(syms):
        asked.append(list(syms))
        return []

    market.live_quotes(["AAPL", "^GSPC", "GC=F", "BTC-USD", "VTI"], SimpleNamespace(quote=quote), {}, now=NOW)
    assert asked == [["AAPL", "VTI"]]


# After the close E*Trade rolls ``previousClose`` to the day's own close, so price == previous_close.
# Seen 2026-12-15 22:11 New York: VOO 633.02 / 633.02 while Yahoo's Dec 14 close was 641.02.
EVENING = datetime(2026, 12, 15, 22, 7, tzinfo=ZoneInfo("America/New_York"))


def _daily(rows: dict[str, list[float]], days: list[str]):
    idx = pd.to_datetime(days)
    cols = pd.MultiIndex.from_product([list(rows), ["Close"]])
    df = pd.DataFrame(index=idx, columns=cols, dtype=float)
    for s, v in rows.items():
        df[(s, "Close")] = v
    return df


def _rolled_hub(rows):
    return SimpleNamespace(quote=lambda syms: [r for r in rows if r["symbol"] in syms])


def test_day_changes_replaces_a_rolled_previous_close_after_the_close(monkeypatch) -> None:
    # Yahoo's daily download in the evening may not carry today's bar yet: Dec 14 is its last row.
    _patch(monkeypatch, lambda tickers, **kw: _daily({"VOO": [648.43, 641.02]}, ["2026-12-11", "2026-12-14"]))
    hub = _rolled_hub([{"symbol": "VOO", "price": 633.02, "previous_close": 633.02, "source": "etrade"}])
    out = market.day_changes(["VOO"], hub, now=EVENING)
    assert out["VOO"] == {"price": 633.02, "previous_close": 641.02, "source": "etrade"}


def test_day_changes_on_a_weekend_uses_the_close_before_the_last_session(monkeypatch) -> None:
    saturday = datetime(2026, 12, 19, 11, 0, tzinfo=ZoneInfo("America/New_York"))
    _patch(monkeypatch, lambda tickers, **kw: _daily({"VOO": [640.0, 650.0]}, ["2026-12-17", "2026-12-18"]))
    hub = _rolled_hub([{"symbol": "VOO", "price": 650.0, "previous_close": 650.0, "source": "etrade"}])
    assert market.day_changes(["VOO"], hub, now=saturday)["VOO"]["previous_close"] == 640.0


def test_day_changes_keeps_a_direct_quote_whose_previous_close_differs(monkeypatch) -> None:
    def download(tickers, **kw):
        raise AssertionError("no Yahoo call when every direct quote is usable")

    _patch(monkeypatch, download)
    hub = _rolled_hub([{"symbol": "FXAIX", "price": 240.08, "previous_close": 243.23, "source": "etrade"}])
    assert market.day_changes(["FXAIX"], hub, now=EVENING)["FXAIX"]["previous_close"] == 243.23


def test_day_changes_keeps_a_flat_direct_quote_when_yahoo_has_no_close(monkeypatch) -> None:
    # A money market fund at $1.00 / $1.00 has no Yahoo history; it stays at no change.
    _patch(monkeypatch, lambda tickers, **kw: pd.DataFrame())
    hub = _rolled_hub([{"symbol": "SPAXX", "price": 1.0, "previous_close": 1.0, "source": "etrade"}])
    assert market.day_changes(["SPAXX"], hub, now=EVENING)["SPAXX"] == {"price": 1.0, "previous_close": 1.0, "source": "etrade"}


def test_live_quotes_replaces_a_rolled_hub_previous_close_with_prev(monkeypatch) -> None:
    _patch(monkeypatch, lambda tickers, **kw: _minute_frame({"X": [1.0, 2.0, 3.0]}))
    hub = _rolled_hub([{"symbol": "VOO", "price": 633.02, "previous_close": 633.02, "source": "etrade", "realtime": True}])
    out = market.live_quotes(["VOO"], hub, {"VOO": 641.02}, now=NOW)
    assert out["VOO"]["previous_close"] == 641.02
