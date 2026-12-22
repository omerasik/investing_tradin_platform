"""Phase 2B-1 opportunity card: explicit families, PIT-safe, content-addressed, never a score (offline)."""

from __future__ import annotations

import dataclasses
import json
import os
import socket
import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.investment_engine_v2 import InvalidationRuleV2, RuleOperator, RulePeriodBasis
from trade_platform.opportunity_card_v1 import (
    AUTHORITY_NOT_VALIDATED,
    CONFIDENCE_BASIS_V1,
    COVERAGE_NOT_LOADED,
    POLICY_BINDING_V1,
    AssetClassV1,
    CardInvalidationRuleV1,
    CardStatusV1,
    CostRiskInputV1,
    EvidenceFamilyV1,
    EvidenceSectionV1,
    ObservationV1,
    OpportunityCardError,
    SectionStateV1,
    ThesisClaimV1,
    ThesisV1,
    assert_card_output_safe_v1,
    build_opportunity_card_v1,
)
from trade_platform.pit_evidence_coverage_v1 import (
    FamilyCoverageView,
    InstrumentCoverageView,
    PitEvidenceCoveragePage,
)

AS_OF = datetime(2026, 8, 10, 1, 0, tzinfo=UTC)
EXPIRES = AS_OF + timedelta(days=5)
FORBIDDEN = {"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"}
T0, T1, T3 = EvidenceTierV1.T0_SYNTHETIC, EvidenceTierV1.T1_RETROSPECTIVE, EvidenceTierV1.T3_PUBLICATION_TIME
M, U, NA = SectionStateV1.MEASURED, SectionStateV1.UNAVAILABLE, SectionStateV1.NOT_APPLICABLE
TECH, DERIV, FUND, MACRO = (EvidenceFamilyV1.TECHNICAL, EvidenceFamilyV1.DERIVATIVES,
                            EvidenceFamilyV1.FUNDAMENTAL, EvidenceFamilyV1.MACRO)
ROOT = Path(__file__).resolve().parents[1]


def _obs(evidence_id: str, metric: str, value: str, *, tier: EvidenceTierV1 = T0, unit: str = "USDT",
         knowledge_at: datetime = AS_OF - timedelta(minutes=30),
         effective_at: datetime = AS_OF - timedelta(days=1, hours=1), source_ref: str = "fixture:t0") -> ObservationV1:
    return ObservationV1(evidence_id, metric, Decimal(value), unit, tier, knowledge_at, effective_at, source_ref)


def _macro_section(**overrides: object) -> EvidenceSectionV1:
    """Global macro section (T0 fixture shaped like a vintage-aware policy-rate release)."""
    item = dataclasses.replace(_obs(
        "macro-policy-rate-2026-07", "policy_rate", "4.33", tier=T0, unit="percent",
        knowledge_at=datetime(2026, 8, 1, 4, 0, tzinfo=UTC), effective_at=datetime(2026, 7, 31, tzinfo=UTC),
        source_ref="fixture:pit-macro:policy-rate"), **overrides)  # type: ignore[arg-type]
    return EvidenceSectionV1(MACRO, M, (item,))


def _btc_sections(**technical: object) -> list[EvidenceSectionV1]:
    close = dataclasses.replace(_obs("btc-d1-close-20260809", "close", "60000.50",
                                     source_ref="fixture:t0:daily-bar-shape:btcusdt"), **technical)  # type: ignore[arg-type]
    high = _obs("btc-d1-high20-20260809", "trailing_20d_high", "61000", source_ref="fixture:t0:daily-bar-shape:btcusdt")
    return [EvidenceSectionV1(TECH, M, (close, high)),
            EvidenceSectionV1(DERIV, U, reason="DERIVATIVES_SOURCE_NOT_ADMITTED"),
            EvidenceSectionV1(FUND, NA),
            _macro_section()]


