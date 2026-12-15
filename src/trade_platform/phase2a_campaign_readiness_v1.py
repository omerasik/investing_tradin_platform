"""Phase 2A.1 -- first research campaign definition and its offline blocker inventory.

``RESEARCH_ONLY``. Pure and offline: no network, no database, no file access, no
acquisition, no admission change, no economic assumption. It answers one question:

    *What stands between this repository and the first credible daily/swing
    research campaign (BTC/ETH/SOL), and which of those items are owner decisions?*

An inventory, not a gate
------------------------
:func:`build_campaign_blocker_inventory_v1` lists the blockers it can *see*. It is
not an executable readiness gate and grants nothing: the report carries
``execution_authority = NONE`` and no ``ready`` flag. An empty list would mean only
"no blocker known to this inventory"; every execution path keeps its own gates
(source admission, evidence tiers, the study registry, the holdout gate). Today no
stage list can be empty, because the daily-bar authority is a structural
prerequisite of a daily/swing campaign and does not exist; no caller argument (a
shorter lookback, a status string, an owner flag) can remove it.

It composes existing authorities and redefines none of them:

* data sources and their blockers: :func:`market_data_source_admission_v1.build_continuous_coverage_plan_v1`;
* tiers and claim ceilings: :mod:`evidence_tier_authority_v1` (professional validation stays bound to T3/T4);
* the holdout boundary: :data:`strategy_lab_study_v1.UNTOUCHED_HOLDOUT_BOUNDARY_V1`;
* the Strategy SDK exact-arithmetic window bound (``strategy_sdk_v1._MAX_EXACT_WINDOW``), read only;
* cost evidence: the canonical :func:`research_account_fee_evidence_v1.assess_account_fees_v1`
  (``VERIFIED`` or ``UNAVAILABLE``), re-checked here against this campaign's period;
* preregistration gaps: the ``UNRESOLVED_*`` reasons of :mod:`open_to_open_preregistration_v1`.

The campaign
------------
Three stages, each with its own claim ceiling; each stage requires the previous one:

1. ``DESCRIPTIVE_T1`` -- real values without a defensible knowledge time: descriptive
   statistics, data quality, cost envelopes, hypothesis generation. No "it worked".
   Needs no forward-capture host.
2. ``CONDITIONAL_T2`` -- venue event time plus an owner-declared OR-5 dissemination lag;
   conditional research and the preregistration of stage 3.
3. ``PROFESSIONAL_T4`` -- first-party forward capture; grows forward only. The only stage
   that may carry a performance claim, after its own authorized preregistration.

Storage
-------
The REST 1-minute database path is evaluated with the owner-reported Phase 2A-0 pilot
measurement (one BTCUSDT day grew the database by 7,012,352 bytes; the export
catalogue by 32,768 bytes). That is one measurement of one symbol-day, not a bound.
The Neon console reading is a displayed, possibly delayed value and is not verified
capacity, so the affordable symbol-days are illustrative only.

Owner decisions
---------------
:func:`owner_decisions_v1` is one consolidated decision packet: every item carries a
recommendation, its provenance and alternatives, so the owner accepts or rejects
rather than inventing technical numbers. A recommendation is never a default: nothing
in this module or elsewhere reads it as a parameter.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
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
from .research_account_fee_evidence_v1 import (
    AccountFeeAssessmentV1,
    DevelopmentFeeBindingV1,
    assess_account_fees_v1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

SCHEMA_VERSION_V1: Final = "phase2a-campaign-blocker-inventory-v1"
CAMPAIGN_ID_V1: Final = "p2a-c1-daily-swing-breakout-v1"
REPORT_KIND_V1: Final = "OFFLINE_BLOCKER_INVENTORY"
EXECUTION_AUTHORITY_V1: Final = "NONE_NOT_A_READINESS_GATE"

#: The development span: the documented pre-holdout dev year. The SDK refuses any study
#: window ending after 2026-08-18 (the last 2026-08-19 bar closes at the holdout boundary).
DEVELOPMENT_START_V1: Final = date(2025, 8, 20)
DEVELOPMENT_END_INCLUSIVE_V1: Final = date(2026, 8, 18)
#: Evaluation end of the development span (exclusive), the period a fee binding must match.
EVALUATION_END_EXCLUSIVE_V1: Final = datetime(2026, 8, 19, tzinfo=UTC)

#: Identifiers a fee binding must name (matching, not economics). The venue/product text
#: follows the existing fee-evidence convention (``research_account_fee_evidence_v1``).
FEE_VENUE_V1: Final = "BYBIT"
FEE_PRODUCT_V1: Final = "USDT_PERPETUAL"

#: Owner-reported Phase 2A-0 pilot (issue #341, 2026-12-13): one BTCUSDT UTC day.
PILOT_DATABASE_GROWTH_BYTES_PER_SYMBOL_DAY_V1: Final = 7_012_352
PILOT_EXPORT_CATALOGUE_GROWTH_BYTES_V1: Final = 32_768
OPERATIONAL_STORAGE_CEILING_BYTES_V1: Final = 400 * 1024 * 1024
DISPLAYED_STORAGE_STATUS_V1: Final = "OWNER_DISPLAYED_CONSOLE_READING_POSSIBLY_DELAYED_NOT_VERIFIED_CAPACITY"
MINUTES_PER_DAY: Final = 1440

#: The preregistration candidate grid under review (owner decision PREREGISTRATION).
#: Informational only: it sizes the SDK window check and is never a strategy parameter.
CANDIDATE_ENTRY_DAYS_V1: Final = (20, 55)
CANDIDATE_EXIT_DAYS_V1: Final = (10, 20)

STAGE_DESCRIPTIVE_T1: Final = "DESCRIPTIVE_T1"
STAGE_CONDITIONAL_T2: Final = "CONDITIONAL_T2"
STAGE_PROFESSIONAL_T4: Final = "PROFESSIONAL_T4"
_STAGE_ORDER: Final = (STAGE_DESCRIPTIVE_T1, STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4)
_CLAIM_CEILINGS: Final = {
    STAGE_DESCRIPTIVE_T1: "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM",
    STAGE_CONDITIONAL_T2: "CONDITIONAL_ON_DECLARED_LAG_NO_PROFESSIONAL_VERDICT",
    STAGE_PROFESSIONAL_T4: "PROFESSIONAL_AFTER_AUTHORIZED_PREREGISTRATION",
}

BLOCKER_ROLLING_STORAGE_INFEASIBLE: Final = "REST_1M_DATABASE_PATH_EXCEEDS_STORAGE_CEILING_FOR_DEV_SPAN"
BLOCKER_DAILY_BARS_MISSING: Final = "NO_DAILY_BAR_SOURCE_CONTRACT_DAILY_LOOKBACKS_EXCEED_SDK_EXACT_WINDOW_ON_1M"
BLOCKER_PUBLIC_REST_SCOPE: Final = "NO_PER_SCOPE_PUBLIC_REST_TERMS_ACCEPTANCE_OR_ACQUISITION_AUTHORIZATION"
BLOCKER_DAILY_EXECUTION_TIMING: Final = "DAILY_DECISION_TO_NEXT_ELIGIBLE_EXECUTION_CONVENTION_NOT_APPROVED"
BLOCKER_FEES_UNVERIFIED: Final = "OR-6_VERIFIED_ACCOUNT_FEES_UNAVAILABLE_NET_RESULTS_BLOCKED"
BLOCKER_SLIPPAGE_UNAPPROVED: Final = "OR-6_SLIPPAGE_ENVELOPE_NOT_OWNER_APPROVED"
BLOCKER_FUNDING_UNMODELLED: Final = "SETTLED_FUNDING_NOT_IN_HELD_INTERVAL_RETURNS_MULTI_DAY_HOLDS_UNREALISTIC"
BLOCKER_FORWARD_HOST: Final = "NO_ALWAYS_ON_FIRST_PARTY_RECORDER_HOST_WITHIN_CURRENT_ZERO_COST_ARCHITECTURE"
BLOCKER_ARCHIVE_STORAGE_UNMEASURED: Final = "ARCHIVE_FRAME_STORAGE_NOT_MEASURED_ONE_DAY_PROBE_REQUIRED"
BLOCKER_SCOPED_WRITER: Final = "NO_SCOPED_DATABASE_WRITER_ACQUISITION_NEEDS_OWNER_RUN_STEP"
BLOCKER_PREREQUISITE_PREFIX: Final = "PREREQUISITE_STAGE_NOT_CLEAR:"

DECISION_NEXT_SLICE: Final = "DECIDE_BEFORE_NEXT_SLICE"
DECISION_DEFERRED: Final = "DEFERRED_UNTIL_EVIDENCE_OR_VERIFIED_COST"


class CampaignReadinessError(ValueError):
    """A request outside the campaign's fixed bounds."""


