"""stock-screener: screen.py assembles EDGAR frames into screen_math's input and prices the survivors.

No network: frames, the ticker list and quotes are faked.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import sys

import pytest

from scripts_util import load_script, run_json
from page_dom import assert_page_help, render_and_audit, requires_chrome

SCREEN = load_script("stock-screener/scripts/screen.py")
MATH = load_script("stock-screener/scripts/screen_math.py")
LOOKBACK = load_script("stock-screener/scripts/lookback.py")
TODAY = dt.date(2026, 9, 27)
YEARS = [2022, 2023, 2024, 2025]
NAMES = {1: {"ticker": "GROW", "title": "Grower Inc"}, 2: {"ticker": "SLOW", "title": "Slow Co"}, 3: {"ticker": "BANK", "title": "Bank Corp"}}
NO_MOMENTUM = lambda tickers, today: {}  # noqa: E731 -- the real one downloads from Yahoo


def _fake_frames():
    """GROW: +30%/yr; SLOW: +5%/yr; BANK: +30%/yr but Yahoo files it under financials.
    GROW changed revenue concepts: Revenues in 2022 only, the ASC 606 concept after, so its
    series has to be stitched from both. SLOW tags capital spending as productive assets."""
    rev = {1: [1000e6, 1300e6, 1690e6, 2197e6], 2: [1000e6, 1050e6, 1100e6, 1160e6], 3: [1000e6, 1300e6, 1690e6, 2197e6]}
    f: dict[tuple[str, str], list] = {}

    def filed(period: str) -> str:
        """A filing date a reader on the screen date could have seen (the SEC's own calendar)."""
        if "Q1" in period:
            return f"{period[2:6]}-05-05"
        if "Q2" in period:
            return f"{period[2:6]}-08-05"
        if "Q3" in period:
            return f"{period[2:6]}-11-05"
        return f"{int(period[2:6]) + 1}-02-15"  # a fiscal year or its Q4 instant

    def put(concept, period, cik, val):
        f.setdefault((concept, period), []).append({"cik": cik, "val": val, "filed": filed(period), "accn": f"{cik}-{period}"})

    for cik, series in rev.items():
        for y, v in zip(YEARS, series):
            if cik == 1 and y > 2022:
                put("RevenueFromContractWithCustomerExcludingAssessedTax", f"CY{y}", cik, v)
            else:
                put("Revenues", f"CY{y}", cik, v)
            put("GrossProfit", f"CY{y}", cik, 0.7 * v)
            put("OperatingIncomeLoss", f"CY{y}", cik, v * (0.05 + 0.03 * (y - 2022)))
            put("NetIncomeLoss", f"CY{y}", cik, 0.1 * v)
            put("NetCashProvidedByUsedInOperatingActivities", f"CY{y}", cik, 0.25 * v)
            put("PaymentsToAcquireProductiveAssets" if cik == 2 else "PaymentsToAcquirePropertyPlantAndEquipment", f"CY{y}", cik, 0.03 * v)
            put("ShareBasedCompensation", f"CY{y}", cik, 0.04 * v)
            put("WeightedAverageNumberOfDilutedSharesOutstanding", f"CY{y}", cik, 100e6 * (1.01 ** (y - 2022)))
        put("StockholdersEquity", "CY2025Q4I", cik, 2000e6)
        put("LongTermDebtNoncurrent", "CY2025Q4I", cik, 200e6)
        put("Assets", "CY2025Q4I", cik, 3000e6)
        put("Assets", "CY2024Q4I", cik, 2600e6)
        put("AssetsCurrent", "CY2025Q4I", cik, 1200e6)
        put("LiabilitiesCurrent", "CY2025Q4I", cik, 500e6)
        put("CashAndCashEquivalentsAtCarryingValue", "CY2025Q4I", cik, 300e6)
        concept = "RevenueFromContractWithCustomerExcludingAssessedTax" if cik == 1 else "Revenues"
        put(concept, "CY2026Q2", cik, 650e6)
        put(concept, "CY2025Q2", cik, 500e6)
        put(concept, "CY2026Q1", cik, 620e6)
        put(concept, "CY2025Q1", cik, 480e6)
    return f


@pytest.fixture
def frames():
    data = _fake_frames()
    calls = []

    def frame(concept, period, unit="USD", taxonomy="us-gaap"):
        calls.append((concept, period, unit))
        return data.get((concept, period), [])

    frame.calls = calls
    frame.data = data
    return frame


def quoter(ticker):
    return {
        "GROW": {"market_cap": 3e9, "enterprise_value": 3e9, "price": 30.0, "sector": "Technology", "financial": False},
        "BANK": {"market_cap": 3e9, "enterprise_value": 3e9, "price": 30.0, "sector": "Financial Services", "financial": True},
    }.get(ticker)


def _ns(*argv):
    return SCREEN.parser().parse_args(list(argv))


def _run(frames, *argv, **kw):
    kw.setdefault("quoter", quoter)
    kw.setdefault("aliases", None)
    return SCREEN.run(_ns(*argv), frame=frames, today=TODAY, names=NAMES, momentum_of=kw.pop("momentum_of", NO_MOMENTUM), **kw)


def test_quarter_periods_allow_for_the_filing_lag() -> None:
    # three candidates, newest first: a late filer falls back to the quarter that is on file
    assert SCREEN.quarter_periods(TODAY) == [("CY2026Q2", "CY2025Q2"), ("CY2026Q1", "CY2025Q1"), ("CY2025Q4", "CY2024Q4")]
    assert SCREEN.quarter_periods(dt.date(2026, 2, 10)) == [("CY2025Q3", "CY2024Q3"), ("CY2025Q2", "CY2024Q2"), ("CY2025Q1", "CY2024Q1")]


def test_build_companies_stitches_revenue_across_concepts(frames) -> None:
    cos = {c["ticker"]: c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(TODAY), NAMES)}
    assert cos["GROW"]["annual"]["revenue"] == {"2022": 1000e6, "2023": 1300e6, "2024": 1690e6, "2025": 2197e6}
    assert cos["GROW"]["quarter"] == {"revenue": 650e6, "revenue_year_ago": 500e6, "period": "CY2026Q2"}
    assert cos["GROW"]["balance"] == {"equity": 2000e6, "assets": 3000e6, "current_assets": 1200e6, "current_liabilities": 500e6, "debt": 200e6, "cash": 300e6}
    assert cos["GROW"]["balance_prior"] == {"assets": 2600e6, "current_assets": None, "current_liabilities": None, "debt": None}
    assert cos["GROW"]["financial"] is False
    assert ("WeightedAverageNumberOfDilutedSharesOutstanding", "CY2025", "shares") in frames.calls


