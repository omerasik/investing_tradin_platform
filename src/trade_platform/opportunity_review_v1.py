"""Phase R8 opportunity review queue -- a bounded, read-only list of what still blocks a look.

``RESEARCH_ONLY``. Composes the existing candidate-lifecycle, live-signal, research
watch-list and cycle read models into one deterministic page of review items. It is
*not* a recommendation engine: an item carries identity, provenance and the explicit
evidence it still lacks, and nothing else.

Deliberately absent from every item and from the page: a rank, a score, an expected
return, a size or target, an order, a buy/sell side and any "ready" flag. Items are
sorted alphabetically by ``(instrument, study_id, trial_id)``, which is an index
order and never a preference. The ``authority`` of every item is ``NOT_VALIDATED``:
the lifecycle read model never produces a validated claim, and this module lifts
nothing.

Missing evidence is listed, never defaulted (:data:`MISSING_EVIDENCE_CODES_V1`):

* ``MISSING_WATCHLIST_APPROVAL`` (OR-9) -- the candidate/instrument is not in the
  latest ACTIVE owner-approved research watch list;
* ``MISSING_ACCOUNT`` (OR-11) -- no account is bound by AUTHORIZED exit criteria;
* ``MISSING_NET_COST_ASSUMPTIONS`` (OR-6) -- candidate economics are gross only;
* ``HOLDOUT_UNOPENED`` (OR-7) -- the current cycle's holdout is not opened (or its
  state could not be read);
* ``MISSING_VALUATION`` -- no valuation evidence is loaded by this read (always
  listed: no valuation source is composed here, and none is invented).

Evidence class reuses :func:`operator_dashboard.classify_research_evidence_from_markers`
(a synthetic marker always wins; absence of one is ``UNAVAILABLE``, never "real").
When no candidate or signal can be read the page is ``UNAVAILABLE`` with explicit
reason codes; source exception text is never copied into a response.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel

from .research_terminal_read_model_v1 import (
    NOT_LOADED_ACCOUNT_POLICY,
    CandidateLifecycleView,
    CycleView,
    LiveSignalView,
)
from .research_watchlist_v1 import ResearchWatchlistV1
from .strategy_lab_study_v1 import identity_hash_v1

if TYPE_CHECKING:
    from .research_terminal_read_model_v1 import _Cursor

_T = TypeVar("_T")

SCHEMA_VERSION_V1: Final = "opportunity-review-v1"
CLAIM_V1: Final = "REVIEW_QUEUE_NOT_A_RANKING_OR_RECOMMENDATION"
AUTHORITY_NOT_VALIDATED: Final = "NOT_VALIDATED"
MAX_ITEMS_V1: Final = 100

MISSING_WATCHLIST_APPROVAL: Final = "MISSING_WATCHLIST_APPROVAL"
MISSING_ACCOUNT: Final = "MISSING_ACCOUNT"
MISSING_NET_COST_ASSUMPTIONS: Final = "MISSING_NET_COST_ASSUMPTIONS"
HOLDOUT_UNOPENED: Final = "HOLDOUT_UNOPENED"
MISSING_VALUATION: Final = "MISSING_VALUATION"
#: Missing-evidence code -> the owner review point that closes it (None: no owner gate recorded yet).
MISSING_EVIDENCE_CODES_V1: Final[dict[str, str | None]] = {
    MISSING_WATCHLIST_APPROVAL: "OR-9",
    MISSING_ACCOUNT: "OR-11",
    MISSING_NET_COST_ASSUMPTIONS: "OR-6",
    HOLDOUT_UNOPENED: "OR-7",
    MISSING_VALUATION: None,
}

REASON_NO_ITEMS: Final = "NO_CANDIDATE_OR_SIGNAL_IN_THE_STORED_EVIDENCE"
REASON_LIFECYCLES_UNAVAILABLE: Final = "CANDIDATE_LIFECYCLES_UNAVAILABLE"
REASON_SIGNALS_UNAVAILABLE: Final = "LIVE_SIGNALS_UNAVAILABLE"
REASON_WATCHLIST_UNAVAILABLE: Final = "WATCHLIST_UNAVAILABLE"
REASON_CYCLE_UNAVAILABLE: Final = "CYCLE_UNAVAILABLE"
REASON_NO_ACTIVE_WATCHLIST: Final = "NO_ACTIVE_WATCHLIST"
REASON_LIFECYCLE_NOT_LOADED: Final = "CANDIDATE_LIFECYCLE_NOT_LOADED"
REASON_SIGNAL_NOT_LOADED: Final = "NO_LIVE_SIGNAL_LOADED_FOR_ITEM"

_FORBIDDEN_KEYS: Final = frozenset({"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"})


class OpportunityReviewItemView(BaseModel):
    instrument: str
    study_id: UUID
    trial_id: UUID
    as_of: datetime
    evidence_class: str
    authority: Literal["NOT_VALIDATED"] = "NOT_VALIDATED"
    signal_claim: str | None
    signal_decided_at: datetime | None
    watchlist_status: Literal["APPROVED_ACTIVE", "NOT_IN_ACTIVE_WATCHLIST"]
    lifecycle_stage: str | None
    missing_evidence: list[str]
    owner_gates: list[str]
    reasons: list[str]


class OpportunityReviewPage(BaseModel):
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    as_of: datetime
    limit: int
    returned: int
    truncated: bool
    ordering: Literal["INSTRUMENT_STUDY_TRIAL_ASCENDING_NOT_A_PREFERENCE"] = (
        "INSTRUMENT_STUDY_TRIAL_ASCENDING_NOT_A_PREFERENCE")
    items: list[OpportunityReviewItemView]
    reasons: list[str]
    claim: Literal["REVIEW_QUEUE_NOT_A_RANKING_OR_RECOMMENDATION"] = CLAIM_V1
    schema_version: Literal["opportunity-review-v1"] = SCHEMA_VERSION_V1
    content_hash: str


@dataclass(frozen=True, slots=True)
class SourceRead(Generic[_T]):
    """One composed read: its value, or the stable reason code for why it is unavailable."""

    value: _T | None
    reason: str | None = None


#: Owner review points a page may name; anything else from a composed read model is dropped, never echoed.
_KNOWN_OWNER_GATES: Final = tuple(f"OR-{n}" for n in range(1, 13))


def _stage_tables() -> tuple[tuple[str, ...], tuple[str, ...]]:
    from .research_terminal_read_model_v1 import _STAGE_CLAIM

    return tuple(_STAGE_CLAIM), tuple(sorted(set(_STAGE_CLAIM.values())))


_STAGE_NAMES, _STAGE_CLAIMS = _stage_tables()


def _closed(value: object, allowed: Iterable[str]) -> str | None:
    """Return the matching member of a closed constant set (never the input), else None."""
    return {item: item for item in allowed}.get(value) if isinstance(value, str) else None


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("opportunity_review_as_of_must_be_timezone_aware")
    return value.astimezone(UTC)


def _evidence_class(*markers: str) -> str:
    from .operator_dashboard import classify_research_evidence_from_markers

    return classify_research_evidence_from_markers(*markers)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def _hash_payload(page: dict[str, Any]) -> dict[str, Any]:
    """JSON-primitive projection of the page (no Decimal or datetime objects) for the identity hash."""
    payload = {k: v for k, v in page.items() if k != "content_hash"}
    payload["as_of"] = _iso(page["as_of"])
    payload["items"] = [
        {**item, "study_id": str(item["study_id"]), "trial_id": str(item["trial_id"]),
         "as_of": _iso(item["as_of"]), "signal_decided_at": _iso(item["signal_decided_at"])}
        for item in page["items"]]
    return payload


def assert_no_forbidden_keys_v1(value: object) -> None:
    """Fail closed if any rank/score/return/size/order/side/ready key ever reaches the page."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if str(key).lower() in _FORBIDDEN_KEYS:
                raise ValueError("opportunity_review_forbidden_key")
            assert_no_forbidden_keys_v1(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            assert_no_forbidden_keys_v1(inner)


def build_opportunity_review_v1(
    *, as_of: datetime, limit: int,
    lifecycles: SourceRead[Sequence[CandidateLifecycleView]],
    signals: SourceRead[Sequence[LiveSignalView]],
    watchlist: SourceRead[ResearchWatchlistV1 | None],
    cycle: SourceRead[CycleView],
) -> OpportunityReviewPage:
    """Pure, deterministic composition of already-read views into one bounded review page."""
    if not 1 <= limit <= MAX_ITEMS_V1:
        raise ValueError("opportunity_review_limit_out_of_bounds")
    knowledge = _utc(as_of)
    page_reasons: list[str] = []
    for source, code in ((lifecycles, REASON_LIFECYCLES_UNAVAILABLE), (signals, REASON_SIGNALS_UNAVAILABLE),
                         (watchlist, REASON_WATCHLIST_UNAVAILABLE), (cycle, REASON_CYCLE_UNAVAILABLE)):
        if source.value is None and source.reason is not None:
            page_reasons.append(code)
    if watchlist.value is None and watchlist.reason is None:
        page_reasons.append(REASON_NO_ACTIVE_WATCHLIST)

    lifecycle_by_key = {(v.links.study_id, v.links.trial_id): v for v in (lifecycles.value or ())}
    signal_by_key: dict[tuple[UUID, UUID], LiveSignalView] = {}
    for signal in signals.value or ():
        key = (signal.study_id, signal.trial_id)
        held = signal_by_key.get(key)
        if held is None or (signal.decided_at, str(signal.signal_id)) > (held.decided_at, str(held.signal_id)):
            signal_by_key[key] = signal
    approved = {(e.study_id, e.trial_id): e.symbol for e in (watchlist.value.entries if watchlist.value else ())}
    holdout_open = cycle.value is not None and cycle.value.holdout_state == "OPENED"

    # Instruments come only from stored signals and approved watch entries; a lifecycle alone names no symbol.
    candidates: dict[tuple[str, UUID, UUID], None] = {}
    for key, signal in signal_by_key.items():
        candidates[(signal.symbol, key[0], key[1])] = None
    for key, symbol in approved.items():
        candidates[(symbol, key[0], key[1])] = None

    built: list[OpportunityReviewItemView] = []
    for symbol, study_id, trial_id in sorted(candidates, key=lambda c: (c[0], str(c[1]), str(c[2]))):
        key = (study_id, trial_id)
        lifecycle = lifecycle_by_key.get(key)
        live = signal_by_key.get(key)
        missing: list[str] = []
        reasons: list[str] = []
        if approved.get(key) != symbol:
            missing.append(MISSING_WATCHLIST_APPROVAL)
        if lifecycle is None:
            reasons.append(REASON_LIFECYCLE_NOT_LOADED)
        if lifecycle is None or NOT_LOADED_ACCOUNT_POLICY in lifecycle.evidence_not_loaded:
            missing.append(MISSING_ACCOUNT)
        # No composed read model carries net-of-cost completeness (lifecycle economics are at best
        # VERIFIED_FEES_NOT_COST_COMPLETE), so the OR-6 net-cost assumptions are always listed as missing.
        missing.append(MISSING_NET_COST_ASSUMPTIONS)
        if not holdout_open:
            missing.append(HOLDOUT_UNOPENED)
        missing.append(MISSING_VALUATION)
        if live is None:
            reasons.append(REASON_SIGNAL_NOT_LOADED)
        gates = [MISSING_EVIDENCE_CODES_V1[m] for m in missing if MISSING_EVIDENCE_CODES_V1[m]]
        if lifecycle is not None:
            gates.extend(
                known for gate in [*lifecycle.readiness.owner_gates, *lifecycle.exit_criteria.owner_gates]
                if (known := _closed(gate, _KNOWN_OWNER_GATES)) is not None)
        markers = [symbol, lifecycle.links.study_label if lifecycle else ""]
        built.append(OpportunityReviewItemView(
            instrument=symbol, study_id=study_id, trial_id=trial_id, as_of=knowledge,
            evidence_class=_evidence_class(*markers),
            signal_claim=AUTHORITY_NOT_VALIDATED if live else None,
            signal_decided_at=live.decided_at if live else None,
            watchlist_status="APPROVED_ACTIVE" if approved.get(key) == symbol else "NOT_IN_ACTIVE_WATCHLIST",
            lifecycle_stage=_closed(lifecycle.readiness.stage, _STAGE_NAMES) if lifecycle else None,
            missing_evidence=missing, owner_gates=sorted(set(gates)), reasons=reasons))

    if not built:
        page_reasons.append(REASON_NO_ITEMS)
    items = built[:limit]
    body: dict[str, Any] = {
        "state": "AVAILABLE" if items else "UNAVAILABLE", "as_of": knowledge, "limit": limit,
        "returned": len(items), "truncated": len(built) > limit,
        "ordering": "INSTRUMENT_STUDY_TRIAL_ASCENDING_NOT_A_PREFERENCE",
        "items": [item.model_dump() for item in items], "reasons": sorted(set(page_reasons)),
        "claim": CLAIM_V1, "schema_version": SCHEMA_VERSION_V1,
    }
    assert_no_forbidden_keys_v1(body)
    return OpportunityReviewPage(**{**body, "items": items, "content_hash": identity_hash_v1(_hash_payload(body))})


def _guard(read: Callable[[], _T]) -> SourceRead[_T]:
    try:
        return SourceRead(read())
    except Exception:  # noqa: BLE001 - source text is never copied; the caller gets a stable reason code
        return SourceRead(None, "SOURCE_READ_FAILED")


def read_opportunity_review_v1(cursor: _Cursor, *, limit: int, now: datetime | None = None) -> OpportunityReviewPage:
    """Read the composed sources (bounded, read-only) and build the review page."""
    from .research_terminal_read_model_v1 import (
        read_candidate_lifecycles_v1,
        read_cycle_v1,
        read_live_signals_v1,
    )
    from .research_watchlist_v1 import read_latest_active_watchlist_v1

    as_of = _utc(now or datetime.now(UTC))
    return build_opportunity_review_v1(
        as_of=as_of, limit=limit,
        lifecycles=_guard(lambda: read_candidate_lifecycles_v1(cursor, limit=limit, now=as_of)),
        signals=_guard(lambda: read_live_signals_v1(cursor, limit=limit)),
        watchlist=_guard(lambda: read_latest_active_watchlist_v1(cursor)),
        cycle=_guard(lambda: read_cycle_v1(cursor)),
    )


__all__ = [
    "AUTHORITY_NOT_VALIDATED", "CLAIM_V1", "HOLDOUT_UNOPENED", "MAX_ITEMS_V1", "MISSING_ACCOUNT",
    "MISSING_EVIDENCE_CODES_V1", "MISSING_NET_COST_ASSUMPTIONS", "MISSING_VALUATION", "MISSING_WATCHLIST_APPROVAL",
    "OpportunityReviewItemView", "OpportunityReviewPage", "SourceRead", "assert_no_forbidden_keys_v1",
    "build_opportunity_review_v1", "read_opportunity_review_v1",
]
