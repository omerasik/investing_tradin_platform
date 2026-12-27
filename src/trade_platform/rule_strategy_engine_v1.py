"""Exact engine for rule strategies: every decision, fill, cost and equity value in ``Decimal``.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no numpy. This is the reference: ``rule_strategy_kernel_v1`` searches fast in
binary floating point and must reproduce what this module decides (``tests/test_rule_strategy_kernel_v1``).

Timing
------
* A rule is read at the close of bar ``i`` and uses bars up to ``i``. What it decides happens at the *open of bar i+1*.
* Stops and targets rest in the market: they are checked against the range of every bar of the position, the entry bar
  included. A bar that opens beyond a level fills at its open. If one bar reaches both the stop and the target, the stop
  is assumed to have come first and the bar is counted as ambiguous, because a bar does not say which came first.
* A trailing stop follows the best price of *earlier* bars only: within one bar the order of high and low is unknown.
* A missing bar ends a *run*. Features start again from nothing, and an open position is closed at the last close before
  the hole. Nobody could have known that the hole was coming, so these exits are counted and shown.
* The window ends the same way: a position still open is closed at the last close.

Money
-----
Fee, half spread and slippage are percentages of the traded value, charged on both sides. Holding costs are a flat
percentage per year of the entry value; a perpetual contract's real funding changes every few hours, so this is a
scenario, not funding history. All five are required: a cost of zero is a statement, never a default.
Published funding (``funding_series_v1``) replaces the flat rate. Each payment leaves or enters the account at its own
instant, and the two cannot be combined, because that would charge the same thing twice. Where bars do not say whether a
position was still open, a payment that costs money is charged and one that earns money is not.
A position is sized so that its value *and* its entry cost fit into the chosen part of the equity: nothing is borrowed.
Units are not rounded to a lot size. Equity is marked at every close, before the cost of leaving. If the worst price of a
bar leaves nothing of the account and no stop was reached first, the account is lost there, even if the price came back.

Mark price, margin and liquidation (A-7)
----------------------------------------
Every position here is at most as large as the equity: nothing is borrowed, so the account is a margin account at one times
leverage at most. A perpetual contract on a venue is valued and liquidated at its *mark price*, not at the last trade: on
2020-03-13 ETHUSDT traded at 323 for a moment while its mark stood near 119. Bars that carry published mark prices
(:func:`with_marks_v1`) are therefore judged like this:

* *Stops and targets* rest on the traded price and fill at their level, or at the open of a bar that opens beyond them, with
  the costs of a trade (slippage included). That is the default of a stop order on the venues read here; a stop on the mark
  price is not modelled. The fill of a stop in a fast market can be worse than its level; only the declared slippage is charged.
* *Liquidation* is read from the mark price: the account is liquidated in the first bar in which its equity at the worst
  mark of the bar (the low for a long, the high for a short position) is not above the maintenance margin, the declared
  maintenance rate (:class:`MarginTermsV1`) times the value of the position at that mark. Open gains and losses, the costs
  of the position and the funding owed so far count. Without declared terms the rate is taken as zero: the account is then
  liquidated only where the mark leaves nothing, which is the most favourable case and never a basis for a pass.
* *A liquidated account is lost for good*: its equity is zero and the run ends there. A venue may leave a rest or take
  more, through its insurance fund and fees; neither is counted, so nothing can be won back by trading on after it.
* *Order within a bar.* Where the stop and the liquidation are read from one price series, the price passes the stop on
  its way to any worse price, so the stop comes first if the account still holds its margin there. Where the stop rests on
  the traded price and the liquidation on the mark, a bar does not say which came first: the liquidation is taken, the
  worse of the two, and the bar is counted (``ambiguous_liquidations``); so is a bar that reaches the target and the
  liquidation. A position that is left at the open of a bar (a gap beyond its stop or target, or a signal) is checked
  against the mark at that open only.
* :attr:`RuleRunV1.lowest_margin_ratio` is the lowest equity at the worst mark over the value of the position there. A run
  holds for every maintenance rate below it, and only for those: a result read without declared terms is stated with that
  condition ("holds while the maintenance rate stays below ..."), never as if no rate could matter. A fully paid long
  position keeps a ratio near one; a short position at one times its equity falls to a third when the mark rises by half.
* Returns value the account at the traded close of each bar, the price it could be closed at; the venue's own balance
  follows the mark. A traded close that leaves nothing still ends the run, although the mark may not have liquidated it.
* Bars without published mark prices (spot, shares) are judged by the traded price in the same way, and every run says
  which (``liquidation_basis``). Funding is paid on perpetual contracts only, so bars with funding must carry their mark,
  or be an invented market declared as such (``invented_marks_v1``). A mark price that is missing for a bar, or that does
  not fit its bar, is refused: it is never replaced by a traded price.

Sources, read 2026-12-27. Bybit V5 (bybit-exchange.github.io/docs/v5): ``order/create-order`` -- ``tpTriggerBy`` and
``slTriggerBy`` are ``MarkPrice``, ``IndexPrice``, "default: ``LastPrice``"; ``position`` -- ``positionMM`` is the
"maintenance margin calculated by mark price"; ``enum`` (``CreateByTakeOver_PassThrough``) -- a position that does not meet
its maintenance margin is taken over by the liquidation engine and closed at the bankruptcy price. Binance USD-M: its
documentation site was not readable from here (a challenge page); its own connector
(github.com/binance/binance-futures-connector-python, ``um_futures/account.py``) says that ``stopPrice`` is "triggered by
``MARK_PRICE``, ``CONTRACT_PRICE``. Default ``CONTRACT_PRICE``". That Binance liquidates at the mark is therefore not read
from its documentation here; it is the treatment that Bybit documents, and the one that a traded wick cannot trigger. No
maintenance rate is declared anywhere in this code: the venues publish only their current tiers, not the historical ones.

Comparing numbers
-----------------
Two values that differ by less than one part in 10^10 count as equal, also when a price reaches a stop or a target. Both
engines use this rule, so a tie that is exact here (two averages of the same prices) cannot flip on the last bit of a
float there. A value without a price scale, such as a z-score or a percentage, is compared with an absolute floor of the
same size.
"""

from __future__ import annotations

import itertools
from bisect import bisect_right
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any, Final

