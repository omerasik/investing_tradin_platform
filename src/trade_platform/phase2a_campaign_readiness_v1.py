"""Phase 2A.1 -- first research campaign definition and its readiness (BTC/ETH/SOL, daily/swing).

``RESEARCH_ONLY``. Pure and offline: no network, no database, no file access, no
acquisition, no admission change, no economic assumption. It answers one question:

    *What stands between this repository and the first credible daily/swing
    research campaign, and which of those items are owner decisions?*

It composes existing authorities and redefines none of them:

* data sources and their blockers: :func:`market_data_source_admission_v1.build_continuous_coverage_plan_v1`;
* tiers and claim ceilings: :mod:`evidence_tier_authority_v1` (professional validation stays bound to T3/T4);
* the holdout boundary: :data:`strategy_lab_study_v1.UNTOUCHED_HOLDOUT_BOUNDARY_V1`;
* the Strategy SDK exact-arithmetic window bound (``strategy_sdk_v1._MAX_EXACT_WINDOW``), read only;
* cost evidence: :class:`research_account_fee_evidence_v1.AccountFeeAssessmentV1` (``UNAVAILABLE`` by default);
* preregistration gaps: the ``UNRESOLVED_*`` reasons of :mod:`open_to_open_preregistration_v1`.

The campaign
------------
Three stages, each with its own claim ceiling. Only the last may carry a performance
claim, and only after its own preregistration is authorized:

1. ``DESCRIPTIVE_T1`` -- real values without a defensible knowledge time: descriptive
   statistics, data quality, cost envelopes, hypothesis generation. No "it worked".
2. ``CONDITIONAL_T2`` -- venue event time plus an owner-declared OR-5 dissemination lag;
   conditional research and the preregistration of stage 3.
3. ``PROFESSIONAL_T4`` -- first-party forward capture; grows forward only.

The proposed family and benchmarks are *proposals*: every numeric value is listed under
``owner_decisions`` and is never a default. Nothing here can mark the campaign ready:
``ready`` is ``True`` only when no blocker remains, and blockers are derived from
evidence, never from a flag.

Storage feasibility uses the owner-reported Phase 2A-0 pilot measurement (one
BTCUSDT day of 1-minute OHLCV/mark/index/open-interest grew the database by
7,012,352 bytes). It is one measurement of one symbol-day, not a bound; it is used only
to show whether a path is plausibly feasible inside the conservative 400 MiB ceiling.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final

from . import strategy_sdk_v1 as sdk
from .market_data_source_admission_v1 import (
    UNIVERSE_SYMBOLS_V1,
    build_continuous_coverage_plan_v1,
)
from .open_to_open_preregistration_v1 import (
    UNRESOLVED_ADVERSE_EXIT_SHOCKS,
    UNRESOLVED_BOOTSTRAP,
    UNRESOLVED_COST_MODEL,
    UNRESOLVED_FEATURE_DECISION_TIMES,
    UNRESOLVED_MISSING_EXIT_STRESS,
    UNRESOLVED_MONTE_CARLO,
    UNRESOLVED_NEIGHBOR_STEPS,
    UNRESOLVED_NULL_CONTROL,
    UNRESOLVED_REAL_DATA_PROVENANCE,
    UNRESOLVED_STRATEGY_DEFINITION,
    UNRESOLVED_WALK_FORWARD_PROTOCOL,
)
from .research_account_fee_evidence_v1 import AccountFeeAssessmentV1
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

SCHEMA_VERSION_V1: Final = "phase2a-campaign-readiness-v1"
CAMPAIGN_ID_V1: Final = "p2a-c1-daily-swing-breakout-v1"

#: The development span: the documented pre-holdout dev year. The SDK refuses any study
#: window ending after 2026-08-18 (the last 2026-08-19 bar closes at the holdout boundary).
DEVELOPMENT_START_V1: Final = date(2025, 8, 20)
DEVELOPMENT_END_INCLUSIVE_V1: Final = date(2026, 8, 18)

#: Owner-reported Phase 2A-0 pilot (issue #341, 2026-12-13): one BTCUSDT UTC day.
PILOT_DATABASE_GROWTH_BYTES_PER_SYMBOL_DAY_V1: Final = 7_012_352
PILOT_EXPORT_CATALOGUE_GROWTH_BYTES_V1: Final = 32_768
OPERATIONAL_STORAGE_CEILING_BYTES_V1: Final = 400 * 1024 * 1024
MINUTES_PER_DAY: Final = 1440

STAGE_DESCRIPTIVE_T1: Final = "DESCRIPTIVE_T1"
STAGE_CONDITIONAL_T2: Final = "CONDITIONAL_T2"
STAGE_PROFESSIONAL_T4: Final = "PROFESSIONAL_T4"

BLOCKER_ROLLING_STORAGE_INFEASIBLE: Final = "REST_1M_DATABASE_PATH_EXCEEDS_STORAGE_CEILING_FOR_DEV_SPAN"
BLOCKER_DAILY_BARS_MISSING: Final = "DAILY_LOOKBACKS_EXCEED_SDK_EXACT_WINDOW_ON_1M_BARS_NO_DAILY_BAR_AUTHORITY"
BLOCKER_FEES_UNVERIFIED: Final = "OR-6_VERIFIED_ACCOUNT_FEES_UNAVAILABLE_NET_RESULTS_BLOCKED"
BLOCKER_SLIPPAGE_UNAPPROVED: Final = "OR-6_SLIPPAGE_ENVELOPE_NOT_OWNER_APPROVED"
BLOCKER_FUNDING_UNMODELLED: Final = "PERPETUAL_FUNDING_NOT_IN_OPEN_TO_OPEN_RETURNS_MULTI_DAY_HOLDS_UNREALISTIC"
BLOCKER_FORWARD_HOST: Final = "NO_ALWAYS_ON_FIRST_PARTY_RECORDER_HOST_WITHIN_CURRENT_ZERO_COST_ARCHITECTURE"
BLOCKER_ARCHIVE_STORAGE_UNMEASURED: Final = "ARCHIVE_FRAME_STORAGE_NOT_MEASURED_ONE_DAY_PROBE_REQUIRED"
BLOCKER_SCOPED_WRITER: Final = "NO_SCOPED_DATABASE_WRITER_ACQUISITION_NEEDS_OWNER_CREDENTIAL"


class CampaignReadinessError(ValueError):
    """A request outside the campaign's fixed bounds."""