def test_each_frame_is_fetched_once(frames) -> None:
    SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(TODAY), NAMES)
    assert len(frames.calls) == len(set(frames.calls))


def test_capex_adds_software_and_falls_back_to_other_concepts(frames) -> None:
    frames.data[("PaymentsToDevelopSoftware", "CY2025")] = [{"cik": 1, "val": 10e6}]
    cos = {c["ticker"]: c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(TODAY), NAMES)}
    assert cos["GROW"]["annual"]["capex"]["2025"] == pytest.approx(0.03 * 2197e6 + 10e6)
    assert cos["SLOW"]["annual"]["capex"]["2025"] == pytest.approx(0.03 * 1160e6)  # productive-assets concept
    del frames.data[("PaymentsToAcquireProductiveAssets", "CY2025")]
    cos = {c["ticker"]: c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(TODAY), NAMES)}
    assert "2025" not in cos["SLOW"]["annual"]["capex"]  # unknown, never zero


def test_debt_is_the_largest_total_plus_short_term_borrowings(frames) -> None:
    frames.data[("LongTermDebt", "CY2025Q4I")] = [{"cik": 1, "val": 260e6}]            # includes the current part
    frames.data[("LongTermDebtCurrent", "CY2025Q4I")] = [{"cik": 1, "val": 50e6}, {"cik": 2, "val": 50e6}]
    frames.data[("ShortTermBorrowings", "CY2025Q4I")] = [{"cik": 1, "val": 40e6}]
    frames.data[("ShortTermInvestments", "CY2025Q4I")] = [{"cik": 1, "val": 100e6}]
    cos = {c["ticker"]: c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(TODAY), NAMES)}
    assert cos["GROW"]["balance"]["debt"] == 300e6 and cos["GROW"]["balance"]["cash"] == 400e6
    assert cos["SLOW"]["balance"]["debt"] == 250e6  # noncurrent + current


