"""Strategy builder: test a rule strategy on the candles of the chart, in the exact engine, while the reader waits.

``RESEARCH_ONLY``. It calculates and stores nothing; ``strategy_log_v1`` keeps the tests the reader saves. The candles come from :func:`read_chart_candles_v1`, so the
catalogue, the hash checks and the claim ceiling are those of the chart. No numpy is needed.

The chart may draw candles of the untouched holdout for some frame kinds. A strategy result on them would open it, so no
candle that closes after ``UNTOUCHED_HOLDOUT_BOUNDARY_V1`` is ever tested here, whatever its source.

What the answer keeps apart
---------------------------
* The *build* part of the candles, on which rules are tried, and the *check* part after it, which the reader sets aside.
  Both are run on their own, flat at the start, with the same costs. The reader sees both, so the check part is spent as
  soon as rules are changed because of it; the answer says so.
* Several values for one number make several versions. All of them are listed, and the count is stated, because the best
  of many is better than it deserves. A real search belongs to ``alpha_discovery_v1``, which corrects for it.
* Every result stands next to buying and holding over the same candles with the same costs.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, Final

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .instrument_chart_v1 import (
    CHART_TIMEFRAMES_V1,
    MAX_CHART_CANDLES_V1,
    ChartCandlesView,
    ChartSeriesRefView,
    ChartTimeframeUnavailable,
    read_chart_candles_v1,
)
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    LIMITATIONS_V1,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    RuleStrategyEngineError,
    buy_and_hold_v1,
    continuous_bars_v1,
    measures_v1,
    parse_costs_v1,
    run_rule_strategy_v1,
    yearly_returns_v1,
)
from .rule_strategy_v1 import (
    BAR_FIELDS_V1,
    FEATURES_V1,
    OPERATORS_V1,
    RULE_SLOTS_V1,
    ResolvedStrategyV1,
    RuleStrategyRefused,
    RuleStrategyV1,
    describe_rule_v1,
    parse_rule_strategy_v1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1
from .trade_planner_v1 import PlanReason, read_number

STRATEGY_BUILDER_VERSION_V1: Final = "strategy-builder-v1"
MAX_VERSIONS_V1: Final = 40
MAX_WORK_V1: Final = 250_000  # (versions + different indicator lines) x candles; a few seconds of exact arithmetic
MAX_AT_ONCE_V1: Final = 2  # tests that run at the same time; one more is refused, not queued
MINIMUM_PART_V1: Final = 30
_PLACES: Final = Decimal("1E-8")
_CURVE_POINTS: Final = 400
_TRADES_SHOWN: Final = 100
_FEW_TRADES: Final = 30  # below this the answer adds a note; nothing is decided by it

#: Bybit perpetuals trade without a break. Any other frame may have nights that would be read as missing candles.
CONTINUOUS_FRAME_KINDS_V1: Final = frozenset({"T2_ARCHIVE_OHLCV_1M", "T4_OHLCV_1M"})


def _closed() -> PlanReason:
    return PlanReason("holdout_closed", "series", (
        f"Prices after {UNTOUCHED_HOLDOUT_BOUNDARY_V1:%d %B %Y} are kept closed for one final test. No rule can be tried on them."))


def before_the_holdout_v1(view: ChartCandlesView) -> tuple[ChartCandlesView, int]:
    """The candles that may be tested, and how many were left out."""
    kept = [candle for candle in view.candles if candle.close_at <= UNTOUCHED_HOLDOUT_BOUNDARY_V1]
    left_out = len(view.candles) - len(kept)
    if left_out and not kept:
        raise RuleStrategyRefused([_closed()])
    return view.model_copy(update={"candles": kept}), left_out


def candles_hash_v1(view: ChartCandlesView) -> str:
    """The identity of the tested candles. A saved test keeps it."""
    payload = [candle.model_dump(mode="json") for candle in view.candles]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def bars_from_candles_v1(view: ChartCandlesView) -> BarSeriesV1:
    if view.series.frame_kind not in CONTINUOUS_FRAME_KINDS_V1:
        raise RuleStrategyRefused([PlanReason("trading_hours_unknown", "series", (
            "The trading hours of this data are not recorded, so nights would look like missing candles. "
            "Strategies can be tested on markets that never close."))])
    if any(candle.close_at > UNTOUCHED_HOLDOUT_BOUNDARY_V1 for candle in view.candles):
        raise RuleStrategyRefused([_closed()])
    rows = [(c.open_at, *(Decimal(v) for v in (c.open, c.high, c.low, c.close, c.volume))) for c in view.candles]
    if len(rows) < 2:
        raise RuleStrategyRefused([PlanReason("too_few_candles", "series", "There are not enough candles to test on.")])
    return continuous_bars_v1(rows, step_seconds=CHART_TIMEFRAMES_V1[view.timeframe])


def _text(value: Decimal | int | None) -> str | int | None:
    return format(value.normalize(), "f") if isinstance(value, Decimal) else value


def shown_v1(value: Decimal | int | None) -> str | int | None:
    """A result to eight places, which is what the terminal reads. The engine keeps twelve."""
    return _text(value.quantize(_PLACES, rounding=ROUND_HALF_EVEN) if isinstance(value, Decimal) else value)


def shown_measures_v1(run: RuleRunV1) -> dict[str, Any]:
    return {name: shown_v1(value) for name, value in measures_v1(run).items()}


def _versions(strategy: RuleStrategyV1) -> list[tuple[dict[str, str], ResolvedStrategyV1]]:
    points = [strategy.point_at(index) for index in range(strategy.cardinality)]
    return [(point, strategy.resolve(point)) for point in points if strategy.admissible(point)]


def _notes(versions: int, build: Mapping[str, Any], build_hold: Mapping[str, Any], check: Mapping[str, Any] | None,
           run: RuleRunV1) -> list[str]:
    def number(measures: Mapping[str, Any], name: str) -> Decimal:
        return Decimal(str(measures[name]))

    out = []
    if versions > 1:
        out.append(f"You compared {versions} versions. The best of several always looks better than it is.")
    if run.trades and len(run.trades) < _FEW_TRADES:
        count = len(run.trades)
        out.append(f"Only {count} {'trade' if count == 1 else 'trades'}. So few can be luck, good or bad.")
    if not run.trades and not run.ruined:  # a position that loses the whole account is never closed, so it is no trade
        out.append("The rules never opened a position.")
    if run.ruined:
        out.append("The account was lost. The test ended there.")
    if run.trades and any(trade.direction < 0 for trade in run.trades) and run.liquidation_basis == "TRADED":
        out.append("These candles carry no mark price. A futures exchange liquidates at its mark price, which can differ "
                   "from the traded one in a fast market, so a loss of the account was judged on traded prices here.")
    if number(build, "gross_profit") > 0 >= number(build, "net_profit") and run.trades:
        out.append("The rules earned money before costs and lost it to costs.")
    if check is not None and run.trades and number(build, "net_return") > 0 >= number(check, "net_return"):
        out.append("The gain of the first part did not continue in the check part.")
    if run.trades and number(build, "net_return") < number(build_hold, "net_return"):
        out.append("Buying once and holding would have brought more in the first part.")
    if run.ambiguous_bars:
        out.append(f"{run.ambiguous_bars} candles reached both the stop and the target. The stop was assumed to come first.")
    if run.conflicting_entries:
        out.append("Some candles met both entry rules at once. Nothing was opened there.")
    return out


def build_strategy_test_v1(view: ChartCandlesView, strategy: RuleStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
                           check_percent: Decimal, chosen: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Every version on the build part; the chosen one (without a choice: the first) also in detail and on the check part."""
    view, left_out = before_the_holdout_v1(view)
    bars = bars_from_candles_v1(view)
    if strategy.cardinality > MAX_VERSIONS_V1 or strategy.cardinality * bars.size > MAX_WORK_V1:
        raise RuleStrategyRefused([PlanReason("too_many_versions", "strategy", (
            f"These values make {strategy.cardinality} versions, which is too many for {bars.size} candles here. "
            f"At most {min(MAX_VERSIONS_V1, MAX_WORK_V1 // bars.size)} are possible."))])
    versions = _versions(strategy)
    if not versions:
        raise RuleStrategyRefused([PlanReason("no_version_possible", "strategy", "No combination of these values is allowed.")])
    if chosen is not None and all(point != dict(chosen) for point, _ in versions):
        raise RuleStrategyRefused([PlanReason("version_unknown", "chosen", "The chosen version is not one of these.")])
    drawn = {key for _, variant in versions for key in variant.features()}
    if (len(versions) + len(drawn)) * bars.size > MAX_WORK_V1:
        raise RuleStrategyRefused([PlanReason("too_much_work", "strategy", (
            f"{len(versions)} versions with {len(drawn)} different indicator lines are too much for {bars.size} candles here. "
            "Use fewer values or longer candles."))])
    # One start for all versions, after the longest warm-up, so that they are compared over the same time.
    start = max([1, *(max(lengths, default=0) + 1 for _, variant in versions for _, lengths in variant.features())])
    cut = bars.size - int((bars.size - start) * check_percent / 100)
    parts = [cut - start, *([bars.size - cut] if check_percent else [])]
    if start >= bars.size or min(parts) < MINIMUM_PART_V1:
        raise RuleStrategyRefused([PlanReason("too_few_candles", "series", (
            f"The indicators need {start} candles before the first decision. That leaves too few of the {bars.size} candles. "
            "Use shorter lengths or shorter candles."))])
    lines: dict[Any, Any] = {}
    runs = [run_rule_strategy_v1(bars, variant, costs, capital=capital, start=start, stop=cut, lines=lines)
            for _, variant in versions]
    at = 0 if chosen is None else next(i for i, (point, _) in enumerate(versions) if point == dict(chosen))
    point, variant = versions[at]
    run, hold = runs[at], buy_and_hold_v1(bars, costs, capital=capital, start=start, stop=cut)
    build, build_hold = shown_measures_v1(run), shown_measures_v1(hold)
    check = check_hold = None
    check_run: RuleRunV1 | None = None
    if check_percent:
        check_run = run_rule_strategy_v1(bars, variant, costs, capital=capital, start=cut, lines=lines)
        check, check_hold = shown_measures_v1(check_run), shown_measures_v1(buy_and_hold_v1(bars, costs, capital=capital, start=cut))
    partial = sum(not candle.complete for candle in view.candles)
    names = ("net_return", "max_drawdown", "sharpe", "trades", "profit_factor", "trading_cost")
    listed = [{"point": p, **{name: shown_v1(measures_v1(r)[name]) for name in names}} for (p, _), r in zip(versions, runs, strict=True)]
    return {
        "version": STRATEGY_BUILDER_VERSION_V1, "engine": ENGINE_VERSION_V1, "authority": "RESEARCH_ONLY",
        "strategy_hash": strategy.content_hash, "variant_hash": variant.variant_hash,
        "words": {slot: describe_rule_v1(strategy.document, strategy.document[slot]) for slot in RULE_SLOTS_V1},
        "data": {
            "series": view.series.manifest_hash, "market": view.series.instrument or view.series.label, "label": view.series.label, "timeframe": view.timeframe,
            "tier_ceiling": view.series.tier_ceiling, "candles": bars.size, "warm_up": start, "partial_candles": partial,
            "holdout_candles_left_out": left_out, "gaps": len(set(bars.run_start)) - 1, "candles_sha256": candles_hash_v1(view),
            "build_from": bars.open_at[start].isoformat(), "build_to": bars.close_at[cut - 1].isoformat(),
            "check_from": bars.open_at[cut].isoformat() if check_percent else None,
            "check_to": bars.close_at[-1].isoformat() if check_percent else None,
        },
        "costs": costs.payload(), "capital": _text(capital), "chosen": point, "versions": listed,
        "build": build, "build_hold": build_hold, "check": check, "check_hold": check_hold,
        "years": [[year, shown_v1(value)] for year, value in yearly_returns_v1(run)],
        "exits": dict(sorted(Counter(trade.exit_reason for trade in run.trades).items())),
        "curve": account_curve_v1(run, hold),
        "trades": [
            {"direction": "LONG" if t.direction > 0 else "SHORT", "opened_at": t.opened_at.isoformat(), "closed_at": t.closed_at.isoformat(),
             "entry_price": _text(t.entry_price), "exit_price": _text(t.exit_price), "net": shown_v1(t.net),
             "candles": t.bars_held, "exit_reason": t.exit_reason} for t in run.trades[-_TRADES_SHOWN:]],
        "notes": [*_notes(len(versions), build, build_hold, check, run), *data_notes_v1(partial, bars.size, left_out)],
        "limitations": [
            *LIMITATIONS_V1,
            "A result here is an idea to examine. It does not admit a strategy, and nothing is traded.",
            "The check part counts once. If you change the rules after seeing it, it is no longer a check.",
            *price_ceiling_v1(view.series.tier_ceiling),
        ],
    }