from .funding_series_v1 import (
    FundingByBarV1,
    FundingSeriesV1,
    funding_by_bar_v1,
    require_funding_v1,
)
from .rule_strategy_v1 import (
    FEATURES_V1,
    FeatureKeyV1,
    OperandV1,
    ResolvedRuleV1,
    ResolvedStrategyV1,
    RuleStrategyRefused,
)
from .technical_indicators_v1 import ema_line, wilder_line
from .trade_planner_v1 import PlanReason, read_number

ENGINE_VERSION_V1: Final = "rule-strategy-engine-v2"  # v2: liquidation at the mark price (A-7)
TIE_TOLERANCE_V1: Final = Decimal("1E-10")
DAYS_PER_YEAR_V1: Final = 365
_PRECISION: Final = 50
_MONEY: Final = Decimal("1E-12")  # NUMERIC(30, 12)
_ZERO, _ONE, _HUNDRED = Decimal(0), Decimal(1), Decimal(100)
_SECOND: Final = timedelta(seconds=1)
_STILL: Final = Decimal("1E-24")  # a variance of returns below this is rounding, not movement

EXIT_SIGNAL: Final = "SIGNAL"
EXIT_STOP: Final = "STOP_LOSS"
EXIT_TRAIL: Final = "TRAILING_STOP"
EXIT_TARGET: Final = "TAKE_PROFIT"
EXIT_TIME: Final = "HOLDING_TIME"
EXIT_GAP: Final = "DATA_GAP"
EXIT_END: Final = "WINDOW_END"

LIMITATIONS_V1: Final[tuple[str, ...]] = (
    "Past prices only. A good past result can be luck, above all after several versions were tried.",
    "Orders are assumed to fill completely at the open, the stop or the target. Market impact is not modelled.",
    "The holding cost is one flat rate. Real funding or borrowing cost changes over time.",
    "Positions are not rounded to a lot size, and leverage is not possible here.",
    ("Liquidation follows the mark price where it is published and the declared maintenance rate; a liquidated account is "
     "lost whole. A stop fills at its level or at a gapped open, plus the declared slippage."),
)
BASIS_MARK_V1: Final = "MARK"  # published mark prices
BASIS_TRADED_V1: Final = "TRADED"  # no mark price exists for these bars: spot or shares
BASIS_INVENTED_V1: Final = "INVENTED"  # an invented market: its one invented price is its mark


class RuleStrategyEngineError(ValueError):
    """The bars or the window cannot be evaluated honestly."""


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BarSeriesV1:
    """Bars in time order, cut into unbroken runs. ``run_start[i]`` is the index at which bar ``i``'s run begins."""

    open_at: tuple[datetime, ...]
    close_at: tuple[datetime, ...]
    open: tuple[Decimal, ...]
    high: tuple[Decimal, ...]
    low: tuple[Decimal, ...]
    close: tuple[Decimal, ...]
    volume: tuple[Decimal, ...]
    run_start: tuple[int, ...] = field(repr=False)
    bars_per_year: Decimal
    paid: tuple[Decimal, ...] | None = field(default=None, repr=False)  # see ``with_funding_v1``
    marks: tuple[tuple[Decimal, Decimal, Decimal, Decimal], ...] | None = field(default=None, repr=False)  # see ``with_marks_v1``
    mark_source: str | None = None  # None, MARK (published, in ``marks``) or INVENTED (``invented_marks_v1``)

    @property
    def size(self) -> int:
        return len(self.close)


def with_funding_v1(bars: BarSeriesV1, funding: FundingSeriesV1) -> BarSeriesV1:
    """The same bars, each with the rate that long positions paid in it, so that rules can read the funding.

    A payment at the very close of a bar belongs to the next one: at that instant a rule could not have seen it yet. A payment
    in a hole of the data belongs to no bar. Before the first and after the last record there would be no rate, not a zero one.
    """
    require_funding_v1(funding, bars.open_at[0], bars.close_at[-1])
    paid = [_ZERO] * bars.size
    for at, rate in zip(funding.at, funding.rate, strict=True):
        i = bisect_right(bars.close_at, at)
        if i < bars.size and bars.open_at[i] <= at:
            paid[i] += rate
    return replace(bars, paid=tuple(paid))


def with_marks_v1(bars: BarSeriesV1, rows: Iterable[Sequence[Any]]) -> BarSeriesV1:
    """The same bars, each with the published mark price of its interval: rows of ``(open_at, open, high, low, close)``.

    Every bar needs the mark bar that opens at the same instant; a missing, extra or contradictory one is refused by name. A
    mark bar is a series of its own, so its range is not required to lie inside the traded one.
    """
    marks: dict[datetime, tuple[Decimal, Decimal, Decimal, Decimal]] = {}
    for row in rows:
        at, *numbers = tuple(row)
        if not isinstance(at, datetime) or at.tzinfo is None:
            raise RuleStrategyEngineError("mark_time_must_be_timezone_aware")
        if len(numbers) != 4 or any(not isinstance(value, Decimal) or not value.is_finite() for value in numbers):
            raise RuleStrategyEngineError("mark_values_must_be_finite_decimals")
        opened, high, low, close = numbers
        if low <= 0 or not low <= min(opened, close) or not high >= max(opened, close):
            raise RuleStrategyEngineError(f"mark_values_contradict_each_other:{at.astimezone(UTC).isoformat()}")
        if at.astimezone(UTC) in marks:
            raise RuleStrategyEngineError(f"mark_time_twice:{at.astimezone(UTC).isoformat()}")
        marks[at.astimezone(UTC)] = (opened, high, low, close)
    missing = [at for at in bars.open_at if at not in marks]
    if missing:
        raise RuleStrategyEngineError(f"mark_price_missing:{missing[0].isoformat()}:{len(missing)}")
    if len(marks) != bars.size:
        raise RuleStrategyEngineError("mark_price_without_a_bar")
    return replace(bars, marks=tuple(marks[at] for at in bars.open_at), mark_source=BASIS_MARK_V1)


def invented_marks_v1(bars: BarSeriesV1) -> BarSeriesV1:
    """Bars of an *invented* market, whose single invented price stands for its trades and its mark alike.

    Only for markets that a program made up (tests, probes, calibration). Bars of a real market have their published mark
    price (``with_marks_v1``) or none: there a traded price never stands in for it.
    """
    if bars.marks is not None:
        raise RuleStrategyEngineError("bars_carry_published_marks")
    return replace(bars, mark_source=BASIS_INVENTED_V1)


