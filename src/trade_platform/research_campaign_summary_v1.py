"""Cross-study walk-forward and robustness campaign SUMMARY (pure, offline, descriptive).

``RESEARCH_ONLY``. Takes already-recorded walk-forward reports
(:class:`~trade_platform.strategy_lab_walk_forward_v1.WalkForwardReportV1`), the
identity of each study's recorded Decimal authority rerun and, optionally, a
:class:`~trade_platform.research_parameter_robustness_v1.ParameterRobustnessV1`
result per study, and tabulates them. No database, network, holdout or provider
data is read; nothing is recomputed from bars.

What is reported
----------------
* The multiple-testing denominator: the *sum* of every study's planned trial
  count (``multiple_testing_trial_count`` of its report). It is carried forward
  as recorded and is never reduced to frozen or selected candidates.
* Per study and fold: status, selected trial hash, tie flag, the purged /
  censored / excluded interval counts and per-trial selection counts (how often
  each trial was the fold's pick). These are counts, not a judgement.
* Embedded parameter-robustness descriptions, verbatim apart from the
  ``verdict`` placeholder which is dropped (this module emits none).

Fail closed, nothing chosen here
--------------------------------
A study is ``UNAVAILABLE`` (with stable reason codes, never exception text) when
its report or rerun is missing or malformed, the rerun's authoritative selection
is not ``ESTABLISHED``, or any evaluation end lies after the untouched holdout
boundary (2026-08-20, exclusive: an end *equal* to it is allowed, anything later
is refused). The campaign is ``UNAVAILABLE`` unless every study is available.

Emitted: no verdict, ordering of studies or trials by merit, threshold, p-value,
FDR or deflated-Sharpe claim, and no profitability claim. Everything is
``GROSS_NON_PROMOTABLE`` / ``SEARCH_NON_AUTHORITATIVE``. Decimals are quantized to
1e-18 before hashing; the content hash is the repository identity hash.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from typing import Any, Final

from .research_parameter_robustness_v1 import ParameterRobustnessV1
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1
from .strategy_lab_walk_forward_v1 import (
    COST_MODE_V1,
    FOLD_EXCLUDED_NO_ELIGIBLE,
    FOLD_SELECTED,
    NUMERIC_TIER_V1,
    WalkForwardReportV1,
)

SCHEMA_VERSION_V1: Final = "research-campaign-summary-v1"
QUANTUM_V1: Final = Decimal("1e-18")
STATUS_AVAILABLE: Final = "AVAILABLE"
STATUS_UNAVAILABLE: Final = "UNAVAILABLE"
SELECTION_ESTABLISHED_V1: Final = "ESTABLISHED"
CLAIM_STATEMENT_V1: Final = "no profitability claim"

REASON_NO_STUDIES: Final = "NO_STUDIES_SUPPLIED"
REASON_DUPLICATE_STUDY: Final = "DUPLICATE_STUDY_ID"
REASON_REPORT_MISSING: Final = "WALK_FORWARD_REPORT_MISSING"
REASON_REPORT_MALFORMED: Final = "WALK_FORWARD_REPORT_MALFORMED"
REASON_REPORT_HASH_MISMATCH: Final = "WALK_FORWARD_REPORT_HASH_MISMATCH"
REASON_REPORT_STUDY_MISMATCH: Final = "WALK_FORWARD_REPORT_STUDY_MISMATCH"
REASON_RERUN_MISSING: Final = "AUTHORITY_RERUN_MISSING"
REASON_RERUN_MALFORMED: Final = "AUTHORITY_RERUN_MALFORMED"
REASON_SELECTION_NOT_ESTABLISHED: Final = "DECIMAL_SELECTION_NOT_ESTABLISHED"
REASON_END_AFTER_HOLDOUT: Final = "EVALUATION_END_AFTER_HOLDOUT_BOUNDARY"
REASON_ROBUSTNESS_INVALID: Final = "ROBUSTNESS_INPUT_INVALID"

_LABELS: Final = (COST_MODE_V1, NUMERIC_TIER_V1)


class _Unavailable(Exception):
    """Internal: carries a stable reason code only."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class CampaignStudyInputV1:
    """One study's recorded evidence. ``None`` means "not recorded" and fails closed."""

    study_id: str
    walk_forward_report: WalkForwardReportV1 | None
    authority_rerun_identity: Mapping[str, Any] | None
    robustness: ParameterRobustnessV1 | None = None


@dataclass(frozen=True, slots=True)
class CampaignSummaryV1:
    payload: Mapping[str, Any]
    content_hash: str

    @property
    def status(self) -> str:
        return str(self.payload["status"])