def _btc_thesis(**overrides: object) -> ThesisV1:
    base = ThesisV1(
        thesis_version="btc-range-breakout-review-v1",
        statement="Daily close is within 2% of the trailing 20-day high; review for a possible range breakout.",
        horizon_days=10,
        claims=(ThesisClaimV1("Close near the trailing 20-day high.",
                              ("btc-d1-close-20260809", "btc-d1-high20-20260809")),),
        counterpoints=(ThesisClaimV1("Policy rate remains restrictive.", ("macro-policy-rate-2026-07",)),),
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]


def _btc_rule(threshold: str = "55000", operator: RuleOperator = RuleOperator.BELOW,
              metric: str = "close") -> CardInvalidationRuleV1:
    return CardInvalidationRuleV1("close-below-range-floor", "btc-d1-close-20260809",
                                  InvalidationRuleV2(metric, operator, Decimal(threshold)))


def _btc(**overrides: object) -> object:
    kwargs: dict[str, object] = {
        "instrument_id": "BYBIT:BTCUSDT", "asset_class": AssetClassV1.CRYPTO_PERPETUAL, "as_of": AS_OF,
        "expires_at": EXPIRES, "thesis": _btc_thesis(), "sections": _btc_sections(),
        "invalidation_rules": (_btc_rule(),)}
    kwargs.update(overrides)
    return build_opportunity_card_v1(**kwargs)  # type: ignore[arg-type]


def _equity(**overrides: object) -> object:
    revenue = _obs("sec-0000000001-26-000001-revenue", "revenue", "1000000000", tier=T0, unit="USD",
                   knowledge_at=datetime(2026, 8, 1, 13, 30, tzinfo=UTC),
                   effective_at=datetime(2026, 6, 30, tzinfo=UTC),
                   source_ref="fixture:sec-shaped:accession-0000000001-26-000001")
    margin = _obs("sec-0000000001-26-000001-op-margin", "operating_margin", "0.21", tier=T0, unit="ratio",
                  knowledge_at=datetime(2026, 8, 1, 13, 30, tzinfo=UTC),
                  effective_at=datetime(2026, 6, 30, tzinfo=UTC),
                  source_ref="fixture:sec-shaped:accession-0000000001-26-000001")
    kwargs: dict[str, object] = {
        "instrument_id": "XNAS:FIXTURECO", "asset_class": AssetClassV1.US_EQUITY, "as_of": AS_OF,
        "expires_at": EXPIRES,
        "thesis": ThesisV1("fixtureco-margin-review-v1", "Operating margin held above 20% in the latest 10-Q.", 90,
                           (ThesisClaimV1("Margin above 20%.", ("sec-0000000001-26-000001-op-margin",)),)),
        "sections": [EvidenceSectionV1(TECH, U, reason="NO_ADMISSIBLE_EQUITY_PRICE_SOURCE"),
                     EvidenceSectionV1(DERIV, NA), EvidenceSectionV1(FUND, M, (revenue, margin)), _macro_section()],
        "invalidation_rules": (CardInvalidationRuleV1(
            "margin-below-floor", "sec-0000000001-26-000001-op-margin",
            InvalidationRuleV2("operating_margin", RuleOperator.BELOW, Decimal("0.15"))),)}
    kwargs.update(overrides)
    return build_opportunity_card_v1(**kwargs)  # type: ignore[arg-type]


def _coverage(as_of: datetime = AS_OF, latest: datetime | None = AS_OF - timedelta(hours=1)) -> PitEvidenceCoveragePage:
    family = FamilyCoverageView(
        family="PRICE_CANDLES_DEVELOPMENT", scope="INSTRUMENT", status="PRESENT", staleness_assessment="UNASSESSED",
        latest_knowledge_time=latest, latest_effective_time=latest, row_count=20, row_count_capped=False,
        evidence_class="T1_RETROSPECTIVE", reasons=[])
    return PitEvidenceCoveragePage(
        state="AVAILABLE", as_of=as_of, limit=10, returned=1, truncated=False, row_cap=1000, stale_after_seconds={},
        instruments=[InstrumentCoverageView(instrument_id="BYBIT:BTCUSDT", families=[family])], reasons=[],
        content_hash="a" * 64)


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return {str(key).lower() for key in value} | {k for inner in value.values() for k in _keys(inner)}
    if isinstance(value, list):
        return {k for inner in value for k in _keys(inner)}
    return set()


