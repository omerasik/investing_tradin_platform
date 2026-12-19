"""Portfolio concentration and allocation-drift analytics v1 -- pure, offline, deterministic.

Static analytics over caller-supplied, already-admitted long-only weights. No I/O, no provider
access, no valuation or market data acquisition.

Conventions (pinned by ``tests/test_portfolio_concentration_v1.py``; changing any needs a new
``CALCULATION_VERSION``):

* weights lie in [0, 1], at most 18 decimals, and sum to 1 within 1E-12 (the tolerated residual
  is renormalised); cash must be an explicit holding; short or levered books are out of scope;
* ``hhi = sum(w_i^2)`` (Herfindahl-Hirschman index), ``effective_n = 1 / hhi``,
  ``max_weight``, ``top_1/top_3/top_5`` = cumulative weight of the largest 1/3/5 holdings (all
  holdings when fewer), ``holdings`` = number of non-zero weights;
* with a target allocation (same asset ids, same validity rules): per-asset
  ``drift = weight - target``, ``total_absolute_drift = sum(|drift|)``,
  ``rebalance_turnover = total_absolute_drift / 2`` (one-way turnover needed to return to
  target, before costs), and the asset with the largest absolute drift (ties: smallest id);
  ``sum(drift) = 0`` exactly (checked on unrounded values only: the quantized per-asset values
  and ``total_absolute_drift`` may differ from their sums by up to assets x 5E-9);
* ``max_weight_asset`` and ``max_drift_asset`` are chosen on unrounded values, so two assets whose
  quantized values look equal may not tie; ``holdings`` counts any non-zero weight even when its
  quantized value is 0;
* ties in ordering are broken by asset id so results never depend on input order.

Numeric policy: ``Decimal`` only, explicit arithmetic context (precision 60, traps on), results
quantized to 8 decimals (ROUND_HALF_EVEN) before hashing. Research analytics only; never an
executable authority and never a rebalancing instruction.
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

CALCULATION_VERSION = "portfolio-concentration-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_WEIGHT_TOLERANCE = Decimal("1E-12")
_IDENTITY_TOLERANCE = Decimal("1E-40")
_MAX_HOLDINGS = 10_000
_MAX_DECIMALS = 18
_SLUG = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class ConcentrationError(ValueError):
    """Malformed request; the message is a stable code."""


@dataclass(frozen=True, slots=True)
class HoldingWeightV1:
    asset_id: str
    weight: Decimal


@dataclass(frozen=True, slots=True)
class DriftV1:
    asset_id: str
    weight: Decimal
    target_weight: Decimal
    drift: Decimal


@dataclass(frozen=True, slots=True)
class ConcentrationV1:
    calculation_version: str
    holdings: int
    hhi: Decimal
    effective_n: Decimal
    max_weight: Decimal
    max_weight_asset: str
    top_1: Decimal
    top_3: Decimal
    top_5: Decimal
    drift: tuple[DriftV1, ...] | None
    total_absolute_drift: Decimal | None
    rebalance_turnover: Decimal | None
    max_drift_asset: str | None
    input_hash: str
    result_hash: str


def _canonical(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(quantized) if quantized.is_zero() else quantized


def _validated(items: Sequence[HoldingWeightV1], name: str) -> list[tuple[str, Decimal]]:
    if not isinstance(items, (tuple, list)) or not items or len(items) > _MAX_HOLDINGS:
        raise ConcentrationError(f"{name}_required")
    rows: list[tuple[str, Decimal]] = []
    seen: set[str] = set()
    for item in sorted(items, key=lambda h: str(getattr(h, "asset_id", ""))):
        if not isinstance(item, HoldingWeightV1) or not isinstance(item.asset_id, str) or not _SLUG.match(item.asset_id):
            raise ConcentrationError(f"{name}_invalid")
        if item.asset_id in seen:
            raise ConcentrationError(f"{name}_asset_duplicate")
        seen.add(item.asset_id)
        w = item.weight
        if not isinstance(w, Decimal) or isinstance(w, bool) or not w.is_finite():
            raise ConcentrationError(f"{name}_weight_invalid")
        if w < _ZERO or w > _ONE:
            raise ConcentrationError(f"{name}_weight_out_of_range")
        if int(w.as_tuple().exponent) < -_MAX_DECIMALS:  # type: ignore[arg-type]
            raise ConcentrationError(f"{name}_weight_precision_unsupported")
        rows.append((item.asset_id, w))
    return rows


def _normalised(rows: list[tuple[str, Decimal]], name: str) -> list[tuple[str, Decimal]]:
    total = sum((w for _, w in rows), _ZERO)
    if abs(total - _ONE) > _WEIGHT_TOLERANCE:
        raise ConcentrationError(f"{name}_weights_must_sum_to_one")
    return [(i, w / total) for i, w in rows]


def compute_concentration_v1(
    holdings: Sequence[HoldingWeightV1], target: Sequence[HoldingWeightV1] | None = None,
) -> ConcentrationV1:
    """Concentration (and optional drift) analytics; raises ``ConcentrationError`` on bad input."""
    held = _validated(holdings, "holdings")
    tgt = _validated(target, "target") if target is not None else None
    if tgt is not None and [i for i, _ in held] != [i for i, _ in tgt]:
        raise ConcentrationError("target_assets_must_match_holdings")
    with localcontext(_ARITH):
        try:
            weights = _normalised(held, "holdings")
            hhi = sum((w * w for _, w in weights), _ZERO)
            ranked = sorted(weights, key=lambda iw: (-iw[1], iw[0]))
            cum = [sum((w for _, w in ranked[:n]), _ZERO) for n in (1, 3, 5)]
            drift_rows: tuple[DriftV1, ...] | None = None
            total_abs: Decimal | None = None
            turnover: Decimal | None = None
            max_drift_asset: str | None = None
            if tgt is not None:
                targets = _normalised(tgt, "target")
                raw = [(i, w, t, w - t) for (i, w), (_, t) in zip(weights, targets, strict=True)]
                if abs(sum((d for _, _, _, d in raw), _ZERO)) > _IDENTITY_TOLERANCE:
                    raise ConcentrationError("drift_identity_violated")
                abs_total = sum((abs(d) for _, _, _, d in raw), _ZERO)
                total_abs, turnover = _q(abs_total), _q(abs_total / 2)
                max_drift_asset = min(raw, key=lambda r: (-abs(r[3]), r[0]))[0]
                drift_rows = tuple(DriftV1(i, _q(w), _q(t), _q(d)) for i, w, t, d in raw)
            result = (
                len(weights) - sum(1 for _, w in weights if w.is_zero()), _q(hhi), _q(_ONE / hhi),
                _q(ranked[0][1]), ranked[0][0], _q(cum[0]), _q(cum[1]), _q(cum[2]),
            )
        except ArithmeticError:
            raise ConcentrationError("arithmetic_invalid") from None
        input_hash = identity_hash_v1({
            "kind": "portfolio_concentration_input_v1",
            "holdings": [{"id": i, "w": _canonical(w)} for i, w in held],
            "target": None if tgt is None else [{"id": i, "w": _canonical(w)} for i, w in tgt],
        })
        n_hold, hhi_q, eff_q, max_q, max_id, t1, t3, t5 = result
        result_hash = identity_hash_v1({
            "kind": "portfolio_concentration_v1", "calculation_version": CALCULATION_VERSION, "input_hash": input_hash,
            "holdings": n_hold, "hhi": _canonical(hhi_q), "effective_n": _canonical(eff_q), "max_weight": _canonical(max_q),
            "max_weight_asset": max_id, "top": [_canonical(t1), _canonical(t3), _canonical(t5)],
            "drift": None if drift_rows is None else [
                {"id": d.asset_id, "w": _canonical(d.weight), "t": _canonical(d.target_weight), "d": _canonical(d.drift)}
                for d in drift_rows
            ],
            "total_absolute_drift": _canonical(total_abs), "rebalance_turnover": _canonical(turnover),
            "max_drift_asset": max_drift_asset,
        })
    return ConcentrationV1(
        CALCULATION_VERSION, n_hold, hhi_q, eff_q, max_q, max_id, t1, t3, t5,
        drift_rows, total_abs, turnover, max_drift_asset, input_hash, result_hash,
    )
