"""Drawdown episode analytics v1 -- pure, offline, deterministic.

Works on one caller-supplied, already-admitted period-return series with strictly increasing
period dates. No I/O, no provider access, no market data acquisition. Valuation frequency is the
frequency of the supplied series: a loss that happened and recovered inside one period is
invisible, and no intraperiod value is inferred.

Conventions (pinned by ``tests/test_drawdown_analytics_v1.py``; changing any needs a new
``CALCULATION_VERSION``):

* periodic simple returns, each > -1 and <= 1000, at most 30 digits / 18 decimals;
* equity ``E_0 = 1`` (before the first period, index 0, no date) and
  ``E_t = E_{t-1} * (1 + r_t)`` for t = 1..n, in the explicit 60-digit context;
* the running peak includes ``E_0``; ``drawdown_t = E_t / peak_t - 1`` (<= 0); because equity is
  rounded to 60 digits after every multiply, "equal to the peak" means ``E_t >= peak * (1 - 1E-40)``
  (relative tolerance far above the accumulated rounding of at most 1E6 periods and far below any
  economically meaningful drawdown), so an exact mathematical return to the peak is always seen;
* an **episode** starts at the last index where the peak was attained (``peak_index``; a tie with
  the peak counts as attaining it) and exists while ``E_t < peak``; its ``trough_index`` is the
  first index of the minimum equity inside it; it **recovers** at the first index with
  ``E_t >= peak`` (``recovery_index``), otherwise it is open (``recovered = False``);
* ``periods_peak_to_trough = trough - peak``; ``periods_trough_to_recovery = recovery - trough``
  (None when open); ``periods_underwater = recovery - peak`` (open: ``n - peak``, i.e. observed
  so far, a lower bound);
* ``max_drawdown`` = the deepest episode depth (0 with no episode); ``longest_underwater_periods``
  = the largest ``periods_underwater``; ``current_drawdown = E_n / peak_n - 1``;
  ``current_underwater_periods`` = ``n - peak_index`` of the final running peak;
* ``ulcer_index = sqrt(mean(drawdown_t ^ 2))`` over t = 1..n (population mean, fractional units);
  ``time_underwater_fraction`` = periods with ``E_t < peak`` divided by n;
* equity must stay within the 60-digit / 1E-8 quantization range (about 1E52) and above the
  arithmetic underflow limit; otherwise the request fails closed as ``arithmetic_invalid``;
* depths are quantized to 8 decimals after detection, so a depth below 5E-9 reports 0 while the
  episode still exists; no annualization, risk-free rate or default parameter is involved.

Numeric policy: ``Decimal`` only, explicit arithmetic context (precision 60, traps on), results
quantized to 8 decimals (ROUND_HALF_EVEN) before hashing. Research analytics only; never an
executable authority.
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

from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "drawdown-analytics-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_MAX_RETURN = Decimal(1000)
_MAX_OBSERVATIONS = 1_000_000
_MAX_DIGITS = 30
_MAX_DECIMALS = 18
_TIE_TOLERANCE = Decimal("1E-40")
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow, Underflow],
)


class DrawdownAnalyticsError(ValueError):
    """Malformed request; the message is a stable code."""


@dataclass(frozen=True, slots=True)
class DrawdownEpisodeV1:
    peak_index: int
    trough_index: int
    recovery_index: int | None
    peak_date: date | None
    trough_date: date
    recovery_date: date | None
    depth: Decimal
    periods_peak_to_trough: int
    periods_trough_to_recovery: int | None
    periods_underwater: int
    recovered: bool


@dataclass(frozen=True, slots=True)
class DrawdownAnalyticsV1:
    observations: int
    first_period: date
    last_period: date
    calculation_version: str
    input_hash: str
    episodes: tuple[DrawdownEpisodeV1, ...]
    max_drawdown: Decimal
    longest_underwater_periods: int
    current_drawdown: Decimal
    current_underwater_periods: int
    ulcer_index: Decimal
    time_underwater_fraction: Decimal
    final_equity: Decimal
    result_hash: str


def _canonical(value: Decimal) -> str:
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(quantized) if quantized.is_zero() else quantized


def _validated(series: Sequence[tuple[date, Decimal]]) -> tuple[tuple[date, Decimal], ...]:
    if not isinstance(series, (tuple, list)) or not series:
        raise DrawdownAnalyticsError("series_required")
    if len(series) > _MAX_OBSERVATIONS:
        raise DrawdownAnalyticsError("series_too_long")
    previous: date | None = None
    for item in series:
        if not (isinstance(item, tuple) and len(item) == 2):
            raise DrawdownAnalyticsError("entry_malformed")
        when, value = item
        if not isinstance(when, date) or hasattr(when, "hour"):
            raise DrawdownAnalyticsError("period_must_be_a_date")
        if previous is not None and when <= previous:
            raise DrawdownAnalyticsError("periods_must_strictly_increase")
        previous = when
        if (
            not isinstance(value, Decimal) or not value.is_finite()
            or value <= Decimal(-1) or value > _MAX_RETURN
        ):
            raise DrawdownAnalyticsError("return_invalid")
        parts = value.as_tuple()
        if len(parts.digits) > _MAX_DIGITS or int(parts.exponent) < -_MAX_DECIMALS:
            raise DrawdownAnalyticsError("return_precision_unsupported")
    return tuple(series)


def compute_drawdown_analytics_v1(series: Sequence[tuple[date, Decimal]]) -> DrawdownAnalyticsV1:
    """Drawdown episodes and summary statistics for one period-return series."""
    rows = _validated(series)
    n = len(rows)
    dates = [d for d, _ in rows]
    try:
        with localcontext(_ARITH):
            equity = [_ONE]
            for _, r in rows:
                equity.append(equity[-1] * (_ONE + r))
            raw: list[tuple[int, int, int | None, Decimal]] = []
            peak_idx = 0
            peak = equity[0]
            trough_idx = 0
            in_episode = False
            squares = _ZERO
            underwater = 0
            for t in range(1, n + 1):
                e = equity[t]
                if e >= peak * (_ONE - _TIE_TOLERANCE):
                    if in_episode:
                        raw.append((peak_idx, trough_idx, t, equity[trough_idx] / peak - _ONE))
                        in_episode = False
                    peak, peak_idx = max(peak, e), t
                    continue
                if not in_episode:
                    in_episode, trough_idx = True, t
                elif e < equity[trough_idx]:
                    trough_idx = t
                dd = e / peak - _ONE
                squares += dd * dd
                underwater += 1
            if in_episode:
                raw.append((peak_idx, trough_idx, None, equity[trough_idx] / peak - _ONE))
            final_dd = equity[n] / peak - _ONE
            ulcer = (squares / Decimal(n)).sqrt()
            fraction = Decimal(underwater) / Decimal(n)
            episodes = tuple(
                DrawdownEpisodeV1(
                    p, tr, rec, dates[p - 1] if p > 0 else None, dates[tr - 1],
                    dates[rec - 1] if rec is not None else None, _q(depth), tr - p,
                    None if rec is None else rec - tr, (n if rec is None else rec) - p, rec is not None,
                )
                for p, tr, rec, depth in raw
            )
            max_dd = _q(min((d for *_, d in raw), default=_ZERO))
            longest = max((e.periods_underwater for e in episodes), default=0)
            current = _q(final_dd)
            ulcer_q, fraction_q, final_eq = _q(ulcer), _q(fraction), _q(equity[n])
            current_underwater = n - peak_idx
            input_hash = identity_hash_v1({
                "kind": "drawdown_analytics_input_v1",
                "periods": [d.isoformat() for d in dates],
                "returns": [_canonical(r) for _, r in rows],
            })
    except ArithmeticError:
        raise DrawdownAnalyticsError("arithmetic_invalid") from None
    with localcontext(_ARITH):
        result_hash = identity_hash_v1({
            "kind": "drawdown_analytics_v1", "calculation_version": CALCULATION_VERSION,
            "input_hash": input_hash,
            "episodes": [
                {
                    "peak_index": e.peak_index, "trough_index": e.trough_index,
                    "recovery_index": e.recovery_index, "depth": _canonical(e.depth),
                }
                for e in episodes
            ],
            "max_drawdown": _canonical(max_dd), "longest_underwater_periods": longest,
            "current_drawdown": _canonical(current),
            "current_underwater_periods": current_underwater, "ulcer_index": _canonical(ulcer_q),
            "time_underwater_fraction": _canonical(fraction_q), "final_equity": _canonical(final_eq),
        })
    return DrawdownAnalyticsV1(
        n, dates[0], dates[-1], CALCULATION_VERSION, input_hash, episodes, max_dd, longest,
        current, current_underwater, ulcer_q, fraction_q, final_eq, result_hash,
    )
