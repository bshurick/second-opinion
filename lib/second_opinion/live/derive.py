"""Derived Brief and Market numbers from live quotes.

Pure functions: the build-time inputs (the kept summary input, the market
indices payload) plus a ``{symbol: quote}`` map go in, page-ready numbers come out.
"""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

from second_opinion import config, market

BRIEF_KEYS = (
    "totals", "accounts", "positions", "top_holdings", "concentration",
    "sector_weights", "sector_exposure", "asset_classes", "allocation", "movers",
)

_SPREADS = (
    ("10y_13w", "^TNX", "^IRX"),
    ("5y_13w", "^FVX", "^IRX"),
    ("30y_5y", "^TYX", "^FVX"),
    ("30y_13w", "^TYX", "^IRX"),
)

_summary = None


def _summary_module():
    global _summary
    if _summary is None:
        path = Path(config.PLUGIN_ROOT) / "skills/portfolio-analysis/scripts/summary.py"
        spec = importlib.util.spec_from_file_location("live_summary", path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        _summary = mod
    return _summary


def _held_symbols(kept: dict) -> list[str]:
    summary = _summary_module()
    proxied = set((kept.get("proxies") or {}))
    seen: dict[str, None] = {}
    for acct in (kept.get("params") or {}).get("accounts") or []:
        for p in acct.get("positions") or []:
            sym, _ = summary._symbol_and_name(p)
            if sym and sym not in proxied:
                seen[sym] = None
    return list(seen)


def brief_symbols(kept: dict) -> list[str]:
    out = _held_symbols(kept)
    for etf in (kept.get("proxies") or {}).values():
        if etf and etf not in out:
            out.append(etf)
    return out


def _usable(q) -> bool:
    return (
        isinstance(q, dict)
        and isinstance(q.get("price"), (int, float))
        and isinstance(q.get("previous_close"), (int, float))
        and q["previous_close"] != 0
    )


def brief_derived(kept: dict, quotes: dict[str, dict]) -> dict:
    params = copy.deepcopy(kept["params"])
    pq = params.setdefault("quotes", {})
    if not isinstance(pq, dict):
        pq = params["quotes"] = {}
    for sym in _held_symbols(kept):
        q = quotes.get(sym)
        if _usable(q):
            # quotes arrive while the market is open, when a mutual fund's own day change is the day before's
            pq[sym] = {"price": q["price"]} if market.is_mutual_fund(sym) else {"price": q["price"], "previous_close": q["previous_close"]}
    for code, etf in (kept.get("proxies") or {}).items():
        q = quotes.get(etf)
        if _usable(q):
            own = {k: v for k, v in (pq.get(code) or {}).items() if k == "price"}
            pq[code] = {**own, "day_change_pct": q["price"] / q["previous_close"] - 1, "proxy": etf}
    result = _summary_module().run_summary(params)
    return {k: result[k] for k in BRIEF_KEYS if k in result}


def _rows(indices: dict):
    for key in ("indices", "sectors", "rates"):
        for row in indices.get(key) or []:
            yield row
    macro = indices.get("macro")
    if isinstance(macro, dict):
        for row in macro.values():
            yield row


def market_base(indices: dict) -> dict[str, dict]:
    base: dict[str, dict] = {}
    for row in _rows(indices):
        if not isinstance(row, dict):
            continue
        last, day, week = row.get("last"), row.get("day_change_pct"), row.get("week_change_pct")
        sym = row.get("symbol")
        if not sym or last is None or day is None or week is None:
            continue
        if 1 + day / 100 == 0 or 1 + week / 100 == 0:
            continue
        base[sym] = {"prev": last / (1 + day / 100), "week_base": last / (1 + week / 100)}
    return base


def _live_row(row, base: dict, quotes: dict):
    if not isinstance(row, dict):
        return row
    sym = row.get("symbol")
    q = quotes.get(sym)
    if not _usable(q):
        return row
    out = dict(row)
    out["last"] = round(q["price"], 4)
    out["day_change_pct"] = round((q["price"] / q["previous_close"] - 1) * 100, 4)
    wb = (base.get(sym) or {}).get("week_base")
    if wb:
        out["week_change_pct"] = round((q["price"] / wb - 1) * 100, 4)
    return out


def market_derived(indices: dict, base: dict, quotes: dict) -> dict:
    out: dict = {}
    for key in ("indices", "sectors", "rates"):
        out[key] = [_live_row(r, base, quotes) for r in indices.get(key) or []]
    macro = indices.get("macro")
    out["macro"] = {k: _live_row(v, base, quotes) for k, v in macro.items()} if isinstance(macro, dict) else {}
    last = {r.get("symbol"): r.get("last") for r in out["rates"] if isinstance(r, dict)}
    spreads = dict(indices.get("spreads") or {})
    for name, a, b in _SPREADS:
        if last.get(a) is not None and last.get(b) is not None:
            spreads[name] = round(last[a] - last[b], 3)
    out["spreads"] = spreads
    return out
