"""Run a saved strategy test again, on one market or on several, from any candle of it.

``RESEARCH_ONLY``. Pure: the caller brings request and result as ``strategy_log_v1`` stored them, and the candles. Used by
everything that asks a new question about a saved test. The candles must be the ones of the test, or nothing is run.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Final

from .instrument_chart_v1 import CHART_TIMEFRAMES_V1, ChartCandlesView
from .multi_market_builder_v1 import markets_hash_v1, panel_from_candles_v1
from .multi_market_engine_v1 import (
    SURVIVORS_V1,
    LinesV1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
)
from .rule_strategy_engine_v1 import (
    AccountBarV1,
    LineV1,
    RuleRunV1,
    parse_costs_v1,
    run_rule_strategy_v1,
)
from .rule_strategy_v1 import FeatureKeyV1, parse_rule_strategy_v1
from .strategy_builder_v1 import (
    bars_from_candles_v1,
    before_the_holdout_v1,
    candles_hash_v1,
    data_notes_v1,
    price_ceiling_v1,
)

SYNTHETIC_TIER_V1: Final = "T0_SYNTHETIC"  # one generated market is enough to make a result about no market

#: ``(first, stop, capital, book)``: one account over the candles ``[first, stop)``, flat at the beginning.
RunV1 = Callable[[int, int, Decimal, list[AccountBarV1] | None], RuleRunV1]


class CandlesChangedV1(ValueError):
    """The recorded candles are not the ones of the saved test."""

    code: Final = "candles_changed_since_the_test"
    message: Final = "The prices changed since this test was saved. Run it again in the builder and save it."


@dataclass(frozen=True, slots=True)
class SavedTestV1:
    markets: list[str]
    timeframe: str
    step: timedelta
    opens: Sequence[datetime] = field(repr=False)
    run: RunV1
    identity: str
    start: int  # the first candle that could be traded, and the first one of the check part
    cut: int  # the number of candles without a check part
    capital: Decimal
    tier: str
    notes: list[str]
    limitations: tuple[str, ...]
    price_ceiling: tuple[str, ...]

    @property
    def parts(self) -> list[tuple[str, int, int]]:
        size = len(self.opens)
        return [("build", self.start, self.cut), *([("check", self.cut, size)] if self.cut < size else [])]


def saved_test_series_v1(asked: Mapping[str, Any]) -> list[str]:
    return [str(item) for item in asked.get("markets") or [asked["series"]]]


def replay_saved_test_v1(views: Sequence[ChartCandlesView], asked: Mapping[str, Any], result: Mapping[str, Any]) -> SavedTestV1:
    """The chosen version of a saved test. ``views`` are the candles of ``saved_test_series_v1`` in that order."""
    known, data = [before_the_holdout_v1(view) for view in views], result["data"]
    several = "markets" in asked
    if (markets_hash_v1([view for view, _ in known]) if several else candles_hash_v1(known[0][0])) != data["candles_sha256"]:
        raise CandlesChangedV1(CandlesChangedV1.code)
    costs = parse_costs_v1(asked["costs"])
    run: RunV1
    limitations: tuple[str, ...]
    if several:
        panel, plan, lines = panel_from_candles_v1([view for view, _ in known]), parse_multi_market_strategy_v1(asked["strategy"]), LinesV1()

        def run_several(first: int, stop: int, capital: Decimal, book: list[AccountBarV1] | None) -> RuleRunV1:
            return run_multi_market_v1(panel, plan, costs, capital=capital, start=first, stop=stop, lines=lines, book=book).account

        markets, opens, run, identity, limitations = [item.name for item in panel.markets], panel.slots, run_several, plan.content_hash, (SURVIVORS_V1,)
        notes = [f"{view.series.instrument or view.series.label}: {note}" for view, left_out in known
                 for note in data_notes_v1(sum(not c.complete for c in view.candles), len(view.candles), left_out)]
    else:
        (view, left_out), = known
        bars, strategy = bars_from_candles_v1(view), parse_rule_strategy_v1(asked["strategy"]).resolve(result["chosen"])
        features = dict[FeatureKeyV1, LineV1]()

        def run_one(first: int, stop: int, capital: Decimal, book: list[AccountBarV1] | None) -> RuleRunV1:
            return run_rule_strategy_v1(bars, strategy, costs, capital=capital, start=first, stop=stop, lines=features, book=book)

        markets, opens, run, identity, limitations = [view.series.instrument or view.series.label], bars.open_at, run_one, strategy.variant_hash, ()
        notes = data_notes_v1(sum(not c.complete for c in view.candles), bars.size, left_out)
    timeframe, tiers = known[0][0].timeframe, sorted({view.series.tier_ceiling for view in views})
    return SavedTestV1(
        markets=markets, timeframe=timeframe, step=timedelta(seconds=CHART_TIMEFRAMES_V1[timeframe]), opens=opens, run=run, identity=identity,
        start=opens.index(datetime.fromisoformat(data["build_from"])),
        cut=len(opens) if data["check_from"] is None else opens.index(datetime.fromisoformat(data["check_from"])),
        capital=Decimal(asked["capital"]), tier=SYNTHETIC_TIER_V1 if SYNTHETIC_TIER_V1 in tiers else tiers[0], notes=notes,
        limitations=limitations, price_ceiling=tuple(dict.fromkeys(line for tier in tiers for line in price_ceiling_v1(tier))))


__all__ = ["SYNTHETIC_TIER_V1", "CandlesChangedV1", "RunV1", "SavedTestV1", "replay_saved_test_v1", "saved_test_series_v1"]
