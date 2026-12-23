import unittest
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.daily_summary_v1 import DailySummaryView
from trade_platform.operator_dashboard import (
    ActiveStopView,
    CovarianceEvidenceView,
    DashboardQueryError,
    DataHealthAssessmentPage,
    DataHealthAssessmentView,
    DependencyHealthView,
    EmergencyStopView,
    FeatureDefinitionPage,
    FeatureDefinitionView,
    FeatureMaterializationPage,
    FeatureMaterializationView,
    HistoricalDatasetPage,
    HistoricalDatasetView,
    IncidentView,
    InstrumentDetailView,
    InstrumentDiscoveryPage,
    InstrumentDiscoveryView,
    InvestmentPortfolioDiscoveryPage,
    InvestmentPortfolioDiscoveryView,
    InvestmentThesisDiscoveryPage,
    InvestmentThesisDiscoveryView,
    NewsEventPage,
    NewsEventView,
    PageInfo,
    PortfolioConstructionDiscoveryPage,
    PortfolioConstructionDiscoveryView,
    PortfolioConstructionView,
    RegimeDimensionView,
    RegimeProbabilityView,
    RegimeRunDimensionSummaryView,
    RegimeRunDiscoveryPage,
    RegimeRunDiscoveryView,
    RegimeRunView,
    RiskDecisionPage,
    RiskDecisionView,
    SignalLifecycleEventView,
    SignalPage,
    SignalView,
    SloEvidenceView,
    SreOverviewView,
    StrategyScorecardView,
    _decimal,
    _feature_versions,
    _strategy_definition,
)
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator


class OperatorDashboardApiTests(unittest.TestCase):
    def setUp(self) -> None:
        now = datetime(2026, 8, 18, tzinfo=UTC)
        identity = uuid4()
        self.queries = Mock()
        definition = FeatureDefinitionView(
            feature_definition_id=identity, feature_name="simple_return", family="PRICE_RETURNS",
            semantic_version="1.0.0", status="ACTIVE", required_dataset_types=["OHLCV"],
            required_fields=["close", "knowledge_at"], frequency="1d", timestamp_semantics="PIT",
            lookback=1, parameters={"horizon": 1}, missing_value_policy="reject", outlier_policy="reject",
            leakage_policy="reject_future_knowledge", units="decimal", calculation_version="transparent-v1",
            created_at=now, retired_at=None,
        )
        self.queries.feature_definitions.return_value = FeatureDefinitionPage(
            state="AVAILABLE", items=[definition], page=PageInfo(limit=50, offset=0, returned=1, has_more=False)
        )
        self.queries.feature_definition.return_value = definition
        self.queries.feature_materializations.return_value = FeatureMaterializationPage(
            state="AVAILABLE", decision_time=now,
            items=[FeatureMaterializationView(
                materialization_id=uuid4(), instrument="fixture:SPY", feature_definition_id=identity,
                feature_name="simple_return", semantic_version="1.0.0", dataset_version="fixture-v1",
                event_time=now, effective_time=now, knowledge_time=now, computed_time=now,
                value="0.01", quality_state="VALIDATED", content_hash="a" * 64,
                source_manifest=["raw:bar-1"],
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.signals.return_value = SignalPage(
            state="AVAILABLE", as_of=now,
            items=[SignalView(
                signal_id=identity, instrument="fixture:SPY", strategy_version="trend-v1",
                direction="BUY", status="VALIDATED", expiry_state="CURRENT",
                created_at=now, expires_at=now, strength="0.8", confidence="0.7",
                data_quality_score="1", explanation="Fixture signal",
                contradicting_evidence=["fixture risk"], validation_id=uuid4(),
                passed_stages=["data", "risk"], failed_stages=[], latest_reason="all_validation_stages_passed",
                lifecycle=[SignalLifecycleEventView(
                    event_id=uuid4(), from_status="CANDIDATE", to_status="VALIDATED",
                    actor="signal_validation", reason="all_validation_stages_passed",
                    evidence_references=["signal-validation:fixture"], occurred_at=now,
                )], evidence_classification="SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
                research_or_paper_only=True, automatic_authority=False,
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.risk_decisions.return_value = RiskDecisionPage(
            state="AVAILABLE",
            items=[RiskDecisionView(
                risk_decision_id=identity, intent_id=uuid4(), policy_version_id=uuid4(),
                policy_name="paper-risk", policy_version="v1", policy_content_hash="r" * 64,
                policy_limits={"max_notional": "1000"}, approved=False,
                reasons=["daily_notional_limit"], decided_at=now, reservation_id=None,
                account_id=None, business_date=None, reserved_notional=None,
                reservation_created_at=None, research_or_paper_only=True, automatic_authority=False,
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.strategy_scorecard.return_value = StrategyScorecardView(
            scorecard_id=identity, schema_version="scorecard-v2", strategy_id=uuid4(), strategy_version="trend-v1",
            research_run_id=uuid4(), dataset_version="fixture-v1", feature_versions=["return:1"],
            cost_model_version="cost-v1", evaluated_at=now, knowledge_cutoff=now, status="REVIEW_REQUIRED",
            limitations=["Synthetic fixture"], dataset_health_status="HEALTHY", validation_package_id=None,
            validation_package_content_hash=None, evidence_classification="SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
            evidence_manifest_references=["run:hash"], content_hash="b" * 64, groups=[], complexity_components=[],
        )
        self.queries.regime_run.return_value = RegimeRunView(
            regime_assessment_id=identity, model_version_id=uuid4(), model_version="v1", rule_version="rule-v1",
            dataset_version="fixture-v1", instrument="fixture:SPY", as_of_timestamp=now, knowledge_timestamp=now,
            status="REVIEW_REQUIRED", limitations=["fixture"], evidence_hash="c" * 64,
            dimensions=[RegimeDimensionView(
                observation_id=uuid4(), event_time=now, method="RULE_BASED", dimension="TREND",
                evidence_state="MEASURED", hard_label="UP", probabilities=[RegimeProbabilityView(state="UP", probability="0.8")],
                uncertainty="0.2", input_materialization_ids=[], content_hash="d" * 64,
            )], risk_effects=[],
            risk_boundary="REGIME MAY REDUCE OR BLOCK RISK; REGIME CANNOT INCREASE GLOBAL RISK LIMITS",
        )
        self.queries.portfolio_construction.return_value = PortfolioConstructionView(
            portfolio_construction_run_id=identity, policy_version_id=uuid4(), policy_version="v1",
            regime_run_id=uuid4(), constructed_at=now, status="REVIEW_REQUIRED", review_only=True,
            automatic_authority=False, equity="100000", target_volatility="0.1", cash_weight="0.2",
            gross_weight="0.8", net_weight="0.8", portfolio_volatility="0.09", stressed_volatility="0.11",
            risk_gate_approved=True, risk_gate_reasons=[], limitations=["fixture"], content_hash="e" * 64,
            covariance=CovarianceEvidenceView(
                covariance_id=uuid4(), dataset_version="fixture-v1", dataset_content_hash="f" * 64,
                estimation_version="sample-v1", observations=252, as_of=now, uncertainty="0.2",
                correlation_stress="0.3", source_provider="fixture", source_terms_version="terms-v1", provider_backed=False,
                classification="NO_REAL_PROVIDER_BACKED_COVARIANCE_EVIDENCE",
            ), sleeves=[], constraints=[],
        )
        self.queries.regime_runs.return_value = RegimeRunDiscoveryPage(
            state="AVAILABLE", items=[RegimeRunDiscoveryView(
                run_id=identity, model_version_id=uuid4(), model_version="v1", rule_version="rule-v1",
                dataset_version="fixture-v1", instrument="fixture:SPY", as_of_timestamp=now, status="REVIEW_REQUIRED",
                dimension_summary=[RegimeRunDimensionSummaryView(
                    dimension="TREND", hard_label="UP", top_probability_state="UP", top_probability="0.8", uncertainty="0.2",
                )], uncertainty_summary="TREND=0.2",
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.portfolio_construction_runs.return_value = PortfolioConstructionDiscoveryPage(
            state="AVAILABLE", items=[PortfolioConstructionDiscoveryView(
                run_id=identity, policy_version_id=uuid4(), policy_version="v1", regime_run_id=uuid4(),
                constructed_at=now, status="REVIEW_REQUIRED", review_only=True, automatic_authority=False,
                equity="100000", target_volatility="0.1", portfolio_volatility="0.09", stressed_volatility="0.11",
                risk_gate_approved=True,
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.investment_theses.return_value = InvestmentThesisDiscoveryPage(
            state="AVAILABLE", items=[InvestmentThesisDiscoveryView(
                thesis_id=identity, instrument_id="DEMO:XNAS:DEMO_EQ_A", canonical_symbol="DEMO_EQ_A",
                thesis_version="v1", status="REVIEW_REQUIRED", as_of=now, review_state="REVIEW_REQUIRED",
                synthetic_demo=True, evidence_classification="SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.investment_portfolios.return_value = InvestmentPortfolioDiscoveryPage(
            state="AVAILABLE", items=[InvestmentPortfolioDiscoveryView(
                portfolio_id="demo-investment", as_of=now, review_status="REVIEW_REQUIRED", holdings_count=1,
                evidence_classification="SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.news_events.return_value = NewsEventPage(
            state="EXTERNAL_BLOCKED", provider_state="EXTERNAL_BLOCKED",
            items=[NewsEventView(
                event_id=identity, document_revision_id=uuid4(), source="fixture-news", source_version="v1",
                source_terms_version="terms-v1", published_at=now, source_updated_at=now, ingested_at=now,
                correction_or_retraction_at=now, revision=1, revision_kind="RETRACTION", headline="Fixture retracted",
                category="EARNINGS", novelty="0.5", credibility="0.4", uncertainty="0.6", urgency="0.5",
                horizon="DAYS", assessment_status="WITHDRAWN", rights_state="NOT_APPROVED",
                authorization_state="NOT_AUTHORIZED", provider_activated=False, content_fingerprint="1" * 64,
                provenance_reference="fixture://news/1", limitations=["fixture"], entities=[], correction_chain=[],
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.sre_overview.return_value = SreOverviewView(
            state="BLOCKED", service_version_id=identity, subsystem="api", version="v1", environment="CI",
            deployment_status="EVIDENCE_ONLY", postgres_state="HEALTHY", provider_state="UNAVAILABLE",
            ingestion_checkpoint_freshness="STALE", dataset_freshness="STALE", feature_freshness="STALE",
            research_job_health="HEALTHY", signal_freshness="UNAVAILABLE", risk_status="HEALTHY",
            reconciliation_status="HEALTHY", backup_restore_status="PASSED",
            dependencies=[DependencyHealthView(dependency="postgresql", status="HEALTHY", checked_at=now, latency_ms="1", reason=None)],
            slos=[SloEvidenceView(
                slo_policy_version_id=uuid4(), name="availability", indicator="good/total", target="0.99",
                target_state="TARGET", window_seconds=3600, measured_value="0.98", measured_state="MEASURED",
                window_start=now, window_end=now, claim_status="ENGINEERING_EVIDENCE_ONLY",
            )], incidents=[IncidentView(
                incident_id=uuid4(), severity="CRITICAL", subsystem="POSTGRES_DOWN", opened_at=now,
                acknowledged_at=now, resolved_at=None, status="DECLARED", reason="database unavailable",
                evidence_reference="runbook://postgres",
            )], failure_drills=[],
        )
        self.queries.instruments.return_value = InstrumentDiscoveryPage(
            state="AVAILABLE", items=[InstrumentDiscoveryView(
                instrument_id="US:XNYS:C208", canonical_symbol="C208", asset_class="EQUITY",
                venue="XNYS", lifecycle_status="ACTIVE", valid_from=now, valid_until=None,
                synthetic_demo=False, latest_dataset_version="v1", identifier_mapping_count=1,
                ambiguous_mapping=False,
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.instrument.return_value = InstrumentDetailView(
            instrument_id="US:XNYS:C208", canonical_symbol="C208", asset_class="EQUITY",
            instrument_type="COMMON_STOCK", exchange_name="New York Stock Exchange",
            venue="XNYS", mic="XNYS", base_currency="USD", quote_currency="USD",
            settlement_currency="USD", contract_multiplier="1", contract_size="1",
            tick_size="0.01", lot_size="1", price_precision=2, quantity_precision=0,
            trading_timezone="America/New_York", market_session_type="REGULAR",
            representation_kind="DIRECT", isin=None, cusip=None, registered_at=now,
            lifecycle_status="ACTIVE", synthetic_demo=False, ambiguous_mapping=False,
            identifier_mappings=[], symbol_mappings=[], lifecycle_events=[], dataset_versions=["v1"],
        )
        self.queries.historical_datasets.return_value = HistoricalDatasetPage(
            state="AVAILABLE", items=[HistoricalDatasetView(
                dataset_version_id=identity, source_id=identity, version="v1",
                normalization_version="n1", content_hash="a" * 64, valid_from=now, valid_until=None,
                created_at=now, status="SEALED", provider="TEST", dataset_name="ohlcv",
                asset_scope="US_EQUITIES_ETFS", provider_terms_version="t1",
                authorization_reference="ref1", authorized_at=now, observation_count=100,
                checkpoint_state="HEALTHY", synthetic_demo=False,
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.data_health_assessments.return_value = DataHealthAssessmentPage(
            state="AVAILABLE", overall_state="HEALTHY", total_assessments=1, blocking_count=0,
            items=[DataHealthAssessmentView(
                assessment_id=identity, dataset_version_id=identity, dataset_version="v1",
                scope_type="GLOBAL", scope_value="*", policy_version="p1", evaluated_at=now,
                expected_start=now, expected_end=now, max_action="INFO", blocking=False,
                content_hash="b" * 64, summary={}, findings=[], synthetic_demo=False,
            )], page=PageInfo(limit=50, offset=0, returned=1, has_more=False),
        )
        self.queries.data_health_assessment.return_value = DataHealthAssessmentView(
            assessment_id=identity, dataset_version_id=identity, dataset_version="v1",
            scope_type="GLOBAL", scope_value="*", policy_version="p1", evaluated_at=now,
            expected_start=now, expected_end=now, max_action="INFO", blocking=False,
            content_hash="b" * 64, summary={}, findings=[], synthetic_demo=False,
        )
        self.queries.command_summaries.return_value = []
        self.queries.emergency_stop.return_value = EmergencyStopView(active=[], last_changed_at=None)
        self.queries.daily_summary.return_value = DailySummaryView(
            as_of=now, day=now.date(), current=True, attention=[], data_age=[], recorded=[])
        self.client = TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"),
            InMemoryRateLimiter(max_requests=100), operator_dashboard_queries=self.queries,
        ))
        self.headers = {"Authorization": "Bearer test-token"}

    def test_all_authority_reads_are_protected_typed_and_get_only(self) -> None:
        now = "2026-08-18T00:00:00Z"
        identity = self.queries.feature_definition.return_value.feature_definition_id
        paths = [
            "/operator-dashboard/instruments",
            "/operator-dashboard/instruments/US%3AXNYS%3AC208",
            "/operator-dashboard/historical-datasets",
            "/operator-dashboard/data-health/assessments",
            f"/operator-dashboard/data-health/assessments/{identity}",
            "/operator-dashboard/feature-definitions",
            f"/operator-dashboard/feature-definitions/{identity}",
            f"/operator-dashboard/feature-materializations?feature_id={identity}&instrument=fixture%3ASPY&dataset_version=fixture-v1&decision_time={now}",
            f"/operator-dashboard/signals?as_of={now}&limit=20",
            "/operator-dashboard/risk-decisions?limit=20&offset=0",
            f"/operator-dashboard/risk-decisions?approved=true&has_reservation=false&account_id=fixture-account&policy_version_id={uuid4()}&business_date=2026-08-18",
            f"/operator-dashboard/strategy-scorecards/{identity}",
            "/operator-dashboard/regime-runs",
            f"/operator-dashboard/regime-runs?instrument=fixture%3ASPY&status=REVIEW_REQUIRED&model_version_id={uuid4()}&dataset_version=fixture-v1",
            f"/operator-dashboard/regime-runs/{identity}",
            "/operator-dashboard/portfolio-construction-runs",
            f"/operator-dashboard/portfolio-construction-runs?status=REVIEW_REQUIRED&policy_version_id={uuid4()}&regime_run_id={uuid4()}",
            f"/operator-dashboard/portfolio-construction-runs/{identity}",
            "/operator-dashboard/investment-theses",
            "/operator-dashboard/investment-theses?instrument=DEMO%3AXNAS%3ADEMO_EQ_A&status=REVIEW_REQUIRED&review_state=REVIEW_REQUIRED&synthetic_demo=true",
            "/operator-dashboard/investment-portfolios",
            "/operator-dashboard/investment-portfolios?status=REVIEW_REQUIRED&account_id=demo-investment",
            "/operator-dashboard/news-events?limit=20",
            "/operator-dashboard/daily-summary",
            "/operator-dashboard/sre-overview",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
                self.assertEqual(self.client.get(path, headers={"Authorization": "Bearer invalid"}).status_code, 401)
                response = self.client.get(path, headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
                serialized = response.text.casefold()
                self.assertNotIn("postgresql://", serialized)
                self.assertNotIn("password", serialized)
                self.assertNotIn("test-token", serialized)
                self.assertEqual(self.client.post(path.split("?")[0], headers=self.headers).status_code, 405)

    def test_an_active_emergency_stop_is_reported_and_an_unreadable_log_is_never_not_active(self) -> None:
        def state() -> dict[str, object]:
            payload = self.client.get("/operator-dashboard/command-center", headers=self.headers).json()
            (entry,) = [item for item in payload["states"] if item["id"] == "kill-switch"]
            return entry

        self.assertEqual((state()["status"], state()["details"]["active"]), ("AVAILABLE", []))
        at = datetime(2026, 12, 1, tzinfo=UTC)
        self.queries.emergency_stop.return_value = EmergencyStopView(
            active=[ActiveStopView(scope="GLOBAL", switched_on_at=at, actor="operator")], last_changed_at=at)
        self.assertEqual(state()["status"], "BLOCKED")
        self.assertEqual(state()["details"]["active"], [{"scope": "GLOBAL", "switched_on_at": "2026-12-01T00:00:00Z", "actor": "operator"}])
        self.queries.emergency_stop.side_effect = DashboardQueryError("operator_dashboard_query_failed")
        self.assertEqual((state()["status"], state()["details"]), ("ERROR", {}))

    def test_a_day_that_has_not_come_is_refused_before_any_read(self) -> None:
        response = self.client.get("/operator-dashboard/daily-summary?day=9999-01-01", headers=self.headers)
        self.assertEqual(response.status_code, 422)
        self.queries.daily_summary.assert_not_called()
        self.queries.daily_summary.side_effect = DashboardQueryError("operator_dashboard_query_failed")
        self.assertEqual(self.client.get("/operator-dashboard/daily-summary", headers=self.headers).status_code, 503)

    def test_query_validation_fails_closed_without_calling_authority(self) -> None:
        identity = self.queries.feature_definition.return_value.feature_definition_id
        naive = self.client.get(
            f"/operator-dashboard/feature-materializations?feature_id={identity}&instrument=fixture%3ASPY&dataset_version=v1&decision_time=2026-01-01T00%3A00%3A00",
            headers=self.headers,
        )
        oversized = self.client.get("/operator-dashboard/feature-definitions?limit=101", headers=self.headers)
        inverted = self.client.get(
            "/operator-dashboard/news-events?start=2026-08-19T00%3A00%3A00Z&end=2026-08-18T00%3A00%3A00Z",
            headers=self.headers,
        )
        invalid_id = self.client.get("/operator-dashboard/regime-runs/not-a-uuid", headers=self.headers)
        invalid_signal = self.client.get("/operator-dashboard/signals?as_of=2026-01-01T00%3A00%3A00&status=UNKNOWN", headers=self.headers)
        invalid_regime_status = self.client.get("/operator-dashboard/regime-runs?status=NOT_A_STATUS", headers=self.headers)
        invalid_regime_model_version = self.client.get("/operator-dashboard/regime-runs?model_version_id=not-a-uuid", headers=self.headers)
        oversized_regime = self.client.get("/operator-dashboard/regime-runs?limit=101", headers=self.headers)
        invalid_portfolio_status = self.client.get("/operator-dashboard/portfolio-construction-runs?status=NOT_A_STATUS", headers=self.headers)
        invalid_portfolio_regime_run = self.client.get("/operator-dashboard/portfolio-construction-runs?regime_run_id=not-a-uuid", headers=self.headers)
        negative_portfolio_offset = self.client.get("/operator-dashboard/portfolio-construction-runs?offset=-1", headers=self.headers)
        invalid_risk_business_date = self.client.get("/operator-dashboard/risk-decisions?business_date=not-a-date", headers=self.headers)
        invalid_risk_policy_version = self.client.get("/operator-dashboard/risk-decisions?policy_version_id=not-a-uuid", headers=self.headers)
        oversized_investment_theses = self.client.get("/operator-dashboard/investment-theses?limit=101", headers=self.headers)
        negative_investment_theses_offset = self.client.get("/operator-dashboard/investment-theses?offset=-1", headers=self.headers)
        oversized_investment_portfolios = self.client.get("/operator-dashboard/investment-portfolios?limit=101", headers=self.headers)
        self.assertEqual(
            (
                naive.status_code, oversized.status_code, inverted.status_code, invalid_id.status_code, invalid_signal.status_code,
                invalid_regime_status.status_code, invalid_regime_model_version.status_code, oversized_regime.status_code,
                invalid_portfolio_status.status_code, invalid_portfolio_regime_run.status_code, negative_portfolio_offset.status_code,
                invalid_risk_business_date.status_code, invalid_risk_policy_version.status_code,
                oversized_investment_theses.status_code, negative_investment_theses_offset.status_code,
                oversized_investment_portfolios.status_code,
            ),
            (422, 422, 422, 422, 422, 422, 422, 422, 422, 422, 422, 422, 422, 422, 422, 422),
        )
        self.queries.regime_runs.assert_not_called()
        self.queries.portfolio_construction_runs.assert_not_called()
        self.queries.investment_theses.assert_not_called()
        self.queries.investment_portfolios.assert_not_called()

    def test_investment_discovery_surfaces_fail_closed_evidence_classification(self) -> None:
        """Module 2B-4: the API must pass through the authority's classification verbatim,
        never recompute or default it to a real-data claim when absent."""
        theses = self.client.get("/operator-dashboard/investment-theses", headers=self.headers)
        portfolios = self.client.get("/operator-dashboard/investment-portfolios", headers=self.headers)
        self.assertEqual(theses.json()["items"][0]["evidence_classification"], "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")
        self.assertEqual(portfolios.json()["items"][0]["evidence_classification"], "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")
        self.assertNotEqual(theses.json()["items"][0]["evidence_classification"], "REAL_DATA_RESEARCH_EVIDENCE")
        self.assertNotEqual(portfolios.json()["items"][0]["evidence_classification"], "REAL_DATA_RESEARCH_EVIDENCE")

    def test_regime_and_portfolio_discovery_never_expose_automatic_authority(self) -> None:
        """Module 2B-3 invariant: regime effects, portfolio review-only and automatic_authority stay fail-closed."""
        regime_response = self.client.get("/operator-dashboard/regime-runs", headers=self.headers)
        portfolio_response = self.client.get("/operator-dashboard/portfolio-construction-runs", headers=self.headers)
        regime_run_response = self.client.get(
            f"/operator-dashboard/regime-runs/{self.queries.regime_run.return_value.regime_assessment_id}", headers=self.headers,
        )
        portfolio_run_response = self.client.get(
            f"/operator-dashboard/portfolio-construction-runs/{self.queries.portfolio_construction.return_value.portfolio_construction_run_id}",
            headers=self.headers,
        )
        self.assertEqual(portfolio_response.json()["items"][0]["automatic_authority"], False)
        self.assertEqual(portfolio_response.json()["items"][0]["review_only"], True)
        self.assertEqual(portfolio_run_response.json()["automatic_authority"], False)
        self.assertEqual(portfolio_run_response.json()["review_only"], True)
        self.assertNotIn("automatic_authority", regime_response.json()["items"][0])
        self.assertIn("REGIME MAY REDUCE OR BLOCK RISK", regime_run_response.json()["risk_boundary"])



    def test_decimal_canonical_normalization_preserves_precision_and_removes_database_scale(self) -> None:
        self.assertIsNone(_decimal(None))
        self.assertEqual(_decimal(Decimal("250.000000000000")), "250")
        self.assertEqual(_decimal(Decimal("0.010000000000")), "0.01")
        self.assertEqual(_decimal(Decimal("0.000000000000")), "0")
        self.assertEqual(_decimal(Decimal("1000000.000000")), "1000000")
        self.assertEqual(_decimal(Decimal("0.000000123000")), "0.000000123")
        self.assertEqual(_decimal(250), "250")
        self.assertEqual(_decimal("250.0000"), "250")
        self.assertEqual(_decimal("0.00"), "0")
        with self.assertRaises(DashboardQueryError):
            _decimal(Decimal("NaN"))
        with self.assertRaises(DashboardQueryError):
            _decimal(Decimal("Infinity"))

    def test_strategy_definition_copies_only_recorded_rules(self) -> None:
        self.assertIsNone(_strategy_definition({"required_datasets": ["bars-v1"], "execution_authority": False}))
        definition = _strategy_definition({
            "entry_logic": "Enter when momentum is positive.", "exit_logic": "  ", "sizing_policy": 5,
            "maximum_research_exposure": "0.5", "parameters": [["threshold", "0"], ["broken"]],
            "expected_failure_regimes": ["Whipsaw", 7], "limitations": "not a list",
        })
        assert definition is not None
        self.assertEqual(definition.entry_logic, "Enter when momentum is positive.")
        self.assertIsNone(definition.exit_logic)
        self.assertIsNone(definition.sizing_policy)
        self.assertEqual(definition.maximum_research_exposure, "0.5")
        self.assertEqual(definition.parameters, {"threshold": "0"})
        self.assertEqual(definition.failure_conditions, ["Whipsaw"])
        self.assertEqual(definition.limitations, [])

    def test_feature_manifest_objects_read_as_name_and_version(self) -> None:
        self.assertEqual(
            _feature_versions([{"feature_id": "f-1", "name": "momentum", "semantic_version": "1.0.0"}, "return:1.0.0"]),
            ["momentum:1.0.0", "return:1.0.0"],
        )
        self.assertEqual(_feature_versions([{"feature_id": "f-1"}]), ["f-1"])
        self.assertEqual(_feature_versions(None), [])

if __name__ == "__main__":
    unittest.main()
