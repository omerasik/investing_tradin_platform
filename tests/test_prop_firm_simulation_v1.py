"""A strategy against evaluation rules: the account inside a candle, the days, both readings, and the older evaluator as a check.

Every rulebook here is FICTIONAL; its numbers are chosen for the arithmetic.
"""

from __future__ import annotations

import random
import unittest
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import START, bar, costs, document, random_bars
from tests.test_multi_market_engine_v1 import pair, panel, rotation
from trade_platform import prop_firm_rulebook_v1 as book_v1
from trade_platform import prop_firm_simulation_v1 as sim
from trade_platform.multi_market_engine_v1 import (
    LinesV1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
    trade_targets_v1,
)
from trade_platform.prop_firm_rulebook_v1 import (
    NOT_IN_RULEBOOK,
    AccountSnapshotV1,
    AccountTimelineV1,
    DailyLossRuleV1,
    DailyReferenceV1,
    DrawdownKindV1,
    DrawdownLockV1,
    DrawdownRuleV1,
    LimitComparisonV1,
    MoneyBasisV1,
    ProfitTargetRuleV1,
    PropFirmRulebookV1,
    RestrictionEffectV1,
    RuleOutcomeV1,
    SnapshotKindV1,
    evaluate_prop_rules_v1,
)
from trade_platform.rule_strategy_engine_v1 import (
    AccountBarV1,
    BarSeriesV1,
    continuous_bars_v1,
    run_rule_strategy_v1,
)
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1

D = Decimal
HOUR = 3_600
EQUITY, BALANCE = MoneyBasisV1.EQUITY, MoneyBasisV1.BALANCE
CLOSES, INSIDE = sim.AT_CLOSES, sim.INSIDE_CANDLES


def rulebook(version: str = "1", **changes: Any) -> PropFirmRulebookV1:
    rules: dict[str, Any] = {
        "currency": "USD", "initial_balance": D(1000), "money_quantum": D("0.01"), "time_zone": "UTC", "daily_reset_local_time": time(0, 0),
        "limit_comparison": LimitComparisonV1.BREACH_AT_OR_BELOW_FLOOR,
        **dict.fromkeys(("daily_loss", "maximum_drawdown", "profit_target", "minimum_trading_days", "allowed_instruments", "maximum_leverage",
                         "news_event_restriction", "weekend_restriction"), NOT_IN_RULEBOOK), **changes}
    return PropFirmRulebookV1("FICTIONAL Firm", "Test", version, book_v1.RulebookSourceV1(book_v1.RulebookSourceKindV1.FICTIONAL_FIXTURE), rules)


def drawdown(kind: DrawdownKindV1, amount: str, *, peak: MoneyBasisV1 = EQUITY, on: MoneyBasisV1 = EQUITY, lock: bool = False) -> DrawdownRuleV1:
    return DrawdownRuleV1(kind, D(amount), peak, on, DrawdownLockV1.LOCK_AT_INITIAL_BALANCE if lock else DrawdownLockV1.NO_LOCK)


def day_rows(*days: Sequence[tuple[str, str, str, str]]) -> list[AccountBarV1]:
    """An invented account: every day has bars of equal length, each (lowest, highest, equity, balance)."""
    out = []
    for number, rows in enumerate(days):
        step = timedelta(days=1) / len(rows)
        for i, row in enumerate(rows):
            at = START + timedelta(days=number) + i * step
            lowest, highest, equity, balance = map(D, row)
            out.append(AccountBarV1(at, at + step, lowest, highest, equity, balance, D(0), True))
    return out


def follow(rows: list[AccountBarV1], **rules: Any) -> dict[str, sim.AttemptV1]:
    """The first attempt of both readings on an invented account over all of its days."""
    opens = [item.opened_at for item in rows] + [rows[-1].closed_at]
    days = (rows[-1].closed_at - START).days
    result = sim.simulate_prop_firm_v1(rulebook(**rules), opens, rows[0].closed_at - rows[0].opened_at,
                                       lambda start, stop, _: rows[start:stop], markets=["X"], days=days)
    return {name: reading.attempts[0] for name, reading in result.readings.items()}


def flat(value: str) -> tuple[str, str, str, str]:
    return value, value, value, value