@dataclass(frozen=True, slots=True)
class FeeComparisonContextV1:
    """The study the fee evidence must be bound to; independent of the evidence itself."""

    study_content_hash: str
    candidate_set_hash: str
    dataset_content_hashes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OwnerDecisionV1:
    decision_id: str
    question: str
    recommendation: str  # a recommendation for the owner, never a default
    provenance: str
    alternatives: tuple[str, ...]
    timing: str
    blocks: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"decision_id": self.decision_id, "question": self.question,
                "recommendation": self.recommendation, "provenance": self.provenance,
                "alternatives": list(self.alternatives), "timing": self.timing, "blocks": list(self.blocks)}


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
            "daily_variant": "REQUIRES_DAILY_BAR_SOURCE_CONTRACT_NOT_BUILT",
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
    per_symbol = per_day * days
    required = per_symbol * symbols
    headroom = max(OPERATIONAL_STORAGE_CEILING_BYTES_V1 - displayed_storage_bytes, 0)
    return {
        "path": "BYBIT_REST_1M_SEALED_IN_DATABASE",
        "basis": "one owner-reported BTCUSDT pilot day; not a bound",
        "days": days,
        "symbols": symbols,
        "estimated_bytes_per_symbol": per_symbol,
        "estimated_bytes_all_symbols": required,
        "displayed_storage_bytes": displayed_storage_bytes,
        "displayed_storage_status": DISPLAYED_STORAGE_STATUS_V1,
        "headroom_bytes_against_displayed_reading": headroom,
        "illustrative_affordable_symbol_days": headroom // per_day,
        "fits_displayed_headroom": required <= headroom,
    }


