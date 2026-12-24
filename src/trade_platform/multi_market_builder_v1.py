"""Test a rotation or a pair on the candles of several markets, in the exact engine, while the reader waits.

``RESEARCH_ONLY``. It calculates and stores nothing. Candles, holdout boundary, build part and check part follow
``strategy_builder_v1``; the account follows ``multi_market_engine_v1``.

* The markets are picked in the terminal, so they are always treated as chosen later: every answer says that failed
  markets are missing. A market counts from its first recorded candle.
* The strategy stands next to equal parts in all of its markets, on the same schedule and with the same costs.
* A rotation is also run with the scores of the wrong markets (``multi_market_luck_v1``) and from other first days, a pair
  on the same moves in another order; all of it on the build part only. The number of wrong runs depends on the amount of
  work and is stated.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, Final

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .instrument_chart_v1 import CHART_TIMEFRAMES_V1, ChartCandlesView, ChartSeriesRefView
from .multi_market_engine_v1 import (
    CHOSEN_LATER,
    MULTI_MARKET_ENGINE_VERSION_V1,
    MarketPanelV1,
    MarketV1,
    MultiMarketRunV1,
    MultiMarketStrategyV1,
    RotationV1,
    equal_parts_v1,
    market_panel_v1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
    trade_targets_v1,
)
from .multi_market_luck_v1 import MIN_RUNS_V1, coming_back_luck_v1, other_days_v1, ranking_luck_v1
from .rule_strategy_engine_v1 import (
    CostAssumptionsV1,
    RuleStrategyEngineError,
    parse_costs_v1,
    yearly_returns_v1,
)
from .rule_strategy_v1 import RuleStrategyRefused, describe_rule_v1
from .strategy_builder_v1 import (
    MINIMUM_PART_V1,
    account_curve_v1,
    bars_from_candles_v1,
    before_the_holdout_v1,
    candles_hash_v1,
    data_notes_v1,
    price_ceiling_v1,
    read_test_candles_v1,
    shown_measures_v1,
    shown_v1,
    strategy_refusal_v1,
)
from .strategy_lab_study_v1 import identity_hash_v1
from .trade_planner_v1 import PlanReason, read_number

MULTI_MARKET_BUILDER_VERSION_V1: Final = "multi-market-builder-v1"
MAX_MARKETS_HERE_V1: Final = 12
MAX_WORK_HERE_V1: Final = 2_000_000  # markets x candles x runs; a few seconds
LUCK_RUNS_V1: Final = 99
OTHER_DAYS_V1: Final = 5
_TRADES_SHOWN: Final = 100
_FEW_TRADES: Final = 30  # below this the answer adds a note; nothing is decided by it


def _refuse(code: str, field: str, message: str) -> RuleStrategyRefused:
    return RuleStrategyRefused([PlanReason(code, field, message)])


def _name(view: ChartCandlesView) -> str:
    return view.series.instrument or view.series.label


def markets_hash_v1(views: Sequence[ChartCandlesView]) -> str:
    """The identity of all tested candles, whatever the order of the markets. A saved test keeps it."""
    return identity_hash_v1({"markets": sorted([view.series.manifest_hash, candles_hash_v1(view)] for view in views)})


def panel_from_candles_v1(views: Sequence[ChartCandlesView]) -> MarketPanelV1:
    names = [_name(view) for view in views]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise _refuse("market_named_twice", "markets", f"{twice[0]} is chosen twice. Choose one series for each market.")
    markets = []
    for view in views:
        bars = bars_from_candles_v1(view)
        markets.append(MarketV1(_name(view), bars, bars.open_at[0]))
    return market_panel_v1(markets, chosen=CHOSEN_LATER)


def _first_decision(panel: MarketPanelV1, strategy: MultiMarketStrategyV1) -> int:
    """The first slot at which enough markets have the candles that their numbers need."""
    plan = strategy.plan
    if isinstance(plan, RotationV1):
        needed, enough = max([plan.volatility_length or 0, *(max(lengths, default=0) for _, lengths in plan.features)]) + 1, plan.minimum_markets
    else:
        needed, enough = plan.length, 2
    ready = []
    for places in panel.at:
        there = [slot for slot, bar in enumerate(places) if bar is not None]
        if len(there) >= needed:
            ready.append(there[needed - 1])
    if len(ready) < enough:
        raise _refuse("too_few_markets", "markets", (
            f"This strategy needs {enough} markets with at least {needed} candles. Only {len(ready)} of the chosen ones have that."))
    return max(1, sorted(ready)[enough - 1])


def _simple(panel: MarketPanelV1, strategy: MultiMarketStrategyV1, costs: CostAssumptionsV1, capital: Decimal, start: int,
            stop: int) -> MultiMarketRunV1:
    plan = strategy.plan
    every, offset = (plan.every_bars, plan.offset_bars) if isinstance(plan, RotationV1) else (stop - start, 0)
    targets = equal_parts_v1(panel, every_bars=every, offset_bars=offset, start=start, stop=stop)
    return trade_targets_v1(panel, targets, costs, capital=capital, identity="equal-parts", start=start, stop=stop)


def _notes(build: Mapping[str, Any], simple: Mapping[str, Any], check: Mapping[str, Any] | None, run: MultiMarketRunV1,
           luck: Mapping[str, Any] | None, days: Sequence[Mapping[str, Any]], pair: bool) -> list[str]:
    def number(measures: Mapping[str, Any], name: str) -> Decimal:
        return Decimal(str(measures[name]))

    trades, out = len(run.account.trades), []
    if not trades:
        return ["The rules never opened a position."]
    if run.account.ruined:
        out.append("The account was lost. The test ended there.")
    if trades < _FEW_TRADES:
        out.append(f"Only {trades} {'trade' if trades == 1 else 'trades'}. So few can be luck, good or bad.")
    if number(build, "gross_profit") > 0 >= number(build, "net_profit"):
        out.append("The rules earned money before costs and lost it to costs.")
    if check is not None and number(build, "net_return") > 0 >= number(check, "net_return"):
        out.append("The gain of the first part did not continue in the check part.")
    if number(build, "net_return") < number(simple, "net_return"):
        out.append("Equal parts in all markets would have brought more in the first part.")
    if luck is not None and Decimal(luck["chance"]) > Decimal("0.05"):
        way, lesson = (("With the same price moves in a random order", "The ratio has not shown that it comes back to its average.") if pair
                       else ("With the scores of the wrong markets", "The ranking has not shown that it helps."))
        out.append(f"{way}, {luck['as_good']} of {luck['runs']} runs did at least as well. {lesson}")
    returns = [Decimal(str(day["net_return"])) for day in days]
    if returns and min(returns) <= 0 < max(returns):
        out.append("Whether the rules gain or lose depends on the day of the first decision.")
    if run.highest_exposure > Decimal("1.5"):
        out.append(f"Positions grew to {run.highest_exposure.quantize(Decimal('0.1'))} times the account. "
                   "A broker could have closed them earlier.")
    if run.missed_orders or run.closed_at_holes:
        out.append(f"Missing candles closed {run.closed_at_holes} positions and stopped {run.missed_orders} orders.")
    return out


def build_multi_market_test_v1(views: Sequence[ChartCandlesView], strategy: MultiMarketStrategyV1, costs: CostAssumptionsV1, *,
                               capital: Decimal, check_percent: Decimal) -> dict[str, Any]:
    """The strategy and equal parts on the build part and on the check part, and the luck test on the build part."""
    plan = strategy.plan
    if not isinstance(plan, RotationV1) and len(views) != 2:
        raise _refuse("a_pair_needs_two", "markets", "A pair needs exactly two markets.")
    cut_views = [before_the_holdout_v1(view) for view in views]
    try:
        panel = panel_from_candles_v1([view for view, _ in cut_views])
    except RuleStrategyEngineError as error:
        raise _refuse("markets_do_not_fit", "markets", "The candles of these markets do not start at the same times.") from error
    start = _first_decision(panel, strategy)
    cut = panel.size - int((panel.size - start) * check_percent / 100)
    parts = [cut - start, *([panel.size - cut] if check_percent else [])]
    if min(parts) < MINIMUM_PART_V1:
        raise _refuse("too_few_candles", "markets", (
            f"The first decision is possible after {start} of {panel.size} candles. That leaves too few to test. "
            "Use shorter lengths or shorter candles."))
    # A pair has two markets only, but its ratio is worked out again in every run.
    cells = len(views) * panel.size * (1 if isinstance(plan, RotationV1) else 4)
    runs = min(LUCK_RUNS_V1, MAX_WORK_HERE_V1 // cells)
    if runs < MIN_RUNS_V1:
        raise _refuse("too_much_work", "markets", "So many markets and candles are too much here. Use fewer markets or longer candles.")

    run = run_multi_market_v1(panel, strategy, costs, capital=capital, start=start, stop=cut)
    simple = _simple(panel, strategy, costs, capital, start, cut)
    build, build_simple = shown_measures_v1(run.account), shown_measures_v1(simple.account)
    check = check_simple = None
    if check_percent:
        check = shown_measures_v1(run_multi_market_v1(panel, strategy, costs, capital=capital, start=cut).account)
        check_simple = shown_measures_v1(_simple(panel, strategy, costs, capital, cut, panel.size).account)
    luck: dict[str, Any] | None = None
    days: list[dict[str, Any]] = []
    if run.account.trades:
        wrong_runs = ranking_luck_v1 if isinstance(plan, RotationV1) else coming_back_luck_v1
        found = wrong_runs(panel, strategy, costs, capital=capital, runs=runs, seed=int(strategy.content_hash[:8], 16), start=start, stop=cut)
        luck = {"runs": found.runs, "as_good": found.as_good, "chance": str(found.chance), "sharpe": shown_v1(found.sharpe),
                "typical_sharpe": shown_v1(found.typical_sharpe), "typical_net_return": shown_v1(found.typical_net_return)}
    if isinstance(plan, RotationV1) and run.account.trades:
        days = [{"offset_bars": day.offset_bars, "net_return": shown_v1(day.net_return), "own": day.offset_bars == plan.offset_bars}
                for day in other_days_v1(panel, strategy, costs, capital=capital, at_most=OTHER_DAYS_V1, start=start, stop=cut)]

    document, step = strategy.document, panel.step
    net = run.net_by_market()
    markets = []
    by_name = {_name(view): (view, left_out) for view, left_out in cut_views}
    for item in panel.markets:
        view, left_out = by_name[item.name]
        partial = sum(not candle.complete for candle in view.candles)
        markets.append({
            "name": item.name, "series": view.series.manifest_hash, "label": view.series.label, "candles": item.bars.size,
            "from": item.bars.open_at[0].isoformat(), "to": item.bars.close_at[-1].isoformat(),
            "gaps": len(set(item.bars.run_start)) - 1, "tier_ceiling": view.series.tier_ceiling, "net": shown_v1(net.get(item.name, Decimal(0))),
            "trades": run.markets.count(item.name), "notes": data_notes_v1(partial, item.bars.size, left_out)})
    account = run.account
    return {
        "version": MULTI_MARKET_BUILDER_VERSION_V1, "engine": MULTI_MARKET_ENGINE_VERSION_V1, "authority": "RESEARCH_ONLY",
        "strategy_hash": strategy.content_hash, "kind": document["kind"],
        "words": {side: describe_rule_v1(document, document[side]["only_if"])
                  for side in ("long", "short") if document.get(side) and document[side]["only_if"] is not None},
        "markets": markets,
        "data": {"candles": panel.size, "warm_up": start, "timeframe": views[0].timeframe,
                 "candles_sha256": markets_hash_v1([view for view, _ in cut_views]),
                 "build_from": panel.slots[start].isoformat(), "build_to": (panel.slots[cut - 1] + step).isoformat(),
                 "check_from": panel.slots[cut].isoformat() if check_percent else None,
                 "check_to": (panel.slots[-1] + step).isoformat() if check_percent else None},
        "costs": costs.payload(), "capital": shown_v1(capital),
        "build": build, "build_simple": build_simple, "check": check, "check_simple": check_simple,
        "highest_exposure": shown_v1(run.highest_exposure), "luck": luck, "other_days": days,
        "years": [[year, shown_v1(value)] for year, value in yearly_returns_v1(account)],
        "curve": account_curve_v1(account, simple.account),
        "trades": [
            {"market": name, "direction": "LONG" if t.direction > 0 else "SHORT", "opened_at": t.opened_at.isoformat(),
             "closed_at": t.closed_at.isoformat(), "net": shown_v1(t.net), "candles": t.bars_held, "exit_reason": t.exit_reason}
            for name, t in list(zip(run.markets, account.trades, strict=True))[-_TRADES_SHOWN:]],
        "notes": _notes(build, build_simple, check, run, luck, days, not isinstance(plan, RotationV1)),
        "limitations": [
            *panel.limitations,
            "A result here is an idea to examine. It does not admit a strategy, and nothing is traded.",
            "The check part counts once. If you change the rules after seeing it, it is no longer a check.",
            "The luck test is meant for rules fixed beforehand. After several tries the best one passes too easily.",
            *dict.fromkeys(line for view, _ in cut_views for line in price_ceiling_v1(view.series.tier_ceiling)),
        ],
    }


class MultiMarketTestRequest(BaseModel):
    """Every field may be absent so that it can be asked for by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    markets: list[str] | None = Field(default=None, max_length=MAX_MARKETS_HERE_V1 * 2)
    timeframe: str | None = Field(default=None, max_length=3)
    strategy: dict[str, Any] | None = None
    costs: dict[str, Any] | None = None
    capital: str | None = Field(default=None, max_length=64)
    check_percent: str | None = Field(default=None, max_length=64)


