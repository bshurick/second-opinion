"""Point-in-time filings: a screen dated in the past sees only what was on file that day."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from scripts_util import load_script

SCREEN = load_script("stock-screener/scripts/screen.py")

WHEN = dt.date(2024, 7, 1)
# The four fiscal years a July 2024 screen can see: FY2024's annual report is not filed until 2025.
YEARS = [2020, 2021, 2022, 2023]
CIK = 111


def row(value: float, filed: str | None, accn: str = "0001") -> dict:
    out = {"cik": CIK, "entityName": "Invented Corp", "val": value, "accn": accn, "end": "2024-12-31", "start": "2024-01-01", "form": "10-K"}
    if filed is not None:
        out["filed"] = filed
    return out


def factory(extra: dict | None = None):
    """Every year's revenue, filed each February, plus whatever ``extra`` adds."""
    rows: dict[tuple[str, str], list[dict]] = {}
    for y in YEARS:
        rows[("Revenues", f"CY{y}")] = [row(1000.0 + y, f"{y + 1}-02-01")]
    for key, value in (extra or {}).items():
        rows.setdefault(key, []).extend(value)
    return lambda concept, period, unit="USD": rows.get((concept, period), [])


def companies(frame, as_of):
    return SCREEN.build_companies(frame, YEARS, SCREEN.quarter_periods(WHEN), {}, as_of=as_of)


def test_a_later_filing_cannot_change_a_past_screen():
    before = companies(factory(), WHEN)
    # the same four years, restated in a 10-K filed after the screen date
    after = factory({("Revenues", f"CY{y}"): [row(-1.0, "2025-03-01", accn="9999")] for y in YEARS})
    assert json.dumps(companies(after, WHEN)) == json.dumps(before)


def test_two_filings_before_the_screen_date_use_the_later_one():
    frame = factory({("Revenues", "CY2023"): [row(4242.0, "2024-06-01", accn="0002")]})
    got = companies(frame, WHEN)[0]
    assert got["annual"]["revenue"]["2023"] == 4242.0


def test_a_row_without_a_filed_date_counts_only_without_a_date():
    frame = factory({("Revenues", "CY2023"): [row(7.0, None, accn="0003")]})
    assert companies(frame, WHEN)[0]["annual"]["revenue"]["2023"] == 3023.0  # 1000 + the year, filed 2024
    assert companies(frame, None)[0]["annual"]["revenue"]["2023"] == 7.0


def test_coverage_counts_only_what_was_filed_by_then():
    # A restatement of FY2023 filed in 2025 is not in a July 2024 screen, but every year is.
    later = factory({("Revenues", "CY2023"): [row(1.0, "2025-02-01", accn="0004")]})
    assert SCREEN.coverage(later, YEARS, as_of=WHEN) == {"2020": 1, "2021": 1, "2022": 1, "2023": 1}
    assert SCREEN.coverage(later, YEARS, as_of=dt.date(2025, 7, 1))["2023"] == 1


def test_a_quarter_filed_after_the_screen_date_is_not_in_it():
    newest, prior = SCREEN.quarter_periods(WHEN)[0]
    late = factory({("Revenues", newest): [row(300.0, "2024-08-15")], ("Revenues", prior): [row(280.0, "2024-08-15")]})
    assert "quarter" not in companies(late, WHEN)[0]
    early = factory({("Revenues", newest): [row(300.0, "2024-05-15")], ("Revenues", prior): [row(280.0, "2024-05-15")]})
    assert companies(early, WHEN)[0]["quarter"] == {"revenue": 300.0, "revenue_year_ago": 280.0, "period": newest}


def test_a_late_quarter_falls_back_to_the_one_that_was_on_file():
    pairs = SCREEN.quarter_periods(WHEN)
    newer, older = pairs[0], pairs[1]
    frame = factory({("Revenues", newer[0]): [row(300.0, "2024-08-15")],  # filed after the screen date
                     ("Revenues", older[0]): [row(250.0, "2024-02-15")],
                     ("Revenues", older[1]): [row(240.0, "2024-02-15")]})
    assert companies(frame, WHEN)[0]["quarter"]["revenue"] == 250.0


@pytest.mark.parametrize("filed, expected", [("2024-06-30", 1), ("2024-07-02", 0)])
def test_the_filter_is_inclusive_of_the_screen_date(filed, expected):
    frame = factory({("Assets", "CY2023Q4I"): [row(500.0, filed, accn="0005")]})
    balance = companies(frame, WHEN)[0]["balance"]["assets"]
    assert (balance == 500.0) is bool(expected)


def test_a_frame_source_without_filing_dates_is_reported_not_silently_empty():
    """The real SEC frames carry no `filed`: a point-in-time read of them cannot be made."""
    def undated(concept, period, unit="USD"):
        return [{"cik": CIK, "val": 1000.0, "accn": "a-1"}]  # no filed: the real frames' shape
    note: list[str] = []
    got = SCREEN.build_companies(undated, YEARS, SCREEN.quarter_periods(WHEN), {}, as_of=WHEN, note=note)
    assert got and got[0]["annual"]["revenue"]["2023"] == 1000.0  # read as reported
    assert note == ["point-in-time unavailable: the frame source carries no filing dates"]
