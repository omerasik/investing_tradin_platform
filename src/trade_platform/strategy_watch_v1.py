"""A saved strategy test against the trades that were made with it since: "Is it still working?"

``RESEARCH_ONLY``. It calculates and stores nothing. The expectation comes from the trades of a saved test, run again on its
own candles. The trades since then come from the trade journal, which the reader typed (``USER_PROVIDED_UNVERIFIED``): all
closed trades of one setup. The alarm rule is ``strategy_fade_v1``.

* Only trades entered after the day on which the test was saved count. An earlier one may be the reason for the strategy.
* A trade counts with its net result as a part of the money in it, here and in the test, so sizes may differ.
* The trades of the check part are the expectation when there are enough of them. Otherwise both parts are used, and the
  answer says that the rules were chosen on the first one.
* Trades are taken in the order of their last day. The order within one day is unknown.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .instrument_chart_v1 import ChartCandlesView, ChartSeriesRefView
from .personal_revision_log_v1 import answered
from .personal_trade_journal_v1 import JournalTrade, net_result
from .rule_strategy_engine_v1 import RuleStrategyEngineError
from .rule_strategy_v1 import RuleStrategyRefused
from .saved_test_replay_v1 import (
    CandlesChangedV1,
    SavedTestV1,
    replay_saved_test_v1,
    saved_test_series_v1,
)
from .strategy_builder_v1 import read_test_candles_v1
from .strategy_fade_v1 import (
    FADE_VERSION_V1,
    FALSE_ALARMS_V1,
    MAX_EXPECTED_V1,
    MIN_EXPECTED_V1,
    strategy_fade_v1,
)
from .strategy_log_v1 import StrategyTestRevision
from .trade_planner_v1 import PlanReason

STRATEGY_WATCH_VERSION_V1: Final = "strategy-watch-v1"
_Q8: Final = Decimal("1E-8")

LIMITATIONS_V1: Final[tuple[str, ...]] = (
    "The trades since the test are the ones you typed. A trade you did not write down is missing here.",
    "The rule takes trades as independent. When good and bad times come in long phases, false alarms are more frequent: up to 16 of 100 instead of 5 in our measurements.",
    "An alarm does not say why. The strategy may have faded, the test may have been too good, or the trades may not have followed its rules.",
    "No alarm is no proof that the strategy works.",
)


class StrategyWatchRefused(ValueError):
    def __init__(self, code: str, field: str | None, message: str) -> None:
        super().__init__(code)
        self.reasons = [PlanReason(code, field, message)]


def expected_trades_v1(tested: SavedTestV1) -> tuple[list[Decimal], bool]:
    """The net result of every trade as a part of its money, and whether they come from the check part alone."""
    by_part: dict[str, list[Decimal]] = {}
    with localcontext(prec=28):
        for name, first, stop in tested.parts:
            by_part[name] = [(trade.net / (trade.quantity * trade.entry_price)).quantize(_Q8)
                             for trade in tested.run(first, stop, tested.capital, None).trades if trade.quantity > 0]
    check = by_part.get("check", [])
    alone = len(check) >= MIN_EXPECTED_V1
    return (check if alone else by_part["build"] + check)[-MAX_EXPECTED_V1:], alone


def trades_since_v1(trades: Iterable[JournalTrade], setup: str, saved_on: date) -> tuple[list[JournalTrade], dict[str, int]]:
    """Closed trades of ``setup`` entered after ``saved_on``, by their last day; and how many others there are."""
    same = [trade for trade in trades if trade.current.content.setup == setup]
    later = [trade for trade in same if trade.current.content.entry_date > saved_on]
    closed = [trade for trade in later if trade.current.content.closed]
    closed.sort(key=lambda trade: (trade.current.content.exit_date or date.max, trade.current.content.entry_date, trade.first.recorded_at))
    return closed, {"before_the_test": len(same) - len(later), "open": len(later) - len(closed)}


def _result(trade: JournalTrade) -> Decimal:
    content = trade.current.content
    net = net_result(content)
    assert net is not None  # nosec B101 - only closed trades are asked
    part = net / (Fraction(content.entry_price) * Fraction(content.quantity))
    with localcontext(prec=28):
        return (Decimal(part.numerator) / part.denominator).quantize(_Q8)


def _percent(share: Decimal) -> str:
    return format(share * 100, "f")


def strategy_watch_v1(views: Sequence[ChartCandlesView], saved: StrategyTestRevision, trades: Iterable[JournalTrade], setup: str) -> dict[str, Any]:
    asked, result, saved_on = saved.content.request, saved.content.result, saved.recorded_at.astimezone(UTC).date()
    try:
        tested = replay_saved_test_v1(views, asked, result)
    except CandlesChangedV1 as changed:
        raise StrategyWatchRefused(changed.code, "test_id", changed.message) from changed
    expected, alone = expected_trades_v1(tested)
    if len(expected) < MIN_EXPECTED_V1:
        raise StrategyWatchRefused("too_few_trades_in_the_test", "test_id", (
            f"This test has {len(expected)} trades. At least {MIN_EXPECTED_V1} are needed to know what to expect."))
    since, left_out = trades_since_v1(trades, setup, saved_on)
    found = strategy_fade_v1(expected, [_result(trade) for trade in since])
    watched = since[:found.watch]
    notes = []
    if not alone:
        notes.append("The check part has too few trades, so the trades of both parts are the expectation. The rules were chosen on the first part, "
                     "which makes the expectation too good and an alarm more likely.")
    if found.average <= 0:
        notes.append("An average trade did not earn money in the test. There is no edge that could fade.")
    if len(since) > found.watch:
        notes.append(f"The watch is over after {found.watch} trades. {len(since) - found.watch} later trades are not judged. Test the strategy again on newer prices.")
    late = sum(trade.entered_after_the_end for trade in watched)
    if late:
        notes.append(f"{late} of these trades {'was' if late == 1 else 'were'} written down only after the end. Bad trades are easily forgotten that way.")
    return {
        "version": STRATEGY_WATCH_VERSION_V1, "rule": FADE_VERSION_V1, "authority": "RESEARCH_ONLY", "setup": setup, "saved_on": saved_on.isoformat(),
        "expected": {"trades": found.expected_trades, "average_percent": _percent(found.average), "check_part_alone": alone},
        "watch": found.watch, "limit_percent": _percent(found.limit), "false_alarms_percent": _percent(FALSE_ALARMS_V1),
        "trades": [{"trade_id": str(trade.current.item_id), "closed_on": str(trade.current.content.exit_date), "instrument": trade.current.content.instrument_name,
                    "result_percent": _percent(_result(trade)), "behind_percent": _percent(behind)} for trade, behind in zip(watched, found.behind, strict=True)],
        "alarm_after": found.alarm_after, "as_far_behind_percent": None if found.as_far_behind is None else _percent(found.as_far_behind),
        "noticed_percent": None if found.noticed is None else _percent(found.noticed), "noticed_after": found.noticed_after,
        "left_out": {**left_out, "after_the_watch": len(since) - len(watched)},
        "notes": [*notes, *tested.notes], "limitations": [*LIMITATIONS_V1, *tested.limitations, *tested.price_ceiling],
    }


class StrategyWatchRequest(BaseModel):
    """Every field may be absent so that it can be asked for by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    test_id: str | None = Field(default=None, max_length=36)
    setup: str | None = Field(default=None, max_length=60)