def _quantized_text(raw: object) -> str:
    if not isinstance(raw, str) or len(raw) > 256:
        raise _Unavailable(REASON_REPORT_MALFORMED)
    try:
        value = Decimal(raw)
    except InvalidOperation as error:
        raise _Unavailable(REASON_REPORT_MALFORMED) from error
    if not value.is_finite() or abs(value) > Decimal("1e100"):
        raise _Unavailable(REASON_REPORT_MALFORMED)
    with localcontext() as ctx:
        ctx.prec = 1100
        return format(value.quantize(QUANTUM_V1, rounding=ROUND_HALF_EVEN), "f")


def _count(raw: object) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise _Unavailable(REASON_REPORT_MALFORMED)
    return raw


def _end_instant(raw: object) -> datetime:
    if not isinstance(raw, str):
        raise _Unavailable(REASON_REPORT_MALFORMED)
    try:
        value = datetime.fromisoformat(raw)
    except ValueError as error:
        raise _Unavailable(REASON_REPORT_MALFORMED) from error
    if value.tzinfo is None:
        raise _Unavailable(REASON_REPORT_MALFORMED)
    return value.astimezone(UTC)


def _check_report(report: object, study_id: str) -> Mapping[str, Any]:
    if not isinstance(report, WalkForwardReportV1) or not isinstance(report.identity, Mapping):
        raise _Unavailable(REASON_REPORT_MALFORMED)
    identity = report.identity
    try:
        recomputed = identity_hash_v1(dict(identity))
    except ValueError as error:
        raise _Unavailable(REASON_REPORT_MALFORMED) from error
    if recomputed != report.report_hash:
        raise _Unavailable(REASON_REPORT_HASH_MISMATCH)
    if report.study_id != study_id or identity.get("study_id") != study_id:
        raise _Unavailable(REASON_REPORT_STUDY_MISMATCH)
    return identity


def _study_summary(item: CampaignStudyInputV1) -> tuple[dict[str, Any], list[str], int | None]:
    """Return (entry, reason codes, planned trial count if the report is structurally valid)."""
    reasons: list[str] = []
    planned: int | None = None
    entry: dict[str, Any] = {"study_id": item.study_id}
    identity: Mapping[str, Any] | None = None
    if item.walk_forward_report is None:
        reasons.append(REASON_REPORT_MISSING)
    else:
        try:
            identity = _check_report(item.walk_forward_report, item.study_id)
            planned = _count(identity.get("multiple_testing_trial_count"))
            entry["walk_forward_report_hash"] = item.walk_forward_report.report_hash
            entry["planned_trial_count"] = planned
        except _Unavailable as error:
            reasons.append(error.code)
    if item.authority_rerun_identity is None:
        reasons.append(REASON_RERUN_MISSING)
    else:
        try:
            entry["authority_rerun_hash"] = identity_hash_v1(dict(item.authority_rerun_identity))
            selection = item.authority_rerun_identity.get("authoritative_selection")
            status = selection.get("status") if isinstance(selection, Mapping) else None
            if not isinstance(status, str):
                reasons.append(REASON_RERUN_MALFORMED)
            elif status != SELECTION_ESTABLISHED_V1:
                reasons.append(REASON_SELECTION_NOT_ESTABLISHED)
        except (ValueError, AttributeError):
            reasons.append(REASON_RERUN_MALFORMED)
    if identity is not None:
        try:
            plan = identity.get("plan")
            ends = [_end_instant(plan.get("evaluation_end_exclusive") if isinstance(plan, Mapping) else None)]
            folds = identity.get("folds")
            if not isinstance(folds, Sequence) or isinstance(folds, (str, bytes)):
                raise _Unavailable(REASON_REPORT_MALFORMED)
            ends += [_end_instant(f.get("test_end_exclusive") if isinstance(f, Mapping) else None)
                     for f in folds]
            if any(end > UNTOUCHED_HOLDOUT_BOUNDARY_V1 for end in ends):
                reasons.append(REASON_END_AFTER_HOLDOUT)
            if not reasons:
                entry.update(_fold_tables(folds))
        except _Unavailable as error:
            reasons.append(error.code)
    if item.robustness is not None:
        if isinstance(item.robustness, ParameterRobustnessV1):
            body = {k: v for k, v in item.robustness.payload().items() if k != "verdict"}
            entry["parameter_robustness"] = {"identity_hash": item.robustness.identity_hash, **body}
        else:
            reasons.append(REASON_ROBUSTNESS_INVALID)
    entry["status"] = STATUS_UNAVAILABLE if reasons else STATUS_AVAILABLE
    entry["reason_codes"] = sorted(set(reasons))
    return entry, reasons, planned


