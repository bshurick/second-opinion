"""Trading and options pages on the live app: the price and its distance to each level follow the tick.

Premiums, greeks, implied volatility, payoffs and the trailing statistics stay as built; only arithmetic on
the price (level / price - 1) moves. A static page draws the build price.
"""
from __future__ import annotations

import math

from second_opinion import page

from page_dom import requires_chrome
from scripts_util import load_script
from test_live_renderers import IDEMPOTENT, LIVE_PRICE, _doc, _run, _tick

DIST = "[...document.querySelectorAll('[data-live][data-field=dist]')].map(n => n.textContent)"


def _trading() -> tuple[str, float]:
    import datetime

    start = datetime.date(2024, 1, 1)
    rows = []
    for i in range(260):
        c = round(100 + 10 * math.sin(i / 8) + 0.05 * i, 2)
        rows.append({"date": (start + datetime.timedelta(days=i)).isoformat(), "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1000.0 + i})
    signals = load_script("trading/scripts/signals.py").run_signals({"prices": rows, "pivots": 3, "series": True})
    assert signals["pivots"]["highs"] and signals["pivots"]["lows"]
    hist = {"symbol": "ACME", "period": "1y", "interval": "1d", "count": len(rows), "prices": rows}
    return load_script("trading/scripts/render.py").build(signals, hist), signals["last_close"]


def _options() -> tuple[str, float]:
    mod = load_script("options/scripts/options.py")
    strikes = (90, 95, 100, 105, 110)
    calls = [{"contract": f"C{k}", "strike": float(k), "last": 1.2, "bid": 1.0, "ask": 1.4, "volume": 10, "open_interest": 100, "implied_volatility": 0.2, "in_the_money": k < 100} for k in strikes]
    puts = [{"contract": f"P{k}", "strike": float(k), "last": 1.2, "bid": 1.0, "ask": 1.4, "volume": 10, "open_interest": 100, "implied_volatility": 0.22, "in_the_money": k > 100} for k in strikes]
    chain = mod.run_options({"action": "chain", "spot": 100.0, "expiry": "2026-10-16", "as_of": "2026-09-04", "rate": 0.035,
                             "calls": calls, "puts": puts, "history": [{"date": f"2026-01-{d:02d}", "close": 100.0 + d % 3} for d in range(1, 29)]})
    legs = [{"type": "call", "side": "long", "strike": 100, "premium": 1.2}, {"type": "call", "side": "short", "strike": 110, "premium": 1.2}]
    payoff = mod.run_options({"action": "payoff", "spot": 100.0, "iv": 0.2, "days": 42, "legs": legs})
    data = {"chain": {"symbol": "AB", "expiries": ["2026-10-16"], **chain}, "payoff": payoff, "legs": legs}
    return load_script("options/scripts/render.py").build(data)[1], 100.0


@requires_chrome
def test_trading_price_and_level_distances_follow_the_tick(tmp_path) -> None:
    frag, built = _trading()
    new = round(built * 1.2, 2)
    read = ("({price: " + LIVE_PRICE + ", dist: " + DIST + ","
            " live: !!document.querySelector('#pivots-card[data-live-card]'),"
            " fixed: !!document.querySelector('#signals-card[data-static]')})")
    r = _tick(frag, tmp_path, "ACME", new, read)
    assert r["before"]["price"] == [f"${built:,.2f}"] and r["after"]["price"] == [f"${new:,.2f}"]
    assert r["before"]["dist"] and r["before"]["dist"] != r["after"]["dist"]
    assert r["after"]["live"] and r["after"]["fixed"]


@requires_chrome
def test_options_spot_and_strike_distances_follow_the_tick(tmp_path) -> None:
    frag, built = _options()
    read = ("({price: " + LIVE_PRICE + ", dist: " + DIST + ","
            " live: !!document.querySelector('#levels-card[data-live-card]'),"
            " fixed: ['chain-card', 'pos-card', 'cone-card'].every(i => document.getElementById(i).hasAttribute('data-static')),"
            " greeks: document.getElementById('strategy').textContent})")
    r = _tick(frag, tmp_path, "AB", 120.0, read)
    assert r["before"]["price"] == ["$100.00"] and r["after"]["price"] == ["$120.00"]
    assert r["before"]["dist"] and r["before"]["dist"] != r["after"]["dist"]
    assert r["after"]["live"] and r["after"]["fixed"]
    assert r["before"]["greeks"] == r["after"]["greeks"]   # the payoff figures stay as built


@requires_chrome
def test_static_pages_draw_the_build_price(tmp_path) -> None:
    frag, built = _trading()
    assert _run(page.standalone(frag), tmp_path, f"return {LIVE_PRICE};") == [f"${built:,.2f}"]
    frag, built = _options()
    assert _run(page.standalone(frag), tmp_path, f"return {LIVE_PRICE};") == ["$100.00"]


@requires_chrome
def test_trading_and_options_redraw_idempotently(tmp_path) -> None:
    for frag, _ in (_trading(), _options()):
        r = _run(page.standalone(frag), tmp_path, IDEMPOTENT)
        assert r["same"] and r["parts"] >= 1
        r = _run(_doc(frag), tmp_path, IDEMPOTENT)
        assert r["same"] and r["parts"] >= 1