@dataclass(frozen=True, slots=True)
class OwnerDecisionV1:
    decision_id: str
    question: str
    proposal: str  # a proposal for the owner, never a default
    blocks: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"decision_id": self.decision_id, "question": self.question,
                "proposal": self.proposal, "blocks": list(self.blocks)}


def _days_inclusive(start: date, end: date) -> int:
    return (end - start).days + 1


def campaign_definition_v1() -> dict[str, Any]:
    """The proposed first campaign. Family/benchmark identities only; no numeric default."""
    return {
        "campaign_id": CAMPAIGN_ID_V1,
        "universe": list(UNIVERSE_SYMBOLS_V1),
        "instrument_kind": "BYBIT_LINEAR_PERPETUAL",
        "horizon": "DAILY_SWING_UTC_DAY_BARS",
        "development_span": {
            "start": DEVELOPMENT_START_V1.isoformat(),
            "end_inclusive": DEVELOPMENT_END_INCLUSIVE_V1.isoformat(),
        },
        "holdout_start": UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat(),
        "holdout_policy": "UNTOUCHED_NOT_OPENED_EVALUATED_OR_SUMMARIZED",
        "candidate_family": {
            "family": "breakout_channel",
            "reference_implementation": "strategy_sdk_v1.ChannelBreakoutV1 (1-minute bars; unchanged)",
            "daily_variant": "REQUIRES_DAILY_BAR_AUTHORITY_NOT_BUILT",
            "rule": "enter on a daily close beyond the prior entry-window channel; exit on the shorter exit-window channel",
        },
        "benchmarks": [
            {"benchmark": "BUY_AND_HOLD_SAME_INSTRUMENT_SAME_SPAN_SAME_COSTS", "role": "independent baseline"},
            {"benchmark": "ZERO_EXPOSURE", "role": "null control"},
        ],
        "validation": {
            "split": "CHRONOLOGICAL_PURGED_WALK_FORWARD (strategy_lab_splits_v1)",
            "in_sample_rankings": "SEARCH_NON_AUTHORITATIVE_KEPT_SEPARATE",
            "robustness": "research_parameter_robustness_v1 neighbourhood stability",
            "cost_stress": "gross, break-even cost per side, then the owner-approved OR-6 envelope",
            "stages": {
                STAGE_DESCRIPTIVE_T1: "descriptive and hypothesis generation only",
                STAGE_CONDITIONAL_T2: "conditional research; preregisters stage 3",
                STAGE_PROFESSIONAL_T4: "the only stage that may carry a performance claim",
            },
        },
    }


