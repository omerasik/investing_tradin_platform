"""Performance-analytics read projection v1 -- derived on read, never stored, never executable.

Composes the pinned Phase C calculation modules over the persisted evidence of ONE backtest:

* ``drawdown_analytics_v1``  -- depth / duration / recovery episodes;
* ``rolling_analytics_v1``   -- trailing-window return, volatility, Sharpe, Sortino, drawdown (and, with an
  aligned benchmark, benchmark-relative metrics);
* ``calendar_analytics_v1``  -- monthly / quarterly / annual / year-to-date returns and the monthly heatmap;
* ``benchmark_analytics_v1`` -- full-period benchmark-relative metrics.

This module owns **no metric formula**. It only (a) proves the inputs, (b) passes them to the pinned
modules, (c) labels every section ``COMPLETE`` / ``PARTIAL`` / ``UNAVAILABLE`` (or ``NOT_CONFIGURED``) and
(d) states every assumption. The input series is the engine's persisted per-bar net return series, taken
only after :func:`~trade_platform.backtest_equity_drawdown_v1.build_equity_drawdown_v1` has proved it is the
series the hash-verified trade ledger reconciled against.

What is never invented (a section whose input is missing is ``UNAVAILABLE`` with a stable reason; the other
sections are unaffected):

``bar timestamps``
    The persisted evidence records bar *indices* plus the first and last bar time and the timestamps of
    trade-boundary bars. It does not record every bar's time. Dates are therefore used only through
    :func:`bind_bar_calendar_v1`. Agreement with the persisted count, first / last time and trade-boundary
    timestamps is necessary but never sufficient (many different timelines share them), so a timeline is
    accepted only when, in addition, its canonical hash equals a ``sealed_timeline_hash`` obtained
    independently from the experiment's sealed evidence (never derived from the candidate). No such hash is
    persisted today, so the dashboard passes none and the calendar section is ``UNAVAILABLE``; drawdown and rolling analytics are then expressed on the bar-index axis.
``valuation frequency, annualisation, risk-free rate, window length``
    Supplied by the operator as explicit query parameters and echoed back as ``assumptions``; nothing is
    defaulted. Without a verified bar calendar only ``DAILY`` is accepted (the bar-index axis stands in for a
    consecutive daily grid) and the declaration is checked against the one necessary condition the evidence
    can prove: ``DAILY`` bars occupy distinct calendar days, so the recorded first-to-last span must cover at
    least ``bar_count - 1`` days. The declaration is otherwise ``UNVERIFIED`` and the response says so.
``benchmark``
    No benchmark series is persisted with an experiment, so benchmark-relative analytics are ``UNAVAILABLE``
    unless a caller supplies an aligned series *and* a verified bar calendar.

Input quantisation (stated in the response as ``input_quantization``): the engine's period returns carry up to
28 digits, the Phase C modules admit at most 18 decimals. Each return is rounded half-even to 18 decimals
before it is handed over; the largest rounding difference is reported. The drawdown section is reconciled
against the equity/drawdown evidence and refused if they disagree by more than the output quantum.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from itertools import pairwise
from typing import Any, Final

from .backtest_equity_drawdown_v1 import EquityDrawdownEvidenceV1, PersistedVectorResultV1
from .backtest_trade_ledger_v1 import TradeLedgerV1, canonical_decimal_text
from .benchmark_analytics_v1 import (
    BenchmarkAnalyticsError,
    compute_benchmark_analytics_v1,
)
from .calendar_analytics_v1 import (
    CalendarAnalyticsError,
    compute_calendar_analytics_v1,
)
from .calendar_analytics_v1 import FrequencyV1 as CalendarFrequencyV1
from .drawdown_analytics_v1 import DrawdownAnalyticsError, compute_drawdown_analytics_v1
from .rolling_analytics_v1 import (
    RollingAnalyticsError,
    ValuationFrequencyV1,
    compute_rolling_analytics_v1,
)

SCHEMA_VERSION_V1: Final = "performance-analytics-view-v1"
INPUT_DECIMALS_V1: Final = 18
_INPUT_QUANTUM: Final = Decimal(1).scaleb(-INPUT_DECIMALS_V1)
_OUTPUT_QUANTUM: Final = Decimal("1E-8")
_ORDINAL_BASE: Final = 1  # bar index i (1-based period) maps to date.fromordinal(i) on the positional axis

AXIS_BAR_INDEX: Final = "BAR_INDEX"
AXIS_CALENDAR: Final = "CALENDAR_DATE"

LIMITATIONS_V1: Final = (
    "Close-to-close, bar-frequency analytics of one simulated strategy; intraperiod behaviour is not observable.",
    "Returns are net of the experiment's recorded cost model; there is no account currency, position size or fill.",
    "Population (ddof = 0) estimators; the annualised figures use the operator-declared periods per year.",
    "Research evidence at the stated tier; not a performance guarantee and never execution authority.",
)

DEFINITIONS_V1: Final = (
    {"name": "total_return", "unit": "fraction", "formula": "prod(1 + r_t) - 1 over the window's periods"},
    {"name": "annualized_return", "unit": "fraction",
     "formula": "(1 + total_return)^(periods_per_year / n) - 1; unavailable below one year of periods"},
    {"name": "annualized_volatility", "unit": "fraction",
     "formula": "std(r_t, ddof=0) * sqrt(periods_per_year)"},
    {"name": "sharpe", "unit": "ratio",
     "formula": "mean(r_t - rf) / std(r_t - rf, ddof=0) * sqrt(periods_per_year); rf is the declared per-period rate"},
    {"name": "sortino", "unit": "ratio",
     "formula": "mean(r_t - rf) / downside_deviation * sqrt(periods_per_year); minimum acceptable return = rf, "
                "downside deviation averaged over every period of the window"},
    {"name": "max_drawdown", "unit": "fraction",
     "formula": "min over t of E_t / max(E_0..E_t) - 1 with E_0 = 1 at the window's own start (window-local)"},
    {"name": "tracking_error", "unit": "fraction",
     "formula": "std(r_p - r_b, ddof=0) * sqrt(periods_per_year)"},
    {"name": "information_ratio", "unit": "ratio",
     "formula": "mean(r_p - r_b) / std(r_p - r_b, ddof=0) * sqrt(periods_per_year)"},
    {"name": "beta", "unit": "ratio", "formula": "cov(r_p, r_b) / var(r_b), population"},
    {"name": "correlation", "unit": "ratio", "formula": "cov(r_p, r_b) / (std(r_p) * std(r_b)), population"},
    {"name": "alpha_annualized", "unit": "fraction",
     "formula": "(mean(r_p) - beta * mean(r_b)) * periods_per_year; rf = 0, arithmetic annualisation"},
    {"name": "mean_active_return_annualized", "unit": "fraction",
     "formula": "mean(r_p - r_b) * periods_per_year; arithmetic"},
    {"name": "up_capture", "unit": "ratio",
     "formula": "mean(r_p | r_b > 0) / mean(r_b | r_b > 0); arithmetic means"},
    {"name": "down_capture", "unit": "ratio",
     "formula": "mean(r_p | r_b < 0) / mean(r_b | r_b < 0); arithmetic means"},
    {"name": "drawdown_depth", "unit": "fraction",
     "formula": "E_trough / E_peak - 1 for one episode (<= 0); the peak includes E_0 = 1"},
    {"name": "episode_peak", "unit": "bar index",
     "formula": "the LAST bar that attains the running peak before the episode (an exact tie counts); the Trade "
                "Explorer's equity summary reports the FIRST such bar, at the same equity level"},
    {"name": "periods_underwater", "unit": "periods",
     "formula": "recovery_index - peak_index (open episode: periods observed so far, a lower bound)"},
    {"name": "ulcer_index", "unit": "fraction", "formula": "sqrt(mean(drawdown_t^2)) over all periods"},
    {"name": "time_underwater_fraction", "unit": "fraction", "formula": "underwater periods / all periods"},
    {"name": "calendar_bucket_return", "unit": "fraction",
     "formula": "prod(1 + r_t) - 1 over periods dated inside the month / quarter / year; year-to-date is truncated "
                "at the as-of date"},
)


class PerformanceViewError(ValueError):
    """The request is malformed; the message is a stable code."""


@dataclass(frozen=True, slots=True)
class RollingAssumptionsV1:
    """The operator's explicit rolling-window assumptions; there is no default for any field."""

    window_length: int
    valuation_frequency: ValuationFrequencyV1
    periods_per_year: int
    risk_free_per_period: Decimal

    def payload(self) -> dict[str, Any]:
        return {
            "window_length": self.window_length, "valuation_frequency": self.valuation_frequency.value,
            "periods_per_year": self.periods_per_year,
            "risk_free_per_period": canonical_decimal_text(self.risk_free_per_period),
            "source": "OPERATOR_DECLARED", "verification": "UNVERIFIED_AGAINST_DATASET",
        }


