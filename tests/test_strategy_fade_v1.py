"""The alarm rule: its limit, what counts as behind, how often it is wrong, and what it can notice."""

from __future__ import annotations

import random
import unittest
from decimal import Decimal
from fractions import Fraction

from trade_platform.strategy_fade_v1 import (
    _ALLOWED,
    FALSE_ALARMS_V1,
    MAX_WATCHED_V1,
    RUNS_V1,
    StrategyFadeError,
    strategy_fade_v1,
)

D = Decimal


def drawn(count: int, seed: int, average: float = 0.01, spread: float = 0.03) -> list[Decimal]:
    source = random.Random(seed)
    return [D(f"{source.gauss(average, spread):.8f}") for _ in range(count)]


class StrategyFadeTests(unittest.TestCase):
    def test_behind_by_hand(self) -> None:
        test = [D("0.03"), D("-0.01")] * 15  # 0.01 on average
        found = strategy_fade_v1(test, [D("0.01"), D("-0.02"), D("0.05")])
        self.assertEqual((found.expected_trades, found.average, found.watch), (30, D("0.01"), 30))
        self.assertEqual(found.behind, (D(0), D("0.03"), D("-0.01")))
        self.assertIsNone(found.alarm_after)

    def test_the_alarm_goes_off_at_the_first_trade_beyond_the_limit(self) -> None:
        test = drawn(60, 1)
        limit = strategy_fade_v1(test, []).limit
        average = sum(map(Fraction, test)) / 60
        # One trade that is exactly as far behind as the limit is no alarm yet; the next small loss is.
        exactly = D(round(Fraction(average - Fraction(limit)) * 10**8)) / 10**8
        found = strategy_fade_v1(test, [exactly + D("0.0000001"), D("-0.001"), D("5"), D("-9")])
        self.assertEqual(found.alarm_after, 2)
        self.assertLess(found.behind[2], 0)  # back in front afterwards, and the alarm stays
        self.assertEqual(found.limit, limit)

    def test_as_far_behind_as_the_limit_is_no_alarm(self) -> None:
        test = [D("0.03"), D("-0.01")] * 15
        limit = strategy_fade_v1(test, []).limit
        found = strategy_fade_v1(test, [D("0.01") - limit])
        self.assertEqual((found.behind, found.alarm_after), ((limit,), None))
        self.assertEqual(strategy_fade_v1(test, [D("0.01") - limit - D("0.00000001")]).alarm_after, 1)

    def test_the_limit_against_another_calculation(self) -> None:
        # Worst moment of the watch, in floats, with the average of a test that was drawn again as well.
        test, source, worst = drawn(60, 8), random.Random(4), []
        shares = [float(trade) for trade in test]
        for _ in range(4_000):
            average, reached, furthest = sum(source.choices(shares, k=60)) / 60, 0.0, -9.0
            for trade in source.choices(shares, k=60):
                reached += average - trade
                furthest = max(furthest, reached)
            worst.append(furthest)
        single = sorted(worst)[3_800]
        limit = float(strategy_fade_v1(test, []).limit)
        self.assertGreater(limit, single * 0.93)
        self.assertLess(limit, single * 1.12)  # rows of trades may ask for a little more
        self.assertEqual(Fraction(_ALLOWED + 1, RUNS_V1 + 1), Fraction(FALSE_ALARMS_V1))

    def test_a_recovery_does_not_hide_how_far_behind_it_was(self) -> None:
        test = drawn(40, 2)
        fallen = strategy_fade_v1(test, [D("-0.2")]).as_far_behind
        later = strategy_fade_v1(test, [D("-0.2"), D("0.4")]).as_far_behind
        assert fallen is not None and later is not None
        self.assertLess(later, D("0.3"))
        self.assertGreaterEqual(later, fallen)

    def test_the_limit_knows_nothing_about_the_trades_since(self) -> None:
        test = drawn(40, 2)
        without, bad = strategy_fade_v1(test, []), strategy_fade_v1(test, [D("-0.5")] * 3)
        self.assertEqual((without.limit, without.watch, without.noticed, without.noticed_after), (bad.limit, bad.watch, bad.noticed, bad.noticed_after))
        self.assertEqual((without.behind, without.as_far_behind, without.alarm_after), ((), None, None))
        self.assertEqual((bad.as_far_behind, bad.alarm_after), (D("0.0005"), 1))
        self.assertEqual(strategy_fade_v1(test, [D(1)]).as_far_behind, D(1))

    def test_the_watch_ends(self) -> None:
        test = drawn(25, 3)
        late = [D("0.01")] * 25 + [D("-3")]
        found = strategy_fade_v1(test, late)
        self.assertEqual((len(found.behind), found.alarm_after), (25, None))
        self.assertEqual(strategy_fade_v1(drawn(300, 3), []).watch, MAX_WATCHED_V1)

    def test_how_often_it_is_wrong_and_what_it_notices(self) -> None:
        wrong = right = 0
        for seed in range(60):
            same = drawn(80, seed)
            found = strategy_fade_v1(same[:40], same[40:])
            wrong += found.alarm_after is not None
            right += strategy_fade_v1(same[:40], drawn(40, seed + 1_000, average=-0.02)).alarm_after is not None
        self.assertLessEqual(wrong, 7)  # 5 of 100 are declared; 8 or more of 60 happen about once in a hundred times
        self.assertGreater(right, 50)

    def test_what_it_notices_is_said_before(self) -> None:
        strong, weak = (strategy_fade_v1(drawn(100, 5, average), []) for average in (0.03, 0.003))
        assert strong.noticed is not None and weak.noticed is not None
        self.assertGreater(strong.noticed, D("0.95"))
        self.assertLess(weak.noticed, D("0.4"))
        # The same share, drawn here again with other numbers.
        test, source, seen = drawn(100, 5, 0.03), random.Random(9), []
        average = sum(test) / 100
        for _ in range(400):
            found = [trade - average for trade in source.choices(test, k=100)]
            behind, first = D(0), None
            for number, trade in enumerate(found, 1):
                behind += average - trade
                first = first or (number if behind > strong.limit else None)
            seen.append(first)
        self.assertAlmostEqual(float(strong.noticed), sum(map(bool, seen)) / 400, delta=0.05)
        assert strong.noticed_after is not None
        self.assertAlmostEqual(strong.noticed_after, sorted(first for first in seen if first)[len(seen) // 2], delta=4)
        self.assertIsNone(strategy_fade_v1([-trade for trade in test], []).noticed)

    def test_the_part_of_unchanged_strategies_is_drawn_correctly(self) -> None:
        # Every trade of the test wins or loses the same. After one losing trade, half of all strategies are as far behind.
        test = [D("0.02"), D("-0.01")] * 50
        found = strategy_fade_v1(test, [D("-0.01")])
        assert found.as_far_behind is not None
        self.assertAlmostEqual(float(found.as_far_behind), 0.5, delta=0.08)

    def test_phases_in_the_test_widen_the_limit(self) -> None:
        test = [D("0.03")] * 50 + [D("-0.02")] * 50
        mixed = [trade for pair in zip(test[:50], test[50:], strict=True) for trade in pair]
        self.assertGreater(strategy_fade_v1(test, []).limit, strategy_fade_v1(mixed, []).limit * D("1.5"))
        # Trades that take turns look steadier in rows than they are. The single trades then set the limit.
        random.Random(1).shuffle(test)
        self.assertGreater(strategy_fade_v1(mixed, []).limit, strategy_fade_v1(test, []).limit * D("0.8"))

    def test_refusals(self) -> None:
        for test, since, code in ((drawn(19, 1), [], "number_of"), (drawn(1_001, 1), [], "number_of"), (drawn(20, 1), [D("NaN")], "finite"),
                                  (drawn(20, 1), [D(1_001)], "finite"), ([*drawn(20, 1), 0.1], [], "finite")):
            with self.assertRaisesRegex(StrategyFadeError, code):
                strategy_fade_v1(test, since)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
