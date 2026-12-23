"""Stress test: hand-computed changes, the refusals, and invariants over many generated portfolios."""
import random
import unittest
from decimal import Decimal

from tests.test_personal_portfolio_rebalance_v1 import DAY, snapshot
from trade_platform.personal_portfolio_calculation_v1 import CalculationRefused
from trade_platform.personal_portfolio_stress_v1 import stress_v1

D = Decimal
SYMBOLS = {"a": "AAA", "b": "BBB"}


class StressTests(unittest.TestCase):
    #: 6,000 in a, 3,000 in b and 1,000 in cash.
    CURRENT = staticmethod(lambda: snapshot("1000", {"a": ("60", "100"), "b": ("60", "50")}))

    def codes(self, current: object, changes: dict[str, str | None]) -> list[tuple[str, str | None]]:
        with self.assertRaises(CalculationRefused) as caught:
            stress_v1(current, SYMBOLS, changes)  # type: ignore[arg-type]
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_a_fall_and_a_rise(self) -> None:
        # a loses 50% = 3,000 and b gains 20% = 600: 7,600 of 10,000 are left, and 2,400 / 7,600 is the way back.
        result = stress_v1(self.CURRENT(), SYMBOLS, {"b": "20", "a": "-50"})
        self.assertEqual((result.value_before, result.value_after, result.change), (D("10000"), D("7600"), D("-2400")))
        self.assertEqual((result.change_percent, result.recovery_percent), (D("-24"), D("31.5789")))
        a, b = result.rows
        self.assertEqual((a.symbol, a.change, a.value_after, a.part_percent), ("AAA", D("-3000"), D("3000"), D("-30")))
        self.assertEqual((b.symbol, b.change, b.value_after, b.part_percent), ("BBB", D("600"), D("3600"), D("6")))
        self.assertEqual((a.percent_before, a.percent_after, b.percent_after), (D("60"), D("39.4737"), D("47.3684")))
        self.assertEqual((result.oldest_price_day, result.newest_price_day), (DAY, DAY))

    def test_the_largest_loss_comes_first(self) -> None:
        result = stress_v1(self.CURRENT(), SYMBOLS, {"a": "-1", "b": "-90"})
        self.assertEqual([row.symbol for row in result.rows], ["BBB", "AAA"])

    def test_no_loss_needs_no_way_back(self) -> None:
        for changes in ({"a": "0", "b": "0"}, {"a": "10", "b": "0"}):
            self.assertIsNone(stress_v1(self.CURRENT(), SYMBOLS, changes).recovery_percent)

    def test_everything_lost(self) -> None:
        result = stress_v1(snapshot("0", {"a": ("0.33333333", "3.33333333")}), SYMBOLS, {"a": "-100"})
        self.assertEqual((result.value_after, result.change_percent), (D(0), D(-100)))
        self.assertIsNone(result.recovery_percent)
        self.assertEqual(result.rows[0].percent_after, D(0))

    def test_missing_evidence_blocks_the_calculation(self) -> None:
        self.assertEqual(self.codes(self.CURRENT(), {"a": "-10"}), [("missing_input", "changes.b")])
        self.assertEqual(self.codes(self.CURRENT(), {"a": "-100.01", "b": "1e1"}),
                         [("percent_out_of_range", "changes.a"), ("not_a_plain_decimal", "changes.b")])
        self.assertEqual(self.codes(self.CURRENT(), {"a": "1", "b": "1", "c": "1"}), [("not_held", "changes.c")])
        self.assertEqual(self.codes(snapshot("5", {"a": ("1", None)}), {"a": "-10"}), [("missing_price", None)])
        self.assertEqual(self.codes(snapshot("5", {}), {}), [("nothing_held", None)])

    def test_the_parts_add_up_and_no_loss_is_understated(self) -> None:
        random_ = random.Random(20260106)
        for _ in range(400):
            names = [f"i{n}" for n in range(random_.randint(1, 5))]
            current = snapshot(str(D(random_.randint(0, 10**9)).scaleb(-4)), {
                name: (str(D(random_.randint(1, 10**10)).scaleb(-8)), str(D(random_.randint(1, 10**9)).scaleb(-random_.randint(0, 8)))) for name in names})
            changes = {name: str(D(random_.randint(-10**10, 3 * 10**10)).scaleb(-8)) for name in names}
            result = stress_v1(current, {}, changes)
            self.assertEqual(result.value_before, current.total_value)
            self.assertEqual(result.cash + sum(row.value_after for row in result.rows), result.value_after)
            self.assertEqual(sum(row.change for row in result.rows), result.change)
            for row in result.rows:
                self.assertGreaterEqual(row.value_after, 0)
                exact = row.value_before * row.price_change_percent / 100
                self.assertTrue(D(0) <= exact - row.change < D("1.0001E-8"))


if __name__ == "__main__":
    unittest.main()
