import copy
import hashlib
import json
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from trade_platform.fundamentals import StatementType
from trade_platform.investment_engine_v2 import (
    FIXTURE_LIMITATIONS,
    QUALITY_FORMULA_VERSION,
    QUALITY_OPTIONAL_METRICS,
    QUALITY_REQUIRED_METRICS,
    QUALITY_SCORE_WITHDRAWN,
    RETIRED_CANDIDATE_SCHEMA_VERSION,
    RETIRED_POLICY_SCHEMA_VERSION,
    RETIRED_SCORED_QUALITY_FORMULA_VERSION,
    RETIRED_THESIS_SCHEMA_VERSION,
    CompanyQualityEvidenceV2,
    InvalidationRuleV2,
    InvestmentEngineV2Error,
    InvestmentEvidenceState,
    InvestmentPortfolioPolicyV2,
    InvestmentResearchOrchestratorV2,
    InvestmentReviewStatus,
    InvestmentThesisVersionV2,
    RebalanceCandidateV2,
    RuleOperator,
    RulePeriodBasis,
    ValuationAssumptionsV2,
    build_rebalance_candidate,
    restore_stored_analysis,
)
from trade_platform.pit_fundamentals import AvailableFilingFact, FilingFact, FundamentalFiling
from trade_platform.pit_macro import MacroCategory, PitMacroObservation

NOW = datetime(2025, 5, 1, tzinfo=UTC)
HEALTH_ID = uuid5(NAMESPACE_URL, "cycle203:data-health")


# Written by the engine as it was at commit 589f2a0, before the score was removed.
SCORED_RECORDS = json.loads(
    (Path(__file__).parent / "fixtures" / "investment_analysis_scored_v2.json").read_text(encoding="utf-8")
)


def analysis_payload(analysis) -> dict[str, object]:
    """The JSON document ``publish_analysis`` persists, as PostgreSQL returns it."""
    payload = {
        **analysis.payload(),
        "quality": analysis.quality.payload(),
        "valuation": analysis.valuation.payload(),
        "drift": analysis.drift.payload(),
    }
    return json.loads(json.dumps(payload, default=str))


def all_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in all_keys(item)}
    if isinstance(value, list):
        return {key for item in value for key in all_keys(item)}
    return set()


class FixtureFundamentals:
    def __init__(self, facts: tuple[AvailableFilingFact, ...]) -> None:
        self.facts = facts

    def available_point_in_time(
        self, instrument_id: str, effective_at: datetime, known_at: datetime,
        *, standardized_metric: str | None = None,
    ) -> tuple[AvailableFilingFact, ...]:
        del instrument_id, effective_at, known_at
        if standardized_metric is None:
            return self.facts
        return tuple(item for item in self.facts if item.fact.standardized_metric == standardized_metric)


class FixtureMacro:
    def __init__(self, observations: dict[str, tuple[PitMacroObservation, ...]]) -> None:
        self.observations = observations

    def available_as_of(self, series_code: str, as_of: datetime) -> tuple[PitMacroObservation, ...]:
        del as_of
        return self.observations.get(series_code, ())


def fixture_facts() -> tuple[AvailableFilingFact, ...]:
    filing_id = uuid5(NAMESPACE_URL, "cycle203:filing")
    filing = FundamentalFiling(
        uuid5(NAMESPACE_URL, "cycle203:source"),
        "US:XNAS:CYCLE203",
        "cycle203-10k",
        "10-K",
        NOW - timedelta(days=31),
        NOW - timedelta(days=30),
        date(2024, 1, 1),
        date(2024, 12, 31),
        2024,
        "FY",
        0,
        NOW - timedelta(days=29),
        "fixture://cycle203/filing",
        hashlib.sha256(b"cycle203-filing").hexdigest(),
        NOW - timedelta(days=30),
        "test-availability-v1",
        filing_id,
    )
    values = {
        "revenue": Decimal("1000"),
        "operating_income": Decimal("200"),
        "operating_cash_flow": Decimal("180"),
        "capital_expenditures": Decimal("50"),
        "total_debt": Decimal("300"),
        "shares_outstanding": Decimal("100"),
        "tax_rate": Decimal("0.25"),
        "invested_capital": Decimal("750"),
        "dividends_paid": Decimal("20"),
        "share_repurchases": Decimal("30"),
    }
    return tuple(
        AvailableFilingFact(
            filing,
            FilingFact(
                filing_id,
                "fixture",
                metric,
                StatementType.OTHER,
                value,
                "USD",
                "USD",
                metric,
                value,
                "fixture-map-v1",
                fact_id=uuid5(NAMESPACE_URL, f"cycle203:fact:{metric}"),
            ),
        )
        for metric, value in values.items()
    )


