"""Performance Analytics read model v1 -- pure, read-only, no I/O.

Projects one experiment's **persisted** evidence (the hash-verified trade ledger and the engine's
persisted ``vector_result`` period returns, already reconciled by
:mod:`trade_platform.backtest_equity_drawdown_v1`) through the pinned analytics modules and labels
every section with its own evidence state. It owns **no financial formulas**: every number comes from

* ``drawdown_analytics_v1`` (C6) -- episodes, depth, duration, recovery, ulcer index;
* ``rolling_analytics_v1`` (C7) -- rolling return / volatility / Sharpe / Sortino / drawdown;
* ``calendar_analytics_v1`` (C8) -- monthly, quarterly, annual, year-to-date, heatmap.

Evidence rules (fail closed, nothing is invented)
-------------------------------------------------
* The persisted evidence has bar *indices* and the first / last bar time only. Calendar dates are
  therefore **recovered, never assumed**: the caller supplies the event times of the experiment's
  sealed dataset members and :func:`recover_bar_times_v1` accepts them only if they reproduce the
  ledger exactly -- same bar count, same first and last bar time, strictly increasing, and every
  trade's entry bar and last-held bar fall on the recovered time of its own bar index. Otherwise the
  time mapping is UNAVAILABLE with a stable reason and every calendar-dependent section follows.
  Those agreements are necessary, never sufficient: intermediate bars are not persisted, so a substituted
  intermediate timestamp is invisible to them. The binding that excludes substitution is the experiment's
  own sealed dataset identity: the times are read only from the members of the SEALED historical dataset
  whose id *and* content hash equal the experiment's research dataset (``dataset_versions``), and the
  caller supplies ``sealed_identity_reason`` when that equality does not hold.
* Valuation frequency is not persisted either. It is reported ``DAILY`` only when the recovered times
  prove it: every consecutive pair of bars is exactly 24 hours apart (a gap-free calendar-daily grid).
  Observation counts are never used to infer completeness. Anything else leaves rolling and calendar
  analytics UNAVAILABLE (``BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY``): a session calendar is not recorded.
* Rolling analytics need three explicit caller assumptions -- window length, periods per year and the
  per-period risk-free rate. There are no defaults; a missing one is reported, never filled. The echoed
  assumptions carry ``source=OPERATOR_DECLARED`` and ``verification=NOT_A_PROPERTY_OF_THE_SEALED_DATASET``;
  only the valuation frequency is verified (from the recovered times), and it is reported separately.
* Drawdown analytics need no calendar: without recovered dates the series is carried on ordinal
  placeholder dates that are **discarded** from the output (indices only).
* Persisted returns are quantized to 18 decimals (ROUND_HALF_EVEN), the analytics input contract; the
  largest quantization error is reported, and the C6 maximum drawdown is reconciled to the
  equity view's persisted maximum drawdown or the section is UNAVAILABLE.
* A benchmark exists only if the operator persisted an explicit association for this experiment
  (:mod:`trade_platform.experiment_benchmark_association_v1`); there is no selection or population. Without one,
  benchmark-relative metrics are UNAVAILABLE and none is computed, inferred or exposed. With one, the section is
  AVAILABLE only if the benchmark's currency, convention, frequency and bar instants are all verified against the
  experiment's verified time mapping (:func:`align_benchmark_returns_v1`); otherwise it names the failing check.
  The relative statistics come from ``benchmark_analytics_v1``; this module only compounds the two verified
  return series for the equity-versus-benchmark chart and the three total-return figures.

Research evidence at the ledger's tier; never a performance claim and never execution authority.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, InvalidOperation, localcontext
from typing import Any, Final

from .backtest_equity_drawdown_v1 import EquityDrawdownEvidenceV1, PersistedVectorResultV1
from .backtest_trade_ledger_v1 import TradeLedgerV1
from .benchmark_analytics_v1 import (
    CALCULATION_VERSION as BENCHMARK_VERSION,
)
from .benchmark_analytics_v1 import (
    BenchmarkAnalyticsError,
    compute_benchmark_analytics_v1,
)
from .calendar_analytics_v1 import (
    CALCULATION_VERSION as CALENDAR_VERSION,
)
from .calendar_analytics_v1 import (
    BucketV1,
    CalendarAnalyticsError,
    FrequencyV1,
    compute_calendar_analytics_v1,
)
from .drawdown_analytics_v1 import (
    CALCULATION_VERSION as DRAWDOWN_VERSION,
)
from .drawdown_analytics_v1 import (
    DrawdownAnalyticsError,
    compute_drawdown_analytics_v1,
)
from .experiment_benchmark_association_v1 import (
    BenchmarkInputV1,
    align_benchmark_returns_v1,
    compound_series_v1,
)
from .rolling_analytics_v1 import (
    CALCULATION_VERSION as ROLLING_VERSION,
)
from .rolling_analytics_v1 import (
    RollingAnalyticsError,
    ValuationFrequencyV1,
    compute_rolling_analytics_v1,
)
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "performance-analytics-view-v1"
TIME_MAPPING_METHOD_V1: Final = "SEALED_DATASET_MEMBER_EVENT_TIMES_REPRODUCE_THE_LEDGER_EXACTLY"
INPUT_QUANTUM_V1: Final = Decimal("1E-18")
RECONCILIATION_TOLERANCE_V1: Final = Decimal("1E-8")
ALLOWED_PERIODS_PER_YEAR_V1: Final = (252, 260, 365)
MIN_WINDOW_V1: Final = 2
MAX_WINDOW_V1: Final = 1000
_ARITH: Final = Context(prec=60, rounding=ROUND_HALF_EVEN)
_DAY: Final = timedelta(days=1)
_ORDINAL_CARRIER_START: Final = date(2000, 1, 1)

# Rolling parameters are chosen by the reader. They are never a property of the sealed dataset and the echo says so
# machine-readably, so no consumer can mistake a declared annualisation for a verified one.
ASSUMPTION_SOURCE_V1: Final = "OPERATOR_DECLARED"
ASSUMPTION_VERIFICATION_V1: Final = "NOT_A_PROPERTY_OF_THE_SEALED_DATASET"

NO_BENCHMARK_REASON_V1: Final = "NO_PERSISTED_BENCHMARK_EVIDENCE_FOR_THIS_EXPERIMENT"

BENCHMARK_ASSUMPTIONS_V1: Final = (
    ("The benchmark is the operator's explicit, immutable declaration; returns are simple close-to-close returns "
     "of its sealed raw closes and its currency is checked only against the instrument master's quote currency."),
    ("Relative statistics use population estimators, a zero risk-free rate and the declared periods per year; "
     "total returns are compounded from the same 18-decimal returns as the chart."),
)
BENCHMARK_LIMITATIONS_V1: Final = (
    "A benchmark series with any missing, extra, shifted, duplicated or revised bar is refused, never filled or aligned.",
    "Price benchmarks ignore distributions unless the sealed series itself is total-return; its adjustment status is shown.",
)
BENCHMARK_DEFINITIONS_V1: Final = {
    "benchmark_return": "close[t] / close[t-1] - 1 on the sealed benchmark closes, dated by the instant of bar t.",
    "benchmark_total_return": "Compounded benchmark return over all aligned periods.",
    "strategy_total_return": "Compounded strategy return over the same periods.",
    "excess_total_return": "Strategy total return minus benchmark total return (arithmetic difference).",
    "tracking_error": "Population standard deviation of active returns times sqrt(periods per year).",
    "information_ratio": "Mean active return over its population standard deviation, times sqrt(periods per year).",
    "beta": "Population covariance of strategy and benchmark returns over the benchmark's population variance.",
    "correlation": "Pearson correlation of the two aligned return series.",
    "alpha_annualized": "(mean strategy return - beta * mean benchmark return) * periods per year; zero risk-free rate.",
    "mean_active_return_annualized": "Mean of (strategy - benchmark) per period times periods per year.",
    "up_capture": "Mean strategy return over mean benchmark return across periods with a positive benchmark return.",
    "down_capture": "Mean strategy return over mean benchmark return across periods with a negative benchmark return.",
    "equity_chart": "Growth of 1 at the first bar for both series, compounded from the aligned returns.",
}
_CHART_QUANTUM: Final = Decimal("1E-12")
_TOTAL_QUANTUM: Final = Decimal("1E-8")

ASSUMPTIONS_V1: Final = (
    ("Returns are the engine's persisted close-to-close period returns of the simulated strategy; "
    "there is no account currency, position size, margin or fill."),
    "Bars are valued at their close only (BAR_CLOSE); loss inside a bar is not observable.",
    ("Each period return is dated by the UTC calendar date of its bar's recovered event time; whether "
    "that time is the bar open or close is not recorded, so a day boundary can shift by one bar."),
    "Persisted returns are quantized to 18 decimals (ROUND_HALF_EVEN) before analytics.",
    ("Rolling windows, periods per year and the per-period risk-free rate are caller-supplied "
    "assumptions, not evidence; none has a default."),
    "No benchmark is persisted, so no benchmark-relative metric is computed.",
    "Research evidence at the stated tier; not a performance claim and never execution authority.",
)

DEFINITIONS_V1: Final = {
    "max_drawdown": "Deepest fall of equity below its running peak (peak includes the initial equity), "
                    "exact classification, depth rounded to 8 decimals.",
    "episode": "From the last bar at the running peak until equity returns to that peak; open episodes "
               "are still underwater and their duration is a lower bound.",
    "ulcer_index": "Square root of the mean squared drawdown over all periods (population mean).",
    "time_underwater": "Underwater periods divided by all periods.",
    "rolling_total_return": "Compounded return over the trailing window.",
    "rolling_annualized_return": "Annualized return over the window; unavailable below one year of periods.",
    "rolling_annualized_volatility": "Population standard deviation of window returns times sqrt(periods per year).",
    "rolling_sharpe": "Mean of excess returns (return minus the supplied per-period risk-free rate) over their "
                      "population standard deviation, times sqrt(periods per year).",
    "rolling_sortino": "Mean excess return over downside deviation, minimum acceptable return = the supplied "
                       "risk-free rate, averaged over all periods of the window.",
    "rolling_max_drawdown": "Window-local drawdown: the peak is seeded at the window's own start.",
    "calendar_bucket": "Geometrically compounded return of the periods dated inside the calendar bucket.",
    "complete_partial": "COMPLETE: no missing period, calendar span inside the declared coverage and "
                        "every calendar month observed. PARTIAL: the compounded value of what was observed, "
                        "with its reasons. UNAVAILABLE: no value.",
    "year_to_date": "The last observed year truncated at the last observed date; no wall clock is used.",
}

LIMITATIONS_V1: Final = (
    ("Calendar and rolling analytics need recovered bar times and a proven gap-free daily grid; "
    "session calendars are not recorded."),
    "Benchmark-relative metrics are unavailable: no benchmark is persisted.",
    "Risk-free rate, window and periods per year are explicit assumptions of the viewer.",
    "Drawdown is measured at bar closes only.",
)


@dataclass(frozen=True, slots=True)
class BarTimeMappingV1:
    """Recovered bar times, accepted only because they reproduce the ledger exactly."""

    times: tuple[datetime, ...]
    mapping_hash: str
    checked_trade_bars: int


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def recover_bar_times_v1(
    ledger: TradeLedgerV1, observed: Sequence[datetime],
) -> tuple[BarTimeMappingV1 | None, str]:
    """``(mapping, "VERIFIED")`` or ``(None, reason)``; the mapping is never partial or approximated."""
    if not observed:
        return None, "NO_SEALED_DATASET_BAR_TIMES_FOR_THIS_EXPERIMENT"
    if any(not isinstance(item, datetime) or item.tzinfo is None or item.utcoffset() is None for item in observed):
        return None, "SEALED_DATASET_BAR_TIME_NOT_TIMEZONE_AWARE"
    times = tuple(item.astimezone(UTC) for item in observed)
    if any(later <= earlier for earlier, later in itertools.pairwise(times)):
        return None, "SEALED_DATASET_BAR_TIMES_NOT_STRICTLY_INCREASING_OR_DUPLICATED"
    if len(times) != ledger.bar_count:
        return None, "SEALED_DATASET_BAR_COUNT_DIFFERS_FROM_LEDGER"
    if times[0] != ledger.first_bar_at.astimezone(UTC) or times[-1] != ledger.last_bar_at.astimezone(UTC):
        return None, "SEALED_DATASET_FIRST_OR_LAST_BAR_TIME_DIFFERS_FROM_LEDGER"
    checked = 0
    for trade in ledger.trades:
        for index, stamp in ((trade.entry_bar_index, trade.entry_at), (trade.last_held_bar_index, trade.last_held_bar_at)):
            if not 0 <= index < len(times) or times[index] != stamp.astimezone(UTC):
                return None, "LEDGER_TRADE_BAR_TIME_DIFFERS_FROM_SEALED_DATASET_AT_THE_SAME_BAR_INDEX"
            checked += 1
    digest = identity_hash_v1({"bar_times": [_iso(item) for item in times], "ledger_content_hash": ledger.content_hash})
    return BarTimeMappingV1(times, digest, checked), "VERIFIED"


def _grid_is_daily(times: Sequence[datetime]) -> bool:
    return len(times) >= 3 and all(later - earlier == _DAY for earlier, later in itertools.pairwise(times))


def _quantize(returns: Sequence[Decimal]) -> tuple[list[Decimal], Decimal]:
    out: list[Decimal] = []
    worst = Decimal(0)
    with localcontext(_ARITH):
        for value in returns:
            rounded = value.quantize(INPUT_QUANTUM_V1, rounding=ROUND_HALF_EVEN)
            worst = max(worst, abs(value - rounded))
            out.append(rounded)
    return out, worst


def _assumptions(with_benchmark: bool) -> list[str]:
    if not with_benchmark:
        return list(ASSUMPTIONS_V1)
    return [item for item in ASSUMPTIONS_V1 if not item.startswith("No benchmark")] + list(BENCHMARK_ASSUMPTIONS_V1)


def _limitations(with_benchmark: bool) -> list[str]:
    if not with_benchmark:
        return list(LIMITATIONS_V1)
    return [item for item in LIMITATIONS_V1 if not item.startswith("Benchmark-relative")] + list(BENCHMARK_LIMITATIONS_V1)


def _definitions(with_benchmark: bool) -> dict[str, str]:
    return {**DEFINITIONS_V1, **BENCHMARK_DEFINITIONS_V1} if with_benchmark else dict(DEFINITIONS_V1)


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    return {"state": "UNAVAILABLE", "reason": reason, **extra}


def _drawdown_section(
    returns: Sequence[Decimal], dates: Sequence[date], real_dates: bool, persisted_max_drawdown: Decimal,
) -> dict[str, Any]:
    try:
        result = compute_drawdown_analytics_v1(list(zip(dates, returns, strict=True)))
    except DrawdownAnalyticsError as error:
        return _unavailable(f"DRAWDOWN_ANALYTICS_REFUSED:{error}")
    difference = abs(result.max_drawdown - persisted_max_drawdown)
    if difference > RECONCILIATION_TOLERANCE_V1:
        return _unavailable("DRAWDOWN_ANALYTICS_DOES_NOT_RECONCILE_TO_THE_EQUITY_VIEW",
                            max_drawdown_difference=_text(difference))

    def day(value: date | None) -> str | None:
        return value.isoformat() if real_dates and value is not None else None

    return {
        "state": "AVAILABLE", "calculation_version": DRAWDOWN_VERSION, "input_hash": result.input_hash,
        "result_hash": result.result_hash, "dates": "RECOVERED_UTC_DATES" if real_dates else "BAR_INDEX_ONLY",
        "summary": {
            "max_drawdown": _text(result.max_drawdown), "longest_underwater_periods": result.longest_underwater_periods,
            "current_drawdown": _text(result.current_drawdown),
            "current_underwater_periods": result.current_underwater_periods,
            "ulcer_index": _text(result.ulcer_index), "time_underwater_fraction": _text(result.time_underwater_fraction),
            "final_equity": _text(result.final_equity), "episode_count": len(result.episodes),
        },
        "reconciliation": {
            "persisted_max_drawdown": _text(persisted_max_drawdown), "difference": _text(difference),
            "tolerance": _text(RECONCILIATION_TOLERANCE_V1), "reconciled": True,
        },
        "episodes": [
            {
                "peak_index": item.peak_index, "trough_index": item.trough_index, "recovery_index": item.recovery_index,
                "peak_date": day(item.peak_date), "trough_date": day(item.trough_date),
                "recovery_date": day(item.recovery_date), "depth": _text(item.depth),
                "periods_peak_to_trough": item.periods_peak_to_trough,
                "periods_trough_to_recovery": item.periods_trough_to_recovery,
                "periods_underwater": item.periods_underwater, "recovered": item.recovered,
            }
            for item in result.episodes
        ],
    }


def parse_assumptions_v1(
    window_length: int | None, periods_per_year: int | None, risk_free_per_period: str | None,
) -> tuple[dict[str, Any], list[str]]:
    """Echo of the caller's assumptions and the names of those not supplied. Malformed values raise ValueError."""
    missing: list[str] = []
    echo: dict[str, Any] = {"window_length": window_length, "periods_per_year": periods_per_year,
                            "risk_free_per_period": None, "source": ASSUMPTION_SOURCE_V1,
                            "verification": ASSUMPTION_VERIFICATION_V1}
    if window_length is None:
        missing.append("window_length")
    elif type(window_length) is not int or not MIN_WINDOW_V1 <= window_length <= MAX_WINDOW_V1:
        raise ValueError("window_length_out_of_range")
    if periods_per_year is None:
        missing.append("periods_per_year")
    elif periods_per_year not in ALLOWED_PERIODS_PER_YEAR_V1:
        raise ValueError("periods_per_year_unsupported")
    if risk_free_per_period is None:
        missing.append("risk_free_per_period")
    else:
        try:
            rate = Decimal(risk_free_per_period)
        except InvalidOperation as error:
            raise ValueError("risk_free_per_period_not_a_decimal") from error
        exponent = rate.as_tuple().exponent
        if (not rate.is_finite() or not Decimal(0) <= rate < Decimal(1) or not isinstance(exponent, int)
                or exponent < -18 or len(rate.as_tuple().digits) > 30):
            raise ValueError("risk_free_per_period_out_of_range")
        echo["risk_free_per_period"] = format(rate, "f")
    return echo, missing


