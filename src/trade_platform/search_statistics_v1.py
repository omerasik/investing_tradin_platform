"""Statistics for the best of very many strategy variants, from block sums instead of stored returns.

``RESEARCH_ONLY``. The best of a million variants always looks good. These tests ask whether it looks better than the best
of a million variants *without* an edge would. They read what ``rule_strategy_kernel_v1`` returns: per variant the sum of
returns in ``K`` equal blocks of the window. That makes them exact for any number of variants, in bounded memory.

The search-wide test
--------------------
:class:`MaxTestV1` resamples whole blocks of time, the same ones for every variant, and records the largest score of
*all* variants per draw. Variants that resemble each other therefore count as little as they should, which a correction by
the number of variants alone cannot do. The p-value of a variant is the share of draws whose largest value reaches its own:
the chance of finding at least one such result anywhere in the search if nothing had an edge (family-wise error).

* It works in a stream. The maxima of two batches combine by taking the larger one, so a search can be split over
  processes, stopped and resumed, and gives the same numbers.
* With 32 blocks a t value has fatter tails than the normal distribution, and the maximum over many variants lives in the
  tails. Comparing it with resampled maxima as it stands, which is common, called a search on markets without an edge a
  success in 20 % of cases at a nominal 5 %. Dividing every draw by its own error estimate keeps the level, but a few
  variants that rarely trade then drown every real edge. So a t value is first turned into the normal value of the same
  probability (:func:`block_score_v1`). Measured on 200 invented markets without costs, 54 hypotheses with up to 80
  variants each: 4.5 % at 5 %, 10.5 % at 10 %, 26 % at 20 %.
* A variant with few trades has a meaningless error estimate. The caller must exclude such variants beforehand, by their
  number of trades and never by their result.

The test of a few fixed candidates
----------------------------------
:class:`MaxTestV1` is not studentized, which lets rules with many small gains and rare large losses pass too often: with 32
blocks, 7 to 14 % instead of 5 % on such invented returns. For a few candidates fixed beforehand,
:class:`StudentizedMaxTestV1` divides every draw by its own error estimate (bootstrap-t, Hall 1992), which corrects the
skewness of the t value to the first order, and is used with more and shorter blocks; under a null whose returns cannot be
foreseen (martingale differences) the block sums are uncorrelated however long a position is held. With 128 blocks it held
5.0 to 5.3 % on the same returns in development. It is meant for families of a few dozen candidates at most: in a family of
very many, the few that rarely trade dominate every draw.

Return above the market
-----------------------
In a rising market every rule that is mostly invested earns money. :func:`timing_sums_v1` takes away what the same
position would have earned from the market's average move, so that only the choice of *when* to be invested remains.

The probabilistic and deflated Sharpe ratio (Bailey and López de Prado) and the probability of backtest overfitting by
combinatorial cross-validation (Bailey et al.) follow ``open_to_open_validation_v1`` and are tested against it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from math import e, isfinite, sqrt
from statistics import NormalDist
from typing import Any, Final

import numpy as np

STATISTICS_VERSION_V1: Final = "search-statistics-v1"
TEST_BLOCKS_V1: Final = 32
_EULER_MASCHERONI: Final = 0.577215664901532860606512090082
_STILL: Final = 1e-24

Array = np.ndarray


class SearchStatisticsError(ValueError):
    """The input cannot support the statistic."""


def timing_sums_v1(block_sums: Array, block_exposure: Array, market_mean: float) -> Array:
    """Block sums without what the position earned from the market's average return per bar."""
    return block_sums - market_mean * block_exposure


def block_score_v1(sums: Array) -> Array:
    """How far the mean over the blocks (axis 0) is above zero, as a normal value; ``-inf`` for a variant that never varies.

    The t value with ``K - 1`` degrees of freedom is converted by Wallace's formula (1959), whose error is below 0.02 here.
    """
    freedom = sums.shape[0] - 1
    mean = sums.mean(axis=0)
    variance = np.maximum((sums * sums).mean(axis=0) - mean * mean, 0.0)
    still = variance <= _STILL
    t = sqrt(freedom) * mean / np.sqrt(np.where(still, 1.0, variance))
    score = np.sign(t) * (8 * freedom + 1) / (8 * freedom + 3) * np.sqrt(freedom * np.log1p(t * t / freedom))
    return np.where(still, -np.inf, score)


