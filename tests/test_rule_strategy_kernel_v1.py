"""The fast kernel must decide exactly what the exact engine decides, for every feature, exit and cost."""

from __future__ import annotations

import importlib.util
import random
import unittest
from datetime import timedelta
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import (
    DAY,
    bar,
    costs,
    document,
    flat_bars,
    funded,
    random_bars,
    random_marks,
)
from trade_platform.rule_strategy_engine_v1 import (
    BarSeriesV1,
    CostAssumptionsV1,
    MarginTermsV1,
    RuleStrategyEngineError,
    bar_returns_v1,
    continuous_bars_v1,
    feature_line_v1,
    measures_v1,
    run_rule_strategy_v1,
)
from trade_platform.rule_strategy_v1 import FEATURES_V1, parse_rule_strategy_v1

HAS_ANALYTICS = importlib.util.find_spec("numba") is not None and importlib.util.find_spec("numpy") is not None
if HAS_ANALYTICS:
    import numpy as np

    from trade_platform.rule_strategy_kernel_v1 import (
        KernelResultV1,
        RuleKernelV1,
        admissible_indices_v1,
    )

COSTS = CostAssumptionsV1(*map(Decimal, ("0.05", "0.01", "0.02", "10", "-3")))
SAME = ("net_return", "max_drawdown", "sharpe", "trades", "trading_cost", "carry", "turnover")


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class KernelParityTests(unittest.TestCase):
    def compare(self, bars: BarSeriesV1, variants: list[Any], result: KernelResultV1, cost: CostAssumptionsV1, start: int,
                stop: int, funding: Any = None, margin: MarginTermsV1 | None = None) -> int:
        lines: dict[Any, Any] = {}
        trades = 0
        for at, variant in enumerate(variants):
            run = run_rule_strategy_v1(bars, variant, cost, capital=Decimal(1), start=start, stop=stop, lines=lines,
                                       funding=funding, margin=margin)
            self.assertEqual(bool(result.liquidated[at]), run.liquidated)
            if run.lowest_margin_ratio is None:
                self.assertEqual(float(result.lowest_margin_ratio[at]), float("inf"))
            else:
                self.assertAlmostEqual(float(result.lowest_margin_ratio[at]), float(run.lowest_margin_ratio), delta=1e-9)
            exact = measures_v1(run)
            trades += len(run.trades)
            for name in SAME:
                expected, value = exact[name], float(getattr(result, name)[at])
                if expected is None:
                    self.assertTrue(np.isnan(value), name)
                elif not run.ruined or name in ("net_return", "trades"):
                    # The exact engine rounds the account to 12 places, which a very large ratio shows.
                    self.assertAlmostEqual(value, float(expected), delta=5e-10 * max(1.0, abs(float(expected))), msg=f"{name} of {variant}")
            self.assertEqual(bool(result.ruined[at]), run.ruined)
            self.assertEqual(int(result.wins[at]), sum(1 for t in run.trades if t.net > 0))
            self.assertEqual(int(result.bars_in_market[at]), sum(1 for h in run.held if h))
            if run.trades and not run.ruined and at < 10:
                returns = np.array([float(v) for v in bar_returns_v1(run)])
                owner = (np.arange(returns.size) * result.block_bars.size) // returns.size
                np.testing.assert_allclose(result.block_sums[:, at], np.bincount(owner, returns), atol=1e-11)
                np.testing.assert_allclose(result.block_squares[:, at], np.bincount(owner, returns ** 2), atol=1e-11)
                held = np.array(run.held, dtype=float) * float(variant.fraction)
                np.testing.assert_allclose(result.block_exposure[:, at], np.bincount(owner, held), atol=1e-11)
                centred = returns - returns.mean()
                np.testing.assert_allclose(result.skewness[at], np.mean(centred ** 3) / returns.std() ** 3, rtol=1e-7)
                np.testing.assert_allclose(result.kurtosis[at], np.mean(centred ** 4) / returns.std() ** 4, rtol=1e-7)
        return trades

    def test_features(self) -> None:
        for bars in (funded(random_bars(400, 3, gaps=(120, 210))), funded(random_bars(300, 4, step=3_600, decimals=0))):
            kernel = RuleKernelV1(bars)
            for kind, item in FEATURES_V1.items():
                for lengths in ((7, 20), (12, 60)):
                    key = (kind, lengths[:len(item.lengths)])
                    exact = np.array([np.nan if v is None else float(v) for v in feature_line_v1(bars, key)])
                    np.testing.assert_allclose(kernel.feature(key), exact, rtol=1e-10, atol=1e-10, err_msg=kind)

    def test_bars_without_funding_have_none_to_read(self) -> None:
        with self.assertRaisesRegex(RuleStrategyEngineError, "bars_carry_no_funding"):
            RuleKernelV1(random_bars(40, 3)).feature(("funding_percent_per_year", (5,)))

    def test_a_parameter_space_with_every_exit(self) -> None:
        def values(kind: str, *items: str) -> dict[str, Any]:
            return {"type": kind, "values": list(items)}

        strategy = parse_rule_strategy_v1(document(
            features={"f": {"kind": "sma", "length": "$fast"}, "s": {"kind": "sma", "length": "$slow"},
                      "z": {"kind": "zscore", "length": "10"}},
            long_entry={"all": [{"left": "f", "op": "crosses_above", "right": "s"}, {"not": {"left": "z", "op": ">", "right": "2"}}]},
            long_exit={"left": "f", "op": "<", "right": "s"},
            short_entry={"left": "f", "op": "crosses_below", "right": "s"}, short_exit={"left": "f", "op": ">", "right": "s"},
            exits={"stop_loss_percent": "$stop", "take_profit_percent": "6", "trailing_stop_percent": "$trail", "max_holding_bars": "$hold"},
            cooldown_bars="$cool",
            sizing={"kind": "risk", "risk_percent": "1", "max_fraction": "0.5"},
            parameters={"fast": values("integer", "2", "5"), "slow": values("integer", "4", "20"), "stop": values("decimal", "1.5", "3"),
                        "trail": values("decimal", "2", "5"), "hold": values("integer", "3", "12"), "cool": values("integer", "0", "2")},
            constraints=[["fast", "<", "slow"]]))
        bars = random_bars(500, 3, gaps=(200, 333))
        kernel = RuleKernelV1(bars)
        indices = admissible_indices_v1(strategy, np.arange(strategy.cardinality))
        variants = [strategy.resolve(strategy.point_at(int(i))) for i in indices]
        self.assertEqual(len(variants), sum(strategy.admissible(strategy.point_at(i)) for i in range(strategy.cardinality)))
        for batch in (7, 8_192):  # the cut into batches changes nothing
            result = kernel.evaluate_points(strategy, indices, COSTS, start=50, stop=490, blocks=8, batch=batch)
            self.assertGreater(self.compare(bars, variants, result, COSTS, 50, 490), 500)
        again = kernel.evaluate_variants(variants, COSTS, start=50, stop=490, blocks=8)
        np.testing.assert_allclose(again.net_return, result.net_return, atol=1e-13)

    def test_random_strategies(self) -> None:
        rng = random.Random(17)
        kinds = [kind for kind, item in FEATURES_V1.items() if len(item.lengths) == 1]

        def comparison() -> dict[str, Any]:
            op = rng.choice((">", ">=", "<", "<=", "crosses_above", "crosses_below"))
            left = rng.choice(("a", "b", "close"))
            right: Any = rng.choice(("a", "b", "open", {"of": "close", "times": "1.01"}, "0", "50"))
            return {"left": left, "op": op, "right": right}

        def rule(depth: int = 0) -> dict[str, Any]:
            pick = rng.random()
            if depth == 2 or pick < 0.4:
                return comparison()
            if pick < 0.55:
                return {"not": rule(depth + 1)}
            return {rng.choice(("all", "any")): [rule(depth + 1), rule(depth + 1)]}

        def chance(value: str) -> str | None:
            return value if rng.random() < 0.5 else None

        bars = funded(random_bars(260, 8, gaps=(90,), decimals=0))  # whole prices, so that ties are frequent
        kernel, variants = RuleKernelV1(bars), []
        while len(variants) < 60:
            parts = [rule() for _ in range(4)]
            text = repr(parts)
            names = [name for name in ("a", "b") if f"'{name}'" in text]
            variants.append(parse_rule_strategy_v1(document(
                features={name: {"kind": rng.choice(kinds), "length": str(rng.randint(4, 25))} for name in names},
                long_entry=parts[0], long_exit=parts[1], short_entry=parts[2], short_exit=parts[3],
                exits={"stop_loss_percent": chance("2"), "take_profit_percent": chance("3"), "trailing_stop_percent": chance("4"),
                       "max_holding_bars": chance("6")}, cooldown_bars=str(rng.randint(0, 2)))).resolve({}))
        result = kernel.evaluate_variants(variants, COSTS, start=30, stop=260, blocks=5)
        self.assertGreater(self.compare(bars, variants, result, COSTS, 30, 260), 1_000)

    def test_ruin(self) -> None:
        bars = flat_bars(["100", "100", "150", "260", "100", "100"])
        variant = parse_rule_strategy_v1(document(
            long_entry=None, long_exit=None, short_entry={"left": "close", "op": ">", "right": "0"},
            exits={"max_holding_bars": "4"})).resolve({})
        result = RuleKernelV1(bars).evaluate_variants([variant], costs(), start=0, stop=6, blocks=2)
        self.compare(bars, [variant], result, costs(), 0, 6)
        self.assertTrue(result.ruined[0])

    def test_ruin_within_a_bar(self) -> None:
        bars = continuous_bars_v1([bar(0, "100", "100", "100", "100"), bar(1, "100", "210", "100", "101"), bar(2, "101", "101", "101", "101")],
                                  step_seconds=DAY)
        variants = [parse_rule_strategy_v1(document(
            long_entry=None, long_exit=None, short_entry={"left": "close", "op": ">", "right": "0"}, exits={"max_holding_bars": "9", **more},
        )).resolve({}) for more in ({}, {"stop_loss_percent": "5"}, {"take_profit_percent": "0.5"})]
        result = RuleKernelV1(bars).evaluate_variants(variants, costs(), start=0, stop=3, blocks=2)
        self.compare(bars, variants, result, costs(), 0, 3)
        self.assertEqual(result.ruined.tolist(), [True, False, True])

    def test_liquidation_at_the_mark_price(self) -> None:
        # A-7: published marks that stray from the traded prices, with wicks of their own, funding and a maintenance rate.
        rng = random.Random(11)
        checked = liquidated = 0
        for seed in range(6):
            bars = funded(random_marks(random_bars(260, 40 + seed, volatility=0.06, gaps=(120,)), seed, spread=0.01, spikes=0.05), seed)
            assert bars.paid is not None
            from trade_platform.funding_series_v1 import funding_series_v1
            span = int((bars.close_at[-1] - bars.open_at[0]).total_seconds()) // 28_800 + 1
            payments = funding_series_v1([(bars.open_at[0] + timedelta(hours=8 * i), Decimal(rng.randint(-300, 400)).scaleb(-5),
                                           Decimal(100), 8 * 3_600) for i in range(span)])
            variants = []
            for side in ("long", "short", "both"):
                for stop in (None, "4", "25"):
                    ins = {"left": "close", "op": ">" if rng.random() < 0.5 else "<", "right": "m"}
                    variants.append(parse_rule_strategy_v1(document(
                        features={"m": {"kind": "sma", "length": str(rng.randint(3, 15))}},
                        long_entry=ins if side != "short" else None, long_exit={"left": "close", "op": "<", "right": "0"} if side != "short" else None,
                        short_entry=ins if side != "long" else None, short_exit={"left": "close", "op": "<", "right": "0"} if side != "long" else None,
                        exits={"stop_loss_percent": stop, "max_holding_bars": str(rng.randint(5, 40))},
                        sizing={"kind": "fraction", "fraction": rng.choice(["1", "0.6"])})).resolve({}))
            for rate in (None, "0.004", "0.3"):
                margin = None if rate is None else MarginTermsV1(Decimal(rate), "test")
                result = RuleKernelV1(bars).evaluate_variants(variants, costs("0.05"), start=20, stop=bars.size, blocks=4,
                                                              funding=payments, margin=margin)
                checked += self.compare(bars, variants, result, costs("0.05"), 20, bars.size, payments, margin)
                liquidated += int(result.liquidated.sum())
        self.assertGreater(checked, 500)
        self.assertGreater(liquidated, 5)  # the test reaches liquidations

    def test_exact_ties_at_a_high_price_with_small_steps(self) -> None:
        # Two closes are always one deviation apart, and few small steps give round path efficiencies.
        for start_price, decimals, volatility in ((110_000.0, 1, 3e-6), (150.0, 4, 2e-6), (0.00001234, 11, 1e-5)):
            bars = random_bars(400, 5, start_price=start_price, decimals=decimals, volatility=volatility)
            variants = [parse_rule_strategy_v1(document(
                features={"f": {"kind": kind, "length": length}}, long_entry={"left": "f", "op": op, "right": right},
                long_exit={"left": "f", "op": "<", "right": right})).resolve({})
                for kind, length, right in (("zscore", "2", "1"), ("efficiency_percent", "10", "20"), ("channel_percent", "5", "50"),
                                            ("rsi", "3", "50"), ("return_percent", "4", "0")) for op in (">", ">=")]
            result = RuleKernelV1(bars).evaluate_variants(variants, COSTS, start=30, stop=400, blocks=4)
            self.assertGreater(self.compare(bars, variants, result, COSTS, 30, 400), 200)

    def test_refusals(self) -> None:
        kernel = RuleKernelV1(random_bars(50, 1))
        strategy = parse_rule_strategy_v1(document())
        for start, stop, blocks in ((0, 51, 2), (10, 10, 1), (0, 5, 6)):
            with self.assertRaises(RuleStrategyEngineError):
                kernel.evaluate_points(strategy, np.array([0]), costs(), start=start, stop=stop, blocks=blocks)
        with self.assertRaises(RuleStrategyEngineError):
            kernel.evaluate_points(strategy, np.array([1]), costs(), start=0, stop=50, blocks=2)

    def test_the_window_does_not_see_later_bars(self) -> None:
        bars = random_bars(200, 6)
        short = random_bars(150, 6)
        self.assertEqual(short.close, bars.close[:150])
        strategy = parse_rule_strategy_v1(document(
            features={"m": {"kind": "ema", "length": "9"}}, long_entry={"left": "close", "op": ">", "right": "m"},
            long_exit={"left": "close", "op": "<", "right": "m"}))
        a, b = (RuleKernelV1(item).evaluate_points(strategy, np.array([0]), COSTS, start=20, stop=150, blocks=4) for item in (bars, short))
        self.assertEqual(float(a.net_return[0]), float(b.net_return[0]))


if __name__ == "__main__":
    unittest.main()
