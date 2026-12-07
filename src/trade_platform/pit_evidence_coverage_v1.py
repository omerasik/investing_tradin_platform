"""Per-instrument point-in-time evidence coverage matrix -- a bounded, read-only description.

``RESEARCH_ONLY``. For each instrument and each evidence family this reports *whether
evidence exists, how recent its knowledge time is and how many rows back it* -- nothing
else. It is a coverage description, never a readiness verdict: ``PRESENT`` means rows
exist at or before ``as_of``; it does not mean the evidence is sufficient, correct or
usable. No rank, score, return, size, order, side or "ready" key ever appears.

Families (closed, :data:`FAMILIES_V1`):

* ``FUNDAMENTALS_PIT`` -- ``pit_fundamental_filings`` (all sources). Knowledge time is
  ``research_available_at`` (the platform's conservative availability clock), effective
  time is ``reporting_period_end``.
* ``SEC_EDGAR_FILINGS`` -- the subset of those filings whose provenance is the SEC
  ``data.sec.gov`` host. Same two clocks.
* ``MACRO_PIT`` -- ``pit_macro_observations``. Macro series carry no instrument, so this
  family is ``GLOBAL`` scope: the identical entry is repeated for every instrument.
  Knowledge time is ``release_at``, effective time ``observation_period``.
* ``PRICE_CANDLES_DEVELOPMENT`` -- ``historical_bars`` (REJECTED rows excluded).
  Knowledge time is ``effective_at`` (when the bar became usable), effective time the
  bar's ``event_at``. Development data only; never validation evidence.
* ``NEWS`` -- only documents linked unambiguously to the instrument under a source policy
  with ``rights_status='APPROVED'`` and ``derived_use_allowed``. Knowledge time is
  ``ingested_at``, effective time ``published_at``. If the rights table is absent the
  family is ``UNAVAILABLE``.

Every read is also bounded by ``ingested_at <= as_of`` (system knowledge) so a future
ingestion can never leak into an earlier ``as_of``.

Status per family: ``MISSING`` (no row at or before ``as_of``), ``PRESENT``, ``STALE``
(latest knowledge time older than the CALLER-supplied threshold) or ``UNAVAILABLE`` (the
read failed; stable reason code, source text never copied). There is deliberately **no
default threshold**: a threshold carries an economic meaning and is the caller's choice.
Without one a present family reports ``staleness_assessment=UNASSESSED``.

Row counts are bounded by :data:`ROW_CAP_V1` per instrument/family (``row_count_capped``
says when the cap was hit; the latest times are the maxima within that newest window).
Evidence class reuses :func:`operator_dashboard.classify_research_evidence_from_markers`;
absence of a synthetic marker is ``UNAVAILABLE``, never "real".
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, Literal

from pydantic import BaseModel

from .strategy_lab_study_v1 import identity_hash_v1

if TYPE_CHECKING:
    from .research_terminal_read_model_v1 import _Cursor

SCHEMA_VERSION_V1: Final = "pit-evidence-coverage-v1"
CLAIM_V1: Final = "COVERAGE_DESCRIPTION_NOT_READINESS"
MAX_INSTRUMENTS_V1: Final = 100
ROW_CAP_V1: Final = 1000

FUNDAMENTALS_PIT: Final = "FUNDAMENTALS_PIT"
MACRO_PIT: Final = "MACRO_PIT"
SEC_EDGAR_FILINGS: Final = "SEC_EDGAR_FILINGS"
PRICE_CANDLES_DEVELOPMENT: Final = "PRICE_CANDLES_DEVELOPMENT"
NEWS: Final = "NEWS"
FAMILIES_V1: Final[tuple[str, ...]] = (
    FUNDAMENTALS_PIT, MACRO_PIT, SEC_EDGAR_FILINGS, PRICE_CANDLES_DEVELOPMENT, NEWS)
_GLOBAL_FAMILIES: Final = frozenset({MACRO_PIT})

REASON_NO_INSTRUMENTS: Final = "NO_INSTRUMENT_IN_THE_STORED_EVIDENCE"
REASON_INSTRUMENTS_UNAVAILABLE: Final = "INSTRUMENTS_UNAVAILABLE"
REASON_INSTRUMENT_ID_REJECTED: Final = "INSTRUMENT_ID_REJECTED"
REASON_NEWS_RIGHTS_TABLE_ABSENT: Final = "NEWS_RIGHTS_TABLE_ABSENT"
REASON_THRESHOLD_NOT_SUPPLIED: Final = "STALE_THRESHOLD_NOT_SUPPLIED"
REASON_KNOWLEDGE_TIME_AFTER_AS_OF: Final = "KNOWLEDGE_TIME_AFTER_AS_OF"
_READ_FAILED: Final = {family: f"{family}_READ_FAILED" for family in FAMILIES_V1}

_FORBIDDEN_KEYS: Final = frozenset({"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"})
_SAFE_INSTRUMENT_ID: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.\-/]{0,63}$")
_SEC_PROVENANCE_PREFIX: Final = "https://data.sec.gov/%"

Status = Literal["PRESENT", "STALE", "MISSING", "UNAVAILABLE"]
Staleness = Literal["ASSESSED_FRESH", "ASSESSED_STALE", "UNASSESSED"]


class FamilyCoverageView(BaseModel):
    family: Literal["FUNDAMENTALS_PIT", "MACRO_PIT", "SEC_EDGAR_FILINGS", "PRICE_CANDLES_DEVELOPMENT", "NEWS"]
    scope: Literal["INSTRUMENT", "GLOBAL"]
    status: Status
    staleness_assessment: Staleness
    #: Latest knowledge time (when the platform could know it); ``None`` is ABSENT.
    latest_knowledge_time: datetime | None
    #: Latest effective time (the period/bar/publication the evidence is about); separate clock.
    latest_effective_time: datetime | None
    row_count: int
    row_count_capped: bool
    evidence_class: str
    reasons: list[str]


class InstrumentCoverageView(BaseModel):
    instrument_id: str
    families: list[FamilyCoverageView]


class PitEvidenceCoveragePage(BaseModel):
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    as_of: datetime
    limit: int
    returned: int
    truncated: bool
    row_cap: int
    #: Caller-supplied thresholds in seconds, per family; a family absent here is UNASSESSED.
    stale_after_seconds: dict[str, int]
    ordering: Literal["INSTRUMENT_ID_ASCENDING_NOT_A_PREFERENCE"] = "INSTRUMENT_ID_ASCENDING_NOT_A_PREFERENCE"
    instruments: list[InstrumentCoverageView]
    reasons: list[str]
    claim: Literal["COVERAGE_DESCRIPTION_NOT_READINESS"] = CLAIM_V1
    schema_version: Literal["pit-evidence-coverage-v1"] = SCHEMA_VERSION_V1
    content_hash: str


@dataclass(frozen=True, slots=True)
class FamilyRead:
    """One family's bounded read for one instrument (or the global scope)."""

    row_count: int
    knowledge_time: datetime | None
    effective_time: datetime | date | None
    #: Structured marker text used only to classify evidence; never echoed.
    marker: str | None = None