def sdk_window_feasibility_v1() -> dict[str, Any]:
    """The candidate grid's daily windows in 1-minute bars against the SDK's exact bound.

    Informational: the grid is fixed here, so no caller can make a daily campaign look
    feasible on 1-minute bars by proposing shorter lookbacks.
    """
    bound = int(sdk._MAX_EXACT_WINDOW)
    windows = sorted(set(CANDIDATE_ENTRY_DAYS_V1 + CANDIDATE_EXIT_DAYS_V1))
    bars = {str(day): day * MINUTES_PER_DAY for day in windows}
    return {
        "sdk_exact_window_bars": bound,
        "max_lookback_days_on_1m_bars": bound // MINUTES_PER_DAY,
        "lookback_bars_on_1m": bars,
        "feasible_on_1m_bars": all(value <= bound for value in bars.values()),
    }


def _instant(raw: str) -> datetime:
    value = datetime.fromisoformat(raw)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("instant_requires_timezone")
    return value


def fee_evidence_for_campaign_v1(
    binding: DevelopmentFeeBindingV1 | None, comparison: FeeComparisonContextV1 | None, *, as_of: date,
) -> dict[str, Any]:
    """Assess fee evidence with the canonical assessment, then bind it to this campaign.

    ``verified`` is ``True`` only when :func:`assess_account_fees_v1` returns ``VERIFIED``
    for the given study context *and* the binding names this campaign's venue, product
    and exact development period, assessed no later than ``as_of``. Neither a status
    string nor ``owner_approval`` can set it.
    """
    if binding is None or comparison is None:
        assessment = AccountFeeAssessmentV1(reasons=["MISSING_VERIFIED_ACTUAL_ACCOUNT_FEE_EVIDENCE"]
                                            if binding is None else [])
        reasons = list(assessment.reasons)
        if comparison is None:
            reasons.append("MISSING_STUDY_COMPARISON_CONTEXT")
        return {"assessment_status": assessment.status, "assessment_reasons": reasons,
                "campaign_binding_reasons": [], "verified": False}
    assessment = assess_account_fees_v1(
        binding, study_content_hash=comparison.study_content_hash,
        candidate_set_hash=comparison.candidate_set_hash,
        dataset_content_hashes=comparison.dataset_content_hashes,
        evaluation_end_exclusive=EVALUATION_END_EXCLUSIVE_V1.isoformat(),
    )
    campaign_reasons: list[str] = []
    if binding.venue != FEE_VENUE_V1 or binding.product != FEE_PRODUCT_V1:
        campaign_reasons.append("FEE_BINDING_NOT_THIS_CAMPAIGN_VENUE_OR_PRODUCT")
    try:
        start = _instant(binding.observation_start)
        end = _instant(binding.observation_end_exclusive)
        assessed = _instant(binding.assessed_at)
        if (start != datetime.combine(DEVELOPMENT_START_V1, datetime.min.time(), tzinfo=UTC)
                or end != EVALUATION_END_EXCLUSIVE_V1):
            campaign_reasons.append("FEE_BINDING_PERIOD_IS_NOT_THE_CAMPAIGN_DEVELOPMENT_PERIOD")
        if assessed.astimezone(UTC).date() > as_of:
            campaign_reasons.append("FEE_ASSESSED_AFTER_INVENTORY_AS_OF")
    except (TypeError, ValueError):
        campaign_reasons.append("FEE_BINDING_PERIOD_MALFORMED")
    return {
        "assessment_status": assessment.status,
        "assessment_reasons": list(assessment.reasons),
        "campaign_binding_reasons": campaign_reasons,
        "verified": assessment.status == "VERIFIED" and not campaign_reasons,
    }