class MaxTestV1:
    """Block bootstrap of the largest score over all variants. Equal seeds draw equal blocks in every process."""

    def __init__(self, *, seed: int, draws: int, blocks: int = TEST_BLOCKS_V1) -> None:
        if draws < 99 or blocks < 8:
            raise SearchStatisticsError("too_few_draws_or_blocks")
        self.draws, self.blocks = draws, blocks
        self._weights = np.random.default_rng(seed).multinomial(blocks, np.full(blocks, 1.0 / blocks), draws).astype(float)

    def maxima(self, sums: Array) -> Array:
        """Largest score per draw over these variants. Combine batches with ``np.maximum``."""
        if sums.shape[0] != self.blocks:
            raise SearchStatisticsError("block_count_mismatch")
        out: Array = np.full(self.draws, -np.inf)
        varies = block_score_v1(sums) > -np.inf
        y = sums[:, varies]
        if y.shape[1] == 0:
            return out
        y = y - y.mean(axis=0)  # the world without an edge
        scale = np.sqrt(self.blocks * (y * y).mean(axis=0))
        return np.asarray((self._weights @ (y / scale)).max(axis=1))

    def p_values(self, scores: Array, maxima: Array) -> Array:
        """Share of draws that reach a score; never zero, because the draws are finite."""
        ordered = np.sort(maxima)
        reached = self.draws - np.searchsorted(ordered, np.asarray(scores), side="left")
        return np.asarray((1.0 + reached) / (1.0 + self.draws))


class StudentizedMaxTestV1:
    """Bootstrap-t of the largest t value over a family of fixed candidates. Equal seeds draw equal blocks."""

    def __init__(self, *, seed: int, draws: int, blocks: int) -> None:
        if draws < 99 or blocks < 8:
            raise SearchStatisticsError("too_few_draws_or_blocks")
        self.draws, self.blocks = draws, blocks
        self._weights = np.random.default_rng(seed).multinomial(blocks, np.full(blocks, 1.0 / blocks), draws).astype(float)

    def t_values(self, sums: Array) -> Array:
        """Mean over its standard error, per candidate (column); ``-inf`` for one that never varies."""
        mean, error = self._moments(sums)
        still = error <= np.sqrt(_STILL)
        return np.where(still, -np.inf, mean / np.where(still, 1.0, error))

    def _moments(self, sums: Array) -> tuple[Array, Array]:
        if sums.ndim != 2 or sums.shape[0] != self.blocks:
            raise SearchStatisticsError("block_count_mismatch")
        mean = sums.mean(axis=0)
        variance = np.maximum((sums * sums).mean(axis=0) - mean * mean, 0.0)
        return mean, np.sqrt(variance / (self.blocks - 1))

    def maxima(self, sums: Array) -> Array:
        """Largest t value per draw of the world without an edge: every candidate centred on its own mean."""
        mean, error = self._moments(sums)
        varies = error > np.sqrt(_STILL)
        out: Array = np.full(self.draws, -np.inf)
        if not varies.any():
            return out
        y, mean, error = sums[:, varies], mean[varies], error[varies]
        drawn = (self._weights @ y) / self.blocks
        drawn_variance = np.maximum((self._weights @ (y * y)) / self.blocks - drawn * drawn, 0.0)
        drawn_error = np.sqrt(drawn_variance / (self.blocks - 1))
        # A draw whose blocks are all alike has no error: it counts as reaching everything, which can only make passing harder.
        t = np.where(drawn_error > 0, (drawn - mean) / np.where(drawn_error > 0, drawn_error, 1.0), np.inf)
        return np.asarray(t.max(axis=1))

    def adjusted_p_values(self, sums: Array) -> Array:
        """Single-step adjusted p-value of each candidate: the share of draws whose largest t value reaches its own.

        Keeps the family-wise error (the chance that any candidate passes when none has an edge) for any dependence between them.
        """
        ordered, observed = np.sort(self.maxima(sums)), self.t_values(sums)
        reached = self.draws - np.searchsorted(ordered, observed, side="left")
        return np.where(np.isfinite(observed), (1.0 + reached) / (1.0 + self.draws), 1.0)


