"""Invented markets with a known truth, to measure the discovery engine itself.

``SYNTHETIC``. Never a substitute for missing market data. A search engine can only be trusted if it stays silent on a
market without an edge and speaks up on one with an edge, and only an invented market says for certain which of the two
it is. Results on these bars say something about the engine and nothing about any strategy.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np

from .rule_strategy_engine_v1 import BarSeriesV1, continuous_bars_v1, invented_marks_v1

SYNTHETIC_START_V1 = datetime(2010, 1, 1, tzinfo=UTC)


def synthetic_market_v1(*, seed: int, bars: int, step_seconds: int = 86_400, persistence: float = 0.0, drift: float = 0.0005,
                        volatility: float = 0.02) -> BarSeriesV1:
    """Prices with volatility clusters and fat tails (GARCH(1,1), Student t with 5 degrees of freedom).

    ``persistence`` is the edge. It gives the average move a slowly changing hidden state of this many standard
    deviations, up or down; at 0 no rule can know anything about the next bar.

    High and low are drawn from the exact distribution of the extremes of a Brownian path between open and close. This
    matters: with extremes that are too small, a stop is touched mostly on bars that end beyond it, and filling it at its
    level then invents a profit of its own.
    """
    rng = np.random.default_rng(seed)
    normal, mixing = rng.standard_normal(bars), np.sqrt(3.0 / rng.chisquare(5, bars))
    turns, reach = rng.random(bars), -2.0 * np.log(rng.random((2, bars)))
    volume = np.exp(rng.normal(0, 0.4, bars)) * 1_000
    level, variance, state = 100.0, volatility ** 2, 1.0
    rows = []
    for i in range(bars):
        state = -state if turns[i] < 0.02 else state  # the state lasts 50 bars on average
        deviation = min(float(np.sqrt(variance) * mixing[i]), 0.3)
        noise = deviation * float(normal[i])
        move = max(drift + persistence * volatility * state + noise, -0.9)
        variance = volatility ** 2 * 0.04 + 0.08 * noise ** 2 + 0.88 * variance
        up, down = (float(np.sqrt(move ** 2 + deviation ** 2 * reach[side, i])) for side in (0, 1))
        opened, level = level, level * (1 + move)
        high, low = opened * (1 + (move + up) / 2), opened * max(1 + (move - down) / 2, 0.05)
        o, h, lo, c = (Decimal(repr(round(float(value), 8))) for value in (opened, high, low, level))
        rows.append((SYNTHETIC_START_V1 + timedelta(seconds=i * step_seconds), o, max(h, o, c), min(lo, o, c), c,
                     Decimal(repr(round(float(volume[i]), 3)))))
    return invented_marks_v1(continuous_bars_v1(rows, step_seconds=step_seconds))  # an invented price is its own mark


__all__ = ["SYNTHETIC_START_V1", "synthetic_market_v1"]
