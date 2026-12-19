"""Portfolio risk-contribution analytics v1 -- pure, offline, deterministic.

Decomposes the volatility of a long-only, fully invested portfolio into per-asset marginal and
component contributions from caller-supplied, already-admitted, period-aligned return series. No
I/O, no provider access, no market data acquisition.

Conventions (pinned by ``tests/test_risk_contribution_v1.py``; changing any needs a new
``CALCULATION_VERSION``):

* periodic simple returns, each in (-1, 1000], at most 30 digits / 18 decimals, identical strictly
  increasing period dates for every asset; at least 2 observations;
* **population** estimators (ddof = 0) for every variance and covariance (the same convention as
  ``benchmark_analytics_v1``); ``periods_per_year`` is supplied by the caller and volatility is
  annualized by ``sqrt(periods_per_year)``;
* weights lie in [0, 1] with at most 18 decimals and sum to 1 within 1E-12 (the tolerated residual
  is renormalised so the identity below holds on the weights used); short or levered books and an
  implicit cash leg are out of scope for v1 -- cash must be an explicit asset;
* ``sigma_p = sqrt(w' S w)``; marginal contribution ``MCR_i = (S w)_i / sigma_p``;
  component contribution ``CTR_i = w_i * MCR_i``; percentage contribution ``CTR_i / sigma_p``.
  ``sum(CTR_i) = sigma_p`` and ``sum(pct_i) = 1`` exactly (checked on unrounded values, refused
  otherwise); a negative contribution (diversifier) is legitimate and reported as is;
* diversification ratio = ``sum(w_i * sigma_i) / sigma_p``;
* a portfolio with zero variance, a volatility that quantizes to zero at 8 decimals, or too few
  observations is UNAVAILABLE with a stable reason -- never zero, never defaulted;
* the identities hold on unrounded values; the *quantized* percentages / component contributions
  may differ from 1 / ``sigma_p`` by up to ``assets * 5E-9``;
* work is bounded: ``assets * observations <= 2E6`` and ``assets**2 * observations <= 2E8``.

Numeric policy: ``Decimal`` only, explicit arithmetic context (precision 60, traps on), results
quantized to 8 decimals (ROUND_HALF_EVEN) before hashing. Research analytics only; never an
executable authority.
"""

from __future__ import annotations

import re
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

CALCULATION_VERSION = "risk-contribution-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_WEIGHT_TOLERANCE = Decimal("1E-12")
_IDENTITY_TOLERANCE = Decimal("1E-30")
_MAX_RETURN = Decimal(1000)
_MAX_ASSETS = 500
_MAX_OBSERVATIONS = 100_000
_MAX_PERIODS_PER_YEAR = 366 * 24 * 60
_MAX_CELLS = 2_000_000
_MAX_WORK = 200_000_000
_CONSTANT_TOLERANCE = Decimal("1E-45")
_MAX_DIGITS = 30
_MAX_DECIMALS = 18
_SLUG = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class RiskContributionError(ValueError):
    """Malformed request (never raised for merely unavailable metrics)."""


class _BelowResolutionError(Exception):
    pass


class ReasonV1(StrEnum):
    INSUFFICIENT_OBSERVATIONS = "INSUFFICIENT_OBSERVATIONS"
    ZERO_PORTFOLIO_VARIANCE = "ZERO_PORTFOLIO_VARIANCE"
    VOLATILITY_BELOW_RESOLUTION = "VOLATILITY_BELOW_RESOLUTION"
    ARITHMETIC_INVALID = "ARITHMETIC_INVALID"


@dataclass(frozen=True, slots=True)
class AssetSeriesV1:
    asset_id: str
    weight: Decimal
    returns: tuple[tuple[date, Decimal], ...]


@dataclass(frozen=True, slots=True)
class AssetContributionV1:
    asset_id: str
    weight: Decimal
    standalone_volatility_annualized: Decimal
    marginal_contribution_annualized: Decimal
    component_contribution_annualized: Decimal
    percentage_contribution: Decimal