def test_a_filer_reporting_deposits_is_financial_and_never_priced(frames) -> None:
    frames.data[("Deposits", "CY2025Q4I")] = [{"cik": 3, "val": 9e9}]
    asked = []

    def spy(ticker):
        asked.append(ticker)
        return quoter(ticker)

    out = _run(frames, quoter=spy)
    assert asked == ["GROW"] and out["funnel"][1] == {"stage": "financial_filer", "remaining": 2}
    assert [s["ticker"] for s in out["survivors"]] == ["GROW"]


def test_growth_screen_end_to_end(frames) -> None:
    out = _run(frames, momentum_of=lambda tickers, today: {"GROW": 0.4, "BANK": -0.3})
    assert out["universe"] == 3
    assert [s["ticker"] for s in out["survivors"]] == ["GROW"]  # SLOW fails growth, BANK is financial
    assert out["priced"] == {"count": 2, "of": 2, "limit": 400}
    m = out["survivors"][0]["metrics"]
    assert m["implied_growth"] is not None and m["momentum"] == 0.4 and m["sector"] == "Technology"
    assert "companies" not in out and out["latest_quarter_periods"] == ["CY2026Q2", "CY2026Q1", "CY2025Q4"]
    assert out["funnel"][0] == {"stage": "universe", "remaining": 3}
    assert out["coverage"] == {"2022": 3, "2023": 3, "2024": 3, "2025": 3}


def test_a_thin_latest_year_is_flagged(frames) -> None:
    for concept in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
        frames.data[(concept, "CY2025")] = [r for r in frames.data.get((concept, "CY2025"), []) if r["cik"] == 1]
    out = _run(frames, "--no-price")
    flag = next(f for f in out["flags"] if f["code"] == "LATEST_YEAR_THIN")
    assert "only 1 companies" in flag["message"] and "--year 2024" in flag["message"] and out["universe"] == 1


def test_held_symbols_are_marked_and_can_be_left_out(frames) -> None:
    out = _run(frames, "--held", "grow, MSFT")
    assert out["held"] == {"given": 2, "matched": 1, "survivors_held": ["GROW"], "excluded": False}
    assert out["survivors"][0]["held"] is True
    out = _run(frames, "--held", "GROW", "--exclude-held")
    assert out["survivors"] == [] and out["held"]["excluded"] is True
    with pytest.raises(SCREEN.InvalidInput, match="--held"):
        _run(frames, "--exclude-held")


def test_set_overrides_and_switches_off(frames) -> None:
    out = _run(frames, "--set", "min_revenue_cagr=0.03", "--set", "min_latest_year_growth=none", "--set", "min_growth_each_year=0.04", "--no-price")
    assert out["criteria"]["min_revenue_cagr"] == 0.03 and out["criteria"]["min_latest_year_growth"] is None
    assert {s["ticker"] for s in out["survivors"]} == {"GROW", "SLOW", "BANK"}
    assert out["priced"]["count"] == 0


def test_unpriced_survivors_are_flagged(frames) -> None:
    out = _run(frames, "--set", "min_revenue_cagr=0.03", "--set", "min_latest_year_growth=none", "--set", "min_growth_each_year=0.04")
    codes = [f["code"] for f in out["flags"]]
    assert "UNPRICED" in codes and "SLOW" in next(f["message"] for f in out["flags"] if f["code"] == "UNPRICED")


def test_momentum_skips_the_latest_month() -> None:
    closes = [100.0] * 100 + [float(100 + i) for i in range(1, 201)]  # 300 bars ending at 300
    assert SCREEN.momentum_from_closes(closes) == pytest.approx(closes[-22] / closes[-253] - 1)
    assert SCREEN.momentum_from_closes(closes[:200]) is None