def _rolling_section(
    returns: Sequence[Decimal], dates: Sequence[date], assumptions: dict[str, Any], missing: list[str],
) -> dict[str, Any]:
    if missing:
        return _unavailable("ASSUMPTIONS_NOT_SUPPLIED:" + ",".join(missing), assumptions=assumptions)
    try:
        result = compute_rolling_analytics_v1(
            list(zip(dates, returns, strict=True)), window_length=assumptions["window_length"],
            valuation_frequency=ValuationFrequencyV1.DAILY, periods_per_year=assumptions["periods_per_year"],
            risk_free_per_period=Decimal(assumptions["risk_free_per_period"]),
        )
    except RollingAnalyticsError as error:
        return _unavailable(f"ROLLING_ANALYTICS_REFUSED:{error}", assumptions=assumptions)
    windows = []
    for window in result.windows:
        windows.append({
            "end_index": window.end_index, "end_bar_index": window.end_index + 1, "start_date": window.start_date.isoformat(),
            "end_date": window.end_date.isoformat(), "complete": window.complete,
            "metrics": {metric.name: _text(metric.value) for metric in window.metrics},
            "reasons": {metric.name: metric.reason for metric in window.metrics if metric.reason is not None},
        })
    units = {metric.name: metric.unit for window in result.windows[:1] for metric in window.metrics}
    return {
        "state": "AVAILABLE" if result.complete_windows else "UNAVAILABLE",
        "reason": None if result.complete_windows else "NO_WINDOW_HAS_ENOUGH_COMPLETE_PERIODS",
        "calculation_version": ROLLING_VERSION, "input_hash": result.input_hash, "result_hash": result.result_hash,
        "assumptions": assumptions, "valuation_frequency": result.valuation_frequency,
        "observations": result.observations, "complete_windows": result.complete_windows,
        "units": units, "windows": windows,
    }


