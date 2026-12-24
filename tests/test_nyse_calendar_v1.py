from __future__ import annotations

import unittest
from datetime import UTC, date, datetime

from trade_platform.nyse_calendar_v1 import (
    NyseCalendarError,
    nyse_early_closes_v1,
    nyse_holidays_v1,
    nyse_session_days_v1,
    nyse_sessions_v1,
)


class HolidayTests(unittest.TestCase):
    def test_matches_the_published_calendars(self) -> None:
        published = {
            2021: "01-01 01-18 02-15 04-02 05-31 07-05 09-06 11-25 12-24",  # Christmas on a Saturday
            2022: "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26",  # New Year's Day on a Saturday
            2023: "01-02 01-16 02-20 04-07 05-29 06-19 07-04 09-04 11-23 12-25",
            2024: "01-01 01-15 02-19 03-29 05-27 06-19 07-04 09-02 11-28 12-25",
            2025: "01-01 01-09 01-20 02-17 04-18 05-26 06-19 07-04 09-01 11-27 12-25",  # and a day of mourning
            2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
        }
        for year, days in published.items():
            with self.subTest(year):
                self.assertEqual({f"{d:%m-%d}" for d in nyse_holidays_v1(year)}, set(days.split()))

    def test_unknown_years_are_refused(self) -> None:
        with self.assertRaises(NyseCalendarError):
            nyse_holidays_v1(2011)


class SessionTests(unittest.TestCase):
    def test_early_closes_match_the_published_ones(self) -> None:
        for year, days in {
            2020: "11-27 12-24", 2021: "11-26", 2022: "11-25", 2023: "07-03 11-24", 2024: "07-03 11-29 12-24",
            2025: "07-03 11-28 12-24", 2026: "11-27 12-24",
        }.items():
            with self.subTest(year):
                self.assertEqual({f"{day:%m-%d}" for day in nyse_early_closes_v1(year)}, set(days.split()))

    def test_sessions_of_a_year(self) -> None:
        for year, sessions in {2023: 250, 2024: 252, 2025: 250}.items():
            self.assertEqual(len(nyse_session_days_v1(date(year, 1, 1), date(year, 12, 31))), sessions)
        self.assertEqual(nyse_session_days_v1(date(2026, 1, 3), date(2026, 1, 4)), ())
        self.assertEqual(nyse_session_days_v1(date(2025, 12, 31), date(2026, 1, 2)), (date(2025, 12, 31), date(2026, 1, 2)))

    def test_hours_follow_new_york_time(self) -> None:
        def at(month: int, day: int, hour: int, minute: int) -> datetime:
            return datetime(2026, month, day, hour, minute, tzinfo=UTC)

        # The clocks change on 8 March 2026.
        self.assertEqual(nyse_sessions_v1(date(2026, 3, 6), date(2026, 3, 9)).sessions,
                         ((at(3, 6, 14, 30), at(3, 6, 21, 0)), (at(3, 9, 13, 30), at(3, 9, 20, 0))))
        self.assertEqual(nyse_sessions_v1(date(2026, 11, 25), date(2026, 11, 27)).sessions[-1], (at(11, 27, 14, 30), at(11, 27, 18, 0)))


if __name__ == "__main__":
    unittest.main()
