"""Transaction-cost SENSITIVITY of a recorded gross result over caller-supplied stress scenarios.

``RESEARCH_ONLY``. A thin, pure projection over
:func:`~trade_platform.research_cost_fragility_v1.cost_fragility_v1` (reused, not
duplicated): it restates how the recorded gross break-even headroom degrades
across a scenario set that the *caller* supplies.

Three cost categories are kept strictly apart in the output schema and are never
summed into one number:

* ``verified_exchange_fee`` -- ``UNVERIFIED`` always. This module accepts no fee
  input; a verified fee schedule needs an owner-provided account statement.
* ``hypothetical_slippage_stress`` -- the caller's scenarios, each typed
  ``HYPOTHETICAL_STRESS_SCENARIO``. Never a verified fee, never an estimate of
  real cost, never approved (OR-6 owner gate).
* ``published_funding`` -- ``UNAVAILABLE`` (F3 forward funding is a separate,
  not-yet-evidenced path; nothing is modelled here).

No default scenarios exist: the OR-6 1 / 2.5 / 5 bps grid is an unapproved
proposal and is deliberately NOT applied here. With no scenarios the result is
``UNAVAILABLE`` with ``MISSING_COST_ASSUMPTIONS_OR_6``. Also ``UNAVAILABLE`` (stable
reason codes) when the gross baseline is not an established, pre-holdout, Decimal
authoritative, unfunded ``GROSS_NON_PROMOTABLE`` result, or a scenario is malformed.

Emitted: signed bps remainders and ABOVE/EQUAL/BELOW relations only. No net P&L,
verdict, rank, score, p-value or profitability claim. Everything stays
``GROSS_NON_PROMOTABLE``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .research_cost_fragility_v1 import STUDY_BOUND_SOURCE_V1, cost_fragility_v1
from .strategy_lab_policies_v1 import SlippageScenarioV1, StrategyLabPolicyError
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "research-cost-sensitivity-v1"
STATUS_AVAILABLE: Final = "AVAILABLE"
STATUS_UNAVAILABLE: Final = "UNAVAILABLE"
SCENARIO_TYPE_V1: Final = "HYPOTHETICAL_STRESS_SCENARIO"
CATEGORY_VERIFIED_FEE: Final = "VERIFIED_EXCHANGE_FEE"
CATEGORY_SLIPPAGE_STRESS: Final = "HYPOTHETICAL_SLIPPAGE_STRESS"
CATEGORY_FUNDING: Final = "PUBLISHED_FUNDING"
REASON_MISSING_ASSUMPTIONS: Final = "MISSING_COST_ASSUMPTIONS_OR_6"
REASON_SCENARIO_INVALID: Final = "SCENARIO_INVALID"
REASON_SCENARIO_DUPLICATE: Final = "DUPLICATE_SCENARIO_NAME"
REASON_NEGATIVE_COST: Final = "SCENARIO_COST_NEGATIVE"
REASON_BASELINE_UNAVAILABLE: Final = "GROSS_BASELINE_UNAVAILABLE"
CLAIM_STATEMENT_V1: Final = "no profitability claim"


@dataclass(frozen=True, slots=True)
class CostSensitivityV1:
    payload: Mapping[str, Any]
    content_hash: str

    @property
    def status(self) -> str:
        return str(self.payload["status"])


def _categories(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        CATEGORY_VERIFIED_FEE: {"status": "UNVERIFIED", "bps_per_side": None,
                                "reason": "OWNER_STATEMENT_REQUIRED_NO_VERIFIED_FEE_SCHEDULE"},
        CATEGORY_SLIPPAGE_STRESS: {"scenario_type": SCENARIO_TYPE_V1, "scenarios": rows},
        CATEGORY_FUNDING: {"status": "UNAVAILABLE", "reason": "F3_FORWARD_FUNDING_NOT_EVIDENCED_HERE",
                           "bps_per_side": None},
    }


def _finish(status: str, reasons: list[str], rows: list[dict[str, Any]],
            threshold: str | None) -> CostSensitivityV1:
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION_V1, "status": status, "reason_codes": sorted(set(reasons)),
        "labels": ["RESEARCH_ONLY", "GROSS_NON_PROMOTABLE", "REVIEW_ONLY"],
        "claim_statement": CLAIM_STATEMENT_V1,
        "gross_break_even_bps_per_side": threshold,
        "categories": _categories(rows),
        "net_profitability": "UNAVAILABLE",
        "defaults_applied": False,
    }
    return CostSensitivityV1(payload, identity_hash_v1(payload))


def build_cost_sensitivity_v1(*, baseline: Mapping[str, Any], search: Mapping[str, Any],
                              lag_micros: int | None, before_holdout: bool | None,
                              selection_established: bool,
                              scenarios: Sequence[SlippageScenarioV1]) -> CostSensitivityV1:
    """Degrade a recorded gross headroom across the caller's hypothetical stress scenarios."""
    if not scenarios:
        return _finish(STATUS_UNAVAILABLE, [REASON_MISSING_ASSUMPTIONS], [], None)
    reasons: list[str] = []
    seen: set[str] = set()
    accepted: list[dict[str, Any]] = []
    for item in scenarios:
        if not isinstance(item, SlippageScenarioV1):
            reasons.append(REASON_SCENARIO_INVALID)
            continue
        try:
            cost = Decimal(item.cost_bps_per_side)
        except InvalidOperation:
            reasons.append(REASON_SCENARIO_INVALID)
            continue
        if cost < 0:
            reasons.append(REASON_NEGATIVE_COST)
        elif item.name in seen:
            reasons.append(REASON_SCENARIO_DUPLICATE)
        else:
            seen.add(item.name)
            accepted.append(item.payload())
    if reasons:
        return _finish(STATUS_UNAVAILABLE, reasons, [], None)
    try:
        fragility = cost_fragility_v1(
            baseline=baseline, search=search, lag_micros=lag_micros,
            cost_policy={"slippage_scenarios": accepted}, before_holdout=before_holdout,
            selection_established=selection_established)
    except (StrategyLabPolicyError, TypeError, ValueError):
        return _finish(STATUS_UNAVAILABLE, [REASON_BASELINE_UNAVAILABLE], [], None)
    if fragility.status == "UNAVAILABLE":
        gating = [r for r in fragility.reasons if r not in _NON_GATING]
        return _finish(STATUS_UNAVAILABLE, [REASON_BASELINE_UNAVAILABLE, *gating], [], None)
    rows: list[dict[str, Any]] = [{"name": s.name, "cost_bps_per_side": s.cost_bps_per_side, "rationale": s.rationale,
             "scenario_type": SCENARIO_TYPE_V1, "approved": False,
             "remaining_gross_bps_per_side": s.remaining_bps_per_side, "relation": s.relation}
            for s in fragility.scenarios if s.source == STUDY_BOUND_SOURCE_V1]
    rows.sort(key=lambda r: str(r["name"]))
    return _finish(STATUS_AVAILABLE, [], rows, fragility.threshold_bps_per_side)


# Informational reasons cost_fragility always appends; they are not baseline failures.
_NON_GATING: Final = frozenset({
    "MISSING_VERIFIED_ACCOUNT_FEES", "ACCOUNT_FEES_NOT_VERIFIED_BY_THIS_PROJECTION",
    "MISSING_VERIFIED_ACTUAL_ACCOUNT_FEE_EVIDENCE", "MISSING_EXACT_ACCOUNT_VENUE_PRODUCT_VIP_CONTEXT",
    "MISSING_FEE_PERIOD_BINDING", "SPREAD_IS_DIAGNOSTIC_NEVER_A_SLIPPAGE_MODEL",
    "SCENARIO_REMAINDER_EXCLUDES_FEES_SPREAD_AND_FUNDING"})

__all__ = [
    "CATEGORY_FUNDING", "CATEGORY_SLIPPAGE_STRESS", "CATEGORY_VERIFIED_FEE", "CLAIM_STATEMENT_V1",
    "REASON_MISSING_ASSUMPTIONS", "SCENARIO_TYPE_V1", "SCHEMA_VERSION_V1", "STATUS_AVAILABLE",
    "STATUS_UNAVAILABLE", "CostSensitivityV1", "build_cost_sensitivity_v1",
]