def _bucket(bucket: BucketV1 | None) -> dict[str, Any] | None:
    if bucket is None:
        return None
    return {
        "kind": bucket.kind, "label": bucket.label, "start": bucket.start.isoformat(), "end": bucket.end.isoformat(),
        "observed_periods": bucket.observed_periods, "missing_periods": bucket.missing_periods,
        "expected_periods": bucket.expected_periods, "status": bucket.status.value,
        "reasons": [item.value for item in bucket.reasons], "value": _text(bucket.value),
    }


def _calendar_section(returns: Sequence[Decimal], dates: Sequence[date]) -> dict[str, Any]:
    try:
        result = compute_calendar_analytics_v1(
            list(zip(dates, returns, strict=True)), valuation_frequency=FrequencyV1.DAILY,
            coverage_start=dates[0], coverage_end=dates[-1], as_of=dates[-1],
        )
    except CalendarAnalyticsError as error:
        return _unavailable(f"CALENDAR_ANALYTICS_REFUSED:{error}")
    return {
        "state": "AVAILABLE", "calculation_version": CALENDAR_VERSION, "input_hash": result.input_hash,
        "result_hash": result.result_hash, "frequency": result.frequency, "observations": result.observations,
        "coverage_start": result.coverage_start.isoformat(), "coverage_end": result.coverage_end.isoformat(),
        "as_of": result.as_of.isoformat(),
        "monthly": [_bucket(item) for item in result.monthly], "quarterly": [_bucket(item) for item in result.quarterly],
        "annual": [_bucket(item) for item in result.annual], "year_to_date": _bucket(result.year_to_date),
        "heatmap": [{"year": row.year, "cells": [_bucket(cell) for cell in row.cells]} for row in result.heatmap],
    }


