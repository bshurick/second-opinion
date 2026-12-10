#!/usr/bin/env python3
"""Usage: lookback.py [--preset NAME] [--set KEY=VALUE ...] [--year YYYY]
                      [--from-year YYYY --to-year YYYY] [--price-limit N] [--benchmark SYMBOL]

Runs a screen as it would have looked in the past and reports what its survivors did
afterwards, so a preset's ranking can be checked against results before it is relied on.

``--year`` is the latest fiscal year the past screen could see (default: three years before
this one). The screen is dated 1 July of the following year, when those annual reports were
on file. The fundamentals are that period's SEC figures (the four fiscal years ending
``--year``, and the quarters reported by the screen date); the price stage uses each company's
market value on the screen date, from that date's close and the share count, debt and cash on
file by then. Every survivor's total return (dividends reinvested) from the screen date to today
is then set beside ``--benchmark`` (default SPY).

Point in time. Every EDGAR figure is the one filed on or before the screen date (the latest
accession filed by then), so a later filing, a restatement or a later price bar cannot change what
this report says about a past date. A quarter's figures are used only when their filing was on
file by the screen date.

``--from-year A --to-year B`` runs each screen date in A..B (at most six) and reports them
together: ``periods`` holds each one's survivors, summary, coverage and benchmark; ``pooled``
pools them with a bootstrap interval over the periods (``median_return_ci``,
``rank_correlation_ci``, ``beat_benchmark_share_ci``) and a ``coverage`` block saying how many
dates ran and how many companies were priced on each. A single date keeps the familiar top-level
shape and raises ``ONE_PERIOD``.

Output: ``screen_date``, ``years``, ``years_held``, ``preset``, ``criteria``, ``funnel``,
``survivors`` (ranked as the screen ranked them, each with ``rank``, ``forward_return`` and
``beat_benchmark``), ``benchmark`` ``{"symbol", "return"}``, ``summary`` ``{"survivors",
"median_return", "mean_return", "beat_benchmark_share", "top_half_median",
"bottom_half_median", "rank_correlation", "passed_fundamentals_median", "by_ma200w"}``, ``priced`` and
``flags``. ``rank_correlation`` is Spearman's, between the screen's rank and the return rank:
positive means better-ranked survivors did better. ``passed_fundamentals_median`` is the
median return of every priced company that passed the business tests, the baseline the price
stage has to beat. ``by_ma200w`` splits the survivors by where the price sat against its
200-week average on the screen date (``below``, ``above``) and by that average's 52-week slope
(``slope_rising``, ``slope_falling``), each ``{"count", "median_return"}``, with ``no_history``
the survivors lacking 200 weeks of closes then; ``--set max_ma200w_gap=0`` or
``--set min_ma200w_slope=0`` tests the same idea as a filter.

What this cannot tell you, each raised as a flag: companies delisted or acquired since have no
ticker today and are left out (``SURVIVORSHIP``), which flatters the result; market value is the
screen date's close times the diluted share count reported for the last fiscal year on file, so
issuance and buybacks since are ignored (``SHARE_BASIS``); and the SEC's own XBRL frames carry no
filing date, so the figures are as last reported and a later restatement can still reach the screen
(``AS_REPORTED``). A frame source that does carry ``filed`` is read point in time. stdin is unused. Exit codes: 0, 2 (bad
argument), 5 (EDGAR/Yahoo error), 6 (Python dependencies missing).
"""
from __future__ import annotations

import argparse
import datetime as dt
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parents[2] / "lib"))
sys.path.insert(0, str(_HERE))

import screen  # noqa: E402
import screen_math  # noqa: E402
from second_opinion import edgar, output, ranks  # noqa: E402
from second_opinion.errors import InvalidInput  # noqa: E402

DEFAULT_YEARS_BACK = 3
MAX_START_GAP_DAYS = 10  # a first price later than this after the screen date: not listed then
MAX_PERIODS = 6  # screen dates in one walk-forward report: each one is a full screen
SMALL_SAMPLE = 15

History = Callable[[list[str], str], dict[str, list[dict[str, Any]]]]


def history(tickers: list[str], start: str) -> dict[str, list[dict[str, Any]]]:
    from second_opinion import market

    return market.close_histories(tickers, start)


