"""Search statistics against the canonical implementations, and their size and power on data with a known truth."""

from __future__ import annotations

import importlib.util
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from math import sqrt
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from trade_platform.open_to_open_validation_v1 import (
    evaluate_canonical_cscv_pbo_v1,
    evaluate_deflated_sharpe_evidence_v1,
)

HAS_ANALYTICS = importlib.util.find_spec("numpy") is not None
if HAS_ANALYTICS:
    import numpy as np

    from trade_platform.search_statistics_v1 import (
        MaxTestV1,
        SearchStatisticsError,
        WalkForwardV1,
        block_score_v1,
        expected_maximum_sharpe_v1,
        holm_v1,
        merge_blocks_v1,
        overfit_probability_v1,
        probabilistic_sharpe_v1,
        timing_sums_v1,
    )


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class CanonicalParityTests(unittest.TestCase):
    def test_overfit_probability(self) -> None:
        for seed, edge in ((1, 0.0), (2, 0.0), (3, 0.6)):
            rng = np.random.default_rng(seed)
            returns = np.round(rng.normal(0, 0.01, (12, 8, 20)), 8)
            returns[4] += 0.01 * edge
            blocks = [[[Decimal(str(v)) for v in block] for block in trial] for trial in returns.tolist()]
            canonical = evaluate_canonical_cscv_pbo_v1(trial_blocks=blocks, trial_identities=[f"{i:064x}" for i in range(12)])
            ours = overfit_probability_v1(returns.sum(axis=2).T, (returns ** 2).sum(axis=2).T, np.full(8, 20))
            assert ours is not None and canonical.pbo is not None
            self.assertAlmostEqual(ours.probability, float(canonical.pbo), 12)
            self.assertEqual(ours.splits, 70)
            if edge:
                self.assertEqual(ours.probability, 0.0)

    def test_deflated_sharpe(self) -> None:
        rng = np.random.default_rng(5)
        returns = np.round(rng.standard_t(6, (15, 300)) * 0.01 + 0.0005, 8)
        window = {"window_start": datetime(2024, 1, 1, tzinfo=UTC), "window_end": datetime(2024, 12, 1, tzinfo=UTC)}
        trials = [SimpleNamespace(trial_id=uuid4(), daily_returns=tuple(Decimal(str(v)) for v in row), **window)
                  for row in returns.tolist()]
        canonical = evaluate_deflated_sharpe_evidence_v1(
            ledger=cast(Any, SimpleNamespace(trials=trials, content_hash="a" * 64)), selected_trial_id=trials[3].trial_id)
        sharpes = returns.mean(axis=1) / returns.std(axis=1, ddof=1)
        ceiling = expected_maximum_sharpe_v1(float(sharpes.mean()), float(sharpes.std(ddof=1)), 15)
        assert canonical.skewness is not None and canonical.kurtosis is not None and canonical.expected_maximum_sharpe is not None
        self.assertAlmostEqual(ceiling, canonical.expected_maximum_sharpe, 10)
        ours = probabilistic_sharpe_v1(float(sharpes[3]), ceiling, skewness=canonical.skewness, kurtosis=canonical.kurtosis, bars=300)
        assert ours is not None and canonical.deflated_sharpe is not None
        self.assertAlmostEqual(ours, canonical.deflated_sharpe, 10)


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class MaxTestTests(unittest.TestCase):
    def test_batches_combine_to_the_same_answer(self) -> None:
        sums = np.random.default_rng(1).normal(0, 1, (32, 500))
        whole = MaxTestV1(seed=3, draws=200)
        parts = np.maximum(MaxTestV1(seed=3, draws=200).maxima(sums[:, :77]), MaxTestV1(seed=3, draws=200).maxima(sums[:, 77:]))
        np.testing.assert_allclose(whole.maxima(sums), parts, rtol=1e-9)

    def test_false_alarms_stay_near_the_level_and_an_edge_is_found(self) -> None:
        rng = np.random.default_rng(11)
        test, alarms, found, rounds = MaxTestV1(seed=7, draws=199), 0, 0, 300
        for _ in range(rounds):
            # 40 variants that share a common part, so they are far from independent.
            sums = rng.normal(0, 1, (32, 40)) + rng.normal(0, 1, (32, 1))
            p = test.p_values(block_score_v1(sums), test.maxima(sums))
            alarms += int(p.min() <= 0.1)
            sums[:, 9] += 1.6
            p = test.p_values(block_score_v1(sums), test.maxima(sums))
            found += int(p[9] <= 0.1)
        self.assertLess(alarms / rounds, 0.1 + 3 * sqrt(0.09 / rounds))
        self.assertGreater(alarms / rounds, 0.04)
        self.assertGreater(found / rounds, 0.9)

    def test_a_variant_that_never_trades_changes_nothing(self) -> None:
        sums = np.random.default_rng(2).normal(0, 1, (32, 10))
        test = MaxTestV1(seed=1, draws=99)
        idle = np.concatenate([sums, np.zeros((32, 3))], axis=1)
        np.testing.assert_allclose(test.maxima(idle), test.maxima(sums))
        self.assertTrue(np.all(block_score_v1(idle)[-3:] == -np.inf))
        self.assertEqual(float(test.p_values(np.array([-np.inf]), test.maxima(sums))[0]), 1.0)
        self.assertGreater(float(test.p_values(np.array([1e9]), test.maxima(sums))[0]), 0.0)

    def test_the_score_is_the_normal_value_of_the_same_probability(self) -> None:
        # Two-sided 5 %, 1 % and 0.1 % points of Student's t with 31 degrees of freedom (standard tables).
        for t, normal in ((2.0395, 1.95996), (2.7440, 2.57583), (3.6335, 3.29053)):
            pattern = np.array([1.0, -1.0] * 16)  # mean 0, population deviation 1
            self.assertAlmostEqual(float(block_score_v1((pattern + t / sqrt(31))[:, None])[0]), normal, 2)

    def test_refusals(self) -> None:
        with self.assertRaises(SearchStatisticsError):
            MaxTestV1(seed=1, draws=10)
        with self.assertRaises(SearchStatisticsError):
            MaxTestV1(seed=1, draws=99).maxima(np.zeros((16, 2)))

    def test_holm(self) -> None:
        for ours, expected in zip(holm_v1([0.01, 0.04, 0.03, 0.5]), (0.04, 0.09, 0.09, 0.5), strict=True):
            self.assertAlmostEqual(ours, expected, 12)

    def test_timing_removes_the_market(self) -> None:
        market = np.array([0.01, -0.02, 0.03, 0.02])  # one bar per block, always invested: nothing is left
        self.assertAlmostEqual(float(timing_sums_v1(market[:, None], np.ones((4, 1)), float(market.mean())).sum()), 0.0, 15)


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class WalkForwardTests(unittest.TestCase):
    def test_against_a_direct_calculation_in_any_order(self) -> None:
        sums = np.random.default_rng(4).normal(0, 1, (32, 60))
        indices = np.arange(60) * 5
        one = WalkForwardV1.empty(blocks=32, folds=3)
        one.add(sums, indices)
        other = WalkForwardV1.empty(blocks=32, folds=3)
        for at in (40, 0, 20):
            part = WalkForwardV1.empty(blocks=32, folds=3)
            part.add(sums[:, at:at + 20], indices[at:at + 20])
            other.merge(part)
        np.testing.assert_array_equal(one.index, other.index)
        np.testing.assert_allclose(one.result, other.result)
        self.assertEqual((one.first, one.size), (8, 8))
        for fold in range(3):
            until = 8 + 8 * fold
            best = int(block_score_v1(sums[:until]).argmax())
            self.assertEqual(int(one.index[fold]), best * 5)
            self.assertAlmostEqual(float(one.result[fold]), float(sums[until:until + 8, best].sum()), 12)

    def test_blocks_merge(self) -> None:
        np.testing.assert_array_equal(merge_blocks_v1(np.arange(8.0), 4), [1, 5, 9, 13])