def _bars(start: dt.date, days: int, first: float, last: float) -> list[dict]:
    step = (last - first) / (days - 1)
    return [{"date": (start + dt.timedelta(days=i)).isoformat(), "close": round(first + step * i, 4), "adj_close": round(first + step * i, 4), "volume": 1} for i in range(days)]


def test_lookback_prices_the_past_screen_and_reports_what_happened(frames) -> None:
    """Screen dated 2026-07-01 on fiscal 2025, looked back from a year later."""
    today = dt.date(2027, 7, 1)
    start = dt.date(2025, 4, 1)
    days = (today - start).days + 1
    at = (dt.date(2026, 7, 1) - start).days
    grow, spy = _bars(start, days, 10.0, 60.0), _bars(start, days, 100.0, 120.0)

    def hist(tickers, since):
        assert since < "2025-07-01"
        return {"GROW": grow, "SPY": spy}

    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=frames, quoter=quoter, today=today, names=NAMES, history_of=hist)
    assert out["screen_date"] == "2026-07-01" and out["years"] == YEARS and out["years_held"] == 1.0
    s = out["survivors"][0]
    assert s["ticker"] == "GROW" and s["rank"] == 1
    assert s["forward_return"] == pytest.approx(60.0 / grow[at]["close"] - 1, abs=1e-4) and s["beat_benchmark"] is True
    # the screen date's own close times the share count reported in the last fiscal year on file
    company = next(c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(dt.date(2026, 7, 1)), NAMES, as_of=dt.date(2026, 7, 1)) if c["ticker"] == "GROW")
    cap = grow[at]["close"] * company["annual"]["diluted_shares"]["2025"]
    assert s["metrics"]["market_cap"] == pytest.approx(cap)
    assert out["benchmark"]["symbol"] == "SPY" and out["benchmark"]["return"] == pytest.approx(120.0 / spy[at]["close"] - 1, abs=1e-4)
    assert out["summary"]["survivors"] == 1 and out["summary"]["beat_benchmark_share"] == 1.0 and out["summary"]["rank_correlation"] is None
    assert {"ONE_PERIOD", "SURVIVORSHIP", "SHARE_BASIS", "SMALL_SAMPLE"} <= {f["code"] for f in out["flags"]}
    assert "APPROXIMATE_VALUE" not in {f["code"] for f in out["flags"]}


def test_lookback_leaves_out_companies_with_no_price_on_the_screen_date(frames) -> None:
    today = dt.date(2027, 7, 1)
    late = _bars(dt.date(2026, 9, 1), 300, 10.0, 20.0)  # listed after the screen date
    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=frames, quoter=quoter, today=today, names=NAMES, history_of=lambda t, s: {"GROW": late})
    assert out["survivors"] == [] and out["priced"]["count"] == 0 and out["benchmark"]["return"] is None
    assert "NO_BENCHMARK" in {f["code"] for f in out["flags"]}


def test_lookback_rejects_a_future_screen_date(frames) -> None:
    ns = LOOKBACK.parser().parse_args(["--year", "2026"])
    with pytest.raises(LOOKBACK.InvalidInput, match="future"):
        LOOKBACK.run(ns, frame=frames, quoter=quoter, today=TODAY, names=NAMES, history_of=lambda t, s: {})


def test_rank_correlation() -> None:
    assert LOOKBACK.rank_correlation([0.5, 0.4, 0.3, 0.2, 0.1]) == 1.0
    assert LOOKBACK.rank_correlation([0.1, 0.2, 0.3, 0.4, 0.5]) == -1.0
    assert LOOKBACK.rank_correlation([0.1, 0.2]) is None


def test_bad_set_and_unknown_criterion_exit_2(frames, capsys, monkeypatch) -> None:
    monkeypatch.setattr(SCREEN.edgar, "frame", frames)
    monkeypatch.setattr(SCREEN.edgar, "tickers", lambda: NAMES)
    rc, out = run_json(SCREEN, ["--set", "nonsense"], capsys)
    assert rc == 2 and "KEY=VALUE" in out["error"]
    rc, out = run_json(SCREEN, ["--set", "min_vibes=1", "--no-price"], capsys)
    assert rc == 2 and "unknown criterion" in out["error"]