class AccountBookTests(unittest.TestCase):
    """What the engines write down about the account during every bar."""

    def one(self, rows: list[tuple[Any, ...]], **changes: Any) -> list[AccountBarV1]:
        book: list[AccountBarV1] = []
        strategy = parse_rule_strategy_v1(document(**changes)).resolve({})
        run_rule_strategy_v1(continuous_bars_v1(rows, step_seconds=86_400), strategy, costs(), capital=D(1000), book=book)
        return book

    def test_long_with_stop_and_target_by_hand(self) -> None:
        # In at 100 with 10 units after the first close above 100; the stop is at 90, the target at 120.
        rows = [bar(0, "100", "101", "100", "101"), bar(1, "100", "112", "95", "105"), bar(2, "105", "118", "80", "85"), bar(3, "85", "85", "85", "85")]
        book = self.one(rows, exits={"stop_loss_percent": "10", "take_profit_percent": "20"})
        self.assertEqual([(b.lowest, b.highest, b.equity, b.balance, b.exposure, b.entered) for b in book[:3]], [
            (1000, 1000, 1000, 1000, 0, False), (950, 1120, 1050, 1000, 1050, True), (900, 1180, 900, 900, 0, False)])
        # The target is met in the third bar: its low counts, the price beyond the target does not.
        rows[2] = bar(2, "105", "130", "95", "125")
        self.assertEqual((self.one(rows, exits={"stop_loss_percent": "10", "take_profit_percent": "20"})[2]), AccountBarV1(
            rows[2][0], rows[3][0], D(950), D(1200), D(1200), D(1200), D(0), False))

    def test_short_and_gap_at_the_open_by_hand(self) -> None:
        rows = [bar(0, "100", "100", "99", "99"), bar(1, "100", "104", "90", "95"), bar(2, "130", "150", "70", "100"), bar(3, "100", "100", "100", "100")]
        book = self.one(rows, long_entry=None, long_exit=None, short_entry={"left": "close", "op": "<", "right": "100"},
                        exits={"stop_loss_percent": "10"})
        self.assertEqual((book[1].lowest, book[1].highest, book[1].balance), (960, 1100, 1000))
        # The bar opens beyond the stop: closed there, so nothing of that bar's range counts.
        self.assertEqual((book[2].lowest, book[2].highest, book[2].equity), (700, 700, 700))

    def check(self, book: list[AccountBarV1], account: Any, capital: Decimal) -> None:
        self.assertEqual([b.equity for b in book], list(account.equity))
        self.assertEqual([b.closed_at for b in book], list(account.times))
        for item in book:
            self.assertLessEqual(item.lowest, item.equity + D("1E-9"))
            self.assertGreaterEqual(item.highest, item.equity - D("1E-9"))
            if not item.exposure:
                self.assertAlmostEqual(item.balance, item.equity, 6)
        self.assertAlmostEqual(book[-1].balance, capital + sum(t.net for t in account.trades), 5)

    def test_the_book_agrees_with_the_run_and_changes_nothing(self) -> None:
        for seed in range(6):
            bars = random_bars(200, seed, gaps=(60, 130))
            both = document(short_entry={"left": "close", "op": "<", "right": "95"}, short_exit={"left": "close", "op": ">", "right": "98"},
                            exits={"stop_loss_percent": "4", "trailing_stop_percent": "3", "take_profit_percent": "6"})
            strategy = parse_rule_strategy_v1(both).resolve({})
            book: list[AccountBarV1] = []
            run = run_rule_strategy_v1(bars, strategy, costs("0.001", "0.05"), capital=D(1000), book=book)
            self.assertEqual(run, run_rule_strategy_v1(bars, strategy, costs("0.001", "0.05"), capital=D(1000)))
            self.assertGreater(len(run.trades), 5)
            self.check(book, run, D(1000))

    def test_several_markets(self) -> None:
        where = panel(A=random_bars(150, 1), B=random_bars(150, 2, gaps=(70,)), C=random_bars(150, 3))
        declared = (rotation(long={"count": "2", "keep": "2", "only_if": None}, short={"count": "1", "keep": "1", "only_if": None}, minimum_markets="3"),)
        for raw in declared:
            strategy, book, lines = parse_multi_market_strategy_v1(raw), list[AccountBarV1](), LinesV1()
            run = run_multi_market_v1(where, strategy, costs("0.001", "0.05"), capital=D(1000), start=2, lines=lines, book=book)
            self.assertEqual(run, run_multi_market_v1(where, strategy, costs("0.001", "0.05"), capital=D(1000), start=2))
            self.check(book, run.account, D(1000))
            self.assertAlmostEqual(max(b.exposure / b.equity for b in book), run.highest_exposure, 6)

    def test_a_pair_by_hand(self) -> None:
        # Both sides open at 100 with 5 units each; the balance keeps still while the open gain moves.
        a = [bar(i, p, p, p, p) for i, p in enumerate(["100", "100", "100", "80", "100", "110", "100"])]
        a[4] = bar(4, "100", "120", "90", "100")
        b = [bar(i, "100", "110" if i == 4 else "100", "95" if i == 4 else "100", "100") for i in range(7)]
        where = panel(A=continuous_bars_v1(a, step_seconds=86_400), B=continuous_bars_v1(b, step_seconds=86_400))
        book: list[AccountBarV1] = []
        run_multi_market_v1(where, parse_multi_market_strategy_v1(pair(length="4", enter_at="1", leave_at="0")), costs(), capital=D(1000), book=book)
        opened = book[4]
        self.assertTrue(opened.entered)
        self.assertEqual((opened.balance, opened.equity, opened.exposure), (1000, 1000, 1000))
        self.assertEqual((opened.lowest, opened.highest), (1000 - 50 - 50, 1000 + 100 + 25))  # long A, short B


    def test_a_position_that_is_made_smaller_by_hand(self) -> None:
        where = panel(A=continuous_bars_v1([bar(i, p, p, p, p) for i, p in enumerate(["100", "100", "200", "300"])], step_seconds=86_400), B=random_bars(4, 1))
        book: list[AccountBarV1] = []
        trade_targets_v1(where, {0: {0: D(1)}, 1: {0: D("0.5")}}, costs(), capital=D(1000), identity="x", book=book)
        # 10 units at 100; 5 of them are sold at 200, which makes 500 of the gain real.
        self.assertEqual([(b.balance, b.equity, b.entered) for b in book],
                         [(1000, 1000, False), (1000, 1000, True), (1500, 2000, False), (2500, 2500, False)])
        book.clear()
        trade_targets_v1(where, {0: {0: D(1)}}, costs(), capital=D(1000), identity="x", book=book)
        self.assertEqual([(b.balance, b.entered) for b in book], [(1000, False), (1000, True), (1000, False), (3000, False)])


