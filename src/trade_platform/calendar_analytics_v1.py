"""Calendar performance analytics v1 -- pure, offline, deterministic.

Monthly, quarterly, annual and year-to-date returns plus monthly heatmap data from one dated
period-return series. No I/O, no provider access, no market data acquisition.

Conventions (pinned by ``tests/test_calendar_analytics_v1.py``; changing any needs a new
``CALCULATION_VERSION``):

* supported valuation frequencies: ``DAILY`` (the caller's session calendar) and ``MONTHLY``;
  coarser tables from a series that does not nest into the calendar bucket (weekly into months,
  quarterly into months) are refused rather than approximated;
* each period return belongs to the calendar bucket containing **its own date** (the period-end
  stamp); there is no look-ahead: a bucket value uses only entries dated inside the bucket and, for
  year-to-date, only entries dated on or before the explicit ``as_of``;
* the bucket return is **geometrically compounded**: ``prod(1 + r_t) - 1`` in the explicit 60-digit
  arithmetic context, quantized to 8 decimals (ROUND_HALF_EVEN); returns are > -1 and <= 1000 with
  at most 18 decimals;
* the series is the complete period grid and a period without evidence is ``None``; it is **never**
  treated as a zero return and never filled. A bucket containing any ``None`` is UNAVAILABLE
  (``MISSING_PERIODS_IN_BUCKET``), a bucket without any evidence is UNAVAILABLE
  (``NO_OBSERVATIONS``); a MONTHLY grid must be contiguous (``period_gap_unmarked`` otherwise);
* the caller declares the span the series is meant to cover with ``coverage_start`` and
  ``coverage_end`` (the first and last calendar dates of the evidence; every entry lies inside it).
  A bucket whose calendar span is not wholly inside that span is ``PARTIAL`` (reasons
  ``PERIOD_STARTS_BEFORE_COVERAGE`` / ``PERIOD_ENDS_AFTER_COVERAGE``), never ``COMPLETE``; for a
  MONTHLY grid a bucket with fewer observations than months inside coverage is ``PARTIAL``
  (``OBSERVATIONS_BELOW_EXPECTED``). The declaration is the caller's evidence assertion; it is not
  inferred from the data;
* ``COMPLETE`` therefore means: no missing period, calendar span inside declared coverage, and (MONTHLY)
  every expected month observed; for a DAILY series (no session calendar, so no expected count) a
  quarter, year or year-to-date bucket additionally needs at least one entry in every calendar month it
  spans inside coverage (else ``PARTIAL`` / ``MONTHS_WITHOUT_OBSERVATIONS``), while a single DAILY month
  is COMPLETE only in the sense "no missing marker, at least one entry, span inside declared coverage" --
  the declared coverage is the caller's assertion that the sessions in it are present. ``PARTIAL`` still carries the compounded value of the observed
  periods with its reasons; consumers must display the status;
* year-to-date: the as-of year's bucket truncated at ``as_of`` (``coverage_start <= as_of <=
  coverage_end``); entries after ``as_of`` are ignored; ``COMPLETE`` when coverage starts on or
  before 1 January of that year;
* the monthly, quarterly and annual tables use every entry up to ``coverage_end`` (so the as-of
  year's annual bucket may include periods after ``as_of``; only year-to-date is truncated);
* the heatmap is the year x month grid of the monthly buckets over the covered years, each cell the
  monthly bucket (value and status); a cell wholly outside the declared coverage is ``None``.

Research analytics only; never an executable authority.
"""

from __future__ import annotations

import calendar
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

from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "calendar-analytics-v1"
_QUANTUM = Decimal("1E-8")
_ONE = Decimal(1)
_MAX_RETURN = Decimal(1000)
_MAX_OBSERVATIONS = 100_000
_MAX_YEARS = 200
_MAX_DECIMALS = 18
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow, Underflow],
)


class CalendarAnalyticsError(ValueError):
    """Malformed request; the message is a stable code."""


class FrequencyV1(StrEnum):
    DAILY = "DAILY"
    MONTHLY = "MONTHLY"