class IdentityTest(unittest.TestCase):
    def test_same_inputs_same_hash_and_id(self) -> None:
        first, second = _btc(), _btc()
        self.assertEqual(first.content_hash, second.content_hash)  # type: ignore[attr-defined]
        self.assertEqual(first.card_id, second.card_id)  # type: ignore[attr-defined]
        self.assertEqual(64, len(first.content_hash))  # type: ignore[attr-defined]

    def test_hash_is_identical_in_a_separate_process(self) -> None:
        code = ("import sys; sys.path.insert(0, 'tests'); import test_opportunity_card_v1 as t; "
                "print(t._btc().content_hash)")
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), os.environ.get("PYTHONPATH", "")])}
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                                check=True, timeout=60)
        self.assertEqual(_btc().content_hash, result.stdout.strip())  # type: ignore[attr-defined]

    def test_equal_decimals_hash_equally_and_a_changed_value_changes_the_hash(self) -> None:
        base = _btc()
        same = _btc(sections=_btc_sections(value=Decimal("60000.500")))
        other = _btc(sections=_btc_sections(value=Decimal("60000.51")))
        self.assertEqual(base.content_hash, same.content_hash)  # type: ignore[attr-defined]
        self.assertNotEqual(base.content_hash, other.content_hash)  # type: ignore[attr-defined]

    def test_section_order_is_not_identity(self) -> None:
        self.assertEqual(_btc().content_hash,  # type: ignore[attr-defined]
                         _btc(sections=list(reversed(_btc_sections()))).content_hash)  # type: ignore[attr-defined]

    def test_payload_is_json_serializable_and_carries_its_identity(self) -> None:
        card = _btc()
        payload = card.payload()  # type: ignore[attr-defined]
        json.dumps(payload)
        self.assertEqual(card.content_hash, payload["content_hash"])  # type: ignore[attr-defined]
        self.assertEqual(AUTHORITY_NOT_VALIDATED, payload["authority"])