def _association_echo(benchmark: BenchmarkInputV1) -> dict[str, Any]:
    item = benchmark.association
    return {
        "association_id": str(item.association_id), "content_hash": item.content_hash,
        "benchmark_dataset_version_id": str(item.benchmark_dataset_version_id),
        "benchmark_instrument_id": item.benchmark_instrument_id, "benchmark_label": item.benchmark_label,
        "currency": item.currency, "return_convention": item.return_convention,
        "valuation_frequency": item.valuation_frequency, "alignment": item.alignment,
        "source": "OPERATOR_DECLARED_ASSOCIATION",
    }


def _benchmark_section(
    benchmark: BenchmarkInputV1 | None, mapping: BarTimeMappingV1 | None, frequency: str | None,
    dates: Sequence[date] | None, returns: Sequence[Decimal], assumptions: dict[str, Any], unmapped_reason: str,
) -> dict[str, Any]:
    if benchmark is None:
        return _unavailable(NO_BENCHMARK_REASON_V1, exposed_metrics=[])
    echo = _association_echo(benchmark)
    if mapping is None or frequency != "DAILY" or dates is None:
        why = unmapped_reason if mapping is None else "BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY"
        return _unavailable(f"BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:{why}", association=echo, exposed_metrics=[])
    aligned, reason = align_benchmark_returns_v1(benchmark, mapping.times, dates)
    if aligned is None:
        return _unavailable(reason, association=echo, exposed_metrics=[])
    pairs = list(zip(dates, aligned.returns, strict=True))
    strategy_curve = compound_series_v1(returns)
    benchmark_curve = compound_series_v1(aligned.returns)
    with localcontext(_ARITH):
        totals = {
            "strategy_total_return": strategy_curve[-1] - 1, "benchmark_total_return": benchmark_curve[-1] - 1,
            "excess_total_return": strategy_curve[-1] - benchmark_curve[-1],
        }
    metrics: dict[str, Any] = {
        name: {"value": _text(value.quantize(_TOTAL_QUANTUM, rounding=ROUND_HALF_EVEN) + 0), "unit": "fraction", "reason": None}
        for name, value in totals.items()
    }
    relative: dict[str, Any]
    periods_per_year = assumptions["periods_per_year"]
    if periods_per_year is None:
        relative = _unavailable("ASSUMPTIONS_NOT_SUPPLIED:periods_per_year")
    else:
        try:
            result = compute_benchmark_analytics_v1(list(zip(dates, returns, strict=True)), pairs,
                                                    periods_per_year=periods_per_year)
        except BenchmarkAnalyticsError as error:
            relative = _unavailable(f"BENCHMARK_ANALYTICS_REFUSED:{error}")
        else:
            for metric in result.metrics:
                metrics[metric.name] = {"value": _text(metric.value), "unit": metric.unit,
                                        "reason": None if metric.reason is None else metric.reason.value}
            relative = {"state": "AVAILABLE", "calculation_version": BENCHMARK_VERSION, "input_hash": result.input_hash,
                        "result_hash": result.result_hash, "periods_per_year": periods_per_year,
                        "assumption_source": ASSUMPTION_SOURCE_V1,
                        "assumption_verification": ASSUMPTION_VERIFICATION_V1}
    chart = [
        {"bar_index": index, "time": _iso(mapping.times[index]),
         "strategy": _text(strategy_curve[index].quantize(_CHART_QUANTUM, rounding=ROUND_HALF_EVEN) + 0),
         "benchmark": _text(benchmark_curve[index].quantize(_CHART_QUANTUM, rounding=ROUND_HALF_EVEN) + 0)}
        for index in range(len(strategy_curve))
    ]
    return {
        "state": "AVAILABLE", "reason": None, "association": echo,
        "verification": {
            "currency": benchmark.association.currency, "currency_source": "INSTRUMENT_MASTER_QUOTE_CURRENCY",
            "return_convention": benchmark.association.return_convention, "frequency": "DAILY",
            "alignment": "EXACT_TIMESTAMP_MATCH_NO_FILL", "aligned_observations": aligned.observations,
            "aligned_periods": len(aligned.returns), "adjustment_status": aligned.adjustment_status,
            "time_mapping_hash": mapping.mapping_hash, "benchmark_closes_hash": aligned.closes_hash,
            "first_return_date": dates[0].isoformat(), "last_return_date": dates[-1].isoformat(),
        },
        "relative": relative, "exposed_metrics": sorted(metrics), "metrics": dict(sorted(metrics.items())),
        "chart": {"basis": "GROWTH_OF_1_AT_FIRST_BAR", "quantum": _text(_CHART_QUANTUM), "points": chart},
    }


