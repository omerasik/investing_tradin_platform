"""The newest recorded close of a share as the ratio engine wants it: bound to its source and refused with a reason. ``RESEARCH_ONLY``.

Owner decision D8 (2026-12-24): prices that have to be deleted when their licence ends may be used for price ratios if they are
read when a page is shown and never stored. The engine admits them for ``READ_WHEN_SHOWN`` only; for stored evidence they stay
blocked. ``MASSIVE_CLOSES_V1`` says what the provider's published terms grant. It is a reading of a document, not an acceptance:
the store exists only where the account holder recorded an acceptance, and nothing is read once that licence has ended.

The reading gets old after 90 days, as for every provider. Then the ratios are refused until the terms were read again.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Final

from .fundamentals_market_evidence_v1 import (
    PRICE_QUANTUM,
    R_CAPABILITY_BLOCKED,
    R_NO_BAR,
    R_SEMANTICS,
    EquityMarketEvidenceV1,
    unavailable_market_evidence_v1,
)
from .fundamentals_ratio_engine_v1 import (
    MarketAdmissionPolicyV1,
    MarketEvidenceRegistryV1,
    MarketObservationV1,
)
from .massive_eod_v1 import HOST_V1, TERMS_V1, TERMS_VERSION_V1
from .nyse_calendar_v1 import nyse_open_v1, nyse_sessions_v1
from .provider_capability_v1 import (
    AdjustmentV1,
    BillingV1,
    CoverageV1,
    EvidenceRefV1,
    ProviderCapabilityV1,
    PurposeV1,
    QuotaV1,
    RightStateV1,
    RightsV1,
    SemanticsOriginV1,
    SemanticsV1,
    TimestampConventionV1,
    TriStateV1,
    assess_capability_v1,
)
from .share_prices_v1 import SharePriceSetV1
from .strategy_lab_study_v1 import identity_hash_v1

R_NOT_RECORDED: Final = "NO_RECORDED_PRICE_OF_THIS_SHARE"
READ_WHEN_SHOWN_POLICY_V1: Final = MarketAdmissionPolicyV1(purpose=PurposeV1.READ_WHEN_SHOWN)

#: Section 1 grants storing for personal, non-business use; section 8 asks for deletion within 30 days after the licence ends;
#: section 3 forbids passing the data on. The daily bars are asked for with ``adjusted=false``.
MASSIVE_CLOSES_V1: Final = ProviderCapabilityV1(
    provider_id="massive", endpoint_id="us-stocks-daily-bars", schema_id="us-stocks-daily-bars-unadjusted",
    coverage=CoverageV1(("equity",)), plan_required="Stocks Basic", billing=BillingV1.FREE, quota=QuotaV1("requests", per_minute=5),
    rights=RightsV1(storage=RightStateV1.ALLOWED, caching=RightStateV1.ALLOWED, redistribution=RightStateV1.DENIED,
                    commercial_use=RightStateV1.DENIED, deletion_on_termination=TriStateV1.YES),
    semantics=SemanticsV1(AdjustmentV1.RAW, TimestampConventionV1.BAR_OPEN, "USD", None, SemanticsOriginV1.PUBLISHED),
    evidence=EvidenceRefV1(TERMS_V1, datetime(2026, 12, 24, 13, 14, 51, tzinfo=UTC),
                           "e0109866b949379c2affa9cfa843f18abbe864a49b1ea0bc9a4c4fb14aae41ef"),  # pragma: allowlist secret
    evidence_tier_ceiling="T1_RETROSPECTIVE")


def recorded_close_evidence_v1(prices: SharePriceSetV1, *, instrument_id: str, symbol: str, venue: str, as_of: datetime) -> EquityMarketEvidenceV1:
    """The newest close whose session was over at ``as_of``, if the store had it by then."""
    capability = replace(MASSIVE_CLOSES_V1, evidence_tier_ceiling="T0_SYNTHETIC") if prices.invented else MASSIVE_CLOSES_V1
    assessment = assess_capability_v1(capability, PurposeV1.READ_WHEN_SHOWN, as_of=as_of.astimezone(UTC))
    if not assessment.allowed:
        return unavailable_market_evidence_v1(R_CAPABILITY_BLOCKED, *assessment.reasons)
    found = prices.shares.get((symbol, venue))
    if found is None or not found.prices:
        return unavailable_market_evidence_v1(R_NOT_RECORDED)
    if found.currency != capability.semantics.currency:
        return unavailable_market_evidence_v1(R_SEMANTICS)
    closed_at = dict(nyse_sessions_v1(found.first, found.last).sessions)
    over = [bar for bar in found.prices if closed_at[bar.opened] <= as_of]
    if prices.fetched_at > as_of or not over:
        return unavailable_market_evidence_v1(R_NO_BAR)
    bar = over[-1]
    close_at, evidence_sha256 = closed_at[bar.opened].astimezone(UTC), found.evidence_sha256()
    # The shelf has compared the exact answers with their receipt; the payload names what was read from them.
    payload = json.dumps({"symbol": symbol, "venue": venue, "opened": bar.opened.isoformat(), "close": format(bar.close, "f"),
                          "currency": found.currency, "answers_sha256": evidence_sha256}, sort_keys=True, separators=(",", ":")).encode()
    unsigned = MarketObservationV1(
        instrument_id=instrument_id, provider_id=capability.provider_id, endpoint_id=capability.endpoint_id, dataset_id=capability.schema_id,
        price=bar.close.quantize(PRICE_QUANTUM), currency=found.currency, adjustment=capability.semantics.adjustment, observed_at=close_at,
        ingested_at=prices.fetched_at.astimezone(UTC), raw_payload_sha256=hashlib.sha256(payload).hexdigest(), content_sha256="0" * 64)
    observation = replace(unsigned, content_sha256=unsigned.expected_content_sha256())
    splits = tuple(item.day for item in found.splits if nyse_open_v1(item.day) <= as_of)
    return EquityMarketEvidenceV1(
        reason=None, observation=observation, capability=capability, registry=MarketEvidenceRegistryV1.of([payload]), policy=READ_WHEN_SHOWN_POLICY_V1,
        bar_open_at=bar.opened.astimezone(UTC), bar_close_at=close_at,
        source={"provider": f"{prices.provider} (invented)" if prices.invented else prices.provider, "dataset": capability.endpoint_id,
                "dataset_version": prices.last.isoformat(), "terms_version": TERMS_VERSION_V1, "authorization_reference": "owner decision D8, 2026-12-24",
                "exchange": venue, "provenance_uri": HOST_V1, "capability_hash": assessment.capability_hash or ""},
        split_event_dates=splits, window_start=nyse_open_v1(found.first),
        selection_hash=identity_hash_v1({
            "selection_version": "recorded-close-v1", "observation": observation.content_sha256, "capability_hash": assessment.capability_hash,
            "split_dates": [day.isoformat() for day in splits], "policy": READ_WHEN_SHOWN_POLICY_V1.identity()}))


__all__ = ["MASSIVE_CLOSES_V1", "READ_WHEN_SHOWN_POLICY_V1", "R_NOT_RECORDED", "recorded_close_evidence_v1"]
