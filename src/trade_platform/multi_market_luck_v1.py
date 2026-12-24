"""Could the ranking of a rotation have been luck? Two questions about one finished declaration.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no numpy.

Wrong scores
------------
:func:`ranking_luck_v1` runs the same strategy again and again with the scores handed to the wrong markets: one random
exchange of the markets per run, kept for the whole window. Schedule, number of positions, ranks to keep, rules, weights,
costs and account stay as they are, and a score that changes slowly still does. Only the link between a market and its own
score is gone. If wrong scores do as well as the right ones, the ranking has shown nothing.

* The exchange is *not* drawn again at every decision. That would trade far more often, pay more costs and never stay
  with one market by accident, so the real strategy would look better than it is.
* A market that is not listed yet, or has no score, is passed over; the others exchange their scores among themselves.
* Runs are compared by return per unit of risk (Sharpe ratio), because a ranking may simply prefer the wilder markets.
* Few markets allow few exchanges. With three markets the right order comes up by chance in one of six runs, so the
  chance can never fall much below 17 %. That is a true answer and not a fault: such a panel cannot prove a ranking.

Measured on invented markets without any edge (8 markets, 500 bars, 19 wrong runs): 4.7 % of 2,000 sets reached a chance of
5 % when all markets were alike, and 5 to 6 % of 600 sets when they differed in risk, drift and listing time.

The test asks about the *ranking*. A strategy can pass it and still lose money, and a rising market can make every
order look good. It is meant for one declaration that was fixed beforehand. After trying several, the best one passes too
easily, and the level must be divided as ``alpha_discovery_v1`` does.

Other days
----------
:func:`other_days_v1` moves the first decision. A strategy that decides every 30 bars has 30 equally good calendars; if
the result depends on the calendar, it is not a property of the idea.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from decimal import Decimal
from statistics import median
from typing import Final

from .multi_market_engine_v1 import (
    LinesV1,
    MarketPanelV1,
    MultiMarketRunV1,
    MultiMarketStrategyV1,
    RotationV1,
    decide_v1,
    trade_targets_v1,
)
from .rule_strategy_engine_v1 import CostAssumptionsV1, RuleStrategyEngineError, measures_v1

MIN_RUNS_V1: Final = 19  # the smallest number of runs that can reach a chance of 5 %
MAX_RUNS_V1: Final = 9_999


@dataclass(frozen=True, slots=True)
class RankingLuckV1:
    """``chance``: how often wrong scores did at least as well, the real run counted once. ``None`` ratios lose."""

    runs: int
    as_good: int
    chance: Decimal
    sharpe: Decimal | None
    typical_sharpe: Decimal | None  # the middle one of the runs with wrong scores
    typical_net_return: Decimal


@dataclass(frozen=True, slots=True)
class OtherDayV1:
    offset_bars: int
    net_return: Decimal
    sharpe: Decimal | None


def _measured(run: MultiMarketRunV1) -> tuple[Decimal, Decimal | None]:
    found = measures_v1(run.account)
    net, sharpe = found["net_return"], found["sharpe"]
    assert isinstance(net, Decimal)  # nosec B101 - always defined
    return net, sharpe if isinstance(sharpe, Decimal) and not run.account.ruined else None


def ranking_luck_v1(panel: MarketPanelV1, strategy: MultiMarketStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
                    runs: int, seed: int, start: int = 0, stop: int | None = None) -> RankingLuckV1:
    if not isinstance(strategy.plan, RotationV1):
        raise RuleStrategyEngineError("a_pair_has_no_ranking")
    if not MIN_RUNS_V1 <= runs <= MAX_RUNS_V1:
        raise RuleStrategyEngineError("number_of_runs_out_of_range")
    lines: LinesV1 = {}

    def run(swap: list[int] | None) -> tuple[Decimal, Decimal | None]:
        targets = decide_v1(panel, strategy, start=start, stop=stop, lines=lines, swap=swap)
        return _measured(trade_targets_v1(panel, targets, costs, capital=capital, identity=strategy.content_hash,
                                          start=start, stop=stop))

    _, real = run(None)
    source = random.Random(seed)  # nosec B311 - a reproducible shuffle, not a secret
    found = []
    for _ in range(runs):
        swap = list(range(len(panel.markets)))
        source.shuffle(swap)
        found.append(run(swap))
    ratios = [ratio for _, ratio in found if ratio is not None]
    as_good = runs if real is None else sum(ratio >= real for ratio in ratios)
    return RankingLuckV1(
        runs=runs, as_good=as_good, chance=(Decimal(1 + as_good) / (1 + runs)).quantize(Decimal("0.0001")), sharpe=real,
        typical_sharpe=median(ratios) if ratios else None, typical_net_return=median(net for net, _ in found))


def other_days_v1(panel: MarketPanelV1, strategy: MultiMarketStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
                  at_most: int, start: int = 0, stop: int | None = None) -> tuple[OtherDayV1, ...]:
    """The same strategy from ``at_most`` evenly spread first days, its own one included. For information, not for choosing."""
    plan = strategy.plan
    if not isinstance(plan, RotationV1):
        raise RuleStrategyEngineError("a_pair_has_no_calendar")
    if at_most < 1:
        raise RuleStrategyEngineError("number_of_runs_out_of_range")
    count = min(at_most, plan.every_bars)
    lines: LinesV1 = {}
    out = []
    for offset in sorted({(plan.offset_bars + plan.every_bars * i // count) % plan.every_bars for i in range(count)}):
        moved = replace(strategy, plan=replace(plan, offset_bars=offset))
        run = trade_targets_v1(panel, decide_v1(panel, moved, start=start, stop=stop, lines=lines), costs, capital=capital,
                               identity=strategy.content_hash, start=start, stop=stop)
        out.append(OtherDayV1(offset, *_measured(run)))
    return tuple(out)


__all__ = ["MAX_RUNS_V1", "MIN_RUNS_V1", "OtherDayV1", "RankingLuckV1", "other_days_v1", "ranking_luck_v1"]