def _at(bars: list[dict], when: dt.date) -> int | None:
    """Index of the first bar on or after ``when``, if it is close enough to count."""
    for i, bar in enumerate(bars):
        day = dt.date.fromisoformat(str(bar["date"])[:10])
        if day >= when:
            return i if (day - when).days <= MAX_START_GAP_DAYS else None
    return None


def then_and_since(bars: list[dict], when: dt.date) -> dict | None:
    """Price change to the screen date's close and total return since, from daily bars."""
    i = _at(bars, when)
    if i is None or i >= len(bars) - 1:
        return None
    start, end = bars[i], bars[-1]
    if not start["close"] or not end["close"] or not start["adj_close"]:
        return None
    return {
        "close": start["close"],
        "price_ratio": start["close"] / end["close"],
        "forward_return": end["adj_close"] / start["adj_close"] - 1,
        **screen.signals_from_bars(bars[: i + 1]),
    }


def historical_market_cap(close: float | None, shares: float | None) -> float | None:
    """The screen date's close times a share count on the same (today's, split-adjusted) basis.

    Yahoo's close is split-adjusted, so it cannot be paired with the share count a past 10-K
    reported before a later split — a 20:1 split would make the market value 20 times too small.
    The count comes from the newest fiscal year the frames hold now (``screen.latest_shares``);
    a company whose count is unknown is not priced rather than priced wrongly.
    """
    if close is None or not isinstance(shares, (int, float)) or shares <= 0:
        return None
    return round(float(close) * float(shares), 2)


def by_ma200w(survivors: list[dict]) -> dict[str, dict]:
    """Survivors below and at-or-above their 200-week average on the screen date, and the slope's
    sign, each with its count and median forward return (names without the history are left out)."""
    def part(rows: list[dict]) -> dict:
        return {"count": len(rows), "median_return": _median([r["forward_return"] for r in rows])}

    gap = [(s["metrics"].get("ma200w_gap"), s) for s in survivors]
    slope = [(s["metrics"].get("ma200w_slope"), s) for s in survivors]
    return {
        "below": part([s for g, s in gap if g is not None and g < 0]),
        "above": part([s for g, s in gap if g is not None and g >= 0]),
        "slope_rising": part([s for g, s in slope if g is not None and g > 0]),
        "slope_falling": part([s for g, s in slope if g is not None and g <= 0]),
        "no_history": sum(1 for g, _ in gap if g is None),
    }


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 4) if values else None


def rank_correlation(returns_in_rank_order: list[float]) -> float | None:
    """Spearman's between screen rank (best first) and return, tie-aware.

    None when the sample is under five, as it always was, and also when every survivor earned
    the same return: identical returns have no ranking, so the correlation is unknown, not 1.
    """
    # the first return is the best-ranked survivor, so its rank number is the largest
    return ranks.spearman(list(range(len(returns_in_rank_order), 0, -1)), list(returns_in_rank_order))


def run(ns: argparse.Namespace, frame: screen.Frame | None = None, quoter: Callable[[str], dict | None] = screen.quote,
        today: dt.date | None = None, names: dict[int, dict] | None = None, history_of: History = history) -> dict:
    frame = frame or edgar.frame
    today = today or dt.date.today()
    overrides = screen.parse_overrides(ns.set)
    try:  # a bad preset or criterion is reported before anything is fetched
        screen_math.run_screen_math({"years": [today.year - 1, today.year], "companies": [], "preset": ns.preset, "criteria": overrides})
    except ValueError as exc:
        raise InvalidInput(str(exc)) from exc
    years_back = walk_years(ns, today)
    periods = [_one_period(ns, latest, frame, quoter, today, names, history_of, overrides) for latest in years_back]
    pooled = pool_periods(periods)
    if len(periods) == 1:
        one = periods[0]
        flags = [{"code": "ONE_PERIOD", "message": f"one screen date ({one['screen_date']}) and one stretch of market; a ranking that worked or failed here may not elsewhere. Run --from-year/--to-year for several dates."}] + one["flags"]
        if edgar.user_agent_is_default() and "EDGAR_USER_AGENT_DEFAULT" not in {f["code"] for f in flags}:
            flags.append({"code": "EDGAR_USER_AGENT_DEFAULT", "message": "EDGAR_USER_AGENT is the placeholder; the SEC may throttle or block requests"})
        return {**one["result"], "periods": [{k: one[k] for k in ("screen_date", "years", "years_held", "summary", "coverage", "benchmark")}],
                "pooled": pooled, "flags": flags}
    flags = aggregate_flags(periods)
    return {
        "as_of": today.isoformat(),
        "screen_date": f"{periods[0]['screen_date']}..{periods[-1]['screen_date']}",
        "years": sorted({y for p in periods for y in p["years"]}),
        "preset": periods[0]["result"]["preset"],
        "criteria": periods[0]["result"]["criteria"],
        "rank_by": periods[0]["result"]["rank_by"],
        "periods": [{k: p[k] for k in ("screen_date", "years", "years_held", "survivors", "summary", "coverage", "benchmark")} for p in periods],
        "pooled": pooled,
        "sources": {"fundamentals": "SEC EDGAR XBRL frames", "prices": "Yahoo daily closes"},
        "flags": flags,
    }