if __name__ == "__main__":
    unittest.main()


class StudentizedMaxTestTests(unittest.TestCase):
    def test_it_agrees_with_resampling_written_out(self):
        from trade_platform.search_statistics_v1 import StudentizedMaxTestV1

        rng = np.random.default_rng(4)
        sums = rng.standard_normal((16, 3)) + np.array([0.0, 0.3, -0.2])
        test = StudentizedMaxTestV1(seed=9, draws=199, blocks=16)
        weights = np.random.default_rng(9).multinomial(16, np.full(16, 1 / 16), 199)
        maxima = []
        for row in weights:
            picked = np.repeat(np.arange(16), row)  # the blocks of one draw, written out
            values = []
            for column in range(3):
                drawn, own = sums[picked, column], sums[:, column]
                error = drawn.std() / np.sqrt(15)
                values.append((drawn.mean() - own.mean()) / error)
            maxima.append(max(values))
        np.testing.assert_allclose(test.maxima(sums), maxima, rtol=1e-9)
        t = sums.mean(axis=0) / (sums.std(axis=0) / np.sqrt(15))
        np.testing.assert_allclose(test.t_values(sums), t, rtol=1e-12)
        expected = [(1 + sum(m >= value for m in maxima)) / 200 for value in t]
        np.testing.assert_allclose(test.adjusted_p_values(sums), expected)

    def test_a_candidate_that_never_varies_never_passes_and_a_family_counts_all(self):
        from trade_platform.search_statistics_v1 import SearchStatisticsError, StudentizedMaxTestV1

        test = StudentizedMaxTestV1(seed=1, draws=99, blocks=8)
        sums = np.column_stack([np.zeros(8), np.linspace(-1, 2, 8)])
        p = test.adjusted_p_values(sums)
        self.assertEqual(p[0], 1.0)
        alone = test.adjusted_p_values(sums[:, 1:])
        self.assertEqual(p[1], alone[0])  # a still candidate adds nothing to the draws
        bigger = test.adjusted_p_values(np.column_stack([sums, np.random.default_rng(2).standard_normal((8, 20))]))
        self.assertGreaterEqual(bigger[1], p[1])  # more candidates can only make passing harder
        with self.assertRaises(SearchStatisticsError):
            test.adjusted_p_values(np.zeros((9, 2)))