class RuleTests(unittest.TestCase):
    def test_static_drawdown_in_both_readings(self) -> None:
        rows = day_rows([("899", "1000", "950", "1000"), flat("1000")], [flat("1000"), flat("900")])
        found = follow(rows, maximum_drawdown=drawdown(DrawdownKindV1.STATIC, "100"))
        self.assertEqual([(a.outcome, a.days, a.value, a.limit) for a in found.values()], [(sim.DRAWDOWN, 2, 900, 900), (sim.DRAWDOWN, 1, 899, 900)])
        above = follow(rows, maximum_drawdown=drawdown(DrawdownKindV1.STATIC, "100"), limit_comparison=LimitComparisonV1.BREACH_BELOW_FLOOR)
        self.assertEqual((above[CLOSES].outcome, above[INSIDE].outcome), (sim.OPEN, sim.DRAWDOWN))
        on_balance = follow(rows, maximum_drawdown=drawdown(DrawdownKindV1.STATIC, "100", on=BALANCE))
        self.assertEqual([a.days for a in on_balance.values()], [2, 2])

    def test_trailing_drawdown_and_its_lock(self) -> None:
        rows = day_rows([("1000", "1300", "1200", "1000"), flat("1150")], [flat("1099"), flat("1099")])
        intraday = follow(rows, maximum_drawdown=drawdown(DrawdownKindV1.TRAILING_INTRADAY, "100"))
        self.assertEqual([(a.days, a.limit) for a in intraday.values()], [(2, 1100), (1, 1200)])
        end_of_day = follow(rows, maximum_drawdown=drawdown(DrawdownKindV1.TRAILING_END_OF_DAY, "50"))
        self.assertEqual([(a.days, a.limit) for a in end_of_day.values()], [(2, 1100), (2, 1100)])
        for kind in (DrawdownKindV1.TRAILING_INTRADAY, DrawdownKindV1.TRAILING_END_OF_DAY):
            self.assertEqual(follow(rows, maximum_drawdown=drawdown(kind, "100", lock=True))[CLOSES].outcome, sim.OPEN)
        # The highest balance is 1150; the open gain of the first candle does not count.
        on_balance = follow(rows, maximum_drawdown=drawdown(DrawdownKindV1.TRAILING_INTRADAY, "51", peak=BALANCE))
        self.assertEqual([(a.days, a.limit) for a in on_balance.values()], [(2, 1099), (2, 1099)])
        open_gain = day_rows([flat("1000"), ("1000", "1200", "1200", "1000")], [flat("1000"), flat("1000")])
        for basis, outcome in ((BALANCE, sim.OPEN), (EQUITY, sim.DRAWDOWN)):
            rule = drawdown(DrawdownKindV1.TRAILING_END_OF_DAY, "100", peak=basis)
            self.assertEqual(follow(open_gain, maximum_drawdown=rule)[CLOSES].outcome, outcome)

    def test_the_daily_loss_starts_again_every_day(self) -> None:
        rows = day_rows([flat("960"), flat("960")], [flat("920"), flat("920")], [("920", "920", "920", "950"), flat("905")])
        amount = {r: DailyLossRuleV1(D(45), r, EQUITY) for r in DailyReferenceV1}
        by_balance = follow(rows, daily_loss=amount[DailyReferenceV1.START_OF_DAY_BALANCE])
        self.assertEqual(by_balance[CLOSES].outcome, sim.OPEN)
        rows = day_rows([flat("960"), ("960", "990", "990", "960")], [flat("944"), flat("944")])
        self.assertEqual(follow(rows, daily_loss=amount[DailyReferenceV1.START_OF_DAY_BALANCE])[CLOSES].outcome, sim.OPEN)
        larger = follow(rows, daily_loss=amount[next(r for r in DailyReferenceV1 if r is not DailyReferenceV1.START_OF_DAY_BALANCE)])[CLOSES]
        self.assertEqual((larger.outcome, larger.days, larger.limit), (sim.DAILY, 2, 945))
        touched = day_rows([flat("955"), flat("955")])
        for comparison, outcome in ((LimitComparisonV1.BREACH_AT_OR_BELOW_FLOOR, sim.DAILY), (LimitComparisonV1.BREACH_BELOW_FLOOR, sim.OPEN)):
            rule = amount[DailyReferenceV1.START_OF_DAY_BALANCE]
            self.assertEqual(follow(touched, daily_loss=rule, limit_comparison=comparison)[CLOSES].outcome, outcome)

    def test_the_target_needs_its_days_and_comes_after_the_limits(self) -> None:
        rows = day_rows([flat("1100"), flat("1100")], [flat("1100"), flat("1100")], [flat("1100"), flat("1100")])
        target = ProfitTargetRuleV1(D(100), EQUITY)
        self.assertEqual([a.days for a in follow(rows, profit_target=target).values()], [1, 1])
        self.assertEqual([a.days for a in follow(rows, profit_target=target, minimum_trading_days=3).values()], [3, 3])
        same = day_rows([("890", "1100", "1100", "1100"), flat("1100")])
        both = follow(same, profit_target=target, maximum_drawdown=drawdown(DrawdownKindV1.STATIC, "100"))
        self.assertEqual((both[CLOSES].outcome, both[INSIDE].outcome), (sim.TARGET, sim.DRAWDOWN))
        open_gain = day_rows([("1000", "1100", "1100", "1000"), flat("1000")])
        self.assertEqual(follow(open_gain, profit_target=ProfitTargetRuleV1(D(100), BALANCE))[CLOSES].outcome, sim.OPEN)

    def test_a_day_that_only_closes_a_position_is_no_trading_day(self) -> None:
        # FTMO: a trading day is a day "during which at least one position is opened".
        rows = day_rows([flat("1100")], [flat("1100")], [flat("1100")], [flat("1100")])
        target = ProfitTargetRuleV1(D(100), BALANCE)
        rows[1] = replace(rows[1], entered=False)
        self.assertEqual([a.days for a in follow(rows, profit_target=target, minimum_trading_days=3).values()], [4, 4])
        rows[3] = replace(rows[3], entered=False)
        self.assertEqual(follow(rows, profit_target=target, minimum_trading_days=3)[CLOSES].outcome, sim.OPEN)

    def test_a_balance_target_waits_for_the_loss_of_open_positions(self) -> None:
        # The target counts "with all positions closed": closing everything here would leave 1050, then 1100.
        rows = day_rows([("1050", "1100", "1050", "1100")], [("1050", "1100", "1100", "1100")])
        self.assertEqual(follow(rows, profit_target=ProfitTargetRuleV1(D(100), BALANCE))[CLOSES].days, 2)

    def test_a_target_reached_mostly_on_one_day_waits(self) -> None:
        # The example of FTMO's page (2026-12-24): +6000, -2000, +4000, +2000 is 60 % on the best day; 12000 in total are needed for 50 %.
        path = ["1060", "1040", "1080", "1100", "1119.99", "1120"]
        target = ProfitTargetRuleV1(D(100), BALANCE)
        for share, day in ((None, 4), (NOT_IN_RULEBOOK, 4), (D(60), 4), (D(50), 6), (D("59.99"), 5)):
            with self.subTest(share=share):
                ends = follow(day_rows(*([flat(value)] for value in path)), profit_target=target, best_day_share_percent=share)
                self.assertEqual([(end.outcome, end.days) for end in ends.values()], [(sim.TARGET, day)] * 2)
        # The day on which the target is reached counts too, and only its closed profit.
        self.assertEqual(follow(day_rows([flat("1020")], [flat("1100")]), profit_target=target, best_day_share_percent=D(50))[CLOSES].outcome, sim.OPEN)
        opened = day_rows([("1000", "1090", "1090", "1000")], [flat("1050")], [flat("1100")])
        self.assertEqual(follow(opened, profit_target=target, best_day_share_percent=D(50))[CLOSES].days, 3)
        # Closing an open gain of 200 today would make this day the best with 75 %: it is not reached with all positions closed.
        waiting = day_rows([flat("1050")], [flat("1100")], [("1300", "1300", "1300", "1100")])
        self.assertEqual(follow(waiting[:1] + waiting[2:], profit_target=target, best_day_share_percent=D(50))[CLOSES].outcome, sim.OPEN)

    def test_the_best_day_rule_is_never_silently_left_out(self) -> None:
        def not_checked(**rules: Any) -> tuple[str, ...]:
            rows = day_rows([flat("1000")])
            return sim.simulate_prop_firm_v1(rulebook(**rules), [START, rows[-1].closed_at], timedelta(days=1), lambda *_: rows, markets=["X"], days=1).not_checked

        target = ProfitTargetRuleV1(D(100), BALANCE)
        self.assertEqual(not_checked(profit_target=target), ("best_day_share_percent",))  # saved before the question existed
        self.assertEqual(not_checked(best_day_share_percent=D(30)), ("best_day_share_percent",))  # no target: no moment to measure it
        self.assertEqual(not_checked(profit_target=target, best_day_share_percent=D(50)), ())
        self.assertEqual(not_checked(best_day_share_percent=NOT_IN_RULEBOOK), ())

    def test_leverage_and_a_lost_account(self) -> None:
        rows = day_rows([flat("1000"), flat("0")])
        self.assertEqual(follow(rows)[CLOSES].outcome, sim.LOST)
        at = rows[0]
        rows[0] = AccountBarV1(at.opened_at, at.closed_at, at.lowest, at.highest, at.equity, at.balance, D(2001), True)
        self.assertEqual(follow(rows, maximum_leverage=D(2))[CLOSES].outcome, sim.LEVERAGE)