@dataclass(frozen=True, slots=True)
class MarginTermsV1:
    """The maintenance rate of the venue for the position, as a fraction of its value, and where that rate was read.

    There is no default: a rate is an economic fact of one venue, contract, size and time, and must be declared with its source.
    """

    maintenance_rate: Decimal
    source: str

    def __post_init__(self) -> None:
        if not isinstance(self.maintenance_rate, Decimal) or not self.maintenance_rate.is_finite() or not 0 <= self.maintenance_rate < 1:
            raise RuleStrategyEngineError("maintenance_rate_out_of_range")
        if not isinstance(self.source, str) or not self.source.strip():
            raise RuleStrategyEngineError("maintenance_rate_without_a_source")

    def payload(self) -> dict[str, str]:
        return {"maintenance_rate": format(self.maintenance_rate.normalize(), "f"), "source": self.source}


def continuous_bars_v1(rows: Iterable[Sequence[Any]], *, step_seconds: int) -> BarSeriesV1:
    """Rows of ``(open_at, open, high, low, close, volume)`` from a market that never closes.

    Every pause longer than one step is a hole in the data. This is wrong for exchange-traded shares: their nights and
    weekends are not holes, and they need a session calendar that this version does not have.
    """
    if isinstance(step_seconds, bool) or not isinstance(step_seconds, int) or step_seconds <= 0:
        raise RuleStrategyEngineError("step_seconds_must_be_a_positive_int")
    items = [tuple(row) for row in rows]
    if len(items) < 2:
        raise RuleStrategyEngineError("too_few_bars")
    step = timedelta(seconds=step_seconds)
    starts: list[int] = []
    for index, (at, *numbers) in enumerate(items):
        if not isinstance(at, datetime) or at.tzinfo is None:
            raise RuleStrategyEngineError("bar_time_must_be_timezone_aware")
        if any(not isinstance(value, Decimal) or not value.is_finite() for value in numbers) or len(numbers) != 5:
            raise RuleStrategyEngineError("bar_values_must_be_finite_decimals")
        opened, high, low, close, volume = numbers
        if low <= 0 or not low <= min(opened, close) or not high >= max(opened, close) or volume < 0:
            raise RuleStrategyEngineError("bar_values_contradict_each_other")
        if index and at - items[index - 1][0] < step:
            raise RuleStrategyEngineError("bars_overlap_or_are_out_of_order")
        starts.append(index if index == 0 or at - items[index - 1][0] != step else starts[-1])
    columns = list(zip(*items, strict=True))
    opens = tuple(at.astimezone(UTC) for at in columns[0])
    return BarSeriesV1(
        open_at=opens, close_at=tuple(at + step for at in opens), open=columns[1], high=columns[2], low=columns[3],
        close=columns[4], volume=columns[5], run_start=tuple(starts),
        bars_per_year=Decimal(DAYS_PER_YEAR_V1 * 86_400) / step_seconds,
    )


_COSTS: Final = (("fee_percent", "Fee", "percent"), ("half_spread_percent", "Half spread", "percent"),
                 ("slippage_percent", "Slippage", "percent"),
                 ("long_carry_percent_per_year", "Holding cost of a long position", "signed"),
                 ("short_carry_percent_per_year", "Holding cost of a short position", "signed"))


@dataclass(frozen=True, slots=True)
class CostAssumptionsV1:
    """Costs in percent; the first three per side of a trade. A negative holding cost is income."""

    fee_percent: Decimal
    half_spread_percent: Decimal
    slippage_percent: Decimal
    long_carry_percent_per_year: Decimal
    short_carry_percent_per_year: Decimal

    def __post_init__(self) -> None:
        for name, _, kind in _COSTS:
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or (kind == "percent" and value < 0):
                raise RuleStrategyEngineError(f"cost_out_of_range:{name}")

    @property
    def per_side(self) -> Decimal:
        """Fee, half spread and slippage as one fraction of the traded value."""
        return (self.fee_percent + self.half_spread_percent + self.slippage_percent) / 100

    def carry(self, direction: int) -> Decimal:
        rate = self.long_carry_percent_per_year if direction > 0 else self.short_carry_percent_per_year
        return rate / 100

    def payload(self) -> dict[str, str]:
        return {name: format(getattr(self, name).normalize(), "f") for name, _, _ in _COSTS}


def check_funding_v1(bars: BarSeriesV1, costs: CostAssumptionsV1, funding: FundingSeriesV1, start: int, stop: int) -> None:
    """Refuse a flat holding cost next to dated funding, a payment that is missing inside the window, and bars without marks.

    Funding is paid on perpetual contracts, and those are liquidated at their mark price: such bars must carry it.
    """
    if costs.long_carry_percent_per_year or costs.short_carry_percent_per_year:
        raise RuleStrategyEngineError("holding_cost_counted_twice")
    if bars.mark_source is None:
        raise RuleStrategyEngineError("mark_price_required_with_funding")
    require_funding_v1(funding, bars.open_at[start], bars.close_at[stop - 1])


def parse_costs_v1(raw: Mapping[str, Any]) -> CostAssumptionsV1:
    reasons: list[PlanReason] = []
    values = {name: read_number(raw.get(name), name, label, kind, reasons) for name, label, kind in _COSTS}
    for name, value in values.items():
        if value is not None and abs(value) >= 100:
            reasons.append(PlanReason("percent_out_of_range", name, "A cost must be below 100 percent."))
    if reasons:
        raise RuleStrategyRefused(reasons)
    return CostAssumptionsV1(**{name: value for name, value in values.items() if value is not None})


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------

LineV1 = list[Decimal | None]


def _windows(values: Sequence[Decimal], length: int) -> Iterable[tuple[int, Decimal, Decimal]]:
    """``(index of the last value, sum, sum of squares)`` of every full window."""
    total = squares = _ZERO
    for index, value in enumerate(values):
        total += value
        squares += value * value
        if index >= length:
            old = values[index - length]
            total -= old
            squares -= old * old
        if index >= length - 1:
            yield index, total, squares