def test_math_script_reads_stdin(capsys, monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([])))
    with pytest.raises(SystemExit) as exc:
        MATH.main()
    assert exc.value.code == 2 and "error" in json.loads(capsys.readouterr().out)


def test_render_builds_a_page_from_a_screen_result(frames, tmp_path, capsys) -> None:
    result = _run(frames)
    src = tmp_path / "screen.json"
    src.write_text(json.dumps(result))
    render = load_script("stock-screener/scripts/render.py")
    rc, out = run_json(render, ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 0 and out["survivors"] == 1 and out["universe"] == 3
    html = (tmp_path / "p.html").read_text()
    assert "window.DATA" in html and "Stock Screener — growth" in html


def test_render_rejects_a_non_screen_input(tmp_path, capsys) -> None:
    src = tmp_path / "x.json"
    src.write_text(json.dumps({"symbol": "BND"}))
    rc, out = run_json(load_script("stock-screener/scripts/render.py"), ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)
    assert rc == 2 and "screen.py result" in out["error"]


@requires_chrome
def test_every_card_explains_itself(frames, tmp_path, capsys) -> None:
    result = _run(frames)
    src = tmp_path / "screen.json"
    src.write_text(json.dumps(result))
    assert_page_help(render_and_audit("stock-screener/scripts/render.py", ["--in", str(src)], tmp_path, capsys))


def test_health_preset_is_a_floor(frames) -> None:
    # The fixture's flat margins give SLOW a Piotroski score of 3, so the floor is lowered to 3 here.
    out = _run(frames, "--preset", "health", "--no-price", "--set", "min_f_score=3")
    assert {"GROW", "SLOW"} <= {s["ticker"] for s in out["survivors"]}
    assert out["rank_by"] == "f_score"
    out = _run(frames, "--preset", "health", "--no-price")
    assert "SLOW" not in {s["ticker"] for s in out["survivors"]}  # Piotroski 3 < 4


def test_health_preset_fails_heavy_dilution(frames) -> None:
    for y in YEARS:
        for r in frames.data[("WeightedAverageNumberOfDilutedSharesOutstanding", f"CY{y}")]:
            if r["cik"] == 2:
                r["val"] = 100e6 * (1.10 ** (y - 2022))
    out = _run(frames, "--preset", "health", "--no-price", "--set", "min_f_score=3", "--all")
    slow = next(c for c in out["companies"] if c["ticker"] == "SLOW")
    assert "max_share_growth" in slow["failed"]


def test_symbols_restricts_and_reports(frames) -> None:
    # Priced, so BANK is recognised as a financial filer (Yahoo files it under financials).
    out = _run(frames, "--preset", "health", "--symbols", "grow,bank", "--symbols", "NOPE")
    assert out["universe"] == 2
    checked = {c["ticker"]: c for c in out["checked"]}
    assert checked["GROW"]["passed"] is True and checked["GROW"]["failed"] == []
    assert checked["BANK"]["financial"] is True and checked["BANK"]["passed"] is False
    assert out["not_found"] == ["NOPE"] and out["incomplete"] == []


def test_symbols_reports_incomplete(frames) -> None:
    for y in (2022, 2023):
        for concept in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
            frames.data[(concept, f"CY{y}")] = [r for r in frames.data.get((concept, f"CY{y}"), []) if r["cik"] != 2]
    out = _run(frames, "--preset", "health", "--no-price", "--symbols", "SLOW,GROW")
    assert out["incomplete"] == ["SLOW"] and [c["ticker"] for c in out["checked"]] == ["GROW"]


# --- final-review fixes -----------------------------------------------------------------------------


def test_symbols_resolves_other_share_classes_and_dots(frames) -> None:
    """GOOG/GOOGL and BRK.B/BRK-B: the SEC lists every ticker of a filer, edgar.tickers() only the first."""
    aliases = {"GROW": 1, "GROW-B": 1, "SLOW": 2, "BANK": 3}
    out = _run(frames, "--preset", "health", "--no-price", "--symbols", "GROW.B", aliases=aliases)
    assert out["not_found"] == [] and out["universe"] == 1
    assert out["checked"] == [{"ticker": "GROW.B", "primary": "GROW", "name": "Grower Inc", "passed": True, "failed": [], "financial": False}]


def test_symbols_empty_is_an_error(frames) -> None:
    with pytest.raises(SCREEN.InvalidInput, match="--symbols"):
        _run(frames, "--preset", "health", "--no-price", "--symbols", " , ")


def test_symbols_passed_agrees_with_the_survivors(frames) -> None:
    """In a priced run, a name the price stage dropped (here SLOW, which has no quote, under a
    price criterion) is not reported as passed."""
    out = _run(frames, "--preset", "health", "--set", "min_f_score=3", "--set", "min_market_cap=1e9", "--symbols", "GROW,SLOW")
    survivors = {s["ticker"] for s in out["survivors"]}
    assert {c["ticker"]: c["passed"] for c in out["checked"]} == {t: t in survivors for t in ("GROW", "SLOW")}
    assert "SLOW" not in survivors


def test_symbols_held_and_excluded_says_so(frames) -> None:
    out = _run(frames, "--preset", "health", "--no-price", "--symbols", "GROW", "--held", "GROW", "--exclude-held")
    assert out["checked"][0]["passed"] is False and out["checked"][0]["failed"] == ["held_excluded"]


def test_the_noncontrolling_interest_frame_is_requested_and_carried(frames) -> None:
    frames.data[("NetIncomeLossAttributableToNoncontrollingInterest", "CY2025")] = [{"cik": 1, "val": 40e6}]
    cos = {c["ticker"]: c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(TODAY), NAMES)}
    assert ("NetIncomeLossAttributableToNoncontrollingInterest", "CY2025", "USD") in frames.calls
    assert cos["GROW"]["annual"]["nci_income"] == {"2025": 40e6}
    assert cos["SLOW"]["annual"]["nci_income"] == {}


