"""Money-weighted return against closed forms and an independent root search."""
import itertools
import math
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from trade_platform.personal_portfolio_ledger_v1 import LedgerTransactionV1 as Tx
from trade_platform.personal_portfolio_ledger_v1 import (
    ManualValuationV1,
    build_snapshot_v1,
    replay_ledger_v1,
)
from trade_platform.personal_portfolio_ledger_v1 import TransactionType as T
from trade_platform.personal_portfolio_return_v1 import money_weighted_return_v1, solve_growth

START = date(2024, 1, 1)


def tx(i, kind, day, inst=None, qty=None, price=None, amount=None):
    return Tx(f"t{i}", i, kind, START + timedelta(days=day), "USD", inst, None if qty is None else D(qty),
              None if price is None else D(price), D(0), None if amount is None else D(amount))


def result(entries, prices=()):
    valuations = [ManualValuationV1(i, D(p), "USD", START + timedelta(days=day)) for i, p, day in prices]
    return money_weighted_return_v1(entries, build_snapshot_v1(replay_ledger_v1("USD", entries), valuations))


def reference(flows, end, value):
    """Independent: discounted flows in floats, scanned for every sign change of the net present value."""
    def npv(log_growth):
        return math.fsum([float(a) * math.exp(-log_growth * d / end) for d, a in flows] + [-float(value) * math.exp(-log_growth)])
    grid = [-20 + i * 0.02 for i in range(6001)]
    roots = []
    for low, high in itertools.pairwise(grid):
        if (npv(low) > 0) != (npv(high) > 0):
            positive = npv(low) > 0
            for _ in range(80):
                mid = (low + high) / 2
                low, high = (mid, high) if (npv(mid) > 0) == positive else (low, mid)
            roots.append(math.exp((low + high) / 2))
    return roots


class SolverTests(unittest.TestCase):
    def test_two_equal_steps_follow_the_quadratic(self):
        # 100 g^2 + 50 g = 180, with g the growth of each half.
        g = (D(-50) + D(2500 + 4 * 100 * 180).sqrt()) / 200
        self.assertAlmostEqual(solve_growth([(0, D(100)), (100, D(50))], 200, D(180)), g * g, places=18)

    def test_three_solutions_are_refused(self):
        # 1000 (g - 1)(g - 2)(g - 3) = 0
        flows = [(0, D(1000)), (100, D(-6000)), (200, D(11000))]
        self.assertEqual(len(reference([(0, 1000), (100, -6000), (200, 11000)], 300, 6000.0000001)), 3)
        self.assertIsNone(solve_growth(flows, 300, D(6000)))
        self.assertIsNone(solve_growth(flows, 300, D("6000.01")))

    def test_no_solution_is_refused(self):
        self.assertIsNone(solve_growth([(0, D(100))], 10, D(0)))
        self.assertIsNone(solve_growth([(0, D(-1))], 10, D(5)))
        self.assertIsNone(solve_growth([(0, D(100)), (10, D(50))], 10, D(40)))

    def test_matches_an_independent_search_and_every_answer_is_the_only_one(self):
        rng, answered = random.Random(11), 0
        for _ in range(150):
            end = rng.randint(30, 2500)
            days = sorted({0, *(rng.randint(1, end) for _ in range(rng.randint(0, 6)))})
            flows = [(d, D(rng.randint(1000, 90000) if d == 0 else rng.randint(-60000, 60000)) / 100) for d in days]
            value = D(rng.randint(100, 200000)) / 100
            growth = solve_growth(flows, end, value)
            if growth is None:
                continue
            roots = reference(flows, end, value)
            self.assertEqual(len(roots), 1, (flows, end, value))
            self.assertAlmostEqual(float(growth) / roots[0], 1, places=9)
            answered += 1
        self.assertGreater(answered, 60)


class PortfolioReturnTests(unittest.TestCase):
    def test_one_deposit_is_the_plain_return(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="1000"), tx(2, T.BUY, 0, "a", "10", "100")], [("a", "121", 730)])
        self.assertEqual((r.period_return, r.annual_return, r.days), (D("0.21"), D("0.1"), 730))
        self.assertIsNone(r.unavailable_reason)

    def test_no_annual_rate_below_one_year(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="1000"), tx(2, T.BUY, 0, "a", "10", "100")], [("a", "105", 364)])
        self.assertEqual((r.period_return, r.annual_return, r.annual_unavailable_reason),
                         (D("0.05"), None, "PERIOD_SHORTER_THAN_ONE_YEAR"))

    def test_dividends_interest_and_fees_are_not_money_paid_in(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="1000"), tx(2, T.BUY, 1, "a", "1", "100"), tx(3, T.DIVIDEND, 50, "a", amount="30"),
                    tx(4, T.INTEREST, 60, amount="25"), tx(5, T.FEE, 70, amount="5")], [("a", "100", 100)])
        self.assertEqual(r.period_return, D("0.05"))

    def test_a_late_deposit_does_not_look_like_a_gain(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="100"), tx(2, T.DEPOSIT, 99, amount="9900")])
        self.assertEqual((r.period_return, r.days), (D(0), 99))

    def test_everything_withdrawn_then_paid_in_again_without_a_gain_is_zero(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="100"), tx(2, T.WITHDRAWAL, 10, amount="100"), tx(3, T.DEPOSIT, 20, amount="50"),
                    tx(4, T.INTEREST, 30, amount="0.00000001")])
        self.assertIsNone(r.unavailable_reason)
        self.assertEqual(r.period_return, D(0))

    def test_a_closed_portfolio_ends_with_its_last_entry(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="100"), tx(2, T.INTEREST, 365, amount="8"), tx(3, T.WITHDRAWAL, 365, amount="108")])
        self.assertEqual((r.period_return, r.annual_return), (D("0.08"), D("0.08")))

    def test_refusals(self):
        paid = tx(1, T.DEPOSIT, 0, amount="1000")
        a, b = tx(2, T.BUY, 1, "a", "1", "10"), tx(3, T.BUY, 2, "b", "1", "10")
        for entries, prices, reason in [
            ([], [], "NO_MONEY_PAID_IN"),
            ([paid], [], "NO_TIME_HAS_PASSED"),
            ([paid, a], [], "MISSING_USER_VALUATION:a"),
            ([paid, a, b], [("a", "10", 5), ("b", "10", 6)], "PRICES_OF_DIFFERENT_DAYS"),
            ([paid, a, b], [("a", "10", 1), ("b", "10", 1)], "PRICES_OLDER_THAN_LAST_ENTRY"),
            ([paid, tx(2, T.FEE, 9, amount="1000")], [], "NO_UNIQUE_RATE"),
        ]:
            with self.subTest(reason):
                r = result(entries, prices)
                self.assertEqual((r.period_return, r.annual_return, r.unavailable_reason), (None, None, reason))

    def test_an_absurd_rate_is_refused_not_an_error(self):
        r = result([tx(1, T.DEPOSIT, 0, amount="0.00000001"), tx(2, T.INTEREST, 1, amount="900000000000")])
        self.assertEqual(r.unavailable_reason, "RATE_OUT_OF_RANGE")

    def test_deterministic(self):
        entries = [tx(1, T.DEPOSIT, 0, amount="100"), tx(2, T.INTEREST, 40, amount="3"), tx(3, T.DEPOSIT, 41, amount="7")]
        self.assertEqual(result(entries), result(list(reversed(entries))))


if __name__ == "__main__":
    unittest.main()
