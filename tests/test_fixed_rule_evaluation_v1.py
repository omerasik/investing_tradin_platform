"""Fixed rules under the rules of an evaluation, on generated prices."""

from __future__ import annotations

import importlib.util
import unittest
from datetime import time
from decimal import Decimal
from typing import Any

from trade_platform.prop_firm_rulebook_v1 import (
    NOT_IN_RULEBOOK,
    DailyLossRuleV1,
    DailyReferenceV1,
    DrawdownKindV1,
    DrawdownLockV1,
    DrawdownRuleV1,
    LimitComparisonV1,
    MoneyBasisV1,
    ProfitTargetRuleV1,
    PropFirmRulebookV1,
    RulebookSourceKindV1,
    RulebookSourceV1,
)
from trade_platform.rule_strategy_engine_v1 import (
    AccountBarV1,
    CostAssumptionsV1,
    RuleStrategyEngineError,
    run_rule_strategy_v1,
)

HAS_ANALYTICS = importlib.util.find_spec("numba") is not None
if HAS_ANALYTICS:
    from trade_platform.fixed_rule_evaluation_v1 import _cut, _together, evaluate_fixed_rule_v1
    from trade_platform.fixed_rule_trial_v1 import TrialMarketV1, risk_sized_rules_v1
    from trade_platform.synthetic_markets_v1 import synthetic_market_v1

D = Decimal
COSTS = CostAssumptionsV1(*map(D, ("0.05", "0", "0.02", "0", "0")))


def rulebook(**changes: Any) -> PropFirmRulebookV1:
    equity, balance = MoneyBasisV1.EQUITY, MoneyBasisV1.BALANCE
    return PropFirmRulebookV1("FICTIONAL Firm", "Test", "1", RulebookSourceV1(RulebookSourceKindV1.FICTIONAL_FIXTURE), {
        "currency": "USD", "initial_balance": D(100_000), "money_quantum": D("0.01"), "time_zone": "Europe/Prague", "daily_reset_local_time": time(0, 0),
        "limit_comparison": LimitComparisonV1.BREACH_BELOW_FLOOR, "daily_loss": DailyLossRuleV1(D(3000), DailyReferenceV1.START_OF_DAY_BALANCE, equity),
        "maximum_drawdown": DrawdownRuleV1(DrawdownKindV1.STATIC, D(10_000), balance, equity, DrawdownLockV1.NO_LOCK),
        "profit_target": ProfitTargetRuleV1(D(10_000), balance), "best_day_share_percent": D(50),
        **dict.fromkeys(("minimum_trading_days", "allowed_instruments", "maximum_leverage", "news_event_restriction", "weekend_restriction"), NOT_IN_RULEBOOK),
        **changes})


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class EvaluationTests(unittest.TestCase):
    markets: list[TrialMarketV1]

    @classmethod
    def setUpClass(cls) -> None:
        cls.markets = [TrialMarketV1(f"M{seed}", synthetic_market_v1(seed=seed, bars=3_200, step_seconds=3_600)) for seed in (1, 2, 3)]
        bars = cls.markets[0].bars
        cls.window = (bars.open_at[1_800], bars.close_at[3_199])

    def test_every_rule_risks_the_stated_part_of_the_account(self) -> None:
        for rule in risk_sized_rules_v1(3, D(1)):
            plan = rule.strategy.resolve({})
            with self.subTest(rule=rule.key):
                self.assertEqual((plan.stop_loss, plan.fraction * plan.stop_loss / 3), (D("0.08"), D("0.01")))
                self.assertTrue(plan.long_entry and plan.short_entry)

    def test_a_cut_series_gives_the_account_of_the_whole_one(self) -> None:
        bars = self.markets[0].bars
        for rule in risk_sized_rules_v1(3, D(1)):
            plan, whole, part = rule.strategy.resolve({}), list[AccountBarV1](), list[AccountBarV1]()
            run_rule_strategy_v1(bars, plan, COSTS, capital=D(1), start=2_000, stop=2_800, book=whole)
            run_rule_strategy_v1(_cut(bars, 300, 2_800), plan, COSTS, capital=D(1), start=1_700, book=part)
            with self.subTest(rule=rule.key):
                self.assertEqual(part, whole)

    def test_the_parts_add_up(self) -> None:
        rule = risk_sized_rules_v1(3, D(1))[0]
        books = []
        for market in self.markets:
            books.append(list[AccountBarV1]())
            run_rule_strategy_v1(market.bars, rule.strategy.resolve({}), COSTS, capital=D(1), start=2_000, stop=2_100, book=books[-1])
        total = _together(books)
        self.assertEqual((len(total), total[-1].equity), (100, sum(book[-1].equity for book in books)))
        with self.assertRaisesRegex(RuleStrategyEngineError, "share_their_bars"):
            _together([books[0][:-1], books[1][1:]])

    def test_rows_and_refusals(self) -> None:
        rule = risk_sized_rules_v1(3, D(1))[0]
        rows = evaluate_fixed_rule_v1(rule, self.markets, COSTS, [rulebook(), rulebook(daily_loss=NOT_IN_RULEBOOK)], window=self.window, days=20, every=4)
        self.assertEqual([row["days"] for row in rows], [20, 20])
        for row in rows:
            for reading in ("at_closes", "inside_candles"):
                self.assertEqual(sum(row[reading]["counts"].values()), row["first_days"])
        self.assertEqual(rows[1]["at_closes"]["counts"]["DAILY_LOSS"], 0)
        bars = self.markets[0].bars
        with self.assertRaisesRegex(RuleStrategyEngineError, "too_few_bars"):
            evaluate_fixed_rule_v1(rule, self.markets, COSTS, [rulebook()], window=(bars.open_at[100], bars.close_at[3_199]), days=20, every=4)


if __name__ == "__main__":
    unittest.main()