def test_the_quote_carries_yahoos_priced_share_count(monkeypatch) -> None:
    import second_opinion.market as market

    base = {"market_cap": 3e9, "sector": "Technology", "current_price": 30.0}
    monkeypatch.setattr(market, "company_info", lambda t: {**base, "implied_shares_outstanding": 100e6, "shares_outstanding": 60e6})
    assert SCREEN.quote("X")["shares"] == 100e6
    monkeypatch.setattr(market, "company_info", lambda t: {**base, "shares_outstanding": 60e6})
    assert SCREEN.quote("X")["shares"] == 60e6


def test_render_labels_the_minority_interest_and_corporate_action_flags(frames, tmp_path, capsys) -> None:
    result = _run(frames)
    result["survivors"][0]["flags"] = ["LARGE_MINORITY_INTEREST", "CORPORATE_ACTION"]
    src = tmp_path / "screen.json"
    src.write_text(json.dumps(result))
    rc, _ = run_json(load_script("stock-screener/scripts/render.py"), ["--in", str(src), "--out", str(tmp_path / "p.html")], capsys)
    html = (tmp_path / "p.html").read_text()
    assert rc == 0
    assert "LARGE_MINORITY_INTEREST: 'large minority interest'" in html
    assert "CORPORATE_ACTION: 'split or spin-off since last filing'" in html


def _weekly_bars(weeks: int, price) -> list[dict]:
    """One bar each Friday from 2021-01-01, priced by ``price(week index)``."""
    first = dt.date(2021, 1, 1)
    return [{"date": (first + dt.timedelta(weeks=i)).isoformat(), "close": price(i), "adj_close": price(i), "volume": 1} for i in range(weeks)]


def test_ma200w_gap_and_slope_from_weekly_bars() -> None:
    flat = SCREEN.ma200w_from_bars(_weekly_bars(260, lambda i: 100.0 if i < 259 else 80.0))
    assert flat["ma200w_gap"] == pytest.approx(80.0 / ((199 * 100.0 + 80.0) / 200) - 1)
    assert flat["ma200w_slope"] == pytest.approx(((199 * 100.0 + 80.0) / 200) / 100.0 - 1)
    rising = SCREEN.ma200w_from_bars(_weekly_bars(252, lambda i: 100.0 + i))
    ma_now, ma_then = sum(100.0 + i for i in range(52, 252)) / 200, sum(100.0 + i for i in range(0, 200)) / 200
    assert rising["ma200w_slope"] == pytest.approx(ma_now / ma_then - 1) and rising["ma200w_gap"] > 0


