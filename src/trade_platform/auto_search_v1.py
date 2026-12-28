"""The search that goes on by itself: it makes new strategies, tests them, keeps the best and says what they are worth.

``RESEARCH_ONLY``. No order, no broker, no amount of money. **A place on its list is no evidence.** All prices here have been
seen, by this search and by the campaigns before it. The list says what to follow on prices that do not exist yet.

One round
---------
1. *Make.* New strategies are put together from the parts of ``alpha_hypotheses_v1``: a signal (price, volume, calendar or the
   funding paid so far), sometimes a second signal that must agree, a market condition, a way out, a direction, and a pace (how many hours one step of a length is). Half of them are
   drawn freely. The other half are strategies of the list with one part exchanged. No combination is made twice. When the
   draws find nothing new, all combinations are gone through one by one; only that can show that none is left.
2. *Test.* Every strategy gets a random sample of its settings. Each setting runs on all markets over the same hours, one equal
   part of the money for each, net of costs and funding. Each trade has a stop and loses about the declared part of
   the account there: less when the stop is very near, because nothing is borrowed, and more or less of the whole account once the parts
   have grown apart, because they are never evened out.
   The score is the mean over its deviation of what a strategy earned beyond the average move of its markets, with equal weights in
   every hour. It ranks the timing; the account figures of the list are another thing and also hold the move of the markets.
3. *Judge.* The best setting of each strategy must pass :data:`REASONS_V1`. The exact engine then calculates the best of the list again.
4. *Compare with luck.* :class:`MaxTestV1` keeps, for every draw, the best score that *any* setting of *any* round reaches in a
   world without an edge. The chance next to a strategy is therefore about everything this search has ever tried, and it gets
   worse as the search goes on. It is a p-value under "nothing works", not the probability that a strategy is lucky or
   profitable. **It is too small.** Half of the new ideas change one of the best so far, and that choice is not modelled: on 221
   invented sets of markets without an edge, searches of 368 strategies went to 5 % or less in 8.6 % of the cases (95 % range 5.3
   to 13.1), and searches that did not learn in none of 83. The campaigns that searched the same prices before this plan are
   missing too. A small value is therefore a reason to look at new prices, never a finding.
5. *Keep.* At most :data:`BOARD_SIZE_V1` strategies stay, none of them nearly the same as a better one.

Confirm (``auto-search-plan-v5``, A-11)
---------------------------------------
The chance of step 4 is a screen (:data:`SCREENING_V1`), never a test. The test is one look at a later time that the search never
reads. After ``confirm_after`` rounds, :meth:`AutoSearchV1.confirm` takes the best ``candidates`` of the list as they stand, at
their fixed settings, and judges them together on ``[confirm_start, confirm_stop]`` with :class:`TwoWindowMaxTestV1`. That test is a
single-step max-T bootstrap-t over ``confirm_blocks`` blocks: each candidate's mean is divided by its own error, so a rule with rare
large losses cannot pass on its many small gains. What its exposure would have earned at the market's mean is taken away, and that
mean comes from the search time, drawn again in blocks of its own, so its error counts too. Version 3 took the mean over the
confirmation time itself, which holds that time's own moves and tilts the test by type of rule (against trend rules, towards rules
that buy after falls); a fixed mean from the search time would let a rule mostly in the market pass on a chance difference of two
means. A candidate is judged only with at least ``minimum_trades`` trades and a position, long or short, in at least a quarter of the blocks
(:data:`CONFIRM_ACTIVE_SHARE_V1`): it stays in the max-T family, so it still makes passing harder for the others, but cannot pass
itself, for a test of a rule that rarely trades says little. The candidates were chosen on the search's time alone, so the way the search learned cannot have shaped their
results there. The level is ``alpha/(k(k+1))`` for the k-th use of that time on those markets in the shared register
(``research_registry_v1``). Over all uses together that spends at most ``alpha``. A time whose history is unknown gives
``WINDOW_NOT_INDEPENDENT`` and passes nothing. The look is recorded first and stored once, so a second look cannot happen in silence.
A pass also needs a profit at both costs.

Calibration of version 3 (``scripts/calibrate_auto_search.py``, protocol ``scripts/auto_search_calibration.json``, hash ``23059b34…``,
frozen 2026-12-27 15:16 UTC before its acceptance seeds were drawn; development seeds are separate and were never reused):

* The whole search and its confirmation ran on 1,120 invented null sets of markets: 160 each of normal, clustered t5, heavy
  t3, rare crashes, correlated, volatility shift and steady drift. It passed at 5 % in 56 of them, 5.0 % (95 % range 3.8 to
  6.4). By kind: 6.9, 5.0, 3.8, 7.5, 4.4, 4.4 and 3.1 %. The kind with rare crashes is not shown to hold 5 % on its own: 12
  of 160, with a range up to 12.7.
* The test alone, on 5,000 sets of each kind of skewed returns, stays at or below 5.8 % (upper range 6.5 %), where the earlier
  block test reached 21.9 %. On returns that are mostly zero with rare jumps it seldom passes, because a sample without a jump has
  no spread (Bahadur and Savage): it then fails closed.
* Planted edges: a clear trend state is found in 60 of 60 sets, and so is a trend with crashes. A weak trend is found in 7
  of 60. An autocorrelated edge is found in 4 of 60, which is no better than luck: the parts of the search do not reach it.
* In the same runs, the screen of the list passed in 4.6 % of the null sets (3.4 to 5.9). The 8.6 % of step 4 came from longer
  searches; how far the screen errs depends on how long the search learns, so it stays uncalibrated.

Those markets (``calibration-markets-v1``) let a crash slide through a stop inside its bar, which gave stop rules a real edge in a
kind meant to have none; ``calibration-markets-v2`` keeps every close and makes the path inside the bar fair. Version 5 is calibrated
by ``scripts/auto_search_calibration_v3.json`` on v2 markets with seeds of its own, at the confirmation length, costs, minimum of
trades, candidates, blocks and draws of ``scripts/auto_search.py``, for each kind of null market alone and together.

Acceptance of version 5 (protocol v3, hash ``ea8609c5…``, frozen 2026-12-28 02:29 UTC in commit ``4706e69`` before its
acceptance seeds were drawn; 1,400 sets, run 2026-12-28 in four shards of the frozen commit, three rows computed twice and equal):
**not accepted.**

* Together: 41 of 1,200 null sets passed at 5 %, 3.4 % (95 % range 2.5 to 4.6); the bound is 7 %, so this part holds.
* Alone, 200 sets each (bound: upper end at most 12 %): rare crashes 10, 5.0 % (2.4 to 9.0); skewed 4, 2.0 % (0.5 to 5.0);
  correlated 1, 0.5 % (0.0 to 2.8); heavy t3 2, 1.0 % (0.1 to 3.6); steady drift 5, 2.5 % (0.8 to 5.7); **volatility shift
  19, 9.5 % (5.8 to 14.4), which fails**. That is the channel named in ``known_bias``: the search time both chooses the
  candidates and gives the mean, and where the volatility changes this lets a chosen rule pass too often. Its development
  stage had shown 2 of 30, which could not tell it apart.
* Planted edges found: clear trend 40 of 40, moderate 40 of 40, weak 32 of 40 (80 %, 64 to 91), trend with crashes 40 of 40;
  the autocorrelated edge 2 of 40, no better than luck. The test therefore does not reject everything.
* The screen of the list passed in 17 of 1,200 null sets (1.4 %, 0.8 to 2.3) in these 8-round searches; it stays uncalibrated.
* Cost: 59 s of one core per set on average (93 s on the slower host), at most 379 MB, about 237 kB stored and 12,286
  settings per set; 23 core-hours in all.

So the confirmation is exploratory everywhere: a pass counts as no candidate, and no result of it is evidence. A fix needs a
new version and a new protocol with new seeds; these acceptance seeds are spent and are not used to tune it.

What is not established (:data:`CONFIRMATION_STANDING_V1`): other numbers of candidates, other lengths and searches longer than the
calibrated profile, real markets. A pass is therefore never promotable by itself.

What it cannot do
-----------------
It has no way to change its plan: costs, risk, gates, window and seed are one :class:`SearchPlanV1`, whose hash names the file it
works in. It reads nothing after the last bar of its plan, which must lie before the untouched holdout.

What its identity holds (``auto-search-plan-v2``)
-------------------------------------------------
The first plans (``auto-search-plan-v1``) named their parts by version words only, so a changed part kept its identity. A plan
now holds, besides its terms and the hashes of its markets:

* *the parts themselves*: the hash of every strategy that every combination of the parts makes, with its signals, conditions,
  ways out, directions, paces, stops, targets, sizing and the ranges of its settings (:func:`search_space_v1`);
* *how it makes and judges*: what fixed probes give on two fixed invented markets (:func:`probes_v1`) for the way new
  strategies are drawn and mutated and untried ones are listed, the way settings are sampled, the search kernel and the exact
  engine for strategies that together use every signal, condition, way out and direction there is, the score and the test of
  luck, and the judgement itself: the reasons a strategy is turned down, the list of the best, the likeness of two ideas, the
  higher costs and the figures that are shown. The declared constants of the judgement stand next to them.

The probes hold figures rounded to a fixed step of 1e-8, not to significant digits, so that tiny differences of adding order
between computers almost never make another identity. A computer that does give another identity starts another file; it never
mixes results. The rulebooks of evaluations, their days and the number of strategies described in a round are descriptions, not
part of the identity. Times are held in UTC, so that one instant written in another zone is the same plan.

A changed part, rule, engine or way of judging therefore makes another identity and another file; equal parts given in another
order make the same one. A file whose stored plan is not the plan given is refused (``plan_conflict``) instead of resumed.
Files of the first plans stay as they are and are listed as ``INCOMPLETE_V1``; their tries are still named next to the report.

A round is stored as a whole or not at all, and it depends only on the plan, on the rounds before it and on the parts there are.
A search that was stopped therefore continues with the same results as one that was not. A later version may bring more parts:
the search then goes on in its file, and everything it tried before still counts when luck is judged.
"""