class SectionStateTest(unittest.TestCase):
    def test_every_family_must_be_stated_exactly_once(self) -> None:
        sections = _btc_sections()
        with self.assertRaisesRegex(OpportunityCardError, "every_family"):
            _btc(sections=sections[:3])
        with self.assertRaisesRegex(OpportunityCardError, "every_family"):
            _btc(sections=[*sections[:3], sections[1]])

    def test_unavailable_needs_a_reason_code_for_each_family(self) -> None:
        for family in EvidenceFamilyV1:
            with self.subTest(family=family), self.assertRaisesRegex(OpportunityCardError, "unavailable_reason"):
                EvidenceSectionV1(family, U)
            with self.subTest(family=family), self.assertRaisesRegex(OpportunityCardError, "unavailable_reason"):
                EvidenceSectionV1(family, U, reason="not a code")

    def test_measured_needs_observations_and_no_reason(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "measured_section_without"):
            EvidenceSectionV1(TECH, M)
        with self.assertRaisesRegex(OpportunityCardError, "measured_section_with_reason"):
            EvidenceSectionV1(TECH, M, (_obs("btc-x-1", "close", "1"),), reason="SOMETHING")
        with self.assertRaisesRegex(OpportunityCardError, "unmeasured_section_with"):
            EvidenceSectionV1(TECH, U, (_obs("btc-x-1", "close", "1"),), reason="SOMETHING")

    def test_not_applicable_is_fixed_by_asset_class_and_distinct_from_unavailable(self) -> None:
        sections = _btc_sections()
        with self.assertRaisesRegex(OpportunityCardError, "not_applicable_must_match"):
            _btc(sections=[*sections[:2], EvidenceSectionV1(FUND, U, reason="NO_FILINGS"), sections[3]])
        with self.assertRaisesRegex(OpportunityCardError, "not_applicable_must_match"):
            _btc(sections=[sections[0], EvidenceSectionV1(DERIV, NA), *sections[2:]])
        with self.assertRaisesRegex(OpportunityCardError, "not_applicable_reason_is_fixed"):
            EvidenceSectionV1(FUND, NA, reason="CALLER_CHOSEN")
        payload = _btc().payload()  # type: ignore[attr-defined]
        states = {section["family"]: (section["state"], section["reason"]) for section in payload["sections"]}
        self.assertEqual(("NOT_APPLICABLE", "NOT_APPLICABLE_FOR_CRYPTO_PERPETUAL"), states["FUNDAMENTAL"])
        self.assertEqual(("UNAVAILABLE", "DERIVATIVES_SOURCE_NOT_ADMITTED"), states["DERIVATIVES"])

    def test_a_card_without_any_measured_evidence_is_refused(self) -> None:
        sections = [EvidenceSectionV1(TECH, U, reason="NONE"), EvidenceSectionV1(DERIV, U, reason="NONE"),
                    EvidenceSectionV1(FUND, NA), EvidenceSectionV1(MACRO, U, reason="NONE")]
        with self.assertRaisesRegex(OpportunityCardError, "card_without_measured_evidence"):
            _btc(sections=sections, thesis=_btc_thesis(counterpoints=()), invalidation_rules=())

    def test_empty_evidence_refusal_is_a_stable_card_error_for_every_asset_class(self) -> None:
        """Regression (architect review on bba883f): never a raw ValueError from min() over no tiers."""
        for asset_class, instrument in ((AssetClassV1.CRYPTO_PERPETUAL, "BYBIT:BTCUSDT"),
                                        (AssetClassV1.US_EQUITY, "XNAS:FIXTURECO")):
            not_applicable = {FUND} if asset_class is AssetClassV1.CRYPTO_PERPETUAL else {DERIV}
            sections = [EvidenceSectionV1(family, NA) if family in not_applicable
                        else EvidenceSectionV1(family, U, reason="NO_EVIDENCE_LOADED") for family in EvidenceFamilyV1]
            thesis = ThesisV1("empty-evidence-v1", "No evidence.", 5, (ThesisClaimV1("none", ("absent-1",)),))
            with self.subTest(asset_class=asset_class), self.assertRaises(OpportunityCardError) as caught:
                build_opportunity_card_v1(instrument_id=instrument, asset_class=asset_class, as_of=AS_OF,
                                          expires_at=EXPIRES, thesis=thesis, sections=sections)
            self.assertIs(OpportunityCardError, type(caught.exception))
            self.assertEqual("card_without_measured_evidence", str(caught.exception))

    def test_duplicate_evidence_ids_are_refused(self) -> None:
        sections = _btc_sections()
        duplicate = EvidenceSectionV1(MACRO, M, (_obs("btc-d1-close-20260809", "policy_rate", "4", tier=T0),))
        with self.assertRaisesRegex(OpportunityCardError, "evidence_id_duplicated"):
            _btc(sections=[*sections[:3], duplicate])


