"""The campaign declaration: identity, counting and refusals."""

from __future__ import annotations

import importlib.util
import unittest
from typing import Any

from tests.test_campaign_runner_v1 import declaration

HAS_ANALYTICS = all(importlib.util.find_spec(name) for name in ("numpy", "numba"))
if HAS_ANALYTICS:
    from trade_platform.campaign_definition_v1 import CampaignRefused, plan_v1


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class CampaignDefinitionTests(unittest.TestCase):
    def test_counts_settings_and_evaluations_apart(self) -> None:
        plan = plan_v1(declaration())
        self.assertEqual(plan.counts()["strategy_hypotheses"], 8)
        self.assertEqual(plan.settings, sum(item.settings for item in plan.strategies))
        self.assertEqual(plan.evaluations, 2 * plan.settings)
        self.assertTrue(all(item.settings <= 40 for item in plan.strategies))

    def test_identity_ignores_name_budget_and_order_and_counts_a_repeated_strategy_once(self) -> None:
        base = plan_v1(declaration())
        other = declaration(name="another name")
        other["datasets"] = other["datasets"][::-1]
        other["strategies"] = other["strategies"] * 2
        other["budget"]["workers"] = 1
        again = plan_v1(other)
        self.assertEqual(again.campaign_hash, base.campaign_hash)
        self.assertEqual(again.settings, base.settings)
        self.assertEqual(again.duplicate_strategies, 8)
        self.assertNotEqual(plan_v1(declaration(seed=8)).campaign_hash, base.campaign_hash)

    def test_ranges_protection_and_sizing_change_the_strategies(self) -> None:
        entry = {"library": {"signals": ["trend"], "conditions": ["always"], "exits": ["signal"], "directions": ["long"]},
                 "ranges": {"fast_length": {"from": "5", "to": "20", "step": "5"}, "slow_length": ["50", "100"]},
                 "protect": {"stop_loss_percent": ["2", "5"], "take_profit_percent": ["10"]},
                 "sizing": {"kind": "risk", "risk_percent": "1", "max_fraction": "1"}}
        plan = plan_v1(declaration(strategies=[entry], sample_per_strategy=None))
        self.assertEqual(plan.settings, 4 * 2 * 2 * 1)

    def test_refuses_what_it_cannot_do(self) -> None:
        cases: list[tuple[str, dict[str, Any]]] = []
        real = declaration()
        real["datasets"][0]["source"] = {"kind": "binance-vision"}
        cases.append(("source_not_supported_in_this_version", real))
        late = declaration()
        late["datasets"][0]["window"]["stop"] = "2027-01-01T00:00:00+00:00"
        cases.append(("window_reaches_into_the_untouched_holdout", late))
        early = declaration()
        early["datasets"][0]["window"]["start"] = "2010-01-10T00:00:00+00:00"
        cases.append(("window_without_warm_up", early))
        small = declaration()
        small["budget"]["max_settings"] = 10
        cases.append(("more_settings_than_the_budget", small))
        cases.append(("range_unused:nothing", declaration(strategies=[{**declaration()["strategies"][0], "ranges": {"nothing": ["1"]}}])))
        cases.append(("dataset_declared_twice", declaration(datasets=[declaration()["datasets"][0]] * 2)))
        entry = declaration()["strategies"][0]
        cases.append(("strategy_entry_unreadable", declaration(strategies=[{**entry, "sizing": "all"}])))
        cases.append(("strategy_without_admissible_setting", declaration(strategies=[
            {**entry, "ranges": {"fast_length": ["30"], "slow_length": ["20"]}}])))
        for code, changed in cases:
            with self.subTest(code), self.assertRaises(CampaignRefused) as raised:
                plan_v1(changed)
            self.assertEqual(raised.exception.code, code)


if __name__ == "__main__":
    unittest.main()
