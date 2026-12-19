"""Single-period Brinson-Fachler return attribution v1 -- pure, offline, deterministic.

Decomposes ``portfolio return - benchmark return`` over caller-defined segments.
No I/O and no data acquisition: callers supply admitted weights and returns.

Definitions (segment ``i``; ``wp``/``wb`` portfolio/benchmark weights, ``rp``/``rb`` segment returns,
``Rb = sum(wb_i * rb_i)``, ``Rp = sum(wp_i * rp_i)``):

* allocation_i  = (wp_i - wb_i) * (rb_i - Rb)
* selection_i   = wb_i * (rp_i - rb_i)
* interaction_i = (wp_i - wb_i) * (rp_i - rb_i)

Because ``sum(wp) = sum(wb) = 1`` the three effects sum *exactly* to ``Rp - Rb`` (the engine checks
this identity on the unrounded Decimal values and refuses to report if it fails). Reported values are
quantized to 8 decimals; the rounding difference is reported explicitly as ``rounding_residual`` and
never absorbed into an effect.

Fail closed: weights must be finite, in [0, 1] (long-only; cash or leverage must be an explicit segment
and short/levered books are out of scope for v1) and each side must sum to exactly 1 within 1E-12;
a segment return may be omitted (``None``) only when BOTH the portfolio and benchmark weights of that
segment are exactly zero (a zero weight on one side does not remove that side's return from the other
side's effects), otherwise the attribution is refused -- a missing return is never treated as zero. Segment ids are unique lowercase
slugs. Single-period only: multi-period linking (e.g. Carino) is not implemented and attributions must
not be summed across periods.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "brinson-fachler-single-period-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_WEIGHT_TOLERANCE = Decimal("1E-12")
_IDENTITY_TOLERANCE = Decimal("1E-40")
_MAX_RETURN = Decimal(1000)
_MAX_SEGMENTS = 10_000
_MAX_DIGITS = 30
_MAX_DECIMALS = 18
_SLUG = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class AttributionError(ValueError):
    """Malformed request; the message is a stable code."""


@dataclass(frozen=True, slots=True)
class SegmentInputV1:
    segment_id: str
    portfolio_weight: Decimal
    benchmark_weight: Decimal
    portfolio_return: Decimal | None
    benchmark_return: Decimal | None


@dataclass(frozen=True, slots=True)
class SegmentEffectV1:
    segment_id: str
    allocation: Decimal
    selection: Decimal
    interaction: Decimal
    total: Decimal


@dataclass(frozen=True, slots=True)
class AttributionV1:
    calculation_version: str
    portfolio_return: Decimal
    benchmark_return: Decimal
    active_return: Decimal
    segments: tuple[SegmentEffectV1, ...]
    total_allocation: Decimal
    total_selection: Decimal
    total_interaction: Decimal
    #: active_return - (total_allocation + total_selection + total_interaction), after rounding
    rounding_residual: Decimal
    input_hash: str
    result_hash: str


def _decimal(value: object, name: str, *, low: Decimal, high: Decimal, low_inclusive: bool) -> Decimal:
    if not isinstance(value, Decimal) or isinstance(value, bool) or not value.is_finite():
        raise AttributionError(f"{name}_invalid")
    if value > high or value < low or (value == low and not low_inclusive):
        raise AttributionError(f"{name}_out_of_range")
    parts = value.as_tuple()
    if len(parts.digits) > _MAX_DIGITS or int(parts.exponent) < -_MAX_DECIMALS:
        raise AttributionError(f"{name}_precision_unsupported")
    return value


def _canonical(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(quantized) if quantized.is_zero() else quantized


RowsV1 = list[tuple[str, Decimal, Decimal, Decimal, Decimal]]


def validate_segments_v1(segments: Sequence[SegmentInputV1]) -> RowsV1:
    """Validated, id-sorted ``(id, wp, wb, rp, rb)`` rows; raises ``AttributionError``."""
    if not isinstance(segments, (tuple, list)) or not segments or len(segments) > _MAX_SEGMENTS:
        raise AttributionError("segments_required")
    seen: set[str] = set()
    rows: RowsV1 = []
    for seg in sorted(segments, key=lambda s: str(getattr(s, "segment_id", ""))):
        if not isinstance(seg, SegmentInputV1) or not isinstance(seg.segment_id, str) or not _SLUG.match(seg.segment_id):
            raise AttributionError("segment_invalid")
        if seg.segment_id in seen:
            raise AttributionError("segment_id_duplicate")
        seen.add(seg.segment_id)
        wp = _decimal(seg.portfolio_weight, "portfolio_weight", low=_ZERO, high=_ONE, low_inclusive=True)
        wb = _decimal(seg.benchmark_weight, "benchmark_weight", low=_ZERO, high=_ONE, low_inclusive=True)
        rets: list[Decimal] = []
        for weight, value, name in ((wp, seg.portfolio_return, "portfolio_return"),
                                    (wb, seg.benchmark_return, "benchmark_return")):
            if value is None:
                if wp != _ZERO or wb != _ZERO:
                    raise AttributionError(f"{name}_missing_for_nonzero_weight")
                rets.append(_ZERO)  # unused: both weights are exactly zero, so every effect is zero
            else:
                rets.append(_decimal(value, name, low=Decimal(-1), high=_MAX_RETURN, low_inclusive=False))
        rows.append((seg.segment_id, wp, wb, rets[0], rets[1]))
    return rows


def exact_effects_v1(rows: RowsV1) -> tuple[list[tuple[str, Decimal, Decimal, Decimal]], Decimal, Decimal]:
    """Unrounded ``(id, allocation, selection, interaction)`` rows plus ``(Rp, Rb)``.

    Must be called inside ``localcontext(_ARITH)``; raises ``AttributionError`` on any violation.
    """
    if abs(sum((r[1] for r in rows), _ZERO) - _ONE) > _WEIGHT_TOLERANCE:
        raise AttributionError("portfolio_weights_must_sum_to_one")
    if abs(sum((r[2] for r in rows), _ZERO) - _ONE) > _WEIGHT_TOLERANCE:
        raise AttributionError("benchmark_weights_must_sum_to_one")
    # Normalise the (tolerated) residual so the exact identity holds on the weights used.
    sum_p = sum((r[1] for r in rows), _ZERO)
    sum_b = sum((r[2] for r in rows), _ZERO)
    rows = [(i, wp / sum_p, wb / sum_b, rp, rb) for i, wp, wb, rp, rb in rows]
    r_p = sum((wp * rp for _, wp, _, rp, _ in rows), _ZERO)
    r_b = sum((wb * rb for _, _, wb, _, rb in rows), _ZERO)
    raw = []
    for i, wp, wb, rp, rb in rows:
        raw.append((i, (wp - wb) * (rb - r_b), wb * (rp - rb), (wp - wb) * (rp - rb)))
    identity_gap = abs(sum((a + s + x for _, a, s, x in raw), _ZERO) - (r_p - r_b))
    if identity_gap > _IDENTITY_TOLERANCE:
        raise AttributionError("attribution_identity_violated")
    return raw, r_p, r_b


def compute_brinson_fachler_v1(segments: Sequence[SegmentInputV1]) -> AttributionV1:
    """Single-period Brinson-Fachler attribution; raises ``AttributionError`` on any invalid input."""
    rows = validate_segments_v1(segments)
    with localcontext(_ARITH):
        try:
            raw, r_p, r_b = exact_effects_v1(rows)
            effects = tuple(
                SegmentEffectV1(i, _q(a), _q(s), _q(x), _q(a + s + x)) for i, a, s, x in raw
            )
            total_a = _q(sum((a for _, a, _, _ in raw), _ZERO))
            total_s = _q(sum((s for _, _, s, _ in raw), _ZERO))
            total_x = _q(sum((x for _, _, _, x in raw), _ZERO))
            active = _q(r_p - r_b)
            residual = _q(active - (total_a + total_s + total_x))
            rp_q, rb_q = _q(r_p), _q(r_b)
        except ArithmeticError:
            raise AttributionError("arithmetic_invalid") from None
        input_hash = identity_hash_v1({
            "kind": "brinson_fachler_input_v1",
            "segments": [
                {"id": i, "wp": _canonical(wp), "wb": _canonical(wb), "rp": _canonical(rp), "rb": _canonical(rb)}
                for i, wp, wb, rp, rb in ((s.segment_id, s.portfolio_weight, s.benchmark_weight,
                                           s.portfolio_return, s.benchmark_return)
                                          for s in sorted(segments, key=lambda s: s.segment_id))
            ],
        })
    result_hash = identity_hash_v1({
        "kind": "brinson_fachler_v1", "calculation_version": CALCULATION_VERSION, "input_hash": input_hash,
        "portfolio_return": _canonical(rp_q), "benchmark_return": _canonical(rb_q), "active_return": _canonical(active),
        "segments": [
            {"id": e.segment_id, "allocation": _canonical(e.allocation), "selection": _canonical(e.selection),
             "interaction": _canonical(e.interaction), "total": _canonical(e.total)} for e in effects
        ],
        "totals": [_canonical(total_a), _canonical(total_s), _canonical(total_x)],
        "rounding_residual": _canonical(residual),
    })
    return AttributionV1(
        CALCULATION_VERSION, rp_q, rb_q, active, effects, total_a, total_s, total_x, residual,
        input_hash, result_hash,
    )