def _extremes(values: Sequence[Decimal], length: int, sign: int) -> list[Decimal]:
    """Largest (``sign`` 1) or smallest (-1) value of every full window, in one pass."""
    waiting: deque[int] = deque()
    out = []
    for index, value in enumerate(values):
        while waiting and sign * (value - values[waiting[-1]]) >= 0:
            waiting.pop()
        waiting.append(index)
        if waiting[0] <= index - length:
            waiting.popleft()
        if index >= length - 1:
            out.append(values[waiting[0]])
    return out


def _autocorrelation(returns: Sequence[Decimal], length: int) -> Iterable[tuple[int, Decimal]]:
    """``(index of the last return, value)`` of every window that moves, from running sums of squares and neighbours."""
    pairs = _ZERO
    for index, total, squares in _windows(returns, length):
        first = index - length + 1
        if first == 0:
            pairs = sum((a * b for a, b in itertools.pairwise(returns[:length])), _ZERO)
        else:
            pairs += returns[index - 1] * returns[index] - returns[first - 1] * returns[first]
        average = total / length
        spread = squares - total * average
        if spread > _STILL:
            ends = returns[first] + returns[index]
            yield index, (pairs - average * (2 * total - ends) + (length - 1) * average * average) / spread


def _returns(close: Sequence[Decimal]) -> list[Decimal]:
    return [after / before - 1 for before, after in itertools.pairwise(close)]


def _volatility(close: Sequence[Decimal], length: int) -> LineV1:
    """Sample deviation of one-bar returns, in percent; less than 10^-10 percent counts as no movement at all."""
    out: LineV1 = [None] * len(close)
    for index, total, squares in _windows(_returns(close), length):
        variance = (length * squares - total * total) / (length * (length - 1))
        out[index + 1] = 100 * variance.sqrt() if variance > _STILL else _ZERO
    return out


def _run_feature(kind: str, lengths: tuple[int, ...], bars: BarSeriesV1, start: int, stop: int) -> LineV1:
    """One feature over the unbroken run ``[start, stop)``; ``None`` where it has no value."""
    close, high, low = bars.close[start:stop], bars.high[start:stop], bars.low[start:stop]
    volume, size = bars.volume[start:stop], stop - start
    out: LineV1 = [None] * size
    n = lengths[0] if lengths else 0
    if kind == "sma":
        for index, total, _ in _windows(close, n):
            out[index] = total / n
    elif kind == "ema":
        out = ema_line(close, n)
    elif kind == "return_percent":
        for i in range(n, size):
            out[i] = 100 * (close[i] / close[i - n] - 1)
    elif kind == "efficiency_percent":
        moves = [abs(after - before) for before, after in itertools.pairwise(close)]
        for index, path, _ in _windows(moves, n):
            if path > 0:
                out[index + 1] = 100 * abs(close[index + 1] - close[index + 1 - n]) / path
    elif kind == "highest":
        out[n:] = _extremes(high[:-1], n, 1)
    elif kind == "lowest":
        out[n:] = _extremes(low[:-1], n, -1)
    elif kind == "channel_percent":
        for i, (top, bottom) in enumerate(zip(_extremes(high, n, 1), _extremes(low, n, -1), strict=True), start=n - 1):
            if top > bottom:
                out[i] = 100 * (close[i] - bottom) / (top - bottom)
    elif kind == "zscore":
        for index, total, squares in _windows(close, n):
            spread = n * squares - total * total
            if spread > 0:
                out[index] = (n * close[index] - total) / spread.sqrt()
    elif kind == "rsi":
        changes = [after - before for before, after in itertools.pairwise(close)]
        gains = wilder_line([max(change, _ZERO) for change in changes], n)
        losses = wilder_line([max(-change, _ZERO) for change in changes], n)
        for i, (gain, loss) in enumerate(zip(gains, losses, strict=True)):
            if gain is not None and loss is not None and gain + loss > 0:
                out[i + 1] = 100 * gain / (gain + loss)
    elif kind == "autocorrelation":
        for index, coefficient in _autocorrelation(_returns(close), n):
            out[index + 1] = coefficient
    elif kind == "volatility_percent":
        out = _volatility(close, n)
    elif kind == "volatility_ratio":
        out = [None if a is None or not b else a / b
               for a, b in zip(_volatility(close, n), _volatility(close, lengths[1]), strict=True)]
    elif kind == "atr_percent":
        ranges = [max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1])) for i in range(1, size)]
        for i, value in enumerate(wilder_line(ranges, n)):
            out[i + 1] = None if value is None else 100 * value / close[i + 1]
    elif kind == "volume_ratio":
        for index, total, _ in _windows(volume, n):
            if index + 1 < size and total > 0:
                out[index + 1] = volume[index + 1] * n / total
    elif kind == "funding_percent_per_year":
        if bars.paid is None:
            raise RuleStrategyEngineError("bars_carry_no_funding")
        for index, total, _ in _windows(bars.paid[start:stop], n):
            out[index] = 100 * total * bars.bars_per_year / n
    elif kind == "hour_utc":
        out = [Decimal(at.hour) for at in bars.close_at[start:stop]]
    elif kind == "weekday_utc":
        out = [Decimal(at.weekday()) for at in bars.close_at[start:stop]]
    elif kind == "day_of_month_utc":
        out = [Decimal(at.day) for at in bars.close_at[start:stop]]
    else:
        raise RuleStrategyEngineError(f"feature_not_implemented:{kind}")
    return out


def runs_v1(bars: BarSeriesV1) -> list[tuple[int, int]]:
    starts = sorted(set(bars.run_start))
    return list(zip(starts, [*starts[1:], bars.size], strict=True))


def feature_line_v1(bars: BarSeriesV1, feature: FeatureKeyV1) -> LineV1:
    """One feature over the whole series, started again after every hole."""
    out: LineV1 = []
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        for start, stop in runs_v1(bars):
            out += _run_feature(feature[0], feature[1], bars, start, stop)
    return out


# ---------------------------------------------------------------------------
# Rules: True, False, or None for unknown
# ---------------------------------------------------------------------------

TruthV1 = list[bool | None]


def has_absolute_floor_v1(left: OperandV1, right: OperandV1) -> bool:
    return any(item.feature is not None and FEATURES_V1[item.feature[0]].unit != "price" for item in (left, right))