def storage_feasibility_v1(
    *, displayed_storage_bytes: int, symbols: int = len(UNIVERSE_SYMBOLS_V1),
    start: date = DEVELOPMENT_START_V1, end_inclusive: date = DEVELOPMENT_END_INCLUSIVE_V1,
) -> dict[str, Any]:
    """Whether the REST 1-minute database path fits the ceiling; integers only."""
    if displayed_storage_bytes < 0 or symbols < 1 or end_inclusive < start:
        raise CampaignReadinessError("storage_inputs_invalid")
    days = _days_inclusive(start, end_inclusive)
    per_day = PILOT_DATABASE_GROWTH_BYTES_PER_SYMBOL_DAY_V1 + PILOT_EXPORT_CATALOGUE_GROWTH_BYTES_V1
    required = per_day * days * symbols
    headroom = max(OPERATIONAL_STORAGE_CEILING_BYTES_V1 - displayed_storage_bytes, 0)
    return {
        "path": "BYBIT_REST_1M_SEALED_IN_DATABASE",
        "basis": "one owner-reported BTCUSDT pilot day; not a bound",
        "days": days,
        "symbols": symbols,
        "estimated_bytes": required,
        "headroom_bytes": headroom,
        "affordable_symbol_days": headroom // per_day,
        "feasible": required <= headroom,
    }


def sdk_window_feasibility_v1(lookback_days: Sequence[int]) -> dict[str, Any]:
    """Daily lookbacks expressed in 1-minute bars against the SDK's exact window bound."""
    if not lookback_days or any(day < 1 for day in lookback_days):
        raise CampaignReadinessError("lookback_days_invalid")
    bound = int(sdk._MAX_EXACT_WINDOW)
    bars = {str(day): day * MINUTES_PER_DAY for day in sorted(set(lookback_days))}
    return {
        "sdk_exact_window_bars": bound,
        "max_lookback_days_on_1m_bars": bound // MINUTES_PER_DAY,
        "lookback_bars_on_1m": bars,
        "feasible_on_1m_bars": all(value <= bound for value in bars.values()),
    }


def owner_decisions_v1() -> tuple[OwnerDecisionV1, ...]:
    return (
        OwnerDecisionV1("RIGHTS-ARCHIVE", "Confirm the Bybit public trade archive terms permit this private research use.",
                        "read the archive terms and confirm or refuse in writing", (STAGE_CONDITIONAL_T2,)),
        OwnerDecisionV1("OR-5", "Declare the T2 dissemination lag and sweep for archive event times.",
                        "the prepared baseline 2 s with the 5/30/60 s sweep", (STAGE_CONDITIONAL_T2,)),
        OwnerDecisionV1("TIMING-CONTRACT", "Register the archive source's T2 timing contract (ships as code).",
                        "register only after RIGHTS-ARCHIVE and OR-5", (STAGE_CONDITIONAL_T2,)),
        OwnerDecisionV1("DAILY-BARS", "Approve a daily (UTC-day) bar authority derived from verified 1-minute frames, "
                        "labelled platform-calculated, complete days only, no fill.",
                        "review a separate module and its tests before any daily study", (STAGE_DESCRIPTIVE_T1, STAGE_CONDITIONAL_T2)),
        OwnerDecisionV1("OR-6-FEES", "Provide verified Bybit maker/taker fees for the real account tier.",
                        "a dated fee-schedule screenshot or statement bound through research_account_fee_evidence_v1",
                        (STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4)),
        OwnerDecisionV1("OR-6-SLIPPAGE", "Approve or reject the prepared slippage envelope.",
                        "1 / 2.5 / 5 bps per side as stress scenarios, not a point estimate",
                        (STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4)),
        OwnerDecisionV1("FUNDING", "Decide how perpetual funding enters multi-day holds.",
                        "settled funding history (bybit_funding_history_v1) as a separate, sourced cost line",
                        (STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4)),
        OwnerDecisionV1("PREREGISTRATION", "Fix entry/exit windows, fold durations, embargo, seeds and stress magnitudes.",
                        "entry 20/55 days, exit 10/20 days; anchored folds, 30-day test step; embargo >= the longest window",
                        (STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4)),
        OwnerDecisionV1("FORWARD-CAPTURE", "Choose a zero-cost always-on host for first-party capture, or defer stage 3.",
                        "defer; no new infrastructure without a verified EUR 0 cost", (STAGE_PROFESSIONAL_T4,)),
        OwnerDecisionV1("SCOPED-WRITER", "Approve an insert-only acquisition database role and a fixed-argument job runner.",
                        "deploy/cloudrun/README.md section 8c design", (STAGE_DESCRIPTIVE_T1, STAGE_CONDITIONAL_T2)),
    )