def owner_decisions_v1() -> tuple[OwnerDecisionV1, ...]:
    """The consolidated decision packet: recommendation, provenance and alternatives each."""
    t1, t2, t4 = STAGE_DESCRIPTIVE_T1, STAGE_CONDITIONAL_T2, STAGE_PROFESSIONAL_T4
    return (
        OwnerDecisionV1(
            "DAILY-BARS", "Which daily bar source does the daily/swing campaign use?",
            "Native Bybit V5 daily klines (GET /v5/market/kline, category=linear, interval=D; mark-price-kline D "
            "alongside) under a distinct source contract, provider-published OHLC kept apart from anything calculated, "
            "complete UTC days only (the unclosed latest bar is refused), retrospective T1, no performance claim. "
            "Stored as Parquet frames with PostgreSQL for catalogue and results only. Interval 240 only if a later "
            "intraday hypothesis justifies it.",
            "Bybit V5 docs (kline and mark-price-kline: intervals 1..720, D, W, M; limit 1..1000). strategy_sdk_v1 "
            "exact window is 8,192 one-minute bars, so 10..55-day windows cannot run on 1-minute bars.",
            (("Daily bars aggregated from archive-derived verified 1-minute frames (T2-capable; needs RIGHTS-ARCHIVE, "
              "OR-5 and TIMING-CONTRACT first)."),
             "No daily campaign; stay on intraday windows of at most 5 days."),
            DECISION_NEXT_SLICE, (t1, t2, t4)),
        OwnerDecisionV1(
            "PUBLIC-REST-SCOPE", "Accept the Bybit public REST terms for one named, bounded scope and authorize it.",
            "Only after the daily source contract is reviewed: BTCUSDT, ETHUSDT, SOLUSDT linear, kline and "
            "mark-price-kline interval D, 2025-06-26..2026-08-18 (55 warmup days plus the development span), no day "
            "on or after 2026-08-19. Public REST terms are a separate question from archive rights.",
            "Phase 1B/2A-0 precedent: per-scope owner authorization before any provider call.",
            ("Refuse: the campaign stays an offline design.",),
            DECISION_NEXT_SLICE, (t1,)),
        OwnerDecisionV1(
            "DAILY-EXECUTION-TIMING", "When does a daily decision execute?",
            "Decide at the UTC daily close (00:00 of the next day). Fill at the open of the first 1-minute bar whose "
            "open is strictly later than close plus the declared lag (a small bounded execution slice of the first "
            "minutes after 00:00 UTC per symbol-day). Never fill at the next-day 00:00 open, which has already "
            "elapsed at decision time. A missing execution bar is an unfilled, reported trade, never an inferred "
            "price. Mandatory sensitivity: the next daily open strictly later than close plus lag (about one day "
            "of delay).",
            "strategy_sdk_v1 execution convention t2-close-plus-lag-next-strictly-later-open-v1.",
            (("Daily bars only: the one-day-delayed open as the primary fill (no 1-minute slice needed; more "
              "conservative, weaker for breakouts)."),),
            DECISION_NEXT_SLICE, (t2, t4)),
        OwnerDecisionV1(
            "OR-5", "Declare the dissemination lag for archive event times (T2 only).",
            "Hypothesis, not a measurement: keep 2 s as the baseline with the 5 / 30 / 60 s sensitivity sweep. On a "
            "1-minute execution grid 2, 5 and 30 s all fill at the 00:01 open and 60 s fills at 00:02, so the sweep "
            "is cheap. Native T1 daily bars carry no knowledge time and need no OR-5 binding.",
            "docs/DEPLOYMENT_RUNBOOK.md (2 s baseline, 5/30/60 s sweep); bybit_public_archive_v1 lag slot is unset; "
            "no lag has been measured.",
            ("Measure the lag with first-party capture before declaring it (needs FORWARD-CAPTURE).",),
            DECISION_DEFERRED, (t2,)),
        OwnerDecisionV1(
            "OR-6-FEES", "Provide verified maker/taker fees for the real account tier and period.",
            "An actual account fee statement for the real Bybit tier, valid for 2025-08-20..2026-08-19, bound "
            "through DevelopmentFeeBindingV1 and assessed VERIFIED by assess_account_fees_v1 for the exact study, "
            "candidate set and datasets. Until then: gross results and break-even cost per side only, no net claim.",
            "research_account_fee_evidence_v1. Bybit's public fee page is a reference, not account evidence.",
            ("None that clears the blocker; a public schedule may only label a scenario as public, unverified.",),
            DECISION_NEXT_SLICE, (t2, t4)),
        OwnerDecisionV1(
            "OR-6-SLIPPAGE", "Approve the slippage stress envelope.",
            "1 / 2.5 / 5 bps per side as stress scenarios, not a point estimate; every result is reported under "
            "every scenario and acceptance requires the criteria to hold under all of them.",
            "Prior OR-6 proposal; not measured.",
            ("Derive slippage from measured spread and depth via first-party capture (deferred with FORWARD-CAPTURE).",),
            DECISION_NEXT_SLICE, (t2, t4)),
        OwnerDecisionV1(
            "FUNDING", "How do settled funding costs enter multi-day holds?",
            "Settled, provider-published funding (bybit_funding_history_v1), charged at every settlement instant t "
            "with entry fill < t < exit fill (a position closed before t neither pays nor receives). Amount = signed "
            "quantity x mark price at t x settled rate; a positive rate means longs pay. Mark price at t = open of "
            "the provider mark-price 1-minute kline starting at t. The symbol's own interval comes from the records; "
            "a missing record fails closed. Funding is a realized cost outcome at t, never a decision input.",
            "bybit_funding_history_v1 PUBLISHED_SEMANTICS_V1 (position value = quantity x mark price; sign rule).",
            ("Notional at the entry fill price (a calculated approximation, labelled as such, with sensitivity).",),
            DECISION_NEXT_SLICE, (t2, t4)),
        OwnerDecisionV1(
            "PREREGISTRATION", "Fix the candidate grid, folds, warmup and embargo.",
            "Grid entry {20, 55} x exit {10, 20} days with exit < entry: 20/10, 55/10, 55/20 (20/20 excluded). Warmup: "
            "the 55 complete UTC days before the span (2025-06-26..2025-08-19), so no in-span day is lost. Anchored "
            "train from 2025-08-20, initial train 120 days, test and step 30 days: 8 folds from 2025-12-18 to "
            "2026-08-15. Embargo 20 days (the longest exit window); train trades whose exit is known at or after "
            "test start minus embargo are purged and reported. Positions open at 2026-08-19 are censored. Holdout "
            "data is never read. Benchmarks: buy-and-hold with the same costs, and zero exposure. Expect few trades "
            "per fold: stage 1 stays descriptive.",
            "strategy_lab_splits_v1 (time-interval purge/embargo, fold refused if empty); "
            "strategy_lab_study_v1 holdout boundary 2026-08-20T00:00Z.",
            ("Initial train 180 days: 6 folds from 2026-02-16 to 2026-08-15.",
             "Rolling instead of anchored train windows."),
            DECISION_NEXT_SLICE, (t2, t4)),
        OwnerDecisionV1(
            "RIGHTS-ARCHIVE", "Do the Bybit public trade archive terms permit this private research use?",
            "Defer until a T2 stage is actually needed; distinct from the public REST terms.",
            "market_data_source_admission_v1 (archive admitted only with owner-confirmed rights).",
            ("Confirm now in writing, enabling the archive-derived T2 path.",),
            DECISION_DEFERRED, (t2,)),
        OwnerDecisionV1(
            "TIMING-CONTRACT", "Register the archive source's T2 timing contract (ships as code).",
            "Defer: register only after RIGHTS-ARCHIVE and OR-5.",
            "evidence_tier_authority_v1 closed timing-contract registry.",
            (), DECISION_DEFERRED, (t2,)),
        OwnerDecisionV1(
            "FORWARD-CAPTURE", "Choose a zero-cost always-on host for first-party capture.",
            "Defer: no new infrastructure without a verified EUR 0 cost. Not required for T1 exploration.",
            "Permanent EUR 0 cost policy (2026-12-13).",
            (), DECISION_DEFERRED, (t4,)),
        OwnerDecisionV1(
            "SCOPED-WRITER", "Approve a least-privilege acquisition runner (deploy/cloudrun/README.md section 8c).",
            "Defer building it; until then any authorized acquisition remains an owner-run step as in Phase 2A-0.",
            "deploy/cloudrun/README.md section 8c (design only).",
            ("Approve the design for a separate implementation PR.",),
            DECISION_DEFERRED, (t1, t2)),
    )


