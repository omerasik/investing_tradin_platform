"""Sessions of NYSE and Nasdaq, computed from the exchanges' published rules. Pure: no I/O and no clock.

Both exchanges close on the same days. Closures outside the yearly rules (mourning, storms) are listed by hand, so a new one
has to be added here; until then that day is reported as a session without prices, never as a holiday.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from .session_bars_v1 import SessionCalendarV1

NEW_YORK_V1: Final = ZoneInfo("America/New_York")


class NyseCalendarError(ValueError):
    pass


FIRST_YEAR_V1: Final = 2012
#: Full-day closures outside the yearly rules.
_SPECIAL_CLOSURES: Final = (
    date(2012, 10, 29), date(2012, 10, 30),  # Hurricane Sandy
    date(2018, 12, 5),  # mourning for George H. W. Bush
    date(2025, 1, 9),  # mourning for Jimmy Carter
)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return date(year, month, day + 1)


def nyse_holidays_v1(year: int) -> frozenset[date]:
    """Weekday full-day closures of NYSE and Nasdaq in ``year``, from the exchange's published rules."""
    if year < FIRST_YEAR_V1:
        raise NyseCalendarError("holiday_rules_not_known_for_year")
    last_may_monday = date(year, 5, 31) - timedelta(days=date(year, 5, 31).weekday())
    days = {
        _nth_weekday(year, 1, 0, 3), _nth_weekday(year, 2, 0, 3), _easter(year) - timedelta(days=2),
        last_may_monday, _nth_weekday(year, 9, 0, 1), _nth_weekday(year, 11, 3, 4),
    }
    fixed = [date(year, 7, 4), date(year, 12, 25)] + ([date(year, 6, 19)] if year >= 2022 else [])
    for day in fixed:  # a Saturday holiday is observed on Friday, a Sunday one on Monday
        days.add(day + timedelta(days={5: -1, 6: 1}.get(day.weekday(), 0)))
    new_year = date(year, 1, 1)  # on a Saturday it is not observed: the Friday closes the old year
    if new_year.weekday() != 5:
        days.add(new_year + timedelta(days=1 if new_year.weekday() == 6 else 0))
    return frozenset(days | {d for d in _SPECIAL_CLOSURES if d.year == year})


def nyse_early_closes_v1(year: int) -> frozenset[date]:
    """Sessions of ``year`` that end at 13:00: before Independence Day, after Thanksgiving and on Christmas Eve."""
    days = {date(year, 7, 3), _nth_weekday(year, 11, 3, 4) + timedelta(days=1), date(year, 12, 24)}
    return frozenset(day for day in days - nyse_holidays_v1(year) if day.weekday() < 5)


def nyse_session_days_v1(first: date, last: date) -> tuple[date, ...]:
    """Every day with a session from ``first`` to ``last``, both included."""
    closed = {day for year in range(first.year, last.year + 1) for day in nyse_holidays_v1(year)}
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return tuple(day for day in days if day.weekday() < 5 and day not in closed)


def nyse_open_v1(day: date) -> datetime:
    return datetime.combine(day, time(9, 30), NEW_YORK_V1)


def nyse_sessions_v1(first: date, last: date) -> SessionCalendarV1:
    """The regular sessions from ``first`` to ``last``: 9:30 to 16:00 in New York, or to 13:00 on an early close."""
    early = {day for year in range(first.year, last.year + 1) for day in nyse_early_closes_v1(year)}
    return SessionCalendarV1(tuple(
        (nyse_open_v1(day), datetime.combine(day, time(13) if day in early else time(16), NEW_YORK_V1))
        for day in nyse_session_days_v1(first, last)))


__all__ = ["FIRST_YEAR_V1", "NEW_YORK_V1", "NyseCalendarError", "nyse_early_closes_v1", "nyse_holidays_v1", "nyse_open_v1",
           "nyse_session_days_v1", "nyse_sessions_v1"]
