"""A strategy against the rules of a trading evaluation: what would have happened from every possible first day.

``RESEARCH_ONLY``. Pure: no I/O, no clock. The rules are one versioned ``prop_firm_rulebook_v1``; its content hash is part
of the answer, so two versions of a rulebook never share a result. Nothing is assumed about a firm, and no result says that
an evaluation would be passed: a firm decides that itself.

How it works
------------
* Every trading day of the firm (from one daily reset to the next, in the firm's time zone) is one possible first day. The
  strategy is run again from that day with an empty account of the size in the rulebook. Nothing is taken over from an
  earlier run, and nothing after the window is read.
* A window is ``days`` trading days long. Only days whose whole window lies inside the candles are used. Keeping shorter
  windows would favor whatever ends quickly.
* An account ends at the first broken rule or when the target is reached: at a close, with the profit target and the
  minimum number of trading days both fulfilled. A trading day is one on which a position was opened or made larger; closing
  one does not count, and that enlarging does is our reading. A target on the balance also needs the equity to be there, because the open positions must still be
  closed; the costs of closing them are not taken off. Whatever is undecided at the end of the window stays open.

Two readings
------------
Candles do not show the path of the account inside them, and many firms count open losses at every moment.

* ``at_closes``: the account is only looked at when a candle closes. Rules are broken too rarely.
* ``inside_candles``: the best value inside every candle comes first and raises a trailing limit, then the worst one comes,
  and only then the close can reach the target. Rules are broken too often.

A rule on the balance uses the balance at the close in both readings. A target that is touched and lost again inside one
candle is seen by neither.

Refusals
--------
A rulebook with a missing value, a market that the rulebook does not allow and candles that run across the daily reset are
refused. Restrictions around news and weekends need a calendar and are named as not checked. A window that touches a reset
which does not exist or exists twice (change of the clocks) is reported as unresolved.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Final

from .prop_firm_rulebook_v1 import (
    BEST_DAY_V1,
    NOT_IN_RULEBOOK,
    DailyLossRuleV1,
    DailyReferenceV1,
    DrawdownKindV1,
    DrawdownLockV1,
    DrawdownRuleV1,
    LimitComparisonV1,
    MoneyBasisV1,
    ProfitTargetRuleV1,
    PropFirmRulebookV1,
    RulebookStatusV1,
    load_zone_v1,
    local_wall_time_to_utc_v1,
)
from .rule_strategy_engine_v1 import AccountBarV1

PROP_FIRM_SIMULATION_VERSION_V1: Final = "prop-firm-simulation-v2"
AT_CLOSES: Final = "at_closes"
INSIDE_CANDLES: Final = "inside_candles"

TARGET: Final = "TARGET_REACHED"
DAILY: Final = "DAILY_LOSS"
DRAWDOWN: Final = "MAXIMUM_DRAWDOWN"
LEVERAGE: Final = "MAXIMUM_LEVERAGE"
LOST: Final = "ACCOUNT_LOST"
OPEN: Final = "STILL_OPEN"
UNRESOLVED: Final = "UNRESOLVED"
OUTCOMES_V1: Final = (TARGET, DRAWDOWN, DAILY, LEVERAGE, LOST, OPEN, UNRESOLVED)

LIMITATIONS_V1: Final = (
    "This describes past prices and the rules as they were entered. It is not a firm's decision and no forecast.",
    "Neighboring first days share most of their candles. The number of separate windows says how much evidence there is.",
    "The account is kept in the currency of the prices. Another account currency would change the results.",
    "Rules that the rulebook cannot express, such as a time limit for one trade, are not checked.",
)

#: ``runner(start, stop, capital)``: the account during the candles ``[start, stop)``, begun empty at ``start``.
RunnerV1 = Callable[[int, int, Decimal], Sequence[AccountBarV1]]


class PropFirmSimulationRefused(ValueError):
    """The question cannot be answered; ``code`` and ``detail`` say why."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code, self.detail = code, detail
        super().__init__(f"{code}:{detail}" if detail else code)


