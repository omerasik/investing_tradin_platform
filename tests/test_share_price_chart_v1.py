"""The recorded prices as a chart. Every price and company is invented."""
import unittest
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D

from tests.test_share_price_evidence_v1 import FETCHED, LAST, SPLIT, price_set
from trade_platform.massive_eod_v1 import SplitV1
from trade_platform.nyse_calendar_v1 import nyse_open_v1
from trade_platform.share_price_chart_v1 import share_price_chart_v1


def chart(prices=None, *, as_of=FETCHED, symbol="ACME"):
    return share_price_chart_v1(prices or price_set(), instrument_id="US:XNAS:ACME", symbol=symbol, venue="XNAS", as_of=as_of)


def closes(prices, by_day):
    """The set with another flat price on the given days; None leaves the day without a price."""
    key = ("ACME", "XNAS")
    share = prices.shares[key]
    bars = tuple(
        bar if (close := by_day.get(bar.opened.date(), bar.close)) == bar.close else replace(bar, open=close, high=close, low=close, close=close)
        for bar in share.prices if by_day.get(bar.opened.date(), 1) is not None)
    return replace(prices, shares={key: replace(share, prices=bars)})


class SharePriceChartTests(unittest.TestCase):
    def test_every_finished_session_is_given_as_it_was_recorded(self):
        view = chart(closes(price_set(), {LAST: D("36.6")}))
        self.assertEqual((view.state, view.currency, view.provider, view.invented), ("AVAILABLE", "USD", "MASSIVE", True))
        self.assertEqual((view.bars[0].day, view.bars[-1].day, len(view.bars)), (date(2026, 12, 1), LAST, 18))
        self.assertEqual((view.bars[0].close, view.bars[-1].close, view.bars[-1].volume), ("30.5", "36.6", "10"))
        self.assertEqual([(r.name, r.start, r.change) for r in view.ranges], [("ALL", date(2026, 12, 1), "0.2")])
        self.assertEqual((view.splits, view.missing), ([], []))

    def test_a_split_is_no_fall(self):
        before = {date(2026, 12, day): D(61) for day in (1, 2, 3, 4, 7, 8, 9)}
        view = chart(closes(price_set(splits=(SPLIT,)), before))
        self.assertEqual({bar.close for bar in view.bars}, {"30.5"})
        self.assertEqual({bar.volume for bar in view.bars if bar.day < SPLIT.day}, {"20"})
        self.assertEqual({bar.volume for bar in view.bars if bar.day >= SPLIT.day}, {"10"})
        self.assertEqual((view.ranges[0].change, view.splits[0].day, view.splits[0].ratio), ("0", SPLIT.day, "2"))

    def test_two_splits_and_one_into_fewer_shares_multiply(self):
        splits = (SPLIT, SplitV1(date(2026, 12, 15), D("0.1"), "r"))
        by_day = {bar.day: bar.close for bar in chart(price_set(splits=splits)).bars}
        self.assertEqual([by_day[date(2026, 12, day)] for day in (9, 10, 14, 15)], ["152.5", "305", "305", "30.5"])

    def test_a_split_that_is_not_in_force_yet_changes_nothing(self):
        as_of = nyse_open_v1(SPLIT.day) - timedelta(hours=1)
        view = chart(price_set(splits=(SPLIT,), fetched=as_of), as_of=as_of)
        self.assertEqual((view.bars[-1].day, {bar.close for bar in view.bars}, view.splits), (date(2026, 12, 9), {"30.5"}, []))

    def test_a_range_is_offered_only_when_the_record_reaches_back(self):
        prices = price_set(first=date(2026, 3, 2))
        view = chart(closes(prices, {date(2026, 9, 24): D(25), date(2026, 6, 25): D(61)}))
        self.assertEqual([(r.name, r.start, r.change) for r in view.ranges],
                         [("3M", date(2026, 9, 24), "0.22"), ("6M", date(2026, 6, 25), "-0.5"), ("ALL", date(2026, 3, 2), "0")])

    def test_a_missing_session_is_named_and_not_filled(self):
        gap = date(2026, 12, 11)
        view = chart(closes(price_set(), {gap: None, LAST: None}))
        self.assertEqual(view.missing, [gap, LAST])
        self.assertNotIn(gap, [bar.day for bar in view.bars])

    def test_nothing_is_shown_before_it_was_here(self):
        view = chart(as_of=FETCHED - timedelta(seconds=1))
        self.assertEqual((view.state, view.reason, view.bars), ("UNAVAILABLE", "NO_PRICE_KNOWN_AT_THIS_DATE", []))

    def test_a_session_that_is_not_over_is_left_out(self):
        fetched = nyse_open_v1(LAST) + timedelta(hours=1)
        view = chart(price_set(fetched=fetched), as_of=fetched)
        self.assertEqual((view.bars[-1].day, view.missing), (date(2026, 12, 23), []))

    def test_an_unrecorded_share_says_so(self):
        self.assertEqual(chart(symbol="OTHER").reason, "NO_RECORDED_PRICE_OF_THIS_SHARE")


if __name__ == "__main__":
    unittest.main()