def data_notes_v1(partial: int, candles: int, left_out: int) -> list[str]:
    out = []
    if partial:
        out.append(f"{partial} of {candles} candles lack some of their minutes. Their highest and lowest price may be wrong.")
    if left_out:
        out.append(f"{left_out} later candles were left out. They are kept closed for one final test.")
    return out


def price_ceiling_v1(tier: str) -> list[str]:
    """What the prices themselves can support, in words. An unknown tier supports nothing."""
    if tier == "T4_FIRST_PARTY_CAPTURE":
        return []
    if tier == "T0_SYNTHETIC":
        return ["These prices are generated. They say nothing about a market."]
    return ["It is not recorded when these prices became known. They describe the past and cannot prove what was possible then."]


def account_curve_v1(run: RuleRunV1, hold: RuleRunV1) -> list[dict[str, Any]]:
    """The account at evenly spaced closes, the last one included."""
    count = len(run.equity)
    step = max(1, -(-count // _CURVE_POINTS))
    picked: Sequence[int] = sorted({*range(0, count, step), count - 1})
    return [{"at": run.times[i].isoformat(), "strategy": _text(run.equity[i].quantize(Decimal("0.01"))),
             "hold": _text(hold.equity[min(i, len(hold.equity) - 1)].quantize(Decimal("0.01")))} for i in picked]  # a lost account stays lost


def strategy_catalogue_v1() -> dict[str, Any]:
    """What a rule can use, for the form."""
    return {
        "version": STRATEGY_BUILDER_VERSION_V1, "bar_fields": list(BAR_FIELDS_V1), "operators": list(OPERATORS_V1),
        "features": [{"kind": item.kind, "group": item.group, "unit": item.unit, "definition": item.definition,
                      "lengths": [{"name": name, "lowest": lowest} for name, lowest in item.lengths]} for item in FEATURES_V1.values() if item.needs is None],
        "continuous_frame_kinds": sorted(CONTINUOUS_FRAME_KINDS_V1), "maximum_versions": MAX_VERSIONS_V1,
    }


class StrategyTestRequest(BaseModel):
    """Every field may be absent so that it can be asked for by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    series: str | None = Field(default=None, max_length=128)
    timeframe: str | None = Field(default=None, max_length=3)
    strategy: dict[str, Any] | None = None
    costs: dict[str, Any] | None = None
    capital: str | None = Field(default=None, max_length=64)
    check_percent: str | None = Field(default=None, max_length=64)
    chosen: dict[str, str] | None = None


def strategy_refusal_v1(reasons: Sequence[PlanReason]) -> HTTPException:
    return HTTPException(status_code=422, detail={
        "code": "STRATEGY_TEST_REFUSED", "reasons": [reason.payload() for reason in reasons]})


class StrategyTesterV1:
    """One test from request to answer. The builder and the log of saved tests share one, and with it its few places."""

    def __init__(self, *, series_ref: Callable[[str, Any], ChartSeriesRefView], research_root: Callable[[], Path | None]) -> None:
        self._series_ref, self._research_root = series_ref, research_root
        self.places = BoundedSemaphore(MAX_AT_ONCE_V1)

    def __call__(self, request: StrategyTestRequest, dashboard: Any) -> dict[str, Any]:
        reasons: list[PlanReason] = []
        if not request.series:
            reasons.append(PlanReason("missing_input", "series", "Choose the market data to test on."))
        if request.timeframe not in CHART_TIMEFRAMES_V1:
            reasons.append(PlanReason("missing_input", "timeframe", "Choose the length of a candle."))
        capital = read_number(request.capital, "capital", "The starting amount", "positive", reasons)
        check = read_number(request.check_percent, "check_percent", "The part kept for the check", "non_negative", reasons)
        if check is not None and check > 50:
            reasons.append(PlanReason("out_of_range", "check_percent", "At most half of the candles can be kept for the check."))
        strategy = costs = None
        try:
            strategy = parse_rule_strategy_v1(request.strategy or {})
        except RuleStrategyRefused as refused:
            reasons += refused.reasons
        try:
            costs = parse_costs_v1(request.costs or {})
        except RuleStrategyRefused as refused:
            reasons += refused.reasons
        if reasons or strategy is None or costs is None or capital is None or check is None or not request.series:
            raise strategy_refusal_v1(reasons)
        series, root = self._series_ref(request.series, dashboard), self._research_root()
        if root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        if not self.places.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Other strategy tests are still running. Try again in a moment.")
        try:
            return _answer(series, root, str(request.timeframe), strategy, costs, capital, check, request.chosen)
        finally:
            self.places.release()


def read_test_candles_v1(series: ChartSeriesRefView, root: Path, timeframe: str) -> ChartCandlesView:
    """The candles every test of one series uses: the last ones before the holdout."""
    try:
        return read_chart_candles_v1(series, research_root=root, timeframe=timeframe, limit=MAX_CHART_CANDLES_V1,
                                     end=UNTOUCHED_HOLDOUT_BOUNDARY_V1)
    except ChartTimeframeUnavailable as error:
        raise HTTPException(status_code=404, detail="Chart timeframe unavailable for this series.") from error
    except Exception as error:
        raise HTTPException(status_code=503, detail="Chart candles unavailable.") from error


def _answer(series: ChartSeriesRefView, root: Path, timeframe: str, strategy: RuleStrategyV1, costs: CostAssumptionsV1,
            capital: Decimal, check: Decimal, chosen: Mapping[str, str] | None) -> dict[str, Any]:
    view = read_test_candles_v1(series, root, timeframe)
    try:
        return build_strategy_test_v1(view, strategy, costs, capital=capital, check_percent=check, chosen=chosen)
    except RuleStrategyRefused as refused:
        raise strategy_refusal_v1(refused.reasons) from refused
    except RuleStrategyEngineError as error:
        raise HTTPException(status_code=503, detail="The candles cannot be tested as recorded.") from error


def strategy_builder_router_v1(*, operator: Callable[..., Any], queries: Callable[..., Any], tester: StrategyTesterV1) -> APIRouter:
    """The protected routes. The app's own guards and catalogue lookup are passed in, never re-implemented."""
    router = APIRouter()

    @router.get("/strategy-builder/catalogue")
    def catalogue(_: None = Depends(operator)) -> dict[str, Any]:
        return strategy_catalogue_v1()

    @router.post("/strategy-builder/test")
    def test_strategy(request: StrategyTestRequest, _: None = Depends(operator), dashboard: Any = Depends(queries)) -> dict[str, Any]:
        return tester(request, dashboard)

    return router


__all__ = [
    "CONTINUOUS_FRAME_KINDS_V1",
    "MAX_VERSIONS_V1",
    "STRATEGY_BUILDER_VERSION_V1",
    "StrategyTestRequest",
    "StrategyTesterV1",
    "account_curve_v1",
    "bars_from_candles_v1",
    "before_the_holdout_v1",
    "build_strategy_test_v1",
    "candles_hash_v1",
    "data_notes_v1",
    "price_ceiling_v1",
    "read_test_candles_v1",
    "shown_measures_v1",
    "shown_v1",
    "strategy_builder_router_v1",
    "strategy_catalogue_v1",
    "strategy_refusal_v1",
]
