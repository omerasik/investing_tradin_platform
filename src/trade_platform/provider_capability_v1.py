"""Phase A -- provider capability registry contract and fail-closed assessor (offline).

``RESEARCH_ONLY``. Pure and import-light: no network, no database, no migration, no SDK,
no API key, no provider call. It records what is *known and evidenced* about one provider
endpoint -- plan, billing, quota, coverage, price semantics and usage rights -- and answers
one question: may this endpoint be used for a stated purpose? The answer is ``ALLOWED`` or
``BLOCKED`` with stable reason codes; it is never "ready by default".

Why it exists
-------------
``docs/research/FINANCIAL_DATA_PROVIDER_MATRIX.md`` (2026-12-18) found that no provider could
be activated on the evidence read: free-tier limits were unverifiable, and one provider's
terms require deleting data when a subscription ends, which is incompatible with this
platform's immutable evidence. This module turns that finding into a machine-checked state.

Fail-closed rules
-----------------
* Every right is ``ALLOWED``, ``DENIED`` or ``UNVERIFIED``; the absence of a clause is
  ``UNVERIFIED``, never ``ALLOWED``. Billing is ``FREE``, ``USAGE_BILLED``, ``SUBSCRIPTION`` or
  ``UNKNOWN``; only ``FREE`` is usable (standing ``NO_PAID_MARKET_DATA_SUBSCRIPTIONS``).
* Any field that asserts knowledge (a known billing class, a quota, an ``ALLOWED``/``DENIED``
  right, a known adjustment) requires an :class:`EvidenceRefV1` (https URL, retrieval instant,
  SHA-256 of the fetched document). Evidence older than the caller's maximum age is stale.
* ``quota=None`` means the endpoint is not authorised for calls at all.
* A deletion-on-termination obligation (or an unknown one) blocks ``PERSISTED_EVIDENCE``.
* ``READ_WHEN_SHOWN`` (owner decision D8, 2026-12-24) asks for everything that ``PERSISTED_EVIDENCE`` asks for, but accepts
  a *known* deletion obligation: nothing is kept outside the store that is purged. An unknown one still blocks.
* ``adjustment`` / ``timestamp`` / ``currency`` unknown blocks ``PERSISTED_EVIDENCE``; series
  with different adjustment, timestamp convention or currency are never joinable
  (:func:`assert_joinable_v1`).
* A missing registry entry is ``BLOCKED``, never a pass.

No real provider record is shipped here: rights are owner/evidence decisions. Tests use
``FICTIONAL`` providers only. The assessment is an engineering gate; it is never execution
authority and it does not accept provider terms on anyone's behalf.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, Final

from .strategy_lab_study_v1 import identity_hash_v1

_SLUG: Final = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
_CURRENCY: Final = re.compile(r"^[A-Z]{3,5}$")
_MAX_EVIDENCE_AGE_DEFAULT: Final = timedelta(days=90)


class ProviderCapabilityError(ValueError):
    """Raised for a malformed record or registry; the message is a stable code."""


class RightStateV1(StrEnum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    UNVERIFIED = "UNVERIFIED"


class TriStateV1(StrEnum):
    YES = "YES"
    NO = "NO"
    UNKNOWN = "UNKNOWN"


class BillingV1(StrEnum):
    FREE = "FREE"
    USAGE_BILLED = "USAGE_BILLED"
    SUBSCRIPTION = "SUBSCRIPTION"
    UNKNOWN = "UNKNOWN"


class AdjustmentV1(StrEnum):
    RAW = "RAW"
    SPLIT_ADJUSTED = "SPLIT_ADJUSTED"
    SPLIT_DIVIDEND_ADJUSTED = "SPLIT_DIVIDEND_ADJUSTED"
    UNKNOWN = "UNKNOWN"


class TimestampConventionV1(StrEnum):
    BAR_OPEN = "BAR_OPEN"
    BAR_CLOSE = "BAR_CLOSE"
    UNKNOWN = "UNKNOWN"


class SemanticsOriginV1(StrEnum):
    PUBLISHED = "PUBLISHED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


class PurposeV1(StrEnum):
    #: Offline engineering use of an endpoint (fixtures, cross-checks); nothing is persisted as evidence.
    ENGINEERING_FIXTURE = "ENGINEERING_FIXTURE"
    #: Raw responses stored as immutable evidence and normalised into research datasets.
    PERSISTED_EVIDENCE = "PERSISTED_EVIDENCE"
    #: Read from the licensed store when a page is shown; neither the price nor what follows from it is kept.
    READ_WHEN_SHOWN = "READ_WHEN_SHOWN"


class VerdictV1(StrEnum):
    ALLOWED = "ALLOWED"
    BLOCKED = "BLOCKED"


def _slug(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SLUG.match(value):
        raise ProviderCapabilityError(f"{name}_must_be_a_lowercase_slug")
    return value


def _aware(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ProviderCapabilityError(f"{name}_must_be_utc_aware")
    return value


@dataclass(frozen=True, slots=True)
class EvidenceRefV1:
    """Where a claim was read: the document URL, when, and the SHA-256 of the fetched bytes."""

    url: str
    retrieved_at: datetime
    sha256: str

    def __post_init__(self) -> None:
        if not isinstance(self.url, str) or not self.url.startswith("https://") or len(self.url) > 2048:
            raise ProviderCapabilityError("evidence_url_must_be_https")
        _aware(self.retrieved_at, "evidence_retrieved_at")
        if not isinstance(self.sha256, str) or not _SHA256.match(self.sha256):
            raise ProviderCapabilityError("evidence_sha256_must_be_64_lowercase_hex")

    def payload(self) -> dict[str, Any]:
        return {"url": self.url, "retrieved_at": self.retrieved_at.isoformat(), "sha256": self.sha256}


@dataclass(frozen=True, slots=True)
class RightsV1:
    storage: RightStateV1 = RightStateV1.UNVERIFIED
    caching: RightStateV1 = RightStateV1.UNVERIFIED
    redistribution: RightStateV1 = RightStateV1.UNVERIFIED
    commercial_use: RightStateV1 = RightStateV1.UNVERIFIED
    #: Must stored data be deleted when the subscription/licence ends? UNKNOWN is not NO.
    deletion_on_termination: TriStateV1 = TriStateV1.UNKNOWN

    def asserts_knowledge(self) -> bool:
        states = (self.storage, self.caching, self.redistribution, self.commercial_use)
        return any(s is not RightStateV1.UNVERIFIED for s in states) or (
            self.deletion_on_termination is not TriStateV1.UNKNOWN
        )

    def payload(self) -> dict[str, Any]:
        return {
            "storage": self.storage.value,
            "caching": self.caching.value,
            "redistribution": self.redistribution.value,
            "commercial_use": self.commercial_use.value,
            "deletion_on_termination": self.deletion_on_termination.value,
        }


@dataclass(frozen=True, slots=True)
class QuotaV1:
    """Published request limits. A limit left ``None`` is unknown, not unlimited."""

    unit: str
    per_minute: int | None = None
    per_day: int | None = None

    def __post_init__(self) -> None:
        _slug(self.unit, "quota_unit")
        for name in ("per_minute", "per_day"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ProviderCapabilityError(f"quota_{name}_must_be_a_positive_integer")
        if self.per_minute is None and self.per_day is None:
            raise ProviderCapabilityError("quota_needs_at_least_one_limit")

    def payload(self) -> dict[str, Any]:
        return {"unit": self.unit, "per_minute": self.per_minute, "per_day": self.per_day}


@dataclass(frozen=True, slots=True)
class CoverageV1:
    asset_classes: tuple[str, ...]
    history_start: date | None = None
    #: 0 = real time; ``None`` = unknown (never treated as real time).
    delay_seconds: int | None = None

    def __post_init__(self) -> None:
        if not self.asset_classes:
            raise ProviderCapabilityError("coverage_asset_classes_required")
        for item in self.asset_classes:
            _slug(item, "coverage_asset_class")
        if self.delay_seconds is not None and (
            isinstance(self.delay_seconds, bool) or not isinstance(self.delay_seconds, int) or self.delay_seconds < 0
        ):
            raise ProviderCapabilityError("coverage_delay_seconds_invalid")

    def payload(self) -> dict[str, Any]:
        return {
            "asset_classes": sorted(self.asset_classes),
            "history_start": None if self.history_start is None else self.history_start.isoformat(),
            "delay_seconds": self.delay_seconds,
        }


@dataclass(frozen=True, slots=True)
class SemanticsV1:
    """Provider-*published* price semantics. ``INFERRED`` values are kept apart from published ones."""

    adjustment: AdjustmentV1 = AdjustmentV1.UNKNOWN
    timestamp: TimestampConventionV1 = TimestampConventionV1.UNKNOWN
    currency: str | None = None
    exchange_mic: str | None = None
    origin: SemanticsOriginV1 = SemanticsOriginV1.UNKNOWN

    def __post_init__(self) -> None:
        if self.currency is not None and not _CURRENCY.match(self.currency):
            raise ProviderCapabilityError("semantics_currency_must_be_upper_case_code")
        if self.exchange_mic is not None and not re.match(r"^[A-Z0-9]{4}$", self.exchange_mic):
            raise ProviderCapabilityError("semantics_exchange_mic_must_be_four_characters")

    def asserts_knowledge(self) -> bool:
        return (
            self.adjustment is not AdjustmentV1.UNKNOWN
            or self.timestamp is not TimestampConventionV1.UNKNOWN
            or self.currency is not None
            or self.origin is not SemanticsOriginV1.UNKNOWN
        )

    def payload(self) -> dict[str, Any]:
        return {
            "adjustment": self.adjustment.value,
            "timestamp": self.timestamp.value,
            "currency": self.currency,
            "exchange_mic": self.exchange_mic,
            "origin": self.origin.value,
        }


@dataclass(frozen=True, slots=True)
class ProviderCapabilityV1:
    provider_id: str
    endpoint_id: str
    schema_id: str
    coverage: CoverageV1
    #: The plan the endpoint needs, as the provider names it; ``None`` = unknown.
    plan_required: str | None = None
    billing: BillingV1 = BillingV1.UNKNOWN
    #: ``None`` = the endpoint is not authorised for calls.
    quota: QuotaV1 | None = None
    rights: RightsV1 = RightsV1()
    semantics: SemanticsV1 = SemanticsV1()
    evidence: EvidenceRefV1 | None = None
    #: Highest evidence tier data from this endpoint could ever carry (never above T1 without a timing authority).
    evidence_tier_ceiling: str = "T0_SYNTHETIC"

    def __post_init__(self) -> None:
        _slug(self.provider_id, "provider_id")
        _slug(self.endpoint_id, "endpoint_id")
        _slug(self.schema_id, "schema_id")
        if self.evidence_tier_ceiling not in {"T0_SYNTHETIC", "T1_RETROSPECTIVE"}:
            raise ProviderCapabilityError("evidence_tier_ceiling_not_admitted")
        asserts = (
            self.billing is not BillingV1.UNKNOWN
            or self.quota is not None
            or self.plan_required is not None
            or self.rights.asserts_knowledge()
            or self.semantics.asserts_knowledge()
        )
        if asserts and self.evidence is None:
            raise ProviderCapabilityError("evidence_required_for_asserted_knowledge")

    @property
    def key(self) -> tuple[str, str]:
        return (self.provider_id, self.endpoint_id)

    def payload(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "endpoint_id": self.endpoint_id,
            "schema_id": self.schema_id,
            "coverage": self.coverage.payload(),
            "plan_required": self.plan_required,
            "billing": self.billing.value,
            "quota": None if self.quota is None else self.quota.payload(),
            "rights": self.rights.payload(),
            "semantics": self.semantics.payload(),
            "evidence": None if self.evidence is None else self.evidence.payload(),
            "evidence_tier_ceiling": self.evidence_tier_ceiling,
        }

    @property
    def content_hash(self) -> str:
        return identity_hash_v1({"kind": "provider_capability_v1", **self.payload()})


@dataclass(frozen=True, slots=True)
class CapabilityAssessmentV1:
    verdict: VerdictV1
    purpose: PurposeV1
    reasons: tuple[str, ...]
    capability_hash: str | None

    @property
    def allowed(self) -> bool:
        return self.verdict is VerdictV1.ALLOWED


def assess_capability_v1(
    capability: ProviderCapabilityV1 | None,
    purpose: PurposeV1,
    *,
    as_of: datetime,
    max_evidence_age: timedelta = _MAX_EVIDENCE_AGE_DEFAULT,
) -> CapabilityAssessmentV1:
    """Return ``ALLOWED`` only when every requirement for ``purpose`` is evidenced; else ``BLOCKED`` with reasons."""

    _aware(as_of, "as_of")
    if not isinstance(purpose, PurposeV1):
        raise ProviderCapabilityError("purpose_not_recognised")
    if capability is None:
        return CapabilityAssessmentV1(VerdictV1.BLOCKED, purpose, ("CAPABILITY_NOT_REGISTERED",), None)

    reasons: list[str] = []
    if capability.evidence is None:
        reasons.append("EVIDENCE_MISSING")
    else:
        if capability.evidence.retrieved_at > as_of:
            reasons.append("EVIDENCE_FROM_THE_FUTURE")
        elif as_of - capability.evidence.retrieved_at > max_evidence_age:
            reasons.append("EVIDENCE_STALE")

    if capability.billing is BillingV1.UNKNOWN:
        reasons.append("BILLING_UNVERIFIED")
    elif capability.billing is not BillingV1.FREE:
        reasons.append("BILLING_NOT_FREE")
    if capability.quota is None:
        reasons.append("QUOTA_NOT_AUTHORIZED")

    if purpose in (PurposeV1.PERSISTED_EVIDENCE, PurposeV1.READ_WHEN_SHOWN):
        _rights_reasons(capability.rights, reasons, may_be_purged=purpose is PurposeV1.READ_WHEN_SHOWN)
        sem = capability.semantics
        if sem.adjustment is AdjustmentV1.UNKNOWN:
            reasons.append("ADJUSTMENT_UNKNOWN")
        if sem.timestamp is TimestampConventionV1.UNKNOWN:
            reasons.append("TIMESTAMP_CONVENTION_UNKNOWN")
        if sem.currency is None:
            reasons.append("CURRENCY_UNKNOWN")
        if sem.origin is SemanticsOriginV1.UNKNOWN:
            reasons.append("SEMANTICS_ORIGIN_UNKNOWN")

    verdict = VerdictV1.BLOCKED if reasons else VerdictV1.ALLOWED
    return CapabilityAssessmentV1(verdict, purpose, tuple(sorted(set(reasons))), capability.content_hash)


def _rights_reasons(rights: RightsV1, reasons: list[str], *, may_be_purged: bool) -> None:
    if rights.storage is RightStateV1.DENIED:
        reasons.append("RIGHT_STORAGE_DENIED")
    elif rights.storage is RightStateV1.UNVERIFIED:
        reasons.append("RIGHT_STORAGE_UNVERIFIED")
    if rights.deletion_on_termination is TriStateV1.YES and not may_be_purged:
        reasons.append("DELETION_ON_TERMINATION_REQUIRED")
    elif rights.deletion_on_termination is TriStateV1.UNKNOWN:
        reasons.append("DELETION_ON_TERMINATION_UNVERIFIED")


def assert_joinable_v1(left: SemanticsV1, right: SemanticsV1) -> None:
    """Refuse to combine two series that are not provably on the same basis."""

    if AdjustmentV1.UNKNOWN in (left.adjustment, right.adjustment):
        raise ProviderCapabilityError("join_refused_adjustment_unknown")
    if left.adjustment is not right.adjustment:
        raise ProviderCapabilityError("join_refused_adjustment_mismatch")
    if TimestampConventionV1.UNKNOWN in (left.timestamp, right.timestamp):
        raise ProviderCapabilityError("join_refused_timestamp_convention_unknown")
    if left.timestamp is not right.timestamp:
        raise ProviderCapabilityError("join_refused_timestamp_convention_mismatch")
    if left.currency is None or right.currency is None:
        raise ProviderCapabilityError("join_refused_currency_unknown")
    if left.currency != right.currency:
        raise ProviderCapabilityError("join_refused_currency_mismatch")


@dataclass(frozen=True, slots=True)
class ProviderCapabilityRegistryV1:
    """An immutable set of capabilities keyed by (provider, endpoint); duplicates are refused."""

    entries: tuple[ProviderCapabilityV1, ...]

    def __post_init__(self) -> None:
        seen: set[tuple[str, str]] = set()
        for entry in self.entries:
            if not isinstance(entry, ProviderCapabilityV1):
                raise ProviderCapabilityError("registry_entry_invalid")
            if entry.key in seen:
                raise ProviderCapabilityError("registry_duplicate_entry")
            seen.add(entry.key)

    @classmethod
    def of(cls, entries: Iterable[ProviderCapabilityV1]) -> ProviderCapabilityRegistryV1:
        return cls(tuple(sorted(entries, key=lambda e: e.key)))

    def get(self, provider_id: str, endpoint_id: str) -> ProviderCapabilityV1 | None:
        for entry in self.entries:
            if entry.key == (provider_id, endpoint_id):
                return entry
        return None

    def assess(
        self,
        provider_id: str,
        endpoint_id: str,
        purpose: PurposeV1,
        *,
        as_of: datetime,
        max_evidence_age: timedelta = _MAX_EVIDENCE_AGE_DEFAULT,
    ) -> CapabilityAssessmentV1:
        return assess_capability_v1(
            self.get(provider_id, endpoint_id), purpose, as_of=as_of, max_evidence_age=max_evidence_age
        )

    @property
    def content_hash(self) -> str:
        ordered: Mapping[str, Any] = {
            "kind": "provider_capability_registry_v1",
            "entries": [e.content_hash for e in sorted(self.entries, key=lambda e: e.key)],
        }
        return identity_hash_v1(ordered)


__all__ = [
    "AdjustmentV1",
    "BillingV1",
    "CapabilityAssessmentV1",
    "CoverageV1",
    "EvidenceRefV1",
    "ProviderCapabilityError",
    "ProviderCapabilityRegistryV1",
    "ProviderCapabilityV1",
    "PurposeV1",
    "QuotaV1",
    "RightStateV1",
    "RightsV1",
    "SemanticsOriginV1",
    "SemanticsV1",
    "TimestampConventionV1",
    "TriStateV1",
    "VerdictV1",
    "assert_joinable_v1",
    "assess_capability_v1",
]
