"""What drives the ups and downs, against figures worked out by hand and numbers from a second calculation."""
import math
import random
import statistics
import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from trade_platform.personal_portfolio_risk_v1 import (
    MIN_SESSIONS,
    RiskHoldingV1,
    RiskProblemV1,
    portfolio_risk_v1,
)

DAYS = tuple(date(2026, 1, 1) + timedelta(days=i) for i in range(101))


def holding(symbol, value, returns, days=DAYS, missing=()):
    level, growth = D(1), {days[0]: D(1)}
    for day, change in zip(days[1:], returns, strict=True):
        level *= 1 + D(change)
        growth[day] = level
    return RiskHoldingV1(symbol, D(value), {day: level for day, level in growth.items() if day not in missing})


def swinging(size, first=1):
    """Up and down by ``size`` in turn, so that the volatility of a day is exactly ``size``."""
    return [D(size) * (first if i % 2 == 0 else -first) for i in range(100)]


def risk(*holdings, cash="0", days=DAYS, year=250):
    return portfolio_risk_v1(D(cash), holdings, days, sessions_a_year=year)


class HandWorkedTests(unittest.TestCase):
    def test_cash_halves_the_swings(self):
        got = risk(holding("A", 500, swinging("0.02")), cash="500", year=400)
        self.assertEqual((got.problem, got.volatility), (None, D("0.2")))  # 0.5 * 2 % * 20
        self.assertEqual([(row.symbol, row.weight, row.volatility, row.part) for row in got.rows],
                         [("A", D("0.5"), D("0.4"), D(1)), (None, D("0.5"), D(0), D(0))])
        self.assertEqual((got.first, got.last, got.sessions, got.left_out, got.closest), (DAYS[0], DAYS[-1], 100, 0, None))
        self.assertEqual((got.worst_day, got.worst_return), (DAYS[2], D("-0.01")))

    def test_the_larger_swing_takes_the_larger_part(self):
        got = risk(holding("A", 500, swinging("0.03")), holding("B", 500, swinging("0.01")), year=400)
        self.assertEqual(got.volatility, D("0.4"))
        self.assertEqual([(row.symbol, row.part) for row in got.rows], [("A", D("0.75")), ("B", D("0.25"))])
        self.assertEqual((got.closest.first, got.closest.second, got.closest.correlation), ("A", "B", D(1)))

    def test_one_that_moves_the_other_way_has_a_negative_part(self):
        got = risk(holding("A", 500, swinging("0.03")), holding("B", 500, swinging("0.01", -1)), year=400)
        self.assertEqual((got.volatility, got.closest.correlation), (D("0.2"), D(-1)))
        self.assertEqual([(row.symbol, row.part) for row in got.rows], [("A", D("1.5")), ("B", D("-0.5"))])

    def test_the_closest_of_three(self):
        rest = [D("0.01") * (1 if i % 4 < 2 else -1) for i in range(100)]
        got = risk(holding("C", 1, rest), holding("A", 1, swinging("0.03")), holding("B", 1, swinging("0.02")))
        self.assertEqual((got.closest.first, got.closest.second), ("A", "B"))

    def test_without_cash_no_row_for_it(self):
        self.assertEqual([row.symbol for row in risk(holding("A", 3, swinging("0.02"))).rows], ["A"])
        thirds = risk(*(holding(name, 1, swinging("0.02")) for name in "ABC"))
        self.assertEqual((thirds.problem, len(thirds.rows)), (None, 3))


class WindowTests(unittest.TestCase):
    def test_a_day_without_a_price_takes_out_two_steps(self):
        got = risk(holding("A", 1, swinging("0.02"), missing={DAYS[50]}), holding("B", 1, swinging("0.01")))
        self.assertEqual((got.problem, got.sessions, got.left_out), (None, 98, 2))

    def test_the_shortest_record_sets_the_start(self):
        young = holding("B", 1, swinging("0.01")[:70], days=DAYS[30:])
        got = risk(holding("A", 1, swinging("0.02")), young)
        self.assertEqual((got.first, got.sessions, got.left_out), (DAYS[30], 70, 0))
        short = holding("B", 1, swinging("0.01")[:MIN_SESSIONS - 1], days=DAYS[-MIN_SESSIONS:])
        refused = risk(holding("A", 1, swinging("0.02")), short)
        self.assertEqual((refused.problem, refused.sessions), (RiskProblemV1("TOO_FEW_SESSIONS", "B"), MIN_SESSIONS - 1))
        enough = holding("B", 1, swinging("0.01")[:MIN_SESSIONS], days=DAYS[-MIN_SESSIONS - 1:])
        self.assertIsNone(risk(holding("A", 1, swinging("0.02")), enough).problem)

    def test_reasons(self):
        fine = holding("A", 1, swinging("0.02"))
        for got, expected in (
                (risk(), RiskProblemV1("NOTHING_HELD")), (risk(fine, days=()), RiskProblemV1("NO_SESSIONS")),
                (risk(fine, holding("B", 1, swinging("0.02"), missing={DAYS[-1]})), RiskProblemV1("NO_PRICE", "B")),
                (risk(fine, RiskHoldingV1("B", D(0), {})), RiskProblemV1("NO_PRICE", "B")),
                (risk(holding("A", 1, [D(0)] * 100)), RiskProblemV1("NO_MOVEMENT")), (risk(holding("A", 0, swinging("0.02"))), RiskProblemV1("NO_VALUE"))):
            self.assertEqual((got.problem, got.volatility, got.rows), (expected, None, ()))

    def test_one_that_never_moves_has_no_correlation(self):
        got = risk(holding("A", 1, swinging("0.02")), holding("B", 1, [D(0)] * 100))
        self.assertEqual((got.problem, got.closest), (None, None))


class IndependentTests(unittest.TestCase):
    def test_random_portfolios(self):
        rng = random.Random(7)
        for _ in range(10):
            count = rng.randint(2, 5)
            series = [[D(str(round(rng.gauss(0, 0.02), 6))) for _ in range(100)] for _ in range(count)]
            values = [rng.randint(1, 1000) for _ in range(count)]
            cash = rng.randint(0, 500)
            got = risk(*(holding(f"S{i}", values[i], series[i]) for i in range(count)), cash=str(cash), year=252)
            total = sum(values) + cash
            whole = [math.fsum(values[i] / total * float(series[i][t]) for i in range(count)) for t in range(100)]
            self.assertAlmostEqual(float(got.volatility), statistics.pstdev(whole) * math.sqrt(252), places=7)
            for row in got.rows:
                if row.symbol is not None:
                    i = int(row.symbol[1:])
                    part = values[i] / total * statistics.covariance([float(x) for x in series[i]], whole) / statistics.variance(whole)
                    self.assertAlmostEqual(float(row.part), part, places=7)
                    self.assertAlmostEqual(float(row.volatility), statistics.pstdev(float(x) for x in series[i]) * math.sqrt(252), places=7)
            pairs = {(f"S{i}", f"S{j}"): statistics.correlation([float(x) for x in series[i]], [float(x) for x in series[j]])
                     for i in range(count) for j in range(i + 1, count)}
            best = max(pairs, key=pairs.get)
            self.assertEqual((got.closest.first, got.closest.second), best)
            self.assertAlmostEqual(float(got.closest.correlation), pairs[best], places=7)
            self.assertAlmostEqual(float(got.worst_return), min(whole), places=7)
            self.assertAlmostEqual(float(sum(row.part for row in got.rows)), 1, places=6)


if __name__ == "__main__":
    unittest.main()