def test_ma200w_needs_enough_weeks() -> None:
    assert SCREEN.ma200w_from_bars(_weekly_bars(199, lambda i: 100.0)) == {"ma200w_gap": None, "ma200w_slope": None}
    short = SCREEN.ma200w_from_bars(_weekly_bars(220, lambda i: 100.0))
    assert short["ma200w_gap"] == pytest.approx(0.0) and short["ma200w_slope"] is None


def test_daily_bars_are_grouped_into_weeks() -> None:
    daily = _bars(dt.date(2021, 1, 4), 7 * 210, 50.0, 50.0)  # every calendar day, flat
    out = SCREEN.ma200w_from_bars(daily)
    assert out["ma200w_gap"] == pytest.approx(0.0) and out["ma200w_slope"] is None  # 210 weeks: a gap, no slope


def test_screen_carries_the_200_week_signals_and_filters_on_them(frames) -> None:
    signals = {"GROW": {"momentum": 0.4, "ma200w_gap": -0.12, "ma200w_slope": 0.08}}
    out = _run(frames, momentum_of=lambda tickers, today: signals)
    m = out["survivors"][0]["metrics"]
    assert m["momentum"] == 0.4 and m["ma200w_gap"] == -0.12 and m["ma200w_slope"] == 0.08
    out = _run(frames, "--set", "max_ma200w_gap=-0.2", momentum_of=lambda tickers, today: signals)
    assert out["survivors"] == [] and out["fail_counts"]["max_ma200w_gap"] == 1


def test_lookback_splits_survivors_by_the_200_week_line(frames) -> None:
    today = dt.date(2027, 7, 1)
    start = dt.date(2021, 1, 1)
    days = (today - start).days + 1
    grow = _bars(start, days, 60.0, 10.0)  # falling all along: below a falling line on the screen date
    spy = _bars(start, days, 100.0, 120.0)

    def hist(tickers, since):
        assert since < "2021-09-01"  # about 252 weeks before the 2026-07-01 screen date
        return {"GROW": grow, "SPY": spy}

    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=frames, quoter=quoter, today=today, names=NAMES, history_of=hist)
    split = out["summary"]["by_ma200w"]
    assert split["below"]["count"] == 1 and split["above"]["count"] == 0
    assert split["slope_falling"]["count"] == 1 and split["no_history"] == 0
    assert out["survivors"][0]["metrics"]["ma200w_gap"] < 0


def test_lookback_prices_a_company_with_no_quote_today(frames) -> None:
    """The value, the debt and the cash are that date's own figures, so Yahoo's profile is not needed."""
    today = dt.date(2027, 7, 1)
    start = dt.date(2025, 4, 1)
    grow = _bars(start, (today - start).days + 1, 10.0, 60.0)
    at = (dt.date(2026, 7, 1) - start).days
    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=frames, quoter=lambda ticker: None, today=today, names=NAMES,
                       history_of=lambda t, s: {"GROW": grow, "SPY": grow})
    s = out["survivors"][0]
    when = dt.date(2026, 7, 1)
    company = next(c for c in SCREEN.build_companies(frames, YEARS, SCREEN.quarter_periods(when), NAMES, as_of=when) if c["ticker"] == "GROW")
    cap = grow[at]["close"] * company["annual"]["diluted_shares"]["2025"]
    assert s["ticker"] == "GROW" and s["metrics"]["market_cap"] == pytest.approx(cap)
    assert s["metrics"]["enterprise_value"] == pytest.approx(cap + company["balance"]["debt"] - company["balance"]["cash"])
    assert s["metrics"]["price"] == pytest.approx(grow[at]["close"])