@dataclass(frozen=True, slots=True)
class RiskContributionResultV1:
    observations: int
    periods_per_year: int
    calculation_version: str
    input_hash: str
    portfolio_volatility_annualized: Decimal | None
    diversification_ratio: Decimal | None
    reason: ReasonV1 | None
    assets: tuple[AssetContributionV1, ...]
    result_hash: str


def _canonical(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return "0" if value.is_zero() else format(_ARITH.normalize(value), "f")


def _q(value: Decimal) -> Decimal:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(quantized) if quantized.is_zero() else quantized


def _decimal_ok(value: object, *, low: Decimal, high: Decimal, low_inclusive: bool) -> bool:
    if not isinstance(value, Decimal) or isinstance(value, bool) or not value.is_finite():
        return False
    return not (value < low or (value == low and not low_inclusive) or value > high)


def _validated(assets: Sequence[AssetSeriesV1]) -> list[tuple[str, Decimal, tuple[date, ...], tuple[Decimal, ...]]]:
    if not isinstance(assets, (tuple, list)) or not assets or len(assets) > _MAX_ASSETS:
        raise RiskContributionError("assets_required")
    rows: list[tuple[str, Decimal, tuple[date, ...], tuple[Decimal, ...]]] = []
    seen: set[str] = set()
    for asset in sorted(assets, key=lambda a: str(getattr(a, "asset_id", ""))):
        if not isinstance(asset, AssetSeriesV1) or not isinstance(asset.asset_id, str) or not _SLUG.match(asset.asset_id):
            raise RiskContributionError("asset_invalid")
        if asset.asset_id in seen:
            raise RiskContributionError("asset_id_duplicate")
        seen.add(asset.asset_id)
        if not _decimal_ok(asset.weight, low=_ZERO, high=_ONE, low_inclusive=True):
            raise RiskContributionError("weight_invalid")
        if int(asset.weight.as_tuple().exponent) < -_MAX_DECIMALS:  # type: ignore[arg-type]
            raise RiskContributionError("weight_precision_unsupported")
        series = asset.returns
        if not isinstance(series, (tuple, list)) or not series:
            raise RiskContributionError("returns_required")
        if len(series) > _MAX_OBSERVATIONS:
            raise RiskContributionError("returns_too_long")
        dates: list[date] = []
        values: list[Decimal] = []
        for item in series:
            if not (isinstance(item, tuple) and len(item) == 2):
                raise RiskContributionError("return_entry_malformed")
            when, value = item
            if not isinstance(when, date) or hasattr(when, "hour"):
                raise RiskContributionError("period_must_be_a_date")
            if dates and when <= dates[-1]:
                raise RiskContributionError("periods_must_strictly_increase")
            if not _decimal_ok(value, low=Decimal(-1), high=_MAX_RETURN, low_inclusive=False):
                raise RiskContributionError("return_invalid")
            parts = value.as_tuple()
            if len(parts.digits) > _MAX_DIGITS or int(parts.exponent) < -_MAX_DECIMALS:  # type: ignore[arg-type]
                raise RiskContributionError("return_precision_unsupported")
            dates.append(when)
            values.append(value)
        rows.append((asset.asset_id, asset.weight, tuple(dates), tuple(values)))
    if any(r[2] != rows[0][2] for r in rows):
        raise RiskContributionError("periods_must_align_across_assets")
    cells = len(rows) * len(rows[0][3])
    if cells > _MAX_CELLS or cells * len(rows) > _MAX_WORK:
        raise RiskContributionError("problem_too_large")
    return rows


def compute_risk_contribution_v1(assets: Sequence[AssetSeriesV1], *, periods_per_year: int) -> RiskContributionResultV1:
    """Volatility decomposition; raises ``RiskContributionError`` on malformed input."""
    if not isinstance(periods_per_year, int) or isinstance(periods_per_year, bool) or not 1 <= periods_per_year <= _MAX_PERIODS_PER_YEAR:
        raise RiskContributionError("periods_per_year_invalid")
    rows = _validated(assets)
    n = len(rows[0][3])
    with localcontext(_ARITH):
        weight_sum = sum((r[1] for r in rows), _ZERO)
        if abs(weight_sum - _ONE) > _WEIGHT_TOLERANCE:
            raise RiskContributionError("weights_must_sum_to_one")
        input_hash = identity_hash_v1({
            "kind": "risk_contribution_input_v1",
            "periods_per_year": periods_per_year,
            "periods": [d.isoformat() for d in rows[0][2]],
            "assets": [{"id": i, "w": _canonical(w), "r": [_canonical(x) for x in vals]} for i, w, _, vals in rows],
        })
        reason: ReasonV1 | None = None
        port_vol: Decimal | None = None
        div_ratio: Decimal | None = None
        out: list[AssetContributionV1] = []
        if n < 2:
            reason = ReasonV1.INSUFFICIENT_OBSERVATIONS
        else:
            try:
                weights = [r[1] / weight_sum for r in rows]
                nn = Decimal(n)
                means = [sum(r[3], _ZERO) / nn for r in rows]
                dev = [[x - means[k] for x in r[3]] for k, r in enumerate(rows)]
                m = len(rows)
                cov = [[_ZERO] * m for _ in range(m)]
                for i in range(m):
                    for j in range(i, m):
                        cov[i][j] = cov[j][i] = sum((a * b for a, b in zip(dev[i], dev[j], strict=True)), _ZERO) / nn
                sigma_w = [sum((cov[i][j] * weights[j] for j in range(m)), _ZERO) for i in range(m)]
                variance = sum((weights[i] * sigma_w[i] for i in range(m)), _ZERO)
                port_series = [sum((weights[k] * rows[k][3][t] for k in range(m)), _ZERO) for t in range(n)]
                if max(port_series) - min(port_series) <= _CONSTANT_TOLERANCE:
                    reason = ReasonV1.ZERO_PORTFOLIO_VARIANCE
                elif variance <= _ZERO:
                    reason = ReasonV1.ARITHMETIC_INVALID
                else:
                    sigma = variance.sqrt()
                    annual = Decimal(periods_per_year).sqrt()
                    mcr = [sw / sigma for sw in sigma_w]
                    ctr = [weights[i] * mcr[i] for i in range(m)]
                    if abs(sum(ctr, _ZERO) - sigma) > _IDENTITY_TOLERANCE:
                        raise RiskContributionError("risk_identity_violated")
                    vols = [cov[i][i].sqrt() for i in range(m)]
                    port_vol = _q(sigma * annual)
                    if port_vol.is_zero():
                        raise _BelowResolutionError
                    div_ratio = _q(sum((weights[i] * vols[i] for i in range(m)), _ZERO) / sigma)
                    out = [
                        AssetContributionV1(
                            rows[i][0], _q(weights[i]), _q(vols[i] * annual), _q(mcr[i] * annual),
                            _q(ctr[i] * annual), _q(ctr[i] / sigma),
                        )
                        for i in range(m)
                    ]
            except _BelowResolutionError:
                reason = ReasonV1.VOLATILITY_BELOW_RESOLUTION
                port_vol = div_ratio = None
                out = []
            except ArithmeticError:
                reason = ReasonV1.ARITHMETIC_INVALID
                port_vol = div_ratio = None
                out = []
        result_hash = identity_hash_v1({
            "kind": "risk_contribution_result_v1", "calculation_version": CALCULATION_VERSION,
            "input_hash": input_hash, "observations": n, "periods_per_year": periods_per_year,
            "portfolio_volatility_annualized": _canonical(port_vol), "diversification_ratio": _canonical(div_ratio),
            "reason": reason.value if reason else None,
            "assets": [
                {"id": a.asset_id, "w": _canonical(a.weight), "vol": _canonical(a.standalone_volatility_annualized),
                 "mcr": _canonical(a.marginal_contribution_annualized),
                 "ctr": _canonical(a.component_contribution_annualized), "pct": _canonical(a.percentage_contribution)}
                for a in out
            ],
        })
    return RiskContributionResultV1(
        n, periods_per_year, CALCULATION_VERSION, input_hash, port_vol, div_ratio, reason, tuple(out), result_hash,
    )