class MultiMarketTesterV1:
    """One test from request to answer. ``places`` is shared with the other strategy tests."""

    def __init__(self, *, series_ref: Callable[[str, Any], ChartSeriesRefView], research_root: Callable[[], Path | None],
                 places: BoundedSemaphore) -> None:
        self._series_ref, self._research_root, self._places = series_ref, research_root, places

    def __call__(self, request: MultiMarketTestRequest, dashboard: Any) -> dict[str, Any]:
        reasons: list[PlanReason] = []
        chosen = list(dict.fromkeys(request.markets or []))
        if not 2 <= len(chosen) <= MAX_MARKETS_HERE_V1:
            reasons.append(PlanReason("missing_input", "markets", f"Choose 2 to {MAX_MARKETS_HERE_V1} markets."))
        if request.timeframe not in CHART_TIMEFRAMES_V1:
            reasons.append(PlanReason("missing_input", "timeframe", "Choose the length of a candle."))
        capital = read_number(request.capital, "capital", "The starting amount", "positive", reasons)
        check = read_number(request.check_percent, "check_percent", "The part kept for the check", "non_negative", reasons)
        if check is not None and check > 50:
            reasons.append(PlanReason("out_of_range", "check_percent", "At most half of the candles can be kept for the check."))
        strategy = costs = None
        try:
            strategy = parse_multi_market_strategy_v1(request.strategy or {})
        except RuleStrategyRefused as refused:
            reasons += refused.reasons
        try:
            costs = parse_costs_v1(request.costs or {})
        except RuleStrategyRefused as refused:
            reasons += refused.reasons
        if reasons or strategy is None or costs is None or capital is None or check is None:
            raise strategy_refusal_v1(reasons)
        series, root = [self._series_ref(item, dashboard) for item in chosen], self._research_root()
        if root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        if not self._places.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Other strategy tests are still running. Try again in a moment.")
        try:
            views = [read_test_candles_v1(item, root, str(request.timeframe)) for item in series]
            return build_multi_market_test_v1(views, strategy, costs, capital=capital, check_percent=check)
        except RuleStrategyRefused as refused:
            raise strategy_refusal_v1(refused.reasons) from refused
        except RuleStrategyEngineError as error:
            raise HTTPException(status_code=503, detail="The candles cannot be tested as recorded.") from error
        finally:
            self._places.release()


def multi_market_builder_router_v1(*, operator: Callable[..., Any], queries: Callable[..., Any],
                                   tester: MultiMarketTesterV1) -> APIRouter:
    """The protected route. The app's own guards and catalogue lookup are passed in, never re-implemented."""
    router = APIRouter()

    @router.post("/strategy-builder/markets-test")
    def test_markets(request: MultiMarketTestRequest, _: None = Depends(operator), dashboard: Any = Depends(queries)) -> dict[str, Any]:
        return tester(request, dashboard)

    return router


__all__ = [
    "LUCK_RUNS_V1",
    "MAX_MARKETS_HERE_V1",
    "MULTI_MARKET_BUILDER_VERSION_V1",
    "MultiMarketTestRequest",
    "MultiMarketTesterV1",
    "build_multi_market_test_v1",
    "multi_market_builder_router_v1",
]