def _above(left: LineV1, right: LineV1, floor: Decimal) -> list[int | None]:
    """1 above, 0 equal within the tolerance, -1 below, ``None`` unknown."""
    out: list[int | None] = []
    for a, b in zip(left, right, strict=True):
        if a is None or b is None:
            out.append(None)
        else:
            gap = a - b
            equal = abs(gap) <= TIE_TOLERANCE_V1 * max(abs(a), abs(b), floor)
            out.append(0 if equal else 1 if gap > 0 else -1)
    return out


def _truth(rule: ResolvedRuleV1, bars: BarSeriesV1, lines: Mapping[FeatureKeyV1, LineV1]) -> TruthV1:
    kind = rule[0]
    if kind == "not":
        return [None if value is None else not value for value in _truth(rule[1], bars, lines)]
    if kind in ("all", "any"):
        decided = kind == "any"  # the value that settles the whole rule
        out: TruthV1 = [not decided] * bars.size
        for part in rule[1]:
            out = [decided if a is decided or b is decided else None if a is None or b is None else a
                   for a, b in zip(out, _truth(part, bars, lines), strict=True)]
        return out
    _, op, left, right = rule

    def line(item: OperandV1) -> LineV1:
        if item.source == "value":
            return [item.times] * bars.size
        base: Sequence[Decimal | None] = (lines[item.feature] if item.feature is not None
                                          else getattr(bars, str(item.bar_field)))
        return [None if value is None else value * item.times for value in base]

    side = _above(line(left), line(right), _ONE if has_absolute_floor_v1(left, right) else _ZERO)
    if op in ("crosses_above", "crosses_below"):
        want = 1 if op == "crosses_above" else -1
        result: TruthV1 = []
        for i, now in enumerate(side):
            before = side[i - 1] if i > bars.run_start[i] else None
            result.append(None if now is None or before is None else now == want and before != want)
        return result
    accept = {">": (1,), ">=": (1, 0), "<": (-1,), "<=": (-1, 0)}[op]
    return [None if value is None else value in accept for value in side]


def rule_line_v1(bars: BarSeriesV1, rule: ResolvedRuleV1, lines: dict[FeatureKeyV1, LineV1]) -> TruthV1:
    """What ``rule`` says at the close of every bar. ``lines`` must hold the rule's features on the same series."""
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        return _truth(rule, bars, lines)


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TradeV1:
    direction: int
    opened_at: datetime
    closed_at: datetime
    entry_price: Decimal
    exit_price: Decimal
    quantity: Decimal
    gross: Decimal
    trading_cost: Decimal
    carry: Decimal
    net: Decimal
    bars_held: int
    exit_reason: str


@dataclass(frozen=True, slots=True)
class RuleRunV1:
    """One variant over one window. ``equity[i]`` belongs to ``times[i]``, the close of a bar."""

    variant_hash: str
    capital: Decimal
    times: tuple[datetime, ...]
    equity: tuple[Decimal, ...]
    held: tuple[int, ...]
    trades: tuple[TradeV1, ...]
    ambiguous_bars: int
    conflicting_entries: int
    ruined: bool
    turnover: Decimal
    bars_per_year: Decimal
    started_at: datetime  # the open of the first bar of the window
    liquidation_basis: str = BASIS_TRADED_V1
    maintenance_rate: Decimal | None = None  # declared; None: taken as zero, see "Mark price, margin and liquidation"
    lowest_margin_ratio: Decimal | None = None  # None: never in a position
    liquidated: bool = False  # the account ended at a liquidation; ``ruined`` is then true too
    ambiguous_liquidations: int = 0


@dataclass(frozen=True, slots=True)
class AccountBarV1:
    """The account during one bar, for rules that look at more than the close (``prop_firm_simulation_v1``).

    ``lowest`` and ``highest`` take the worst and the best price of the bar while a position was open. Which of the two
    came first is not known. ``balance`` has every closed gain and every cost paid so far, but no open gain. ``exposure``
    is the value of all positions at the close, before a position is closed because the bars or the window end there.
    ``entered``: a position was opened or made larger during the bar; closing one is not enough.
    """

    opened_at: datetime
    closed_at: datetime
    lowest: Decimal
    highest: Decimal
    equity: Decimal
    balance: Decimal
    exposure: Decimal
    entered: bool


def run_rule_strategy_v1(
    bars: BarSeriesV1, strategy: ResolvedStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
    start: int = 0, stop: int | None = None, lines: dict[FeatureKeyV1, LineV1] | None = None,
    book: list[AccountBarV1] | None = None, funding: FundingSeriesV1 | None = None, margin: MarginTermsV1 | None = None,
) -> RuleRunV1:
    """Trade ``strategy`` over the bars ``[start, stop)``, flat at the beginning.

    Features use the bars before ``start`` as warm-up, and no result depends on a bar at or after ``stop``. ``lines``
    keeps feature lines between calls on the *same* series. ``book`` receives the account during every bar. ``funding``
    replaces the flat holding cost, which must then be zero.
    """
    end = bars.size if stop is None else stop
    if not 0 <= start < end <= bars.size or end - start < 2:
        raise RuleStrategyEngineError("window_outside_the_bars")
    if not isinstance(capital, Decimal) or not capital.is_finite() or capital <= 0:
        raise RuleStrategyEngineError("capital_must_be_a_positive_decimal")
    funds = None
    if funding is not None:
        check_funding_v1(bars, costs, funding, start, end)
        funds = funding_by_bar_v1(funding, bars.open_at, bars.close_at)
    cache: dict[FeatureKeyV1, LineV1] = {} if lines is None else lines
    for key in strategy.features():
        if key not in cache:
            cache[key] = feature_line_v1(bars, key)
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        rules = [None if rule is None else _truth(rule, bars, cache) for rule in (
            strategy.long_entry, strategy.long_exit, strategy.short_entry, strategy.short_exit)]
        return _simulate(bars, strategy, costs, capital, start, end, rules, book, funds, margin)