@dataclass(frozen=True, slots=True)
class VerifiedBarCalendarV1:
    """One UTC date per bar, produced only by :func:`bind_bar_calendar_v1` (the proof field is not forgeable
    by callers: the view builder refuses an instance that lacks the module-private proof)."""

    dates: tuple[date, ...]
    checked_points: int
    timeline_hash: str = ""
    _proof: object = field(default=None, repr=False, compare=False)


_BINDING_PROOF: Final = object()


def _unavailable(reason: str, **extra: Any) -> dict[str, Any]:
    return {"state": "UNAVAILABLE", "reason": reason, **extra}


def bar_timeline_hash_v1(ledger: TradeLedgerV1, bar_times: Sequence[datetime]) -> str:
    """Canonical SHA-256 of the full per-bar UTC timeline of one sealed dataset version."""
    body = {"schema": "bar_timeline_v1", "dataset_version": ledger.dataset_version,
            "bars": [b.astimezone(UTC).isoformat() for b in bar_times]}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _check_timeline_necessary_conditions(ledger: TradeLedgerV1, bar_times: Sequence[datetime]) -> int:
    """Necessary (never sufficient) agreement with the persisted ledger; returns the points checked."""
    if len(bar_times) != ledger.bar_count:
        raise PerformanceViewError("bar_calendar_count_differs_from_ledger")
    if any(b.tzinfo is None or b.utcoffset() is None for b in bar_times):
        raise PerformanceViewError("bar_calendar_timestamp_must_be_timezone_aware")
    if any(later <= earlier for earlier, later in pairwise(bar_times)):
        raise PerformanceViewError("bar_calendar_must_strictly_increase")
    if bar_times[0] != ledger.first_bar_at or bar_times[-1] != ledger.last_bar_at:
        raise PerformanceViewError("bar_calendar_endpoints_differ_from_ledger")
    checked = 2
    for trade in ledger.trades:
        pairs = [(trade.entry_bar_index, trade.entry_at), (trade.last_held_bar_index, trade.last_held_bar_at)]
        if trade.exit_at is not None:
            pairs.append((trade.last_held_bar_index, trade.exit_at))
        for index, stamp in pairs:
            if not 0 <= index < len(bar_times) or bar_times[index] != stamp:
                raise PerformanceViewError("bar_calendar_differs_from_trade_timestamps")
            checked += 1
    return checked


