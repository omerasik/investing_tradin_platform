"""Is a strategy still doing what its test led you to expect? An alarm rule that is fixed before the first trade.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no numpy. Results are the net results of whole trades as a part of the money in
the trade, so the size of a trade does not matter.

The rule
--------
After every trade the results are added up and compared with the average trade of the test times the number of trades. The
difference is how far the strategy is *behind*. The alarm goes off when it is further behind than the limit, once, at any
trade. The watch lasts as many trades as the test had, at most ``MAX_WATCHED_V1``. Limit and length follow from the test
alone; nobody can choose them after seeing the results.

The limit
---------
It is the distance that a strategy which has not changed exceeds at some moment of the whole watch in 5 of 100 cases. To
find it, trades of the test are drawn again at random, with repetition: once as many as the test had, because its own average
was partly luck too, and once as many as the watch is long. This is done ``RUNS_V1`` times with single trades and as often
with whole rows of neighbouring trades (as long as the square root of their number), which keeps good and bad times
together. The larger limit counts.

Measured on invented strategies that never changed, 600 to 1,800 for each figure:

======================================  =============  =============  ==============
Trades of the strategy                  20 in the test 50 in the test 200 in the test
======================================  =============  =============  ==============
Even gains and losses                   6.0 %          4.9 %          5.7 %
Few large gains, many small losses                     2.3 %          3.8 %
Some very large results                                6.2 %
Good and bad phases of about 20 trades                 15.7 %         12.0 %
======================================  =============  =============  ==============

* Long phases therefore cause more false alarms than declared. A test of a few dozen trades cannot show them.
* If the test looked better than the strategy is, for example because it was the best of many tries, the alarm goes off
  although nothing changed. That is the wanted answer: the expectation was wrong.
* No alarm is no proof. ``noticed`` says how often the alarm would go off within the watch if the strategy earned nothing
  at all from its first trade on. For a small edge that is rarely.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import accumulate
from math import isqrt
from statistics import median_low
from typing import Final

FADE_VERSION_V1: Final = "strategy-fade-v1"
MIN_EXPECTED_V1: Final = 20
MAX_EXPECTED_V1: Final = 1_000
MAX_WATCHED_V1: Final = 200
RUNS_V1: Final = 1_999
FALSE_ALARMS_V1: Final = Decimal("0.05")
_ALLOWED: Final = int(FALSE_ALARMS_V1 * (RUNS_V1 + 1)) - 1  # runs that may exceed the limit; the real one counts too
_UNIT: Final = Decimal("1E-8")


class StrategyFadeError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class FadeV1:
    """Everything as a part of the money in one trade; results of trades are added, not multiplied."""

    expected_trades: int
    average: Decimal  # of a trade in the test
    watch: int  # trades
    limit: Decimal
    behind: tuple[Decimal, ...]  # after every trade within the watch; negative: ahead
    alarm_after: int | None  # trades until the first alarm
    as_far_behind: Decimal | None  # part of the unchanged strategies that were at least as far behind by now, at some moment
    noticed: Decimal | None  # part of the watches with an alarm if the strategy earned nothing; None without an edge in the test
    noticed_after: int | None  # trades until then, in the middle one of these


def _whole(values: Sequence[Decimal]) -> list[int]:
    if any(not isinstance(value, Decimal) or not value.is_finite() or abs(value) > 1_000 for value in values):
        raise StrategyFadeError("results_must_be_finite_decimals")
    return [int((value / _UNIT).to_integral_value()) for value in values]


def _part(count: int, runs: int) -> Decimal:
    return (Decimal(count) / runs).quantize(Decimal("0.0001"))


def strategy_fade_v1(expected: Sequence[Decimal], actual: Sequence[Decimal], *, seed: int = 1) -> FadeV1:
    """``expected``: every trade of the test. ``actual``: the trades since, in the order in which they ended."""
    test, since = _whole(expected), _whole(actual)
    size = len(test)
    if not MIN_EXPECTED_V1 <= size <= MAX_EXPECTED_V1:
        raise StrategyFadeError("number_of_expected_trades_out_of_range")
    watch, total = min(size, MAX_WATCHED_V1), sum(test)
    since = since[:watch]

    # Whole numbers throughout: every distance is kept ``size`` times as large, so that the average needs no division.
    def distances(trades: Sequence[int], of_the_test: int) -> list[int]:
        return [number * of_the_test - size * reached for number, reached in enumerate(accumulate(trades), 1)]

    behind = distances(since, total)
    worst_now = max(behind, default=0)
    source = random.Random(seed)  # nosec B311 - a reproducible draw, not a secret
    limit, as_far = 0, 0
    for row in (1, isqrt(size)):
        twice = test + test[:row]  # so that a row can run past the end of the test into its beginning

        def drawn(count: int, row: int = row, twice: list[int] = twice) -> list[int]:
            if row == 1:
                return source.choices(test, k=count)
            starts = source.choices(range(size), k=-(-count // row))
            return [trade for start in starts for trade in twice[start:start + row]][:count]

        worst, reached = [], 0
        for _ in range(RUNS_V1):
            path = distances(drawn(watch), sum(drawn(size)))
            worst.append(max(path))
            reached += bool(since) and max(path[:len(since)]) >= worst_now
        limit, as_far = max(limit, sorted(worst, reverse=True)[_ALLOWED]), max(as_far, reached)
    found = [next((number for number, distance in enumerate(distances(source.choices(test, k=watch), 2 * total), 1) if distance > limit), 0)
             for _ in range(RUNS_V1)] if total > 0 else []
    seen = [number for number in found if number]

    def shown(distance: int) -> Decimal:
        return (Decimal(distance) * _UNIT / size).quantize(_UNIT)

    last, distances_shown = shown(limit), tuple(map(shown, behind))  # judged as they are shown
    return FadeV1(
        expected_trades=size, average=shown(total), watch=watch, limit=last, behind=distances_shown,
        alarm_after=next((number for number, distance in enumerate(distances_shown, 1) if distance > last), None),
        as_far_behind=_part(1 + as_far, 1 + RUNS_V1) if since else None, noticed=_part(len(seen), RUNS_V1) if found else None,
        noticed_after=median_low(seen) if seen else None)


__all__ = ["FADE_VERSION_V1", "FALSE_ALARMS_V1", "MAX_EXPECTED_V1", "MAX_WATCHED_V1", "MIN_EXPECTED_V1", "RUNS_V1", "FadeV1", "StrategyFadeError", "strategy_fade_v1"]
