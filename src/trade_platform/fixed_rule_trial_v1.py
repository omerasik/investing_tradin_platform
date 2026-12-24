"""A few rules fixed beforehand, judged on several markets together.

``RESEARCH_ONLY``. A campaign (``alpha_discovery_v1``) searches hundreds of thousands of settings on one market, so only a
very strong effect can stand out. Here nothing is searched: every rule has one setting, chosen before the first result,
and must hold over all markets at once. The outcome is a report. It admits, sizes and trades nothing.

Order of events
---------------
1. *Declare.* :class:`TrialV1` fixes rules, markets, windows, costs and gates. Its hash is its identity.
2. *First window.* Every rule runs in the exact engine on every market, each market with an equal part of the money. What
   the market gave to everybody is taken away. The test asks how often the best of these rules would do as well by luck.
3. *Second window*, opened once and only for rules that passed. If none did, it stays closed.

Markets that move together
--------------------------
Three crypto markets are not three independent witnesses. All markets share one grid of bars, their results are averaged
within the same blocks of time, and whole blocks are drawn. A good month in all markets at once therefore counts as one.

The ledger
----------
Each look is written into the ledger of every market, beside the campaigns, under the same rules: a window that another
campaign searched cannot confirm anything, and the k-th use of a time gets the level ``alpha / (k (k + 1))``. The market
with the most uses decides. A replay returns the same report and spends nothing.

The first window is a gate and not the evidence if somebody has seen results on it before choosing the rules.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any, Final

import numpy as np

from .alpha_discovery_v1 import (
    AlphaDiscoveryError,
    DiscoveryLedgerV1,
    WindowUseV1,
    bars_hash_v1,
    exact_timing_v1,
    level_v1,
    market_mean_v1,
    scaled_costs_v1,
)
from .funding_series_v1 import FundingSeriesV1
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    BarSeriesV1,
    CostAssumptionsV1,
    buy_and_hold_v1,
    check_funding_v1,
    measures_v1,
    run_rule_strategy_v1,
)
from .rule_strategy_kernel_v1 import RuleKernelV1
from .rule_strategy_v1 import RULE_STRATEGY_SCHEMA_V1, RuleStrategyV1, parse_rule_strategy_v1
from .search_statistics_v1 import (
    STATISTICS_VERSION_V1,
    TEST_BLOCKS_V1,
    MaxTestV1,
    block_score_v1,
    holm_v1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

TRIAL_VERSION_V1: Final = "fixed-rule-trial-v1"
_ONE: Final = Decimal(1)

Array = np.ndarray


@dataclass(frozen=True, slots=True)
class FixedRuleV1:
    key: str
    source: str  # where the rule comes from; not part of its identity
    strategy: RuleStrategyV1

    def __post_init__(self) -> None:
        if self.strategy.cardinality != 1:
            raise AlphaDiscoveryError("a_fixed_rule_has_one_setting")


@dataclass(frozen=True, slots=True)
class TrialMarketV1:
    name: str  # the name the ledger knows the market by
    bars: BarSeriesV1
    funding: FundingSeriesV1 | None = None


@dataclass(frozen=True, slots=True)
class TrialGatesV1:
    """None of these numbers has a default."""

    alpha: float
    minimum_trades: int  # over all markets together, in the first window
    cost_stress: Decimal

    def __post_init__(self) -> None:
        if not 0 < self.alpha < 1 or self.minimum_trades < 2 or self.cost_stress < 1:
            raise AlphaDiscoveryError("gate_out_of_range")


@dataclass(frozen=True, slots=True)
class TrialV1:
    """Windows are times, ``[from, to)``; both ends must be bar opens or closes of every market."""

    rules: tuple[FixedRuleV1, ...]
    markets: tuple[tuple[str, str, str | None], ...]  # name, bars hash, funding hash
    synthetic: bool
    costs: CostAssumptionsV1
    gates: TrialGatesV1
    first: tuple[datetime, datetime]
    second: tuple[datetime, datetime]
    seed: int
    draws: int

    def payload(self) -> dict[str, Any]:
        return {
            "versions": [TRIAL_VERSION_V1, ENGINE_VERSION_V1, STATISTICS_VERSION_V1], "synthetic": self.synthetic,
            "rules": [[rule.key, rule.strategy.content_hash] for rule in self.rules],
            "markets": [list(market) for market in self.markets], "costs": self.costs.payload(),
            "gates": {"alpha": repr(self.gates.alpha), "minimum_trades": self.gates.minimum_trades,
                      "cost_stress": str(self.gates.cost_stress)},
            "first": [at.isoformat() for at in self.first], "second": [at.isoformat() for at in self.second],
            "seed": self.seed, "draws": self.draws,
        }

    @property
    def trial_hash(self) -> str:
        return identity_hash_v1(self.payload())


@dataclass(frozen=True, slots=True)
class _Leg:
    """The trial as the ledger of one market sees it."""

    trial: TrialV1
    market: str

    @property
    def campaign_hash(self) -> str:
        return identity_hash_v1({"trial": self.trial.trial_hash, "market": self.market})

    def payload(self) -> dict[str, Any]:
        return {"trial": self.trial.payload(), "market": self.market}


def declare_trial_v1(rules: Sequence[FixedRuleV1], markets: Sequence[TrialMarketV1], *, synthetic: bool, costs: CostAssumptionsV1,
                     gates: TrialGatesV1, first: tuple[datetime, datetime], second: tuple[datetime, datetime], seed: int,
                     draws: int) -> TrialV1:
    named = tuple((m.name, bars_hash_v1(m.bars), None if m.funding is None else m.funding.content_hash) for m in markets)
    return TrialV1(tuple(rules), named, synthetic, costs, gates, first, second, seed, draws)


def _span(market: TrialMarketV1, window: tuple[datetime, datetime]) -> tuple[int, int]:
    try:
        return market.bars.open_at.index(window[0]), market.bars.close_at.index(window[1]) + 1
    except ValueError:
        raise AlphaDiscoveryError("window_does_not_fit_the_bars") from None


def _check(trial: TrialV1, markets: Sequence[TrialMarketV1], ledgers: Mapping[str, DiscoveryLedgerV1]) -> None:
    if not trial.rules or not markets or len({rule.key for rule in trial.rules}) != len(trial.rules):
        raise AlphaDiscoveryError("trial_incomplete")
    if len({" ".join(m.name.split()).casefold() for m in markets}) != len(markets) or set(ledgers) != {m.name for m in markets}:
        raise AlphaDiscoveryError("every_market_needs_one_ledger")
    given = tuple((m.name, bars_hash_v1(m.bars), None if m.funding is None else m.funding.content_hash) for m in markets)
    if given != trial.markets:
        raise AlphaDiscoveryError("markets_are_not_the_declared_ones")
    if min(trial.costs.long_carry_percent_per_year, trial.costs.short_carry_percent_per_year) < 0:
        raise AlphaDiscoveryError("holding_income_is_not_evidence")
    if not trial.first[0] < trial.first[1] <= trial.second[0] < trial.second[1]:
        raise AlphaDiscoveryError("windows_overlap")
    if trial.second[1] > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise AlphaDiscoveryError("window_reaches_into_the_untouched_holdout")
    longest = max(length for rule in trial.rules for _, lengths in rule.strategy.resolve({}).features() for length in lengths)
    for window in (trial.first, trial.second):
        grids = set()
        for market in markets:
            start, stop = _span(market, window)
            if stop - start < 4 * TEST_BLOCKS_V1:
                raise AlphaDiscoveryError("window_too_short_for_the_test")
            if start < longest:
                raise AlphaDiscoveryError("too_few_bars_before_the_window")
            grids.add(market.bars.open_at[start:stop])
            if market.funding is not None:
                if market.funding.at[-1] > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
                    raise AlphaDiscoveryError("funding_reaches_into_the_untouched_holdout")
                check_funding_v1(market.bars, trial.costs, market.funding, start, stop)
        if len(grids) != 1:
            raise AlphaDiscoveryError("markets_do_not_share_their_bars")


def _number(value: Any) -> float | None:
    return None if value is None else round(float(value), 10)


class _Window:
    """All rules on all markets over one window."""

    def __init__(self, trial: TrialV1, markets: Sequence[TrialMarketV1], window: tuple[datetime, datetime],
                 lines: Mapping[str, dict[Any, Any]]) -> None:
        self.trial, self.markets, self.lines = trial, markets, lines
        self.spans = {market.name: _span(market, window) for market in markets}
        self.given = {m.name: market_mean_v1(RuleKernelV1(m.bars), trial.costs, m.funding, *self.spans[m.name]) for m in markets}

    def run(self, rule: FixedRuleV1, costs: CostAssumptionsV1) -> tuple[Array, list[dict[str, Any]]]:
        """Block sums above the market, averaged over the markets, and the plain results of each market."""
        plan, sums, results = rule.strategy.resolve({}), [], []
        for market in self.markets:
            start, stop = self.spans[market.name]
            run = run_rule_strategy_v1(market.bars, plan, costs, capital=_ONE, start=start, stop=stop,
                                       lines=self.lines[market.name], funding=market.funding)
            sums.append(exact_timing_v1(run, float(plan.fraction), self.given[market.name], stop - start))
            found = measures_v1(run)
            results.append({"market": market.name, "above_the_market": _number(sums[-1].sum()), "trades": found["trades"],
                            **{name: _number(found[name]) for name in ("net_return", "max_drawdown", "sharpe", "trading_cost")}})
        return np.mean(sums, axis=0), results

    def holding(self) -> list[dict[str, Any]]:
        out = []
        for market in self.markets:
            start, stop = self.spans[market.name]
            found = measures_v1(buy_and_hold_v1(market.bars, self.trial.costs, capital=_ONE, start=start, stop=stop, funding=market.funding))
            out.append({"market": market.name, **{name: _number(found[name]) for name in ("net_return", "max_drawdown", "sharpe")}})
        return out


def _together(results: Sequence[Mapping[str, Any]]) -> float:
    """The net return of equal parts, one for each market."""
    return float(np.mean([result["net_return"] for result in results]))


def _use(ledgers: Mapping[str, DiscoveryLedgerV1], trial: TrialV1, role: str, window: tuple[datetime, datetime],
         now: datetime | None) -> WindowUseV1:
    """The strictest use over all markets; recorded only if ``now`` is given."""
    uses = []
    for name, ledger in ledgers.items():
        leg = _Leg(trial, name)
        uses.append(ledger.use_of_window(leg, role, *window) if now is None else ledger.open_window(leg, role, *window, now))
    return WindowUseV1(max(use.ordinal for use in uses), max(use.campaigns for use in uses), any(use.searched for use in uses))


def run_trial_v1(trial: TrialV1, markets: Sequence[TrialMarketV1], ledgers: Mapping[str, DiscoveryLedgerV1], *,
                 now: datetime) -> dict[str, Any]:
    """Run the trial, or return its report if it has run before. ``ledgers`` has one entry for each market name."""
    _check(trial, markets, ledgers)
    known = [ledger.report(_Leg(trial, name)) for name, ledger in ledgers.items()]
    for report in known:
        if report is not None:
            return report
    if _use(ledgers, trial, "VALIDATION", trial.second, None).searched:
        raise AlphaDiscoveryError("validation_window_was_searched_by_another_campaign")
    for role, span in (("SEARCH", trial.first), ("VALIDATION", trial.second)):
        if 1 / (trial.draws + 1) > level_v1(trial.gates.alpha, _use(ledgers, trial, role, span, None).ordinal) / len(trial.rules):
            raise AlphaDiscoveryError("too_few_draws_for_the_level_of_this_window")
    for name, ledger in ledgers.items():
        ledger.declare(_Leg(trial, name), now)
    use = _use(ledgers, trial, "SEARCH", trial.first, now)
    level = level_v1(trial.gates.alpha, use.ordinal)
    lines: dict[str, dict[Any, Any]] = {market.name: {} for market in markets}
    window = _Window(trial, markets, trial.first, lines)
    runs = [window.run(rule, trial.costs) for rule in trial.rules]
    sums = np.stack([run[0] for run in runs], axis=1)
    test = MaxTestV1(seed=trial.seed, draws=trial.draws)
    p_values = test.p_values(block_score_v1(sums), test.maxima(sums))
    stressed = scaled_costs_v1(trial.costs, trial.gates.cost_stress)
    results: list[dict[str, Any]] = []
    for rule, (_, found), p in zip(trial.rules, runs, p_values, strict=True):
        dear = _together(window.run(rule, stressed)[1])
        trades = sum(result["trades"] for result in found)
        reasons = [name for name, failed in (
            ("TOO_FEW_TRADES", trades < trial.gates.minimum_trades), ("NOT_BETTER_THAN_LUCK", p > level),
            ("NO_PROFIT_AFTER_COSTS", _together(found) <= 0), ("FAILS_WITH_HIGHER_COSTS", dear <= 0)) if failed]
        results.append({"rule": rule.key, "source": rule.source, "strategy_hash": rule.strategy.content_hash, "p_value": round(float(p), 6),
                        "net_return": _number(_together(found)), "net_return_with_higher_costs": _number(dear), "trades": trades,
                        "markets": found, "reasons": reasons})
    second = _confirm(trial, markets, ledgers, results, lines, now)
    for result in results:
        result["verdict"] = "REJECTED" if result["reasons"] else "CANDIDATE"
    report = {
        "schema": TRIAL_VERSION_V1, "trial_hash": trial.trial_hash, "authority": "RESEARCH_ONLY", "promotable": False,
        "data": "SYNTHETIC" if trial.synthetic else "RECORDED", "declaration": trial.payload(),
        "first": {"from": trial.first[0].isoformat(), "to": trial.first[1].isoformat(), "use_of_this_window": use.ordinal,
                  "level": level, "buy_and_hold": window.holding()},
        "second": second, "candidates": sum(result["verdict"] == "CANDIDATE" for result in results), "results": results,
    }
    report["content_hash"] = sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    for name, ledger in ledgers.items():
        ledger.finish(_Leg(trial, name), report)
    return report


def _confirm(trial: TrialV1, markets: Sequence[TrialMarketV1], ledgers: Mapping[str, DiscoveryLedgerV1],
             results: Sequence[dict[str, Any]], lines: Mapping[str, dict[Any, Any]], now: datetime) -> dict[str, Any]:
    ready = [(rule, result) for rule, result in zip(trial.rules, results, strict=True) if not result["reasons"]]
    if not ready:
        return {"opened": False}
    use = _use(ledgers, trial, "VALIDATION", trial.second, now)
    level = level_v1(trial.gates.alpha, use.ordinal)
    window, test = _Window(trial, markets, trial.second, lines), MaxTestV1(seed=trial.seed + 1, draws=trial.draws)
    p_values = []
    for rule, result in ready:
        sums, found = window.run(rule, trial.costs)
        column = sums[:, None]
        p_values.append(float(test.p_values(block_score_v1(column), test.maxima(column))[0]))
        result["second"] = {"net_return": _number(_together(found)), "trades": sum(item["trades"] for item in found), "markets": found}
    for (_, result), p in zip(ready, holm_v1(p_values), strict=True):
        result["second"]["p_value"] = round(p, 6)
        if result["second"]["net_return"] <= 0:
            result["reasons"].append("VALIDATION_WITHOUT_PROFIT")
        if p > level:
            result["reasons"].append("VALIDATION_NOT_BETTER_THAN_LUCK")
    return {"opened": True, "from": trial.second[0].isoformat(), "to": trial.second[1].isoformat(), "use_of_this_window": use.ordinal,
            "level": level, "buy_and_hold": window.holding()}


# ---------------------------------------------------------------------------
# The published trend rules, for daily bars
# ---------------------------------------------------------------------------


_WHOLE: Final = {"kind": "fraction", "fraction": "1"}


def _rule(key: str, source: str, features: dict[str, Any], long: tuple[Any, Any], short: tuple[Any, Any] = (None, None), *,
          stop: str | None = None, cooldown: str = "0", sizing: Mapping[str, str] = _WHOLE) -> FixedRuleV1:
    return FixedRuleV1(key, source, parse_rule_strategy_v1({
        "schema": RULE_STRATEGY_SCHEMA_V1, "name": key, "note": source, "features": features,
        "long_entry": long[0], "long_exit": long[1], "short_entry": short[0], "short_exit": short[1],
        "exits": {"stop_loss_percent": stop, **dict.fromkeys(("take_profit_percent", "trailing_stop_percent", "max_holding_bars"))},
        "cooldown_bars": cooldown, "sizing": dict(sizing), "parameters": {}, "constraints": []}))


def _is(left: str, op: str, right: str) -> dict[str, str]:
    return {"left": left, "op": op, "right": right}


def published_trend_rules_v1() -> tuple[FixedRuleV1, ...]:
    """Five simple readings of published findings, each with one setting. They are not copies of the published strategies."""
    momentum = "Momentum of one to four weeks in crypto (Liu and Tsyvinski, 2021); the longest of these horizons."
    channel = "Channel breakouts (Donchian); studied on crypto by Zarattini, Pagani and Barbon (2025)."
    month = {"move": {"kind": "return_percent", "length": "28"}}
    up, down = _is("move", ">", "0"), _is("move", "<", "0")

    def turn(entry: str, leave: str) -> dict[str, Any]:
        return {"top": {"kind": "highest", "length": entry}, "bottom": {"kind": "lowest", "length": entry},
                "exit_top": {"kind": "highest", "length": leave}, "exit_bottom": {"kind": "lowest", "length": leave}}

    long = (_is("close", ">", "top"), _is("close", "<", "exit_bottom"))
    short = (_is("close", "<", "bottom"), _is("close", ">", "exit_top"))
    slow = turn("20", "10")
    return (
        _rule("momentum-28-long", momentum, month, (up, down)),
        _rule("momentum-28-both", momentum, month, (up, down), (down, up)),
        _rule("average-70-long", "Price against its average of 1 to 20 weeks (Detzel and others, 2021); ten weeks.",
              {"line": {"kind": "sma", "length": "70"}}, (_is("close", ">", "line"), _is("close", "<", "line"))),
        _rule("breakout-20-10-long", channel, {name: slow[name] for name in ("top", "exit_bottom")}, long),
        _rule("breakout-55-20-both", channel, turn("55", "20"), long, short),
    )


def risk_sized_rules_v1(markets: int, risk_percent: Decimal) -> tuple[FixedRuleV1, ...]:
    """Four rules with a stop for hourly bars, for an account that risks ``risk_percent`` of itself on each trade.

    Every market gets an equal part of the money, so a rule risks ``markets`` times as much of its own part. The stop is
    8 % away for every rule and market; a day passes after an exit before the next entry. Both are chosen, not searched.
    """
    hours = {name: str(days * 24) for name, days in (("ten", 10), ("twenty", 20), ("month", 28), ("eight_weeks", 55), ("ten_weeks", 70))}
    sizing = {"kind": "risk", "risk_percent": format(risk_percent * markets, "f"), "max_fraction": "1"}

    def rule(key: str, source: str, features: dict[str, Any], long: tuple[Any, Any], short: tuple[Any, Any]) -> FixedRuleV1:
        return _rule(key, source, features, long, short, stop="8", cooldown="24", sizing=sizing)

    def channel(key: str, entry: str, leave: str) -> FixedRuleV1:
        return rule(key, "Channel breakouts (Donchian), here with a stop and a fixed risk.",
                    {"top": {"kind": "highest", "length": entry}, "bottom": {"kind": "lowest", "length": entry},
                     "exit_top": {"kind": "highest", "length": leave}, "exit_bottom": {"kind": "lowest", "length": leave}},
                    (_is("close", ">", "top"), _is("close", "<", "exit_bottom")), (_is("close", "<", "bottom"), _is("close", ">", "exit_top")))

    up, down = _is("move", ">", "0"), _is("move", "<", "0")
    return (
        rule("risk-momentum-28", "Momentum of four weeks (Liu and Tsyvinski, 2021), here with a stop and a fixed risk.",
             {"move": {"kind": "return_percent", "length": hours["month"]}}, (up, down), (down, up)),
        channel("risk-breakout-20-10", hours["twenty"], hours["ten"]),
        channel("risk-breakout-55-20", hours["eight_weeks"], hours["twenty"]),
        rule("risk-pullback-70", "A setback of three days within a trend of ten weeks. An idea without a published source.",
             {"line": {"kind": "sma", "length": hours["ten_weeks"]}, "week": {"kind": "sma", "length": "168"}, "move": {"kind": "return_percent", "length": "72"}},
             ({"all": [_is("close", ">", "line"), _is("move", "<", "-5")]}, _is("close", ">", "week")),
             ({"all": [_is("close", "<", "line"), _is("move", ">", "5")]}, _is("close", "<", "week"))),
    )


__all__ = [
    "TRIAL_VERSION_V1",
    "FixedRuleV1",
    "TrialGatesV1",
    "TrialMarketV1",
    "TrialV1",
    "declare_trial_v1",
    "published_trend_rules_v1",
    "risk_sized_rules_v1",
    "run_trial_v1",
]