def build_performance_view_v1(
    *, evidence: EquityDrawdownEvidenceV1, ledger: TradeLedgerV1, vector: PersistedVectorResultV1,
    observed_bar_times: Sequence[datetime], window_length: int | None, periods_per_year: int | None,
    risk_free_per_period: str | None, sealed_identity_reason: str | None = None,
    benchmark_input: BenchmarkInputV1 | None = None,
) -> dict[str, Any]:
    """The read model of one reconciled experiment; every section carries its own state and reason.

    ``sealed_identity_reason`` is set by the caller when the observed times could not be tied to the experiment's own
    dataset identity; the time mapping is then refused whatever the times look like. ``benchmark_input`` is the
    persisted association and its sealed facts, or ``None`` when the operator declared no benchmark.
    """
    assumptions, missing = parse_assumptions_v1(window_length, periods_per_year, risk_free_per_period)
    returns, worst = _quantize(vector.period_returns)
    if sealed_identity_reason is not None:
        mapping, mapping_reason = None, sealed_identity_reason
    else:
        mapping, mapping_reason = recover_bar_times_v1(ledger, observed_bar_times)

    frequency: str | None = None
    frequency_reason = "BAR_TIMES_NOT_RECOVERED"
    dates: list[date] | None = None
    if mapping is not None:
        day_series = [item.date() for item in mapping.times[1:]]
        if all(later > earlier for earlier, later in itertools.pairwise(day_series)):
            dates = day_series
        if _grid_is_daily(mapping.times):
            frequency, frequency_reason = "DAILY", "EVERY_CONSECUTIVE_BAR_PAIR_IS_EXACTLY_24_HOURS_APART"
        else:
            frequency_reason = "BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY"
    real_dates = dates is not None
    carrier = dates if dates is not None else [
        _ORDINAL_CARRIER_START + timedelta(days=index) for index in range(len(returns))]

    time_mapping: dict[str, Any] = {
        "state": "VERIFIED" if mapping is not None else "UNAVAILABLE",
        "reason": None if mapping is not None else mapping_reason, "method": TIME_MAPPING_METHOD_V1,
        "mapping_hash": None if mapping is None else mapping.mapping_hash,
        "checked_trade_bars": None if mapping is None else mapping.checked_trade_bars,
        "valuation_frequency": frequency, "frequency_reason": frequency_reason,
        "first_bar_time": None if mapping is None else _iso(mapping.times[0]),
        "last_bar_time": None if mapping is None else _iso(mapping.times[-1]),
    }
    drawdown = _drawdown_section(returns, carrier, real_dates, evidence.summary.max_drawdown)
    if frequency == "DAILY" and dates is not None:
        rolling = _rolling_section(returns, dates, assumptions, missing)
        calendar = _calendar_section(returns, dates)
    else:
        why = mapping_reason if mapping is None else frequency_reason
        rolling = _unavailable(f"TIME_MAPPING_UNAVAILABLE:{why}" if mapping is None else why, assumptions=assumptions)
        calendar = _unavailable(f"TIME_MAPPING_UNAVAILABLE:{why}" if mapping is None else why)
    benchmark = _benchmark_section(benchmark_input, mapping, frequency, dates, returns, assumptions, mapping_reason)
    sections = {"drawdown": drawdown["state"], "rolling": rolling["state"], "calendar": calendar["state"]}
    if benchmark_input is not None:
        sections["benchmark"] = benchmark["state"]
    with_benchmark = benchmark_input is not None
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION_V1,
        "state": "AVAILABLE" if any(state == "AVAILABLE" for state in sections.values()) else "UNAVAILABLE",
        "reason": None if any(state == "AVAILABLE" for state in sections.values()) else "NO_ANALYTICS_SECTION_AVAILABLE",
        "evidence": {
            "ledger_id": str(ledger.ledger_id), "ledger_content_hash": ledger.content_hash,
            "equity_evidence_id": str(evidence.evidence_id), "equity_content_hash": evidence.content_hash,
            "evidence_tier": evidence.evidence_tier, "claim_ceiling": evidence.claim_ceiling,
            "instrument_id": evidence.instrument_id, "bar_count": evidence.bar_count,
            "period_count": len(returns), "valuation_frequency_of_equity_view": "BAR_CLOSE",
            "input_quantum": _text(INPUT_QUANTUM_V1), "max_input_quantization_error": _text(worst),
        },
        "time_mapping": time_mapping, "sections": sections, "drawdown": drawdown, "rolling": rolling,
        "calendar": calendar, "benchmark": benchmark,
        "assumptions": _assumptions(with_benchmark), "definitions": _definitions(with_benchmark),
        "limitations": _limitations(with_benchmark),
    }
    payload["content_hash"] = identity_hash_v1(payload)
    return payload


def performance_unavailable_view_v1(reason: str) -> dict[str, Any]:
    """Explicit UNAVAILABLE projection (no ledger, refused evidence): never a guess."""
    return {
        "schema_version": SCHEMA_VERSION_V1, "state": "UNAVAILABLE", "reason": reason, "evidence": {},
        "time_mapping": _unavailable("EQUITY_EVIDENCE_UNAVAILABLE"), "sections": {},
        "drawdown": _unavailable(reason), "rolling": _unavailable(reason), "calendar": _unavailable(reason),
        "benchmark": _unavailable(NO_BENCHMARK_REASON_V1, exposed_metrics=[]),
        "assumptions": list(ASSUMPTIONS_V1), "definitions": dict(DEFINITIONS_V1), "limitations": list(LIMITATIONS_V1),
        "content_hash": None,
    }
