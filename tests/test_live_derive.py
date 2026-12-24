import copy

import pytest

from second_opinion.live import derive
from second_opinion.live.derive import brief_derived, brief_symbols, market_base, market_derived
from scripts_util import load_script


def _pos(symbol, units, price):
    return {"symbol": {"symbol": {"symbol": symbol, "description": symbol}}, "units": units, "price": price}


def _acct(aid, positions, cash=0.0):
    return {"account_id": aid, "positions": positions,
            "balances": [{"currency": {"code": "USD"}, "cash": cash, "buying_power": cash}]}


def _kept():
    params = {
        "accounts": [
            _acct("a", [_pos("AAPL", 10, 110.0), _pos("MSFT", 20, 200.0)], cash=500.0),
            _acct("b", [_pos("QBN5", 10, 400.0)]),
        ],
        "quotes": {
            "AAPL": {"price": 110.0, "previous_close": 100.0},
            "MSFT": {"price": 200.0, "previous_close": 205.0},
            "QBN5": {"day_change_pct": 0.004, "proxy": "VOO"},
        },
    }
    return {"built_at": "2026-12-15T15:00:00+00:00", "params": params, "proxies": {"QBN5": "VOO"}}


def _summary():
    return load_script("portfolio-analysis/scripts/summary.py")


def _pos_row(res, sym):
    return next(p for p in res["positions"] if p["symbol"] == sym)


def test_brief_parity_at_build_prices():
    kept = _kept()
    quotes = {
        "AAPL": {"price": 110.0, "previous_close": 100.0},
        "MSFT": {"price": 200.0, "previous_close": 205.0},
        "VOO": {"price": 100.4, "previous_close": 100.0},
    }
    assert brief_derived(kept, quotes)["totals"] == _summary().run_summary(kept["params"])["totals"]


def test_brief_price_moves_totals_and_weights():
    kept = _kept()
    base = _summary().run_summary(copy.deepcopy(kept["params"]))
    quotes = {"AAPL": {"price": 121.0, "previous_close": 100.0}}
    res = brief_derived(kept, quotes)
    a0, a1 = _pos_row(base, "AAPL"), _pos_row(res, "AAPL")
    assert a1["market_value"] == pytest.approx(a0["market_value"] * 1.1)
    assert res["totals"]["total_value"] == pytest.approx(base["totals"]["total_value"] + 10 * 11.0)
    # weights are rounded to 4 dp by summary and share a denominator with cash
    assert sum(p["weight"] for p in res["positions"]) + res["totals"]["cash_pct"] == pytest.approx(1.0, abs=2e-4)
    tv = res["totals"]["total_value"]
    assert sum(p["market_value"] for p in res["positions"]) / tv + 500.0 / tv == pytest.approx(1.0, abs=1e-9)
    assert a1["day_change_pct"] == pytest.approx(0.21)
    assert res["movers"]["up"][0]["symbol"] == "AAPL"
    assert res["movers"]["up"][0]["day_change_pct"] == pytest.approx(0.21)
    assert kept["params"]["quotes"]["AAPL"]["price"] == 110.0  # input not mutated


def test_brief_proxy_holding_uses_live_etf():
    res = brief_derived(_kept(), {"VOO": {"price": 101.0, "previous_close": 100.0}})
    row = _pos_row(res, "QBN5")
    assert row["day_change_pct"] == pytest.approx(0.01)
    assert row["day_change_proxy"] == "VOO"


def test_brief_unquoted_holding_keeps_build_values():
    kept = _kept()
    build = _summary().run_summary(copy.deepcopy(kept["params"]))
    res = brief_derived(kept, {"AAPL": {"price": 121.0, "previous_close": 100.0}})
    m0, m1 = _pos_row(build, "MSFT"), _pos_row(res, "MSFT")
    assert m1["price"] == m0["price"]
    assert m1["day_change_pct"] == m0["day_change_pct"]
    q0, q1 = _pos_row(build, "QBN5"), _pos_row(res, "QBN5")
    assert q1["day_change_pct"] == q0["day_change_pct"]
    assert res["totals"]["total_value"] == pytest.approx(sum(p["market_value"] for p in res["positions"]) + 500.0)


def test_brief_symbols_held_plus_proxy_etfs():
    assert brief_symbols(_kept()) == ["AAPL", "MSFT", "VOO"]


def _indices():
    def row(sym, last, day, week):
        return {"symbol": sym, "name": sym, "last": last, "day_change_pct": day, "week_change_pct": week, "history": [["d", 1]]}
    return {
        "indices": [row("^GSPC", 6984.58, -1.1547, -3.2947), row("^BAD", None, None, None)],
        "sectors": [row("XLK", 153.19, -1.8453, -2.5695)],
        "rates": [row("^IRX", 4.26, 0.4, 0.7), row("^FVX", 4.2, 0.1, 0.2), row("^TNX", 4.90, 0.1, 0.2), row("^TYX", 5.0, 0.1, 0.2)],
        "macro": {"gold": row("GC=F", 3705.0, -1.0337, -2.1084)},
        "spreads": {"10y_13w": 0.64},
        "trend": {"symbol": "^GSPC"},
    }


def test_market_derived_day_week_and_spreads():
    idx = _indices()
    base = market_base(idx)
    assert "^BAD" not in base
    assert base["^GSPC"]["prev"] == pytest.approx(6984.58 / (1 - 0.011547))
    quotes = {"^GSPC": {"price": 7000.0, "previous_close": 7066.17}}
    out = market_derived(idx, base, quotes)
    g = out["indices"][0]
    assert g["last"] == 7000.0
    assert g["day_change_pct"] == round((7000 / 7066.17 - 1) * 100, 4)
    assert g["week_change_pct"] == round((7000 / base["^GSPC"]["week_base"] - 1) * 100, 4)
    assert g["history"] == [["d", 1]]
    assert out["indices"][1]["last"] is None
    assert out["sectors"][0] == idx["sectors"][0]
    assert out["macro"]["gold"] == idx["macro"]["gold"]
    assert out["spreads"]["10y_13w"] == 0.64
    assert out["spreads"] == {"10y_13w": 0.64, "5y_13w": round(4.2 - 4.26, 3), "30y_5y": 0.8, "30y_13w": 0.74}


def test_market_spreads_follow_live_rates():
    idx = _indices()
    q = {"^TNX": {"price": 4.95, "previous_close": 4.9}, "^IRX": {"price": 4.25, "previous_close": 4.2}}
    out = market_derived(idx, market_base(idx), q)
    assert out["spreads"]["10y_13w"] == 0.7


def test_brief_mutual_funds_do_not_show_the_day_before_as_today():
    kept = _kept()
    kept["params"]["accounts"][1]["positions"] += [_pos("FXAIX", 50, 250.0), _pos("BSBIX", 10, 9.0)]
    kept["params"]["quotes"]["FXAIX"] = {"price": 254.07, "previous_close": 255.15}
    kept["proxies"]["FXAIX"] = "VOO"
    assert "FXAIX" not in derive._held_symbols(kept)
    res = brief_derived(kept, {"VOO": {"price": 101.0, "previous_close": 100.0}, "BSBIX": {"price": 9.39, "previous_close": 9.4}})
    fund, bond = _pos_row(res, "FXAIX"), _pos_row(res, "BSBIX")
    assert fund["day_change_pct"] == pytest.approx(0.01) and fund["price"] == 254.07 and fund["day_change_proxy"] == "VOO"
    assert bond["day_change"] is None and bond["price"] == 9.39
