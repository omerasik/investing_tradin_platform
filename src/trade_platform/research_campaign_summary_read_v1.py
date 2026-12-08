"""Bounded, read-only API projection of the research campaign summary.

``RESEARCH_ONLY``. Loads, per study, the newest recorded walk-forward report and the newest
recorded Decimal authority rerun and hands them to
:func:`~trade_platform.research_campaign_summary_v1.build_research_campaign_summary_v1`, which
tabulates them (counts only: no verdict, ordering by merit, p-value or profitability claim).
Everything stays ``GROSS_NON_PROMOTABLE`` / ``SEARCH_NON_AUTHORITATIVE``. The holdout and bars
are never read.

Fail closed: if the stored evidence cannot be read, the page is ``UNAVAILABLE`` with the stable
reason ``SOURCE_READ_FAILED`` (source text is never copied); a stored rerun whose identity does
not re-derive is passed on as malformed rather than trusted. No rank, score, return, size, order,
side or "ready" key ever appears. Parameter robustness is not embedded here (it has its own
read).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal

from pydantic import BaseModel

from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

if TYPE_CHECKING:
    from .research_terminal_read_model_v1 import _Cursor

# The runtime image has no numerical libraries, and the summary builder reaches numpy through the
# walk-forward module. Only the builder is imported (lazily, inside the read function); these three
# literals are the values it publishes and a test pins them to the source constants.
SCHEMA_VERSION_V1: Final = "research-campaign-summary-v1"
COST_MODE_V1: Final = "GROSS_NON_PROMOTABLE"
NUMERIC_TIER_V1: Final = "SEARCH_NON_AUTHORITATIVE"
MAX_STUDIES_V1: Final = 50
REASON_SOURCE_READ_FAILED: Final = "SOURCE_READ_FAILED"
REASON_TRUNCATED: Final = "STUDY_LIMIT_REACHED_MORE_STUDIES_EXIST"
_FORBIDDEN_KEYS: Final = frozenset({"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"})


class CampaignReasonView(BaseModel):
    study_id: str
    code: str


class ResearchCampaignSummaryPage(BaseModel):
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    as_of: datetime
    limit: int
    truncated: bool
    reason_codes: list[CampaignReasonView]
    labels: list[str]
    claim_statement: str
    holdout_boundary_exclusive: str
    study_count: int
    planned_trial_denominator_sum: int
    planned_trial_denominator_complete: bool
    studies: list[dict[str, Any]]
    schema_version: Literal["research-campaign-summary-v1"] = SCHEMA_VERSION_V1
    content_hash: str


def _json(raw: object) -> Any:
    return json.loads(raw) if isinstance(raw, (str, bytes)) else raw


def _forbidden_key_present(value: object) -> bool:
    if isinstance(value, dict):
        return any(str(k).lower() in _FORBIDDEN_KEYS or _forbidden_key_present(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_forbidden_key_present(v) for v in value)
    return False


def _unavailable_page(as_of: datetime, limit: int, code: str) -> ResearchCampaignSummaryPage:
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION_V1, "status": "UNAVAILABLE",
        "reason_codes": [{"study_id": "", "code": code}],
        "labels": [COST_MODE_V1, NUMERIC_TIER_V1, "RESEARCH_ONLY"], "claim_statement": "no profitability claim",
        "holdout_boundary_exclusive": UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat(timespec="microseconds"),
        "study_count": 0, "planned_trial_denominator_sum": 0, "planned_trial_denominator_complete": False,
        "studies": [],
    }
    return _page(payload, identity_hash_v1(payload), as_of, limit, truncated=False)


def _page(
    payload: dict[str, Any], content_hash: str, as_of: datetime, limit: int, *, truncated: bool,
) -> ResearchCampaignSummaryPage:
    return ResearchCampaignSummaryPage(
        state=payload["status"], as_of=as_of, limit=limit, truncated=truncated,
        reason_codes=[CampaignReasonView(**item) for item in payload["reason_codes"]], labels=list(payload["labels"]),
        claim_statement=payload["claim_statement"], holdout_boundary_exclusive=payload["holdout_boundary_exclusive"],
        study_count=payload["study_count"], planned_trial_denominator_sum=payload["planned_trial_denominator_sum"],
        planned_trial_denominator_complete=payload["planned_trial_denominator_complete"],
        studies=list(payload["studies"]), content_hash=content_hash)


def read_research_campaign_summary_v1(
    cursor: _Cursor, *, limit: int = 20, now: datetime | None = None,
) -> ResearchCampaignSummaryPage:
    """Newest walk-forward report and newest authority rerun per study, tabulated (bounded, read-only)."""
    as_of = (now or datetime.now(UTC)).astimezone(UTC)
    if not 1 <= limit <= MAX_STUDIES_V1:
        raise ValueError("research_campaign_summary_limit_out_of_range")
    try:
        from .research_campaign_summary_v1 import (
            CampaignStudyInputV1,
            build_research_campaign_summary_v1,
        )
        from .strategy_lab_walk_forward_v1 import WalkForwardReportV1

        cursor.execute(
            "SELECT study_id::text, report_hash, identity FROM ("
            "SELECT DISTINCT ON (study_id) study_id, report_hash, identity, recorded_at "
            "FROM strategy_lab_walk_forward_reports ORDER BY study_id, recorded_at DESC, report_hash) latest "
            "ORDER BY recorded_at DESC, study_id LIMIT %s", (limit + 1,))
        report_rows = cursor.fetchall()
        truncated = len(report_rows) > limit
        report_rows = report_rows[:limit]
        study_ids = [str(row[0]) for row in report_rows]
        reruns: dict[str, dict[str, Any]] = {}
        if study_ids:
            cursor.execute(
                "SELECT DISTINCT ON (study_id) study_id::text, rerun_hash, identity "
                "FROM strategy_lab_authority_reruns WHERE study_id = ANY(%s::uuid[]) "
                "ORDER BY study_id, recorded_at DESC, rerun_hash", (study_ids,))
            for study_id, rerun_hash, raw in cursor.fetchall():
                identity = _json(raw)
                # An identity that does not re-derive its own hash is malformed, never trusted.
                reruns[str(study_id)] = identity if identity_hash_v1(identity) == str(rerun_hash).strip() else {}
        inputs = [
            CampaignStudyInputV1(
                study_id=str(study_id),
                walk_forward_report=WalkForwardReportV1(
                    study_id=str(study_id), identity=_json(raw), report_hash=str(report_hash).strip()),
                authority_rerun_identity=reruns.get(str(study_id)))
            for study_id, report_hash, raw in report_rows]
        summary = build_research_campaign_summary_v1(inputs)
        if _forbidden_key_present(summary.payload):
            return _unavailable_page(as_of, limit, REASON_SOURCE_READ_FAILED)
        return _page(dict(summary.payload), summary.content_hash, as_of, limit, truncated=truncated)
    except Exception:  # noqa: BLE001 - source text is never copied; the caller gets a stable reason code
        return _unavailable_page(as_of, limit, REASON_SOURCE_READ_FAILED)


__all__ = [
    "MAX_STUDIES_V1", "REASON_SOURCE_READ_FAILED", "CampaignReasonView", "ResearchCampaignSummaryPage",
    "read_research_campaign_summary_v1",
]