@dataclass(frozen=True, slots=True)
class AttemptV1:
    """One first day in one reading. ``days`` counts the trading days until the end, the first one included."""

    started_at: datetime
    outcome: str
    days: int | None = None
    ended_at: datetime | None = None
    value: Decimal | None = None  # what was measured when the account ended
    limit: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ReadingV1:
    attempts: tuple[AttemptV1, ...]

    def counts(self) -> dict[str, int]:
        return {name: sum(item.outcome == name for item in self.attempts) for name in OUTCOMES_V1}

    def typical_days(self, outcome: str) -> int | None:
        """The (lower) middle number of days until this end, or ``None`` when it never happened."""
        days = sorted(item.days for item in self.attempts if item.outcome == outcome and item.days is not None)
        return days[(len(days) - 1) // 2] if days else None


@dataclass(frozen=True, slots=True)
class PropFirmSimulationV1:
    rulebook_hash: str
    days: int
    separate_windows: int  # windows that share no candle: the honest size of the sample
    readings: dict[str, ReadingV1]
    not_checked: tuple[str, ...]
    limitations: tuple[str, ...] = LIMITATIONS_V1


class _Days:
    """The trading days of the firm. A reset that does not exist or exists twice is ``None``."""

    def __init__(self, rules: dict[str, Any]) -> None:
        self._zone, self._wall = load_zone_v1(rules["time_zone"]), rules["daily_reset_local_time"]
        self._known: dict[int, datetime | None] = {}

    def reset(self, day: int) -> datetime | None:
        if day not in self._known:
            self._known[day] = local_wall_time_to_utc_v1(datetime.fromordinal(day).date(), self._wall, self._zone)
        return self._known[day]

    def of(self, at: datetime) -> int | None:
        """The day number whose trading day holds ``at``, or ``None`` if that cannot be said."""
        today = at.astimezone(self._zone).date().toordinal()
        for day in (today, today - 1):
            reset = self.reset(day)
            if reset is None:
                return None
            if reset <= at:
                return day
        return None  # pragma: no cover - a local day has a reset at or before every one of its moments, or the day before has

    def inside(self, first: int, last: int) -> bool:
        """Every reset from ``first`` to ``last`` exists exactly once."""
        return all(self.reset(day) is not None for day in range(first, last + 1))


def simulate_prop_firm_v1(rulebook: PropFirmRulebookV1, opens: Sequence[datetime], step: timedelta, runner: RunnerV1, *,
                          markets: Sequence[str], days: int, first: int = 0, stop: int | None = None,
                          every: int = 1) -> PropFirmSimulationV1:
    """Try every trading day that begins at or after the candle ``first`` as the first day of an evaluation.

    ``opens`` are the opens of the candles ``runner`` counts in, ``step`` is their length. Candles before ``first`` only
    warm the strategy up. No candle at or after ``stop`` is read. ``every`` tries only each n-th first day, to save time.
    """
    if rulebook.status is not RulebookStatusV1.CONFIGURED:
        raise PropFirmSimulationRefused("rulebook_incomplete", ",".join(rulebook.missing))
    rules = dict(rulebook.rules)
    allowed = rules["allowed_instruments"]
    outside = sorted(set(markets) - set(allowed)) if allowed != NOT_IN_RULEBOOK else []
    if not markets or outside:
        raise PropFirmSimulationRefused("market_not_allowed", ",".join(outside))
    end = len(opens) if stop is None else stop
    if isinstance(days, bool) or not isinstance(days, int) or days < 1 or every < 1 or not 0 <= first < end <= len(opens):
        raise PropFirmSimulationRefused("window_invalid")

    clock = _Days(rules)
    day_of = [clock.of(at) for at in opens[first:end]]
    begins: list[tuple[int, int | None]] = []  # the first candle of every trading day
    for index, day in enumerate(day_of, first):
        following = None if day is None else clock.reset(day + 1)
        if following is not None and opens[index].astimezone(UTC) + step > following:
            raise PropFirmSimulationRefused("candles_cross_the_daily_reset", opens[index].isoformat())
        if index == first or day != day_of[index - first - 1]:
            begins.append((index, day))
    # The candles may begin in the middle of a day. That day is not a whole first day.
    if begins and begins[0][1] is not None and clock.reset(begins[0][1]) != opens[first]:
        begins.pop(0)

    capital: Decimal = rules["initial_balance"]
    found: dict[str, list[AttemptV1]] = {AT_CLOSES: [], INSIDE_CANDLES: []}
    separate, free_from = 0, opens[first]
    for index, day in begins[::every]:
        # One candle more than the window: the engine closes every position at the end of a run, and that must not count.
        if day is None or not clock.inside(day, day + days):
            over = opens[index] + timedelta(days=days + 1)
            if over <= opens[end - 1]:
                for attempts in found.values():
                    attempts.append(AttemptV1(opens[index], UNRESOLVED))
            continue
        until = clock.reset(day + days)
        assert until is not None  # nosec B101 - checked by inside()
        after = bisect_left(opens, until, index, end)
        if after >= end:
            break
        if opens[index] >= free_from:
            separate, free_from = separate + 1, until
        account = [bar for bar in runner(index, after + 1, capital) if bar.opened_at < until]
        for name, attempts in found.items():
            attempts.append(_attempt(rules, capital, account, clock, day, inside=name == INSIDE_CANDLES))
    if not found[AT_CLOSES]:
        raise PropFirmSimulationRefused("no_whole_window")
    return PropFirmSimulationV1(
        rulebook.content_hash, days, separate, {name: ReadingV1(tuple(attempts)) for name, attempts in found.items()},
        (*(name for name in ("news_event_restriction", "weekend_restriction") if rules[name] != NOT_IN_RULEBOOK),
         # Without a target nothing says when the share is measured; a rulebook that is silent about it is not "no such rule".
         *([BEST_DAY_V1] if (share := rules.get(BEST_DAY_V1)) is None or (share != NOT_IN_RULEBOOK and rules["profit_target"] == NOT_IN_RULEBOOK) else [])))


def _attempt(rules: dict[str, Any], capital: Decimal, account: Sequence[AccountBarV1], clock: _Days, first_day: int, *,
             inside: bool) -> AttemptV1:
    """Follow one account until it ends. The rules are those of ``evaluate_prop_rules_v1``."""
    quantum: Decimal = rules["money_quantum"]
    touching = rules["limit_comparison"] is LimitComparisonV1.BREACH_AT_OR_BELOW_FLOOR
    daily = rules["daily_loss"] if isinstance(rules["daily_loss"], DailyLossRuleV1) else None
    drawdown = rules["maximum_drawdown"] if isinstance(rules["maximum_drawdown"], DrawdownRuleV1) else None
    target = rules["profit_target"] if isinstance(rules["profit_target"], ProfitTargetRuleV1) else None
    leverage = rules["maximum_leverage"] if isinstance(rules["maximum_leverage"], Decimal) else None
    share = rules.get(BEST_DAY_V1) if isinstance(rules.get(BEST_DAY_V1), Decimal) else None
    needed = 0 if rules["minimum_trading_days"] == NOT_IN_RULEBOOK else rules["minimum_trading_days"]

    def money(value: Decimal) -> Decimal:
        return value.quantize(quantum, rounding=ROUND_HALF_EVEN)

    started = account[0].opened_at
    balance = equity = peak = reference = capital
    day, traded = first_day, set[int]()
    morning, best_day = capital, Decimal(0)  # closed profit only, as the balance has it

    def ended(outcome: str, bar: AccountBarV1, value: Decimal | None = None, limit: Decimal | None = None) -> AttemptV1:
        return AttemptV1(started, outcome, day - first_day + 1, bar.closed_at, value, limit)

    for bar in account:
        today = clock.of(bar.opened_at)
        assert today is not None  # nosec B101 - every reset of the window was checked
        if today != day:
            # Between two candles nothing changes: a position never lasts over a hole.
            day = today
            best_day, morning = max(best_day, balance - morning), balance
            reference = balance if daily is None or daily.reference is DailyReferenceV1.START_OF_DAY_BALANCE else max(balance, equity)
            if drawdown is not None and drawdown.kind is DrawdownKindV1.TRAILING_END_OF_DAY:
                peak = max(peak, balance if drawdown.peak_basis is MoneyBasisV1.BALANCE else equity)
        balance, equity = money(bar.balance), money(bar.equity)
        worst = money(bar.lowest) if inside else equity
        if bar.entered:
            traded.add(day)
        if drawdown is not None:
            if drawdown.kind is DrawdownKindV1.TRAILING_INTRADAY:
                best = money(bar.highest) if inside else equity
                peak = max(peak, balance if drawdown.peak_basis is MoneyBasisV1.BALANCE else best)
            floor = (capital if drawdown.kind is DrawdownKindV1.STATIC else peak) - drawdown.amount
            if drawdown.lock is DrawdownLockV1.LOCK_AT_INITIAL_BALANCE:
                floor = min(floor, capital)
            measured = balance if drawdown.measured_on is MoneyBasisV1.BALANCE else worst
            if measured < floor or (touching and measured == floor):
                return ended(DRAWDOWN, bar, measured, floor)
        if daily is not None:
            floor = reference - daily.amount
            measured = balance if daily.measured_on is MoneyBasisV1.BALANCE else worst
            if measured < floor or (touching and measured == floor):
                return ended(DAILY, bar, measured, floor)
        if leverage is not None and money(bar.exposure) > leverage * equity:
            return ended(LEVERAGE, bar, money(bar.exposure), leverage)
        if equity <= 0:
            return ended(LOST, bar)
        if target is not None and len(traded) >= needed:
            measured = min(balance, equity) if target.measured_on is MoneyBasisV1.BALANCE else equity
            # Too much of it on one day breaks nothing: the account goes on until the share is small enough.
            # Closing what is open now would move its gain or loss into this day, so the share must also hold then.
            even = share is None or all(max(best_day, money_now - morning) * 100 <= share * (money_now - capital) for money_now in (balance, equity))
            if measured - capital >= target.amount and even:
                return ended(TARGET, bar, measured, capital + target.amount)
    return AttemptV1(started, OPEN)


__all__ = [
    "AT_CLOSES",
    "DAILY",
    "DRAWDOWN",
    "INSIDE_CANDLES",
    "LEVERAGE",
    "LIMITATIONS_V1",
    "LOST",
    "OPEN",
    "OUTCOMES_V1",
    "PROP_FIRM_SIMULATION_VERSION_V1",
    "TARGET",
    "UNRESOLVED",
    "AttemptV1",
    "PropFirmSimulationRefused",
    "PropFirmSimulationV1",
    "ReadingV1",
    "simulate_prop_firm_v1",
]