class TwoWindowMaxTestV1:
    """Bootstrap-t of the largest t value of fixed candidates, judged on one time against the market's mean of an earlier time.

    The statistic of a candidate is its mean block sum on the later time (``returns``) less what its exposure there would have
    earned at the market's mean of the earlier time: ``mean(y) - k * mean(z)`` with ``z`` the earlier blocks of the market's moves
    weighted by the candidate's mean exposure in each market, and ``k`` the blocks of the earlier time over its bars. Both times are
    drawn again, independently and each in its own blocks, and every draw is divided by its own error estimate, which holds
    both parts. Nothing of the later time sets the market's mean, so no type of rule is tilted by it; and the error of that mean
    counts, so a rule that is mostly in the market cannot pass on a chance difference between the two means alone (A-11).
    """

    def __init__(self, *, seed: int, draws: int, blocks: int, earlier_blocks: int) -> None:
        if draws < 99 or blocks < 8 or earlier_blocks < 8:
            raise SearchStatisticsError("too_few_draws_or_blocks")
        rng = np.random.default_rng(seed)
        self.draws, self.blocks, self.earlier_blocks = draws, blocks, earlier_blocks
        self._later = rng.multinomial(blocks, np.full(blocks, 1.0 / blocks), draws).astype(float)
        self._earlier = rng.multinomial(earlier_blocks, np.full(earlier_blocks, 1.0 / earlier_blocks), draws).astype(float)

    def _inputs(self, returns: Array, exposure: Array, earlier: Array, earlier_bars: int) -> tuple[Array, Array, float]:
        """``returns`` (blocks, candidates): block sums averaged over the markets; ``exposure`` (markets, blocks, candidates): block
        sums of the exposure; ``earlier`` (markets, earlier blocks): block sums of the market's moves on the earlier time."""
        if returns.ndim != 2 or returns.shape[0] != self.blocks or exposure.shape[1:] != returns.shape or earlier.shape != (exposure.shape[0], self.earlier_blocks):
            raise SearchStatisticsError("block_count_mismatch")
        if earlier_bars < self.earlier_blocks:
            raise SearchStatisticsError("too_few_bars")
        weight = exposure.mean(axis=1) / exposure.shape[0]  # (markets, candidates)
        return returns, np.einsum("mb,mc->bc", earlier, weight), self.earlier_blocks / earlier_bars

    @staticmethod
    def _spread(x: Array, n: int) -> Array:
        mean = x.mean(axis=0)
        return np.maximum((x * x).mean(axis=0) - mean * mean, 0.0) / (n - 1)

    def t_values(self, returns: Array, exposure: Array, earlier: Array, earlier_bars: int) -> Array:
        y, z, k = self._inputs(returns, exposure, earlier, earlier_bars)
        error = np.sqrt(self._spread(y, self.blocks) + k * k * self._spread(z, self.earlier_blocks))
        still = error <= np.sqrt(_STILL)
        return np.where(still, -np.inf, (y.mean(axis=0) - k * z.mean(axis=0)) / np.where(still, 1.0, error))

    def maxima(self, returns: Array, exposure: Array, earlier: Array, earlier_bars: int) -> Array:
        """Largest t value per draw of the world without an edge: every candidate centred on its own statistic."""
        y, z, k = self._inputs(returns, exposure, earlier, earlier_bars)
        centre = y.mean(axis=0) - k * z.mean(axis=0)
        error = np.sqrt(self._spread(y, self.blocks) + k * k * self._spread(z, self.earlier_blocks))
        varies = error > np.sqrt(_STILL)
        out: Array = np.full(self.draws, -np.inf)
        if not varies.any():
            return out
        y, z, centre = y[:, varies], z[:, varies], centre[varies]
        drawn_y, drawn_z = (self._later @ y) / self.blocks, (self._earlier @ z) / self.earlier_blocks
        spread_y = np.maximum((self._later @ (y * y)) / self.blocks - drawn_y * drawn_y, 0.0) / (self.blocks - 1)
        spread_z = np.maximum((self._earlier @ (z * z)) / self.earlier_blocks - drawn_z * drawn_z, 0.0) / (self.earlier_blocks - 1)
        drawn_error = np.sqrt(spread_y + k * k * spread_z)
        # A draw without error counts as reaching everything, which can only make passing harder.
        t = np.where(drawn_error > 0, (drawn_y - k * drawn_z - centre) / np.where(drawn_error > 0, drawn_error, 1.0), np.inf)
        return np.asarray(t.max(axis=1))

    def adjusted_p_values(self, returns: Array, exposure: Array, earlier: Array, earlier_bars: int) -> Array:
        """Single-step adjusted p-value of each candidate; keeps the family-wise error for any dependence between them."""
        ordered = np.sort(self.maxima(returns, exposure, earlier, earlier_bars))
        observed = self.t_values(returns, exposure, earlier, earlier_bars)
        reached = self.draws - np.searchsorted(ordered, observed, side="left")
        return np.where(np.isfinite(observed), (1.0 + reached) / (1.0 + self.draws), 1.0)


