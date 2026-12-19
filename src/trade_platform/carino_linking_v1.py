"""Multi-period attribution linking v1 (Carino smoothing) -- pure, offline, deterministic.

Links single-period Brinson-Fachler effects (``attribution_v1``) across periods so that the linked
allocation, selection and interaction effects sum *exactly* to the compounded active return
``Rp - Rb`` where ``Rp = prod(1 + Rp_t) - 1`` and ``Rb = prod(1 + Rb_t) - 1``. Single-period
effects must not simply be summed across periods; this module is the supported way to combine them.

Method (Carino, 1999), pinned by ``tests/test_carino_linking_v1.py``:

* per period ``k_t = (ln(1 + Rp_t) - ln(1 + Rb_t)) / (Rp_t - Rb_t)``, or the continuous limit
  ``1 / (1 + (Rp_t + Rb_t) / 2)`` when ``|Rp_t - Rb_t| < 1E-30`` (an exact tie and rounding-noise
  ties, e.g. from weight renormalisation, are therefore treated alike; the limit's error is
  O(difference^2)); the same formula on the compounded returns gives ``K``;
* every segment effect of period ``t`` is scaled by ``k_t / K`` and summed over periods;
* because ``sum_t (ln(1 + Rp_t) - ln(1 + Rb_t)) = ln(1 + Rp) - ln(1 + Rb)`` the scaled effects
  telescope to ``Rp - Rb`` (verified on unrounded values with a 1E-30 tolerance relative to
  ``max(1, |Rp|, |Rb|)``, refused otherwise); ``ln`` is evaluated in the module's 60-digit context;
* the segment set must be identical in every period (use zero weights for an absent segment), the
  period dates strictly increase, and each period is validated exactly as in ``attribution_v1``.

Numeric policy: ``Decimal`` only, explicit arithmetic context (precision 60, traps on), results
quantized to 8 decimals (ROUND_HALF_EVEN) before hashing, the rounding difference reported as
``rounding_residual``. Research analytics only; never an executable authority.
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

from trade_platform.attribution_v1 import (
    AttributionError,
    SegmentInputV1,
    exact_effects_v1,
    validate_segments_v1,
)
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "carino-linked-brinson-fachler-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_LINK_TOLERANCE = Decimal("1E-30")  # relative to max(1, |Rp|, |Rb|)
_EQUAL_TOLERANCE = Decimal("1E-30")
_MAX_PERIODS = 2_000
_MAX_SEGMENTS = 500
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class CarinoLinkingError(ValueError):
    """Malformed request; the message is a stable code."""


@dataclass(frozen=True, slots=True)
class PeriodInputV1:
    period_end: date
    segments: tuple[SegmentInputV1, ...]


@dataclass(frozen=True, slots=True)
class PeriodSummaryV1:
    period_end: date
    portfolio_return: Decimal
    benchmark_return: Decimal
    scale_factor: Decimal  # k_t / K


@dataclass(frozen=True, slots=True)
class LinkedSegmentEffectV1:
    segment_id: str
    allocation: Decimal
    selection: Decimal
    interaction: Decimal
    total: Decimal


@dataclass(frozen=True, slots=True)
class LinkedAttributionV1:
    calculation_version: str
    periods: tuple[PeriodSummaryV1, ...]
    portfolio_return: Decimal
    benchmark_return: Decimal
    active_return: Decimal
    segments: tuple[LinkedSegmentEffectV1, ...]
    total_allocation: Decimal
    total_selection: Decimal
    total_interaction: Decimal
    rounding_residual: Decimal
    input_hash: str
    result_hash: str


def _canonical(value: Decimal) -> str:
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(quantized) if quantized.is_zero() else quantized


def _link_coefficient(r_p: Decimal, r_b: Decimal) -> Decimal:
    if abs(r_p - r_b) < _EQUAL_TOLERANCE:
        return _ONE / (_ONE + (r_p + r_b) / 2)
    return ((_ONE + r_p).ln() - (_ONE + r_b).ln()) / (r_p - r_b)


def compute_carino_linked_attribution_v1(periods: Sequence[PeriodInputV1]) -> LinkedAttributionV1:
    """Carino-linked multi-period attribution; raises ``CarinoLinkingError`` on any invalid input."""
    if not isinstance(periods, (tuple, list)) or not periods or len(periods) > _MAX_PERIODS:
        raise CarinoLinkingError("periods_required")
    parsed = []
    previous: date | None = None
    ids: tuple[str, ...] | None = None
    for period in periods:
        if not isinstance(period, PeriodInputV1) or not isinstance(period.period_end, date) or hasattr(period.period_end, "hour"):
            raise CarinoLinkingError("period_invalid")
        if previous is not None and period.period_end <= previous:
            raise CarinoLinkingError("periods_must_strictly_increase")
        previous = period.period_end
        try:
            rows = validate_segments_v1(period.segments)
        except AttributionError as error:
            raise CarinoLinkingError(f"period_{error}") from None
        if len(rows) > _MAX_SEGMENTS:
            raise CarinoLinkingError("segments_too_many")
        row_ids = tuple(r[0] for r in rows)
        if ids is None:
            ids = row_ids
        elif row_ids != ids:
            raise CarinoLinkingError("segment_set_mismatch")
        parsed.append((period.period_end, rows))
    if ids is None:  # unreachable: at least one period was validated
        raise CarinoLinkingError("periods_required")
    with localcontext(_ARITH):
        try:
            per_period = []
            cum_p = cum_b = _ONE
            for end, rows in parsed:
                try:
                    raw, r_p, r_b = exact_effects_v1(rows)
                except AttributionError as error:
                    raise CarinoLinkingError(f"period_{error}") from None
                per_period.append((end, raw, r_p, r_b, _link_coefficient(r_p, r_b)))
                cum_p *= _ONE + r_p
                cum_b *= _ONE + r_b
            total_p, total_b = cum_p - _ONE, cum_b - _ONE
            big_k = _link_coefficient(total_p, total_b)
            alloc = {i: _ZERO for i in ids}
            sel = {i: _ZERO for i in ids}
            inter = {i: _ZERO for i in ids}
            summaries = []
            for end, raw, r_p, r_b, k_t in per_period:
                scale = k_t / big_k
                summaries.append((end, r_p, r_b, scale))
                for i, a, s, x in raw:
                    alloc[i] += scale * a
                    sel[i] += scale * s
                    inter[i] += scale * x
            gap = abs(sum((alloc[i] + sel[i] + inter[i] for i in ids), _ZERO) - (total_p - total_b))
            if gap > _LINK_TOLERANCE * max(_ONE, abs(total_p), abs(total_b)):
                raise CarinoLinkingError("linking_identity_violated")
            segments = tuple(
                LinkedSegmentEffectV1(i, _q(alloc[i]), _q(sel[i]), _q(inter[i]), _q(alloc[i] + sel[i] + inter[i])) for i in ids
            )
            tot_a = _q(sum(alloc.values(), _ZERO))
            tot_s = _q(sum(sel.values(), _ZERO))
            tot_x = _q(sum(inter.values(), _ZERO))
            active = _q(total_p - total_b)
            residual = _q(active - (tot_a + tot_s + tot_x))
            period_out = tuple(PeriodSummaryV1(e, _q(rp), _q(rb), _q(sc)) for e, rp, rb, sc in summaries)
            rp_q, rb_q = _q(total_p), _q(total_b)
        except ArithmeticError:
            raise CarinoLinkingError("arithmetic_invalid") from None
        input_hash = identity_hash_v1({
            "kind": "carino_linking_input_v1",
            "periods": [
                {"end": end.isoformat(),
                 "segments": [{"id": i, "wp": _canonical(wp), "wb": _canonical(wb), "rp": _canonical(rp), "rb": _canonical(rb)}
                              for i, wp, wb, rp, rb in rows]}
                for end, rows in parsed
            ],
        })
        result_hash = identity_hash_v1({
            "kind": "carino_linked_v1", "calculation_version": CALCULATION_VERSION, "input_hash": input_hash,
            "portfolio_return": _canonical(rp_q), "benchmark_return": _canonical(rb_q), "active_return": _canonical(active),
            "periods": [
                {"end": p.period_end.isoformat(), "rp": _canonical(p.portfolio_return), "rb": _canonical(p.benchmark_return),
                 "scale": _canonical(p.scale_factor)} for p in period_out
            ],
            "segments": [
                {"id": e.segment_id, "allocation": _canonical(e.allocation), "selection": _canonical(e.selection),
                 "interaction": _canonical(e.interaction), "total": _canonical(e.total)} for e in segments
            ],
            "totals": [_canonical(tot_a), _canonical(tot_s), _canonical(tot_x)],
            "rounding_residual": _canonical(residual),
        })
    return LinkedAttributionV1(
        CALCULATION_VERSION, period_out, rp_q, rb_q, active, segments, tot_a, tot_s, tot_x, residual, input_hash, result_hash,
    )