def bind_bar_calendar_v1(
    ledger: TradeLedgerV1, bar_times: Sequence[datetime], sealed_timeline_hash: str | None,
) -> VerifiedBarCalendarV1:
    """Accept a per-bar timeline only when it is bound to independently sealed evidence.

    ``sealed_timeline_hash`` must come from the experiment's sealed evidence, not from ``bar_times``.
    Matching count, endpoints and trade boundaries alone cannot establish per-bar identity and are refused
    without that binding.
    """
    if not sealed_timeline_hash:
        raise PerformanceViewError("bar_calendar_requires_sealed_timeline_hash")
    checked = _check_timeline_necessary_conditions(ledger, bar_times)
    actual = bar_timeline_hash_v1(ledger, bar_times)
    if actual != sealed_timeline_hash:
        raise PerformanceViewError("bar_calendar_differs_from_sealed_timeline_hash")
    days = tuple(b.astimezone(UTC).date() for b in bar_times)
    if any(later <= earlier for earlier, later in pairwise(days)):
        raise PerformanceViewError("bar_calendar_has_several_bars_per_date")
    return VerifiedBarCalendarV1(dates=days, checked_points=checked, timeline_hash=actual, _proof=_BINDING_PROOF)


def _quantize_returns(returns: Sequence[Decimal]) -> tuple[tuple[Decimal, ...], Decimal]:
    out: list[Decimal] = []
    worst = Decimal(0)
    for value in returns:
        rounded = value.quantize(_INPUT_QUANTUM, rounding=ROUND_HALF_EVEN)
        worst = max(worst, abs(rounded - value))
        out.append(Decimal(0) if rounded.is_zero() else rounded)
    return tuple(out), worst