def holm_v1(p_values: Sequence[float]) -> list[float]:
    """Adjusted p-values that keep the family-wise error for any dependence."""
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    out, highest = [0.0] * len(p_values), 0.0
    for rank, index in enumerate(order):
        highest = max(highest, min(1.0, (len(p_values) - rank) * p_values[index]))
        out[index] = highest
    return out


# ---------------------------------------------------------------------------
# Sharpe ratio per bar (population deviation in, as the kernel returns it)
# ---------------------------------------------------------------------------


def expected_maximum_sharpe_v1(mean: float, deviation: float, trials: int) -> float:
    """Largest Sharpe ratio to expect from ``trials`` independent trials without skill."""
    if trials < 2:
        raise SearchStatisticsError("a_maximum_needs_two_trials")
    normal = NormalDist()
    return mean + deviation * ((1 - _EULER_MASCHERONI) * normal.inv_cdf(1 - 1 / trials)
                               + _EULER_MASCHERONI * normal.inv_cdf(1 - 1 / (trials * e)))


def probabilistic_sharpe_v1(sharpe: float, benchmark: float, *, skewness: float, kurtosis: float, bars: int) -> float | None:
    """Probability that the true Sharpe ratio per bar is above ``benchmark``. Kurtosis of a normal distribution: 3."""
    radicand = 1 - skewness * sharpe + (kurtosis - 1) / 4 * sharpe * sharpe
    if bars < 2 or not isfinite(radicand) or radicand <= 0:
        return None
    return NormalDist().cdf((sharpe - benchmark) * sqrt(bars - 1) / sqrt(radicand))


# ---------------------------------------------------------------------------
# Probability of backtest overfitting
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OverfitV1:
    """``probability``: how often the best variant of one half of the time was at or below the median in the other half."""

    probability: float
    splits: int
    variants: int
    median_other_half: float  # median over the splits of the winner's Sharpe ratio per bar in the other half


