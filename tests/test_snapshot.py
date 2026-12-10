"""snapshot.py: one store of quotes and price histories for every screen in a run."""

from __future__ import annotations

import datetime as dt

from second_opinion import snapshot

TODAY = dt.date(2026, 9, 27)


def quote(symbol):
    return {"market_cap": 1e9, "enterprise_value": 1.2e9, "price": 10.0, "sector": "Technology", "financial": False}


def bars(symbols, today):
    return {s: [{"date": "2026-09-25", "close": 10.0, "adj_close": 10.0, "volume": 1}] for s in symbols}


def test_a_quote_is_fetched_once_and_served_from_the_store_after(tmp_path) -> None:
    path = tmp_path / "prices.json"
    data = snapshot.load(path)
    calls = []

    def fetch(symbol):
        calls.append(symbol)
        return quote(symbol)

    first = snapshot.quote_from(data, fetch)
    assert first("GROW")["price"] == 10.0 and first("GROW")["price"] == 10.0
    assert calls == ["GROW"]
    snapshot.save(path, snapshot.stamped(data, TODAY))
    again = snapshot.quote_from(snapshot.load(path), fetch)
    assert again("GROW")["price"] == 10.0 and calls == ["GROW"]  # a new reader, no new fetch


def test_a_missing_quote_is_not_stored_as_a_quote(tmp_path) -> None:
    data = snapshot.load(tmp_path / "prices.json")
    snapshot.quote_from(data, lambda s: None)("GONE")
    assert "GONE" not in data["quotes"]


def test_histories_are_fetched_once_per_ticker(tmp_path) -> None:
    data = snapshot.load(tmp_path / "prices.json")
    calls = []

    def fetch(symbols, today):
        calls.append(list(symbols))
        return bars(symbols, today)

    signals = snapshot.signals_from(data, fetch)
    signals(["GROW"], TODAY)
    signals(["GROW"], TODAY)
    assert calls == [["GROW"]] and data["history"]["GROW"]


def test_a_snapshot_goes_stale_with_its_prices(tmp_path) -> None:
    data = snapshot.stamped(snapshot.load(tmp_path / "p"), TODAY)
    assert snapshot.fresh(data, TODAY) is True
    assert snapshot.fresh(data, TODAY + dt.timedelta(days=1)) is False  # a day is past the run
    assert snapshot.fresh(snapshot.load(tmp_path / "absent"), TODAY) is False


def test_round_trip_keeps_the_quotes_and_marks_the_date(tmp_path) -> None:
    path = tmp_path / "prices.json"
    data = snapshot.stamped(snapshot.load(path), TODAY)
    snapshot.quote_from(data, quote)("GROW")
    snapshot.save(path, data)
    back = snapshot.load(path)
    assert back["as_of"] == TODAY.isoformat() and back["quotes"]["GROW"]["price"] == 10.0


def test_two_screens_share_one_fetch_of_the_union(tmp_path) -> None:
    """The point of the store: an overlapping pool is not fetched twice."""
    from scripts_util import load_script
    from test_scripts_stock_screener import NAMES, TODAY as SCREEN_TODAY, _fake_frames  # the screen's own fixtures

    screen = load_script("stock-screener/scripts/screen.py")
    path = tmp_path / "prices.json"
    quotes = []

    def quoter(ticker):
        quotes.append(ticker)
        return {"market_cap": 3e9, "enterprise_value": 3e9, "price": 30.0, "sector": "Technology", "financial": False}

    def momentum(tickers, today):
        return {t: {"momentum": 0.1, "ma200w_gap": 0.0, "ma200w_slope": 0.0} for t in tickers}

    frames = _fake_frames()
    for preset in ("value", "quality"):
        ns = screen.parser().parse_args(["--preset", preset, "--snapshot", str(path)])
        screen.run(ns, frame=lambda c, p, unit="USD": frames.get((c, p), []), quoter=quoter, today=SCREEN_TODAY,
                   names=NAMES, momentum_of=momentum)
    assert len(quotes) == len(set(quotes))  # every ticker fetched once across both screens


def test_a_stale_snapshot_is_replaced_and_reported(tmp_path) -> None:
    from scripts_util import load_script
    from test_scripts_stock_screener import NAMES, TODAY as SCREEN_TODAY, _fake_frames

    screen = load_script("stock-screener/scripts/screen.py")
    path = tmp_path / "prices.json"
    path.write_text('{"as_of": "2020-01-01", "quotes": {"GROW": {"market_cap": 1, "price": 1}}, "history": {}}')
    frames = _fake_frames()
    ns = screen.parser().parse_args(["--preset", "value", "--snapshot", str(path)])
    out = screen.run(ns, frame=lambda c, p, unit="USD": frames.get((c, p), []), quoter=lambda t: None, today=SCREEN_TODAY,
                     names=NAMES, momentum_of=lambda t, d: {})
    assert "SNAPSHOT_STALE" in {f["code"] for f in out["flags"]}
    assert "2020-01-01" not in path.read_text()