class PointInTimeTest(unittest.TestCase):
    FUTURE = AS_OF + timedelta(seconds=1)

    def test_future_knowledge_is_refused_for_every_family(self) -> None:
        late = {"knowledge_at": self.FUTURE}
        with self.assertRaisesRegex(OpportunityCardError, "knowledge_after_as_of"):
            _btc(sections=_btc_sections(**late))
        sections = _btc_sections()
        derivatives = EvidenceSectionV1(DERIV, M, (_obs("btc-funding-1", "funding_rate", "0.0001",
                                                        knowledge_at=self.FUTURE, unit="ratio"),))
        with self.assertRaisesRegex(OpportunityCardError, "knowledge_after_as_of"):
            _btc(sections=[sections[0], derivatives, *sections[2:]])
        with self.assertRaisesRegex(OpportunityCardError, "knowledge_after_as_of"):
            _btc(sections=[*sections[:3], _macro_section(knowledge_at=self.FUTURE)])
        equity = _equity()
        fundamentals = EvidenceSectionV1(FUND, M, (_obs("sec-late-revenue", "revenue", "1", tier=T0, unit="USD",
                                                        knowledge_at=self.FUTURE),))
        claim = ThesisV1("late-v1", "late", 30, (ThesisClaimV1("late", ("sec-late-revenue",)),))
        with self.assertRaisesRegex(OpportunityCardError, "knowledge_after_as_of"):
            _equity(sections=[equity.sections[0], equity.sections[1], fundamentals, equity.sections[3]],  # type: ignore[attr-defined]
                    thesis=claim, invalidation_rules=())

    def test_knowledge_exactly_at_as_of_is_admitted(self) -> None:
        card = _btc(sections=_btc_sections(knowledge_at=AS_OF))
        self.assertEqual(CardStatusV1.REVIEW_REQUIRED, card.status)  # type: ignore[attr-defined]

    def test_effective_after_knowledge_is_refused(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "effective_after_knowledge"):
            _obs("btc-x-1", "close", "1", knowledge_at=AS_OF - timedelta(days=2), effective_at=AS_OF - timedelta(days=1))

    def test_naive_times_are_refused(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "timezone_aware"):
            _obs("btc-x-1", "close", "1", knowledge_at=datetime(2026, 8, 9))
        with self.assertRaisesRegex(OpportunityCardError, "timezone_aware"):
            _btc(as_of=datetime(2026, 8, 10))

    def test_coverage_is_projected_and_must_not_postdate_as_of(self) -> None:
        card = _btc(coverage=_coverage())
        supporting = card.payload()["supporting_data"]  # type: ignore[attr-defined]
        self.assertEqual("a" * 64, supporting["coverage_content_hash"])
        self.assertEqual("PRICE_CANDLES_DEVELOPMENT", supporting["families"][0]["family"])
        self.assertEqual(COVERAGE_NOT_LOADED, _btc().payload()["supporting_data_reason"])  # type: ignore[attr-defined]
        with self.assertRaisesRegex(OpportunityCardError, "coverage_after_as_of"):
            _btc(coverage=_coverage(as_of=self.FUTURE))
        with self.assertRaisesRegex(OpportunityCardError, "coverage_knowledge_after_as_of"):
            _btc(coverage=_coverage(latest=self.FUTURE))


class ClaimCeilingTest(unittest.TestCase):
    def test_ceiling_is_the_lowest_tier_used(self) -> None:
        card = _btc()
        self.assertEqual(T0, card.tier_ceiling)  # type: ignore[attr-defined]
        self.assertEqual("ENGINEERING_FIXTURE_NO_ECONOMIC_CLAIM", card.payload()["claim_scope"])  # type: ignore[attr-defined]
        # Tier-mapping check only: the T0 fixture values are relabelled to exercise the T1 ceiling branch.
        sections = _btc_sections()
        relabelled = EvidenceSectionV1(TECH, M, tuple(dataclasses.replace(item, tier=T1)
                                                      for item in sections[0].observations))
        t1_only = _btc(sections=[relabelled, *sections[1:3],
                                 EvidenceSectionV1(MACRO, U, reason="ALFRED_NOT_ADMITTED")],
                       thesis=_btc_thesis(counterpoints=()))
        self.assertEqual(T1, t1_only.tier_ceiling)  # type: ignore[attr-defined]
        self.assertEqual("DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM", t1_only.payload()["claim_scope"])  # type: ignore[attr-defined]

    def test_performance_metrics_are_refused_below_t3(self) -> None:
        for tier in (T0, T1, EvidenceTierV1.T2_EVENT_TIME):
            with self.subTest(tier=tier), self.assertRaisesRegex(OpportunityCardError, "performance_metric"):
                _obs("btc-perf-1", "net_return", "0.1", tier=tier, unit="ratio")
        allowed = _obs("btc-perf-1", "net_return", "0.1", tier=T3, unit="ratio")
        self.assertEqual("net_return", allowed.metric)

    def test_a_t3_card_is_still_not_validated(self) -> None:
        sections = _btc_sections()
        technical = EvidenceSectionV1(TECH, M, tuple(dataclasses.replace(item, tier=T3)
                                                     for item in sections[0].observations))
        card = _btc(sections=[technical, *sections[1:3], _macro_section(tier=T3)])
        self.assertEqual("REVIEW_MATERIAL_NOT_VALIDATED", card.payload()["claim_scope"])  # type: ignore[attr-defined]
        self.assertEqual(AUTHORITY_NOT_VALIDATED, card.payload()["authority"])  # type: ignore[attr-defined]


