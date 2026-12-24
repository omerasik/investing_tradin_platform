"""Phase A provider capability registry: fail-closed assessment on FICTIONAL providers only.

No real provider, price, quota or term is encoded; evidence hashes are synthetic.
"""

import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from trade_platform.provider_capability_v1 import (
    AdjustmentV1,
    BillingV1,
    CoverageV1,
    EvidenceRefV1,
    ProviderCapabilityError,
    ProviderCapabilityRegistryV1,
    ProviderCapabilityV1,
    PurposeV1,
    QuotaV1,
    RightStateV1,
    RightsV1,
    SemanticsOriginV1,
    SemanticsV1,
    TimestampConventionV1,
    TriStateV1,
    VerdictV1,
    assert_joinable_v1,
    assess_capability_v1,
)

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
EVIDENCE = EvidenceRefV1("https://fictional.example/terms", NOW - timedelta(days=3), "a" * 64)
FULL_SEMANTICS = SemanticsV1(
    AdjustmentV1.RAW, TimestampConventionV1.BAR_CLOSE, "USD", "XNAS", SemanticsOriginV1.PUBLISHED
)
FULL_RIGHTS = RightsV1(
    storage=RightStateV1.ALLOWED,
    caching=RightStateV1.ALLOWED,
    redistribution=RightStateV1.DENIED,
    commercial_use=RightStateV1.DENIED,
    deletion_on_termination=TriStateV1.NO,
)