from __future__ import annotations

import io
import json
import os
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager, suppress
from dataclasses import astuple, dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import cache
from hashlib import sha256
from itertools import islice, product
from math import prod
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from fastapi import APIRouter, Depends, HTTPException, Request

from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    CostAssumptionsV1,
    RuleStrategyEngineError,
    check_funding_v1,
    invented_marks_v1,
    run_rule_strategy_v1,
    with_funding_v1,
)
from .rule_strategy_v1 import (
    RuleStrategyRefused,
    RuleStrategyV1,
    describe_rule_v1,
    parse_rule_strategy_v1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

if TYPE_CHECKING:  # the route must not need the numerical libraries
    from .alpha_hypotheses_v1 import HypothesisV1, PartV1
    from .fixed_rule_trial_v1 import TrialMarketV1
    from .prop_firm_rulebook_v1 import PropFirmRulebookV1

AUTO_SEARCH_VERSION_V1: Final = "auto-search-v1"
#: What a plan's identity holds; see the module text. The first plans held version words only.
PLAN_IDENTITY_V2: Final = "auto-search-plan-v5"  # v5: the market's mean from the search time, judgeable candidates long or short (A-11)
PLAN_IDENTITY_CONFIRMED_V3: Final = "auto-search-plan-v3"  # v3: confirmation with the market's mean of the confirmation time itself
#: The complete identity without the confirmation (main from 2026-12-27, before A-11). Its files are listed, never resumed by v3.
PLAN_IDENTITY_UNCONFIRMED: Final = "auto-search-plan-v2"
PLAN_IDENTITY_V1: Final = "auto-search-plan-v1"
#: Every second draw of a round changes one part of a strategy of the list; a round makes at most this many draws for each new strategy.
MUTATE_EVERY_V1: Final = 2
ATTEMPTS_PER_STRATEGY_V1: Final = 200
#: All settings of a strategy are permuted up to this many; above it, ``SAMPLE_FACTOR_V1`` times the wanted number are drawn.
PERMUTE_UP_TO_V1: Final = 200_000
SAMPLE_FACTOR_V1: Final = 8
STORE_VARIABLE_V1: Final = "TRADE_PLATFORM_AUTO_SEARCH"
REPORT_NAME_V1: Final = "auto-search.json"
BOARD_SIZE_V1: Final = 20
#: Two strategies whose results rise and fall together more than this are one idea.
SAME_IDEA_V1: Final = 0.9
PACES_V1: Final = (1, 2, 4, 8, 24)
NONE_V1: Final = "none"
STOPS_V1: Final = ("2", "3", "5", "8", "12")
PARTS_OF_TIME_V1: Final = 4
#: Why a strategy does not reach the list, in the order in which it is asked.
REASONS_V1: Final[Mapping[str, str]] = {
    "TOO_FEW_TRADES": "None of its settings traded often enough.",
    "NO_EDGE": "Its best setting earned no more than the market gave to everybody.",
    "NO_PROFIT_AFTER_COSTS": "It loses money after costs, or as soon as costs are higher.",
    "ONE_MARKET_ONLY": "It earned money on only one market or on none.",
    "ONE_PERIOD_ONLY": "It was better than the market in fewer than three of four parts of the time.",
    "TOO_SIMILAR": "A better strategy of the list does nearly the same.",
    "NOT_AMONG_THE_BEST": "The list is full of better ones.",
}
_LEAVES: Final = {"signal": "Out when the reason for the position is gone.", "trailing": "Out at a stop that follows the price.", "time": "Out after a fixed time."}
_LONGEST: Final = 1_680  # hours a rule may look back; the youngest market has no more before the window
_COOLDOWN: Final = "24"
_LAST_ROUNDS: Final = 30
RUN_NAME_V1: Final = "auto-search-run.json"
RUN_VERSION_V1: Final = "auto-search-run-v1"
#: A round takes minutes, the first download of the prices at most an hour or so.
SILENT_AFTER_V1: Final = timedelta(hours=2)
#: What the program that runs the search was last doing. Only ``EXHAUSTED`` says that nothing is left to try.
RUN_STATES_V1: Final[Mapping[str, str]] = {
    "SILENT": "It said that it was working and was not heard of since; it was probably ended from outside.",
    "WORKING": "It is working on a round.",
    "BUDGET_USED": "The time it was given is used up. It goes on at the next start.",
    "STOPPED": "It was stopped from outside. It goes on at the next start.",
    "FAILED": "It ended with an error.",
    "EXHAUSTED": "Every combination of its parts was tried.",
}
_MAX_REPORT: Final = 4_000_000
#: What the figure next to each strategy of the list is, and what it is not.
SCREENING_V1: Final[Mapping[str, Any]] = {
    "calibrated": False,
    "meaning": "The chance of luck of the list ranks strategies on the time the search learned from. It can be too small, because the "
               "search learned from its own results (8.6 % false alarms at 5 % in the audit of 2026-12-26, 4.6 % in the shorter searches "
               "of the calibration of 2026-12-27). Only the confirmation is a test.",
}

#: A candidate of the confirmation can pass only with enough to judge it by (A-11): at least the plan's minimum of trades in the
#: confirmation time, and a position in at least one block in this many. One with less stays in the family, which only makes the
#: others' passing harder: a mean of a few blocks has no error that its own blocks can show (Bahadur and Savage).
CONFIRM_ACTIVE_SHARE_V1: Final = 4

#: What a pass of the confirmation is worth today (A-11). It is never a candidate by itself.
CONFIRMATION_STANDING_V1: Final[Mapping[str, Any]] = {
    "promotable": False,
    "accepted": False,
    "acceptance": "protocol v3 (ea8609c5...), 2026-12-28: together 3.4 % (2.5 to 4.6) at 5 %, but the kind with a volatility "
                  "shift 9.5 % (5.8 to 14.4), above its bound of 12 %: not accepted, the confirmation is exploratory",
    "measured_for": "the operational profile of scripts/auto_search_calibration_v3.json on invented markets (calibration-markets-v2): "
                    "11,328 confirmation bars, 5 candidates, 128 blocks, 1,999 draws, 50 trades, the costs of scripts/auto_search.py, "
                    "8 rounds of search",
    "not_established_for": "other numbers of candidates, other lengths, searches longer than 8 rounds (scripts/auto_search.py runs 60), "
                           "and real markets: there the confirmation is exploratory",
    "known_bias": "the search time both chooses the candidates and gives the market's mean; where volatility changes, a rule whose "
                  "exposure leans to calm bars can be chosen with a mean that suits it. A simulation of the independent review found no "
                  "excess (4.0 % and 2.7 % at 5 %), but the acceptance of protocol v3 did: 9.5 % where the volatility shifts",
}


def active_blocks_v1(exposure: Any) -> int:
    """Blocks (axis 1) in which the candidate holds a position, long or short, in any market (axis 0); the sums are signed."""
    import numpy as np

    return int(np.sum(np.any(np.asarray(exposure) != 0, axis=0)))


class AutoSearchError(ValueError):
    """``code`` is one word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# -- the plan ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SearchPlanV1:
    """None of these has a default: each says something about money or about evidence."""

    markets: tuple[tuple[str, str, str | None], ...]  # name, bars hash, funding hash
    synthetic: bool
    start: datetime  # the search reads [start, stop] and nothing else
    stop: datetime
    confirm_start: datetime  # the confirmation reads [confirm_start, confirm_stop] once, never the search
    confirm_stop: datetime
    confirm_after: int  # rounds after which the best of the list are confirmed
    candidates: int  # how many of the best are confirmed together
    confirm_blocks: int
    alpha: Decimal  # what all confirmations on overlapping time may spend together
    costs: CostAssumptionsV1
    cost_stress: Decimal
    risk_percent: Decimal  # of the whole account, on each trade
    minimum_trades: int  # over all markets
    strategies: int  # new ones in a round
    settings: int  # of each strategy
    seed: int
    draws: int

    def __post_init__(self) -> None:
        if not self.markets or not 0 < self.risk_percent * len(self.markets) <= 100 or self.cost_stress < 1:
            raise AutoSearchError("plan_out_of_range")
        if self.minimum_trades < 2 or self.strategies < 2 or self.settings < 1 or self.start >= self.stop:
            raise AutoSearchError("plan_out_of_range")
        if min(self.costs.long_carry_percent_per_year, self.costs.short_carry_percent_per_year) < 0:
            raise AutoSearchError("holding_income_is_not_evidence")
        if self.stop > UNTOUCHED_HOLDOUT_BOUNDARY_V1 or self.confirm_stop > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
            raise AutoSearchError("window_reaches_into_the_untouched_holdout")
        if self.confirm_start < self.stop or self.confirm_start >= self.confirm_stop:
            raise AutoSearchError("confirmation_must_follow_the_search")
        if not 1 <= self.candidates <= BOARD_SIZE_V1 or self.confirm_after < 1 or self.confirm_blocks < 8 or not 0 < self.alpha < 1:
            raise AutoSearchError("plan_out_of_range")

    def payload(self) -> dict[str, Any]:
        """Everything the results depend on; see "What its identity holds". Its hash is :attr:`plan_hash`."""
        from .alpha_hypotheses_v1 import LIBRARY_VERSION_V1
        from .rule_strategy_kernel_v1 import KERNEL_VERSION_V1
        from .search_statistics_v1 import STATISTICS_VERSION_V1, TEST_BLOCKS_V1

        return {"identity": PLAN_IDENTITY_V2,
                "versions": {"search": AUTO_SEARCH_VERSION_V1, "engine": ENGINE_VERSION_V1, "kernel": KERNEL_VERSION_V1,
                             "statistics": STATISTICS_VERSION_V1, "library": LIBRARY_VERSION_V1},
                "space": search_space_v1(_funded(self)), "probes": probes_v1(),
                "judgement": {"reasons": list(REASONS_V1), "board_size": BOARD_SIZE_V1, "same_idea": str(SAME_IDEA_V1), "parts_of_time": PARTS_OF_TIME_V1,
                              "blocks": TEST_BLOCKS_V1, "score": "block-score-of-timing-sums", "best_setting": "highest-score-then-lowest-index"},
                "generation": {"mutate_every": MUTATE_EVERY_V1, "attempts_per_strategy": ATTEMPTS_PER_STRATEGY_V1, "permute_up_to": PERMUTE_UP_TO_V1,
                               "sample_factor": SAMPLE_FACTOR_V1, "when_draws_find_nothing": "every-untried-combination-in-order"},
                "confirmation": self._confirmation(), **self._terms(lambda value: format(value.normalize(), "f"))}

    def _terms(self, number: Callable[[Decimal], str]) -> dict[str, Any]:
        window = (self.start, self.stop) if number is str else (self.start.astimezone(UTC), self.stop.astimezone(UTC))
        return {"markets": [list(market) for market in self.markets], "synthetic": self.synthetic,
                "window": [at.isoformat() for at in window], "costs": self.costs.payload(), "cost_stress": number(self.cost_stress),
                "risk_percent": number(self.risk_percent), "minimum_trades": self.minimum_trades, "strategies": self.strategies,
                "settings": self.settings, "seed": self.seed, "draws": self.draws}

    def _confirmation(self) -> dict[str, Any]:
        from .search_statistics_v1 import STATISTICS_VERSION_V1

        return {"window": [at.astimezone(UTC).isoformat() for at in (self.confirm_start, self.confirm_stop)], "after_round": self.confirm_after, "candidates": self.candidates,
                "blocks": self.confirm_blocks, "alpha": format(self.alpha.normalize(), "f"), "test": f"{STATISTICS_VERSION_V1}:studentized-max-t",
                "level": "alpha/(k(k+1)) for the k-th confirmation on overlapping time of these markets", "passes": "adjusted-p-at-level-and-profit-at-both-costs"}

    def legacy_payload_v1(self) -> dict[str, Any]:
        """The identity the first plans had: version words instead of parts. Kept to recognise their files, never to resume them."""
        from .alpha_hypotheses_v1 import LIBRARY_VERSION_V1
        from .rule_strategy_kernel_v1 import KERNEL_VERSION_V1
        from .search_statistics_v1 import STATISTICS_VERSION_V1

        return {"versions": [AUTO_SEARCH_VERSION_V1, ENGINE_VERSION_V1, KERNEL_VERSION_V1, STATISTICS_VERSION_V1, LIBRARY_VERSION_V1], **self._terms(str)}

    @property
    def plan_hash(self) -> str:
        return identity_hash_v1(self.payload())

    @property
    def legacy_plan_hash_v1(self) -> str:
        return identity_hash_v1(self.legacy_payload_v1())


# -- making strategies -------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GenesV1:
    signal: str
    second: str  # another signal that must agree, or none
    condition: str
    exit: str
    direction: str
    pace: int

    @property
    def key(self) -> str:
        return ".".join(str(part) for part in astuple(self))


def _parts(funded: bool) -> tuple[dict[str, PartV1], dict[str, PartV1]]:
    """Signals and conditions. Those that read the funding need markets that have one."""
    from .alpha_hypotheses_v1 import (
        CONDITIONS_V1,
        FUNDING_CONDITIONS_V1,
        FUNDING_SIGNALS_V1,
        MORE_SIGNALS_V1,
        SIGNALS_V1,
    )

    signals, conditions = {**SIGNALS_V1, **MORE_SIGNALS_V1}, dict(CONDITIONS_V1)
    return ({**signals, **FUNDING_SIGNALS_V1}, {**conditions, **FUNDING_CONDITIONS_V1}) if funded else (signals, conditions)


def _choices(funded: bool = True) -> dict[str, tuple[Any, ...]]:
    from .alpha_hypotheses_v1 import DIRECTIONS_V1

    signals, conditions = (tuple(parts) for parts in _parts(funded))
    return {"signal": signals, "second": (NONE_V1, *signals), "condition": conditions,
            "exit": ("signal", "trailing", "time", "target"), "direction": DIRECTIONS_V1, "pace": PACES_V1}


def express_v1(genes: GenesV1, *, risk_percent_of_part: Decimal) -> HypothesisV1 | None:
    """The strategy of these genes with its settings, or ``None`` when they do not make one."""
    from .alpha_hypotheses_v1 import EXITS_V1, PartV1, assemble_v1

    signals, conditions = _parts(funded=True)
    if genes.second == genes.signal or (genes.direction == "both" and {"weekday", "hour"} & {genes.signal, genes.second}):
        return None  # both sides at the same time cancel each other

    def paced(part: PartV1) -> PartV1 | None:
        """Every length times the pace. Lengths that look back too far fall away, and so does the part if none is left."""
        parameters = {}
        for name, use in part.parameters.items():
            values = use["values"]
            if name.endswith("_length") or name == "hold":
                values = [str(int(value) * genes.pace) for value in values if name == "hold" or int(value) * genes.pace <= _LONGEST]
            if not values:
                return None
            parameters[name] = {**use, "values": values}
        features = {}
        for name, use in part.features.items():
            fixed = {key: str(int(value) * genes.pace) for key, value in use.items() if key != "kind" and not value.startswith("$")}
            if any(int(value) > _LONGEST for value in fixed.values()):
                return None
            features[name] = {**use, **fixed}
        return replace(part, parameters=parameters, features=features)

    target = PartV1("Out at a profit that is a fixed distance away.", parameters={"target": {"type": "decimal", "values": ["3", "5", "8", "12", "20", "30"]}},
                    exits={"take_profit_percent": "$target"})
    stop = PartV1("Every trade has a stop.", parameters={"stop": {"type": "decimal", "values": list(STOPS_V1)}}, exits={"stop_loss_percent": "$stop"})
    second = () if genes.second == NONE_V1 else (paced(signals[genes.second]),)
    entry, leave, *filters = (paced(part) for part in (signals[genes.signal], target if genes.exit == "target" else replace(EXITS_V1[genes.exit], reason=_LEAVES[genes.exit]),
                                                       conditions[genes.condition]))
    wanted = [entry, leave, *filters, *second]
    if any(part is None for part in wanted):
        return None
    parts = [part for part in wanted if part is not None]
    try:
        return assemble_v1(genes.key, parts[0], parts[2:], (parts[1], stop), genes.direction, cooldown=_COOLDOWN,
                           sizing={"kind": "risk", "risk_percent": format(risk_percent_of_part, "f"), "max_fraction": "1"})
    except RuleStrategyRefused:  # for example a channel to leave by that is never shorter than the one to enter by
        return None


def _rng(plan: SearchPlanV1, *words: object) -> Any:
    import numpy as np

    text = "|".join(str(word) for word in (plan.seed, *words))
    return np.random.default_rng(int.from_bytes(sha256(text.encode()).digest()[:8], "big"))


def _funded(plan: SearchPlanV1) -> bool:
    return all(funding for _, _, funding in plan.markets)


def _untried(plan: SearchPlanV1, known: Callable[[str], bool]) -> Iterator[tuple[GenesV1, HypothesisV1]]:
    """Every combination of the parts that makes a strategy and was never tried, one by one."""
    risk = plan.risk_percent * len(plan.markets)
    for values in product(*_choices(_funded(plan)).values()):
        genes = GenesV1(*values)
        if not known(genes.key) and (found := express_v1(genes, risk_percent_of_part=risk)) is not None:
            yield genes, found


def _make(plan: SearchPlanV1, number: int, board: Sequence[Mapping[str, Any]], known: Callable[[str], bool]) -> Iterator[tuple[GenesV1, HypothesisV1]]:
    """Up to ``plan.strategies`` new ones, drawn at random. None or few of them do not mean that no combination is left."""
    choices, rng, seen = _choices(_funded(plan)), _rng(plan, "make", number), set[str]()
    risk = plan.risk_percent * len(plan.markets)
    made = 0
    for attempt in range(plan.strategies * ATTEMPTS_PER_STRATEGY_V1):
        if made == plan.strategies:
            return
        genes = {name: options[int(rng.integers(len(options)))] for name, options in choices.items()}
        if board and attempt % MUTATE_EVERY_V1:
            parent, changed = board[int(rng.integers(len(board)))]["genes"], list(choices)[int(rng.integers(len(choices)))]
            genes = {**parent, changed: genes[changed]}
        new = GenesV1(**genes)
        if new.key in seen or known(new.key):
            continue
        seen.add(new.key)
        found = express_v1(new, risk_percent_of_part=risk)
        if found is not None:
            made += 1
            yield new, found


# -- what an identity holds -------------------------------------------------------------------------------------------


@cache
def search_space_v1(funded: bool) -> dict[str, Any]:
    """Every combination of the parts, with the hash of the strategy it makes or the word that it makes none.

    The strategies are made with a risk of 1 % of a part; the risk itself is a term of the plan. Takes some seconds, once.
    """
    digest, made, combinations = sha256(), 0, 0
    for values in product(*_choices(funded).values()):
        genes, combinations = GenesV1(*values), combinations + 1
        found = express_v1(genes, risk_percent_of_part=Decimal(1))
        made += found is not None
        digest.update(f"{genes.key}={'-' if found is None else found.strategy.content_hash}\n".encode())  # the reason is a description
    return {"funded": funded, "combinations": combinations, "strategies": made, "hash": digest.hexdigest()}


PROBE_START_V1: Final = 1_700  # the first bar of the probe window, after the longest look back; its 2,400 bars are invented


def probe_genes_v1() -> tuple[GenesV1, ...]:
    """Strategies that together use every signal, condition, way out and direction, each of which trades on the probe markets."""
    return (GenesV1("trend", NONE_V1, "always", "signal", "long", 1), GenesV1("momentum", NONE_V1, "with_the_trend", "signal", "short", 1),
            GenesV1("breakout", NONE_V1, "calm", "target", "both", 1), GenesV1("reversion", NONE_V1, "restless", "time", "both", 1),
            GenesV1("pullback", NONE_V1, "straight", "signal", "long", 1), GenesV1("weekday", NONE_V1, "heavy_volume", "time", "short", 1),
            GenesV1("hour", NONE_V1, "cheap_to_hold", "time", "long", 1), GenesV1("crowded", NONE_V1, "always", "trailing", "both", 1),
            GenesV1("eager", NONE_V1, "with_the_trend", "target", "short", 1), GenesV1("breakout", "momentum", "calm", "trailing", "long", 2))


def _probe_markets() -> tuple[Any, list[TrialMarketV1]]:
    from .fixed_rule_trial_v1 import TrialMarketV1
    from .funding_series_v1 import funding_series_v1
    from .synthetic_markets_v1 import synthetic_market_v1

    markets = []
    for seed in (20261227, 20261228):
        bars = synthetic_market_v1(seed=seed, bars=2_400, step_seconds=3600, volatility=0.006, drift=0.0, persistence=0.2)
        funding = funding_series_v1([(bars.open_at[0] + timedelta(hours=8 * k), Decimal((k * k * 37 + seed) % 23 - 9) / 100_000, Decimal(100), 28_800)
                                     for k in range(bars.size // 8 + 1)])
        markets.append(TrialMarketV1(f"P{seed % 10}", invented_marks_v1(bars), funding))
    return markets[0].bars, markets


def _rounded(values: Any) -> list[str]:
    """Figures to a fixed step, so that a tiny difference of adding order almost never shows."""
    import numpy as np

    return [format(round(float(value), 8) + 0.0, ".8f") if np.isfinite(value) else str(float(value)) for value in np.ravel(values)]


@cache
def probes_v1() -> dict[str, str]:
    """What the drawing, the sampling of settings, the kernel, the exact engine, the test of luck and the judgement give on fixed
    input. A change of their behaviour that kept its version word changes one of these hashes."""
    import numpy as np

    from .alpha_discovery_v1 import bars_hash_v1
    from .rule_strategy_kernel_v1 import RuleKernelV1
    from .search_statistics_v1 import MaxTestV1, block_score_v1, timing_sums_v1

    def hashed(value: Any) -> str:
        return sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()

    bars, markets = _probe_markets()
    costs = CostAssumptionsV1(Decimal("0.05"), Decimal("0.01"), Decimal("0.02"), Decimal(0), Decimal(0))
    plan = SearchPlanV1(tuple((m.name, bars_hash_v1(m.bars), m.funding.content_hash) for m in markets if m.funding), True, bars.open_at[PROBE_START_V1],
                        bars.close_at[-1], bars.close_at[-1] + timedelta(hours=1), bars.close_at[-1] + timedelta(hours=2), 1, 1, 8, Decimal("0.1"),
                        costs, Decimal(2), Decimal("0.5"), 2, 4, 6, 1, 99)
    genes = probe_genes_v1()
    board = [{"genes": {name: getattr(one, name) for name in _choices()}} for one in genes[:2]]
    drawn = [found.key for found, _ in _make(plan, 3, board, lambda key: key.startswith("hour"))]
    untried = [found.key for found, _ in islice(_untried(plan, lambda key: not key.startswith("eager.")), 40)]
    bench = _Bench(plan, markets)
    kernel, market = RuleKernelV1(bench.markets[0].bars), bench.markets[0]
    start, stop = bench.spans[0]
    rows, sampled, exact, judged, listed = [], [], [], list[Any](), list[dict[str, Any]]()
    maxima = np.full(plan.draws, -np.inf)
    for number, one in enumerate(genes):
        found = express_v1(one, risk_percent_of_part=Decimal(1))
        assert found is not None  # nosec B101 - fixed genes that make a strategy
        indices = settings_of_v1(plan, found.strategy)
        sampled.append([int(index) for index in indices])
        result = kernel.evaluate_points(found.strategy, indices, costs, start=start, stop=stop, blocks=8, funding=market.funding)
        sums = timing_sums_v1(result.block_sums, result.block_exposure, bench.given[0])
        rows.append({"trades": [int(value) for value in result.trades], "ruined": [bool(value) for value in result.ruined],
                     "net": _rounded(result.net_return), "sums": _rounded(sums), "score": _rounded(block_score_v1(sums))})
        point = found.strategy.point_at(int(indices[int(np.argmax(result.trades))]))
        run = run_rule_strategy_v1(market.bars, _fixed(found.strategy, point).resolve({}), costs, capital=Decimal(1), start=start, stop=stop,
                                   funding=market.funding)
        exact.append([str(run.equity[-1]), len(run.trades), [str(trade.net) for trade in run.trades]])
        best = bench.search(found, maxima)
        judged.append([best.reason, best.score, best.settings, None if best.point is None else dict(best.point),
                       best.reason or _offer_v1(listed, one, found, best, number)])
    judged.append([[row["strategy_hash"], bench.exact(parse_rule_strategy_v1(row["document"]))] for row in listed])
    judged.append([alike_v1([1, 2, 3, 4, 5], [1, 3, 2, 5, 4]), alike_v1([1, 2, 3, 4, 5], [1, 2, 3, 5, 4]), bench.dear.payload(), _rounded(maxima)])
    test, sums = MaxTestV1(seed=5, draws=99, blocks=8), np.asarray([[float(k % 5) - 2 + j / 8 for j in range(3)] for k in range(8)])
    statistics = {"maxima": _rounded(test.maxima(sums)), "p": _rounded(test.p_values(np.array([0.5, 1.5]), test.maxima(sums)))}
    return {"generation": hashed([drawn, untried]), "settings": hashed(sampled), "engine": hashed(exact), "kernel": hashed(rows),
            "statistics": hashed(statistics), "judgement": hashed(judged)}


# -- testing them ------------------------------------------------------------------------------------------------------


def settings_of_v1(plan: SearchPlanV1, strategy: RuleStrategyV1) -> Any:
    """The settings of a strategy that a plan tests: a random sample that depends on the plan's seed and the strategy alone."""
    import numpy as np

    from .rule_strategy_kernel_v1 import admissible_indices_v1

    rng, size = _rng(plan, "settings", strategy.content_hash), strategy.cardinality
    # More are drawn than needed, because some break a constraint.
    drawn = rng.permutation(size) if size <= PERMUTE_UP_TO_V1 else np.unique(rng.integers(size, size=plan.settings * SAMPLE_FACTOR_V1))
    return admissible_indices_v1(strategy, rng.permutation(drawn).astype(np.int64))[:plan.settings]


@dataclass(frozen=True, slots=True)
class _Best:
    """The best setting of one strategy, or the reason why there is none."""

    reason: str | None
    score: float | None
    settings: int
    strategy: RuleStrategyV1 | None = None
    point: Mapping[str, str] | None = None
    sums: Any = None


def _fixed(strategy: RuleStrategyV1, point: Mapping[str, str]) -> RuleStrategyV1:
    """The strategy with one setting written into it."""

    def put(raw: Any) -> Any:
        if isinstance(raw, dict):
            return {key: put(value) for key, value in raw.items()}
        if isinstance(raw, list):
            return [put(value) for value in raw]
        return point[raw[1:]] if isinstance(raw, str) and raw.startswith("$") else raw

    return parse_rule_strategy_v1({**put(strategy.canonical_document()), "parameters": {}, "constraints": []})


class _Bench:
    """The markets, ready to be tested on."""

    def __init__(self, plan: SearchPlanV1, markets: Sequence[TrialMarketV1], window: tuple[datetime, datetime] | None = None) -> None:
        """``window``: the time to test on; the search's own when none is given."""
        from .alpha_discovery_v1 import bars_hash_v1, market_mean_v1, scaled_costs_v1
        from .rule_strategy_kernel_v1 import RuleKernelV1
        from .search_statistics_v1 import MaxTestV1

        given = tuple((m.name, bars_hash_v1(m.bars), None if m.funding is None else m.funding.content_hash) for m in markets)
        if given != plan.markets:
            raise AutoSearchError("markets_are_not_the_planned_ones")
        # The plan names the bars as they were recorded; the rules may also read the funding that was paid in them.
        markets = tuple(m if m.funding is None else replace(m, bars=with_funding_v1(m.bars, m.funding)) for m in markets)
        self.plan, self.markets, self.spans = plan, markets, []
        for market in markets:
            try:
                first, last = window or (plan.start, plan.stop)
                start, stop = market.bars.open_at.index(first), market.bars.close_at.index(last) + 1
            except ValueError:
                raise AutoSearchError("window_does_not_fit_the_bars") from None
            if start <= _LONGEST:
                raise AutoSearchError("too_few_bars_before_the_window")
            if market.funding is not None:
                if market.funding.at[-1] > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
                    raise AutoSearchError("funding_reaches_into_the_untouched_holdout")
                check_funding_v1(market.bars, plan.costs, market.funding, start, stop)
            self.spans.append((start, stop))
        if len({m.bars.open_at[a:b] for m, (a, b) in zip(markets, self.spans, strict=True)}) != 1:
            raise AutoSearchError("markets_do_not_share_their_bars")
        self.kernels = [RuleKernelV1(market.bars) for market in markets]
        self.given = [market_mean_v1(kernel, plan.costs, m.funding, *span) for kernel, m, span in zip(self.kernels, markets, self.spans, strict=True)]
        self.dear = scaled_costs_v1(plan.costs, plan.cost_stress)
        self.test = MaxTestV1(seed=plan.seed, draws=plan.draws)

    def forget(self) -> None:
        """Drop the feature lines of a round; every round needs others."""
        for kernel in self.kernels:
            kernel._lines.clear()

    def search(self, found: HypothesisV1, maxima: Any) -> _Best:
        """Raises ``maxima`` in place by everything that was tried here."""
        import numpy as np

        from .search_statistics_v1 import TEST_BLOCKS_V1, block_score_v1, timing_sums_v1

        plan, strategy = self.plan, found.strategy
        indices = settings_of_v1(plan, strategy)

        def run(points: Any, costs: CostAssumptionsV1) -> list[Any]:
            return [kernel.evaluate_points(strategy, points, costs, start=start, stop=stop, blocks=TEST_BLOCKS_V1, funding=market.funding)
                    for kernel, market, (start, stop) in zip(self.kernels, self.markets, self.spans, strict=True)]

        if indices.size == 0:
            return _Best("TOO_FEW_TRADES", None, 0)
        results = run(indices, plan.costs)
        fit = (np.sum([r.trades for r in results], axis=0) >= plan.minimum_trades) & ~np.any([r.ruined for r in results], axis=0)
        if not fit.any():
            return _Best("TOO_FEW_TRADES", None, int(indices.size))
        sums = np.mean([timing_sums_v1(r.block_sums, r.block_exposure, given) for r, given in zip(results, self.given, strict=True)], axis=0)[:, fit]
        np.maximum(maxima, self.test.maxima(sums), out=maxima)
        scores = block_score_v1(sums)
        at = int(np.lexsort((indices[fit], -scores))[0])
        score, line, net = float(scores[at]), sums[:, at], np.array([r.net_return[fit][at] for r in results])
        if score <= 0:
            return _Best("NO_EDGE", round(score, 6) if np.isfinite(score) else None, int(indices.size))
        dear = run(indices[fit][at:at + 1], self.dear)
        reason = next((name for name, failed in (
            ("NO_PROFIT_AFTER_COSTS", net.mean() <= 0 or np.mean([r.net_return[0] for r in dear]) <= 0),
            ("ONE_MARKET_ONLY", (net > 0).sum() < min(2, len(net))),
            ("ONE_PERIOD_ONLY", (line.reshape(PARTS_OF_TIME_V1, -1).sum(axis=1) > 0).sum() < PARTS_OF_TIME_V1 - 1)) if failed), None)
        return _Best(reason, round(score, 6), int(indices.size), strategy, strategy.point_at(int(indices[fit][at])), line)

    def exact(self, fixed: RuleStrategyV1) -> dict[str, Any]:
        """The figures that are shown, by the exact engine; one account, an equal part for each market."""
        resolved, part = fixed.resolve({}), Decimal(1) / len(self.markets)
        books, rows, dear = [], [], Decimal(0)
        for market, (start, stop) in zip(self.markets, self.spans, strict=True):
            lines: dict[Any, Any] = {}
            run, stressed = (run_rule_strategy_v1(market.bars, resolved, costs, capital=part, start=start, stop=stop, lines=lines, funding=market.funding)
                             for costs in (self.plan.costs, self.dear))
            books.append([*run.equity, *[Decimal(0)] * (stop - start - len(run.equity))])
            dear += Decimal(0) if stressed.ruined else stressed.equity[-1]
            rows.append({"market": market.name, "net_return": shown_v1(books[-1][-1] / part - 1), "trades": len(run.trades),
                         "wins": sum(trade.net > 0 for trade in run.trades)})
        together = [sum(values, Decimal(0)) for values in zip(*books, strict=True)]
        best, fall = Decimal(1), Decimal(0)
        for value in together:
            best = max(best, value)
            fall = max(fall, 1 - value / best)
        closes = self.markets[0].bars.close_at[self.spans[0][0]:self.spans[0][1]]
        years: dict[int, Decimal] = {}
        for close, value in zip(closes, together, strict=True):
            years[close.year] = value
        before, by_year = Decimal(1), []
        for year, value in years.items():
            by_year.append({"year": year, "net_return": shown_v1(value / before - 1 if before else Decimal(0))})
            before = value
        return {"net_return": shown_v1(together[-1] - 1), "with_higher_costs": shown_v1(dear - 1), "max_drawdown": shown_v1(fall),
                "trades": sum(row["trades"] for row in rows), "markets": rows, "years": by_year}


def shown_v1(value: Decimal) -> str:
    return format(value.quantize(Decimal("1E-6")), "f")


def alike_v1(one: Sequence[float], other: Sequence[float]) -> bool:
    import numpy as np

    return bool(np.corrcoef(one, other)[0, 1] > SAME_IDEA_V1)


def _offer_v1(board: list[dict[str, Any]], genes: GenesV1, found: HypothesisV1, best: _Best, number: int) -> str:
    """Puts a strategy on the list of the best, or says why not."""
    assert best.score is not None and best.strategy is not None and best.point is not None  # nosec B101 - it has no reason against it
    line = [float(value) for value in best.sums]
    if any(row["score"] >= best.score and alike_v1(row["line"], line) for row in board):
        return "TOO_SIMILAR"
    kept = [row for row in board if not alike_v1(row["line"], line)]
    if len(kept) >= BOARD_SIZE_V1 and kept[-1]["score"] >= best.score:
        return "NOT_AMONG_THE_BEST"
    fixed = _fixed(best.strategy, best.point)
    document = fixed.document
    kept.append({
        "strategy_hash": fixed.content_hash, "genes": {name: getattr(genes, name) for name in _choices()}, "found_in_round": number, "score": best.score,
        "line": line, "reason_to_expect_it": found.reason, "document": fixed.canonical_document(),
        "rules": {name: describe_rule_v1(document, document[name]) for name in ("long_entry", "long_exit", "short_entry", "short_exit") if document[name] is not None},
        "exits": {name: value for name, value in document["exits"].items() if value is not None}, "result": None, "evaluations": []})
    kept.sort(key=lambda row: (-row["score"], row["strategy_hash"]))
    board[:] = kept[:BOARD_SIZE_V1]
    return "LISTED"


# -- the store ---------------------------------------------------------------------------------------------------------


class AutoSearchStoreV1:
    """One file for each plan. Nothing in it is ever deleted; only the list of the best changes."""

    def __init__(self, root: Path, plan: SearchPlanV1) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root, self.plan, self.path = root, plan, root / f"search-{plan.plan_hash[:16]}.sqlite"
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS plan (plan_hash TEXT PRIMARY KEY, document TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS tried (key TEXT PRIMARY KEY, round INTEGER NOT NULL, settings INTEGER NOT NULL, score REAL, outcome TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS round (number INTEGER PRIMARY KEY, finished_at TEXT NOT NULL, strategies INTEGER NOT NULL, "
                       "settings INTEGER NOT NULL, listed INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK (id = 1), board TEXT NOT NULL, maxima BLOB NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS confirmation (id INTEGER PRIMARY KEY CHECK (id = 1), document TEXT NOT NULL)")
            document = json.dumps(plan.payload(), sort_keys=True)
            stored = db.execute("SELECT plan_hash, document FROM plan").fetchall()
            if stored and stored != [(plan.plan_hash, document)]:
                raise AutoSearchError("plan_conflict")  # another plan, or a file that was changed: never resumed
            db.execute("INSERT OR IGNORE INTO plan (plan_hash, document) VALUES (?, ?)", (plan.plan_hash, document))

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """Everything inside is stored together, or nothing."""
        with closing(sqlite3.connect(self.path, timeout=60)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def state(self) -> tuple[int, list[dict[str, Any]], Any]:
        """The last finished round, the list, and the luck of everything tried so far."""
        import numpy as np

        with self._open() as db:
            last = db.execute("SELECT COALESCE(MAX(number), 0) FROM round").fetchone()[0]
            row = db.execute("SELECT board, maxima FROM state WHERE id = 1").fetchone()
        if row is None:
            return last, [], np.full(self.plan.draws, -np.inf)
        return last, json.loads(row[0]), np.load(io.BytesIO(row[1]), allow_pickle=False)

    def keys(self) -> frozenset[str]:
        """Every combination that was ever tried."""
        with self._open() as db:
            return frozenset(key for key, in db.execute("SELECT key FROM tried"))

    def finish(self, number: int, now: datetime, tried: Sequence[tuple[str, int, float | None, str]], board: Sequence[Mapping[str, Any]], maxima: Any) -> None:
        with self._open() as db:
            # A second process that finished the same round first makes this fail, and nothing is stored twice.
            db.execute("INSERT INTO round (number, finished_at, strategies, settings, listed) VALUES (?, ?, ?, ?, ?)",
                       (number, now.astimezone(UTC).isoformat(timespec="seconds"), len(tried), sum(row[1] for row in tried), sum(row[3] == "LISTED" for row in tried)))
            db.executemany("INSERT INTO tried (key, round, settings, score, outcome) VALUES (?, ?, ?, ?, ?)",
                           [(key, number, settings, score, outcome) for key, settings, score, outcome in tried])
            self._put(db, board, maxima)

    def confirmation(self) -> dict[str, Any] | None:
        with self._open() as db:
            row = db.execute("SELECT document FROM confirmation WHERE id = 1").fetchone()
        return None if row is None else dict(json.loads(row[0]))

    def confirm(self, document: Mapping[str, Any]) -> dict[str, Any]:
        """Store the one confirmation; a second one is refused, and the first stays."""
        with self._open() as db:
            if db.execute("SELECT 1 FROM confirmation WHERE id = 1").fetchone() is not None:
                raise AutoSearchError("confirmation_already_made")
            db.execute("INSERT INTO confirmation (id, document) VALUES (1, ?)", (json.dumps(dict(document), sort_keys=True),))
        return dict(document)

    def save(self, board: Sequence[Mapping[str, Any]], maxima: Any) -> None:
        with self._open() as db:
            self._put(db, board, maxima)

    @staticmethod
    def _put(db: sqlite3.Connection, board: Sequence[Mapping[str, Any]], maxima: Any) -> None:
        import numpy as np

        buffer = io.BytesIO()
        np.save(buffer, maxima, allow_pickle=False)
        db.execute("INSERT INTO state (id, board, maxima) VALUES (1, ?, ?) ON CONFLICT (id) DO UPDATE SET board = excluded.board, maxima = excluded.maxima",
                   (json.dumps(list(board), sort_keys=True), buffer.getvalue()))

    def history(self) -> dict[str, Any]:
        with self._open() as db:
            rounds = db.execute("SELECT number, finished_at, strategies, settings, listed FROM round ORDER BY number DESC LIMIT ?", (_LAST_ROUNDS,)).fetchall()
            count, strategies, settings, first = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(strategies), 0), COALESCE(SUM(settings), 0), MIN(finished_at) FROM round").fetchone()
            outcomes = dict(db.execute("SELECT outcome, COUNT(*) FROM tried GROUP BY outcome").fetchall())
        return {"rounds": count, "strategies": strategies, "settings": settings, "since": first, "outcomes": outcomes,
                "last_rounds": [dict(zip(("number", "finished_at", "strategies", "settings", "listed"), row, strict=True)) for row in rounds]}

    def rounds(self) -> list[tuple[int, int]]:
        """Every finished round with the settings it tried."""
        with self._open() as db:
            return [(int(number), int(settings)) for number, settings in db.execute("SELECT number, settings FROM round ORDER BY number")]

    def settings_elsewhere(self) -> int:
        """Settings that searches with other terms tried in this folder. The chance of luck of this search leaves them out."""
        return sum(other["settings"] or 0 for other in searches_in_folder_v1(self.root) if other["file"] != self.path.name)


def searches_in_folder_v1(root: Path) -> list[dict[str, Any]]:
    """Every search file of a folder with the identity its plan has: ``COMPLETE_V2`` (with its corrected confirmation),
    ``COMPLETE_CONFIRMED_V3`` (``auto-search-plan-v3``: the confirmation of 2026-12-27 before its correction), ``COMPLETE_UNCONFIRMED``
    (``auto-search-plan-v2``: whole identity, no confirmation), ``INCOMPLETE_V1`` (version words only) or
    ``UNREADABLE``. Nothing is opened for writing; a damaged file is named, not skipped in silence. A file that a crash left with a
    write to undo (a ``-journal`` next to it) cannot be read without writing, so it is ``UNREADABLE`` too and its tries are not
    counted until the search that owns it is opened again."""
    found = []
    for path in sorted(root.glob("search-*.sqlite")):
        row: dict[str, Any] = {"file": path.name, "identity": "UNREADABLE", "plan_hash": None, "rounds": None, "strategies": None, "settings": None,
                               "window": None, "markets": None}
        with suppress(sqlite3.DatabaseError, ValueError, TypeError, KeyError), closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=60)) as db:
            plan_hash, document = db.execute("SELECT plan_hash, document FROM plan").fetchone()
            payload = json.loads(document)
            if not isinstance(payload, dict):
                raise TypeError("the plan is not a document")
            rounds, strategies, settings = db.execute("SELECT COUNT(*), COALESCE(SUM(strategies), 0), COALESCE(SUM(settings), 0) FROM round").fetchone()
            identity = {PLAN_IDENTITY_V2: "COMPLETE_V2", PLAN_IDENTITY_CONFIRMED_V3: "COMPLETE_CONFIRMED_V3",
                        PLAN_IDENTITY_UNCONFIRMED: "COMPLETE_UNCONFIRMED"}.get(str(payload.get("identity")), "INCOMPLETE_V1")
            row.update(identity=identity, plan_hash=plan_hash,
                       rounds=int(rounds), strategies=int(strategies), settings=int(settings), window=payload["window"],
                       markets=[market[0] for market in payload["markets"]])
        found.append(row)
    return found


# -- a round -----------------------------------------------------------------------------------------------------------


def unknown_use_v1(plan: SearchPlanV1) -> int | None:
    """Without a register of earlier research nobody can say that the confirmation time was never used: it is not independent."""
    return None


class AutoSearchV1:
    def __init__(self, plan: SearchPlanV1, markets: Sequence[TrialMarketV1], root: Path, *, rulebooks: Sequence[PropFirmRulebookV1] = (),
                 days: int = 120, every: int = 30, details: int = 2, open_confirmation: Callable[[SearchPlanV1], int | None] = unknown_use_v1) -> None:
        """``rulebooks``: what the best of the list would have done under the rules of an evaluation; a description, never a gate.

        The exact figures and the evaluations take long, so a round makes them for ``details`` strategies, the best without them first.
        ``open_confirmation`` records that the confirmation time is looked at and returns which use of that time this is, counted over
        all research on the same markets, or ``None`` when that cannot be known. It is called once, just before the look.
        """
        self.plan, self.bench, self.store = plan, _Bench(plan, markets), AutoSearchStoreV1(root, plan)
        self.markets = tuple(markets)
        self.rulebooks, self.days, self.every, self.details = tuple(rulebooks), days, every, details
        self.open_confirmation = open_confirmation
        _Bench(plan, markets, (plan.confirm_start, plan.confirm_stop))  # a confirmation time that does not fit is refused at once

    def round(self, now: Callable[[], datetime]) -> dict[str, Any] | None:
        """One whole round; returns the new report, which is also written next to the store.

        ``None``: every combination was tried and every strategy of the list has its figures, so nothing is left to do.
        That is only ever said after all combinations were gone through, not because the random draws found nothing new.
        """
        last, board, maxima = self.store.state()
        tried: list[tuple[str, int, float | None, str]] = []
        known = self.store.keys().__contains__
        # The draws of a round depend on its number, so a round that drew nothing new would draw nothing new for ever.
        made = list(_make(self.plan, last + 1, board, known)) or list(islice(_untried(self.plan, known), self.plan.strategies))
        if not made:
            if new := self._describe(board):
                self.store.save(board, maxima)
            if self.store.confirmation() is None and last:  # everything was tried before the round of the confirmation
                self.confirm(now())
                new = new or 1
            report = write_checked_v1(self.store.root / REPORT_NAME_V1, self.report(now(), complete=True))
            return report if new else None
        for genes, found in made:
            best = self.bench.search(found, maxima)
            outcome = best.reason or _offer_v1(board, genes, found, best, last + 1)
            tried.append((genes.key, best.settings, best.score, outcome))
        self.bench.forget()
        self._describe(board)
        self.store.finish(last + 1, now(), tried, board, maxima)
        if last + 1 >= self.plan.confirm_after and self.store.confirmation() is None:
            self.confirm(now())
        return write_checked_v1(self.store.root / REPORT_NAME_V1, self.report(now()))

    def confirm(self, now: datetime) -> dict[str, Any]:
        """The one look at the confirmation time: the best of the list as it stands, all together, by a test that the search never saw.

        The candidates were chosen on the search's time alone, so their results here cannot have shaped them; that is what makes this
        test keep its level however the search learned. Stored once and never made again, so a second look cannot happen in silence.
        """
        import numpy as np

        from .alpha_discovery_v1 import level_v1, market_moves_v1
        from .search_statistics_v1 import TwoWindowMaxTestV1

        if (stored := self.store.confirmation()) is not None:
            return stored
        _, board, _ = self.store.state()
        plan, rows = self.plan, sorted(board, key=lambda row: (-row["score"], row["strategy_hash"]))[:self.plan.candidates]
        ordinal = self.open_confirmation(plan)
        bench = _Bench(plan, self.markets, (plan.confirm_start, plan.confirm_stop))
        # The market's mean comes from the search time, drawn again in its own blocks (TwoWindowMaxTestV1): taken over the
        # confirmation time itself it holds that time's own moves, which tilts the test by type of rule; taken from the search time
        # as a fixed number, its error is left out and a rule mostly in the market passes on a chance difference of two means.
        earlier = np.array([[part.sum() for part in np.array_split(market_moves_v1(kernel, plan.costs, market.funding, start, stop), plan.confirm_blocks)]
                            for kernel, market, (start, stop) in zip(self.bench.kernels, self.bench.markets, self.bench.spans, strict=True)])
        earlier_bars = self.bench.spans[0][1] - self.bench.spans[0][0]
        returns, exposures = [], []
        figures = []
        for row in rows:
            fixed = parse_rule_strategy_v1(row["document"])
            point: Any = np.zeros(1, dtype=np.int64)
            runs = [kernel.evaluate_points(fixed, point, costs, start=start, stop=stop, blocks=plan.confirm_blocks, funding=market.funding)
                    for costs in (plan.costs, bench.dear) for kernel, market, (start, stop) in zip(bench.kernels, bench.markets, bench.spans, strict=True)]
            own, dear = runs[:len(bench.markets)], runs[len(bench.markets):]
            returns.append(np.mean([r.block_sums[:, 0] for r in own], axis=0))
            exposures.append(np.array([r.block_exposure[:, 0] for r in own]))
            trades = int(sum(int(r.trades[0]) for r in own))
            active = active_blocks_v1(np.array([r.block_exposure[:, 0] for r in own]))
            figures.append({"strategy_hash": row["strategy_hash"], "found_in_round": row["found_in_round"], "screening_score": row["score"],
                            "trades": trades, "active_blocks": active,
                            "judgeable": trades >= plan.minimum_trades and active * CONFIRM_ACTIVE_SHARE_V1 >= plan.confirm_blocks,
                            "ruined": bool(any(bool(r.ruined[0]) for r in own)),
                            "net_return": round(float(np.mean([r.net_return[0] for r in own])), 6),
                            "with_higher_costs": round(float(np.mean([r.net_return[0] for r in dear])), 6)})
        bench.forget()
        test = TwoWindowMaxTestV1(seed=int.from_bytes(sha256(f"{plan.seed}|confirm".encode()).digest()[:8], "big"), draws=plan.draws,
                                  blocks=plan.confirm_blocks, earlier_blocks=plan.confirm_blocks)
        given = (np.column_stack(returns), np.stack(exposures, axis=2), earlier, earlier_bars) if returns else None
        adjusted = test.adjusted_p_values(*given) if given is not None else np.array([])
        t_values = test.t_values(*given) if given is not None else np.array([])
        level = None if ordinal is None else level_v1(float(plan.alpha), ordinal)
        for figure, chance, t in zip(figures, adjusted, t_values, strict=True):
            figure.update(adjusted_p_value=round(float(chance), 6), t_value=round(float(t), 6) if np.isfinite(t) else None,
                          passes=bool(level is not None and chance <= level and figure["judgeable"] and not figure["ruined"] and figure["net_return"] > 0
                                      and figure["with_higher_costs"] > 0))
        verdict = ("NO_CANDIDATES" if not figures else "WINDOW_NOT_INDEPENDENT" if level is None else
                   "PASSED_LEVEL" if any(figure["passes"] for figure in figures) else "NOT_BETTER_THAN_LUCK")
        document = {"window": [plan.confirm_start.isoformat(), plan.confirm_stop.isoformat()], "after_round": plan.confirm_after,
                    "made_at": now.astimezone(UTC).isoformat(timespec="seconds"), "use_of_the_time": ordinal, "level": level, "draws": plan.draws,
                    "blocks": plan.confirm_blocks, "family_p_value": round(float(adjusted.min()), 6) if figures else None,
                    "judged_p_value": min((round(float(chance), 6) for figure, chance in zip(figures, adjusted, strict=True) if figure["judgeable"]), default=None),
                    "verdict": verdict,
                    "candidates": figures}
        return self.store.confirm(document)

    def _describe(self, board: Sequence[dict[str, Any]]) -> int:
        """The exact figures of the best that have none yet; returns how many were made. New rules of the simulation count again."""
        from .prop_firm_simulation_v1 import PROP_FIRM_SIMULATION_VERSION_V1 as SIMULATION

        rows = sorted((row for row in board if row["result"] is None or (self.rulebooks and row.get("simulation") != SIMULATION)),
                      key=lambda row: row["result"] is not None)[:self.details]
        for row in rows:
            row["result"] = row["result"] or self.bench.exact(parse_rule_strategy_v1(row["document"]))
            row["evaluations"], row["simulation"] = (self._evaluations(row), SIMULATION) if self.rulebooks else ([], None)
        return len(rows)

    def _evaluations(self, row: Mapping[str, Any]) -> list[dict[str, Any]]:
        from .fixed_rule_evaluation_v1 import evaluate_fixed_rule_v1
        from .fixed_rule_trial_v1 import FixedRuleV1
        from .prop_firm_simulation_v1 import PropFirmSimulationRefused

        rule = FixedRuleV1(row["strategy_hash"][:16], "auto search", parse_rule_strategy_v1(row["document"]))
        try:
            found = evaluate_fixed_rule_v1(rule, self.bench.markets, self.plan.costs, self.rulebooks, window=(self.plan.start, self.plan.stop),
                                           days=self.days, every=self.every)
        except (PropFirmSimulationRefused, RuleStrategyEngineError):
            return []  # a description that cannot be made, for example after a lost account, must not stop the search
        return [{"firm": item["firm"], "program": item["program"], "days": item["days"], "first_days": item["first_days"],
                 "separate_windows": item["separate_windows"], "counts": item["inside_candles"]["counts"]} for item in found]

    def report(self, now: datetime, *, complete: bool = False) -> dict[str, Any]:
        """``complete`` needs the proof that ``_untried`` gives; the report carries its size, so that a reader can check it."""
        import numpy as np

        _, board, maxima = self.store.state()
        rows = []
        for row, chance in zip(board, self.bench.test.p_values(np.array([row["score"] for row in board]), maxima), strict=True):
            rows.append({**{key: value for key, value in row.items() if key != "line"}, "chance_of_luck": round(float(chance), 4)})
        confirmation = self.store.confirmation() or {"verdict": "PENDING", "after_round": self.plan.confirm_after,
                                                     "window": [self.plan.confirm_start.isoformat(), self.plan.confirm_stop.isoformat()]}
        return {"schema": AUTO_SEARCH_VERSION_V1, "plan_hash": self.plan.plan_hash, "plan": self.plan.payload(), "authority": "RESEARCH_ONLY", "promotable": False,
                "screening": SCREENING_V1, "confirmation": confirmation, "confirmation_standing": CONFIRMATION_STANDING_V1,
                  "data": "SYNTHETIC" if self.plan.synthetic else "RECORDED", "made_at": now.astimezone(UTC).isoformat(timespec="seconds"),
                  "plan_identity": PLAN_IDENTITY_V2, "uncounted_settings": self.store.settings_elsewhere(),
                  "other_searches": [row for row in searches_in_folder_v1(self.store.root) if row["file"] != self.store.path.name], "complete": complete, "combinations": prod(len(options) for options in _choices(_funded(self.plan)).values()),
                  **self.store.history(), "board": rows}


def plan_v1(markets: Sequence[TrialMarketV1], **terms: Any) -> SearchPlanV1:
    from .alpha_discovery_v1 import bars_hash_v1

    return SearchPlanV1(tuple((m.name, bars_hash_v1(m.bars), None if m.funding is None else m.funding.content_hash) for m in markets), **terms)


# -- the report --------------------------------------------------------------------------------------------------------


def write_checked_v1(target: Path, body: Mapping[str, Any]) -> dict[str, Any]:
    """Store a report together with its own hash; a reader never sees half of one."""
    report = {name: value for name, value in body.items() if name != "content_hash"}
    report["content_hash"] = sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    part = target.with_name(f"{target.name}.part")
    part.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(part, target)
    return report


def read_checked_v1(source: Path, schema: str, largest: int) -> dict[str, Any] | None:
    """A stored report, or None before the first one. A changed or foreign file is refused."""
    try:
        with source.open("rb") as file:
            raw = file.read(largest + 1)
        report = json.loads(raw) if len(raw) <= largest else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise AutoSearchError("report_unreadable") from error
    if not isinstance(report, dict) or report.get("schema") != schema:
        raise AutoSearchError("report_unreadable")
    body = {key: value for key, value in report.items() if key != "content_hash"}
    if report.get("content_hash") != sha256(json.dumps(body, sort_keys=True).encode()).hexdigest():
        raise AutoSearchError("report_was_altered")
    return report


def read_report_v1(root: Path) -> dict[str, Any] | None:
    return read_checked_v1(root / REPORT_NAME_V1, AUTO_SEARCH_VERSION_V1, _MAX_REPORT)


def write_run_v1(root: Path, state: str, now: datetime, *, problem: str | None = None) -> dict[str, Any]:
    """Say what the program that runs the search is doing, or why it ended."""
    if state not in RUN_STATES_V1 or (state == "FAILED") is (problem is None):
        raise AutoSearchError("run_state_unknown")
    return write_checked_v1(root / RUN_NAME_V1, {"schema": RUN_VERSION_V1, "state": state, "at": now.astimezone(UTC).isoformat(timespec="seconds"), "problem": problem})


def read_run_v1(root: Path, now: datetime) -> dict[str, Any] | None:
    """``None`` for a search of an earlier version, which did not say. A program that was killed cannot say so: work that
    was not heard of for ``SILENT_AFTER_V1`` is shown as ``SILENT``."""
    run = read_checked_v1(root / RUN_NAME_V1, RUN_VERSION_V1, 10_000)
    if run is not None and run["state"] == "WORKING" and now - datetime.fromisoformat(run["at"]) > SILENT_AFTER_V1:
        return {**run, "state": "SILENT"}
    return run


def auto_search_router_v1(*, operator: Callable[..., Any]) -> APIRouter:
    router = APIRouter()

    @router.get("/auto-search")
    def read(request: Request, _: None = Depends(operator)) -> dict[str, Any]:
        from .auto_follow_v1 import read_follow_report_v1

        root: Path | None = request.app.state.auto_search_root
        try:
            report = None if root is None else read_report_v1(root)
            follow = None if root is None else read_follow_report_v1(root)
            run = None if root is None else read_run_v1(root, datetime.now(UTC))
        except AutoSearchError as error:
            raise HTTPException(status_code=503, detail=error.code) from error
        return {"version": AUTO_SEARCH_VERSION_V1, "authority": "RESEARCH_ONLY", "connected": root is not None, "reasons": dict(REASONS_V1), "report": report, "follow": follow,
                "run": run, "run_states": dict(RUN_STATES_V1)}

    return router


__all__ = [
    "AUTO_SEARCH_VERSION_V1",
    "BOARD_SIZE_V1",
    "CONFIRMATION_STANDING_V1",
    "CONFIRM_ACTIVE_SHARE_V1",
    "PLAN_IDENTITY_CONFIRMED_V3",
    "PLAN_IDENTITY_V1",
    "PLAN_IDENTITY_V2",
    "REASONS_V1",
    "REPORT_NAME_V1",
    "RUN_NAME_V1",
    "RUN_STATES_V1",
    "SCREENING_V1",
    "STORE_VARIABLE_V1",
    "AutoSearchError",
    "AutoSearchStoreV1",
    "AutoSearchV1",
    "GenesV1",
    "SearchPlanV1",
    "active_blocks_v1",
    "alike_v1",
    "auto_search_router_v1",
    "express_v1",
    "plan_v1",
    "probes_v1",
    "read_checked_v1",
    "read_report_v1",
    "read_run_v1",
    "search_space_v1",
    "searches_in_folder_v1",
    "settings_of_v1",
    "shown_v1",
    "unknown_use_v1",
    "write_checked_v1",
    "write_run_v1",
]
