"""Fast search kernel for rule strategies: thousands of variants at once, net of costs, in float64.

``RESEARCH_ONLY``. This is the search tier. It follows ``rule_strategy_engine_v1`` rule by rule, and the tests compare the
two trade by trade; a number that is shown or judged comes from the exact engine, never from here.

Where the speed comes from
--------------------------
* A feature line depends on its kind and length only, so it is calculated once and shared by every variant.
* A rule line (true or not, per bar) depends only on the parameters the rule uses. Variants that differ in a stop or in a
  holding time share it.
* The walk over the bars is compiled by Numba and touches one variant at a time, so its state stays in registers. On the
  same workload it was 8 times as fast as a numpy version that carried a batch of variants as arrays, with identical
  results.

Nothing is approximated to gain speed: stops, targets, trailing stops, gaps, cooldown, reversal, costs, holding cost,
dated funding and liquidation at the mark price with a declared maintenance rate are all simulated. What the kernel leaves out is the list of trades and the ambiguity count.

Per variant it returns the return sums of ``blocks`` equal parts of the window. A Sharpe ratio over any choice of parts
follows from them exactly, which is what the tests of ``search_statistics_v1`` need, without storing returns.

numpy and numba are in the ``analytics`` extra. The API never imports this module. A process compiles the loop once and
keeps it on disk, so the first call of a new installation takes some seconds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import inf
from typing import Any, Final

import numpy as np
from numba import njit
from numpy.lib.stride_tricks import sliding_window_view

from .funding_series_v1 import FundingSeriesV1, funding_by_bar_v1
from .rule_strategy_engine_v1 import (
    DAYS_PER_YEAR_V1,
    TIE_TOLERANCE_V1,
    BarSeriesV1,
    CostAssumptionsV1,
    MarginTermsV1,
    RuleStrategyEngineError,
    check_funding_v1,
    has_absolute_floor_v1,
    runs_v1,
)
from .rule_strategy_v1 import (
    FEATURES_V1,
    RULE_SLOTS_V1,
    FeatureKeyV1,
    OperandV1,
    ResolvedRuleV1,
    ResolvedStrategyV1,
    RuleStrategyV1,
)

KERNEL_VERSION_V1: Final = "rule-strategy-kernel-v2"  # v2: liquidation at the mark price (A-7)
DEFAULT_BATCH_V1: Final = 8_192
_TOL: Final = float(TIE_TOLERANCE_V1)
_STILL: Final = 1e-24
_CHUNK: Final = 4_000_000  # window cells held at once while a feature is calculated

Array = np.ndarray


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------


def _windowed(values: Array, length: int, reduce: Any) -> Array:
    """``reduce(windows)`` for every full window of ``length``, in chunks of bounded memory."""
    windows = sliding_window_view(values, length)
    step = max(1, _CHUNK // length)
    return np.concatenate([reduce(windows[at:at + step]) for at in range(0, windows.shape[0], step)])


def _seeded(values: Array, length: int, weight: float) -> Array:
    out = np.full(values.size, np.nan)
    if values.size < length:
        return out
    state = float(np.mean(values[:length]))
    out[length - 1] = state
    items = values.tolist()
    for index in range(length, len(items)):
        state += weight * (items[index] - state)
        out[index] = state
    return out


def _returns(close: Array) -> Array:
    return (close[1:] - close[:-1]) / close[:-1]  # the difference first: whole price steps lose nothing there


def _volatility(close: Array, n: int) -> Array:
    out = np.full(close.size, np.nan)
    returns = _returns(close)
    if returns.size >= n:
        variance = _windowed(returns, n, lambda w: np.var(w, axis=1, ddof=1))
        out[n:] = np.where(variance > _STILL, 100.0 * np.sqrt(variance), 0.0)
    return out


def _run_feature(kind: str, lengths: tuple[int, ...], opened: Array, high: Array, low: Array, close: Array,
                 volume: Array, paid: Array) -> Array:
    size = close.size
    out = np.full(size, np.nan)
    n = lengths[0]
    if kind == "sma" and size >= n:
        out[n - 1:] = _windowed(close, n, lambda w: w.mean(axis=1))
    elif kind == "ema":
        out = _seeded(close, n, 2.0 / (n + 1))
    elif kind == "return_percent" and size > n:
        out[n:] = 100.0 * (close[n:] - close[:-n]) / close[:-n]
    elif kind == "efficiency_percent" and size > n:
        path = _windowed(np.abs(np.diff(close)), n, lambda w: w.sum(axis=1))
        out[n:] = np.where(path > 0, 100.0 * np.abs(close[n:] - close[:-n]) / np.where(path > 0, path, 1.0), np.nan)
    elif kind == "highest" and size > n:
        out[n:] = _windowed(high[:-1], n, lambda w: w.max(axis=1))
    elif kind == "lowest" and size > n:
        out[n:] = _windowed(low[:-1], n, lambda w: w.min(axis=1))
    elif kind == "channel_percent" and size >= n:
        top = _windowed(high, n, lambda w: w.max(axis=1))
        bottom = _windowed(low, n, lambda w: w.min(axis=1))
        spread = top - bottom
        out[n - 1:] = np.where(spread > 0, 100.0 * (close[n - 1:] - bottom) / np.where(spread > 0, spread, 1.0), np.nan)
    elif kind == "zscore" and size >= n:
        # Distances to the last close, so that small moves at a high price keep their digits.
        def score(w: Array) -> Array:
            far = w - w[:, -1:]
            total = far.sum(axis=1)
            spread = n * np.sum(far * far, axis=1) - total * total
            moved = spread > (1e-13 * n * w[:, -1]) ** 2
            return np.where(moved, -total / np.sqrt(np.where(moved, spread, 1.0)), np.nan)

        out[n - 1:] = _windowed(close, n, score)
    elif kind == "rsi" and size > n:
        change = np.diff(close)
        gain, loss = _seeded(np.maximum(change, 0.0), n, 1.0 / n), _seeded(np.maximum(-change, 0.0), n, 1.0 / n)
        both = gain + loss
        out[1:] = np.where(both > 0, 100.0 * gain / np.where(both > 0, both, 1.0), np.nan)
    elif kind == "autocorrelation" and size > n:
        def reduce(w: Array) -> Array:
            centred = w - w.mean(axis=1, keepdims=True)
            spread = np.sum(centred * centred, axis=1)
            moved = spread > _STILL
            return np.where(moved, np.sum(centred[:, 1:] * centred[:, :-1], axis=1) / np.where(moved, spread, 1.0), np.nan)

        out[n:] = _windowed(_returns(close), n, reduce)
    elif kind == "volatility_percent":
        out = _volatility(close, n)
    elif kind == "volatility_ratio":
        short, long = _volatility(close, n), _volatility(close, lengths[1])
        out = np.where(long > 0, short / np.where(long > 0, long, 1.0), np.nan)
    elif kind == "atr_percent" and size > n:
        before = close[:-1]
        ranges = np.maximum(high[1:] - low[1:], np.maximum(np.abs(high[1:] - before), np.abs(low[1:] - before)))
        out[1:] = 100.0 * _seeded(ranges, n, 1.0 / n) / close[1:]
    elif kind == "volume_ratio" and size > n:
        average = _windowed(volume[:-1], n, lambda w: w.mean(axis=1))
        out[n:] = np.where(average > 0, volume[n:] / np.where(average > 0, average, 1.0), np.nan)
    elif kind == "funding_percent_per_year" and size >= n:
        out[n - 1:] = _windowed(paid, n, lambda w: w.mean(axis=1))
    return out


def _in_steps(columns: Sequence[Sequence[Decimal]]) -> list[Array]:
    """Prices counted in their smallest common decimal step: whole numbers, which float64 adds and subtracts exactly."""
    exponent = 0
    for column in columns:
        for value in column:
            power = value.normalize().as_tuple().exponent
            assert isinstance(power, int)  # nosec B101 - bars hold finite numbers only
            exponent = min(exponent, power)
    if max(max(column) for column in columns).scaleb(-exponent) >= 2 ** 53:
        exponent = 0  # more digits than float64 has: the rounded prices do as well
    return [np.array([float(value.scaleb(-exponent)) for value in column]) for column in columns]


#: Kinds that compare a price with a price. The others do not change with the unit of the price.
_PRICED: Final = frozenset({"sma", "ema", "highest", "lowest"})


# ---------------------------------------------------------------------------
# Simulation: the loop of ``rule_strategy_engine_v1._simulate`` in float64, compiled
# ---------------------------------------------------------------------------

_TOTALS: Final = 10  # net return, worst drawdown, cubes, fourths, gains, losses, trading cost, holding cost, turnover, lowest margin ratio
_COUNTS: Final = 5  # trades, wins, bars in the market, ruined, liquidated


@njit(cache=True, nogil=True)
def _simulate(opened: Any, high: Any, low: Any, close: Any, mark_open: Any, mark_high: Any, mark_low: Any, marked: bool, maintenance: float, open_day: Any, close_day: Any, first: Any, start: int, end: int, long_entry: Any, long_exit: Any, short_entry: Any, short_exit: Any,
              long_entry_row: Any, long_exit_row: Any, short_entry_row: Any, short_exit_row: Any,
              stops: Any, targets: Any, trails: Any, holdings: Any, cooldowns: Any, fractions: Any, rate: float,
              long_carry: float, short_carry: float, funds: Any, totals: Any, whole: Any, block_sums: Any,
              block_squares: Any, block_exposure: Any) -> None:  # pragma: no cover - compiled, measured through its results
    bars, blocks = end - start, block_sums.shape[0]
    funded = funds.shape[1] > 0  # lines: at the open, inside the bar, worst for a long and for a short, at the close
    for v in range(stops.size):
        enter_long, leave_long = long_entry[long_entry_row[v]], long_exit[long_exit_row[v]]
        enter_short, leave_short = short_entry[short_entry_row[v]], short_exit[short_exit_row[v]]
        stop_loss, take_profit, trailing = stops[v], targets[v], trails[v]
        cash, side, units, entry, best = 1.0, 0, 0.0, 0.0, 0.0
        entry_cost = day_cost = entry_day = level = goal = given = 0.0
        entry_bar = 0
        last_exit = -1.0e18
        acts, turn = False, 0
        previous = peak = 1.0
        lowest = inf
        for i in range(start, end):
            leave, at_price, at_day, lost, owed = False, 0.0, 0.0, False, 0.0
            block = (i - start) * blocks // bars
            if acts:
                acts = False
                if side != 0:
                    leave, at_price, at_day = True, opened[i], open_day[i]
                    if funded:
                        owed = max(0.0, units * funds[0, i])
                    at = mark_open[i]
                    left = cash - owed + units * (at - entry) - day_cost * (open_day[i] - entry_day)
                    lowest = min(lowest, left / (abs(units) * at))
                    if left <= maintenance * abs(units) * at:
                        leave, lost = False, True
                        whole[4, v] = 1
            for phase in range(3):  # leave at the open, within the bar, at the close of the last bar of a run
                if lost:
                    break
                if phase == 0 and not leave:
                    pass
                elif phase == 1 and side != 0:
                    worst = low[i] if side > 0 else high[i]
                    good = high[i] if side > 0 else low[i]
                    has_stop, has_goal = level > 0.0, take_profit < inf
                    first_due = due = worst_due = 0.0
                    if funded:
                        first_due = units * funds[0, i] if i != entry_bar else 0.0
                        due = units * funds[1, i]
                        worst_due = abs(units) * (funds[2, i] if side > 0 else funds[3, i])
                    gapped = (has_stop and side * (opened[i] - level) <= _TOL * level
                              or has_goal and side * (goal - opened[i]) <= _TOL * abs(goal))
                    stopped = has_stop and side * (worst - level) <= _TOL * level
                    if gapped:
                        at = mark_open[i]
                        left = cash - max(0.0, first_due) + units * (at - entry) - day_cost * (open_day[i] - entry_day)
                    else:
                        at = mark_low[i] if side > 0 else mark_high[i]
                        held = day_cost * (close_day[i] - entry_day) + first_due + worst_due
                        if stopped and not marked and cash + units * (level - entry) - held > maintenance * abs(units) * level:
                            at = level  # one price series: the stop comes before any worse price
                        left = cash + units * (at - entry) - held
                    lowest = min(lowest, left / (abs(units) * at))
                    if left <= maintenance * abs(units) * at:
                        lost = True
                        whole[4, v] = 1
                        break
                    if gapped:
                        leave, at_price, owed = True, opened[i], max(0.0, first_due)
                    elif stopped:
                        leave, at_price, owed = True, level, first_due + worst_due
                    elif has_goal and side * (goal - good) <= _TOL * abs(goal):
                        leave, at_price, owed = True, goal, first_due + worst_due
                    else:
                        if funded:
                            cash -= first_due + due
                            given += first_due + due
                        best = max(best, good) if side > 0 else min(best, good)
                        if trailing < inf:
                            follow = best * (1.0 - side * trailing)
                            if level == 0.0 or side * follow > side * level:
                                level = follow
                    at_day = close_day[i]
                elif phase == 2 and side != 0 and (i + 1 == end or first[i + 1]):
                    leave, at_price, at_day = True, close[i], close_day[i]
                    if funded:
                        owed = max(0.0, units * funds[4, i])
                if leave:
                    leave = False
                    gross = units * (at_price - entry)
                    value = abs(units) * at_price
                    cost, carry = value * rate, day_cost * (at_day - entry_day) + owed
                    cash += gross - cost - carry
                    carry += given
                    net = gross - cost - carry - entry_cost
                    whole[0, v] += 1
                    if net > 0:
                        whole[1, v] += 1
                        totals[4, v] += net
                    else:
                        totals[5, v] -= net
                    totals[6, v] += cost + entry_cost
                    totals[7, v] += carry
                    totals[8, v] += value
                    side, units, day_cost = 0, 0.0, 0.0
                    last_exit = i
                if phase == 0:
                    if turn != 0 and cash > 0.0:
                        side, entry, best, entry_bar, entry_day = turn, opened[i], opened[i], i, open_day[i]
                        value = fractions[v] * cash / (1.0 + rate)
                        units, entry_cost = side * value / entry, value * rate
                        cash -= entry_cost
                        given = max(0.0, units * funds[0, i]) if funded else 0.0
                        cash -= given
                        totals[8, v] += value
                        day_cost = value * (long_carry if side > 0 else short_carry)
                        tight = min(stop_loss, trailing)
                        level = entry * (1.0 - side * tight) if tight < inf else 0.0  # 0: no stop
                        goal = entry * (1.0 + side * take_profit) if take_profit < inf else 0.0
                    turn = 0
                    if side != 0:
                        whole[2, v] += 1
                        block_exposure[block, v] += side * fractions[v]
            if not lost and i + 1 != end and not first[i + 1]:
                want_long, want_short = enter_long[i], enter_short[i]
                if want_long and want_short:
                    want_long = want_short = False
                if side != 0:
                    opposite = want_short if side > 0 else want_long
                    done = leave_long[i] if side > 0 else leave_short[i]
                    if opposite or done or i - entry_bar + 1 >= holdings[v]:
                        acts, turn = True, -side if opposite and cooldowns[v] == 0 else 0
                elif (want_long or want_short) and i - last_exit >= cooldowns[v]:
                    acts, turn = True, 1 if want_long else -1
            equity = cash
            if side != 0 and not lost:
                equity += units * (close[i] - entry) - day_cost * (close_day[i] - entry_day)
            if lost or equity <= 0.0:
                whole[3, v] = 1
                equity = 0.0
            change = equity / previous - 1.0
            previous = equity
            peak = max(peak, equity)
            totals[1, v] = max(totals[1, v], 1.0 - equity / peak)
            square = change * change
            block_sums[block, v] += change
            block_squares[block, v] += square
            totals[2, v] += square * change
            totals[3, v] += square * square
            if equity == 0.0:
                break
        totals[0, v] = previous - 1.0
        totals[9, v] = lowest


@dataclass(frozen=True, slots=True)
class KernelResultV1:
    """One value per variant, in the order asked for. Ratios are ``nan`` where they are not defined."""

    net_return: Array
    max_drawdown: Array
    mean: Array  # per bar, net
    deviation: Array  # per bar, population
    skewness: Array
    kurtosis: Array  # of a normal distribution: 3
    trades: Array
    wins: Array
    gains: Array
    losses: Array
    trading_cost: Array  # as parts of the starting equity
    carry: Array
    turnover: Array
    bars_in_market: Array
    ruined: Array
    liquidated: Array  # at the mark price, or at the traded price where the bars carry no mark
    lowest_margin_ratio: Array  # inf: never in a position; see ``rule_strategy_engine_v1``
    block_sums: Array  # blocks x variants
    block_squares: Array
    block_exposure: Array  # signed part of the equity in the market, summed over the bars of the block
    block_bars: Array  # blocks
    bars: int
    bars_per_year: float

    @property
    def sharpe(self) -> Array:
        """Yearly Sharpe ratio, as in ``measures_v1``."""
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(self.deviation > 0, self.mean / self.deviation, np.nan) * np.sqrt(self.bars_per_year)


def join_results_v1(parts: Sequence[KernelResultV1]) -> KernelResultV1:
    first = parts[0]
    shared: dict[str, Any] = {"block_bars": first.block_bars, "bars": first.bars, "bars_per_year": first.bars_per_year}
    names = [name for name in KernelResultV1.__slots__ if name not in shared]
    return KernelResultV1(**shared, **{name: np.concatenate([getattr(part, name) for part in parts], axis=-1) for name in names})


class RuleKernelV1:
    """The kernel over one bar series. Feature lines stay in memory for the life of the object."""

    def __init__(self, bars: BarSeriesV1) -> None:
        def floats(values: Sequence[Decimal]) -> Array:
            return np.array([float(value) for value in values])

        self.bars = bars
        self.fields: dict[str, Array] = {
            "open": floats(bars.open), "high": floats(bars.high), "low": floats(bars.low), "close": floats(bars.close),
            "volume": floats(bars.volume)}
        steps = _in_steps((bars.open, bars.high, bars.low, bars.close))
        self._steps = dict(zip(("open", "high", "low", "close"), steps, strict=True), volume=self.fields["volume"])
        # As a yearly rate in percent for each bar; without funding there is none to read.
        self._paid = None if bars.paid is None else floats(bars.paid) * 100.0 * float(bars.bars_per_year)
        self.run_start = np.array(bars.run_start)
        self.first = self.run_start == np.arange(bars.size)
        epoch = bars.open_at[0]
        self.opened = np.array([(at - epoch).total_seconds() for at in bars.open_at]) / 86_400.0
        self.closed = np.array([(at - epoch).total_seconds() for at in bars.close_at]) / 86_400.0
        # The prices the venue values and liquidates at; the traded ones where no mark is published.
        self.marks: tuple[Array, ...] = (
            (self.fields["open"], self.fields["high"], self.fields["low"]) if bars.marks is None else
            tuple(np.ascontiguousarray(line) for line in np.array([[float(x) for x in row[:3]] for row in bars.marks]).T))
        self._lines: dict[FeatureKeyV1, Array] = {}
        self._funds: tuple[FundingSeriesV1, Array] | None = None

    # -- lines -------------------------------------------------------------

    def feature(self, key: FeatureKeyV1) -> Array:
        line = self._lines.get(key)
        if line is None:
            kind, lengths = key
            if not lengths:
                part = {"hour_utc": lambda at: at.hour, "weekday_utc": lambda at: at.weekday(),
                        "day_of_month_utc": lambda at: at.day}[kind]
                line = np.array([float(part(at)) for at in self.bars.close_at])
            else:
                if self._paid is None and FEATURES_V1[kind].needs == "funding":
                    raise RuleStrategyEngineError("bars_carry_no_funding")
                f = {**(self.fields if kind in _PRICED else self._steps), "paid": np.zeros(self.bars.size) if self._paid is None else self._paid}
                line = np.concatenate([
                    _run_feature(kind, lengths, *(f[name][a:b] for name in ("open", "high", "low", "close", "volume", "paid")))
                    for a, b in runs_v1(self.bars)])
            self._lines[key] = line
        return line

    def _values(self, item: OperandV1) -> Array:
        if item.source == "value":
            return np.full(self.bars.size, float(item.times))
        base = self.feature(item.feature) if item.feature is not None else self.fields[str(item.bar_field)]
        return base if item.times == 1 else base * float(item.times)

    def truth(self, rule: ResolvedRuleV1) -> tuple[Array, Array]:
        """``(true, false)`` per bar; neither where the rule is unknown."""
        kind = rule[0]
        if kind == "not":
            yes, no = self.truth(rule[1])
            return no, yes
        if kind in ("all", "any"):
            parts = [self.truth(part) for part in rule[1]]
            join, split = (np.logical_and, np.logical_or) if kind == "all" else (np.logical_or, np.logical_and)
            return join.reduce([yes for yes, _ in parts]), split.reduce([no for _, no in parts])
        _, op, left, right = rule
        a, b = self._values(left), self._values(right)
        gap = a - b
        limit = _TOL * np.maximum(np.maximum(np.abs(a), np.abs(b)), 1.0 if has_absolute_floor_v1(left, right) else 0.0)
        known = ~np.isnan(gap)
        with np.errstate(invalid="ignore"):
            above, below = gap > limit, gap < -limit
        if op in ("crosses_above", "crosses_below"):
            now = above if op == "crosses_above" else below
            before, before_known = np.roll(now, 1), np.roll(known, 1)
            both = known & before_known & ~self.first
            return both & now & ~before, both & ~(now & ~before)
        yes = {">": above, ">=": known & ~below, "<": below, "<=": known & ~above}[op]
        return yes, known & ~yes

    # -- evaluation --------------------------------------------------------

    def funding_lines(self, funding: FundingSeriesV1 | None, costs: CostAssumptionsV1, start: int, stop: int) -> Array:
        """The five lines of ``FundingByBarV1`` as an array; without funding it has no columns."""
        if funding is None:
            return np.zeros((5, 0))
        check_funding_v1(self.bars, costs, funding, start, stop)
        if self._funds is None or self._funds[0] is not funding:
            lines = funding_by_bar_v1(funding, self.bars.open_at, self.bars.close_at)
            self._funds = funding, np.array([[float(value) for value in line] for line in (
                lines.at_open, lines.inside, lines.long_worst, lines.short_worst, lines.at_close)])
        return self._funds[1]

    def evaluate_points(self, strategy: RuleStrategyV1, indices: Array, costs: CostAssumptionsV1, *, start: int, stop: int,
                        blocks: int, batch: int = DEFAULT_BATCH_V1, funding: FundingSeriesV1 | None = None,
                        margin: MarginTermsV1 | None = None) -> KernelResultV1:
        """Variants of ``strategy`` by parameter-point index; every index must be admissible."""
        parts = [self._evaluate(self._plan(strategy, indices[at:at + batch]), costs, start, stop, blocks, funding, margin)
                 for at in range(0, len(indices), batch)]
        return join_results_v1(parts)

    def evaluate_variants(self, variants: Sequence[ResolvedStrategyV1], costs: CostAssumptionsV1, *, start: int, stop: int,
                          blocks: int, funding: FundingSeriesV1 | None = None,
                          margin: MarginTermsV1 | None = None) -> KernelResultV1:
        """Any variants, also of different strategies."""
        count = len(variants)
        lines: list[Array | None] = []
        rows: list[Array] = []
        for slot in RULE_SLOTS_V1:
            table, row = self._table([getattr(variant, slot) for variant in variants])
            lines.append(table)
            rows.append(row)

        def column(name: str, missing: float) -> Array:
            values = (getattr(variant, name) for variant in variants)
            return np.fromiter((missing if v is None else float(v) for v in values), float, count)

        return self._evaluate(_Plan(count, tuple(lines), tuple(rows), column("stop_loss", inf), column("take_profit", inf),
                                    column("trailing_stop", inf), column("max_holding_bars", inf),
                                    column("cooldown_bars", 0.0), column("fraction", 0.0)), costs, start, stop, blocks, funding,
                              margin)

    def _table(self, rules: Sequence[ResolvedRuleV1 | None]) -> tuple[Array | None, Array]:
        """Distinct rule lines as ``lines x bars`` and the line of every variant."""
        where: dict[ResolvedRuleV1 | None, int] = {}
        rows: Array = np.fromiter((where.setdefault(rule, len(where)) for rule in rules), np.intp, len(rules))
        if list(where) == [None]:
            return None, rows
        empty: Array = np.zeros(self.bars.size, dtype=bool)
        return np.stack([empty if rule is None else self.truth(rule)[0] for rule in where]), rows

    def _plan(self, strategy: RuleStrategyV1, indices: Array) -> _Plan:
        """Numbers of a batch without resolving every variant: only distinct uses of parameters are resolved."""
        count = len(indices)
        space, doc = strategy.space, strategy.document
        digits: dict[str, Array] = {}
        rest = np.asarray(indices, dtype=np.int64)
        for domain in reversed(space.domains if space is not None else ()):
            rest, digits[domain.name] = np.divmod(rest, len(domain.values))
        if count and (int(np.min(indices)) < 0 or np.any(rest)):
            raise RuleStrategyEngineError("parameter_point_index_out_of_range")
        values = {} if space is None else {
            domain.name: np.array([float(v) for v in domain.values])[digits[domain.name]] for domain in space.domains}
        for left, op, right in strategy.constraints:
            a, b = values[left], values[right]
            if not np.all({"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]):
                raise RuleStrategyEngineError("parameter_point_breaks_a_constraint")

        def number(raw: Any, missing: float) -> Array:
            if raw is None:
                return np.full(count, missing)
            return values[raw[1:]] if raw.startswith("$") else np.full(count, float(raw))

        lines: list[Array | None] = []
        rows: list[Array] = []
        for slot in RULE_SLOTS_V1:
            if doc[slot] is None:
                lines.append(None)
                rows.append(np.zeros(count, dtype=np.intp))
                continue
            used = sorted(_parameters_of(doc, doc[slot]))
            code: Array = np.zeros(count, dtype=np.int64)
            for name in used:
                code = code * (int(digits[name].max()) + 1) + digits[name]
            _, first, row = np.unique(code, return_index=True, return_inverse=True)
            rules = [getattr(strategy.resolve(strategy.point_at(int(indices[at]))), slot) for at in first]
            lines.append(np.stack([self.truth(rule)[0] for rule in rules]))
            rows.append(row.astype(np.intp))
        exits, sizing = doc["exits"], doc["sizing"]
        stop = number(exits["stop_loss_percent"], inf) / 100.0
        fraction = (number(sizing["fraction"], 0.0) if sizing["kind"] == "fraction" else
                    np.minimum(number(sizing["risk_percent"], 0.0) / 100.0 / stop, number(sizing["max_fraction"], 0.0)))
        return _Plan(count, tuple(lines), tuple(rows), stop, number(exits["take_profit_percent"], inf) / 100.0,
                     number(exits["trailing_stop_percent"], inf) / 100.0, number(exits["max_holding_bars"], inf),
                     number(doc["cooldown_bars"], 0.0), fraction)

    def _evaluate(self, plan: _Plan, costs: CostAssumptionsV1, start: int, stop: int, blocks: int,
                  funding: FundingSeriesV1 | None, margin: MarginTermsV1 | None = None) -> KernelResultV1:
        if not 0 <= start < stop <= self.bars.size or stop - start < 2 or not 1 <= blocks <= stop - start:
            raise RuleStrategyEngineError("window_outside_the_bars")
        funds = self.funding_lines(funding, costs, start, stop)
        count, bars = plan.count, stop - start
        totals: Array = np.zeros((_TOTALS, count))
        whole: Array = np.zeros((_COUNTS, count), dtype=np.int64)
        block_sums, block_squares, block_exposure = (np.zeros((blocks, count)) for _ in range(3))
        never: Array = np.zeros((1, self.bars.size), dtype=bool)
        tables = [never if table is None else np.ascontiguousarray(table) for table in plan.lines]
        f = self.fields
        _simulate(f["open"], f["high"], f["low"], f["close"], *self.marks, self.bars.marks is not None,
                  0.0 if margin is None else float(margin.maintenance_rate), self.opened, self.closed, self.first, start, stop,
                  *tables, *plan.rows, plan.stop, plan.target, plan.trailing, plan.holding, plan.cooldown, plan.fraction,
                  float(costs.per_side), float(costs.carry(1)) / DAYS_PER_YEAR_V1, float(costs.carry(-1)) / DAYS_PER_YEAR_V1,
                  funds, totals, whole, block_sums, block_squares, block_exposure)
        net, worst, cubes, fourths, gains, losses, paid, carried, turned, lowest = totals
        trades, wins, in_market, ruined, liquidated = whole
        sums, squares = block_sums.sum(axis=0), block_squares.sum(axis=0)
        mean = sums / bars
        variance = np.maximum(squares / bars - mean * mean, 0.0)
        # A line without a trade leaves nothing but rounding; it has no deviation.
        deviation = np.where(variance > _STILL, np.sqrt(variance), 0.0)
        third = cubes / bars - 3 * mean * squares / bars + 2 * mean ** 3
        fourth = fourths / bars - 4 * mean * cubes / bars + 6 * mean ** 2 * squares / bars - 3 * mean ** 4
        with np.errstate(divide="ignore", invalid="ignore"):
            skewness = np.where(deviation > 0, third / deviation ** 3, np.nan)
            kurtosis = np.where(deviation > 0, fourth / deviation ** 4, np.nan)
        return KernelResultV1(
            net_return=net, max_drawdown=worst, mean=mean, deviation=deviation, skewness=skewness, kurtosis=kurtosis,
            trades=trades, wins=wins, gains=gains, losses=losses, trading_cost=paid, carry=carried, turnover=turned,
            bars_in_market=in_market, ruined=ruined.astype(bool), liquidated=liquidated.astype(bool),
            lowest_margin_ratio=lowest, block_sums=block_sums, block_squares=block_squares,
            block_exposure=block_exposure,
            block_bars=np.bincount((np.arange(bars) * blocks) // bars, minlength=blocks), bars=bars,
            bars_per_year=float(self.bars.bars_per_year))


@dataclass(frozen=True, slots=True)
class _Plan:
    count: int
    lines: tuple[Array | None, ...]  # per rule slot: distinct lines x bars
    rows: tuple[Array, ...]  # per rule slot: the line of every variant
    stop: Array
    target: Array
    trailing: Array
    holding: Array
    cooldown: Array
    fraction: Array


def _parameters_of(document: Mapping[str, Any], raw: Any) -> set[str]:
    """Parameters a rule depends on, its features' lengths included."""
    if isinstance(raw, str):
        if raw.startswith("$"):
            return {raw[1:]}
        return _parameters_of(document, [v for k, v in document["features"].get(raw, {}).items() if k != "kind"])
    if isinstance(raw, dict):
        return set().union(*(_parameters_of(document, value) for key, value in raw.items() if key != "op"))
    if isinstance(raw, list):
        return set().union(*(_parameters_of(document, value) for value in raw))
    return set()


def admissible_indices_v1(strategy: RuleStrategyV1, indices: Array) -> Array:
    """The indices whose parameter point satisfies every constraint, in the same order."""
    if strategy.space is None or not strategy.constraints:
        return indices
    values: dict[str, Array] = {}
    rest = np.asarray(indices, dtype=np.int64)
    for domain in reversed(strategy.space.domains):
        rest, digit = np.divmod(rest, len(domain.values))
        values[domain.name] = np.array([float(v) for v in domain.values])[digit]
    keep: Array = np.ones(len(indices), dtype=bool)
    for left, op, right in strategy.constraints:
        a, b = values[left], values[right]
        keep &= {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    return indices[keep]


__all__ = [
    "DEFAULT_BATCH_V1",
    "KERNEL_VERSION_V1",
    "KernelResultV1",
    "RuleKernelV1",
    "admissible_indices_v1",
    "join_results_v1",
]
