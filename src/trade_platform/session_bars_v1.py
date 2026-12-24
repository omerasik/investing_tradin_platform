"""Bars of an exchange-traded share: sessions, splits, dividends and the end of a listing, for the exact strategy engines.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no provider. The caller brings the calendar, the prices as they were traded and
the corporate actions; nothing is guessed when one of them is missing.

Time
----
A share trades in sessions. Nights, weekends and holidays are no holes in its data: the session after Friday's is
Monday's. :class:`SessionCalendarV1` holds the sessions, and only a session of the calendar without a price is a hole.

One price that carries everything
---------------------------------
An engine that holds a fixed number of units needs a price that already contains what a holder received. The series
starts with one share. A split multiplies the shares. A cash dividend buys more of the same share at the open of the
session that trades without it. The bar shows the value of those shares.

* The adjustment runs *forward* from the first bar. A later split or dividend therefore never changes an earlier bar, which
  the usual backward adjustment does. The level is not a price anybody paid; only its changes mean something.
* Reinvesting costs nothing here and no tax is taken off. That is a little too good.

The end of a listing
--------------------
Prices that stop before the calendar does are refused without a delisting that says what a holder received. With one, the
payment is the close of the session after the last price, so a holder bears it. A payment of zero is kept as one
hundred-millionth of the last price, because a series cannot continue from zero.

A price that opens at 1.8 times the close before it, or at less than its 1.8th part, is usually a split nobody recorded.
It is refused until a split explains it or the caller confirms that session.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from itertools import pairwise
from typing import Final

from .corporate_actions import CorporateAction, CorporateActionError, CorporateActionType
from .rule_strategy_engine_v1 import DAYS_PER_YEAR_V1, BarSeriesV1, RuleStrategyEngineError

UNEXPLAINED_JUMP_V1: Final = Decimal("1.8")
SESSION_LIMITATIONS_V1: Final[tuple[str, ...]] = (
    "Dividends buy more of the same share at once, without tax and without costs. In reality you get a little less.",
)

_PRECISION: Final = 28
_NOTHING_LEFT: Final = Decimal("1E-8")
_YEAR: Final = timedelta(days=DAYS_PER_YEAR_V1)


@dataclass(frozen=True, slots=True)
class SessionCalendarV1:
    """The sessions of one exchange in time order, each as its opening and closing time."""

    sessions: tuple[tuple[datetime, datetime], ...] = field(repr=False)

    def __post_init__(self) -> None:
        if len(self.sessions) < 2:
            raise RuleStrategyEngineError("too_few_sessions")
        before: datetime | None = None
        for opened, closed in self.sessions:
            if opened.tzinfo is None or closed.tzinfo is None:
                raise RuleStrategyEngineError("session_time_must_be_timezone_aware")
            if opened >= closed or (before is not None and opened < before):
                raise RuleStrategyEngineError("sessions_overlap_or_are_out_of_order")
            before = closed

    @property
    def bars_per_year(self) -> Decimal:
        """Sessions in a year of 365 days, measured on this calendar."""
        return Decimal(len(self.sessions) - 1) * (_YEAR // timedelta(seconds=1)) / ((self.sessions[-1][0] - self.sessions[0][0]) // timedelta(seconds=1))


@dataclass(frozen=True, slots=True)
class SessionPriceV1:
    """One session of one share, as it was traded: not adjusted for anything."""

    opened: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


def session_bars_v1(calendar: SessionCalendarV1, prices: Sequence[SessionPriceV1], actions: Iterable[CorporateAction] = (), *,
                    currency: str, confirmed_jumps: frozenset[datetime] = frozenset()) -> BarSeriesV1:
    """The bars of one share on ``calendar``. Refuses prices, actions or an end that are not fully explained."""
    places = {opened: index for index, (opened, _) in enumerate(calendar.sessions)}
    if len(prices) < 2:
        raise RuleStrategyEngineError("too_few_bars")
    at = [places.get(price.opened, -1) for price in prices]
    if min(at) < 0:
        raise RuleStrategyEngineError("price_outside_the_calendar")
    if any(later <= earlier for earlier, later in pairwise(at)):
        raise RuleStrategyEngineError("prices_are_out_of_order")
    for price in prices:
        values = (price.open, price.high, price.low, price.close, price.volume)
        if any(not isinstance(value, Decimal) or not value.is_finite() for value in values):
            raise RuleStrategyEngineError("bar_values_must_be_finite_decimals")
        if price.low <= 0 or price.low > min(price.open, price.close) or price.high < max(price.open, price.close) or price.volume < 0:
            raise RuleStrategyEngineError("bar_values_contradict_each_other")

    splits, dividends, end = _by_bar(calendar, at, actions, currency)
    if end is None and at[-1] != len(calendar.sessions) - 1:
        raise RuleStrategyEngineError("prices_stop_without_a_reason")
    if end is not None and at[-1] == len(calendar.sessions) - 1:
        raise RuleStrategyEngineError("calendar_ends_before_the_payment")

    rows: list[tuple[Decimal, ...]] = []
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        shares = split_only = Decimal(1)
        before: SessionPriceV1 | None = None
        for index, price in enumerate(prices):
            ratio = splits.get(index, Decimal(1))
            if before is not None and price.opened not in confirmed_jumps:
                change = price.open * ratio / before.close
                if not 1 / UNEXPLAINED_JUMP_V1 < change < UNEXPLAINED_JUMP_V1:
                    raise RuleStrategyEngineError(f"unexplained_jump:{price.opened.isoformat()}")
            shares *= ratio * (1 + dividends.get(index, Decimal(0)) / price.open)
            split_only *= ratio
            rows.append((price.open * shares, price.high * shares, price.low * shares, price.close * shares, price.volume / split_only))
            before = price
        if end is not None:
            last = rows[-1][3]
            left = max(end * shares, last * _NOTHING_LEFT)
            rows.append((last, max(last, left), min(last, left), left, Decimal(0)))
            at.append(at[-1] + 1)
    run_start: list[int] = []
    for index, place in enumerate(at):
        run_start.append(run_start[-1] if index and place == at[index - 1] + 1 else index)
    columns = list(zip(*rows, strict=True))
    return BarSeriesV1(
        open_at=tuple(calendar.sessions[place][0].astimezone(UTC) for place in at),
        close_at=tuple(calendar.sessions[place][1].astimezone(UTC) for place in at),
        open=columns[0], high=columns[1], low=columns[2], close=columns[3], volume=columns[4], run_start=tuple(run_start),
        bars_per_year=calendar.bars_per_year)


def _by_bar(calendar: SessionCalendarV1, at: Sequence[int], actions: Iterable[CorporateAction],
            currency: str) -> tuple[dict[int, Decimal], dict[int, Decimal], Decimal | None]:
    """Splits and dividends by the first bar that trades after them, and what a holder got at the end of the listing."""
    splits: dict[int, Decimal] = {}
    dividends: dict[int, Decimal] = {}
    end: Decimal | None = None
    opens = [calendar.sessions[place][0] for place in at]
    for action in actions:
        try:
            action.validate()
        except CorporateActionError as error:
            raise RuleStrategyEngineError(f"corporate_action_refused:{error}") from error
        if action.action_type is CorporateActionType.SYMBOL_CHANGE:
            continue  # the same share under another name
        if action.action_type is not CorporateActionType.SPLIT and action.currency != currency:
            raise RuleStrategyEngineError("corporate_action_in_another_currency")
        if action.action_type is CorporateActionType.DELISTING:
            if end is not None:
                raise RuleStrategyEngineError("two_ends_of_one_listing")
            if action.effective_at <= opens[-1]:
                raise RuleStrategyEngineError("prices_after_the_end_of_the_listing")
            end = action.cash_out_price
            continue
        index = next((i for i, opened in enumerate(opens) if opened >= action.effective_at), None)
        if index == 0:
            continue  # before the first bar: its price already contains it
        if index is None:
            raise RuleStrategyEngineError("corporate_action_after_the_last_price")
        if index in splits or (index in dividends and action.action_type is CorporateActionType.SPLIT):
            raise RuleStrategyEngineError(f"two_corporate_actions_on_one_day:{opens[index].isoformat()}")
        if action.action_type is CorporateActionType.SPLIT:
            assert action.ratio is not None  # nosec B101 - validated above
            splits[index] = action.ratio
        else:
            assert action.amount_per_share is not None  # nosec B101 - validated above
            dividends[index] = dividends.get(index, Decimal(0)) + action.amount_per_share  # a special one next to the regular one
    return splits, dividends, end


__all__ = ["SESSION_LIMITATIONS_V1", "UNEXPLAINED_JUMP_V1", "SessionCalendarV1", "SessionPriceV1", "session_bars_v1"]