class ForbiddenOutputTest(unittest.TestCase):
    def test_cards_carry_no_forbidden_key_and_confidence_is_not_a_number(self) -> None:
        for card in (_btc(), _equity(), _btc(coverage=_coverage())):
            payload = card.payload()  # type: ignore[attr-defined]
            self.assertFalse(FORBIDDEN & _keys(payload))
            self.assertIsInstance(payload["confidence"], dict)
            self.assertEqual(CONFIDENCE_BASIS_V1, payload["confidence"]["basis"])
            assert_card_output_safe_v1(payload)

    def test_the_asserter_refuses_forbidden_keys_and_numeric_confidence(self) -> None:
        for bad in ({"rank": 1}, {"nested": [{"score": "x"}]}, {"confidence": 0.7},
                    {"x": {"probability": Decimal("0.6")}}, {"confidence": 3}):
            with self.subTest(bad=bad), self.assertRaises(OpportunityCardError):
                assert_card_output_safe_v1(bad)
        assert_card_output_safe_v1({"confidence": {"basis": "x", "open_contradictions": True}})

    def test_score_and_rank_metrics_never_reach_a_card(self) -> None:
        for metric in ("quality_score", "score", "rank", "momentum_rank", "expected_return"):
            with self.subTest(metric=metric), self.assertRaisesRegex(OpportunityCardError, "rank_or_score"):
                _obs("eq-x-1", metric, "1", tier=T0)