class WindowTests(unittest.TestCase):
    bars: BarSeriesV1

    @classmethod
    def setUpClass(cls) -> None:
        cls.bars = random_bars(24 * 20, 5, step=HOUR, volatility=0.004)

    def simulate(self, bars: BarSeriesV1, book: PropFirmRulebookV1, days: int = 3, **more: Any) -> sim.PropFirmSimulationV1:
        strategy, lines = parse_rule_strategy_v1(document()).resolve({}), dict[Any, Any]()

        def runner(start: int, stop: int, capital: Decimal) -> list[AccountBarV1]:
            account: list[AccountBarV1] = []
            run_rule_strategy_v1(bars, strategy, costs("0.0005"), capital=capital, start=start, stop=stop, lines=lines, book=account)
            return account

        return sim.simulate_prop_firm_v1(book, bars.open_at, timedelta(seconds=HOUR), runner, markets=["X"], days=days, **more)

    def test_whole_days_and_whole_windows_only(self) -> None:
        book = rulebook(profit_target=ProfitTargetRuleV1(D(5), EQUITY))
        result = self.simulate(self.bars, book)
        started = [a.started_at for a in result.readings[CLOSES].attempts]
        self.assertEqual(started, [START + timedelta(days=i) for i in range(17)])  # day 17 would need the candle after the last one
        self.assertEqual((result.separate_windows, result.rulebook_hash), (6, book.content_hash))
        later = self.simulate(self.bars, book, first=5)
        self.assertEqual(later.readings[CLOSES].attempts, result.readings[CLOSES].attempts[1:])
        self.assertEqual(sum(result.readings[CLOSES].counts().values()), 17)
        self.assertIsNone(result.readings[CLOSES].typical_days(sim.DAILY))
        with self.assertRaisesRegex(sim.PropFirmSimulationRefused, "no_whole_window"):
            self.simulate(self.bars, book, days=20)

    def test_candles_after_the_window_do_not_matter(self) -> None:
        book = rulebook(profit_target=ProfitTargetRuleV1(D(10), EQUITY), maximum_drawdown=drawdown(DrawdownKindV1.STATIC, "10"))
        full = self.simulate(self.bars, book).readings
        cut = self.simulate(self.bars, book, stop=24 * 10 + 1).readings
        for name in full:
            self.assertEqual(cut[name].attempts, full[name].attempts[:8])

    def test_the_end_of_a_window_does_not_close_the_position(self) -> None:
        # The open gain reaches the target on the balance only if somebody closes the position.
        prices = ["101"] * 24 + ["150"] * 48
        rising = continuous_bars_v1([(START + timedelta(hours=i), D(p), D(p), D(p), D(p), D(1)) for i, p in enumerate(prices)], step_seconds=HOUR)
        result = self.simulate(rising, rulebook(profit_target=ProfitTargetRuleV1(D(100), BALANCE)), days=2)
        self.assertEqual([a.outcome for a in result.readings[CLOSES].attempts], [sim.OPEN])

    def test_time_zone_and_change_of_the_clocks(self) -> None:
        book = rulebook(time_zone="America/New_York", daily_reset_local_time=time(17, 0), profit_target=ProfitTargetRuleV1(D(5), EQUITY))
        self.assertEqual(self.simulate(self.bars, book).readings[CLOSES].attempts[0].started_at, START + timedelta(hours=22))
        # In 2024 New York skips 02:00 to 03:00 on 10 March.
        spring = continuous_bars_v1([(at + timedelta(days=62), *row) for at, *row in zip(
            self.bars.open_at, self.bars.open, self.bars.high, self.bars.low, self.bars.close, self.bars.volume, strict=True)], step_seconds=HOUR)
        gap = self.simulate(spring, rulebook(time_zone="America/New_York", daily_reset_local_time=time(2, 0),
                                             profit_target=ProfitTargetRuleV1(D(5), EQUITY)))
        unresolved = [a.started_at.date().isoformat() for a in gap.readings[CLOSES].attempts if a.outcome == sim.UNRESOLVED]
        self.assertEqual(unresolved[0], "2024-03-07")
        self.assertEqual(gap.readings[CLOSES].counts()[sim.UNRESOLVED], len(unresolved))
        self.assertGreater(len(gap.readings[CLOSES].attempts), len(unresolved))

    def test_refusals(self) -> None:
        for book, code in ((rulebook(profit_target=None), "rulebook_incomplete:MISSING_OWNER_PROP_PROFIT_TARGET"),
                           (rulebook(allowed_instruments=("Y",)), "market_not_allowed:X"),
                           (rulebook(daily_reset_local_time=time(0, 30)), "candles_cross_the_daily_reset")):
            with self.subTest(code=code), self.assertRaisesRegex(sim.PropFirmSimulationRefused, code):
                self.simulate(self.bars, book)
        with self.assertRaisesRegex(sim.PropFirmSimulationRefused, "window_invalid"):
            self.simulate(self.bars, rulebook(), days=0)
        named = self.simulate(self.bars, rulebook(news_event_restriction=RestrictionEffectV1.NO_FILLS_IN_WINDOW))
        self.assertEqual(named.not_checked, ("news_event_restriction", "best_day_share_percent"))
        self.assertNotEqual(rulebook("1").content_hash, rulebook("2").content_hash)


