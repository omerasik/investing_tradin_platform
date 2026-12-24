"""Would fixed rules have passed a trading evaluation? One account over several markets, tried from many first days.

``RESEARCH_ONLY``. This answers a different question than ``fixed_rule_trial_v1``. The trial asks whether a rule is better
than luck. This one shows what the rules of an evaluation would have done to an account that follows it. **Reaching the
target is no evidence for a rule**: an account without any edge reaches it often, and neighboring first days share most of
their prices. Read it only next to the verdict of the trial, and on the window the trial has already used.

The account is cut into equal parts, one for each market, and every part follows the rule on its own. The parts are added
bar by bar. The worst moment of a bar takes the worst price of every market at once, which is too strict; the closes alone
are too kind. ``prop_firm_simulation_v1`` reports both and applies the rules.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from functools import cache
from typing import Any, Final

from .fixed_rule_trial_v1 import FixedRuleV1, TrialMarketV1
from .prop_firm_rulebook_v1 import PropFirmRulebookV1
from .prop_firm_simulation_v1 import OUTCOMES_V1, simulate_prop_firm_v1
from .rule_strategy_engine_v1 import (
    AccountBarV1,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleStrategyEngineError,
    run_rule_strategy_v1,
)

FIXED_RULE_EVALUATION_VERSION_V1: Final = "fixed-rule-evaluation-v1"


def _cut(bars: BarSeriesV1, first: int, stop: int) -> BarSeriesV1:
    """The bars ``[first, stop)`` alone. A run of bars that began earlier begins at the cut."""
    lines = {name: getattr(bars, name)[first:stop] for name in ("open_at", "close_at", "open", "high", "low", "close", "volume")}
    return replace(bars, **lines, run_start=tuple(max(0, at - first) for at in bars.run_start[first:stop]))


def _together(books: Sequence[Sequence[AccountBarV1]]) -> list[AccountBarV1]:
    out = []
    for rows in zip(*books, strict=True):
        if len({(row.opened_at, row.closed_at) for row in rows}) != 1:
            raise RuleStrategyEngineError("markets_do_not_share_their_bars")
        totals = {name: sum((getattr(row, name) for row in rows), Decimal(0)) for name in ("lowest", "highest", "equity", "balance", "exposure")}
        out.append(AccountBarV1(rows[0].opened_at, rows[0].closed_at, **totals, ordered=any(row.ordered for row in rows)))
    return out


def evaluate_fixed_rule_v1(rule: FixedRuleV1, markets: Sequence[TrialMarketV1], costs: CostAssumptionsV1,
                           rulebooks: Sequence[PropFirmRulebookV1], *, window: tuple[datetime, datetime], days: int, every: int) -> list[dict[str, Any]]:
    """One row for each rulebook. ``window`` holds every bar that an account may see; earlier bars only warm the rule up."""
    plan = rule.strategy.resolve({})
    warm = max(length for _, lengths in plan.features() for length in lengths) + 1
    spans = [(market.bars.open_at.index(window[0]), market.bars.close_at.index(window[1]) + 1) for market in markets]
    if len({market.bars.open_at[start:stop] for market, (start, stop) in zip(markets, spans, strict=True)}) != 1:
        raise RuleStrategyEngineError("markets_do_not_share_their_bars")
    if any(start < warm for start, _ in spans):
        raise RuleStrategyEngineError("too_few_bars_before_the_window")
    opens = markets[0].bars.open_at[spans[0][0]:spans[0][1]]

    @cache
    def runner(start: int, stop: int, capital: Decimal) -> list[AccountBarV1]:
        books = []
        for market, (offset, _) in zip(markets, spans, strict=True):
            book: list[AccountBarV1] = []
            bars = _cut(market.bars, offset + start - warm, offset + stop)
            run = run_rule_strategy_v1(bars, plan, costs, capital=capital / len(markets), start=warm, book=book, funding=market.funding)
            if run.ruined:
                raise RuleStrategyEngineError("a_part_of_the_account_was_lost")
            books.append(book)
        return _together(books)

    step = markets[0].bars.close_at[0] - markets[0].bars.open_at[0]
    rows = []
    for rulebook in rulebooks:
        found = simulate_prop_firm_v1(rulebook, opens, step, runner, markets=[market.name for market in markets], days=days, every=every)
        rows.append({"rule": rule.key, "firm": rulebook.firm, "program": rulebook.program, "rulebook": rulebook.content_hash, "days": days,
                     "first_days": len(next(iter(found.readings.values())).attempts), "separate_windows": found.separate_windows,
                     "not_checked": list(found.not_checked),
                     **{name: {"counts": reading.counts(), "typical_days": {key: reading.typical_days(key) for key in OUTCOMES_V1}}
                        for name, reading in found.readings.items()}})
    return rows


__all__ = ["FIXED_RULE_EVALUATION_VERSION_V1", "evaluate_fixed_rule_v1"]