def _simulate(bars: BarSeriesV1, plan: ResolvedStrategyV1, costs: CostAssumptionsV1, capital: Decimal,
              start: int, end: int, rules: Sequence[TruthV1 | None], book: list[AccountBarV1] | None,
              funds: FundingByBarV1 | None, margin: MarginTermsV1 | None = None) -> RuleRunV1:
    long_entry, long_exit, short_entry, short_exit = rules
    rate = costs.per_side
    cash = capital
    side = 0
    entry_price = quantity = notional = entry_cost = best = funded = _ZERO
    entry_index = 0
    last_exit: int | None = None
    pending: tuple[int, str] | None = None  # (new side, reason for leaving the old one)
    trades: list[TradeV1] = []
    equity: list[Decimal] = []
    held: list[int] = []
    turnover = _ZERO
    ambiguous = conflicts = 0
    ruined = liquidated = False
    maintenance = _ZERO if margin is None else margin.maintenance_rate
    lowest_ratio: Decimal | None = None
    ambiguous_liquidations = 0

    def mark(i: int) -> tuple[Decimal, Decimal, Decimal]:
        """Open, worst and best mark of bar ``i`` for the open position; the traded prices where no mark is published."""
        if bars.marks is None:
            opened_, high_, low_ = bars.open[i], bars.high[i], bars.low[i]
        else:
            opened_, high_, low_, _ = bars.marks[i]
        return (opened_, low_, high_) if side > 0 else (opened_, high_, low_)

    def margin_left(price: Decimal, owed: Decimal, until: datetime) -> tuple[Decimal, Decimal]:
        """Equity at the mark ``price`` and the maintenance margin there."""
        equity_ = cash + side * quantity * (price - entry_price) - held_cost(until) - owed
        return equity_, maintenance * quantity * price

    def true(line: TruthV1 | None, i: int) -> bool:
        return line is not None and line[i] is True

    def held_cost(until: datetime) -> Decimal:
        days = Decimal((until - bars.open_at[entry_index]) // _SECOND) / 86_400
        return notional * costs.carry(side) * days / DAYS_PER_YEAR_V1

    def pay(amount: Decimal) -> None:
        """A funding payment leaves the account when it is due; the flat holding cost is settled with the position."""
        nonlocal cash, funded
        cash -= amount
        funded += amount

    def close_position(price: Decimal, i: int, at: datetime, reason: str) -> None:
        nonlocal cash, side, turnover, last_exit
        gross = side * quantity * (price - entry_price)
        exit_cost, carry = quantity * price * rate, held_cost(at)
        cash += gross - exit_cost - carry
        carry += funded
        turnover += quantity * price
        trades.append(TradeV1(
            direction=side, opened_at=bars.open_at[entry_index], closed_at=at, entry_price=entry_price, exit_price=price,
            quantity=quantity.quantize(_MONEY), gross=gross.quantize(_MONEY),
            trading_cost=(entry_cost + exit_cost).quantize(_MONEY), carry=carry.quantize(_MONEY),
            net=(gross - entry_cost - exit_cost - carry).quantize(_MONEY), bars_held=i - entry_index + 1, exit_reason=reason))
        side, last_exit = 0, i

    for i in range(start, end):
        opened, high, low, close = bars.open[i], bars.high[i], bars.low[i], bars.close[i]
        entered = False
        if pending is not None:
            target, reason = pending
            pending = None
            if side:
                if funds is not None:
                    pay(max(_ZERO, side * quantity * funds.at_open[i]))
                at_mark = mark(i)[0]
                equity_at_mark, needed = margin_left(at_mark, _ZERO, bars.open_at[i])
                ratio = equity_at_mark / (quantity * at_mark)
                lowest_ratio = ratio if lowest_ratio is None else min(lowest_ratio, ratio)
                if equity_at_mark <= needed:
                    ruined = liquidated = True
                else:
                    close_position(opened, i, bars.open_at[i], reason)
                if cash <= 0:
                    ruined = True
            if target and not ruined:
                side, entry_index, entry_price, best = target, i, opened, opened
                notional = plan.fraction * cash / (1 + rate)
                quantity, entry_cost = notional / opened, notional * rate
                cash -= entry_cost
                turnover += notional
                entered = True
                funded = _ZERO
                if funds is not None:
                    pay(max(_ZERO, side * quantity * funds.at_open[i]))
        in_market = side
        lost = False
        due = worst_due = _ZERO  # funding after the open and before the close: if held to the end, and at worst
        lowest, highest, paid = cash, cash, _ZERO  # the account inside this bar; only the book reads it
        if side and not ruined:
            stop, stop_reason = None, EXIT_STOP
            if plan.stop_loss is not None:
                stop = entry_price * (1 - side * plan.stop_loss)
            if plan.trailing_stop is not None:
                trail = best * (1 - side * plan.trailing_stop)
                if stop is None or side * trail > side * stop:
                    stop, stop_reason = trail, EXIT_TRAIL
            target_price = None if plan.take_profit is None else entry_price * (1 + side * plan.take_profit)
            worst, favourable = (low, high) if side > 0 else (high, low)
            stopped = stop is not None and side * (worst - stop) <= TIE_TOLERANCE_V1 * stop
            reached = target_price is not None and side * (target_price - favourable) <= TIE_TOLERANCE_V1 * target_price
            stopped_at_open = stop is not None and side * (opened - stop) <= TIE_TOLERANCE_V1 * stop
            left_at_open = stopped_at_open or (
                target_price is not None and side * (target_price - opened) <= TIE_TOLERANCE_V1 * target_price)
            if funds is not None:
                if i != entry_index:
                    owed = side * quantity * funds.at_open[i]
                    pay(max(_ZERO, owed) if left_at_open else owed)
                due = side * quantity * funds.inside[i]
                worst_due = quantity * (funds.long_worst if side > 0 else funds.short_worst)[i]
            if book is not None:
                paid, at_open = held_cost(bars.close_at[i]), side * quantity * (opened - entry_price)
                lowest, highest = cash + at_open - paid, cash + at_open
            if book is not None and not left_at_open:
                # Not left at the open. A stop or a target ends the position there, so no price beyond it counts.
                low_point = stop if stopped and stop is not None else worst
                high_point = target_price if reached and target_price is not None else favourable
                lowest = min(lowest, cash + side * quantity * (low_point - entry_price) - paid - worst_due)
                highest = max(highest, cash + side * quantity * (high_point - entry_price) + worst_due - due)
            mark_open, mark_worst, _ = mark(i)
            at_mark = mark_open if left_at_open else mark_worst
            if not left_at_open and stopped and stop is not None and bars.marks is None:
                # One price series: it passes the stop on its way to any worse price, so the stop is checked there.
                stop_equity, stop_needed = margin_left(stop, worst_due, bars.close_at[i])
                if stop_equity > stop_needed:
                    at_mark = stop
            equity_at_mark, needed = margin_left(at_mark, _ZERO if left_at_open else worst_due,
                                                 bars.open_at[i] if left_at_open else bars.close_at[i])
            ratio = equity_at_mark / (quantity * at_mark)
            lowest_ratio = ratio if lowest_ratio is None else min(lowest_ratio, ratio)
            if equity_at_mark <= needed:
                lost = liquidated = True
                ambiguous_liquidations += bool(not left_at_open and (stopped or reached))
            elif left_at_open:
                close_position(opened, i, bars.close_at[i], stop_reason if stopped_at_open else EXIT_TARGET)
            elif stopped and stop is not None:
                ambiguous += reached
                pay(worst_due)
                close_position(stop, i, bars.close_at[i], stop_reason)
            elif reached and target_price is not None:
                pay(worst_due)
                close_position(target_price, i, bars.close_at[i], EXIT_TARGET)
            else:
                pay(due)
                best = max(best, high) if side > 0 else min(best, low)
        last = i + 1 == end
        exposure = quantity * close if side else _ZERO
        if lost or ruined:  # liquidated in this bar, also at the open of a pending exit: nothing is closed after it
            ruined = True
        elif side and (last or bars.run_start[i + 1] == i + 1):
            if funds is not None:
                pay(max(_ZERO, side * quantity * funds.at_close[i]))
            close_position(close, i, bars.close_at[i], EXIT_END if last else EXIT_GAP)
        elif not last and bars.run_start[i + 1] != i + 1:
            wants_long, wants_short = true(long_entry, i), true(short_entry, i)
            if wants_long and wants_short:
                conflicts += 1
                wants_long = wants_short = False
            if side:
                opposite = wants_short if side > 0 else wants_long
                leave = true(long_exit if side > 0 else short_exit, i)
                expired = plan.max_holding_bars is not None and i - entry_index + 1 >= plan.max_holding_bars
                if opposite or leave or expired:
                    turn = -side if opposite and plan.cooldown_bars == 0 else 0
                    pending = (turn, EXIT_SIGNAL if opposite or leave else EXIT_TIME)
            elif (wants_long or wants_short) and (last_exit is None or i - last_exit >= plan.cooldown_bars):
                pending = (1 if wants_long else -1, EXIT_SIGNAL)
        marked = cash
        if side and not ruined:
            marked += side * quantity * (close - entry_price) - held_cost(bars.close_at[i])
        if marked <= 0:
            ruined = True
        equity.append(_ZERO if ruined else marked.quantize(_MONEY))
        held.append(in_market)
        if book is not None:
            book.append(AccountBarV1(bars.open_at[i], bars.close_at[i], min(lowest, marked), max(highest, marked), equity[-1],
                                     _ZERO if ruined else cash, exposure, entered))
        if ruined:
            break
    count = len(equity)
    return RuleRunV1(
        variant_hash=plan.variant_hash, capital=capital, times=bars.close_at[start:start + count], equity=tuple(equity),
        held=tuple(held), trades=tuple(trades), ambiguous_bars=ambiguous, conflicting_entries=conflicts, ruined=ruined,
        turnover=turnover.quantize(_MONEY), bars_per_year=bars.bars_per_year, started_at=bars.open_at[start],
        liquidation_basis=bars.mark_source or BASIS_TRADED_V1,
        maintenance_rate=None if margin is None else margin.maintenance_rate,
        lowest_margin_ratio=None if lowest_ratio is None else lowest_ratio.quantize(_MONEY), liquidated=liquidated,
        ambiguous_liquidations=ambiguous_liquidations)


def buy_and_hold_v1(bars: BarSeriesV1, costs: CostAssumptionsV1, *, capital: Decimal, start: int = 0,
                    stop: int | None = None, funding: FundingSeriesV1 | None = None, margin: MarginTermsV1 | None = None) -> RuleRunV1:
    """The simple alternative over the same window and costs: buy at the first open, sell at the last close.

    With ``margin`` it is liquidated as a strategy is, at the low mark against the maintenance margin; a traded close that
    leaves nothing ends it too.

    It is held through the holes in the data, so it owes the funding of that time too. Funding on a risen price can use up
    the whole account; as for a strategy, the account is then lost for good and the run ends with that bar.
    """
    end = bars.size if stop is None else stop
    if not 0 <= start < end <= bars.size or end - start < 2:
        raise RuleStrategyEngineError("window_outside_the_bars")
    if funding is not None:
        check_funding_v1(bars, costs, funding, start, end)
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        rate, price = costs.per_side, bars.open[start]
        notional = capital / (1 + rate)
        quantity, entry_cost = notional / price, notional * rate
        opened, closed = bars.open_at[start], bars.close_at[end - 1]
        payments = [] if funding is None else [
            (at, quantity * (max(_ZERO, share * worth) if at in (opened, closed) else share * worth))
            for at, share, worth in zip(funding.at, funding.rate, funding.price, strict=True) if opened <= at <= closed]
        owed: list[Decimal] = []  # by the close of every bar of the window
        total, due = _ZERO, iter([*payments, None])
        following = next(due)
        for i in range(start, end):
            while following is not None and (following[0] < bars.close_at[i] or i + 1 == end):
                total, following = total + following[1], next(due)
            owed.append(total)

        def carry(i: int) -> Decimal:
            days = Decimal((bars.close_at[i] - bars.open_at[start]) // _SECOND) / 86_400
            return notional * costs.carry(1) * days / DAYS_PER_YEAR_V1 + owed[i - start]

        equity = [capital - entry_cost + quantity * (bars.close[i] - price) - carry(i) for i in range(start, end)]
        lows = bars.low if bars.marks is None else tuple(mark[2] for mark in bars.marks)  # liquidated at the mark
        maintenance = _ZERO if margin is None else margin.maintenance_rate
        left = [capital - entry_cost + quantity * (lows[i] - price) - carry(i) - maintenance * quantity * lows[i] for i in range(start, end)]
        lost = next((n for n, (value, closed_at) in enumerate(zip(left, equity, strict=True)) if value <= 0 or closed_at <= 0), None)
        basis = bars.mark_source or BASIS_TRADED_V1
        if lost is not None:
            return RuleRunV1("buy-and-hold", capital, bars.close_at[start:start + lost + 1],
                             (*(v.quantize(_MONEY) for v in equity[:lost]), _ZERO), (1,) * (lost + 1), (), 0, 0, True,
                             notional.quantize(_MONEY), bars.bars_per_year, bars.open_at[start], liquidation_basis=basis,
                             maintenance_rate=None if margin is None else margin.maintenance_rate, liquidated=True)
        final, exit_cost = bars.close[end - 1], quantity * bars.close[end - 1] * rate
        equity[-1] -= exit_cost
        gross = quantity * (final - price)
        trade = TradeV1(1, bars.open_at[start], bars.close_at[end - 1], price, final, quantity.quantize(_MONEY),
                        gross.quantize(_MONEY), (entry_cost + exit_cost).quantize(_MONEY), carry(end - 1).quantize(_MONEY),
                        (gross - entry_cost - exit_cost - carry(end - 1)).quantize(_MONEY), end - start, EXIT_END)
        return RuleRunV1("buy-and-hold", capital, bars.close_at[start:end], tuple(v.quantize(_MONEY) for v in equity),
                         (1,) * (end - start), (trade,), 0, 0, False,
                         (notional + quantity * final).quantize(_MONEY), bars.bars_per_year, bars.open_at[start],
                         liquidation_basis=basis, maintenance_rate=None if margin is None else margin.maintenance_rate)


# ---------------------------------------------------------------------------
# Measures
# ---------------------------------------------------------------------------


def bar_returns_v1(run: RuleRunV1) -> list[Decimal]:
    """Net return of every bar of the window, bars without a position included."""
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        previous, out = run.capital, []
        for value in run.equity:
            out.append(value / previous - 1)
            previous = value
        return out


def drawdowns_v1(run: RuleRunV1) -> list[Decimal]:
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        peak, out = run.capital, []
        for value in run.equity:
            peak = max(peak, value)
            out.append(1 - value / peak)
        return out


def measures_v1(run: RuleRunV1) -> dict[str, Decimal | int | None]:
    """Net results. ``None`` means that the number is not defined, never that it is zero.

    Ratios use a risk-free rate of 0 and the population deviation of bar returns, scaled by the bars in a year. The
    yearly return uses the time that passed, holes included, and is not extrapolated from less than a year.
    """
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        returns, count = bar_returns_v1(run), len(run.equity)
        final = run.equity[-1]
        total = final / run.capital - 1
        average = sum(returns, _ZERO) / count
        deviation = (sum(((r - average) ** 2 for r in returns), _ZERO) / count).sqrt()
        downside = (sum((min(r, _ZERO) ** 2 for r in returns), _ZERO) / count).sqrt()
        scale = run.bars_per_year.sqrt()
        years = Decimal((run.times[-1] - run.started_at) // _SECOND) / (DAYS_PER_YEAR_V1 * 86_400)
        cagr = None if years < 1 or final <= 0 else ((1 + total).ln() / years).exp() - 1
        worst = max(drawdowns_v1(run))
        nets = [trade.net for trade in run.trades]
        gains, losses = sum((n for n in nets if n > 0), _ZERO), -sum((n for n in nets if n < 0), _ZERO)
        wins = sum(1 for n in nets if n > 0)
        out: dict[str, Decimal | int | None] = {
            "net_return": total,
            "yearly_return": cagr,
            "max_drawdown": worst,
            "sharpe": average / deviation * scale if deviation > 0 else None,
            "sortino": average / downside * scale if downside > 0 else None,
            "calmar": cagr / worst if cagr is not None and worst > 0 else None,
            "trades": len(nets),
            "win_rate": Decimal(wins) / len(nets) if nets else None,
            "profit_factor": gains / losses if losses > 0 else None,
            "average_trade": sum(nets, _ZERO) / len(nets) if nets else None,
            "gross_profit": sum((trade.gross for trade in run.trades), _ZERO),
            "trading_cost": sum((trade.trading_cost for trade in run.trades), _ZERO),
            "carry": sum((trade.carry for trade in run.trades), _ZERO),
            "net_profit": final - run.capital,
            "long_net": sum((trade.net for trade in run.trades if trade.direction > 0), _ZERO),
            "short_net": sum((trade.net for trade in run.trades if trade.direction < 0), _ZERO),
            "time_in_market": Decimal(sum(1 for h in run.held if h)) / count,
            "turnover": run.turnover / run.capital,
            "bars": count,
        }
        return {key: value.quantize(_MONEY) if isinstance(value, Decimal) else value for key, value in out.items()}


def yearly_returns_v1(run: RuleRunV1) -> list[tuple[int, Decimal]]:
    """Net return per calendar year (UTC); a bar that closes at midnight on 1 January belongs to the old year."""
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        out: list[tuple[int, Decimal]] = []
        base = last = run.capital
        year: int | None = None
        for at, value in zip(run.times, run.equity, strict=True):
            current = (at - timedelta(microseconds=1)).year
            if year is not None and current != year:
                out.append((year, (last / base - 1).quantize(_MONEY)))
                base = last
            year, last = current, value
        if year is not None and base > 0:
            out.append((year, (last / base - 1).quantize(_MONEY)))
        return out


__all__ = [
    "BASIS_INVENTED_V1",
    "BASIS_MARK_V1",
    "BASIS_TRADED_V1",
    "ENGINE_VERSION_V1",
    "LIMITATIONS_V1",
    "AccountBarV1",
    "BarSeriesV1",
    "CostAssumptionsV1",
    "MarginTermsV1",
    "RuleRunV1",
    "RuleStrategyEngineError",
    "TradeV1",
    "bar_returns_v1",
    "buy_and_hold_v1",
    "check_funding_v1",
    "continuous_bars_v1",
    "drawdowns_v1",
    "feature_line_v1",
    "has_absolute_floor_v1",
    "invented_marks_v1",
    "measures_v1",
    "parse_costs_v1",
    "rule_line_v1",
    "run_rule_strategy_v1",
    "runs_v1",
    "with_funding_v1",
    "with_marks_v1",
    "yearly_returns_v1",
]
