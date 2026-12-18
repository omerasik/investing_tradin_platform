"""Benchmark-relative portfolio analytics v1 -- pure, offline, deterministic.

Compares one portfolio return series with one benchmark return series that are
aligned period by period. No I/O, no provider access, no market data
acquisition: callers supply already-admitted return series.

Conventions (pinned by ``tests/test_benchmark_analytics_v1.py``; changing any of
them needs a new ``CALCULATION_VERSION``, never a silent edit). They match the
population-estimator conventions of ``strategy_scorecard_v2.performance_metrics``:

* periodic simple returns, each strictly greater than -1 and at most 1000 (finite ``Decimal``),
  with at most 30 significant digits and at most 18 decimal places (so no underflow or
  silent precision loss is possible inside the 60-digit arithmetic context);
* both series carry the same strictly increasing period dates; any mismatch is refused;
* **population** estimators (ddof = 0) for every variance, covariance and standard
  deviation; a sample-estimator tool differs by a known factor of ``sqrt(n / (n - 1))``
  for tracking error / information ratio, while beta and correlation are unaffected;
* risk-free rate and minimum acceptable return are implicitly zero;
* ``periods_per_year`` is supplied by the caller (252 equity sessions, 365 for 24/7 series);
* ``active_return = portfolio - benchmark`` per period (arithmetic);
* tracking error = std(active) * sqrt(periods_per_year);
* information ratio = mean(active) / std(active) * sqrt(periods_per_year);
* beta = cov(portfolio, benchmark) / var(benchmark);
* alpha (Jensen, rf = 0) = (mean(portfolio) - beta * mean(benchmark)) * periods_per_year,
  an arithmetic annualization;
* up / down capture = mean(portfolio | benchmark > 0) / mean(benchmark | benchmark > 0)
  (down: benchmark < 0); arithmetic means, not compounded;
* a metric whose denominator is zero, or whose sample is too small, is UNAVAILABLE with a
  stable reason code -- never zero, never defaulted.

Numeric policy: ``Decimal`` only, explicit arithmetic context (precision 60, traps on),
results quantized to 8 decimal places (ROUND_HALF_EVEN) before hashing. The result is
research analytics only and never an executable authority.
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
    localcontext,
)
from enum import StrEnum

from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "benchmark-analytics-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_MAX_RETURN = Decimal(1000)
_MAX_PERIODS_PER_YEAR = 366 * 24 * 60
_MAX_OBSERVATIONS = 1_000_000
_MAX_DIGITS = 30
_MAX_DECIMALS = 18
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class BenchmarkAnalyticsError(ValueError):
    """Malformed request (never raised for merely unavailable metrics)."""


class ReasonV1(StrEnum):
    INSUFFICIENT_OBSERVATIONS = "INSUFFICIENT_OBSERVATIONS"
    ZERO_VARIANCE_ACTIVE = "ZERO_VARIANCE_ACTIVE"
    ZERO_VARIANCE_BENCHMARK = "ZERO_VARIANCE_BENCHMARK"
    ZERO_VARIANCE_PORTFOLIO = "ZERO_VARIANCE_PORTFOLIO"
    NO_UP_PERIODS = "NO_UP_PERIODS"
    NO_DOWN_PERIODS = "NO_DOWN_PERIODS"
    ARITHMETIC_INVALID = "ARITHMETIC_INVALID"


@dataclass(frozen=True, slots=True)
class MetricV1:
    name: str
    value: Decimal | None
    unit: str
    reason: ReasonV1 | None


@dataclass(frozen=True, slots=True)
class BenchmarkAnalyticsV1:
    observations: int
    first_period: date
    last_period: date
    periods_per_year: int
    calculation_version: str
    input_hash: str
    metrics: tuple[MetricV1, ...]
    result_hash: str

    def get(self, name: str) -> MetricV1:
        for metric in self.metrics:
            if metric.name == name:
                return metric
        raise KeyError(name)


def _validated(series: Sequence[tuple[date, Decimal]], name: str) -> tuple[tuple[date, Decimal], ...]:
    if not isinstance(series, (tuple, list)) or not series:
        raise BenchmarkAnalyticsError(f"{name}_series_required")
    if len(series) > _MAX_OBSERVATIONS:
        raise BenchmarkAnalyticsError(f"{name}_series_too_long")
    previous: date | None = None
    for item in series:
        if not (isinstance(item, tuple) and len(item) == 2):
            raise BenchmarkAnalyticsError(f"{name}_entry_malformed")
        when, value = item
        if not isinstance(when, date) or hasattr(when, "hour"):
            raise BenchmarkAnalyticsError(f"{name}_period_must_be_a_date")
        if previous is not None and when <= previous:
            raise BenchmarkAnalyticsError(f"{name}_periods_must_strictly_increase")
        previous = when
        if (
            not isinstance(value, Decimal) or isinstance(value, bool) or not value.is_finite()
            or value <= Decimal(-1) or value > _MAX_RETURN
        ):
            raise BenchmarkAnalyticsError(f"{name}_return_invalid")
        parts = value.as_tuple()
        if len(parts.digits) > _MAX_DIGITS or int(parts.exponent) < -_MAX_DECIMALS:
            raise BenchmarkAnalyticsError(f"{name}_return_precision_unsupported")
    return tuple(series)


def _canonical(value: Decimal) -> str:
    return format(_ARITH.normalize(value), "f")


def _mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, _ZERO) / Decimal(len(values))


def _cov(xs: Sequence[Decimal], ys: Sequence[Decimal]) -> Decimal:
    mx, my = _mean(xs), _mean(ys)
    return sum(((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)), _ZERO) / Decimal(len(xs))


def _unavailable(name: str, unit: str, reason: ReasonV1) -> MetricV1:
    return MetricV1(name, None, unit, reason)


def _measured(name: str, unit: str, value: Decimal) -> MetricV1:
    try:
        quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    except ArithmeticError:
        return MetricV1(name, None, unit, ReasonV1.ARITHMETIC_INVALID)
    if quantized.is_zero():
        quantized = abs(quantized)  # never a signed zero: it would change the canonical hash
    return MetricV1(name, quantized, unit, None)


def _compute(p: list[Decimal], b: list[Decimal], ppy: int) -> tuple[MetricV1, ...]:
    n = len(p)
    out: list[MetricV1] = []
    active = [x - y for x, y in zip(p, b, strict=True)]
    sqrt_ppy = Decimal(ppy).sqrt()
    if n < 2:
        for name, unit in (
            ("tracking_error", "fraction"), ("information_ratio", "ratio"), ("beta", "ratio"),
            ("correlation", "ratio"), ("alpha_annualized", "fraction"),
        ):
            out.append(_unavailable(name, unit, ReasonV1.INSUFFICIENT_OBSERVATIONS))
    else:
        var_a = _cov(active, active)
        var_b = _cov(b, b)
        var_p = _cov(p, p)
        if var_a == _ZERO:
            out.append(_measured("tracking_error", "fraction", _ZERO))
            out.append(_unavailable("information_ratio", "ratio", ReasonV1.ZERO_VARIANCE_ACTIVE))
        else:
            std_a = var_a.sqrt()
            out.append(_measured("tracking_error", "fraction", std_a * sqrt_ppy))
            out.append(_measured("information_ratio", "ratio", _mean(active) / std_a * sqrt_ppy))
        if var_b == _ZERO:
            out.append(_unavailable("beta", "ratio", ReasonV1.ZERO_VARIANCE_BENCHMARK))
            out.append(_unavailable("alpha_annualized", "fraction", ReasonV1.ZERO_VARIANCE_BENCHMARK))
        else:
            beta = _cov(p, b) / var_b
            out.append(_measured("beta", "ratio", beta))
            out.append(_measured("alpha_annualized", "fraction", (_mean(p) - beta * _mean(b)) * Decimal(ppy)))
        if var_b == _ZERO:
            out.append(_unavailable("correlation", "ratio", ReasonV1.ZERO_VARIANCE_BENCHMARK))
        elif var_p == _ZERO:
            out.append(_unavailable("correlation", "ratio", ReasonV1.ZERO_VARIANCE_PORTFOLIO))
        else:
            out.append(_measured("correlation", "ratio", _cov(p, b) / (var_p.sqrt() * var_b.sqrt())))
    out.append(_measured("mean_active_return_annualized", "fraction", _mean(active) * Decimal(ppy)))
    for name, positive in (("up_capture", True), ("down_capture", False)):
        idx = [i for i, x in enumerate(b) if (x > _ZERO if positive else x < _ZERO)]
        if not idx:
            out.append(_unavailable(name, "ratio", ReasonV1.NO_UP_PERIODS if positive else ReasonV1.NO_DOWN_PERIODS))
        else:
            out.append(_measured(name, "ratio", _mean([p[i] for i in idx]) / _mean([b[i] for i in idx])))
    return tuple(sorted(out, key=lambda m: m.name))


def compute_benchmark_analytics_v1(
    portfolio: Sequence[tuple[date, Decimal]],
    benchmark: Sequence[tuple[date, Decimal]],
    *,
    periods_per_year: int,
) -> BenchmarkAnalyticsV1:
    """Benchmark-relative metrics for two aligned period-return series."""
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int) or not (
        1 <= periods_per_year <= _MAX_PERIODS_PER_YEAR
    ):
        raise BenchmarkAnalyticsError("periods_per_year_invalid")
    pf = _validated(portfolio, "portfolio")
    bm = _validated(benchmark, "benchmark")
    if [d for d, _ in pf] != [d for d, _ in bm]:
        raise BenchmarkAnalyticsError("series_periods_not_aligned")
    p = [v for _, v in pf]
    b = [v for _, v in bm]
    try:
        with localcontext(_ARITH):
            metrics = _compute(p, b, periods_per_year)
    except ArithmeticError:
        raise BenchmarkAnalyticsError("arithmetic_invalid") from None
    with localcontext(_ARITH):
        input_hash = identity_hash_v1({
            "kind": "benchmark_analytics_input_v1", "periods_per_year": periods_per_year,
            "periods": [d.isoformat() for d, _ in pf],
            "portfolio": [_canonical(v) for v in p], "benchmark": [_canonical(v) for v in b],
        })
    result_hash = identity_hash_v1({
        "kind": "benchmark_analytics_v1", "calculation_version": CALCULATION_VERSION,
        "input_hash": input_hash,
        "metrics": [
            {"name": m.name, "value": None if m.value is None else _canonical(m.value),
             "unit": m.unit, "reason": None if m.reason is None else m.reason.value}
            for m in metrics
        ],
    })
    return BenchmarkAnalyticsV1(
        len(p), pf[0][0], pf[-1][0], periods_per_year, CALCULATION_VERSION, input_hash,
        metrics, result_hash,
    )