def _text(value: Decimal | None) -> str | None:
    return None if value is None else canonical_decimal_text(value)


def _drawdown_section(
    returns: tuple[Decimal, ...], dates: Sequence[date], calendar: bool, summary_max: Decimal,
) -> dict[str, Any]:
    try:
        result = compute_drawdown_analytics_v1(list(zip(dates, returns, strict=True)))
    except DrawdownAnalyticsError as error:
        return _unavailable(f"DRAWDOWN_ANALYTICS_REFUSED:{error}")
    if abs(result.max_drawdown - summary_max.quantize(_OUTPUT_QUANTUM, rounding=ROUND_HALF_EVEN)) > _OUTPUT_QUANTUM:
        return _unavailable("DRAWDOWN_DOES_NOT_RECONCILE_WITH_EQUITY_EVIDENCE")
    episodes = []
    for e in result.episodes:
        row: dict[str, Any] = {
            "peak_bar_index": e.peak_index, "trough_bar_index": e.trough_index,
            "recovery_bar_index": e.recovery_index, "depth": _text(e.depth),
            "bars_peak_to_trough": e.periods_peak_to_trough,
            "bars_trough_to_recovery": e.periods_trough_to_recovery,
            "bars_underwater": e.periods_underwater, "recovered": e.recovered,
        }
        if calendar:
            row.update(peak_date=None if e.peak_date is None else e.peak_date.isoformat(),
                       trough_date=e.trough_date.isoformat(),
                       recovery_date=None if e.recovery_date is None else e.recovery_date.isoformat())
        episodes.append(row)
    return {
        "state": "COMPLETE", "axis": AXIS_CALENDAR if calendar else AXIS_BAR_INDEX,
        "calculation_version": result.calculation_version, "input_hash": result.input_hash,
        "result_hash": result.result_hash, "observations": result.observations,
        "max_drawdown": _text(result.max_drawdown), "longest_underwater_bars": result.longest_underwater_periods,
        "current_drawdown": _text(result.current_drawdown),
        "current_underwater_bars": result.current_underwater_periods,
        "ulcer_index": _text(result.ulcer_index), "time_underwater_fraction": _text(result.time_underwater_fraction),
        "final_equity": _text(result.final_equity), "episode_count": len(episodes), "episodes": episodes,
        "reconciled_with": "backtest-equity-drawdown-v1.summary.max_drawdown",
    }


