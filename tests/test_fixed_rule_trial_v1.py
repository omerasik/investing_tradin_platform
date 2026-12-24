"""Fixed rules on several markets: silent without an edge, honest about time that was used, and closed where it must be."""

from __future__ import annotations

import dataclasses
import importlib.util
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from trade_platform.rule_strategy_engine_v1 import BarSeriesV1, CostAssumptionsV1

HAS_ANALYTICS = importlib.util.find_spec("numba") is not None
if HAS_ANALYTICS:
    from trade_platform.alpha_discovery_v1 import (
        AlphaDiscoveryError,
        DiscoveryLedgerV1,
        level_v1,
    )
    from trade_platform.alpha_hypotheses_v1 import compose_v1
    from trade_platform.fixed_rule_trial_v1 import (
        FixedRuleV1,
        TrialGatesV1,
        TrialMarketV1,
        TrialV1,
        declare_trial_v1,
        published_trend_rules_v1,
        run_trial_v1,
    )
    from trade_platform.synthetic_markets_v1 import synthetic_market_v1

NOW = datetime(2026, 12, 24, tzinfo=UTC)
COSTS = CostAssumptionsV1(*map(Decimal, ("0.02", "0", "0.02", "0", "0")))


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class TrialTests(unittest.TestCase):
    plain: list[TrialMarketV1]
    edge: list[TrialMarketV1]

    @classmethod
    def setUpClass(cls) -> None:
        cls.plain = [TrialMarketV1(f"M{seed}", synthetic_market_v1(seed=seed, bars=1_500)) for seed in (1, 2, 3)]
        cls.edge = [TrialMarketV1(f"M{seed}", synthetic_market_v1(seed=seed, bars=1_500, persistence=0.35)) for seed in (1, 2, 3)]

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def trial(self, markets: list[TrialMarketV1], **changes: Any) -> TrialV1:
        bars = markets[0].bars
        options: dict[str, Any] = {
            "synthetic": True, "costs": COSTS, "gates": TrialGatesV1(0.1, 20, Decimal(2)), "first": (bars.open_at[80], bars.close_at[999]),
            "second": (bars.open_at[1_000], bars.close_at[1_499]), "seed": 1, "draws": 1_999, **changes}
        return declare_trial_v1(options.pop("rules", published_trend_rules_v1()), markets, **options)

    def run_it(self, markets: list[TrialMarketV1], trial: TrialV1 | None = None) -> dict[str, Any]:
        return run_trial_v1(trial or self.trial(markets), markets,
                            {m.name: DiscoveryLedgerV1(self.folder / f"{m.name}.sqlite") for m in markets}, now=NOW)

    def test_without_an_edge_the_second_window_stays_closed(self) -> None:
        report = self.run_it(self.plain)
        self.assertEqual((report["candidates"], report["second"]), (0, {"opened": False}))
        self.assertEqual((report["authority"], report["promotable"], report["data"]), ("RESEARCH_ONLY", False, "SYNTHETIC"))
        self.assertEqual(len(report["results"]), 5)
        self.assertTrue(all(result["reasons"] and "second" not in result for result in report["results"]))

    def test_a_planted_edge_is_found_and_confirmed(self) -> None:
        report = self.run_it(self.edge)
        self.assertGreaterEqual(report["candidates"], 1)
        for result in report["results"]:
            if result["verdict"] == "CANDIDATE":
                self.assertLessEqual(result["p_value"], report["first"]["level"])
                self.assertLessEqual(result["second"]["p_value"], report["second"]["level"])
                self.assertAlmostEqual(result["second"]["net_return"],
                                       sum(item["net_return"] for item in result["second"]["markets"]) / 3, places=8)

    def test_a_replay_spends_nothing_and_a_new_trial_gets_a_lower_level(self) -> None:
        first = self.run_it(self.plain)
        self.assertEqual(self.run_it(self.plain), first)
        self.assertEqual(first["first"]["level"], level_v1(0.1, 1))
        self.assertEqual(self.run_it(self.plain, self.trial(self.plain, seed=2))["first"]["level"], level_v1(0.1, 2))

    def test_the_market_with_the_most_uses_decides(self) -> None:
        self.run_it(self.plain[:1], self.trial(self.plain[:1]))
        self.assertEqual(self.run_it(self.plain)["first"]["use_of_this_window"], 2)

    def test_time_that_was_searched_confirms_nothing(self) -> None:
        bars = self.plain[0].bars
        self.run_it(self.plain[2:], self.trial(self.plain[2:]))
        moved = self.trial(self.plain, first=(bars.open_at[80], bars.close_at[399]), second=(bars.open_at[900], bars.close_at[1_499]))
        with self.assertRaisesRegex(AlphaDiscoveryError, "searched_by_another"):
            self.run_it(self.plain, moved)

    def test_equal_markets_are_one_witness(self) -> None:
        one = self.run_it(self.edge[:1], self.trial(self.edge[:1]))
        copies = [dataclasses.replace(self.edge[0], name=f"copy {i}") for i in range(3)]
        three = self.run_it(copies, self.trial(copies))
        self.assertEqual([r["p_value"] for r in one["results"]], [r["p_value"] for r in three["results"]])

    def test_the_first_window_does_not_read_later_bars(self) -> None:
        cut = [TrialMarketV1(m.name, self.changed(m.bars, 1_000)) for m in self.plain]
        ours, theirs = self.run_it(self.plain)["results"], None
        self.folder = self.folder / "other"
        self.folder.mkdir()
        theirs = self.run_it(cut)["results"]
        self.assertEqual(ours, theirs)

    @staticmethod
    def changed(bars: BarSeriesV1, at: int) -> BarSeriesV1:
        def twice(values: tuple[Decimal, ...]) -> tuple[Decimal, ...]:
            return (*values[:at], *(value * 2 for value in values[at:]))
        return dataclasses.replace(bars, open=twice(bars.open), high=twice(bars.high), low=twice(bars.low), close=twice(bars.close))

    def test_refusals(self) -> None:
        bars, day = self.plain[0].bars, timedelta(days=1)
        for changes, message in (
                ({"first": (bars.open_at[10], bars.close_at[999])}, "too_few_bars_before"),
                ({"first": (bars.open_at[80] + day / 2, bars.close_at[999])}, "does_not_fit"),
                ({"second": (bars.open_at[900], bars.close_at[1_499])}, "windows_overlap"),
                ({"second": (bars.open_at[1_450], bars.close_at[1_499])}, "too_short"),
                ({"second": (bars.open_at[1_000], datetime(2026, 8, 21, tzinfo=UTC))}, "untouched_holdout"),
                ({"draws": 99, "gates": TrialGatesV1(0.05, 20, Decimal(2))}, "too_few_draws"), ({"rules": ()}, "trial_incomplete"),
                ({"costs": dataclasses.replace(COSTS, long_carry_percent_per_year=Decimal(-1))}, "holding_income")):
            with self.subTest(message), self.assertRaisesRegex(AlphaDiscoveryError, message):
                self.run_it(self.plain, self.trial(self.plain, **changes))
        with self.assertRaisesRegex(AlphaDiscoveryError, "not_the_declared"):
            self.run_it(self.edge, self.trial(self.plain))
        shifted = [self.plain[0], TrialMarketV1("late", synthetic_market_v1(seed=9, bars=1_500, step_seconds=43_200))]
        with self.assertRaisesRegex(AlphaDiscoveryError, "does_not_fit|share_their_bars"):
            self.run_it(shifted, self.trial(shifted))
        with self.assertRaisesRegex(AlphaDiscoveryError, "one_ledger"):
            run_trial_v1(self.trial(self.plain), self.plain, {}, now=NOW)
        ranged = compose_v1("trend", "always", "signal", "long")
        assert ranged is not None
        with self.assertRaisesRegex(AlphaDiscoveryError, "one_setting"):
            FixedRuleV1("x", "x", ranged.strategy)


if __name__ == "__main__":
    unittest.main()