def merge_blocks_v1(values: Array, groups: int) -> Array:
    """Neighbouring blocks joined into ``groups`` larger ones."""
    if values.shape[0] % groups:
        raise SearchStatisticsError("blocks_do_not_divide")
    return values.reshape(groups, values.shape[0] // groups, *values.shape[1:]).sum(axis=1)


def overfit_probability_v1(block_sums: Array, block_squares: Array, block_bars: Array) -> OverfitV1 | None:
    """Combinatorial cross-validation over every even split of the blocks. ``None`` if fewer than two variants vary.

    The variants must be all of a search, or a sample drawn without looking at results. A variant that does not vary in
    one half has no Sharpe ratio there; it counts as zero, which is what holding nothing earns.
    """
    blocks, variants = block_sums.shape
    if blocks % 2 or blocks < 4 or variants < 2:
        return None
    if int((block_score_v1(block_sums) > -np.inf).sum()) < 2:
        return None
    total, squares, bars = block_sums.sum(axis=0), block_squares.sum(axis=0), float(block_bars.sum())
    chosen: Array = np.zeros((len(list(combinations(range(blocks), blocks // 2))), blocks))
    for row, picked in enumerate(combinations(range(blocks), blocks // 2)):
        chosen[row, list(picked)] = 1.0

    def ratio(part: Array, part_squares: Array, count: Array) -> Array:
        mean = part / count
        variance = part_squares / count - mean * mean
        moving = variance > _STILL
        return np.where(moving, mean / np.sqrt(np.where(moving, variance, 1.0)), 0.0)

    low = 0
    other: list[float] = []
    step = max(1, 4_000_000 // variants)
    for at in range(0, chosen.shape[0], step):
        pick = chosen[at:at + step]
        inside, inside_squares, count = pick @ block_sums, pick @ block_squares, (pick @ block_bars)[:, None]
        first = ratio(inside, inside_squares, count)
        second = ratio(total - inside, squares - inside_squares, bars - count)
        winner = second[np.arange(pick.shape[0]), first.argmax(axis=1)][:, None]
        rank = (second < winner).sum(axis=1) + ((second == winner).sum(axis=1) + 1) / 2
        low += int((rank / (variants + 1) <= 0.5).sum())
        other += winner[:, 0].tolist()
    return OverfitV1(low / chosen.shape[0], chosen.shape[0], variants, float(np.median(other)))


# ---------------------------------------------------------------------------
# Walking forward
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class WalkForwardV1:
    """Choose the best variant on all blocks before a fold, earn its result in the fold, and go on. Works in a stream.

    Returns belong to one bar each and features look back only, so nothing overlaps between the past and the fold.
    """

    folds: int
    first: int  # blocks before the first fold
    size: int  # blocks per fold
    score: Array
    index: Array
    result: Array
    result_blocks: Array  # folds x size

    @classmethod
    def empty(cls, *, blocks: int, folds: int) -> WalkForwardV1:
        size = blocks // (folds + 1)
        if folds < 1 or size < 1:
            raise SearchStatisticsError("too_many_folds")
        return cls(folds, blocks - folds * size, size, np.full(folds, -np.inf), np.full(folds, -1, dtype=np.int64),
                   np.zeros(folds), np.zeros((folds, size)))

    def add(self, sums: Array, indices: Array) -> None:
        if sums.shape[1] == 0:
            return
        for fold in range(self.folds):
            until = self.first + fold * self.size
            scores = block_score_v1(sums[:until])
            best = int(scores.argmax())
            self._offer(fold, float(scores[best]), int(indices[best]), sums[until:until + self.size, best])

    def merge(self, other: WalkForwardV1) -> None:
        for fold in range(self.folds):
            self._offer(fold, float(other.score[fold]), int(other.index[fold]), other.result_blocks[fold])

    def _offer(self, fold: int, score: float, index: int, blocks: Any) -> None:
        # Equal scores: the lower index, so the order of the batches cannot matter.
        if score > self.score[fold] or (score == self.score[fold] and score > -np.inf and index < self.index[fold]):
            self.score[fold], self.index[fold] = score, index
            self.result_blocks[fold] = blocks
            self.result[fold] = float(np.sum(blocks))


__all__ = [
    "STATISTICS_VERSION_V1",
    "TEST_BLOCKS_V1",
    "MaxTestV1",
    "OverfitV1",
    "SearchStatisticsError",
    "StudentizedMaxTestV1",
    "TwoWindowMaxTestV1",
    "WalkForwardV1",
    "block_score_v1",
    "expected_maximum_sharpe_v1",
    "holm_v1",
    "merge_blocks_v1",
    "overfit_probability_v1",
    "probabilistic_sharpe_v1",
    "timing_sums_v1",
]