def _parse_rolling(raw: dict[str, Any]) -> tuple[RollingAssumptionsV1 | None, dict[str, Any] | None]:
    """(assumptions, section) -- exactly one is not None."""
    required = ("window_length", "valuation_frequency", "periods_per_year", "risk_free_per_period")
    given = [k for k in required if raw.get(k) is not None]
    if not given:
        return None, {"state": "NOT_CONFIGURED", "reason": "ROLLING_ASSUMPTIONS_NOT_SUPPLIED",
                      "required_assumptions": list(required)}
    missing = [k for k in required if raw.get(k) is None]
    if missing:
        return None, _unavailable("ROLLING_ASSUMPTIONS_INCOMPLETE", missing_assumptions=missing)
    try:
        frequency = ValuationFrequencyV1(str(raw["valuation_frequency"]))
        risk_free = Decimal(str(raw["risk_free_per_period"]))
        if not risk_free.is_finite():
            raise InvalidOperation
        length, ppy = raw["window_length"], raw["periods_per_year"]
        if type(length) is not int or type(ppy) is not int:
            raise ValueError
    except (ValueError, InvalidOperation):
        return None, _unavailable("ROLLING_ASSUMPTIONS_REJECTED:assumption_not_parseable")
    return RollingAssumptionsV1(length, frequency, ppy, risk_free), None


def _rolling_section(
    returns: tuple[Decimal, ...], dates: Sequence[date], calendar: bool, assumptions: RollingAssumptionsV1,
    benchmark: Sequence[Decimal | None] | None, ledger: TradeLedgerV1,
) -> dict[str, Any]:
    if not calendar:
        if assumptions.valuation_frequency is not ValuationFrequencyV1.DAILY:
            return _unavailable("FREQUENCY_NEEDS_A_VERIFIED_BAR_CALENDAR", assumptions=assumptions.payload())
        span_days = (ledger.last_bar_at.date() - ledger.first_bar_at.date()).days
        if span_days < ledger.bar_count - 1:
            return _unavailable("DECLARED_DAILY_CONTRADICTED_BY_RECORDED_BAR_SPAN", assumptions=assumptions.payload(),
                                recorded_span_days=span_days, bars=ledger.bar_count)
    series = list(zip(dates, returns, strict=True))
    bench = None if benchmark is None else list(zip(dates, benchmark, strict=True))
    try:
        result = compute_rolling_analytics_v1(
            series, window_length=assumptions.window_length, valuation_frequency=assumptions.valuation_frequency,
            periods_per_year=assumptions.periods_per_year, risk_free_per_period=assumptions.risk_free_per_period,
            benchmark=bench)
    except RollingAnalyticsError as error:
        return _unavailable(f"ROLLING_ANALYTICS_REFUSED:{error}", assumptions=assumptions.payload())
    windows: list[dict[str, Any]] = []
    for w in result.windows:
        windows.append({
            "start_bar_index": w.end_index - result.window_length + 2, "end_bar_index": w.end_index + 1,
            **({"start_date": w.start_date.isoformat(), "end_date": w.end_date.isoformat()} if calendar else {}),
            "complete": w.complete,
            "metrics": {m.name: {"value": _text(m.value), "reason": m.reason} for m in w.metrics},
        })
    names = sorted(windows[0]["metrics"]) if windows else []
    return {
        "state": "COMPLETE" if result.complete_windows == len(windows) else "PARTIAL",
        "axis": AXIS_CALENDAR if calendar else AXIS_BAR_INDEX, "assumptions": assumptions.payload(),
        "calculation_version": result.calculation_version, "input_hash": result.input_hash,
        "result_hash": result.result_hash, "observations": result.observations, "window_length": result.window_length,
        "has_benchmark": result.has_benchmark, "complete_windows": result.complete_windows,
        "window_count": len(windows), "metric_names": names, "windows": windows,
    }


def _bucket(b: Any) -> dict[str, Any]:
    return {
        "kind": b.kind, "label": b.label, "start": b.start.isoformat(), "end": b.end.isoformat(),
        "observed_periods": b.observed_periods, "missing_periods": b.missing_periods,
        "expected_periods": b.expected_periods, "status": b.status.value,
        "reasons": [r.value for r in b.reasons], "value": _text(b.value),
    }


