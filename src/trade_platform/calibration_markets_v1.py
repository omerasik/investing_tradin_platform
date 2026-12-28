"""Invented markets of declared kinds, to measure how often the automatic search raises a false alarm and finds a planted edge.

``SYNTHETIC``. Never a substitute for market data; results on these bars say something about the procedure and nothing about
any strategy. Each kind fixes how the hourly moves of three markets are drawn:

* ``noise``: ``normal``; ``t5`` or ``t3`` (Student t, scaled to unit variance; ``t3`` has no fourth moment); ``crash``: many small
  gains and, with a chance of 0.3 % an hour, a loss of ten standard deviations, the gains set so that the mean move is zero;
  ``skewed``: falls that are larger and rarer than rises, every hour (a gamma draw of shape 2 turned downwards, skewness about
  -1.4), without the jumps of ``crash``.
* ``garch``: volatility clusters, GARCH(1,1) with 0.04, 0.08 and 0.88 as in ``synthetic_markets_v1``.
* ``rho``: the part of each move that all three markets share.
* ``shift``: at a random hour in the middle half the volatility is multiplied by this.
* ``drift``: a mean move an hour that never changes. A rule cannot foresee it, and the search takes it away as the market's move.
* ``edge``: ``none``; ``state``: a hidden state of plus or minus one that turns with a chance of 2 % an hour and moves the mean by
  ``strength`` standard deviations, which rules that follow the trend can find; ``ar1``: each move carries ``strength`` times
  the one before it.

Without an edge (``edge`` none) the next move is unforeseeable from everything before it, which is the world in which a pass
is a false alarm.

The path inside a bar (``calibration-markets-v2``)
--------------------------------------------------
A rule with a stop or a target fills inside a bar, so a world without an edge must be one inside the bar too. Version 1 drew
every bar's high and low from a Brownian bridge with the bar's ordinary deviation, whatever the move: a crash of ten standard
deviations became a steady slide through every stop, which a stop left at its level. On these markets a long position with a stop
2 % below each open earned +0.96 basis points a bar (standard error 0.07) against -0.04 for holding, and the confirmation found
that edge in a third to a half of the sets without an edge (A-11, development seeds). Version 2 keeps every close bit for bit
and changes only opens, highs and lows: a crash happens at the open, as a gap that a stop cannot pick a price in; a Student t
move is a normal one of a variance drawn for its bar, and the bridge uses that variance, drawn from its distribution given the
move; a ``skewed`` move happens between bars. Stops and targets then find no edge at ordinary distances (tested at 2 %). One
remainder: in the kind ``crash`` the small gains that make up for the crashes come steadily inside the bar, so a long that leaves
inside a bar keeps a little of them without the gap; the independent review measured +0.46 basis points a trade with a stop 0.2 %
away (standard error 0.02) and none at 2 %, far below the costs of every protocol. ``normal`` bars are unchanged. Each market has an invented funding rate every eight hours that has nothing to do with its prices, so the
parts of the search that read funding are tried as well.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any, Final

import numpy as np

from .fixed_rule_trial_v1 import TrialMarketV1
from .funding_series_v1 import funding_series_v1
from .rule_strategy_engine_v1 import continuous_bars_v1, invented_marks_v1
from .synthetic_markets_v1 import SYNTHETIC_START_V1

CALIBRATION_MARKETS_VERSION_V1: Final = "calibration-markets-v2"  # v2: a fair path inside the bar (A-11)
VOLATILITY_V1: Final = 0.006  # an hour
CRASH_CHANCE_V1: Final = 0.003
CRASH_SIZE_V1: Final = 10.0  # standard deviations


class CalibrationMarketsError(ValueError):
    """The kind is not known or out of range."""


@dataclass(frozen=True, slots=True)
class KindV1:
    noise: str
    garch: bool
    rho: float = 0.0
    shift: float = 1.0
    drift: float = 0.0
    edge: str = "none"
    strength: float = 0.0

    def __post_init__(self) -> None:
        if self.noise not in {"normal", "t5", "t3", "crash", "skewed"} or self.edge not in {"none", "state", "ar1"} or not 0 <= self.rho < 1:
            raise CalibrationMarketsError("kind_unknown")
        if (self.edge == "none") != (self.strength == 0) or self.shift <= 0:
            raise CalibrationMarketsError("kind_out_of_range")

    @property
    def null(self) -> bool:
        return self.edge == "none"

    def payload(self) -> dict[str, Any]:
        return {"noise": self.noise, "garch": self.garch, "rho": repr(self.rho), "shift": repr(self.shift), "drift": repr(self.drift),
                "edge": self.edge, "strength": repr(self.strength)}


def kind_v1(raw: Mapping[str, Any]) -> KindV1:
    try:
        return KindV1(**raw)
    except TypeError as error:
        raise CalibrationMarketsError("kind_unknown") from error


def _shocks(rng: np.random.Generator, noise: str, size: tuple[int, ...], path: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Unit variance, mean zero: the shock, its part that happens at the open (a gap), and the variance of the rest as a share of 1.

    ``rng`` alone draws the shocks, so the closes do not depend on ``path``, which draws what only the path inside the bar needs.
    """
    if noise == "normal":
        return rng.standard_normal(size), np.zeros(size), np.ones(size)
    if noise in {"t5", "t3"}:
        freedom = int(noise[1])
        draws = rng.standard_t(freedom, size)
        # A t value is a normal one over the root of a precision drawn as Gamma(f/2, rate f/2); given the value the precision is
        # Gamma((f+1)/2, rate (f+t^2)/2). The bar is a Brownian path of that variance.
        precision = path.gamma((freedom + 1) / 2, 2.0 / (freedom + draws * draws))
        unit = freedom / (freedom - 2)
        return np.asarray(draws / np.sqrt(unit)), np.zeros(size), np.asarray(1.0 / (precision * unit))
    if noise == "skewed":
        shocks = np.asarray((2.0 - rng.gamma(2.0, 1.0, size)) / np.sqrt(2.0))
        return shocks, shocks, np.zeros(size)
    crash = rng.random(size) < CRASH_CHANCE_V1
    gain = CRASH_CHANCE_V1 * CRASH_SIZE_V1 / (1 - CRASH_CHANCE_V1)
    jumps = np.where(crash, -CRASH_SIZE_V1, gain)
    spread = np.sqrt(CRASH_CHANCE_V1 * CRASH_SIZE_V1 ** 2 + (1 - CRASH_CHANCE_V1) * gain ** 2)
    # Half of the variance from the jumps, half from ordinary moves. The small gains come steadily, the crash at the open.
    gaps = np.where(crash, -CRASH_SIZE_V1 - gain, 0.0) / spread / np.sqrt(2)
    return np.asarray((jumps / spread + rng.standard_normal(size)) / np.sqrt(2)), np.asarray(gaps), np.full(size, 0.5)


