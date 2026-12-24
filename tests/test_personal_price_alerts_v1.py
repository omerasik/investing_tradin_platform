"""Price alerts against invented closes, without a database."""
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from uuid import UUID

from tests.test_share_price_chart_v1 import closes
from tests.test_share_price_evidence_v1 import FETCHED, LAST, SPLIT, price_set
from trade_platform.personal_price_alerts_v1 import (
    PriceAlertV1,
    check_price_alert_v1,
    price_attention_v1,
)

BASIS = date(2026, 12, 9)  # the session before the split of the fixture
ALERT = PriceAlertV1(UUID(int=1), "US:XNAS:ACME", "ACME", "XNAS", "ABOVE", D(40), "USD", BASIS, datetime(2026, 12, 9, 22, tzinfo=UTC))
D15, D16 = date(2026, 12, 15), date(2026, 12, 16)


def check(prices, *, as_of=FETCHED, **change):
    return check_price_alert_v1(replace(ALERT, **change), prices, as_of=as_of)


class CheckTests(unittest.TestCase):
    def test_it_waits_and_says_what_was_looked_at(self):
        view = check(price_set())
        self.assertEqual((view.state, view.level, view.level_now, view.last_close, view.checked_until, view.reached_day), ("WAITING", "40", "40", "30.5", LAST, None))

    def test_the_first_close_at_the_level_decides_and_a_later_one_changes_nothing(self):
        prices = closes(price_set(), {D15: D(40), D16: D(55)})
        view = check(prices)
        self.assertEqual((view.state, view.reached_day, view.reached_close, view.last_close), ("REACHED", D15, "40", "30.5"))
        self.assertEqual(view.reached_at, datetime(2026, 12, 15, 21, tzinfo=UTC))
        self.assertEqual(check(prices), view)

    def test_below_waits_for_a_fall(self):
        self.assertEqual(check(price_set(), direction="BELOW", level=D(25)).state, "WAITING")
        view = check(closes(price_set(), {D16: D("24.99")}), direction="BELOW", level=D(25))
        self.assertEqual((view.state, view.reached_day), ("REACHED", D16))

    def test_closes_up_to_the_day_it_was_set_on_do_not_count(self):
        self.assertEqual(check(closes(price_set(), {date(2026, 12, 8): D(90), BASIS: D(90)})).state, "WAITING")

    def test_a_split_converts_the_level_and_reaches_nothing(self):
        before = {date(2026, 12, day): D(61) for day in (1, 2, 3, 4, 7, 8, 9)}
        prices = closes(price_set(splits=(SPLIT,)), before)
        view = check(prices, direction="BELOW", level=D(50))
        self.assertEqual((view.state, view.level, view.level_now), ("WAITING", "50", "25"))
        view = check(closes(prices, {D16: D(36)}), level=D(70))
        self.assertEqual((view.state, view.level_now, view.reached_close), ("REACHED", "35", "36"))
        # Set after the split: the level already means new shares.
        self.assertEqual(check(prices, level=D(40), basis_day=SPLIT.day).level_now, "40")

    def test_a_day_without_a_price_is_counted(self):
        view = check(closes(price_set(), {D15: None, date(2026, 12, 4): None}))
        self.assertEqual((view.state, view.days_without_price), ("WAITING", 1))

    def test_what_cannot_be_checked_is_said(self):
        cases = (("SHARE_PRICES_NOT_READABLE", {}, "SHARE_PRICES_NOT_READABLE"), (price_set(), {"symbol": "OTHER"}, "NO_RECORDED_PRICE_OF_THIS_SHARE"),
                 (price_set(), {"currency": "EUR"}, "CURRENCY_OF_THE_PRICES_CHANGED"),
                 (price_set(first=date(2026, 12, 10)), {}, "PRICE_RECORD_STARTS_AFTER_THE_ALERT"),
                 (price_set(), {"as_of": FETCHED - timedelta(seconds=1)}, "NO_PRICE_KNOWN_AT_THIS_DATE"))
        for prices, change, reason in cases:
            with self.subTest(reason):
                view = check(prices, **change)
                self.assertEqual((view.state, view.reason, view.last_close), ("NOT_CHECKED", reason, None))


class AttentionTests(unittest.TestCase):
    def test_a_reached_alert_keeps_its_key_and_its_time(self):
        prices = closes(price_set(), {D15: D("41.5")})
        waiting = replace(ALERT, alert_id=UUID(int=2), level=D(90))
        first, later = (price_attention_v1([ALERT, waiting], prices, now=now) for now in (FETCHED, FETCHED + timedelta(days=1)))
        self.assertEqual(first, later)
        (entry,) = first
        self.assertEqual((entry.key, entry.subject, entry.since), (f"PRICE_REACHED:{ALERT.alert_id}", "ACME ABOVE 40 USD 41.5", datetime(2026, 12, 15, 21, tzinfo=UTC)))

    def test_all_alerts_that_could_not_be_checked_are_one_entry(self):
        other = replace(ALERT, alert_id=UUID(int=2), symbol="ZED")
        (entry,) = price_attention_v1([other, ALERT], "SHARE_PRICES_NOT_READABLE", now=FETCHED)
        self.assertEqual((entry.kind, entry.subject, entry.count, entry.since), ("PRICE_ALERTS_NOT_CHECKED", "ACME ZED", 2, ALERT.recorded_at))
        self.assertEqual(price_attention_v1([], "SHARE_PRICES_NOT_READABLE", now=FETCHED), [])


if __name__ == "__main__":
    unittest.main()