def _fold_tables(folds: Sequence[Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    picks: dict[str, int] = {}
    totals = {"purged_intervals": 0, "censored_intervals": 0, "excluded_folds": 0, "selected_folds": 0,
              "tied_selection_folds": 0}
    for fold in folds:
        status = fold.get("status")
        if status not in (FOLD_SELECTED, FOLD_EXCLUDED_NO_ELIGIBLE):
            raise _Unavailable(REASON_REPORT_MALFORMED)
        purged, censored = _count(fold.get("purged_intervals")), _count(fold.get("censored_intervals"))
        row: dict[str, Any] = {
            "fold": _count(fold.get("fold")), "status": status,
            "train_intervals": _count(fold.get("train_intervals")), "purged_intervals": purged,
            "test_intervals": _count(fold.get("test_intervals")), "censored_intervals": censored,
            "eligible_trials": _count(fold.get("eligible_trials")),
            "ineligible_trials": _count(fold.get("ineligible_trials")),
            "flags": sorted(str(flag) for flag in fold.get("flags", [])),
            "selected_trial_content_hash": None, "train_selection_metric_value": None,
            "selection_tie": None,
        }
        totals["purged_intervals"] += purged
        totals["censored_intervals"] += censored
        selected = fold.get("selected")
        if status == FOLD_EXCLUDED_NO_ELIGIBLE:
            if selected is not None:
                raise _Unavailable(REASON_REPORT_MALFORMED)
            totals["excluded_folds"] += 1
        else:
            if not isinstance(selected, Mapping) or not isinstance(selected.get("trial_content_hash"), str):
                raise _Unavailable(REASON_REPORT_MALFORMED)
            trial_hash = selected["trial_content_hash"]
            row["selected_trial_content_hash"] = trial_hash
            row["train_selection_metric_value"] = _quantized_text(selected.get("train_metric_value"))
            row["selection_tie"] = bool(fold.get("selection_tie", False))
            picks[trial_hash] = picks.get(trial_hash, 0) + 1
            totals["selected_folds"] += 1
            totals["tied_selection_folds"] += int(row["selection_tie"])
        rows.append(row)
    return {
        "fold_count": len(rows), "folds": rows,
        "selection_stability": {
            "distinct_selected_trials": len(picks),
            "selection_count_by_trial_content_hash": dict(sorted(picks.items())),
        },
        "interval_totals": totals,
    }


def build_research_campaign_summary_v1(studies: Sequence[CampaignStudyInputV1]) -> CampaignSummaryV1:
    """Tabulate recorded evidence across studies; never compute a verdict."""
    entries: list[dict[str, Any]] = []
    campaign_reasons: list[dict[str, str]] = []
    denominators: list[int] = []
    complete = bool(studies)
    seen: set[str] = set()
    if not studies:
        campaign_reasons.append({"study_id": "", "code": REASON_NO_STUDIES})
    for item in studies:
        entry, reasons, planned = _study_summary(item)
        if item.study_id in seen:
            reasons.append(REASON_DUPLICATE_STUDY)
            entry["status"] = STATUS_UNAVAILABLE
            entry["reason_codes"] = sorted({*entry["reason_codes"], REASON_DUPLICATE_STUDY})
        seen.add(item.study_id)
        if planned is None:
            complete = False
        else:
            denominators.append(planned)
        campaign_reasons += [{"study_id": item.study_id, "code": c} for c in sorted(set(reasons))]
        entries.append(entry)
    entries.sort(key=lambda e: str(e["study_id"]))
    campaign_reasons.sort(key=lambda r: (r["study_id"], r["code"]))
    available = bool(studies) and not campaign_reasons
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION_V1,
        "status": STATUS_AVAILABLE if available else STATUS_UNAVAILABLE,
        "reason_codes": campaign_reasons,
        "labels": [*_LABELS, "RESEARCH_ONLY"],
        "claim_statement": CLAIM_STATEMENT_V1,
        "holdout_boundary_exclusive": UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat(timespec="microseconds"),
        "study_count": len(entries),
        "planned_trial_denominator_sum": sum(denominators),
        "planned_trial_denominator_complete": complete,
        "studies": entries,
    }
    return CampaignSummaryV1(payload, identity_hash_v1(payload))


__all__ = [
    "CLAIM_STATEMENT_V1", "SCHEMA_VERSION_V1", "STATUS_AVAILABLE", "STATUS_UNAVAILABLE",
    "CampaignStudyInputV1", "CampaignSummaryV1", "build_research_campaign_summary_v1",
]
