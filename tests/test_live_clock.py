from datetime import datetime, date, timezone

import pytest

from second_opinion.live import clock

ny = clock.NY


def test_session_bounds():
    assert clock.phase(datetime(2026, 12, 15, 9, 29, 59, tzinfo=ny)) == "off"
    assert clock.phase(datetime(2026, 12, 15, 9, 30, tzinfo=ny)) == "session"
    assert clock.phase(datetime(2026, 12, 15, 15, 59, 59, tzinfo=ny)) == "session"
    assert clock.phase(datetime(2026, 12, 15, 16, 0, tzinfo=ny)) == "off"
    assert clock.phase(datetime(2026, 12, 15, 20, 0, tzinfo=ny)) == "stop"


def test_weekend_and_holiday_are_off():
    assert clock.phase(datetime(2026, 12, 19, 11, 0, tzinfo=ny)) == "off"  # Saturday
    assert clock.phase(datetime(2026, 12, 25, 11, 0, tzinfo=ny)) == "off"  # Christmas
    assert not clock.is_trading_day(date(2027, 1, 1))


def test_stop_applies_on_any_day():
    assert clock.phase(datetime(2026, 12, 19, 21, 0, tzinfo=ny)) == "stop"
    assert clock.phase(datetime(2026, 12, 25, 20, 0, tzinfo=ny)) == "stop"


def test_overnight_until_4_is_stop():
    assert clock.phase(datetime(2026, 12, 16, 0, 30, tzinfo=ny)) == "stop"
    assert clock.phase(datetime(2026, 12, 16, 3, 59, 59, tzinfo=ny)) == "stop"
    assert clock.phase(datetime(2026, 12, 16, 4, 0, tzinfo=ny)) == "off"
    assert clock.phase(datetime(2026, 12, 19, 2, 0, tzinfo=ny)) == "stop"  # Saturday night too


def test_next_start_is_4am_ny():
    assert clock.next_start(datetime(2026, 12, 15, 21, 0, tzinfo=ny)) == datetime(2026, 12, 16, 4, 0, tzinfo=ny)
    assert clock.next_start(datetime(2026, 12, 16, 1, 0, tzinfo=ny)) == datetime(2026, 12, 16, 4, 0, tzinfo=ny)


def test_utc_input_converted():
    assert clock.phase(datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)) == "session"  # 10:00 NY
    assert clock.session_date(datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)) == date(2026, 12, 15)


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        clock.phase(datetime(2026, 12, 15, 10, 0))
    with pytest.raises(ValueError):
        clock.session_date(datetime(2026, 12, 15, 10, 0))


def at(*a):
    return datetime(*a, tzinfo=ny)


def test_last_close_is_the_latest_session_end():
    # after the close: today's; before the open: the previous trading day's; over a weekend: Friday's
    assert clock.last_close(at(2026, 12, 16, 17, 53)) == at(2026, 12, 16, 16)
    assert clock.last_close(at(2026, 12, 16, 8)) == at(2026, 12, 15, 16)
    assert clock.last_close(at(2026, 12, 19, 12)) == at(2026, 12, 18, 16)
    assert clock.last_close(at(2026, 12, 28, 6)) == at(2026, 12, 24, 13)  # Christmas off, Christmas Eve a half day


def test_early_close_ends_the_session_at_1pm():
    assert clock.phase(at(2026, 11, 27, 12, 59)) == "session"
    assert clock.phase(at(2026, 11, 27, 13, 0)) == "off"
    assert clock.last_close(at(2026, 11, 27, 14)) == at(2026, 11, 27, 13)


def test_sessions_behind_counts_trading_days_after_the_data_date() -> None:
    assert clock.sessions_behind(date(2026, 12, 16), date(2026, 12, 18)) == 2
    assert clock.sessions_behind(date(2026, 12, 17), date(2026, 12, 18)) == 1
    assert clock.sessions_behind(date(2026, 12, 18), date(2026, 12, 21)) == 1   # a weekend between
    assert clock.sessions_behind(date(2026, 12, 24), date(2026, 12, 28)) == 1   # Dec 25 is a market holiday
    assert clock.sessions_behind(date(2026, 12, 18), date(2026, 12, 18)) == 0
    assert clock.sessions_behind(date(2026, 12, 21), date(2026, 12, 18)) == 0   # data newer than the prices