def test_lookback_runs_several_screen_dates_and_pools_them(frames) -> None:
    today = dt.date(2027, 7, 1)
    start = dt.date(2025, 4, 1)
    bars = _bars(start, (today - start).days + 1, 10.0, 60.0)
    ns = LOOKBACK.parser().parse_args(["--from-year", "2024", "--to-year", "2025"])
    out = LOOKBACK.run(ns, frame=frames, quoter=quoter, today=today, names=NAMES,
                       history_of=lambda t, s: {"GROW": bars, "SPY": bars})
    assert [p["screen_date"] for p in out["periods"]] == ["2025-07-01", "2026-07-01"]
    assert all(p["summary"]["survivors"] >= 0 for p in out["periods"])
    pooled = out["pooled"]
    assert pooled["periods"] == 2 and pooled["survivors"] == sum(p["summary"]["survivors"] for p in out["periods"])
    assert isinstance(pooled["coverage"], dict) and pooled["coverage"]["screen_dates"] == 2
    assert "ONE_PERIOD" not in {f["code"] for f in out["flags"]}
    assert "rank_correlation_ci" in pooled and "beat_benchmark_share_ci" in pooled


def test_a_single_year_keeps_its_familiar_shape(frames) -> None:
    today = dt.date(2027, 7, 1)
    start = dt.date(2025, 4, 1)
    bars = _bars(start, (today - start).days + 1, 10.0, 60.0)
    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=frames, quoter=quoter, today=today, names=NAMES, history_of=lambda t, s: {"GROW": bars, "SPY": bars})
    assert out["screen_date"] == "2026-07-01" and len(out["periods"]) == 1 and out["survivors"]
    assert "ONE_PERIOD" in {f["code"] for f in out["flags"]} and out["pooled"]["periods"] == 1


@pytest.mark.parametrize("argv, needle", [
    (["--from-year", "2025", "--to-year", "2024"], "--from-year"),
    (["--year", "2025", "--from-year", "2024"], "--year"),
    (["--from-year", "2019", "--to-year", "2025"], "at most"),  # seven screen dates, six allowed
])
def test_bad_walk_forward_windows_are_exit_2(argv, needle, frames) -> None:
    with pytest.raises(LOOKBACK.InvalidInput, match=needle):
        LOOKBACK.run(LOOKBACK.parser().parse_args(argv), frame=frames, quoter=quoter, today=TODAY, names=NAMES, history_of=lambda t, s: {})


def test_an_undated_frame_source_is_flagged_as_reported_not_point_in_time(frames) -> None:
    """The real SEC frames carry no filing date: the report says so instead of looking empty."""
    undated = {key: [{k: v for k, v in row.items() if k != "filed"} for row in rows] for key, rows in frames.data.items()}
    today = dt.date(2027, 7, 1)
    start = dt.date(2025, 4, 1)
    grow = _bars(start, (today - start).days + 1, 10.0, 60.0)
    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=lambda c, p, unit="USD": undated.get((c, p), []), quoter=quoter, today=today, names=NAMES,
                       history_of=lambda t, s: {"GROW": grow, "SPY": grow})
    codes = {f["code"] for f in out["flags"]}
    assert "AS_REPORTED" in codes and out["summary"]["survivors"] >= 1  # read as reported, not empty


def test_a_split_since_the_fiscal_year_does_not_shrink_the_market_value(frames) -> None:
    """The share count is the newest one on the frames, so a split-adjusted close pairs with it."""
    today = dt.date(2027, 7, 1)
    start = dt.date(2025, 4, 1)
    grow = _bars(start, (today - start).days + 1, 10.0, 60.0)
    at = (dt.date(2026, 7, 1) - start).days
    # the frames hold today's post-split count: twenty times the one the 2025 screen saw
    data = {key: list(rows) for key, rows in frames.data.items()}
    base = frames.data[(SCREEN.SHARES, "CY2025")]
    post = [{"cik": r["cik"], "val": r["val"] * 20, "filed": "2027-02-15", "accn": "post"} for r in base]
    data[(SCREEN.SHARES, "CY2026")] = post
    ns = LOOKBACK.parser().parse_args(["--year", "2025"])
    out = LOOKBACK.run(ns, frame=lambda c, p, unit="USD": data.get((c, p), []), quoter=quoter, today=today, names=NAMES,
                       history_of=lambda t, s: {"GROW": grow, "SPY": grow})
    s = out["survivors"][0]
    shares_today = next(r["val"] for r in post if r["cik"] == 1)  # the post-split count
    assert s["metrics"]["market_cap"] == pytest.approx(grow[at]["close"] * shares_today)
