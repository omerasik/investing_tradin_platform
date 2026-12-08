"""Watch list alert RULES (OR-9) -- a pure, inert, offline specification, never a monitor.

``RESEARCH_ONLY``. No alert mechanism or threshold exists elsewhere in the code and
none is invented here. This module only (a) names a closed catalog of rule kinds
that are about *evidence/data state changes* (never price, return or signal
triggers, and never buy/sell semantics), (b) builds a deterministic, content-hashed
alert *plan* from an optional owner watch list approval plus an optional explicit
owner alert decision, and (c) offers a pure function that compares two caller
supplied evidence snapshots and lists the events a plan WOULD raise.

It has no scheduler, no thread, no IO, no network and no delivery path: nothing is
sent and nothing is watched. Every numeric threshold slot is
``UNSET_PENDING_OWNER_DECISION`` until the owner supplies it, and the delivery
channel is never defaulted. A plan is ``DRAFT`` while any reason is open; even a
fully authorized plan is only ``INERT`` (a specification with no runtime). Output
is review-only: no rank, score, expected return, size, order, buy/sell or ready key.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Final

from .research_watchlist_v1 import ResearchWatchlistV1
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "watchlist-alert-rules-v1"
CLAIM_V1: Final = "ALERT_RULES_INERT_REVIEW_ONLY_NOTHING_IS_MONITORED_OR_SENT"
DELIVERY_V1: Final = "NOT_SENT_NO_DELIVERY_MECHANISM"

STATUS_DRAFT: Final = "DRAFT"
STATUS_INERT: Final = "INERT"

UNSET: Final = "UNSET_PENDING_OWNER_DECISION"
REASON_NO_APPROVAL: Final = "MISSING_OWNER_APPROVAL_OR_9"
REASON_NOT_AUTHORIZED: Final = "ALERTS_NOT_AUTHORIZED_OR_9"
REASON_THRESHOLD_UNSET: Final = "THRESHOLD_UNSET_PENDING_OWNER_DECISION"
REASON_PLAN_NOT_INERT: Final = "ALERT_PLAN_NOT_AUTHORIZED_NOTHING_EVALUATED"
REASON_SNAPSHOT_MISSING: Final = "EVIDENCE_SNAPSHOT_MISSING"

DATA_STALE: Final = "DATA_STALE"
EVIDENCE_GATE_CHANGED: Final = "EVIDENCE_GATE_CHANGED"
NEW_RERUN_AVAILABLE: Final = "NEW_RERUN_AVAILABLE"
HOLDOUT_STATE_CHANGED: Final = "HOLDOUT_STATE_CHANGED"
COST_POLICY_CHANGED: Final = "COST_POLICY_CHANGED"
WATCHLIST_VERSION_CHANGED: Final = "WATCHLIST_VERSION_CHANGED"

#: Closed catalog: rule kind -> numeric threshold slot names it needs (empty: none).
RULE_KINDS_V1: Final[dict[str, tuple[str, ...]]] = {
    DATA_STALE: ("max_data_age_seconds",),
    EVIDENCE_GATE_CHANGED: (),
    NEW_RERUN_AVAILABLE: (),
    HOLDOUT_STATE_CHANGED: (),
    COST_POLICY_CHANGED: (),
    WATCHLIST_VERSION_CHANGED: (),
}

_FORBIDDEN_KEYS: Final = frozenset({"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"})
_SLUG: Final = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")


class WatchlistAlertRulesError(ValueError):
    """Raised for a malformed decision or snapshot; the message is a stable code."""


def assert_no_forbidden_keys_v1(value: object) -> None:
    """Fail closed if any rank/score/return/size/order/side/ready key reaches an output."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if str(key).lower() in _FORBIDDEN_KEYS:
                raise WatchlistAlertRulesError("alert_rules_forbidden_key")
            assert_no_forbidden_keys_v1(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            assert_no_forbidden_keys_v1(inner)


@dataclass(frozen=True)
class OwnerAlertDecisionV1:
    """The owner's explicit alert decision. Nothing here has a default."""

    alerts_enabled: bool | None = None
    delivery_channel: str | None = None
    decided_by: str | None = None
    decided_on: str | None = None
    rule_kinds: tuple[str, ...] = ()
    thresholds: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.alerts_enabled is not None and not isinstance(self.alerts_enabled, bool):
            raise WatchlistAlertRulesError("alerts_enabled_must_be_bool")
        if self.delivery_channel is not None and not _SLUG.match(self.delivery_channel):
            raise WatchlistAlertRulesError("delivery_channel_must_be_a_lowercase_slug")
        if self.decided_by is not None and not self.decided_by.strip():
            raise WatchlistAlertRulesError("decided_by_must_be_nonblank")
        if self.decided_on is not None:
            try:
                date.fromisoformat(self.decided_on)
            except ValueError as error:
                raise WatchlistAlertRulesError("decided_on_must_be_iso_date") from error
        if any(kind not in RULE_KINDS_V1 for kind in self.rule_kinds):
            raise WatchlistAlertRulesError("rule_kind_not_in_closed_catalog")
        slots = {slot for slots_ in RULE_KINDS_V1.values() for slot in slots_}
        for name, value in self.thresholds.items():
            if name not in slots:
                raise WatchlistAlertRulesError("threshold_slot_not_in_closed_catalog")
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise WatchlistAlertRulesError("threshold_must_be_a_positive_integer")

    @property
    def complete(self) -> bool:
        return (self.alerts_enabled is True and self.delivery_channel is not None
                and bool((self.decided_by or "").strip()) and self.decided_on is not None
                and bool(self.rule_kinds))


@dataclass(frozen=True)
class AlertPlanV1:
    status: str
    reasons: tuple[str, ...]
    watchlist_hash: str | None
    rules: tuple[Mapping[str, Any], ...]
    delivery_channel: str | None
    decided_by: str | None
    decided_on: str | None

    def identity(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION_V1, "claim": CLAIM_V1, "delivery": DELIVERY_V1,
            "status": self.status, "reasons": list(self.reasons), "watchlist_hash": self.watchlist_hash,
            "delivery_channel": self.delivery_channel if self.delivery_channel else UNSET,
            "decided_by": self.decided_by, "decided_on": self.decided_on,
            "rules": [dict(rule) for rule in self.rules],
        }
        assert_no_forbidden_keys_v1(payload)
        return payload

    @property
    def content_hash(self) -> str:
        return identity_hash_v1(self.identity())


def build_alert_plan_v1(watchlist: ResearchWatchlistV1 | None,
                        decision: OwnerAlertDecisionV1 | None) -> AlertPlanV1:
    """Deterministic plan. Absent/unapproved watch list or missing decision keeps it DRAFT."""
    reasons: list[str] = []
    if watchlist is None or (watchlist.approved_by or "").strip() == "" or not watchlist.approved_on:
        reasons.append(REASON_NO_APPROVAL)
    if decision is None or not decision.complete:
        reasons.append(REASON_NOT_AUTHORIZED)
    kinds = tuple(sorted(set(decision.rule_kinds))) if decision is not None else ()
    thresholds = dict(decision.thresholds) if decision is not None else {}
    rules: list[Mapping[str, Any]] = []
    for kind in kinds:
        slots = {slot: thresholds.get(slot, UNSET) for slot in RULE_KINDS_V1[kind]}
        if any(value == UNSET for value in slots.values()) and REASON_THRESHOLD_UNSET not in reasons:
            reasons.append(REASON_THRESHOLD_UNSET)
        rules.append({"rule_kind": kind, "thresholds": slots})
    return AlertPlanV1(
        status=STATUS_DRAFT if reasons else STATUS_INERT, reasons=tuple(reasons),
        watchlist_hash=watchlist.content_hash if watchlist is not None else None,
        rules=tuple(rules),
        delivery_channel=decision.delivery_channel if decision is not None else None,
        decided_by=(decision.decided_by or "").strip() or None if decision is not None else None,
        decided_on=decision.decided_on if decision is not None else None,
    )


@dataclass(frozen=True)
class EvidenceSnapshotV1:
    """Caller supplied read-model state at one instant. This module never reads any."""

    observed_at: datetime
    data_as_of: datetime | None = None
    gate_states: Mapping[str, str] = field(default_factory=dict)
    latest_rerun_hash: str | None = None
    holdout_state: str | None = None
    cost_policy_hash: str | None = None
    watchlist_hash: str | None = None

    def __post_init__(self) -> None:
        for stamp in (self.observed_at, self.data_as_of):
            if stamp is not None and (not isinstance(stamp, datetime) or stamp.tzinfo is None):
                raise WatchlistAlertRulesError("snapshot_timestamps_must_be_timezone_aware")


def _stale(snapshot: EvidenceSnapshotV1, max_age: int) -> bool:
    if snapshot.data_as_of is None:
        return True  # unknown data age is treated as stale, never as fresh
    return (snapshot.observed_at - snapshot.data_as_of).total_seconds() > max_age


def _event(kind: str, subject: str, previous: object, current: object) -> dict[str, Any]:
    return {"rule_kind": kind, "subject": subject, "previous": previous, "current": current,
            "delivery": DELIVERY_V1}


def evaluate_alert_events_v1(plan: AlertPlanV1, previous: EvidenceSnapshotV1 | None,
                             current: EvidenceSnapshotV1 | None) -> dict[str, Any]:
    """The evidence-state-change events ``plan`` WOULD raise. Pure; sends and schedules nothing."""
    reasons: list[str] = []
    events: list[dict[str, Any]] = []
    if plan.status != STATUS_INERT:
        reasons.append(REASON_PLAN_NOT_INERT)
    elif previous is None or current is None:
        reasons.append(REASON_SNAPSHOT_MISSING)
    else:
        for rule in plan.rules:
            kind = str(rule["rule_kind"])
            if kind == DATA_STALE:
                limit = rule["thresholds"]["max_data_age_seconds"]
                if _stale(current, limit) and not _stale(previous, limit):
                    events.append(_event(kind, "data_as_of", _iso(previous.data_as_of), _iso(current.data_as_of)))
            elif kind == EVIDENCE_GATE_CHANGED:
                for gate in sorted(set(previous.gate_states) | set(current.gate_states)):
                    before, after = previous.gate_states.get(gate), current.gate_states.get(gate)
                    if before != after:
                        events.append(_event(kind, gate, before, after))
            else:
                before, after = {
                    NEW_RERUN_AVAILABLE: (previous.latest_rerun_hash, current.latest_rerun_hash),
                    HOLDOUT_STATE_CHANGED: (previous.holdout_state, current.holdout_state),
                    COST_POLICY_CHANGED: (previous.cost_policy_hash, current.cost_policy_hash),
                    WATCHLIST_VERSION_CHANGED: (previous.watchlist_hash, current.watchlist_hash),
                }[kind]
                if before != after:
                    events.append(_event(kind, kind.lower(), before, after))
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION_V1, "claim": CLAIM_V1, "plan_hash": plan.content_hash,
        "plan_status": plan.status, "events": events, "reasons": reasons,
    }
    assert_no_forbidden_keys_v1(result)
    result["content_hash"] = identity_hash_v1(result)
    return result


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


__all__ = [
    "COST_POLICY_CHANGED", "DATA_STALE", "EVIDENCE_GATE_CHANGED", "HOLDOUT_STATE_CHANGED",
    "NEW_RERUN_AVAILABLE", "RULE_KINDS_V1", "STATUS_DRAFT", "STATUS_INERT", "UNSET",
    "WATCHLIST_VERSION_CHANGED", "AlertPlanV1", "EvidenceSnapshotV1", "OwnerAlertDecisionV1",
    "WatchlistAlertRulesError", "assert_no_forbidden_keys_v1", "build_alert_plan_v1",
    "evaluate_alert_events_v1",
]
