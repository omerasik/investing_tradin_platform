"""The board of recorded shares. Every price and company is invented."""
import unittest
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D

from tests.test_share_price_chart_v1 import chart, closes
from tests.test_share_price_evidence_v1 import FETCHED, LAST, SPLIT, price_set
from trade_platform.share_price_board_v1 import share_price_board_v1

ACME = ("US:XNAS:ACME", "ACME", "XNAS")
BEFORE = date(2026, 12, 23)


def board(prices, *instruments, as_of=FETCHED):
    return share_price_board_v1(prices, instruments or [ACME], as_of=as_of)


class SharePriceBoardTests(unittest.TestCase):
    def test_a_row_says_what_the_chart_of_the_share_says(self):
        prices = closes(price_set(first=date(2025, 11, 3), splits=(SPLIT,)), {BEFORE: D(20), LAST: D(22)})
        row, view = board(prices).rows[0], chart(prices)
        self.assertEqual((row.day, row.close, row.day_change), (LAST, "22", "0.10000000"))
        since = {item.name: item.change for item in view.ranges}
        self.assertEqual((row.change_3m, row.change_1y), (since["3M"], since["1Y"]))
        self.assertEqual((len(row.trend), row.trend), (30, [bar.close for bar in view.bars[-30:]]))
        self.assertEqual(row.trend[0], "15.25")  # before the split of 2 for 1

    def test_a_split_on_the_newest_day_is_no_fall(self):
        prices = closes(price_set(splits=(replace(SPLIT, day=LAST),)), {LAST: D("15.25")})
        self.assertEqual(board(prices).rows[0].day_change, "0.00000000")

    def test_the_change_of_a_day_needs_the_day_before(self):
        row = board(closes(price_set(), {BEFORE: None})).rows[0]
        self.assertEqual((row.day, row.day_change, row.trend[-2:]), (LAST, None, [None, "30.5"]))
        self.assertEqual((row.change_3m, row.change_1y), (None, None))
        self.assertIsNone(board(closes(price_set(first=BEFORE), {LAST: None})).rows[0].day_change)

    def test_a_row_keeps_the_day_of_its_own_close(self):
        prices = price_set()
        late = closes(prices, {LAST: None}).shares["ACME", "XNAS"]
        both = replace(prices, shares={**prices.shares, ("LATE", "XNAS"): late})
        view = board(both, ("b", "LATE", "XNAS"), ACME, ("c", "NONE", "XNAS"), ("d", "ACME", "XNYS"))
        self.assertEqual([(row.symbol, row.day) for row in view.rows], [("ACME", LAST), ("LATE", BEFORE)])
        self.assertEqual((view.newest, view.invented, len(view.rows[1].trend), view.rows[1].trend[-1]), (LAST, True, 17, "30.5"))

    def test_nothing_is_shown_before_it_was_here(self):
        view = board(price_set(), as_of=FETCHED - timedelta(seconds=1))
        self.assertEqual((view.state, view.reason, view.rows), ("UNAVAILABLE", "NO_RECORDED_SHARE_PRICES", []))


if __name__ == "__main__":
    unittest.main()