class StatusV1(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"


class ReasonV1(StrEnum):
    MISSING_PERIODS_IN_BUCKET = "MISSING_PERIODS_IN_BUCKET"
    NO_OBSERVATIONS = "NO_OBSERVATIONS"
    PERIOD_STARTS_BEFORE_COVERAGE = "PERIOD_STARTS_BEFORE_COVERAGE"
    PERIOD_ENDS_AFTER_COVERAGE = "PERIOD_ENDS_AFTER_COVERAGE"
    OBSERVATIONS_BELOW_EXPECTED = "OBSERVATIONS_BELOW_EXPECTED"
    MONTHS_WITHOUT_OBSERVATIONS = "MONTHS_WITHOUT_OBSERVATIONS"


@dataclass(frozen=True, slots=True)
class BucketV1:
    kind: str
    label: str
    start: date
    end: date
    observed_periods: int
    missing_periods: int
    expected_periods: int | None
    status: StatusV1
    reasons: tuple[ReasonV1, ...]
    value: Decimal | None


@dataclass(frozen=True, slots=True)
class HeatmapRowV1:
    year: int
    cells: tuple[BucketV1 | None, ...]  # index 0 = January; None outside coverage


@dataclass(frozen=True, slots=True)
class CalendarAnalyticsV1:
    observations: int
    frequency: str
    coverage_start: date
    coverage_end: date
    as_of: date
    calculation_version: str
    input_hash: str
    monthly: tuple[BucketV1, ...]
    quarterly: tuple[BucketV1, ...]
    annual: tuple[BucketV1, ...]
    year_to_date: BucketV1
    heatmap: tuple[HeatmapRowV1, ...]
    result_hash: str


def _canonical(value: Decimal) -> str:
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(quantized) if quantized.is_zero() else quantized


def _month_index(when: date) -> int:
    return when.year * 12 + when.month - 1


def _validated(
    series: Sequence[tuple[date, Decimal | None]], frequency: FrequencyV1,
) -> tuple[tuple[date, Decimal | None], ...]:
    if not isinstance(series, (tuple, list)) or not series:
        raise CalendarAnalyticsError("series_required")
    if len(series) > _MAX_OBSERVATIONS:
        raise CalendarAnalyticsError("series_too_long")
    previous: date | None = None
    for item in series:
        if not (isinstance(item, tuple) and len(item) == 2):
            raise CalendarAnalyticsError("entry_malformed")
        when, value = item
        if type(when) is not date:
            raise CalendarAnalyticsError("period_must_be_a_date")
        if previous is not None:
            if when <= previous:
                raise CalendarAnalyticsError("periods_must_strictly_increase")
            if frequency is FrequencyV1.MONTHLY and _month_index(when) != _month_index(previous) + 1:
                raise CalendarAnalyticsError("period_gap_unmarked")
        previous = when
        if value is None:
            continue
        if (
            type(value) is not Decimal or not value.is_finite()
            or value <= Decimal(-1) or value > _MAX_RETURN
        ):
            raise CalendarAnalyticsError("return_invalid")
        if int(value.as_tuple().exponent) < -_MAX_DECIMALS:
            raise CalendarAnalyticsError("return_precision_unsupported")
    return tuple(series)


def _bucket(
    kind: str, label: str, start: date, end: date, entries: list[Decimal | None],
    frequency: FrequencyV1, cov_start: date, cov_end: date, month_counts: list[int] | None = None,
) -> BucketV1:
    observed = [v for v in entries if v is not None]
    missing = len(entries) - len(observed)
    expected: int | None = None
    if frequency is FrequencyV1.MONTHLY:
        lo = max(start, cov_start)
        hi = min(end, cov_end)
        expected = max(0, _month_index(hi) - _month_index(lo) + 1) if lo <= hi else 0
    if missing:
        return BucketV1(kind, label, start, end, len(observed), missing, expected, StatusV1.UNAVAILABLE,
                        (ReasonV1.MISSING_PERIODS_IN_BUCKET,), None)
    if not observed:
        return BucketV1(kind, label, start, end, 0, 0, expected, StatusV1.UNAVAILABLE,
                        (ReasonV1.NO_OBSERVATIONS,), None)
    reasons: list[ReasonV1] = []
    if start < cov_start:
        reasons.append(ReasonV1.PERIOD_STARTS_BEFORE_COVERAGE)
    if end > cov_end:
        reasons.append(ReasonV1.PERIOD_ENDS_AFTER_COVERAGE)
    if expected is not None and len(observed) < expected:
        reasons.append(ReasonV1.OBSERVATIONS_BELOW_EXPECTED)
    if frequency is FrequencyV1.DAILY and month_counts is not None and 0 in month_counts:
        reasons.append(ReasonV1.MONTHS_WITHOUT_OBSERVATIONS)
    equity = _ONE
    for v in observed:
        equity *= _ONE + v
    return BucketV1(kind, label, start, end, len(observed), 0, expected,
                    StatusV1.PARTIAL if reasons else StatusV1.COMPLETE, tuple(reasons), _q(equity - _ONE))


def _month_counts(
    start: date, end: date, cov_start: date, cov_end: date, counts: dict[tuple[int, int], int],
) -> list[int]:
    """Entries per calendar month of ``[start, end]`` that lies inside the declared coverage."""
    lo, hi = max(start, cov_start), min(end, cov_end)
    if lo > hi:
        return []
    return [counts.get((i // 12, i % 12 + 1), 0) for i in range(_month_index(lo), _month_index(hi) + 1)]


def _span(kind: str, year: int, index: int) -> tuple[str, date, date]:
    if kind == "MONTH":
        last = calendar.monthrange(year, index)[1]
        return f"{year:04d}-{index:02d}", date(year, index, 1), date(year, index, last)
    if kind == "QUARTER":
        first = 3 * (index - 1) + 1
        last = calendar.monthrange(year, first + 2)[1]
        return f"{year:04d}-Q{index}", date(year, first, 1), date(year, first + 2, last)
    return f"{year:04d}", date(year, 1, 1), date(year, 12, 31)


def compute_calendar_analytics_v1(
    series: Sequence[tuple[date, Decimal | None]],
    *,
    valuation_frequency: FrequencyV1,
    coverage_start: date,
    coverage_end: date,
    as_of: date,
) -> CalendarAnalyticsV1:
    """Monthly / quarterly / annual / year-to-date returns with coverage status."""
    if not isinstance(valuation_frequency, FrequencyV1):
        raise CalendarAnalyticsError("valuation_frequency_invalid")
    for name, value in (("coverage_start", coverage_start), ("coverage_end", coverage_end), ("as_of", as_of)):
        if type(value) is not date:
            raise CalendarAnalyticsError(f"{name}_must_be_a_date")
    rows = _validated(series, valuation_frequency)
    if coverage_start > coverage_end:
        raise CalendarAnalyticsError("coverage_invalid")
    if rows[0][0] < coverage_start or rows[-1][0] > coverage_end:
        raise CalendarAnalyticsError("series_outside_coverage")
    if not coverage_start <= as_of <= coverage_end:
        raise CalendarAnalyticsError("as_of_outside_coverage")
    if coverage_end.year - coverage_start.year + 1 > _MAX_YEARS:
        raise CalendarAnalyticsError("coverage_too_long")
    by_month: dict[tuple[int, int], list[Decimal | None]] = {}
    ytd_counts: dict[tuple[int, int], int] = {}
    for stamp, ret in rows:
        by_month.setdefault((stamp.year, stamp.month), []).append(ret)
        if stamp.year == as_of.year and stamp <= as_of:
            ytd_counts[(stamp.year, stamp.month)] = ytd_counts.get((stamp.year, stamp.month), 0) + 1
    counts = {k: len(v) for k, v in by_month.items()}
    years = range(coverage_start.year, coverage_end.year + 1)
    freq = valuation_frequency
    try:
        with localcontext(_ARITH):
            monthly: list[BucketV1] = []
            quarterly: list[BucketV1] = []
            annual: list[BucketV1] = []
            heat: list[HeatmapRowV1] = []
            for y in years:
                cells: list[BucketV1 | None] = []
                for m in range(1, 13):
                    label, start, end = _span("MONTH", y, m)
                    if end < coverage_start or start > coverage_end:
                        cells.append(None)
                        continue
                    b = _bucket("MONTH", label, start, end, by_month.get((y, m), []), freq,
                                coverage_start, coverage_end)
                    monthly.append(b)
                    cells.append(b)
                heat.append(HeatmapRowV1(y, tuple(cells)))
                for qn in range(1, 5):
                    label, start, end = _span("QUARTER", y, qn)
                    if end < coverage_start or start > coverage_end:
                        continue
                    entries = [v for mm in range(3 * qn - 2, 3 * qn + 1) for v in by_month.get((y, mm), [])]
                    quarterly.append(_bucket(
                        "QUARTER", label, start, end, entries, freq, coverage_start, coverage_end,
                        _month_counts(start, end, coverage_start, coverage_end, counts)))
                label, start, end = _span("YEAR", y, 0)
                entries = [v for mm in range(1, 13) for v in by_month.get((y, mm), [])]
                annual.append(_bucket(
                    "YEAR", label, start, end, entries, freq, coverage_start, coverage_end,
                    _month_counts(start, end, coverage_start, coverage_end, counts)))
            ytd_entries = [v for when, v in rows if when.year == as_of.year and when <= as_of]
            ytd = _bucket(
                "YTD", f"{as_of.year:04d}-YTD@{as_of.isoformat()}", date(as_of.year, 1, 1), as_of,
                ytd_entries, freq, coverage_start, coverage_end,
                _month_counts(date(as_of.year, 1, 1), as_of, coverage_start, coverage_end, ytd_counts))
    except ArithmeticError:
        raise CalendarAnalyticsError("arithmetic_invalid") from None
    with localcontext(_ARITH):
        input_hash = identity_hash_v1({
            "kind": "calendar_analytics_input_v1", "valuation_frequency": freq.value,
            "coverage_start": coverage_start.isoformat(), "coverage_end": coverage_end.isoformat(),
            "as_of": as_of.isoformat(), "periods": [d.isoformat() for d, _ in rows],
            "returns": [None if v is None else _canonical(v) for _, v in rows],
        })

        def pack(b: BucketV1) -> dict[str, object]:
            return {
                "kind": b.kind, "label": b.label, "observed": b.observed_periods,
                "missing": b.missing_periods, "expected": b.expected_periods, "status": b.status.value,
                "reasons": [r.value for r in b.reasons], "value": None if b.value is None else _canonical(b.value),
            }

        result_hash = identity_hash_v1({
            "kind": "calendar_analytics_v1", "calculation_version": CALCULATION_VERSION,
            "input_hash": input_hash,
            "monthly": [pack(b) for b in monthly], "quarterly": [pack(b) for b in quarterly],
            "annual": [pack(b) for b in annual], "year_to_date": pack(ytd),
        })
    return CalendarAnalyticsV1(
        len(rows), freq.value, coverage_start, coverage_end, as_of, CALCULATION_VERSION, input_hash,
        tuple(monthly), tuple(quarterly), tuple(annual), ytd, tuple(heat), result_hash,
    )