class TwoWindowMaxTestTests(unittest.TestCase):
    """A-11: the market's mean from an earlier time, with its own error."""

    @staticmethod
    def world(rng, bars=2048, earlier_bars=2048, markets=2, candidates=2, mean=0.0, edge=0.0, jumps=0.0):
        def moves(n):
            out = rng.standard_normal((markets, n))
            if jumps:  # rare large falls, the mean held at zero
                hit = rng.random((markets, n)) < jumps
                out = out + np.where(hit, -10.0, 10.0 * jumps / (1 - jumps))
            return out + mean
        later, earlier = moves(bars), moves(earlier_bars)
        exposure = np.ones((markets, bars, candidates))
        exposure[:, :, 1] = 0.3  # a candidate in the market a third of the time
        gains = exposure * later[:, :, None] + edge
        blocks = 32
        cut = lambda x: np.stack([part.sum(axis=1) for part in np.array_split(x, blocks, axis=1)], axis=1)
        returns = cut(gains).mean(axis=0)
        return returns, cut(exposure), cut(earlier), earlier_bars

    def test_it_holds_its_level_where_a_fixed_earlier_mean_does_not(self):
        from trade_platform.search_statistics_v1 import StudentizedMaxTestV1, TwoWindowMaxTestV1

        rng = np.random.default_rng(11)
        test, fixed = TwoWindowMaxTestV1(seed=3, draws=199, blocks=32, earlier_blocks=32), StudentizedMaxTestV1(seed=3, draws=199, blocks=32)
        ours = naive = 0
        for _ in range(300):
            returns, exposure, earlier, bars = self.world(rng, jumps=0.003)
            ours += test.adjusted_p_values(returns, exposure, earlier, bars).min() <= 0.05
            weight = exposure.mean(axis=1) / exposure.shape[0]
            given = (earlier.sum(axis=1) / bars) @ weight  # the earlier mean taken as a fixed number
            naive += fixed.adjusted_p_values(returns - given[None, :] * exposure.mean(axis=0)).min() <= 0.05
        self.assertLessEqual(ours / 300, 0.08)
        self.assertGreater(naive, ours * 2)  # the error of the earlier mean is what the fixed number leaves out

    def test_a_real_edge_passes_and_a_still_candidate_never_does(self):
        from trade_platform.search_statistics_v1 import SearchStatisticsError, TwoWindowMaxTestV1

        test = TwoWindowMaxTestV1(seed=5, draws=199, blocks=32, earlier_blocks=32)
        returns, exposure, earlier, bars = self.world(np.random.default_rng(2), edge=0.25)
        self.assertLess(test.adjusted_p_values(returns, exposure, earlier, bars).min(), 0.01)
        returns[:, 1], exposure[:, :, 1] = 0.0, 0.0
        self.assertEqual(test.adjusted_p_values(returns, exposure, earlier, bars)[1], 1.0)
        with self.assertRaises(SearchStatisticsError):
            test.adjusted_p_values(returns[:8], exposure, earlier, bars)
        with self.assertRaises(SearchStatisticsError):
            test.adjusted_p_values(returns, exposure, earlier, 10)