def _sha(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_campaign_readiness_v1(
    *, as_of: date, displayed_storage_bytes: int, proposed_lookback_days: Sequence[int] = (10, 20, 55),
    fee_assessment: AccountFeeAssessmentV1 | None = None,
) -> dict[str, Any]:
    """Deterministic readiness report. ``ready`` is never set by a caller."""
    if DEVELOPMENT_END_INCLUSIVE_V1 + timedelta(days=1) >= UNTOUCHED_HOLDOUT_BOUNDARY_V1.date():
        raise CampaignReadinessError("development_span_reaches_the_holdout")  # pragma: no cover - constant guard
    coverage = build_continuous_coverage_plan_v1(
        as_of=as_of, request_start=DEVELOPMENT_START_V1, request_end=DEVELOPMENT_END_INCLUSIVE_V1,
    )
    storage = storage_feasibility_v1(displayed_storage_bytes=displayed_storage_bytes)
    windows = sdk_window_feasibility_v1(proposed_lookback_days)
    fees = fee_assessment or AccountFeeAssessmentV1()

    blockers: dict[str, set[str]] = {
        STAGE_DESCRIPTIVE_T1: {BLOCKER_SCOPED_WRITER},
        STAGE_CONDITIONAL_T2: {BLOCKER_FUNDING_UNMODELLED, BLOCKER_SLIPPAGE_UNAPPROVED,
                               BLOCKER_ARCHIVE_STORAGE_UNMEASURED},
        STAGE_PROFESSIONAL_T4: {BLOCKER_FORWARD_HOST, BLOCKER_FUNDING_UNMODELLED, BLOCKER_SLIPPAGE_UNAPPROVED,
                                UNRESOLVED_FEATURE_DECISION_TIMES},
    }
    if not storage["feasible"]:
        blockers[STAGE_DESCRIPTIVE_T1].add(BLOCKER_ROLLING_STORAGE_INFEASIBLE)
    if not windows["feasible_on_1m_bars"]:
        for stage in (STAGE_DESCRIPTIVE_T1, STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4):
            blockers[stage].add(BLOCKER_DAILY_BARS_MISSING)
    if fees.status != "AVAILABLE":
        blockers[STAGE_CONDITIONAL_T2].add(BLOCKER_FEES_UNVERIFIED)
        blockers[STAGE_PROFESSIONAL_T4].add(BLOCKER_FEES_UNVERIFIED)
    for symbol, plan in coverage["symbols"].items():
        for segment in plan["segments"]:
            for reason in segment["blockers"]:
                blockers[STAGE_CONDITIONAL_T2].add(f"{symbol}:{reason}")
        if plan.get("uncovered_blocker"):
            blockers[STAGE_CONDITIONAL_T2].add(f"{symbol}:{plan['uncovered_blocker']}")
        if plan.get("gaps"):
            blockers[STAGE_CONDITIONAL_T2].add(f"{symbol}:COVERAGE_GAPS")
    preregistration_gaps = sorted({
        UNRESOLVED_STRATEGY_DEFINITION, UNRESOLVED_COST_MODEL, UNRESOLVED_WALK_FORWARD_PROTOCOL,
        UNRESOLVED_NEIGHBOR_STEPS, UNRESOLVED_BOOTSTRAP, UNRESOLVED_MONTE_CARLO, UNRESOLVED_NULL_CONTROL,
        UNRESOLVED_ADVERSE_EXIT_SHOCKS, UNRESOLVED_MISSING_EXIT_STRESS, UNRESOLVED_REAL_DATA_PROVENANCE,
    })
    blockers[STAGE_PROFESSIONAL_T4].update(preregistration_gaps)

    stages = {stage: {"claim_ceiling": ceiling, "blockers": sorted(blockers[stage]), "ready": not blockers[stage]}
              for stage, ceiling in (
                  (STAGE_DESCRIPTIVE_T1, "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM"),
                  (STAGE_CONDITIONAL_T2, "CONDITIONAL_ON_DECLARED_LAG_NO_PROFESSIONAL_VERDICT"),
                  (STAGE_PROFESSIONAL_T4, "PROFESSIONAL_AFTER_AUTHORIZED_PREREGISTRATION"),
              )}
    body = {
        "schema_version": SCHEMA_VERSION_V1,
        "as_of": as_of.isoformat(),
        "campaign": campaign_definition_v1(),
        "coverage_plan_sha256": coverage["content_sha256"],
        "storage": storage,
        "sdk_windows": windows,
        "fees": {"status": fees.status, "owner_approval": fees.owner_approval},
        "stages": stages,
        "owner_decisions": [decision.as_dict() for decision in owner_decisions_v1()],
        "ready": all(stage["ready"] for stage in stages.values()),
    }
    return {**body, "content_sha256": _sha(body)}