class InvalidationTest(unittest.TestCase):
    def test_unbreached_rule_leaves_review_required(self) -> None:
        card = _btc()
        self.assertEqual(CardStatusV1.REVIEW_REQUIRED, card.status)  # type: ignore[attr-defined]
        self.assertEqual([False], [rule["breached"] for rule in card.payload()["invalidation"]])  # type: ignore[attr-defined]

    def test_breach_invalidates_deterministically(self) -> None:
        first = _btc(invalidation_rules=(_btc_rule("60001"),))
        second = _btc(invalidation_rules=(_btc_rule("60001"),))
        self.assertEqual(CardStatusV1.INVALIDATED, first.status)  # type: ignore[attr-defined]
        self.assertEqual(("close-below-range-floor",), first.breached_rules)  # type: ignore[attr-defined]
        self.assertEqual(first.content_hash, second.content_hash)  # type: ignore[attr-defined]
        self.assertEqual(["close-below-range-floor"],
                         first.payload()["confidence"]["breached_invalidation_rules"])  # type: ignore[attr-defined]
        above = _btc(invalidation_rules=(_btc_rule("60000", RuleOperator.ABOVE),))
        self.assertEqual(CardStatusV1.INVALIDATED, above.status)  # type: ignore[attr-defined]

    def test_rule_with_a_period_basis_the_card_cannot_check_is_rejected(self) -> None:
        rule = InvalidationRuleV2("operating_margin", RuleOperator.BELOW, Decimal("0.15"), RulePeriodBasis.ANNUAL)
        with self.assertRaisesRegex(OpportunityCardError, "invalidation_rule_period_basis_unverifiable"):
            CardInvalidationRuleV1("margin-below-floor", "operating-margin-1", rule)

    def test_rule_must_bind_to_a_cited_observation_of_the_same_metric(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "rule_metric_differs"):
            _btc(invalidation_rules=(_btc_rule(metric="trailing_20d_high"),))
        stray = CardInvalidationRuleV1("stray-rule", "not-on-card-1",
                                       InvalidationRuleV2("close", RuleOperator.BELOW, Decimal("1")))
        with self.assertRaisesRegex(OpportunityCardError, "cited_evidence_not_on_card"):
            _btc(invalidation_rules=(stray,))
        with self.assertRaisesRegex(OpportunityCardError, "rule_ids_duplicated"):
            _btc(invalidation_rules=(_btc_rule(), _btc_rule("1")))

    def test_claims_and_counterpoints_must_cite_card_evidence(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "claim_must_cite_evidence"):
            ThesisClaimV1("no evidence", ())
        thesis = _btc_thesis(counterpoints=(ThesisClaimV1("elsewhere", ("not-on-card-1",)),))
        with self.assertRaisesRegex(OpportunityCardError, "cited_evidence_not_on_card"):
            _btc(thesis=thesis)
        self.assertTrue(_btc().payload()["confidence"]["open_contradictions"])  # type: ignore[attr-defined]


class ExpiryTest(unittest.TestCase):
    def test_expiry_is_required_after_as_of(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "expires_at_must_be_after_as_of"):
            _btc(expires_at=AS_OF)
        with self.assertRaises(TypeError):
            build_opportunity_card_v1(instrument_id="BYBIT:BTCUSDT",  # type: ignore[call-arg]
                                      asset_class=AssetClassV1.CRYPTO_PERPETUAL, as_of=AS_OF,
                                      thesis=_btc_thesis(), sections=_btc_sections())

    def test_status_over_time(self) -> None:
        card = _btc()
        self.assertEqual(CardStatusV1.REVIEW_REQUIRED, card.status_at(AS_OF))  # type: ignore[attr-defined]
        self.assertEqual(CardStatusV1.REVIEW_REQUIRED,
                         card.status_at(EXPIRES - timedelta(microseconds=1)))  # type: ignore[attr-defined]
        self.assertEqual(CardStatusV1.EXPIRED, card.status_at(EXPIRES))  # type: ignore[attr-defined]
        invalidated = _btc(invalidation_rules=(_btc_rule("60001"),))
        self.assertEqual(CardStatusV1.EXPIRED, invalidated.status_at(EXPIRES))  # type: ignore[attr-defined]
        with self.assertRaisesRegex(OpportunityCardError, "before_as_of"):
            card.status_at(AS_OF - timedelta(seconds=1))  # type: ignore[attr-defined]

    def test_horizon_is_owner_supplied_and_positive(self) -> None:
        for bad in (0, -1, True):
            with self.subTest(bad=bad), self.assertRaisesRegex(OpportunityCardError, "horizon_days"):
                _btc_thesis(horizon_days=bad)