def _sha(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_campaign_blocker_inventory_v1(
    *, as_of: date, displayed_storage_bytes: int,
    fee_binding: DevelopmentFeeBindingV1 | None = None, fee_comparison: FeeComparisonContextV1 | None = None,
) -> dict[str, Any]:
    """Deterministic offline blocker inventory. It grants nothing and has no ``ready`` flag."""
    if DEVELOPMENT_END_INCLUSIVE_V1 + timedelta(days=1) >= UNTOUCHED_HOLDOUT_BOUNDARY_V1.date():
        raise CampaignReadinessError("development_span_reaches_the_holdout")  # pragma: no cover - constant guard
    coverage = build_continuous_coverage_plan_v1(
        as_of=as_of, request_start=DEVELOPMENT_START_V1, request_end=DEVELOPMENT_END_INCLUSIVE_V1,
    )
    storage = storage_feasibility_v1(displayed_storage_bytes=displayed_storage_bytes)
    windows = sdk_window_feasibility_v1()
    fees = fee_evidence_for_campaign_v1(fee_binding, fee_comparison, as_of=as_of)

    # The daily-bar source contract is structural for a daily campaign: always a blocker here.
    own: dict[str, set[str]] = {
        STAGE_DESCRIPTIVE_T1: {BLOCKER_DAILY_BARS_MISSING, BLOCKER_PUBLIC_REST_SCOPE, BLOCKER_SCOPED_WRITER},
        STAGE_CONDITIONAL_T2: {BLOCKER_DAILY_EXECUTION_TIMING, BLOCKER_FUNDING_UNMODELLED,
                               BLOCKER_SLIPPAGE_UNAPPROVED, BLOCKER_ARCHIVE_STORAGE_UNMEASURED},
        STAGE_PROFESSIONAL_T4: {BLOCKER_FORWARD_HOST, BLOCKER_DAILY_EXECUTION_TIMING, BLOCKER_FUNDING_UNMODELLED,
                                BLOCKER_SLIPPAGE_UNAPPROVED, UNRESOLVED_FEATURE_DECISION_TIMES},
    }
    if not fees["verified"]:
        own[STAGE_CONDITIONAL_T2].add(BLOCKER_FEES_UNVERIFIED)
        own[STAGE_PROFESSIONAL_T4].add(BLOCKER_FEES_UNVERIFIED)
    for symbol, plan in coverage["symbols"].items():
        for segment in plan["segments"]:
            for reason in segment["blockers"]:
                own[STAGE_CONDITIONAL_T2].add(f"{symbol}:{reason}")
        if plan.get("uncovered_blocker"):
            own[STAGE_CONDITIONAL_T2].add(f"{symbol}:{plan['uncovered_blocker']}")
        if plan.get("gaps"):
            own[STAGE_CONDITIONAL_T2].add(f"{symbol}:COVERAGE_GAPS")
    own[STAGE_PROFESSIONAL_T4].update({
        UNRESOLVED_STRATEGY_DEFINITION, UNRESOLVED_COST_MODEL, UNRESOLVED_WALK_FORWARD_PROTOCOL,
        UNRESOLVED_NEIGHBOR_STEPS, UNRESOLVED_BOOTSTRAP, UNRESOLVED_MONTE_CARLO, UNRESOLVED_NULL_CONTROL,
        UNRESOLVED_ADVERSE_EXIT_SHOCKS, UNRESOLVED_MISSING_EXIT_STRESS, UNRESOLVED_REAL_DATA_PROVENANCE,
    })

    stages: dict[str, dict[str, Any]] = {}
    previous: str | None = None
    for stage in _STAGE_ORDER:
        blockers = set(own[stage])
        if previous is not None and stages[previous]["blockers"]:
            blockers.add(f"{BLOCKER_PREREQUISITE_PREFIX}{previous}")
        stages[stage] = {"claim_ceiling": _CLAIM_CEILINGS[stage], "prerequisite_stage": previous,
                         "blockers": sorted(blockers)}
        previous = stage

    body = {
        "schema_version": SCHEMA_VERSION_V1,
        "report_kind": REPORT_KIND_V1,
        "execution_authority": EXECUTION_AUTHORITY_V1,
        "as_of": as_of.isoformat(),
        "campaign": campaign_definition_v1(),
        "coverage_plan_sha256": coverage["content_sha256"],
        "rest_1m_database_path": storage,
        "rejected_paths": [] if storage["fits_displayed_headroom"] else [BLOCKER_ROLLING_STORAGE_INFEASIBLE],
        "sdk_windows": windows,
        "fees": fees,
        "stages": stages,
        "owner_decisions": [decision.as_dict() for decision in owner_decisions_v1()],
    }
    return {**body, "content_sha256": _sha(body)}