def _refusal(reasons: Iterable[PlanReason]) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "STRATEGY_WATCH_REFUSED", "reasons": [reason.payload() for reason in reasons]})


def strategy_watch_router_v1(*, operator: Callable[..., Any], queries: Callable[..., Any], series_ref: Callable[[str, Any], ChartSeriesRefView],
                             research_root: Callable[[], Path | None], places: BoundedSemaphore,
                             saved: Callable[[Request, UUID], StrategyTestRevision]) -> APIRouter:
    """``places`` are the few that all strategy tests share."""
    router = APIRouter()

    @router.post("/strategy-watch")
    def watch(body: StrategyWatchRequest, request: Request, _: None = Depends(operator), dashboard: Any = Depends(queries)) -> Mapping[str, Any]:
        reasons, test_id = [], None
        try:
            test_id = UUID(body.test_id or "")
        except ValueError:
            reasons.append(PlanReason("missing_input", "test_id", "Choose a saved test."))
        if not body.setup:
            reasons.append(PlanReason("missing_input", "setup", "Choose the setup under which you wrote down the trades."))
        if reasons or test_id is None or body.setup is None:
            raise _refusal(reasons)
        journal = request.app.state.personal_trade_journal
        if journal is None:
            raise HTTPException(status_code=503, detail="Trade journal unavailable.")
        first = saved(request, test_id)
        trades = answered(journal.trades, unavailable="Trade journal unavailable.")
        chosen, root = [series_ref(item, dashboard) for item in saved_test_series_v1(first.content.request)], research_root()
        if root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        if not places.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Other strategy tests are still running. Try again in a moment.")
        try:
            views = [read_test_candles_v1(series, root, str(first.content.request["timeframe"])) for series in chosen]
            return strategy_watch_v1(views, first, trades, body.setup)
        except (StrategyWatchRefused, RuleStrategyRefused) as refused:
            raise _refusal(refused.reasons) from refused
        except RuleStrategyEngineError as error:
            raise HTTPException(status_code=503, detail="The candles cannot be tested as recorded.") from error
        finally:
            places.release()

    return router


__all__ = [
    "LIMITATIONS_V1", "STRATEGY_WATCH_VERSION_V1", "StrategyWatchRefused", "StrategyWatchRequest", "expected_trades_v1", "strategy_watch_router_v1",
    "strategy_watch_v1", "trades_since_v1",
]