@dataclass(frozen=True, slots=True)
class FamilyReads:
    """A family's reads keyed by instrument id, or a stable reason code if the read failed."""

    by_instrument: Mapping[str, FamilyRead] | None
    global_read: FamilyRead | None = None
    reason: str | None = None


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("pit_evidence_coverage_as_of_must_be_timezone_aware")
    return value.astimezone(UTC)


def _effective(value: datetime | date | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _utc(value)
    return datetime(value.year, value.month, value.day, tzinfo=UTC)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def _evidence_class(*markers: str) -> str:
    from .operator_dashboard import classify_research_evidence_from_markers

    return classify_research_evidence_from_markers(*markers)


def assert_no_forbidden_keys_v1(value: object) -> None:
    """Fail closed if any rank/score/return/size/order/side/ready key ever reaches the page."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if str(key).lower() in _FORBIDDEN_KEYS:
                raise ValueError("pit_evidence_coverage_forbidden_key")
            assert_no_forbidden_keys_v1(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            assert_no_forbidden_keys_v1(inner)


def _family_view(
    family: str, instrument_id: str, reads: FamilyReads, as_of: datetime, threshold: timedelta | None,
) -> FamilyCoverageView:
    scope: Literal["INSTRUMENT", "GLOBAL"] = "GLOBAL" if family in _GLOBAL_FAMILIES else "INSTRUMENT"
    reasons: list[str] = []
    read = reads.global_read if scope == "GLOBAL" else (
        None if reads.by_instrument is None else reads.by_instrument.get(instrument_id))
    if reads.reason is not None or (reads.by_instrument is None and reads.global_read is None):
        reasons.append(reads.reason if reads.reason in _closed_reasons() else _READ_FAILED[family])
        return FamilyCoverageView(
            family=family, scope=scope, status="UNAVAILABLE", staleness_assessment="UNASSESSED",  # type: ignore[arg-type]
            latest_knowledge_time=None, latest_effective_time=None, row_count=0, row_count_capped=False,
            evidence_class=_evidence_class(instrument_id), reasons=reasons)
    markers = (instrument_id, read.marker or "") if read is not None else (instrument_id,)
    evidence_class = _evidence_class(*markers) if scope == "INSTRUMENT" else _evidence_class(read.marker or "") \
        if read is not None else _evidence_class()
    if read is None or read.row_count <= 0 or read.knowledge_time is None:
        return FamilyCoverageView(
            family=family, scope=scope, status="MISSING", staleness_assessment="UNASSESSED",  # type: ignore[arg-type]
            latest_knowledge_time=None, latest_effective_time=None, row_count=0, row_count_capped=False,
            evidence_class=evidence_class, reasons=reasons)
    knowledge = _utc(read.knowledge_time)
    if knowledge > as_of:
        # Defensive: a reader must never return a row known after as_of; fail closed if one does.
        reasons.append(REASON_KNOWLEDGE_TIME_AFTER_AS_OF)
        return FamilyCoverageView(
            family=family, scope=scope, status="UNAVAILABLE", staleness_assessment="UNASSESSED",  # type: ignore[arg-type]
            latest_knowledge_time=None, latest_effective_time=None, row_count=0, row_count_capped=False,
            evidence_class=evidence_class, reasons=reasons)
    status: Status = "PRESENT"
    staleness: Staleness = "UNASSESSED"
    if threshold is None:
        reasons.append(REASON_THRESHOLD_NOT_SUPPLIED)
    elif as_of - knowledge > threshold:
        status, staleness = "STALE", "ASSESSED_STALE"
    else:
        staleness = "ASSESSED_FRESH"
    return FamilyCoverageView(
        family=family, scope=scope, status=status, staleness_assessment=staleness,  # type: ignore[arg-type]
        latest_knowledge_time=knowledge, latest_effective_time=_effective(read.effective_time),
        row_count=min(read.row_count, ROW_CAP_V1), row_count_capped=read.row_count >= ROW_CAP_V1,
        evidence_class=evidence_class, reasons=reasons)


def _closed_reasons() -> frozenset[str]:
    return frozenset({REASON_NEWS_RIGHTS_TABLE_ABSENT, *_READ_FAILED.values()})


def _hash_payload(body: dict[str, Any]) -> dict[str, Any]:
    payload = {k: v for k, v in body.items() if k != "content_hash"}
    payload["as_of"] = _iso(body["as_of"])
    payload["instruments"] = [
        {"instrument_id": inst["instrument_id"], "families": [
            {**fam, "latest_knowledge_time": _iso(fam["latest_knowledge_time"]),
             "latest_effective_time": _iso(fam["latest_effective_time"])} for fam in inst["families"]]}
        for inst in body["instruments"]]
    return payload


def build_pit_evidence_coverage_v1(
    *, as_of: datetime, limit: int, instrument_ids: Sequence[str] | None, truncated: bool = False,
    reads: Mapping[str, FamilyReads], stale_after: Mapping[str, timedelta] | None = None,
    instruments_reason: str | None = None,
) -> PitEvidenceCoveragePage:
    """Pure, deterministic composition of already-read family reads into one bounded matrix.

    ``stale_after`` is supplied by the caller and has no default; a family without an entry is
    never assessed for staleness. ``instrument_ids=None`` means the instrument list was unreadable.
    """
    if not 1 <= limit <= MAX_INSTRUMENTS_V1:
        raise ValueError("pit_evidence_coverage_limit_out_of_bounds")
    knowledge_as_of = _utc(as_of)
    thresholds = dict(stale_after or {})
    for family, threshold in thresholds.items():
        if family not in FAMILIES_V1 or threshold <= timedelta(0):
            raise ValueError("pit_evidence_coverage_threshold_invalid")
    page_reasons: list[str] = []
    if instrument_ids is None:
        page_reasons.append(REASON_INSTRUMENTS_UNAVAILABLE if instruments_reason else REASON_NO_INSTRUMENTS)
    safe: list[str] = []
    for instrument_id in sorted(set(instrument_ids or ())):
        if _SAFE_INSTRUMENT_ID.match(instrument_id):
            safe.append(instrument_id)
        else:
            page_reasons.append(REASON_INSTRUMENT_ID_REJECTED)
    if instrument_ids is not None and not safe:
        page_reasons.append(REASON_NO_INSTRUMENTS)
    kept = safe[:limit]
    missing_reads = FamilyReads(None, None, "READ_NOT_PROVIDED")
    views = [InstrumentCoverageView(instrument_id=instrument_id, families=[
        _family_view(family, instrument_id, reads.get(family, missing_reads), knowledge_as_of,
                     thresholds.get(family)) for family in FAMILIES_V1]) for instrument_id in kept]
    body: dict[str, Any] = {
        "state": "AVAILABLE" if views else "UNAVAILABLE", "as_of": knowledge_as_of, "limit": limit,
        "returned": len(views), "truncated": truncated or len(safe) > limit, "row_cap": ROW_CAP_V1,
        "stale_after_seconds": {f: int(thresholds[f].total_seconds()) for f in FAMILIES_V1 if f in thresholds},
        "ordering": "INSTRUMENT_ID_ASCENDING_NOT_A_PREFERENCE",
        "instruments": [view.model_dump() for view in views], "reasons": sorted(set(page_reasons)),
        "claim": CLAIM_V1, "schema_version": SCHEMA_VERSION_V1,
    }
    assert_no_forbidden_keys_v1(body)
    return PitEvidenceCoveragePage(
        **{**body, "instruments": views, "content_hash": identity_hash_v1(_hash_payload(body))})


# --------------------------------------------------------------------------------- readers

_LATERAL = (
    "SELECT i.instrument_id, s.n, s.k, s.e, s.m FROM unnest(%s::text[]) AS i(instrument_id) "
    "CROSS JOIN LATERAL (SELECT count(*) AS n, max(w.k) AS k, max(w.e) AS e, "
    "(array_agg(w.m ORDER BY w.k DESC))[1] AS m FROM ({inner}) w) s")

# Each inner query yields (k=knowledge time, e=effective time, m=marker text) newest first, bounded by the cap.
_INNER: Final[dict[str, str]] = {
    FUNDAMENTALS_PIT: (
        "SELECT f.research_available_at AS k, f.reporting_period_end AS e, NULL::text AS m "
        "FROM pit_fundamental_filings f WHERE f.instrument_id = i.instrument_id "
        "AND f.research_available_at <= %s AND f.ingested_at <= %s ORDER BY f.research_available_at DESC LIMIT %s"),
    SEC_EDGAR_FILINGS: (
        "SELECT f.research_available_at AS k, f.reporting_period_end AS e, NULL::text AS m "
        "FROM pit_fundamental_filings f WHERE f.instrument_id = i.instrument_id "
        "AND f.provenance_uri LIKE '" + _SEC_PROVENANCE_PREFIX.replace("%", "%%") + "' "
        "AND f.research_available_at <= %s AND f.ingested_at <= %s ORDER BY f.research_available_at DESC LIMIT %s"),
    PRICE_CANDLES_DEVELOPMENT: (
        "SELECT b.effective_at AS k, b.event_at AS e, b.provider AS m FROM historical_bars b "
        "WHERE b.instrument_id = i.instrument_id AND b.processing_status <> 'REJECTED' "
        "AND b.effective_at <= %s AND b.ingested_at <= %s ORDER BY b.effective_at DESC LIMIT %s"),
    NEWS: (
        "SELECT r.ingested_at AS k, r.published_at AS e, NULL::text AS m FROM news_document_entity_links l "
        "JOIN news_document_revisions r ON r.document_revision_id = l.document_revision_id "
        "JOIN news_source_policy_versions p ON p.source_policy_version_id = r.source_policy_version_id "
        "WHERE l.instrument_id = i.instrument_id AND NOT l.ambiguous AND p.rights_status = 'APPROVED' "
        "AND p.derived_use_allowed AND r.ingested_at <= %s AND r.published_at <= %s "
        "ORDER BY r.ingested_at DESC LIMIT %s"),
}

_MACRO_SQL: Final = (
    "SELECT count(*), max(w.k), max(w.e) FROM (SELECT o.release_at AS k, o.observation_period AS e "
    "FROM pit_macro_observations o WHERE o.release_at <= %s AND o.ingested_at <= %s "
    "ORDER BY o.release_at DESC LIMIT %s) w")
_NEWS_TABLES_SQL: Final = (
    "SELECT to_regclass('news_source_policy_versions') IS NOT NULL "
    "AND to_regclass('news_document_revisions') IS NOT NULL "
    "AND to_regclass('news_document_entity_links') IS NOT NULL")


def _savepointed(cursor: _Cursor, read: Callable[[], Any]) -> Any:
    """Run one read inside a savepoint so a failed query cannot poison the read-only transaction."""
    cursor.execute("SAVEPOINT pit_evidence_coverage")
    try:
        result = read()
    except Exception:
        cursor.execute("ROLLBACK TO SAVEPOINT pit_evidence_coverage")
        raise
    cursor.execute("RELEASE SAVEPOINT pit_evidence_coverage")
    return result


def _read_instrument_family(cursor: _Cursor, family: str, ids: list[str], as_of: datetime) -> FamilyReads:
    try:
        def run() -> list[tuple[Any, ...]]:
            cursor.execute(_LATERAL.format(inner=_INNER[family]), (ids, as_of, as_of, ROW_CAP_V1))
            return list(cursor.fetchall())
        rows = _savepointed(cursor, run)
        return FamilyReads({str(r[0]): FamilyRead(int(r[1]), r[2], r[3], r[4]) for r in rows})
    except Exception:  # noqa: BLE001 - source text is never copied; the caller gets a stable reason code
        return FamilyReads(None, None, _READ_FAILED[family])


def _read_macro(cursor: _Cursor, as_of: datetime) -> FamilyReads:
    try:
        def run() -> tuple[Any, ...] | None:
            cursor.execute(_MACRO_SQL, (as_of, as_of, ROW_CAP_V1))
            return cursor.fetchone()
        row = _savepointed(cursor, run)
        return FamilyReads(None, FamilyRead(int(row[0]), row[1], row[2]) if row else FamilyRead(0, None, None))
    except Exception:  # noqa: BLE001
        return FamilyReads(None, None, _READ_FAILED[MACRO_PIT])


def _read_news(cursor: _Cursor, ids: list[str], as_of: datetime) -> FamilyReads:
    try:
        def exists() -> bool:
            cursor.execute(_NEWS_TABLES_SQL)
            row = cursor.fetchone()
            return bool(row and row[0])
        if not _savepointed(cursor, exists):
            return FamilyReads(None, None, REASON_NEWS_RIGHTS_TABLE_ABSENT)
    except Exception:  # noqa: BLE001
        return FamilyReads(None, None, _READ_FAILED[NEWS])
    return _read_instrument_family(cursor, NEWS, ids, as_of)


def read_pit_evidence_coverage_v1(
    cursor: _Cursor, *, limit: int, stale_after: Mapping[str, timedelta] | None = None,
    now: datetime | None = None,
) -> PitEvidenceCoveragePage:
    """Read the bounded, read-only family coverage for up to ``limit`` instruments and build the page."""
    as_of = _utc(now or datetime.now(UTC))
    if not 1 <= limit <= MAX_INSTRUMENTS_V1:
        raise ValueError("pit_evidence_coverage_limit_out_of_bounds")
    try:
        def instruments() -> list[str]:
            cursor.execute("SELECT instrument_id FROM professional_instruments ORDER BY instrument_id LIMIT %s",
                           (limit + 1,))
            return [str(r[0]) for r in cursor.fetchall()]
        listed = _savepointed(cursor, instruments)
    except Exception:  # noqa: BLE001
        return build_pit_evidence_coverage_v1(
            as_of=as_of, limit=limit, instrument_ids=None, reads={}, stale_after=stale_after,
            instruments_reason=REASON_INSTRUMENTS_UNAVAILABLE)
    ids = [i for i in listed[:limit] if _SAFE_INSTRUMENT_ID.match(i)]
    reads: dict[str, FamilyReads] = {
        family: _read_instrument_family(cursor, family, ids, as_of)
        for family in (FUNDAMENTALS_PIT, SEC_EDGAR_FILINGS, PRICE_CANDLES_DEVELOPMENT)}
    reads[MACRO_PIT] = _read_macro(cursor, as_of)
    reads[NEWS] = _read_news(cursor, ids, as_of)
    return build_pit_evidence_coverage_v1(
        as_of=as_of, limit=limit, instrument_ids=listed[:limit], truncated=len(listed) > limit,
        reads=reads, stale_after=stale_after)


__all__ = [
    "CLAIM_V1", "FAMILIES_V1", "MAX_INSTRUMENTS_V1", "ROW_CAP_V1", "FamilyCoverageView", "FamilyRead",
    "FamilyReads", "InstrumentCoverageView", "PitEvidenceCoveragePage", "assert_no_forbidden_keys_v1",
    "build_pit_evidence_coverage_v1", "read_pit_evidence_coverage_v1",
]