def _capability(**overrides: object) -> ProviderCapabilityV1:
    base = ProviderCapabilityV1(
        provider_id="fictional-provider",
        endpoint_id="daily-bars",
        schema_id="ohlcv-1d",
        coverage=CoverageV1(("equity",), date(2010, 1, 1), 900),
        plan_required="free",
        billing=BillingV1.FREE,
        quota=QuotaV1("request", per_minute=5, per_day=25),
        rights=FULL_RIGHTS,
        semantics=FULL_SEMANTICS,
        evidence=EVIDENCE,
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


class ProviderCapabilityTests(unittest.TestCase):
    def test_fully_evidenced_free_endpoint_is_allowed_for_persisted_evidence(self) -> None:
        result = assess_capability_v1(_capability(), PurposeV1.PERSISTED_EVIDENCE, as_of=NOW)
        self.assertEqual(result.verdict, VerdictV1.ALLOWED)
        self.assertEqual(result.reasons, ())
        self.assertEqual(result.capability_hash, _capability().content_hash)

    def test_default_record_is_blocked_with_every_unknown_named(self) -> None:
        bare = ProviderCapabilityV1("fictional-provider", "daily-bars", "ohlcv-1d", CoverageV1(("equity",)))
        result = assess_capability_v1(bare, PurposeV1.PERSISTED_EVIDENCE, as_of=NOW)
        self.assertEqual(result.verdict, VerdictV1.BLOCKED)
        for code in (
            "EVIDENCE_MISSING",
            "BILLING_UNVERIFIED",
            "QUOTA_NOT_AUTHORIZED",
            "RIGHT_STORAGE_UNVERIFIED",
            "DELETION_ON_TERMINATION_UNVERIFIED",
            "ADJUSTMENT_UNKNOWN",
            "TIMESTAMP_CONVENTION_UNKNOWN",
            "CURRENCY_UNKNOWN",
            "SEMANTICS_ORIGIN_UNKNOWN",
        ):
            self.assertIn(code, result.reasons)

    def test_data_that_must_be_deleted_may_be_shown_but_not_stored(self) -> None:
        purged = _capability(rights=replace(FULL_RIGHTS, deletion_on_termination=TriStateV1.YES))
        stored = assess_capability_v1(purged, PurposeV1.PERSISTED_EVIDENCE, as_of=NOW)
        self.assertEqual((stored.allowed, stored.reasons), (False, ("DELETION_ON_TERMINATION_REQUIRED",)))
        self.assertTrue(assess_capability_v1(purged, PurposeV1.READ_WHEN_SHOWN, as_of=NOW).allowed)

    def test_showing_asks_for_everything_else_that_storing_asks_for(self) -> None:
        cases = {
            "DELETION_ON_TERMINATION_UNVERIFIED": {"rights": replace(FULL_RIGHTS, deletion_on_termination=TriStateV1.UNKNOWN)},
            "RIGHT_STORAGE_DENIED": {"rights": replace(FULL_RIGHTS, storage=RightStateV1.DENIED)},
            "RIGHT_STORAGE_UNVERIFIED": {"rights": replace(FULL_RIGHTS, storage=RightStateV1.UNVERIFIED)},
            "ADJUSTMENT_UNKNOWN": {"semantics": replace(FULL_SEMANTICS, adjustment=AdjustmentV1.UNKNOWN)},
            "CURRENCY_UNKNOWN": {"semantics": replace(FULL_SEMANTICS, currency=None)},
            "BILLING_NOT_FREE": {"billing": BillingV1.SUBSCRIPTION},
            "QUOTA_NOT_AUTHORIZED": {"quota": None},
            "EVIDENCE_STALE": {"evidence": replace(EVIDENCE, retrieved_at=NOW - timedelta(days=91))},
        }
        for reason, change in cases.items():
            with self.subTest(reason):
                found = assess_capability_v1(_capability(**change), PurposeV1.READ_WHEN_SHOWN, as_of=NOW)
                self.assertEqual((found.allowed, found.reasons), (False, (reason,)))

    def test_unregistered_endpoint_is_blocked(self) -> None:
        registry = ProviderCapabilityRegistryV1.of([_capability()])
        result = registry.assess("fictional-provider", "other", PurposeV1.ENGINEERING_FIXTURE, as_of=NOW)
        self.assertEqual((result.verdict, result.reasons), (VerdictV1.BLOCKED, ("CAPABILITY_NOT_REGISTERED",)))

    def test_paid_billing_is_never_allowed(self) -> None:
        for billing in (BillingV1.USAGE_BILLED, BillingV1.SUBSCRIPTION):
            result = assess_capability_v1(_capability(billing=billing), PurposeV1.ENGINEERING_FIXTURE, as_of=NOW)
            self.assertEqual(result.reasons, ("BILLING_NOT_FREE",))

    def test_deletion_on_termination_blocks_persisted_evidence_only(self) -> None:
        capability = _capability(rights=replace(FULL_RIGHTS, deletion_on_termination=TriStateV1.YES))
        persisted = assess_capability_v1(capability, PurposeV1.PERSISTED_EVIDENCE, as_of=NOW)
        self.assertEqual(persisted.reasons, ("DELETION_ON_TERMINATION_REQUIRED",))
        fixture = assess_capability_v1(capability, PurposeV1.ENGINEERING_FIXTURE, as_of=NOW)
        self.assertEqual(fixture.verdict, VerdictV1.ALLOWED)

    def test_denied_and_unverified_storage_are_distinct_reasons(self) -> None:
        denied = _capability(rights=replace(FULL_RIGHTS, storage=RightStateV1.DENIED))
        unknown = _capability(rights=replace(FULL_RIGHTS, storage=RightStateV1.UNVERIFIED))
        self.assertEqual(
            assess_capability_v1(denied, PurposeV1.PERSISTED_EVIDENCE, as_of=NOW).reasons, ("RIGHT_STORAGE_DENIED",)
        )
        self.assertEqual(
            assess_capability_v1(unknown, PurposeV1.PERSISTED_EVIDENCE, as_of=NOW).reasons,
            ("RIGHT_STORAGE_UNVERIFIED",),
        )

    def test_stale_and_future_evidence_are_blocked(self) -> None:
        old = EvidenceRefV1("https://fictional.example/terms", NOW - timedelta(days=91), "b" * 64)
        future = EvidenceRefV1("https://fictional.example/terms", NOW + timedelta(seconds=1), "b" * 64)
        self.assertEqual(
            assess_capability_v1(_capability(evidence=old), PurposeV1.ENGINEERING_FIXTURE, as_of=NOW).reasons,
            ("EVIDENCE_STALE",),
        )
        self.assertEqual(
            assess_capability_v1(_capability(evidence=future), PurposeV1.ENGINEERING_FIXTURE, as_of=NOW).reasons,
            ("EVIDENCE_FROM_THE_FUTURE",),
        )

    def test_asserted_knowledge_without_evidence_is_refused_at_construction(self) -> None:
        with self.assertRaisesRegex(ProviderCapabilityError, "evidence_required_for_asserted_knowledge"):
            _capability(evidence=None)

    def test_quota_none_means_not_authorised_and_unknown_limits_are_refused(self) -> None:
        result = assess_capability_v1(_capability(quota=None), PurposeV1.ENGINEERING_FIXTURE, as_of=NOW)
        self.assertEqual(result.reasons, ("QUOTA_NOT_AUTHORIZED",))
        with self.assertRaisesRegex(ProviderCapabilityError, "quota_needs_at_least_one_limit"):
            QuotaV1("request")
        with self.assertRaisesRegex(ProviderCapabilityError, "quota_per_day_must_be_a_positive_integer"):
            QuotaV1("request", per_day=0)

    def test_series_on_different_bases_are_never_joinable(self) -> None:
        assert_joinable_v1(FULL_SEMANTICS, FULL_SEMANTICS)
        cases = {
            "join_refused_adjustment_mismatch": replace(FULL_SEMANTICS, adjustment=AdjustmentV1.SPLIT_ADJUSTED),
            "join_refused_adjustment_unknown": replace(FULL_SEMANTICS, adjustment=AdjustmentV1.UNKNOWN),
            "join_refused_timestamp_convention_mismatch": replace(FULL_SEMANTICS, timestamp=TimestampConventionV1.BAR_OPEN),
            "join_refused_currency_mismatch": replace(FULL_SEMANTICS, currency="EUR"),
            "join_refused_currency_unknown": replace(FULL_SEMANTICS, currency=None),
        }
        for code, other in cases.items():
            with self.subTest(code=code), self.assertRaisesRegex(ProviderCapabilityError, code):
                assert_joinable_v1(FULL_SEMANTICS, other)

    def test_registry_refuses_duplicates_and_hash_is_order_independent(self) -> None:
        a = _capability()
        b = _capability(endpoint_id="quotes")
        with self.assertRaisesRegex(ProviderCapabilityError, "registry_duplicate_entry"):
            ProviderCapabilityRegistryV1.of([a, a])
        self.assertEqual(
            ProviderCapabilityRegistryV1.of([a, b]).content_hash, ProviderCapabilityRegistryV1.of([b, a]).content_hash
        )

    def test_any_field_change_changes_the_content_hash(self) -> None:
        base = _capability().content_hash
        self.assertNotEqual(base, _capability(billing=BillingV1.SUBSCRIPTION).content_hash)
        self.assertNotEqual(base, _capability(quota=QuotaV1("request", per_day=26)).content_hash)
        self.assertNotEqual(base, _capability(rights=replace(FULL_RIGHTS, caching=RightStateV1.DENIED)).content_hash)

    def test_malformed_inputs_are_refused(self) -> None:
        with self.assertRaisesRegex(ProviderCapabilityError, "evidence_url_must_be_https"):
            EvidenceRefV1("http://x.example", NOW, "a" * 64)
        with self.assertRaisesRegex(ProviderCapabilityError, "evidence_sha256_must_be_64_lowercase_hex"):
            EvidenceRefV1("https://x.example", NOW, "A" * 64)
        with self.assertRaisesRegex(ProviderCapabilityError, "evidence_retrieved_at_must_be_utc_aware"):
            EvidenceRefV1("https://x.example", datetime(2026, 1, 1), "a" * 64)
        with self.assertRaisesRegex(ProviderCapabilityError, "provider_id_must_be_a_lowercase_slug"):
            _capability(provider_id="Bad Id")
        with self.assertRaisesRegex(ProviderCapabilityError, "evidence_tier_ceiling_not_admitted"):
            _capability(evidence_tier_ceiling="T3")
        with self.assertRaisesRegex(ProviderCapabilityError, "as_of_must_be_utc_aware"):
            assess_capability_v1(_capability(), PurposeV1.ENGINEERING_FIXTURE, as_of=datetime(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