def fixture_macro(*, actual: Decimal = Decimal("3"), release_at: datetime = NOW - timedelta(days=2)) -> PitMacroObservation:
    return PitMacroObservation(
        uuid5(NAMESPACE_URL, "cycle203:macro-source"),
        MacroCategory.POLICY_RATE,
        "POLICY_RATE",
        date(2025, 4, 1),
        release_at,
        release_at,
        actual,
        Decimal("3"),
        Decimal("3"),
        0,
        release_at + timedelta(minutes=1),
        "fixture://cycle203/macro",
        hashlib.sha256(b"cycle203-macro").hexdigest(),
        uuid5(NAMESPACE_URL, f"cycle203:macro:{actual}:{release_at}"),
    )


def fixture_thesis(*, thesis_id: UUID | None = None) -> InvestmentThesisVersionV2:
    return InvestmentThesisVersionV2(
        thesis_id or uuid5(NAMESPACE_URL, "cycle203:thesis:v1"),
        uuid5(NAMESPACE_URL, "cycle203:base-instrument"),
        "US:XNAS:CYCLE203",
        "1.0.0",
        "Durable cash generation can support long-horizon compounding.",
        1095,
        ("operating leverage",),
        ("margin erosion", "capital misallocation"),
        (
            InvalidationRuleV2("fundamental:operating_income", RuleOperator.BELOW, Decimal("100"), RulePeriodBasis.ANNUAL),
            InvalidationRuleV2("macro:POLICY_RATE", RuleOperator.ABOVE, Decimal("5")),
        ),
        tuple(sorted(QUALITY_REQUIRED_METRICS)),
        ("POLICY_RATE",),
        ValuationAssumptionsV2(Decimal("0.04"), Decimal("0.10"), Decimal("0.02"), 5),
        NOW,
        NOW - timedelta(days=29),
        "investment-engine-v2.0.0",
    )


def retired_thesis() -> InvestmentThesisVersionV2:
    """The thesis the stored scored records are bound to."""
    return replace(
        fixture_thesis(),
        invalidation_rules=tuple(replace(rule, period_basis=None) for rule in fixture_thesis().invalidation_rules),
        required_fundamental_metrics=tuple(sorted(QUALITY_REQUIRED_METRICS | QUALITY_OPTIONAL_METRICS)),
        thesis_schema_version=RETIRED_THESIS_SCHEMA_VERSION,
    )


def fixture_analysis():
    return InvestmentResearchOrchestratorV2(
        FixtureFundamentals(fixture_facts()), FixtureMacro({"POLICY_RATE": (fixture_macro(),)})
    ).analyze(
        fixture_thesis(), as_of=NOW, data_health_status="HEALTHY",
        data_health_assessment_ids=(HEALTH_ID,),
    )