def _calendar_section(returns: tuple[Decimal, ...], verified: VerifiedBarCalendarV1 | None) -> dict[str, Any]:
    if verified is None:
        return _unavailable(
            "BAR_TIMESTAMP_MAPPING_NOT_VERIFIED",
            detail="The persisted evidence records bar indices, the first and last bar time and trade-boundary "
                   "timestamps only; no verified per-bar timeline of the sealed dataset is available.")
    dates = verified.dates[1:]  # period t is dated by bar t; bar 0 is the opening mark
    try:
        result = compute_calendar_analytics_v1(
            list(zip(dates, returns, strict=True)), valuation_frequency=CalendarFrequencyV1.DAILY,
            coverage_start=dates[0], coverage_end=dates[-1], as_of=dates[-1])
    except CalendarAnalyticsError as error:
        return _unavailable(f"CALENDAR_ANALYTICS_REFUSED:{error}")
    statuses = {b.status.value for b in (*result.monthly, *result.quarterly, *result.annual, result.year_to_date)}
    return {
        "state": "COMPLETE" if statuses == {"COMPLETE"} else "PARTIAL", "axis": AXIS_CALENDAR,
        "calculation_version": result.calculation_version, "input_hash": result.input_hash,
        "result_hash": result.result_hash, "observations": result.observations,
        "coverage_start": result.coverage_start.isoformat(), "coverage_end": result.coverage_end.isoformat(),
        "as_of": result.as_of.isoformat(), "as_of_basis": "LAST_PERIOD_OF_THE_EVIDENCE",
        "monthly": [_bucket(b) for b in result.monthly], "quarterly": [_bucket(b) for b in result.quarterly],
        "annual": [_bucket(b) for b in result.annual], "year_to_date": _bucket(result.year_to_date),
        "heatmap": [{"year": row.year, "cells": [None if c is None else _bucket(c) for c in row.cells]}
                    for row in result.heatmap],
    }


def _benchmark_section(
    returns: tuple[Decimal, ...], dates: Sequence[date], benchmark: Sequence[Decimal | None] | None,
    assumptions: RollingAssumptionsV1 | None, verified: bool,
) -> dict[str, Any]:
    if benchmark is None:
        return _unavailable("NO_ALIGNED_BENCHMARK_EVIDENCE_PERSISTED_FOR_THIS_EXPERIMENT")
    if not verified:
        return _unavailable("BENCHMARK_ALIGNMENT_NEEDS_A_VERIFIED_BAR_CALENDAR")
    if assumptions is None:
        return _unavailable("BENCHMARK_METRICS_NEED_DECLARED_PERIODS_PER_YEAR")
    if len(benchmark) != len(returns) or any(v is None for v in benchmark):
        return _unavailable("BENCHMARK_SERIES_HAS_MISSING_PERIODS")
    try:
        result = compute_benchmark_analytics_v1(
            list(zip(dates, returns, strict=True)),
            [(d, v) for d, v in zip(dates, benchmark, strict=True) if v is not None],
            periods_per_year=assumptions.periods_per_year)
    except BenchmarkAnalyticsError as error:
        return _unavailable(f"BENCHMARK_ANALYTICS_REFUSED:{error}")
    return {
        "state": "COMPLETE", "axis": AXIS_CALENDAR, "calculation_version": result.calculation_version,
        "input_hash": result.input_hash, "result_hash": result.result_hash, "observations": result.observations,
        "periods_per_year": result.periods_per_year,
        "metrics": {m.name: {"value": _text(m.value), "unit": m.unit,
                             "reason": None if m.reason is None else m.reason.value} for m in result.metrics},
    }