def walk_years(ns: argparse.Namespace, today: dt.date) -> list[int]:
    """The fiscal years to screen, one screen date each: ``--year``, ``--from-year..--to-year``, or one."""
    if ns.year is not None and (ns.from_year is not None or ns.to_year is not None):
        raise InvalidInput("--year runs one screen date; use --from-year and --to-year for several")
    if ns.from_year is not None or ns.to_year is not None:
        first = ns.from_year if ns.from_year is not None else ns.to_year
        last = ns.to_year if ns.to_year is not None else ns.from_year
        if first > last:
            raise InvalidInput(f"--from-year {first} is after --to-year {last}")
        if last - first + 1 > MAX_PERIODS:
            raise InvalidInput(f"at most {MAX_PERIODS} screen dates at a time; --from-year {first} --to-year {last} asks for {last - first + 1}")
        out = list(range(first, last + 1))
    else:
        out = [ns.year if ns.year is not None else today.year - DEFAULT_YEARS_BACK]
    for latest in out:
        when = dt.date(latest + 1, 7, 1)
        if when >= today:
            raise InvalidInput(f"--year {latest} puts the screen date ({when}) in the future; pick an earlier year")
    return out


def _one_period(ns: argparse.Namespace, latest: int, frame: screen.Frame, quoter: Callable[[str], dict | None], today: dt.date,
                names: dict[int, dict] | None, history_of: History, overrides: dict) -> dict:
    """One screen date: the screen as it looked then, what its survivors did since, and the flags."""
    when = dt.date(latest + 1, 7, 1)
    years = list(range(latest - screen.YEARS_SCREENED + 1, latest + 1))
    # As a reader on the screen date: only the filings on file by then, when the source carries
    # filing dates. The SEC's own XBRL frames do not, so a screen read from them is as last
    # reported — a later restatement can still reach in, and the flag says so.
    undated: list[str] = []
    companies = screen.build_companies(frame, years, screen.quarter_periods(when),
                                       names if names is not None else edgar.tickers(), as_of=when, note=undated)
    payload = {"years": years, "companies": companies, "preset": ns.preset, "criteria": overrides}
    first = screen_math.run_screen_math(payload)
    pool, key = screen.price_pool(first["survivors"], ns.preset, ns.price_limit)
    # The quote supplies the sector label only: the price stage's figures come from the screen
    # date's close and the reported share count, debt and cash, never from today's market value.
    with ThreadPoolExecutor(max_workers=8) as ex:
        quotes = dict(zip([s["cik"] for s in pool], ex.map(lambda s: quoter(s["ticker"]), pool)))
    tickers = [str(s["ticker"]).upper() for s in pool if s.get("ticker")]
    start = (when - dt.timedelta(days=screen.TREND_LOOKBACK_DAYS)).isoformat()
    bars = history_of(tickers + [ns.benchmark], start)
    today_shares = screen.latest_shares(frame, today)
    by_cik = {c["cik"]: c for c in companies}
    no_basis = 0
    moves: dict[int, dict] = {}
    for s in pool:
        ticker = str(s["ticker"] or "").upper()
        move = then_and_since(bars.get(ticker) or [], when)
        if not move:
            continue
        moves[s["cik"]] = move
        company = by_cik[s["cik"]]
        cap = historical_market_cap(move["close"], today_shares.get(s["cik"]))
        if cap is None:
            no_basis += 1
            continue
        debt, cash = company["balance"].get("debt"), company["balance"].get("cash")
        ev = None if debt is None else cap + debt - (cash or 0.0)
        company["market"] = {"market_cap": cap, "enterprise_value": ev if ev and ev > 0 else None, "price": move["close"],
                             "sector": (quotes.get(s["cik"]) or {}).get("sector"), "financial": company["financial"],
                             "momentum": move["momentum"], "ma200w_gap": move["ma200w_gap"], "ma200w_slope": move["ma200w_slope"]}
    result = screen_math.run_screen_math(payload)
    bench = then_and_since(bars.get(ns.benchmark.upper()) or [], when)
    bench_return = round(bench["forward_return"], 4) if bench else None
    survivors = []
    # With nobody priced, screen_math returns the unpriced business-test survivors: not a result here.
    for rank, s in enumerate((s for s in result["survivors"] if s["cik"] in moves), start=1):
        ret = round(moves[s["cik"]]["forward_return"], 4)
        survivors.append({**s, "rank": rank, "forward_return": ret, "beat_benchmark": None if bench_return is None else ret > bench_return})
    returns = [s["forward_return"] for s in survivors]
    baseline = [round(m["forward_return"], 4) for m in moves.values()]
    no_ticker = sum(1 for s in first["survivors"] if not s.get("ticker"))
    not_listed = len(pool) - len(moves)
    coverage = {"screen_date": when.isoformat(), "universe": result["universe"], "pool": len(pool), "priced": len(moves),
                "survivors": len(returns), "no_ticker": no_ticker, "missing_prices": not_listed}
    summary = summarize(returns, survivors, bench_return, baseline)
    flags = [{"code": "AS_REPORTED", "message": f"{undated[0]}; the figures are as last reported and a restatement since can still reach this screen"}] if undated else []
    flags += [
        {"code": "SURVIVORSHIP", "message": f"{no_ticker} companies that passed the business tests have no ticker today (delisted or acquired) and {not_listed} had no price on the screen date; leaving them out flatters the result"},
        {"code": "SHARE_BASIS", "message": "market value is the screen date's split-adjusted close times the diluted share count from the newest fiscal year the SEC's frames hold now, so a split does not distort it; buybacks and issuance since that filing are ignored, and debt and cash are the latest balance sheet on file by the screen date"},
    ]
    if no_basis:
        flags.append({"code": "SHARES_UNKNOWN", "message": f"{no_basis} survivors have no usable share count in the SEC's recent frames, so they are not priced: a value paired with a count from before a split would be wrong by the split"})
    if len(returns) < SMALL_SAMPLE:
        flags.append({"code": "SMALL_SAMPLE", "message": f"{len(returns)} survivors on {when}: the medians and the rank correlation can turn on one or two companies"})
    if bench_return is None:
        flags.append({"code": "NO_BENCHMARK", "message": f"no price history for {ns.benchmark}; returns are shown without a benchmark"})
    result_row = {
        "as_of": today.isoformat(),
        "screen_date": when.isoformat(),
        "years": years,
        "years_held": round((today - when).days / 365.25, 2),
        "preset": result["preset"],
        "criteria": result["criteria"],
        "rank_by": result["rank_by"],
        "universe": result["universe"],
        "funnel": result["funnel"],
        "survivors": survivors,
        "benchmark": {"symbol": ns.benchmark.upper(), "return": bench_return},
        "summary": summary,
        "priced": {"count": len(moves), "of": len(first["survivors"]), "limit": ns.price_limit, "pool_by": key},
    }
    return {"screen_date": when.isoformat(), "years": years, "years_held": result_row["years_held"], "survivors": survivors,
            "summary": summary, "coverage": coverage, "benchmark": result_row["benchmark"], "flags": flags, "result": result_row}


