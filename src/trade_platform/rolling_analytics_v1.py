"""Rolling-window performance analytics v1 -- pure, offline, deterministic.

One dated period-return series (optionally with an aligned benchmark) is evaluated over every
trailing window of ``window_length`` periods. No I/O, no provider access, no market data
acquisition. The module owns **no metric formulas**: every number is produced by an existing,
separately pinned implementation and only passed through, quantized and labelled.

* total / annualized return, annualized volatility -- ``strategy_scorecard_v2.performance_metrics``
  applied to the window's returns (population estimators, ddof = 0; annualized return is
  UNAVAILABLE below one year of periods, exactly as there);
* Sharpe / Sortino -- the same function applied to the window's **excess** returns
  ``r_t - risk_free_per_period``: Sharpe = mean(excess) / std(excess) * sqrt(periods_per_year);
  Sortino's minimum acceptable return is the risk-free rate (downside deviation averaged over all
  periods of the window);
* maximum drawdown -- ``drawdown_analytics_v1`` applied to the window alone: the peak is seeded at
  the window's own start (equity 1), so it is a *window-local* drawdown, never the full-history one;
* benchmark-relative metrics (tracking error, information ratio, beta, correlation, alpha, active
  return, capture) -- ``benchmark_analytics_v1.compute_benchmark_analytics_v1`` on the window's two
  aligned series (its own conventions: zero risk-free rate for the relative metrics).

Explicit inputs (no defaults): ``window_length`` (periods, >= 2), ``valuation_frequency``,
``periods_per_year`` (must be a recognised annualization convention for that frequency),
``risk_free_per_period`` (the caller's explicit economic assumption; pass ``Decimal(0)`` to assume
none). The risk-free rate is a constant per-period rate in [0, 1); a window whose excess return would
fall to -1 or below reports Sharpe/Sortino UNAVAILABLE.

Missing periods are never filled or treated as zero: the series is the complete period grid and a
period without evidence is ``None``. For WEEKLY/MONTHLY/QUARTERLY/ANNUAL frequencies consecutive
entries must lie in consecutive calendar periods (a silently dropped period is refused as
``period_gap_unmarked``); DAILY grids follow the caller's session calendar and cannot be verified
here. Any window containing a missing portfolio period (or, with a benchmark, a missing benchmark
period) is reported with every metric UNAVAILABLE and a stable reason.

A window whose delegated arithmetic is out of range (for example 80 consecutive +1000 returns) is
reported with every metric UNAVAILABLE (``ARITHMETIC_INVALID``) and does not abort the other windows.
The delegated module versions are bound into the input hash. Work is capped (5,000 windows and
500,000 window-periods, roughly 12 microseconds per element, i.e. about 10 s).

Point-in-time: the window ending at index ``e`` uses only entries ``e - window_length + 1 .. e``
(pinned by a prefix-invariance test). Windows are listed for every endpoint with a full window;
earlier endpoints have no window (there is no partial-window output).

Numeric policy: ``Decimal`` only, explicit arithmetic context (precision 60, traps on) around every
delegated call, results quantized to 8 decimals (ROUND_HALF_EVEN) before hashing. Research
analytics only; never an executable authority.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    Underflow,
    localcontext,
)
from enum import StrEnum

from trade_platform.benchmark_analytics_v1 import (
    CALCULATION_VERSION as BENCHMARK_VERSION,
)
from trade_platform.benchmark_analytics_v1 import (
    BenchmarkAnalyticsError,
    compute_benchmark_analytics_v1,
)
from trade_platform.drawdown_analytics_v1 import (
    CALCULATION_VERSION as DRAWDOWN_VERSION,
)
from trade_platform.drawdown_analytics_v1 import (
    DrawdownAnalyticsError,
    compute_drawdown_analytics_v1,
)
from trade_platform.strategy_lab_study_v1 import identity_hash_v1
from trade_platform.strategy_scorecard_v2 import ScorecardV2Error, performance_metrics

CALCULATION_VERSION = "rolling-analytics-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_MAX_RETURN = Decimal(1000)
_MAX_OBSERVATIONS = 100_000
_MAX_WINDOWS = 5_000
_MAX_WINDOW_WORK = 500_000  # windows x window_length (about 12 us per element: <= ~10 s)
_MAX_DIGITS = 30
_MAX_DECIMALS = 18
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow, Underflow],
)


class RollingAnalyticsError(ValueError):
    """Malformed request; the message is a stable code."""


class ValuationFrequencyV1(StrEnum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    ANNUAL = "ANNUAL"


_ANNUALIZATION = {
    ValuationFrequencyV1.DAILY: frozenset({252, 260, 365}),
    ValuationFrequencyV1.WEEKLY: frozenset({52}),
    ValuationFrequencyV1.MONTHLY: frozenset({12}),
    ValuationFrequencyV1.QUARTERLY: frozenset({4}),
    ValuationFrequencyV1.ANNUAL: frozenset({1}),
}


class ReasonV1(StrEnum):
    MISSING_PORTFOLIO_PERIOD_IN_WINDOW = "MISSING_PORTFOLIO_PERIOD_IN_WINDOW"
    MISSING_BENCHMARK_PERIOD_IN_WINDOW = "MISSING_BENCHMARK_PERIOD_IN_WINDOW"
    WINDOW_BELOW_ONE_YEAR = "WINDOW_BELOW_ONE_YEAR"
    ZERO_VOLATILITY = "ZERO_VOLATILITY"
    ZERO_DOWNSIDE_DEVIATION = "ZERO_DOWNSIDE_DEVIATION"
    EXCESS_RETURN_OUT_OF_DOMAIN = "EXCESS_RETURN_OUT_OF_DOMAIN"
    ARITHMETIC_INVALID = "ARITHMETIC_INVALID"
    # benchmark-relative reasons are passed through from benchmark_analytics_v1 by value


@dataclass(frozen=True, slots=True)
class RollingMetricV1:
    name: str
    value: Decimal | None
    unit: str
    reason: str | None


@dataclass(frozen=True, slots=True)
class RollingWindowV1:
    end_index: int
    start_date: date
    end_date: date
    complete: bool
    metrics: tuple[RollingMetricV1, ...]

    def get(self, name: str) -> RollingMetricV1:
        for metric in self.metrics:
            if metric.name == name:
                return metric
        raise KeyError(name)


@dataclass(frozen=True, slots=True)
class RollingAnalyticsV1:
    observations: int
    window_length: int
    valuation_frequency: str
    periods_per_year: int
    risk_free_per_period: Decimal
    has_benchmark: bool
    calculation_version: str
    input_hash: str
    windows: tuple[RollingWindowV1, ...]
    complete_windows: int
    result_hash: str


def _canonical(value: Decimal) -> str:
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal | None:
    try:
        quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    except ArithmeticError:
        return None
    return abs(quantized) if quantized.is_zero() else quantized


def _period_index(when: date, frequency: ValuationFrequencyV1) -> int:
    if frequency is ValuationFrequencyV1.WEEKLY:
        iso = when.isocalendar()
        return date.fromisocalendar(iso.year, iso.week, 1).toordinal() // 7
    if frequency is ValuationFrequencyV1.MONTHLY:
        return when.year * 12 + when.month - 1
    if frequency is ValuationFrequencyV1.QUARTERLY:
        return when.year * 4 + (when.month - 1) // 3
    if frequency is ValuationFrequencyV1.ANNUAL:
        return when.year
    return when.toordinal()


def _validated(
    series: Sequence[tuple[date, Decimal | None]], name: str, frequency: ValuationFrequencyV1,
) -> tuple[tuple[date, Decimal | None], ...]:
    if not isinstance(series, (tuple, list)) or not series:
        raise RollingAnalyticsError(f"{name}_series_required")
    if len(series) > _MAX_OBSERVATIONS:
        raise RollingAnalyticsError(f"{name}_series_too_long")
    previous: date | None = None
    for item in series:
        if not (isinstance(item, tuple) and len(item) == 2):
            raise RollingAnalyticsError(f"{name}_entry_malformed")
        when, value = item
        if type(when) is not date:
            raise RollingAnalyticsError(f"{name}_period_must_be_a_date")
        if previous is not None:
            if when <= previous:
                raise RollingAnalyticsError(f"{name}_periods_must_strictly_increase")
            if frequency is not ValuationFrequencyV1.DAILY and (
                _period_index(when, frequency) != _period_index(previous, frequency) + 1
            ):
                raise RollingAnalyticsError(f"{name}_period_gap_unmarked")
        previous = when
        if value is None:
            continue
        if (
            type(value) is not Decimal or not value.is_finite()
            or value <= Decimal(-1) or value > _MAX_RETURN
        ):
            raise RollingAnalyticsError(f"{name}_return_invalid")
        parts = value.as_tuple()
        if len(parts.digits) > _MAX_DIGITS or int(parts.exponent) < -_MAX_DECIMALS:
            raise RollingAnalyticsError(f"{name}_return_precision_unsupported")
    return tuple(series)


_METRIC_NAMES = (
    "total_return", "annualized_return", "annualized_volatility", "sharpe", "sortino", "max_drawdown",
)
_UNITS = {
    "total_return": "fraction", "annualized_return": "fraction", "annualized_volatility": "fraction",
    "sharpe": "ratio", "sortino": "ratio", "max_drawdown": "fraction",
}


def _all_unavailable(reason: ReasonV1, benchmark: bool) -> tuple[RollingMetricV1, ...]:
    names = [(n, _UNITS[n]) for n in _METRIC_NAMES]
    if benchmark:
        names += [(n, u) for n, u in _BENCHMARK_NAMES]
    return tuple(RollingMetricV1(n, None, u, reason.value) for n, u in sorted(names))


_BENCHMARK_NAMES = (
    ("alpha_annualized", "fraction"), ("beta", "ratio"), ("correlation", "ratio"),
    ("down_capture", "ratio"), ("information_ratio", "ratio"),
    ("mean_active_return_annualized", "fraction"), ("tracking_error", "fraction"),
    ("up_capture", "ratio"),
)


def _window_metrics(
    pairs: list[tuple[date, Decimal]], bench: list[tuple[date, Decimal]] | None, ppy: int, rf: Decimal,
) -> tuple[RollingMetricV1, ...]:
    out: list[RollingMetricV1] = []
    returns = tuple(v for _, v in pairs)
    with localcontext(_ARITH):
        base = {m.name: m for m in performance_metrics(returns, periods_per_year=ppy)}
        excess = tuple(v - rf for v in returns)
        if any(x <= Decimal(-1) for x in excess):
            risk = None
        else:
            risk = {m.name: m for m in performance_metrics(excess, periods_per_year=ppy)}

        def put(name: str, value: Decimal | None, reason: ReasonV1 | None) -> None:
            if value is None:
                out.append(RollingMetricV1(name, None, _UNITS[name], None if reason is None else reason.value))
                return
            quantized = _q(value)
            if quantized is None:
                out.append(RollingMetricV1(name, None, _UNITS[name], ReasonV1.ARITHMETIC_INVALID.value))
            else:
                out.append(RollingMetricV1(name, quantized, _UNITS[name], None))

        put("total_return", base["total_return"].value, None)
        put("annualized_return", base["annualized_return"].value, ReasonV1.WINDOW_BELOW_ONE_YEAR)
        put("annualized_volatility", base["annualized_volatility"].value, None)
        if risk is None:
            put("sharpe", None, ReasonV1.EXCESS_RETURN_OUT_OF_DOMAIN)
            put("sortino", None, ReasonV1.EXCESS_RETURN_OUT_OF_DOMAIN)
        else:
            put("sharpe", risk["sharpe"].value, ReasonV1.ZERO_VOLATILITY)
            put("sortino", risk["sortino"].value, ReasonV1.ZERO_DOWNSIDE_DEVIATION)
        dd = compute_drawdown_analytics_v1(pairs)
        put("max_drawdown", dd.max_drawdown, None)
        if bench is not None:
            rel = compute_benchmark_analytics_v1(pairs, bench, periods_per_year=ppy)
            for m in rel.metrics:
                out.append(RollingMetricV1(
                    m.name, m.value, m.unit, None if m.reason is None else m.reason.value))
    return tuple(sorted(out, key=lambda m: m.name))


def compute_rolling_analytics_v1(
    portfolio: Sequence[tuple[date, Decimal | None]],
    *,
    window_length: int,
    valuation_frequency: ValuationFrequencyV1,
    periods_per_year: int,
    risk_free_per_period: Decimal,
    benchmark: Sequence[tuple[date, Decimal | None]] | None = None,
) -> RollingAnalyticsV1:
    """Trailing-window analytics for every endpoint with a full window."""
    if not isinstance(valuation_frequency, ValuationFrequencyV1):
        raise RollingAnalyticsError("valuation_frequency_invalid")
    if type(periods_per_year) is not int or (
        periods_per_year not in _ANNUALIZATION[valuation_frequency]
    ):
        raise RollingAnalyticsError("annualization_inconsistent_with_frequency")
    if (
        type(risk_free_per_period) is not Decimal or not risk_free_per_period.is_finite()
        or risk_free_per_period < _ZERO or risk_free_per_period >= _ONE
        or int(risk_free_per_period.as_tuple().exponent) < -_MAX_DECIMALS
        or len(risk_free_per_period.as_tuple().digits) > _MAX_DIGITS
    ):
        raise RollingAnalyticsError("risk_free_per_period_invalid")
    if type(window_length) is not int or window_length < 2:
        raise RollingAnalyticsError("window_length_invalid")
    rows = _validated(portfolio, "portfolio", valuation_frequency)
    bench = None if benchmark is None else _validated(benchmark, "benchmark", valuation_frequency)
    if bench is not None and [d for d, _ in rows] != [d for d, _ in bench]:
        raise RollingAnalyticsError("series_periods_not_aligned")
    n = len(rows)
    if window_length > n:
        raise RollingAnalyticsError("window_longer_than_series")
    if (n - window_length + 1) > _MAX_WINDOWS or (n - window_length + 1) * window_length > _MAX_WINDOW_WORK:
        raise RollingAnalyticsError("problem_too_large")
    rf = risk_free_per_period
    windows: list[RollingWindowV1] = []
    for end in range(window_length - 1, n):
        lo = end - window_length + 1
        chunk = rows[lo:end + 1]
        start_date, end_date = chunk[0][0], chunk[-1][0]
        if any(v is None for _, v in chunk):
            windows.append(RollingWindowV1(
                end, start_date, end_date, False,
                _all_unavailable(ReasonV1.MISSING_PORTFOLIO_PERIOD_IN_WINDOW, bench is not None)))
            continue
        bchunk = None if bench is None else bench[lo:end + 1]
        if bchunk is not None and any(v is None for _, v in bchunk):
            windows.append(RollingWindowV1(
                end, start_date, end_date, False,
                _all_unavailable(ReasonV1.MISSING_BENCHMARK_PERIOD_IN_WINDOW, True)))
            continue
        pairs = [(d, v) for d, v in chunk if v is not None]
        bpairs = None if bchunk is None else [(d, v) for d, v in bchunk if v is not None]
        try:
            metrics = _window_metrics(pairs, bpairs, periods_per_year, rf)
        except (ArithmeticError, DrawdownAnalyticsError, BenchmarkAnalyticsError, ScorecardV2Error):
            windows.append(RollingWindowV1(
                end, start_date, end_date, False,
                _all_unavailable(ReasonV1.ARITHMETIC_INVALID, bench is not None)))
            continue
        windows.append(RollingWindowV1(end, start_date, end_date, True, metrics))
    with localcontext(_ARITH):
        input_hash = identity_hash_v1({
            "kind": "rolling_analytics_input_v1", "delegates": {
                "scorecard": "strategy_scorecard_v2.performance_metrics", "drawdown": DRAWDOWN_VERSION,
                "benchmark": BENCHMARK_VERSION,
            }, "window_length": window_length,
            "valuation_frequency": valuation_frequency.value, "periods_per_year": periods_per_year,
            "risk_free_per_period": _canonical(rf), "periods": [d.isoformat() for d, _ in rows],
            "portfolio": [None if v is None else _canonical(v) for _, v in rows],
            "benchmark": None if bench is None else [None if v is None else _canonical(v) for _, v in bench],
        })
        result_hash = identity_hash_v1({
            "kind": "rolling_analytics_v1", "calculation_version": CALCULATION_VERSION,
            "input_hash": input_hash,
            "windows": [
                {
                    "end_index": w.end_index, "complete": w.complete,
                    "metrics": [
                        {"name": m.name, "value": None if m.value is None else _canonical(m.value),
                         "unit": m.unit, "reason": m.reason}
                        for m in w.metrics
                    ],
                }
                for w in windows
            ],
        })
    return RollingAnalyticsV1(
        n, window_length, valuation_frequency.value, periods_per_year, rf, bench is not None,
        CALCULATION_VERSION, input_hash, tuple(windows), sum(1 for w in windows if w.complete), result_hash,
    )