def calibration_markets_v1(kind: KindV1, *, seed: int, bars: int, markets: int = 3) -> tuple[TrialMarketV1, ...]:
    """``markets`` hourly markets of one kind; the same seed gives the same bars, bit for bit."""
    if bars < 100 or not 1 <= markets <= 12:
        raise CalibrationMarketsError("kind_out_of_range")
    rng, path = np.random.default_rng(seed), np.random.default_rng([seed, 1])
    (common, common_gap, common_rest), (own, own_gap, own_rest) = _shocks(rng, kind.noise, (bars,), path), _shocks(rng, kind.noise, (markets, bars), path)
    shocks = np.sqrt(kind.rho) * common + np.sqrt(1 - kind.rho) * own
    gaps = np.sqrt(kind.rho) * common_gap + np.sqrt(1 - kind.rho) * own_gap
    rest = np.sqrt(kind.rho * common_rest + (1 - kind.rho) * own_rest)  # the deviation of the path inside the bar, as a share
    turns, reach = rng.random((markets, bars)), -2.0 * np.log(rng.random((markets, 2, bars)))
    volumes, shift_at = np.exp(rng.normal(0, 0.4, (markets, bars))) * 1_000, int(rng.integers(bars // 4, 3 * bars // 4))
    funding_noise = rng.standard_normal((markets, bars // 8 + 2))
    out = []
    for m in range(markets):
        level, variance, state, before, rows = 100.0, VOLATILITY_V1 ** 2, 1.0 if rng.random() < 0.5 else -1.0, 0.0, []
        for i in range(bars):
            state = -state if turns[m, i] < 0.02 else state
            scale = VOLATILITY_V1 * (kind.shift if i >= shift_at else 1.0)
            deviation = min(float(np.sqrt(variance)) * (scale / VOLATILITY_V1), 0.3) if kind.garch else scale
            noise = deviation * float(shocks[m, i])
            mean = kind.drift + (kind.strength * VOLATILITY_V1 * state if kind.edge == "state" else 0.0)
            move = max(mean + noise + (kind.strength * before if kind.edge == "ar1" else 0.0), -0.9)
            before = move
            if kind.garch:
                unit = noise * VOLATILITY_V1 / scale
                variance = VOLATILITY_V1 ** 2 * 0.04 + 0.08 * unit ** 2 + 0.88 * variance
            # The bar opens after its gap, then follows a Brownian bridge to its close: high and low are its extremes.
            before_level, level = level, level * (1 + move)
            opened = before_level * (1 + max(deviation * float(gaps[m, i]), -0.9)) if gaps[m, i] else before_level
            inside = level / opened - 1 if gaps[m, i] else move
            spread = deviation if kind.noise == "normal" else deviation * float(rest[m, i])
            up, down = (float(np.sqrt(inside ** 2 + spread ** 2 * reach[m, side, i])) for side in (0, 1))
            high, low = opened * (1 + (inside + up) / 2), opened * max(1 + (inside - down) / 2, 0.05)
            o, h, lo, c = (Decimal(repr(round(float(value), 8))) for value in (opened, high, low, level))
            rows.append((SYNTHETIC_START_V1 + timedelta(hours=i), o, max(h, o, c), min(lo, o, c), c, Decimal(repr(round(float(volumes[m, i]), 3)))))
        rate, payments = 0.0001, []
        for k in range(bars // 8 + 1):
            rate = 0.0001 + 0.8 * (rate - 0.0001) + 0.00005 * float(funding_noise[m, k])
            payments.append((SYNTHETIC_START_V1 + timedelta(hours=8 * k), Decimal(repr(round(rate, 8))), Decimal(100), 28_800))
        out.append(TrialMarketV1(f"C{m}", invented_marks_v1(continuous_bars_v1(rows, step_seconds=3600)), funding_series_v1(payments)))
    return tuple(out)


__all__ = ["CALIBRATION_MARKETS_VERSION_V1", "CalibrationMarketsError", "KindV1", "calibration_markets_v1", "kind_v1"]