def summarize(returns: list[float], survivors: list[dict], bench_return: float | None, baseline: list[float]) -> dict:
    """The medians, the beat share and the tie-aware rank correlation for one set of survivors."""
    half = len(returns) // 2
    return {
        "survivors": len(returns),
        "median_return": _median(returns),
        "mean_return": round(statistics.fmean(returns), 4) if returns else None,
        "beat_benchmark_share": round(sum(1 for s in survivors if s["beat_benchmark"]) / len(survivors), 4) if survivors and bench_return is not None else None,
        "top_half_median": _median(returns[:half]) if half else None,
        "bottom_half_median": _median(returns[half:]) if half else None,
        "rank_correlation": rank_correlation(returns),
        "passed_fundamentals_median": _median(baseline),
        "by_ma200w": by_ma200w(survivors),
    }


def pool_periods(periods: list[dict]) -> dict:
    """The walk-forward view: every period's survivors pooled, with an interval over the periods.

    The interval is a bootstrap over the per-period figures, not over individual companies, because
    the periods share a market: it shows how much the answer moves from one screen date to another,
    which is the question "would this rule have worked at another time" actually asks.
    """
    returns = [s["forward_return"] for p in periods for s in p["survivors"]]
    survivors = [s for p in periods for s in p["survivors"]]
    beats = [p["summary"]["beat_benchmark_share"] for p in periods if p["summary"]["beat_benchmark_share"] is not None]
    rank_corr = [p["summary"]["rank_correlation"] for p in periods if p["summary"]["rank_correlation"] is not None]
    baseline = [p["summary"]["passed_fundamentals_median"] for p in periods if p["summary"]["passed_fundamentals_median"] is not None]
    pooled = summarize(returns, survivors, 0.0 if survivors else None, [])
    pooled["passed_fundamentals_median"] = _median(baseline)
    pooled["periods"] = len(periods)
    pooled["median_return_ci"] = ranks.bootstrap_ci(returns)
    pooled["rank_correlation_ci"] = ranks.bootstrap_ci(rank_corr)
    pooled["beat_benchmark_share_ci"] = ranks.bootstrap_ci(beats)
    pooled["coverage"] = {
        "periods": len(periods),
        "screen_dates": len({p["screen_date"] for p in periods}),
        "priced_of_universe": [{"screen_date": p["coverage"]["screen_date"], "universe": p["coverage"]["universe"],
                                "priced": p["coverage"]["priced"], "survivors": p["coverage"]["survivors"]} for p in periods],
        "missing_prices": sum(p["coverage"]["missing_prices"] for p in periods),
        "no_ticker": sum(p["coverage"]["no_ticker"] for p in periods),
    }
    return pooled