class EvaluatorAgreementTests(unittest.TestCase):
    """The closes, handed to ``evaluate_prop_rules_v1`` as a timeline, must break the same rules at the same candles."""

    def timeline(self, account: list[AccountBarV1], capital: Decimal) -> AccountTimelineV1:
        cent, tick = D("0.01"), timedelta(seconds=1)
        out = [AccountSnapshotV1(account[0].opened_at, SnapshotKindV1.START, capital, capital, D(0), 0)]
        for item in account:  # just before the close, so that a close at the reset still belongs to the old day
            now = (item.balance.quantize(cent), item.equity.quantize(cent), item.exposure.quantize(cent), int(item.exposure > 0))
            out.append(AccountSnapshotV1(item.closed_at - tick, SnapshotKindV1.MARK, *now))
            if item.closed_at.hour == 0:
                out.append(AccountSnapshotV1(item.closed_at, SnapshotKindV1.MARK, *now))
        return AccountTimelineV1("test", "USD", tuple(out), True)

    def test_random_strategies_and_rulebooks(self) -> None:
        rng, broken, reached = random.Random(7), 0, 0
        for seed in range(40):
            bars = random_bars(24 * 6 + 1, seed, step=HOUR, volatility=0.006)
            exits = {"stop_loss_percent": str(rng.randint(1, 4)), "take_profit_percent": str(rng.randint(1, 6))}
            strategy = parse_rule_strategy_v1(document(exits=exits)).resolve({})
            book = rulebook(
                limit_comparison=rng.choice(list(LimitComparisonV1)), profit_target=ProfitTargetRuleV1(D(rng.randint(10, 60)), rng.choice([EQUITY, BALANCE])),
                daily_loss=DailyLossRuleV1(D(rng.randint(8, 40)), rng.choice(list(DailyReferenceV1)), rng.choice([EQUITY, BALANCE])),
                maximum_leverage=D("1.01"),
                maximum_drawdown=drawdown(kind := rng.choice(list(DrawdownKindV1)), str(rng.randint(15, 60)), peak=rng.choice([EQUITY, BALANCE]),
                                          on=rng.choice([EQUITY, BALANCE]), lock=kind is not DrawdownKindV1.STATIC and rng.random() < 0.5))
            account: list[AccountBarV1] = []
            run_rule_strategy_v1(bars, strategy, costs("0.0005"), capital=D(1000), stop=24 * 6 + 1, book=account)
            result = sim.simulate_prop_firm_v1(book, bars.open_at, timedelta(seconds=HOUR), lambda a, b, c, rows=account: rows[a:b],  # type: ignore[misc]
                                               markets=["X"], days=6)
            attempt = result.readings[CLOSES].attempts[0]
            timeline = self.timeline(account[:-1], D(1000))
            answer = evaluate_prop_rules_v1(book, timeline, as_of=timeline.snapshots[-1].at)
            breaches: dict[str, datetime] = {r.rule: r.breach_observed_at for r in answer.rules if r.outcome is RuleOutcomeV1.BREACH and r.breach_observed_at}
            first = min(breaches.values(), default=None)
            target = answer.progress_item("profit_target").reached_at
            with self.subTest(seed=seed):
                if first is not None and (target is None or first <= target):
                    broken += 1
                    names = {sim.DRAWDOWN: "maximum_drawdown", sim.DAILY: "daily_loss", sim.LEVERAGE: "maximum_leverage"}
                    self.assertEqual(attempt.ended_at, first + timedelta(seconds=1))
                    self.assertEqual(breaches[names[attempt.outcome]], first)
                elif target is not None:
                    reached += 1
                    self.assertEqual((attempt.outcome, attempt.ended_at), (sim.TARGET, target + timedelta(seconds=1)))
                else:
                    self.assertEqual(attempt.outcome, sim.OPEN)
        self.assertGreater(min(broken, reached), 5)


if __name__ == "__main__":
    unittest.main()