class CostRiskTest(unittest.TestCase):
    def test_owner_gates_stay_open_without_policies(self) -> None:
        cost_risk = _btc().payload()["cost_risk"]  # type: ignore[attr-defined]
        self.assertEqual([("MISSING_NET_COST_ASSUMPTIONS", "OR-6"), ("MISSING_ACCOUNT", "OR-11")],
                         [(gate["missing"], gate["owner_gate"]) for gate in cost_risk["open_owner_gates"]])
        self.assertEqual([], cost_risk["cost_figures"])
        self.assertEqual([], cost_risk["risk_figures"])

    def test_no_figure_without_its_policy_reference(self) -> None:
        with self.assertRaisesRegex(OpportunityCardError, "cost_figure_without_fee_policy_or_6"):
            CostRiskInputV1(cost_figures=(("taker_fee", Decimal("0.00055"), "ratio"),))
        with self.assertRaisesRegex(OpportunityCardError, "risk_figure_without_account_policy_or_11"):
            CostRiskInputV1(fee_policy_ref="or6-cost-policy-v2",
                            risk_figures=(("max_position_notional", Decimal("1000"), "EUR"),))

    def test_figures_with_a_reference_are_recorded_not_verified(self) -> None:
        cost_risk = CostRiskInputV1(fee_policy_ref="or6-cost-policy-v2",
                                    cost_figures=(("slippage_stress", Decimal("2.50"), "bps_per_side"),))
        payload = _btc(cost_risk=cost_risk).payload()["cost_risk"]  # type: ignore[attr-defined]
        self.assertEqual(POLICY_BINDING_V1, payload["policy_binding"])
        self.assertEqual([{"name": "slippage_stress", "value": "2.5", "unit": "bps_per_side"}], payload["cost_figures"])
        self.assertEqual(["MISSING_ACCOUNT"], [gate["missing"] for gate in payload["open_owner_gates"]])


class FixtureCardsTest(unittest.TestCase):
    def test_every_fixture_observation_is_t0(self) -> None:
        for card in (_btc(), _equity()):
            tiers = {observation["tier"] for section in card.payload()["sections"]  # type: ignore[attr-defined]
                     for observation in section["observations"]}
            self.assertEqual({"T0_SYNTHETIC"}, tiers)
            self.assertEqual("ENGINEERING_FIXTURE_NO_ECONOMIC_CLAIM",
                             card.payload()["claim_scope"])  # type: ignore[attr-defined]

    def test_crypto_card(self) -> None:
        confidence = _btc().payload()["confidence"]  # type: ignore[attr-defined]
        self.assertEqual(["MACRO", "TECHNICAL"], confidence["measured_families"])
        self.assertEqual(["DERIVATIVES"], confidence["unavailable_families"])
        self.assertEqual(["FUNDAMENTAL"], confidence["not_applicable_families"])

    def test_equity_card(self) -> None:
        card = _equity()
        payload = card.payload()  # type: ignore[attr-defined]
        self.assertEqual(["FUNDAMENTAL", "MACRO"], payload["confidence"]["measured_families"])
        self.assertEqual(["TECHNICAL"], payload["confidence"]["unavailable_families"])
        self.assertEqual(["DERIVATIVES"], payload["confidence"]["not_applicable_families"])
        self.assertFalse(payload["confidence"]["open_contradictions"])
        self.assertEqual(CardStatusV1.REVIEW_REQUIRED, card.status)  # type: ignore[attr-defined]

    def test_macro_section_is_shared_and_reports_freshness(self) -> None:
        for card in (_btc(), _equity()):
            macro = next(section for section in card.payload()["sections"]  # type: ignore[attr-defined]
                         if section["family"] == "MACRO")
            self.assertEqual(["T0_SYNTHETIC"], macro["tiers"])
            self.assertEqual(int((AS_OF - datetime(2026, 8, 1, 4, 0, tzinfo=UTC)).total_seconds()),
                             macro["freshness_age_seconds"])


class OfflineTest(unittest.TestCase):
    def test_building_a_card_opens_no_socket(self) -> None:
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network")):
            _btc(coverage=_coverage())
            _equity()

    def test_import_is_light(self) -> None:
        code = ("import sys, trade_platform.opportunity_card_v1; "
                "print(sorted(m for m in ('numpy', 'pyarrow', 'psycopg') if m in sys.modules))")
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), os.environ.get("PYTHONPATH", "")])}
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True,
                                timeout=60)
        self.assertEqual("[]", result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
