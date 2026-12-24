import unittest
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from trade_platform.strategy_scorecard_v2 import (
    EvidenceState,
    MetricFamily,
    MetricObservation,
    ScorecardStatus,
    ScorecardV2Error,
    StrategyScorecardV2,
    complexity_components,
    performance_metrics,
    tail_risk_metrics,
    trade_activity_metrics,
)


class StrategyScorecardV2Tests(unittest.TestCase):
    def _scorecard(self, *, health: str = "HEALTHY") -> StrategyScorecardV2:
        now = datetime(2025, 1, 1, tzinfo=UTC)
        return StrategyScorecardV2(
            "scorecard-v2",
            uuid4(),
            "fixture-v1",
            uuid4(),
            "dataset-v1",
            ("feature-v1",),
            "cost-v1",
            now,
            now,
            ScorecardStatus.REVIEW_REQUIRED,
            ("Synthetic fixture; no investment conclusion.",),
            performance_metrics((Decimal("0.01"), Decimal("-0.02")), periods_per_year=252),
            (),
            health,
            (),
            {"research_run": "a" * 64},
        )

    def test_performance_metrics_are_explicit_about_unavailable_annualization_and_zero_volatility(self) -> None:
        metrics = performance_metrics((Decimal("0.01"), Decimal("0.01")), periods_per_year=252)
        by_name = {item.name: item for item in metrics}
        self.assertEqual(by_name["cagr"].state, EvidenceState.UNAVAILABLE)
        self.assertEqual(by_name["sharpe"].state, EvidenceState.UNAVAILABLE)
        self.assertEqual(by_name["number_of_trades"].value, Decimal("2"))

    def test_negative_returns_have_drawdown_tail_and_sortino_evidence(self) -> None:
        metrics = performance_metrics(
            (Decimal("0.1"), Decimal("-0.2"), Decimal("0.05")), periods_per_year=3
        )
        by_name = {item.name: item for item in metrics}
        self.assertEqual(by_name["max_drawdown"].family, MetricFamily.PERFORMANCE)
        self.assertLess(by_name["max_drawdown"].value, Decimal("0"))
        self.assertIsNotNone(by_name["sortino"].value)
        self.assertIsNotNone(by_name["sharpe"].value)
        self.assertIsNotNone(by_name["calmar"].value)
        no_trade = {item.name: item for item in performance_metrics((), periods_per_year=252)}
        self.assertEqual(no_trade["number_of_trades"].value, Decimal("0"))
        self.assertEqual(no_trade["sharpe"].state, EvidenceState.UNAVAILABLE)

    def test_tail_risk_and_complexity_are_explicit_and_non_authoritative(self) -> None:
        tail = tail_risk_metrics((Decimal("-0.02"), Decimal("0.01")), tail_probability=Decimal("0.50"))
        self.assertEqual(tail[0].family, MetricFamily.RISK)
        self.assertEqual(tail[0].state, EvidenceState.MEASURED)
        with self.assertRaises(TypeError):
            tail_risk_metrics((Decimal("-0.02"),))  # type: ignore[call-arg]
        unavailable = tail_risk_metrics((Decimal("-0.02"),), tail_probability=Decimal("0.05"))
        self.assertEqual({("tail_probability:0.5",)}, {item.dimensions for item in tail})
        self.assertEqual({("tail_probability:0.05",)}, {item.dimensions for item in unavailable})
        for unusable in ("0", "1", "NaN", "Infinity"):
            with self.subTest(unusable=unusable), self.assertRaisesRegex(ScorecardV2Error, "invalid_tail_risk_inputs"):
                tail_risk_metrics((Decimal("-0.02"),), tail_probability=Decimal(unusable))
        components = complexity_components(parameter_count=2, turnover=Decimal("1.5"), sample_size=100)
        self.assertEqual(
            {item.name: item.value for item in components},
            {"parameter_count": Decimal("2"), "turnover": Decimal("1.5"), "sample_size": Decimal("100")},
        )
        for item in components:
            item.validate()
        activity = trade_activity_metrics(
            turnover=None, exposure=Decimal("0.5"), average_holding_period=None
        )
        self.assertEqual(activity[0].state, EvidenceState.UNAVAILABLE)
        self.assertEqual(activity[1].value, Decimal("0.5"))

    def test_a_scorecard_stored_before_the_tail_was_recorded_keeps_its_hash(self) -> None:
        fixed = datetime(2025, 1, 1, tzinfo=UTC)

        def scorecard(dimensions: tuple[str, ...]) -> StrategyScorecardV2:
            return StrategyScorecardV2(
                "strategy-scorecard-v2", UUID(int=1), "fixture-v1", UUID(int=2), "dataset-v1", ("feature-v1",), "cost-v1",
                fixed, fixed, ScorecardStatus.REVIEW_REQUIRED, ("Synthetic fixture.",),
                (MetricObservation(MetricFamily.RISK, "value_at_risk", EvidenceState.MEASURED, Decimal("-0.02"), "fraction", dimensions),),
                (), "HEALTHY", (), {"research_run": "a" * 64},
            )

        # Hash computed by the code before the tail probability was recorded.
        self.assertEqual("8bc9949c0b59c0f067f551a082a7e7484ff5432a7883df2264e03c28796239e0", scorecard(()).content_hash())  # pragma: allowlist secret
        self.assertNotEqual(scorecard(()).scorecard_id, scorecard(("tail_probability:0.05",)).scorecard_id)

    def test_blocked_health_cannot_be_represented_as_reviewable_and_manifest_is_required(self) -> None:
        with self.assertRaisesRegex(ScorecardV2Error, "blocked_data_health"):
            self._scorecard(health="BLOCKED").validate()
        with self.assertRaisesRegex(ScorecardV2Error, "evidence_manifest"):
            self._scorecard().__class__(
                "scorecard-v2",
                uuid4(),
                "fixture-v1",
                uuid4(),
                "dataset-v1",
                ("feature-v1",),
                "cost-v1",
                datetime(2025, 1, 1, tzinfo=UTC),
                datetime(2025, 1, 1, tzinfo=UTC),
                ScorecardStatus.REVIEW_REQUIRED,
                ("Synthetic fixture; no investment conclusion.",),
                performance_metrics((Decimal("0.01"),), periods_per_year=252),
                (),
                "HEALTHY",
                (),
                {"research_run": "not-a-hash"},
            ).validate()

    def test_identity_replays_from_canonical_evidence_and_assumptions_remain_labeled(self) -> None:
        scorecard = self._scorecard()
        self.assertEqual(scorecard.scorecard_id, replace(scorecard).scorecard_id)
        observation = MetricObservation(
            MetricFamily.EXECUTION,
            "fee_assumption",
            EvidenceState.ASSUMED,
            Decimal("0.001"),
            "fraction",
        )
        observation.validate()
