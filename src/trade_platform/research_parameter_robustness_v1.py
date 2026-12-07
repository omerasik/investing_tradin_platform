"""Development-only parameter-neighbourhood robustness over recorded Decimal metrics.

``RESEARCH_ONLY``. For a declared :class:`ParameterSpaceV1` and one recorded metric
per evaluated grid point (exact Decimal text, supplied by the caller from existing
gross development results), this reports how each point's metric compares with its
axis-adjacent neighbours along every ordered (INTEGER/DECIMAL) axis. It describes
local sensitivity only.

Fail closed, nothing chosen here
--------------------------------
* No threshold, tolerance, "robust" verdict, ranking or selection is produced or
  defaulted; any acceptance rule is an owner decision made elsewhere.
* A neighbour with no recorded metric is counted as ``missing``, never dropped or
  imputed, and the point's ``complete`` flag says so.
* CATEGORICAL axes have no declared order and are listed as unassessed.
* Metrics must be finite Decimal text (never float/bool); each is quantized to
  1e-18 before any arithmetic or hashing. No holdout, fee, spread, slippage or
  funding data is read; the result is gross, never net, never promotable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from typing import Any

from .strategy_lab_study_v1 import (
    ParameterDomainV1,
    ParameterKindV1,
    ParameterSpaceV1,
    identity_hash_v1,
)

QUANTUM_V1 = Decimal("1e-18")
CLAIM_V1 = "DEVELOPMENT_PARAMETER_NEIGHBOURHOOD_DESCRIPTION_NOT_VALIDATED"
MAX_POINTS_V1 = 1_000_000


class ParameterRobustnessErrorV1(ValueError):
    """The inputs are malformed or ambiguous; nothing is reported."""


def _quantize(raw: object, name: str) -> Decimal:
    if not isinstance(raw, str) or len(raw) > 256:
        raise ParameterRobustnessErrorV1(f"{name}_must_be_decimal_text")
    try:
        value = Decimal(raw)
    except InvalidOperation as error:
        raise ParameterRobustnessErrorV1(f"{name}_unparseable") from error
    if not value.is_finite():
        raise ParameterRobustnessErrorV1(f"{name}_not_finite")
    with localcontext() as ctx:
        ctx.prec = 1100
        if abs(value) > Decimal("1e100"):
            raise ParameterRobustnessErrorV1(f"{name}_out_of_range")
        return value.quantize(QUANTUM_V1, rounding=ROUND_HALF_EVEN)


def _text(value: Decimal) -> str:
    with localcontext() as ctx:
        ctx.prec = 1100
        return format(value.quantize(QUANTUM_V1), "f")


def _sign(value: Decimal) -> int:
    return (value > 0) - (value < 0)


def _median(values: Sequence[Decimal]) -> Decimal:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    with localcontext() as ctx:
        ctx.prec = 1100
        return ((ordered[mid - 1] + ordered[mid]) / 2).quantize(QUANTUM_V1, rounding=ROUND_HALF_EVEN)


def _ordered_axis(domain: ParameterDomainV1) -> list[str]:
    """Domain values in ascending numeric order (declared order may differ)."""
    return sorted(domain.values, key=Decimal)


@dataclass(frozen=True, slots=True)
class PointNeighbourhoodV1:
    space_index: int
    parameters: dict[str, str]
    metric: str
    neighbour_count: int
    missing_neighbour_count: int
    complete: bool
    same_sign_neighbour_count: int
    neighbour_min: str | None
    neighbour_median: str | None
    neighbour_max: str | None
    worst_neighbour_minus_point: str | None


@dataclass(frozen=True, slots=True)
class ParameterRobustnessV1:
    metric_name: str
    assessed_axes: list[str]
    unassessed_axes: list[str]
    points: list[PointNeighbourhoodV1]
    unrecorded_point_count: int
    planned_point_count: int
    identity_hash: str
    claim: str = CLAIM_V1
    cost_mode: str = "GROSS_NON_PROMOTABLE"
    verdict: str = "NONE_NO_THRESHOLD_APPROVED"
    net_profitability: str = "UNAVAILABLE"
    holdout_data: str = "NOT_READ"

    def payload(self) -> dict[str, Any]:
        return {
            "metric_name": self.metric_name, "assessed_axes": self.assessed_axes,
            "unassessed_axes": self.unassessed_axes,
            "planned_point_count": self.planned_point_count,
            "unrecorded_point_count": self.unrecorded_point_count,
            "claim": self.claim, "cost_mode": self.cost_mode, "verdict": self.verdict,
            "points": [
                {"space_index": p.space_index, "parameters": p.parameters, "metric": p.metric,
                 "neighbour_count": p.neighbour_count,
                 "missing_neighbour_count": p.missing_neighbour_count, "complete": p.complete,
                 "same_sign_neighbour_count": p.same_sign_neighbour_count,
                 "neighbour_min": p.neighbour_min, "neighbour_median": p.neighbour_median,
                 "neighbour_max": p.neighbour_max,
                 "worst_neighbour_minus_point": p.worst_neighbour_minus_point}
                for p in self.points],
        }


def parameter_robustness_v1(*, space: ParameterSpaceV1, metric_name: str,
                            metrics_by_space_index: Mapping[int, str]) -> ParameterRobustnessV1:
    """Describe each recorded point against its axis-adjacent neighbours.

    ``metrics_by_space_index`` maps a space index to a recorded metric (Decimal
    text). Indices outside the space, duplicates (impossible in a mapping) and
    non-text metrics are refused. Points without a record are reported as missing
    neighbours of whoever borders them.
    """
    if not isinstance(space, ParameterSpaceV1):
        raise ParameterRobustnessErrorV1("space_must_be_parameter_space")
    if not isinstance(metric_name, str) or not metric_name or metric_name != metric_name.strip():
        raise ParameterRobustnessErrorV1("metric_name_required")
    if not isinstance(metrics_by_space_index, Mapping):
        raise ParameterRobustnessErrorV1("metrics_must_be_mapping")
    planned = space.cardinality
    if planned > MAX_POINTS_V1:
        raise ParameterRobustnessErrorV1("space_too_large")
    metrics: dict[int, Decimal] = {}
    for index, raw in metrics_by_space_index.items():
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < planned:
            raise ParameterRobustnessErrorV1("space_index_outside_space")
        metrics[index] = _quantize(raw, f"metric_{index}")

    domains = space.domains
    assessed = [d for d in domains if d.kind is not ParameterKindV1.CATEGORICAL]
    unassessed = [d.name for d in domains if d.kind is ParameterKindV1.CATEGORICAL]
    axis_order = {d.name: _ordered_axis(d) for d in assessed}

    points: list[PointNeighbourhoodV1] = []
    for index in sorted(metrics):
        point = space.point_at(index)
        value = metrics[index]
        neighbour_values: list[Decimal] = []
        missing = 0
        count = 0
        for domain in assessed:
            order = axis_order[domain.name]
            pos = order.index(point[domain.name])
            for step in (-1, 1):
                if not 0 <= pos + step < len(order):
                    continue  # grid edge: no neighbour exists on this side
                neighbour = dict(point)
                neighbour[domain.name] = order[pos + step]
                count += 1
                found = metrics.get(space.index_of(neighbour))
                if found is None:
                    missing += 1
                else:
                    neighbour_values.append(found)
        with localcontext() as ctx:
            ctx.prec = 1100
            worst = (_text(min(neighbour_values) - value) if neighbour_values else None)
        points.append(PointNeighbourhoodV1(
            space_index=index, parameters=point, metric=_text(value), neighbour_count=count,
            missing_neighbour_count=missing, complete=missing == 0 and count > 0,
            same_sign_neighbour_count=sum(1 for n in neighbour_values if _sign(n) == _sign(value)),
            neighbour_min=_text(min(neighbour_values)) if neighbour_values else None,
            neighbour_median=_text(_median(neighbour_values)) if neighbour_values else None,
            neighbour_max=_text(max(neighbour_values)) if neighbour_values else None,
            worst_neighbour_minus_point=worst))

    result = ParameterRobustnessV1(
        metric_name=metric_name, assessed_axes=[d.name for d in assessed],
        unassessed_axes=unassessed, points=points,
        unrecorded_point_count=planned - len(metrics), planned_point_count=planned,
        identity_hash="")
    digest = identity_hash_v1({"space": space.payload(), "result": result.payload()})
    return ParameterRobustnessV1(
        metric_name=result.metric_name, assessed_axes=result.assessed_axes,
        unassessed_axes=result.unassessed_axes, points=result.points,
        unrecorded_point_count=result.unrecorded_point_count,
        planned_point_count=result.planned_point_count, identity_hash=digest)


__all__ = ["ParameterRobustnessErrorV1", "ParameterRobustnessV1", "PointNeighbourhoodV1",
           "parameter_robustness_v1"]