def build_performance_view_v1(
    *, ledger: TradeLedgerV1, vector: PersistedVectorResultV1, evidence: EquityDrawdownEvidenceV1,
    rolling_request: dict[str, Any] | None = None, bar_calendar: VerifiedBarCalendarV1 | None = None,
    benchmark_returns: Sequence[Decimal | None] | None = None,
) -> dict[str, Any]:
    """Every analytics section for one experiment; ``evidence`` must already have reconciled ledger and vector."""
    if evidence.ledger_id != ledger.ledger_id or evidence.bar_count != ledger.bar_count:
        raise PerformanceViewError("equity_evidence_is_not_for_this_ledger")
    returns, worst = _quantize_returns(vector.period_returns)
    n = len(returns)
    if bar_calendar is not None and bar_calendar._proof is not _BINDING_PROOF:
        raise PerformanceViewError("bar_calendar_not_bound_to_sealed_timeline")
    calendar = bar_calendar is not None
    if calendar and len(bar_calendar.dates) != n + 1:  # type: ignore[union-attr]
        raise PerformanceViewError("bar_calendar_length_differs_from_period_count")
    dates = (bar_calendar.dates[1:] if bar_calendar is not None
             else tuple(date.fromordinal(_ORDINAL_BASE + i) for i in range(n)))
    assumptions, rolling_gate = _parse_rolling(rolling_request or {})
    if benchmark_returns is not None and len(benchmark_returns) != n:
        raise PerformanceViewError("benchmark_length_differs_from_period_count")
    bench = None if benchmark_returns is None else tuple(
        None if v is None else v.quantize(_INPUT_QUANTUM, rounding=ROUND_HALF_EVEN) for v in benchmark_returns)

    drawdown = _drawdown_section(returns, dates, calendar, evidence.summary.max_drawdown)
    if rolling_gate is not None or assumptions is None:
        rolling = rolling_gate or _unavailable("ROLLING_ASSUMPTIONS_NOT_SUPPLIED")
    else:
        rolling = _rolling_section(returns, dates, calendar, assumptions, bench, ledger)
    calendar_section = _calendar_section(returns, bar_calendar)
    benchmark = _benchmark_section(returns, dates, bench, assumptions, calendar)
    sections = {"drawdown": drawdown, "rolling": rolling, "calendar": calendar_section, "benchmark": benchmark}
    states = {s["state"] for s in sections.values()}
    overall = "COMPLETE" if states == {"COMPLETE"} else ("UNAVAILABLE" if states <= {"UNAVAILABLE"} else "PARTIAL")
    return {
        "state": overall, "schema_version": SCHEMA_VERSION_V1, "ledger_id": str(ledger.ledger_id),
        "equity_evidence_id": str(evidence.evidence_id), "equity_content_hash": evidence.content_hash,
        "dataset_version": ledger.dataset_version, "strategy_version": ledger.strategy_version,
        "instrument_id": ledger.instrument_id, "cost_model_version": ledger.cost_model_version,
        "evidence_tier": evidence.evidence_tier, "claim_ceiling": evidence.claim_ceiling,
        "first_bar_at": evidence.first_bar_at, "last_bar_at": evidence.last_bar_at, "bar_count": ledger.bar_count,
        "period_count": n,
        "axis": AXIS_CALENDAR if calendar else AXIS_BAR_INDEX,
        "bar_calendar": ({"state": "BOUND_TO_SEALED_TIMELINE_HASH", "timeline_hash": bar_calendar.timeline_hash,
                                                "checked_points": bar_calendar.checked_points} if bar_calendar
                         else {"state": "UNVERIFIED", "reason": "NO_PER_BAR_TIMELINE_PERSISTED_FOR_THE_SEALED_DATASET"}),
        "input_quantization": {"decimals": INPUT_DECIMALS_V1, "rounding": "ROUND_HALF_EVEN",
                               "max_abs_difference": canonical_decimal_text(worst)},
        "assumptions": None if assumptions is None else assumptions.payload(),
        "limitations": list(LIMITATIONS_V1), "definitions": [dict(d) for d in DEFINITIONS_V1],
        **sections,
    }
