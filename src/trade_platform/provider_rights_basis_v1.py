"""Who granted a data right: the provider, or the owner? Kept apart on purpose (offline, pure).

``provider_capability_v1`` records a right as ``ALLOWED``/``DENIED``/``UNVERIFIED``. Nothing there says
*who* allowed it. This module closes that gap for storage rights:

* A **provider grant** is a verbatim clause in a provider document that is re-checked against the
  document's bytes: the SHA-256 must match and the clause text must occur in the text of the
  document. Only a verified grant can make ``storage`` ``ALLOWED`` (caching, redistribution and commercial use stay ``UNVERIFIED``: the clauses do not cover them) or
  ``deletion_on_termination`` ``NO``.
* An **owner determination** is the owner's own decision about how this private research tool will
  use data. It is recorded and shown as such, and it never changes a provider right: a provider whose
  terms are silent on storage stays ``UNVERIFIED`` and persistent admission stays ``BLOCKED``,
  whatever the owner says. An owner determination may only widen *engineering-fixture* use, which
  persists nothing as evidence.

Silence in a provider document is not a grant (``CLAUDE.md``: fail closed on ambiguity).
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Final

from .provider_capability_v1 import (
    AdjustmentV1,
    BillingV1,
    CoverageV1,
    EvidenceRefV1,
    ProviderCapabilityV1,
    QuotaV1,
    RightStateV1,
    RightsV1,
    SemanticsV1,
    TriStateV1,
)

_MIN_CLAUSE_CHARS: Final = 24


class RightsBasisError(ValueError):
    """Raised with a stable code when a grant cannot be verified."""


class RightsBasisV1(StrEnum):
    PROVIDER_GRANT = "PROVIDER_GRANT"
    NONE = "NONE"


def _normalise(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip().lower()


@dataclass(frozen=True, slots=True)
class ProviderGrantV1:
    """Verbatim provider clauses that grant storage/caching and say nothing is deleted on termination."""

    document: EvidenceRefV1
    storage_clause: str
    no_deletion_clause: str | None = None

    def __post_init__(self) -> None:
        for name, clause in (("storage_clause", self.storage_clause), ("no_deletion_clause", self.no_deletion_clause)):
            if clause is not None and (not isinstance(clause, str) or len(clause.strip()) < _MIN_CLAUSE_CHARS):
                raise RightsBasisError(f"{name}_too_short_to_be_a_clause")

    def verify(self, document_bytes: bytes) -> ProviderGrantV1:
        """Return ``self`` only if the bytes are the evidenced document and contain every clause."""
        if hashlib.sha256(document_bytes).hexdigest() != self.document.sha256:
            raise RightsBasisError("grant_document_hash_mismatch")
        if document_bytes[:5] == b"%PDF-":
            raise RightsBasisError("grant_document_not_machine_checkable_text")
        text = _normalise(document_bytes.decode("utf-8", errors="replace"))
        for name, clause in (("storage_clause", self.storage_clause), ("no_deletion_clause", self.no_deletion_clause)):
            if clause is not None and _normalise(clause) not in text:
                raise RightsBasisError(f"grant_{name}_not_found_in_document")
        return self


@dataclass(frozen=True, slots=True)
class OwnerDeterminationV1:
    """The owner's own position. Recorded verbatim; never a provider right."""

    reference: str
    statement: str
    determined_at: datetime

    def __post_init__(self) -> None:
        if not self.reference.strip() or not self.statement.strip():
            raise RightsBasisError("owner_determination_incomplete")
        if self.determined_at.tzinfo is None or self.determined_at.utcoffset() is None:
            raise RightsBasisError("owner_determination_time_must_be_aware")

    def receipt(self) -> dict[str, Any]:
        return {
            "kind": "OWNER_DETERMINATION", "reference": self.reference, "statement": self.statement,
            "determined_at": self.determined_at.isoformat(), "is_provider_granted_right": False,
        }


def rights_from_grant_v1(grant: ProviderGrantV1 | None, *, verified: bool) -> tuple[RightsV1, RightsBasisV1]:
    """Rights a capability may carry: ALLOWED only for a grant whose document check passed."""
    if grant is None or not verified:
        return RightsV1(), RightsBasisV1.NONE
    return RightsV1(
        storage=RightStateV1.ALLOWED,  # caching/redistribution/commercial use are not evidenced by these clauses
        deletion_on_termination=TriStateV1.NO if grant.no_deletion_clause is not None else TriStateV1.UNKNOWN,
    ), RightsBasisV1.PROVIDER_GRANT


def build_capability_v1(
    *, provider_id: str, endpoint_id: str, schema_id: str, coverage: CoverageV1, plan_required: str,
    quota: QuotaV1, semantics: SemanticsV1, evidence: EvidenceRefV1, grant: ProviderGrantV1 | None,
    grant_document: bytes | None, evidence_tier_ceiling: str = "T1_RETROSPECTIVE",
) -> tuple[ProviderCapabilityV1, RightsBasisV1]:
    """A free-plan capability whose rights come only from a verified provider grant.

    Without ``grant`` (or when its document does not verify) storage stays ``UNVERIFIED`` and the
    capability is ``BLOCKED`` for ``PERSISTED_EVIDENCE``. A failed verification is raised, never
    downgraded silently, so a mis-stated grant cannot be mistaken for silence.
    """
    verified = False
    if grant is not None:
        if grant_document is None:
            raise RightsBasisError("grant_document_not_supplied")
        grant.verify(grant_document)
        verified = True
    rights, basis = rights_from_grant_v1(grant, verified=verified)
    if semantics.adjustment is AdjustmentV1.UNKNOWN:
        raise RightsBasisError("semantics_adjustment_unknown")
    capability = ProviderCapabilityV1(
        provider_id=provider_id, endpoint_id=endpoint_id, schema_id=schema_id, coverage=coverage,
        plan_required=plan_required, billing=BillingV1.FREE, quota=quota, rights=rights, semantics=semantics,
        evidence=evidence, evidence_tier_ceiling=evidence_tier_ceiling)
    return capability, basis


__all__ = [
    "OwnerDeterminationV1", "ProviderGrantV1", "RightsBasisError", "RightsBasisV1",
    "build_capability_v1", "rights_from_grant_v1",
]
