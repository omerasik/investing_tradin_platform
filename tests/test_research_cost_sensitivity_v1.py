"""Cost sensitivity: caller-supplied hypothetical scenarios only, three categories apart."""

from __future__ import annotations

import unittest
from typing import Any

from trade_platform.research_cost_sensitivity_v1 import build_cost_sensitivity_v1
from trade_platform.strategy_lab_policies_v1 import SlippageScenarioV1, StrategyLabPolicyError

BASE = {"numeric_tier": "DECIMAL_AUTHORITATIVE", "cost_mode": "GROSS_NON_PROMOTABLE",
        "turnover": "10", "break_even_bps_per_side": "2.5"}
BAD_KEYS = {"rank", "score", "p_value", "verdict", "winner", "fdr", "sharpe_deflated"}


def run(scenarios: list[Any], **over: Any):
    args: dict[str, Any] = {"baseline": BASE, "search": {}, "lag_micros": 2_000_000, "before_holdout": True,
                            "selection_established": True, "scenarios": scenarios, **over}
    return build_cost_sensitivity_v1(**args)


def scen(name: str, bps: str) -> SlippageScenarioV1:
    return SlippageScenarioV1(name, bps, "caller hypothetical stress, not a fee")


class CostSensitivityTests(unittest.TestCase):
    def test_empty_input_is_unavailable_with_or6_reason_and_no_defaults(self) -> None:
        out = run([])
        self.assertEqual("UNAVAILABLE", out.status)
        self.assertEqual(["MISSING_COST_ASSUMPTIONS_OR_6"], out.payload["reason_codes"])
        self.assertEqual([], out.payload["categories"]["HYPOTHETICAL_SLIPPAGE_STRESS"]["scenarios"])
        self.assertFalse(out.payload["defaults_applied"])

    def test_only_caller_scenarios_appear_and_categories_stay_separate(self) -> None:
        out = run([scen("zz_high", "4"), scen("aa_low", "1")])
        self.assertEqual("AVAILABLE", out.status)
        cats = out.payload["categories"]
        rows = cats["HYPOTHETICAL_SLIPPAGE_STRESS"]["scenarios"]
        self.assertEqual(["aa_low", "zz_high"], [r["name"] for r in rows])
        self.assertEqual(["1.5", "-1.5"], [r["remaining_gross_bps_per_side"] for r in rows])
        self.assertEqual(["ABOVE", "BELOW"], [r["relation"] for r in rows])
        self.assertTrue(all(r["scenario_type"] == "HYPOTHETICAL_STRESS_SCENARIO" and not r["approved"] for r in rows))
        self.assertEqual("UNVERIFIED", cats["VERIFIED_EXCHANGE_FEE"]["status"])
        self.assertIsNone(cats["VERIFIED_EXCHANGE_FEE"]["bps_per_side"])
        self.assertEqual("UNAVAILABLE", cats["PUBLISHED_FUNDING"]["status"])
        self.assertEqual("UNAVAILABLE", out.payload["net_profitability"])

    def test_deterministic_and_order_independent(self) -> None:
        a = run([scen("a", "1"), scen("b", "2")])
        b = run([scen("b", "2"), scen("a", "1")])
        self.assertEqual(a.content_hash, b.content_hash)

    def test_bad_baseline_and_bad_scenarios_fail_closed(self) -> None:
        self.assertEqual("UNAVAILABLE", run([scen("a", "1")], selection_established=False).status)
        self.assertEqual("UNAVAILABLE", run([scen("a", "1")], before_holdout=None).status)
        self.assertEqual("UNAVAILABLE", run([scen("a", "1")], baseline={**BASE, "cost_mode": "X"}).status)
        dup = run([scen("a", "1"), scen("a", "2")])
        self.assertIn("DUPLICATE_SCENARIO_NAME", dup.payload["reason_codes"])
        with self.assertRaises(StrategyLabPolicyError):
            scen("a", "-1")
        self.assertIn("SCENARIO_INVALID", run([{"name": "a"}]).payload["reason_codes"])

    def test_no_verdict_keys(self) -> None:
        def keys(v: Any) -> set[str]:
            if isinstance(v, dict):
                return set(v) | {k for x in v.values() for k in keys(x)}
            if isinstance(v, list):
                return {k for x in v for k in keys(x)}
            return set()
        self.assertTrue(BAD_KEYS.isdisjoint(keys(dict(run([scen("a", "1")]).payload))))


if __name__ == "__main__":
    unittest.main()
