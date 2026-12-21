"""Verified point-in-time equity price evidence for the Fundamentals Workspace.

Turns already-admitted historical OHLCV rows into the one ``MarketObservationV1`` the existing
ratio engine's ``admit_market_observation_v1`` accepts. Nothing here fetches data, holds a
credential or decides rights: a price is selectable only when

* a ``ProviderCapabilityV1`` registered for the exact (provider, dataset) is ALLOWED for
  ``PERSISTED_EVIDENCE`` (free billing, evidenced storage rights, published currency, RAW
  adjustment and a known timestamp convention);
* the bar is a completed daily bar: its close time (bar open + 1 day, or the bar's own timestamp
  for a BAR_CLOSE convention) is not after ``as_of``, and it was ingested at or after that close;
* the stored adjustment status and the provider capability both say RAW (unadjusted), so no
  future-adjusted price can enter;
* the raw provider payload re-hashes to its stored ``raw_payload_sha256`` and its ``close`` equals
  the normalized close; the latest revision visible at ``as_of`` wins.

Corporate actions: a RAW price is comparable with a filing's per-share figures only if no split
occurred between the reporting period end and the price date. The caller must attest that the
dataset covers SPLIT observations; otherwise no price is released. Absence of split rows is never
treated as proof by itself.

The module never substitutes a missing input: every refusal carries a stable reason and the
workspace keeps the valuation ratios UNAVAILABLE.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .fundamentals_ratio_engine_v1 import (
    DEFAULT_MARKET_POLICY,
    MarketAdmissionPolicyV1,
    MarketEvidenceRegistryV1,
    MarketObservationV1,
)
from .provider_capability_v1 import (
    AdjustmentV1,
    ProviderCapabilityRegistryV1,
    ProviderCapabilityV1,
    PurposeV1,
    TimestampConventionV1,
    assess_capability_v1,
)
from .strategy_lab_study_v1 import identity_hash_v1

SELECTION_VERSION: Final = "equity-price-selection-v1"
PRICE_QUANTUM: Final = Decimal("0.000000000001")  # NUMERIC(30,12), applied before hashing
ASSET_CLASS: Final = "equity"
#: Read window for bars and splits; a period ending before it cannot prove split-freedom and is refused.
MARKET_WINDOW: Final = timedelta(days=800)
MAX_MARKET_ROWS_READ: Final = 4000

R_NO_CAPABILITY: Final = "NO_AUTHORIZED_EQUITY_PRICE_CAPABILITY"
R_CAPABILITY_BLOCKED: Final = "PROVIDER_CAPABILITY_BLOCKED"
R_SEMANTICS: Final = "PROVIDER_SEMANTICS_INCOMPATIBLE"
R_SPLIT_COVERAGE: Final = "CORPORATE_ACTION_COVERAGE_NOT_ATTESTED"
R_NO_BAR: Final = "NO_COMPLETED_RAW_DAILY_BAR_VISIBLE_AT_AS_OF"
R_PAYLOAD: Final = "MARKET_PAYLOAD_INCONSISTENT"
R_SPLIT_AFTER_PERIOD: Final = "SPLIT_BETWEEN_REPORTING_PERIOD_AND_PRICE_DATE"
R_SPLIT_WINDOW: Final = "REPORTING_PERIOD_OUTSIDE_CORPORATE_ACTION_WINDOW"
R_PERIOD_AFTER_PRICE: Final = "REPORTING_PERIOD_NOT_COVERED_BY_PRICE_DATE"


@dataclass(frozen=True, slots=True)
class EquityPriceRowV1:
    """One admitted historical row (OHLCV or SPLIT) with its source authority, as stored."""

    kind: str
    event_at: datetime
    effective_at: datetime
    ingested_at: datetime
    adjustment_status: str
    revision: int
    raw_payload: Mapping[str, Any]
    raw_payload_sha256: str
    normalized_value: Mapping[str, Any]
    provider: str
    dataset_name: str
    terms_version: str
    authorization_reference: str
    dataset_version: str
    exchange: str
    provenance_uri: str


@dataclass(frozen=True, slots=True)
class EquityMarketEvidenceV1:
    """Either a selected, hash-bound price (``observation`` set) or a stable refusal ``reason``."""

    reason: str | None
    detail: tuple[str, ...] = ()
    observation: MarketObservationV1 | None = None
    capability: ProviderCapabilityV1 | None = None
    registry: MarketEvidenceRegistryV1 | None = None
    policy: MarketAdmissionPolicyV1 = DEFAULT_MARKET_POLICY
    bar_open_at: datetime | None = None
    bar_close_at: datetime | None = None
    source: Mapping[str, str] | None = None
    split_event_dates: tuple[date, ...] = ()
    window_start: datetime | None = None
    selection_hash: str | None = None

    @property
    def available(self) -> bool:
        return self.observation is not None


def unavailable_market_evidence_v1(reason: str, *detail: str) -> EquityMarketEvidenceV1:
    return EquityMarketEvidenceV1(reason=reason, detail=tuple(detail))


def canonical_payload_bytes_v1(payload: Mapping[str, Any]) -> bytes:
    """The exact bytes whose SHA-256 the historical store records as ``raw_payload_sha256``."""
    return json.dumps(dict(payload), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _decimal(value: object) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _latest_revisions(rows: Sequence[EquityPriceRowV1], as_of: datetime) -> list[EquityPriceRowV1]:
    best: dict[tuple[str, datetime], EquityPriceRowV1] = {}
    for row in rows:
        if row.ingested_at > as_of or row.effective_at > as_of:
            continue
        key = (row.kind, row.event_at)
        current = best.get(key)
        if current is None or (row.revision, row.ingested_at) > (current.revision, current.ingested_at):
            best[key] = row
    return list(best.values())


def select_equity_close_v1(
    rows: Sequence[EquityPriceRowV1], *, instrument_id: str,
    capabilities: ProviderCapabilityRegistryV1, as_of: datetime, split_coverage_attested: bool,
    window_start: datetime | None = None,
    policy: MarketAdmissionPolicyV1 = DEFAULT_MARKET_POLICY,
) -> EquityMarketEvidenceV1:
    """The latest completed RAW daily close visible at ``as_of`` as one verified observation, or a refusal."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of_must_be_timezone_aware")
    sources = {(r.provider, r.dataset_name) for r in rows}
    if len(sources) != 1:
        return unavailable_market_evidence_v1(R_NO_CAPABILITY if not sources else R_SEMANTICS, "source_not_unique")
    provider, dataset = next(iter(sources))
    capability = capabilities.get(provider, dataset)
    if capability is None:
        return unavailable_market_evidence_v1(R_NO_CAPABILITY, f"{provider}/{dataset}")
    assessment = assess_capability_v1(capability, PurposeV1.PERSISTED_EVIDENCE, as_of=as_of)
    if not assessment.allowed:
        return unavailable_market_evidence_v1(R_CAPABILITY_BLOCKED, *assessment.reasons)
    semantics = capability.semantics
    if (
        semantics.adjustment is not AdjustmentV1.RAW or semantics.currency is None
        or semantics.timestamp is TimestampConventionV1.UNKNOWN
        or ASSET_CLASS not in capability.coverage.asset_classes
    ):
        return unavailable_market_evidence_v1(R_SEMANTICS)
    if not split_coverage_attested:
        return unavailable_market_evidence_v1(R_SPLIT_COVERAGE)

    visible = _latest_revisions(rows, as_of)
    closes = timedelta(days=1) if semantics.timestamp is TimestampConventionV1.BAR_OPEN else timedelta(0)
    candidates: list[tuple[datetime, EquityPriceRowV1]] = []
    for row in visible:
        if row.kind != "OHLCV" or row.normalized_value.get("interval") != "1d":
            continue
        if row.adjustment_status != "RAW":
            continue
        close_at = row.event_at + closes
        if close_at <= as_of and row.ingested_at >= close_at:
            candidates.append((close_at, row))
    if not candidates:
        return unavailable_market_evidence_v1(R_NO_BAR)
    close_at, bar = max(candidates, key=lambda c: (c[0], c[1].revision))

    normalized_close = _decimal(bar.normalized_value.get("close"))
    payload_close = _decimal(bar.raw_payload.get("close"))
    payload = canonical_payload_bytes_v1(bar.raw_payload)
    if (
        normalized_close is None or payload_close is None or normalized_close != payload_close
        or normalized_close <= 0 or hashlib.sha256(payload).hexdigest() != bar.raw_payload_sha256
    ):
        return unavailable_market_evidence_v1(R_PAYLOAD)
    price = normalized_close.quantize(PRICE_QUANTUM)
    unsigned = MarketObservationV1(
        instrument_id=instrument_id, provider_id=capability.provider_id, endpoint_id=capability.endpoint_id,
        dataset_id=capability.schema_id, price=price, currency=semantics.currency, adjustment=semantics.adjustment,
        observed_at=close_at.astimezone(UTC), ingested_at=bar.ingested_at.astimezone(UTC),
        raw_payload_sha256=bar.raw_payload_sha256, content_sha256="0" * 64)
    observation = MarketObservationV1(
        **{**{f: getattr(unsigned, f) for f in unsigned.__dataclass_fields__},
           "content_sha256": unsigned.expected_content_sha256()})
    splits = tuple(sorted(
        r.event_at.date() for r in visible if r.kind == "SPLIT" and r.event_at <= as_of))
    source = {
        "provider": bar.provider, "dataset": bar.dataset_name, "dataset_version": bar.dataset_version,
        "terms_version": bar.terms_version, "authorization_reference": bar.authorization_reference,
        "exchange": bar.exchange, "provenance_uri": bar.provenance_uri,
        "capability_hash": assessment.capability_hash or "",
    }
    selection_hash = identity_hash_v1({
        "selection_version": SELECTION_VERSION, "observation": observation.content_sha256,
        "capability_hash": assessment.capability_hash, "split_dates": [d.isoformat() for d in splits],
        "policy": policy.version})
    return EquityMarketEvidenceV1(
        reason=None, observation=observation, capability=capability,
        registry=MarketEvidenceRegistryV1.of([payload]), policy=policy,
        bar_open_at=bar.event_at, bar_close_at=close_at, source=source,
        split_event_dates=splits, window_start=window_start, selection_hash=selection_hash)


def period_binding_reason_v1(evidence: EquityMarketEvidenceV1, period_end: date) -> str | None:
    """Why this price may not value a period's per-share figures (None = compatible).

    Raw price is comparable with the period's reported figures only when the period ended on or
    before the price date and no split dates fall after the period end.
    """
    if evidence.observation is None or evidence.bar_close_at is None:
        return evidence.reason
    if evidence.window_start is None or period_end < evidence.window_start.date():
        return R_SPLIT_WINDOW
    if period_end > evidence.bar_close_at.date():
        return R_PERIOD_AFTER_PRICE
    if any(d > period_end for d in evidence.split_event_dates):
        return R_SPLIT_AFTER_PERIOD
    return None