def aggregate_flags(periods: list[dict]) -> list[dict]:
    """The flags for a multi-period report: what holds across them, and what a single run would miss."""
    codes = [f["code"] for f in periods[0]["flags"]]
    flags = [f for f in periods[0]["flags"] if f["code"] != "ONE_PERIOD"]
    small = sum(1 for p in periods if "SMALL_SAMPLE" in {f["code"] for f in p["flags"]})
    flags = [f for f in flags if f["code"] != "SMALL_SAMPLE"]
    if small:
        flags.append({"code": "SMALL_SAMPLE", "message": f"{small} of {len(periods)} screen dates have under {SMALL_SAMPLE} survivors each; the pooled medians rest on few companies per date"})
    if "NO_BENCHMARK" in codes:
        flags.append({"code": "NO_BENCHMARK", "message": "no price history for the benchmark on at least one screen date; those periods are shown without one"})
    if edgar.user_agent_is_default():
        flags.append({"code": "EDGAR_USER_AGENT_DEFAULT", "message": "EDGAR_USER_AGENT is the placeholder; the SEC may throttle or block requests"})
    return flags


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise InvalidInput(f"lookback.py: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="lookback.py", add_help=False)
    p.add_argument("--preset", default="growth", choices=sorted(screen_math.PRESETS))
    p.add_argument("--set", action="append", metavar="KEY=VALUE")
    p.add_argument("--year", type=int)
    p.add_argument("--from-year", dest="from_year", type=int)
    p.add_argument("--to-year", dest="to_year", type=int)
    p.add_argument("--price-limit", type=int, default=screen.DEFAULT_PRICE_LIMIT)
    p.add_argument("--benchmark", default="SPY")
    return p


def main(argv: list[str] | None = None) -> int:
    return output.run(lambda args: run(parser().parse_args(args)), argv)


if __name__ == "__main__":
    sys.exit(main())
