"""Side-by-side comparison of two or more campaign summaries (pure, offline, review-only).

``RESEARCH_ONLY``. Takes campaigns that were each tabulated by
:func:`~trade_platform.research_campaign_summary_v1.build_research_campaign_summary_v1`
(the summary plus the study inputs it was built from) and lays their recorded
facts next to each other. Nothing is read from a database, network, provider or
the holdout, and nothing is recomputed from bars.

What is shown, never judged
---------------------------
* planned-trial denominators per campaign and their signed differences;
* selection stability descriptors (distinct selected trials, tie folds, which
  selected trial hashes are shared or exclusive between campaigns);
* purged / censored / excluded interval and fold totals and their differences;
* per-symbol and per-family study coverage, from a caller-supplied
  ``study_id -> (symbol, family)`` map (the recorded reports carry neither);
  ``UNAVAILABLE_NOT_SUPPLIED`` when absent, never inferred;
* identity lineage: summary hash, study content hashes, dataset content hashes,
  walk-forward report hashes and authority rerun hashes.

Fail closed
-----------
The comparison is ``UNAVAILABLE`` (stable reason codes, never exception text)
when fewer than two campaigns are given, a label repeats, a summary is not the
deterministic summary of its studies (lineage mismatch), any campaign summary is
itself ``UNAVAILABLE``, any evaluation window crosses the 2026-08-20 holdout
boundary, or the campaigns do not share one identical set of dataset content
hashes (mixed incompatible dataset identities).

Emitted: no winner, ordering by merit, score, threshold, p-value, FDR or verdict,
and no profitability claim. Differences are signed ``b - a`` arithmetic on counts
in label order and carry no preference. The content hash is the repository
identity hash.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations
from typing import Any, Final

from .research_campaign_summary_v1 import (
    STATUS_AVAILABLE,
    STATUS_UNAVAILABLE,
    CampaignStudyInputV1,
    CampaignSummaryV1,
    build_research_campaign_summary_v1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1
from .strategy_lab_walk_forward_v1 import COST_MODE_V1, NUMERIC_TIER_V1

SCHEMA_VERSION_V1: Final = "research-campaign-comparison-v1"
CLAIM_STATEMENT_V1: Final = "no profitability claim"
COVERAGE_NOT_SUPPLIED: Final = "UNAVAILABLE_NOT_SUPPLIED"

REASON_TOO_FEW_CAMPAIGNS: Final = "FEWER_THAN_TWO_CAMPAIGNS"
REASON_BAD_LABEL: Final = "CAMPAIGN_LABEL_INVALID"
REASON_DUPLICATE_LABEL: Final = "DUPLICATE_CAMPAIGN_LABEL"
REASON_SUMMARY_INVALID: Final = "CAMPAIGN_SUMMARY_INVALID"
REASON_LINEAGE_MISMATCH: Final = "SUMMARY_NOT_DERIVED_FROM_SUPPLIED_STUDIES"
REASON_CAMPAIGN_UNAVAILABLE: Final = "CAMPAIGN_SUMMARY_UNAVAILABLE"
REASON_WINDOW_CROSSES_HOLDOUT: Final = "WINDOW_CROSSES_PROTECTED_HOLDOUT"
REASON_MIXED_DATASETS: Final = "MIXED_INCOMPATIBLE_DATASET_IDENTITIES"
REASON_COVERAGE_INVALID: Final = "COVERAGE_MAP_INVALID"

_LABEL = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
_TEXT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,63}$")
_TOTAL_KEYS: Final = ("purged_intervals", "censored_intervals", "excluded_folds", "selected_folds",
                      "tied_selection_folds")


@dataclass(frozen=True, slots=True)
class StudyCoverageV1:
    """Caller-declared symbol and strategy family of one study (not inferred)."""

    symbol: str
    family: str


@dataclass(frozen=True, slots=True)
class ComparedCampaignV1:
    label: str
    summary: CampaignSummaryV1
    studies: Sequence[CampaignStudyInputV1]
    coverage: Mapping[str, StudyCoverageV1] | None = None


@dataclass(frozen=True, slots=True)
class CampaignComparisonV1:
    payload: Mapping[str, Any]
    content_hash: str

    @property
    def status(self) -> str:
        return str(self.payload["status"])


def _identity_facts(studies: Sequence[CampaignStudyInputV1]) -> dict[str, list[str]]:
    datasets: set[str] = set()
    study_hashes: set[str] = set()
    reports: set[str] = set()
    reruns: set[str] = set()
    ends: list[datetime] = []
    for item in studies:
        report = item.walk_forward_report
        if report is None:
            continue
        reports.add(report.report_hash)
        identity = report.identity
        dataset = identity.get("dataset")
        if isinstance(dataset, Mapping) and isinstance(dataset.get("content_hash"), str):
            datasets.add(dataset["content_hash"])
        if isinstance(identity.get("study_content_hash"), str):
            study_hashes.add(identity["study_content_hash"])
        plan = identity.get("plan")
        raw_ends = [plan.get("evaluation_end_exclusive") if isinstance(plan, Mapping) else None]
        raw_ends += [f.get("test_end_exclusive") for f in identity.get("folds", []) if isinstance(f, Mapping)]
        for raw in raw_ends:
            if isinstance(raw, str):
                try:
                    moment = datetime.fromisoformat(raw)
                except ValueError:
                    continue
                if moment.tzinfo is not None:
                    ends.append(moment.astimezone(UTC))
        if item.authority_rerun_identity is not None:
            try:
                reruns.add(identity_hash_v1(dict(item.authority_rerun_identity)))
            except (ValueError, AttributeError, TypeError):
                pass
    crosses = any(end > UNTOUCHED_HOLDOUT_BOUNDARY_V1 for end in ends)
    return {"datasets": sorted(datasets), "study_hashes": sorted(study_hashes), "reports": sorted(reports),
            "reruns": sorted(reruns), "crosses": ["1"] if crosses else []}


def _coverage_tables(item: ComparedCampaignV1) -> tuple[dict[str, Any], list[str]]:
    if item.coverage is None:
        return {"symbols": COVERAGE_NOT_SUPPLIED, "families": COVERAGE_NOT_SUPPLIED}, []
    ids = {s.study_id for s in item.studies}
    cov = item.coverage
    valid = (isinstance(cov, Mapping) and set(cov) == ids and all(
        isinstance(v, StudyCoverageV1) and _TEXT.match(str(v.symbol)) and _TEXT.match(str(v.family))
        for v in cov.values()))
    if not valid:
        return {"symbols": COVERAGE_NOT_SUPPLIED, "families": COVERAGE_NOT_SUPPLIED}, [REASON_COVERAGE_INVALID]
    symbols: dict[str, int] = {}
    families: dict[str, int] = {}
    for v in cov.values():
        symbols[v.symbol] = symbols.get(v.symbol, 0) + 1
        families[v.family] = families.get(v.family, 0) + 1
    return {"symbols": dict(sorted(symbols.items())), "families": dict(sorted(families.items()))}, []


def _set_diff(a: Sequence[str], b: Sequence[str]) -> dict[str, Any]:
    sa, sb = set(a), set(b)
    return {"shared": sorted(sa & sb), "only_in_a": sorted(sa - sb), "only_in_b": sorted(sb - sa)}


def _campaign_row(item: ComparedCampaignV1, facts: dict[str, list[str]], coverage: dict[str, Any]) -> dict[str, Any]:
    payload = item.summary.payload
    totals = {k: 0 for k in _TOTAL_KEYS}
    selected: set[str] = set()
    for study in payload.get("studies", []):
        for key, value in (study.get("interval_totals") or {}).items():
            if key in totals:
                totals[key] += int(value)
        selection = study.get("selection_stability") or {}
        selected |= set(selection.get("selection_count_by_trial_content_hash", {}))
    return {
        "label": item.label, "summary_hash": item.summary.content_hash, "summary_status": payload.get("status"),
        "study_count": payload.get("study_count"),
        "planned_trial_denominator_sum": payload.get("planned_trial_denominator_sum"),
        "planned_trial_denominator_complete": payload.get("planned_trial_denominator_complete"),
        "interval_totals": totals,
        "distinct_selected_trial_content_hashes": sorted(selected),
        "coverage": coverage,
        "lineage": {"study_content_hashes": facts["study_hashes"], "dataset_content_hashes": facts["datasets"],
                    "walk_forward_report_hashes": facts["reports"], "authority_rerun_hashes": facts["reruns"]},
    }


def _pair(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    cov_a, cov_b = a["coverage"], b["coverage"]
    coverage: dict[str, Any] = {}
    for dim in ("symbols", "families"):
        if isinstance(cov_a[dim], dict) and isinstance(cov_b[dim], dict):
            coverage[dim] = _set_diff(list(cov_a[dim]), list(cov_b[dim]))
        else:
            coverage[dim] = COVERAGE_NOT_SUPPLIED
    return {
        "a": a["label"], "b": b["label"],
        "difference_convention": "signed b minus a; no preference implied",
        "planned_trial_denominator_difference_b_minus_a":
            b["planned_trial_denominator_sum"] - a["planned_trial_denominator_sum"],
        "study_count_difference_b_minus_a": b["study_count"] - a["study_count"],
        "interval_total_differences_b_minus_a":
            {k: b["interval_totals"][k] - a["interval_totals"][k] for k in _TOTAL_KEYS},
        "selected_trial_content_hashes":
            _set_diff(a["distinct_selected_trial_content_hashes"], b["distinct_selected_trial_content_hashes"]),
        "coverage_differences": coverage,
        "lineage_differences": {
            "study_content_hashes": _set_diff(a["lineage"]["study_content_hashes"], b["lineage"]["study_content_hashes"]),
            "walk_forward_report_hashes":
                _set_diff(a["lineage"]["walk_forward_report_hashes"], b["lineage"]["walk_forward_report_hashes"]),
        },
    }


def build_research_campaign_comparison_v1(campaigns: Sequence[ComparedCampaignV1]) -> CampaignComparisonV1:
    """Compare campaigns side by side; refuse incompatible inputs; never choose a winner."""
    reasons: list[dict[str, str]] = []

    def refuse(label: str, code: str) -> None:
        reasons.append({"label": label, "code": code})

    items = list(campaigns)
    if len(items) < 2:
        refuse("", REASON_TOO_FEW_CAMPAIGNS)
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    dataset_sets: list[tuple[str, ...]] = []
    for item in sorted(items, key=lambda c: str(getattr(c, "label", ""))):
        label = str(getattr(item, "label", ""))
        if not isinstance(item, ComparedCampaignV1) or not _LABEL.match(label):
            refuse(label, REASON_BAD_LABEL)
            continue
        if label in seen:
            refuse(label, REASON_DUPLICATE_LABEL)
            continue
        seen.add(label)
        if not isinstance(item.summary, CampaignSummaryV1) or not item.studies:
            refuse(label, REASON_SUMMARY_INVALID)
            continue
        try:
            rebuilt = build_research_campaign_summary_v1(item.studies)
            facts = _identity_facts(item.studies)
        except (TypeError, ValueError, AttributeError):
            refuse(label, REASON_SUMMARY_INVALID)
            continue
        if rebuilt.content_hash != item.summary.content_hash:
            refuse(label, REASON_LINEAGE_MISMATCH)
            continue
        if facts["crosses"]:
            refuse(label, REASON_WINDOW_CROSSES_HOLDOUT)
        if item.summary.status != STATUS_AVAILABLE:
            refuse(label, REASON_CAMPAIGN_UNAVAILABLE)
        coverage, coverage_reasons = _coverage_tables(item)
        for code in coverage_reasons:
            refuse(label, code)
        dataset_sets.append(tuple(facts["datasets"]))
        rows.append(_campaign_row(item, facts, coverage))
    if len(set(dataset_sets)) > 1 or any(not d for d in dataset_sets):
        refuse("", REASON_MIXED_DATASETS)
    reasons.sort(key=lambda r: (r["label"], r["code"]))
    available = not reasons and len(rows) >= 2
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION_V1,
        "status": STATUS_AVAILABLE if available else STATUS_UNAVAILABLE,
        "reason_codes": reasons,
        "labels": [COST_MODE_V1, NUMERIC_TIER_V1, "RESEARCH_ONLY", "REVIEW_ONLY"],
        "claim_statement": CLAIM_STATEMENT_V1,
        "holdout_boundary_exclusive": UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat(timespec="microseconds"),
        "campaign_count": len(rows),
        "campaigns": rows if available else [],
        "pairs": [_pair(a, b) for a, b in combinations(rows, 2)] if available else [],
    }
    return CampaignComparisonV1(payload, identity_hash_v1(payload))


__all__ = [
    "CLAIM_STATEMENT_V1", "COVERAGE_NOT_SUPPLIED", "SCHEMA_VERSION_V1", "CampaignComparisonV1",
    "ComparedCampaignV1", "StudyCoverageV1", "build_research_campaign_comparison_v1",
]