class InvestmentEngineV2Tests(unittest.TestCase):
    def test_complete_analysis_is_deterministic_bound_and_review_only(self) -> None:
        first = fixture_analysis()
        second = fixture_analysis()
        self.assertEqual(first, second)
        scaled_facts = tuple(
            replace(
                item,
                fact=replace(
                    item.fact,
                    as_reported_value=item.fact.as_reported_value.quantize(Decimal("0.000000000001")),
                    standardized_value=item.fact.standardized_value.quantize(Decimal("0.000000000001"))
                    if item.fact.standardized_value is not None
                    else None,
                ),
            )
            for item in fixture_facts()
        )
        database_scaled = InvestmentResearchOrchestratorV2(
            FixtureFundamentals(scaled_facts), FixtureMacro({"POLICY_RATE": (fixture_macro(),)})
        ).analyze(
            fixture_thesis(), as_of=NOW, data_health_status="HEALTHY",
            data_health_assessment_ids=(HEALTH_ID,),
        )
        self.assertEqual(first.content_hash, database_scaled.content_hash)
        self.assertEqual(first.status, InvestmentReviewStatus.REVIEW_REQUIRED)
        self.assertEqual(first.quality.state, InvestmentEvidenceState.MEASURED)
        self.assertIsNotNone(first.valuation.intrinsic_value_per_share)
        self.assertEqual(first.drift.breached_rules, ())
        self.assertEqual(first.limitations, FIXTURE_LIMITATIONS)
        self.assertIn("NOT_INVESTMENT_RECOMMENDATION", first.limitations)

    def test_missing_fundamental_and_macro_inputs_fail_closed_without_zero_fill(self) -> None:
        facts = tuple(item for item in fixture_facts() if item.fact.standardized_metric != "revenue")
        analysis = InvestmentResearchOrchestratorV2(
            FixtureFundamentals(facts), FixtureMacro({})
        ).analyze(
            fixture_thesis(), as_of=NOW, data_health_status="HEALTHY",
            data_health_assessment_ids=(HEALTH_ID,),
        )
        self.assertEqual(analysis.status, InvestmentReviewStatus.BLOCKED)
        self.assertEqual(analysis.quality.state, InvestmentEvidenceState.UNAVAILABLE)
        self.assertEqual(analysis.quality.missing_metrics, ("revenue",))
        ratios = {item.name: item for item in analysis.quality.metrics}
        for name in ("operating_margin", "free_cash_flow_margin", "debt_to_revenue"):
            self.assertEqual(ratios[name].state, InvestmentEvidenceState.UNAVAILABLE)
            self.assertIsNone(ratios[name].value)
            self.assertEqual(ratios[name].reason, "missing_input:revenue")
        self.assertEqual(ratios["roic"].value, Decimal("0.2"))
        self.assertIn("required_macro_series_unavailable:POLICY_RATE", analysis.reasons)
        self.assertIn("macro:POLICY_RATE", analysis.drift.missing_inputs)

    def test_future_authority_output_and_breached_invalidation_are_not_hidden(self) -> None:
        future = tuple(
            replace(item, filing=replace(item.filing, accepted_at=NOW + timedelta(days=1), ingested_at=NOW + timedelta(days=1)))
            for item in fixture_facts()
        )
        with self.assertRaisesRegex(InvestmentEngineV2Error, "future_fundamental"):
            InvestmentResearchOrchestratorV2(
                FixtureFundamentals(future), FixtureMacro({"POLICY_RATE": (fixture_macro(),)})
            ).analyze(
                fixture_thesis(), as_of=NOW, data_health_status="HEALTHY",
                data_health_assessment_ids=(HEALTH_ID,),
            )
        breached = InvestmentResearchOrchestratorV2(
            FixtureFundamentals(fixture_facts()),
            FixtureMacro({"POLICY_RATE": (fixture_macro(actual=Decimal("7")),)}),
        ).analyze(
            fixture_thesis(), as_of=NOW, data_health_status="HEALTHY",
            data_health_assessment_ids=(HEALTH_ID,),
        )
        self.assertEqual(breached.status, InvestmentReviewStatus.BLOCKED)
        self.assertIn("thesis_invalidation_breached", breached.reasons)

        unhealthy = InvestmentResearchOrchestratorV2(
            FixtureFundamentals(fixture_facts()),
            FixtureMacro({"POLICY_RATE": (fixture_macro(),)}),
        ).analyze(
            fixture_thesis(), as_of=NOW, data_health_status="BLOCKED",
            data_health_assessment_ids=(HEALTH_ID,),
        )
        self.assertEqual(unhealthy.status, InvestmentReviewStatus.BLOCKED)
        self.assertIn("data_health_blocked", unhealthy.reasons)

    def test_rebalance_candidate_is_policy_bounded_and_has_no_execution_authority(self) -> None:
        analysis = fixture_analysis()
        policy = InvestmentPortfolioPolicyV2(
            uuid5(NAMESPACE_URL, "cycle203:policy"), "1.0.0", "investment-cycle203", "USD",
            Decimal("100000"), Decimal("0.40"), Decimal("0.10"), Decimal("0.30"),
            "investment-committee", NOW,
        )
        candidate = build_rebalance_candidate(
            policy,
            as_of=NOW,
            holdings_snapshot_hash=hashlib.sha256(b"cycle203-holdings").hexdigest(),
            current_weights={"US:XNAS:CYCLE203": Decimal("0.20")},
            candidate_weights={"US:XNAS:CYCLE203": Decimal("0.30")},
            analyses=(analysis,),
            portfolio_value=Decimal("100000"),
            portfolio_currency="USD",
        )
        self.assertEqual(candidate.status, InvestmentReviewStatus.REVIEW_REQUIRED)
        self.assertFalse(candidate.execution_authority)
        blocked = build_rebalance_candidate(
            policy,
            as_of=NOW,
            holdings_snapshot_hash=hashlib.sha256(b"cycle203-holdings").hexdigest(),
            current_weights={},
            candidate_weights={"US:XNAS:CYCLE203": Decimal("0.50")},
            analyses=(analysis,),
            portfolio_value=Decimal("100000"),
            portfolio_currency="USD",
        )
        self.assertEqual(blocked.status, InvestmentReviewStatus.BLOCKED)
        self.assertIn("maximum_single_weight_breached", blocked.reasons)

    def analyze_facts(self, facts, thesis=None):
        return InvestmentResearchOrchestratorV2(
            FixtureFundamentals(facts), FixtureMacro({"POLICY_RATE": (fixture_macro(),)})
        ).analyze(
            thesis or fixture_thesis(), as_of=NOW, data_health_status="HEALTHY",
            data_health_assessment_ids=(HEALTH_ID,),
        )

    @staticmethod
    def with_fact(metric: str, **changes: object) -> tuple[AvailableFilingFact, ...]:
        return tuple(
            replace(item, fact=replace(item.fact, **changes)) if item.fact.standardized_metric == metric else item
            for item in fixture_facts()
        )

    def test_new_results_carry_measured_ratios_and_no_composite(self) -> None:
        analysis = fixture_analysis()
        self.assertEqual(analysis.quality.formula_version, QUALITY_FORMULA_VERSION)
        self.assertEqual(
            {item.name: item.value for item in analysis.quality.metrics},
            {
                "operating_margin": Decimal("0.2"),
                "free_cash_flow_margin": Decimal("0.13"),
                "roic": Decimal("0.2"),
                "debt_to_revenue": Decimal("0.3"),
            },
        )
        self.assertFalse(hasattr(analysis.quality, "score"))
        self.assertFalse([key for key in all_keys(analysis_payload(analysis)) if "score" in key or "rating" in key])
        # Each ratio cites only the facts it was computed from.
        self.assertEqual([len(item.source_fact_ids) for item in analysis.quality.metrics], [2, 3, 3, 2])
        with self.assertRaisesRegex(InvestmentEngineV2Error, "invalid_company_quality_evidence"):
            CompanyQualityEvidenceV2(
                InvestmentEvidenceState.MEASURED, RETIRED_SCORED_QUALITY_FORMULA_VERSION,
                analysis.quality.metrics, (), (),
            )

    def test_unusable_ratio_inputs_are_reported_per_ratio(self) -> None:
        other_period = tuple(
            replace(item, filing=replace(item.filing, reporting_period_end=date(2024, 9, 30)))
            if item.fact.standardized_metric == "operating_income" else item
            for item in fixture_facts()
        )
        cases = (
            (self.with_fact("revenue", standardized_value=Decimal("0")), "operating_margin",
             "non_positive_denominator:revenue"),
            (self.with_fact("invested_capital", standardized_value=Decimal("-1")), "roic",
             "non_positive_denominator:invested_capital"),
            (self.with_fact("tax_rate", standardized_value=Decimal("1.5")), "roic", "tax_rate_outside_unit_interval"),
            (self.with_fact("total_debt", currency="EUR"), "debt_to_revenue", "mixed_input_currencies"),
            (self.with_fact("total_debt", currency=None), "debt_to_revenue", "input_currency_unstated"),
            (other_period, "operating_margin", "no_common_reporting_period"),
        )
        for facts, name, reason in cases:
            with self.subTest(reason=reason):
                analysis = self.analyze_facts(facts)
                ratio = next(item for item in analysis.quality.metrics if item.name == name)
                self.assertIsNone(ratio.value)
                self.assertEqual(ratio.reason, reason)
                self.assertEqual(analysis.quality.state, InvestmentEvidenceState.UNAVAILABLE)
                self.assertEqual(analysis.status, InvestmentReviewStatus.BLOCKED)

    def test_valuation_never_borrows_a_currency_from_the_share_count(self) -> None:
        analysis = self.analyze_facts(self.with_fact("shares_outstanding", currency="EUR"))
        self.assertEqual(analysis.valuation.currency, "USD")
        mixed = self.analyze_facts(self.with_fact("capital_expenditures", currency="EUR"))
        self.assertEqual(mixed.valuation.state, InvestmentEvidenceState.UNAVAILABLE)
        self.assertEqual(mixed.valuation.reason, "mixed_input_currencies")
        self.assertIn("valuation_unavailable", mixed.reasons)

    def test_a_share_count_older_than_the_cash_flow_is_not_used(self) -> None:
        def shares_from(end: date) -> tuple[AvailableFilingFact, ...]:
            return tuple(
                replace(item, filing=replace(item.filing, reporting_period_start=date(end.year, 1, 1), reporting_period_end=end))
                if item.fact.standardized_metric == "shares_outstanding" else item
                for item in fixture_facts()
            )

        older = self.analyze_facts(shares_from(date(2023, 12, 31)))
        self.assertEqual(older.valuation.reason, "shares_outstanding_older_than_cash_flow")
        self.assertIsNone(older.valuation.intrinsic_value_per_share)
        self.assertEqual(older.status, InvestmentReviewStatus.BLOCKED)
        newer = self.analyze_facts(shares_from(date(2025, 3, 31)))
        self.assertIsNone(newer.valuation.reason)
        self.assertEqual(
            newer.valuation.intrinsic_value_per_share, fixture_analysis().valuation.intrinsic_value_per_share
        )

    @staticmethod
    def in_period(start: date, end: date, *, tag: str = "p") -> tuple[AvailableFilingFact, ...]:
        """The fixture facts restated for another reporting period."""
        filing_id = uuid5(NAMESPACE_URL, f"cycle203:{tag}")
        return tuple(
            replace(
                item,
                filing=replace(
                    item.filing, filing_id=tag, filing_record_id=filing_id,
                    reporting_period_start=start, reporting_period_end=end,
                ),
                fact=replace(
                    item.fact, filing_record_id=filing_id, fact_id=uuid5(filing_id, item.fact.concept),
                    standardized_value=item.fact.standardized_value,
                ),
            )
            for item in fixture_facts()
        )

    def test_filings_without_known_research_availability_are_not_used(self) -> None:
        for changes in ({"research_available_at": None}, {"availability_policy_version": " "}):
            with self.subTest(changes):
                undated = tuple(
                    replace(item, filing=replace(item.filing, **changes))
                    for item in self.in_period(date(2025, 1, 1), date(2025, 3, 31), tag="undated")
                )
                analysis = self.analyze_facts(fixture_facts() + undated)
                self.assertEqual(analysis.reasons, ("filing_research_availability_unknown:undated",))
                self.assertEqual(analysis.status, InvestmentReviewStatus.BLOCKED)
                self.assertEqual(analysis.quality, fixture_analysis().quality)

    def test_accepted_but_not_yet_research_available_filing_is_rejected(self) -> None:
        facts = tuple(
            replace(item, filing=replace(item.filing, research_available_at=NOW + timedelta(seconds=1)))
            for item in fixture_facts()
        )
        with self.assertRaisesRegex(InvestmentEngineV2Error, "future_fundamental"):
            self.analyze_facts(facts)

    def test_a_rule_is_compared_only_on_its_period_basis(self) -> None:
        annual = (date(2024, 1, 1), date(2024, 12, 31))
        quarter = (date(2025, 1, 1), date(2025, 3, 31))
        # A healthy quarter whose operating income is below the annual floor of 100.
        weak = tuple(
            replace(item, fact=replace(item.fact, standardized_value=Decimal("60")))
            if item.fact.standardized_metric == "operating_income" else item
            for item in self.in_period(*quarter, tag="q1")
        )

        def thesis(basis: RulePeriodBasis) -> InvestmentThesisVersionV2:
            rule = InvalidationRuleV2(
                "fundamental:operating_income", RuleOperator.BELOW, Decimal("100"), basis
            )
            return replace(fixture_thesis(), invalidation_rules=(rule,))

        yearly = self.analyze_facts(fixture_facts() + weak, thesis(RulePeriodBasis.ANNUAL))
        self.assertEqual(yearly.drift.breached_rules, ())
        self.assertEqual(yearly.drift.rules[0].period, annual)
        self.assertEqual(yearly.drift.payload()["rules"][0]["period"], {"start": "2024-01-01", "end": "2024-12-31"})
        quarterly = self.analyze_facts(fixture_facts() + weak, thesis(RulePeriodBasis.QUARTER))
        self.assertEqual(len(quarterly.drift.breached_rules), 1)
        self.assertEqual(quarterly.drift.rules[0].period, quarter)
        absent = self.analyze_facts(fixture_facts(), thesis(RulePeriodBasis.QUARTER))
        self.assertIsNone(absent.drift.rules[0].breached)
        self.assertEqual(absent.drift.rules[0].reason, "no_fact_on_period_basis:QUARTER")
        self.assertEqual(absent.drift.state, InvestmentEvidenceState.UNAVAILABLE)
        self.assertEqual(absent.reasons, ("thesis_drift_unavailable",))

    def test_a_retired_rule_is_evaluated_only_on_an_unambiguous_period(self) -> None:
        clear = self.analyze_facts(fixture_facts(), retired_thesis())
        self.assertIs(clear.drift.rules[0].breached, False)
        self.assertEqual(clear.drift.rules[0].period, (date(2024, 1, 1), date(2024, 12, 31)))
        quarter = self.in_period(date(2025, 1, 1), date(2025, 3, 31), tag="q1")
        half_year = self.in_period(date(2024, 1, 1), date(2024, 6, 30), tag="h1")
        for facts in (fixture_facts() + quarter, fixture_facts() + half_year, half_year):
            analysis = self.analyze_facts(facts, retired_thesis())
            self.assertIsNone(analysis.drift.rules[0].breached)
            self.assertEqual(analysis.drift.rules[0].reason, "rule_period_basis_ambiguous")
            self.assertIn("thesis_drift_unavailable", analysis.reasons)

    def test_a_thesis_rule_must_state_its_period_basis(self) -> None:
        fundamental, macro = fixture_thesis().invalidation_rules
        for thesis in (
            replace(fixture_thesis(), invalidation_rules=(replace(fundamental, period_basis=None),)),
            replace(fixture_thesis(), invalidation_rules=(replace(macro, period_basis=RulePeriodBasis.ANNUAL),)),
            replace(retired_thesis(), invalidation_rules=(fundamental,)),
        ):
            with self.assertRaisesRegex(InvestmentEngineV2Error, "invalid_invalidation_rule_period_basis"):
                thesis.validate()

    def test_only_a_fiscal_year_cash_flow_is_valued(self) -> None:
        for start, end, annual in (
            (date(2024, 1, 1), date(2024, 12, 31), True),
            (date(2024, 1, 1), date(2024, 12, 29), True),  # 52 weeks
            (date(2024, 1, 1), date(2025, 1, 5), True),  # 53 weeks
            (date(2024, 10, 1), date(2024, 12, 31), False),
            (date(2024, 1, 1), date(2024, 6, 30), False),
            (date(2024, 1, 1), date(2024, 9, 30), False),
            (date(2023, 1, 1), date(2024, 12, 31), False),
        ):
            with self.subTest(start=start, end=end):
                analysis = self.analyze_facts(self.in_period(start, end))
                if annual:
                    self.assertEqual(analysis.valuation.cash_flow_period, (start, end))
                    self.assertIsNone(analysis.valuation.reason)
                else:
                    self.assertIsNone(analysis.valuation.intrinsic_value_per_share)
                    self.assertEqual(analysis.valuation.reason, "cash_flow_period_not_annual")
                    self.assertEqual(analysis.status, InvestmentReviewStatus.BLOCKED)
                # A ratio needs one common period, not a year, and says which it used.
                self.assertEqual({item.period for item in analysis.quality.metrics}, {(start, end)})

    def test_a_newer_quarter_does_not_replace_the_annual_cash_flow(self) -> None:
        quarter = (date(2025, 1, 1), date(2025, 3, 31))
        analysis = self.analyze_facts(fixture_facts() + self.in_period(*quarter, tag="q1"))
        self.assertEqual(analysis.valuation.cash_flow_period, (date(2024, 1, 1), date(2024, 12, 31)))
        self.assertEqual(
            analysis.valuation.intrinsic_value_per_share, fixture_analysis().valuation.intrinsic_value_per_share
        )
        self.assertEqual({item.period for item in analysis.quality.metrics}, {quarter})

    def test_a_ratio_falls_back_to_the_latest_period_with_all_inputs(self) -> None:
        quarter = tuple(
            item for item in self.in_period(date(2025, 1, 1), date(2025, 3, 31), tag="q1")
            if item.fact.standardized_metric != "tax_rate"
        )
        ratios = {item.name: item for item in self.analyze_facts(fixture_facts() + quarter).quality.metrics}
        self.assertEqual(ratios["roic"].period, (date(2024, 1, 1), date(2024, 12, 31)))
        self.assertEqual(ratios["operating_margin"].period, (date(2025, 1, 1), date(2025, 3, 31)))

    def test_an_incomplete_newer_year_never_yields_to_an_older_complete_one(self) -> None:
        newer = tuple(
            item for item in self.in_period(date(2025, 1, 1), date(2025, 12, 31), tag="fy25")
            if item.fact.standardized_metric != "capital_expenditures"
        )
        analysis = self.analyze_facts(fixture_facts() + newer)
        self.assertEqual(analysis.status, InvestmentReviewStatus.BLOCKED)
        self.assertEqual(analysis.valuation.reason, "latest_period_incomplete")
        ratios = {item.name: item for item in analysis.quality.metrics}
        self.assertEqual(ratios["free_cash_flow_margin"].reason, "latest_period_incomplete")
        self.assertEqual(ratios["operating_margin"].period, (date(2025, 1, 1), date(2025, 12, 31)))

    def test_absent_dividends_and_buybacks_are_visible_but_do_not_block(self) -> None:
        facts = tuple(item for item in fixture_facts() if item.fact.standardized_metric not in QUALITY_OPTIONAL_METRICS)
        for thesis in (fixture_thesis(), retired_thesis()):
            with self.subTest(thesis.thesis_schema_version):
                analysis = self.analyze_facts(facts, thesis)
                self.assertEqual(analysis.status, InvestmentReviewStatus.REVIEW_REQUIRED)
                self.assertEqual(analysis.quality.missing_metrics, ())
                self.assertEqual(
                    analysis.quality.missing_optional_metrics, ("dividends_paid", "share_repurchases")
                )
        # A thesis that asks for dividends itself, such as an income thesis, still needs them.
        income = replace(
            fixture_thesis(), required_fundamental_metrics=(*sorted(QUALITY_REQUIRED_METRICS), "dividends_paid"),
        )
        blocked = self.analyze_facts(facts, income)
        self.assertEqual(blocked.status, InvestmentReviewStatus.BLOCKED)
        self.assertEqual(blocked.quality.missing_metrics, ("dividends_paid",))

    def test_stored_thesis_still_verifies_under_its_schema(self) -> None:
        stored = SCORED_RECORDS["measured"]["payload"]
        self.assertEqual(retired_thesis().content_hash(), stored["thesis_content_hash"])
        with self.assertRaisesRegex(InvestmentEngineV2Error, "unknown_thesis_schema"):
            replace(fixture_thesis(), thesis_schema_version="investment-thesis-v9").validate()

    def test_scored_records_still_verify_and_are_marked_withdrawn(self) -> None:
        for name, state in (("measured", "MEASURED"), ("unavailable", "UNAVAILABLE")):
            with self.subTest(name):
                record = SCORED_RECORDS[name]
                stored = restore_stored_analysis(
                    analysis_id=UUID(record["analysis_id"]), content_hash=record["content_hash"],
                    payload=record["payload"],
                )
                self.assertTrue(stored.quality_score_withdrawn)
                self.assertIn(QUALITY_SCORE_WITHDRAWN, stored.limitations)
                self.assertEqual(stored.quality_state, state)
                self.assertFalse(hasattr(stored, "score"))
                self.assertEqual(json.loads(stored.audit_payload), record["payload"])
        self.assertEqual(SCORED_RECORDS["measured"]["payload"]["quality"]["score"], "61.25")

    def test_new_records_restore_without_withdrawal(self) -> None:
        analysis = fixture_analysis()
        stored = restore_stored_analysis(
            analysis_id=analysis.analysis_id, content_hash=analysis.content_hash, payload=analysis_payload(analysis),
        )
        self.assertFalse(stored.quality_score_withdrawn)
        self.assertEqual(stored.quality_metrics, analysis.quality.metrics)
        self.assertEqual(stored.limitations, analysis.limitations)
        self.assertNotEqual(str(stored.analysis_id), SCORED_RECORDS["measured"]["analysis_id"])

    def test_tampered_or_unknown_records_fail_closed(self) -> None:
        record = SCORED_RECORDS["measured"]
        tampered = copy.deepcopy(record["payload"])
        tampered["quality"]["score"] = "99"
        for payload, content_hash, error in (
            (tampered, record["content_hash"], "stored_analysis_hash_mismatch"),
            (record["payload"], "0" * 64, "stored_analysis_hash_mismatch"),
            ({}, record["content_hash"], "invalid_stored_analysis_payload"),
            (None, record["content_hash"], "invalid_stored_analysis_payload"),
        ):
            with self.subTest(error), self.assertRaisesRegex(InvestmentEngineV2Error, error):
                restore_stored_analysis(
                    analysis_id=UUID(record["analysis_id"]), content_hash=content_hash, payload=payload,
                )

    def rebalance(self, **changes: object):
        arguments = {
            "as_of": NOW,
            "holdings_snapshot_hash": "a" * 64,
            "current_weights": {},
            "candidate_weights": {"US:XNAS:CYCLE203": Decimal("0.30")},
            "analyses": (fixture_analysis(),),
            "portfolio_value": Decimal("100000"),
            "portfolio_currency": "USD",
        }
        policy = InvestmentPortfolioPolicyV2(
            uuid5(NAMESPACE_URL, "cycle203:policy"), "1.0.0", "investment-cycle203", "USD",
            Decimal("30000"), Decimal("0.40"), Decimal("0.10"), Decimal("1"), "investment-committee", NOW,
        )
        return build_rebalance_candidate(policy, **(arguments | changes))

    def test_rebalance_enforces_the_maximum_investment_value(self) -> None:
        self.assertEqual(self.rebalance().status, InvestmentReviewStatus.REVIEW_REQUIRED)
        breached = self.rebalance(portfolio_value=Decimal("100000.01"))
        self.assertEqual(breached.status, InvestmentReviewStatus.BLOCKED)
        self.assertEqual(breached.reasons, ("maximum_investment_value_breached",))
        self.assertIn("INVESTMENT_VALUE_EVALUATED:30000.003:USD", breached.limitations)
        for changes, error in (
            ({"portfolio_value": Decimal("0")}, "invalid_portfolio_value"),
            ({"portfolio_value": Decimal("NaN")}, "invalid_portfolio_value"),
            ({"portfolio_currency": "EUR"}, "portfolio_currency_differs_from_policy"),
        ):
            with self.subTest(error), self.assertRaisesRegex(InvestmentEngineV2Error, error):
                self.rebalance(**changes)

    def test_rebalance_requires_an_analysis_of_every_held_instrument(self) -> None:
        weights = {"US:XNAS:CYCLE203": Decimal("0.10"), "US:XNAS:OTHER": Decimal("0.10")}
        uncovered = self.rebalance(candidate_weights=weights)
        self.assertEqual(uncovered.status, InvestmentReviewStatus.BLOCKED)
        self.assertEqual(uncovered.reasons, ("analysis_missing:US:XNAS:OTHER",))
        # Selling out of an instrument does not need a case for holding it.
        exited = self.rebalance(candidate_weights=weights | {"US:XNAS:OTHER": Decimal("0")})
        self.assertEqual(exited.status, InvestmentReviewStatus.REVIEW_REQUIRED)

    def test_rebalance_shows_analysis_age_and_the_missing_policy_limit(self) -> None:
        analysis = fixture_analysis()
        candidate = self.rebalance(as_of=NOW + timedelta(days=90))
        self.assertIn(f"ANALYSIS_AGE:US:XNAS:CYCLE203:{analysis.analysis_id}:90 days, 0:00:00", candidate.limitations)
        self.assertIn("POLICY_HAS_NO_MAXIMUM_ANALYSIS_AGE", candidate.limitations)
        with self.assertRaisesRegex(InvestmentEngineV2Error, "analysis_postdates_rebalance"):
            self.rebalance(as_of=NOW - timedelta(days=1))

    @staticmethod
    def policy(**changes: object) -> InvestmentPortfolioPolicyV2:
        arguments = {
            "policy_id": uuid5(NAMESPACE_URL, "cycle203:policy"), "version": "1.0.0",
            "account_id": "investment-cycle203", "base_currency": "USD",
            "maximum_investment_value": Decimal("100000"), "maximum_single_weight": Decimal("1") / Decimal("3"),
            "minimum_cash_weight": Decimal("0.10"), "maximum_rebalance_turnover": Decimal("0.30"),
            "approved_by": "investment-committee", "approved_at": NOW,
        }
        return InvestmentPortfolioPolicyV2(**(arguments | changes))

    def test_one_instant_has_one_identity_in_any_timezone(self) -> None:
        local = NOW.astimezone(timezone(timedelta(hours=2)))
        self.assertEqual(
            replace(fixture_thesis(), created_at=local).content_hash(), fixture_thesis().content_hash()
        )
        self.assertEqual(self.policy(approved_at=local).content_hash, self.policy().content_hash)
        self.assertEqual(self.rebalance(as_of=local).content_hash, self.rebalance().content_hash)
        analysis = replace(fixture_analysis(), as_of=local)
        self.assertEqual(analysis.analysis_id, fixture_analysis().analysis_id)

    def test_long_decimals_keep_distinct_identities(self) -> None:
        def with_threshold(value: str) -> InvestmentThesisVersionV2:
            rule = InvalidationRuleV2("fundamental:operating_income", RuleOperator.BELOW, Decimal(value), RulePeriodBasis.ANNUAL)
            return replace(fixture_thesis(), invalidation_rules=(rule,))

        # 31 digits fit the NUMERIC(38,12) fact columns.
        first = with_threshold("1234567890123456789.000000000001")
        second = with_threshold("1234567890123456789.000000000002")
        self.assertNotEqual(first.content_hash(), second.content_hash())
        self.assertEqual(
            first.contract()["invalidation_rules"][0]["threshold"], "1234567890123456789.000000000001"
        )
        for equal in ("100", "1E+2", "100.000000000000"):
            self.assertEqual(with_threshold(equal).content_hash(), with_threshold("100.0").content_hash())
        for zero in ("0.000", "-0", "0E+5"):
            self.assertEqual(with_threshold(zero).contract()["invalidation_rules"][0]["threshold"], "0")

    def test_retired_schemas_reproduce_the_hashes_they_were_stored_with(self) -> None:
        """Expected values were computed by the engine at commit 589f2a0."""
        local = NOW.astimezone(timezone(timedelta(hours=2)))
        self.assertEqual(
            replace(retired_thesis(), created_at=local).content_hash(),
            "4b93081a01db1c54ae6fb0718f10dcd31f26fd553ad3f47aaebf7c02602f6dab",  # pragma: allowlist secret
        )
        long_threshold = InvalidationRuleV2(
            "fundamental:operating_income", RuleOperator.BELOW, Decimal("12345678901234567890123456789.5")
        )
        self.assertEqual(
            replace(retired_thesis(), invalidation_rules=(long_threshold,)).content_hash(),
            "75a513a8f9e9f1053fa02fee428a331feb02414147d1f53f5e67a14f05229f42",  # pragma: allowlist secret
        )
        policy = self.policy(approved_at=local, policy_schema_version=RETIRED_POLICY_SCHEMA_VERSION)
        self.assertEqual(policy.content_hash, "e81d76b061759d0516274114c9b330f0f2a6b1c3133f7be32713e26eda4f55eb")  # pragma: allowlist secret
        seventh = Decimal("1") / Decimal("7")
        candidate = RebalanceCandidateV2(
            policy.policy_version_id, policy.account_id, local, "a" * 64,
            (UUID(SCORED_RECORDS["measured"]["analysis_id"]),), (), (("US:XNAS:CYCLE203", seventh),), seventh,
            InvestmentReviewStatus.REVIEW_REQUIRED, (),
            candidate_schema_version=RETIRED_CANDIDATE_SCHEMA_VERSION,
        )
        self.assertEqual(candidate.content_hash, "87fd61624ce18f8fed0a0a45c2d5350f20604daff4dbcb4c30f9ad3444426588")  # pragma: allowlist secret
        with self.assertRaisesRegex(InvestmentEngineV2Error, "unknown_policy_schema"):
            self.policy(policy_schema_version="investment-policy-v9")
        with self.assertRaisesRegex(InvestmentEngineV2Error, "unknown_rebalance_schema"):
            replace(candidate, candidate_schema_version="investment-rebalance-v9")

    def test_policy_and_turnover_are_quantized_before_hashing(self) -> None:
        policy = InvestmentPortfolioPolicyV2(
            uuid5(NAMESPACE_URL, "cycle203:policy"), "1.0.0", "investment-cycle203", "USD",
            Decimal("100000"), Decimal("1") / Decimal("3"), Decimal("0.10"), Decimal("1"),
            "investment-committee", NOW,
        )
        self.assertEqual(policy.maximum_single_weight, Decimal("0.333333333333"))
        self.assertEqual(replace(policy).content_hash, policy.content_hash)
        candidate = build_rebalance_candidate(
            policy, as_of=NOW, holdings_snapshot_hash="a" * 64, current_weights={},
            candidate_weights={"US:XNAS:CYCLE203": Decimal("1") / Decimal("7")}, analyses=(fixture_analysis(),),
            portfolio_value=Decimal("100000"), portfolio_currency="USD",
        )
        self.assertEqual(candidate.turnover, Decimal("0.142857142857"))
        self.assertEqual(candidate.payload()["turnover"], "0.142857142857")


if __name__ == "__main__":
    unittest.main()
