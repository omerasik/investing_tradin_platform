import random
import unittest
from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from trade_platform.portfolio_construction_v2 import (
    ConstraintState,
    ConstructionStatus,
    CovarianceEstimateV2,
    PortfolioConstructionPolicyV2,
    PortfolioConstructionV2Error,
    StrategySleeveInputV2,
    _decimal,
    construct_multi_strategy_portfolio,
)

NOW = datetime(2025, 2, 1, tzinfo=UTC)
REGIME_RUN_ID = UUID("10000000-0000-0000-0000-000000000001")
REGIME_HASH = "a" * 64
HEALTH_ID = UUID("20000000-0000-0000-0000-000000000001")
COVARIANCE_DATASET_ID = UUID("20000000-0000-0000-0000-000000000002")
COVARIANCE_DATASET_HASH = "b" * 64


def policy() -> PortfolioConstructionPolicyV2:
    return PortfolioConstructionPolicyV2(
        policy_id=UUID("30000000-0000-0000-0000-000000000001"),
        version="cycle205-v1",
        implementation_version="portfolio-construction-v2.0.0",
        equity=Decimal("1000000"),
        target_volatility=Decimal("0.12"),
        maximum_gross_leverage=Decimal("1"),
        maximum_net_leverage=Decimal("1"),
        maximum_sleeve_weight=Decimal("0.7"),
        maximum_stress_loss_weight=Decimal("0.30"),
        minimum_liquidity_score=Decimal("0.5"),
        maximum_drawdown=Decimal("0.20"),
        minimum_decay_score=Decimal("0.4"),
        covariance_uncertainty=Decimal("0.25"),
        correlation_stress=Decimal("0.50"),
        stress_shock=Decimal("-0.20"),
        group_weight_limits=(("asset_class:EQUITY", Decimal("1")),),
        factor_exposure_limits=(("market", Decimal("1")),),
        created_at=NOW,
    )


def sleeve(key: str, *, volatility: str, regime: str = "1") -> StrategySleeveInputV2:
    return StrategySleeveInputV2(
        strategy_key=key,
        strategy_version_id=uuid4(),
        scorecard_id=uuid4(),
        validation_package_id=uuid4(),
        regime_candidate_id=uuid4(),
        normalized_signal=Decimal("0.8"),
        standalone_volatility=Decimal(volatility),
        risk_budget=Decimal("0.5"),
        capacity_weight=Decimal("0.9"),
        liquidity_score=Decimal("0.9"),
        drawdown=Decimal("0.05"),
        decay_score=Decimal("0.8"),
        regime_current_multiplier=Decimal("1"),
        regime_proposed_multiplier=Decimal(regime),
        delta_adjusted_multiplier=Decimal("1"),
        pending_order_weight=Decimal("0"),
        fx_weight=Decimal("0"),
        groups=(
            ("asset_class", "EQUITY"),
            ("sector", "DIVERSIFIED"),
            ("country", "US"),
            ("currency", "USD"),
            ("broker", "PAPER"),
            ("exchange", "MULTI"),
            ("correlation_cluster", "RISK"),
        ),
        factor_loadings=(("market", Decimal("1")),),
        scorecard_status=ConstructionStatus.REVIEW_REQUIRED,
        validation_integrity="VERIFIED",
        regime_status=ConstructionStatus.REVIEW_REQUIRED,
    )


def covariance(keys: tuple[str, ...] = ("breakout", "trend")) -> CovarianceEstimateV2:
    return CovarianceEstimateV2(
        strategy_keys=keys,
        matrix=(
            (Decimal("0.04"), Decimal("0.018")),
            (Decimal("0.018"), Decimal("0.09")),
        ),
        dataset_version_id=COVARIANCE_DATASET_ID,
        dataset_version="cycle205-covariance-v1",
        dataset_content_hash=COVARIANCE_DATASET_HASH,
        estimation_version="synthetic-oos-covariance-v1",
        observations=120,
        as_of=NOW - timedelta(days=1),
    )


def run(
    sleeves: tuple[StrategySleeveInputV2, ...],
    *,
    health: str = "HEALTHY",
    estimate: CovarianceEstimateV2 | None = None,
):
    return construct_multi_strategy_portfolio(
        policy(),
        regime_run_id=REGIME_RUN_ID,
        regime_content_hash=REGIME_HASH,
        covariance=covariance() if estimate is None else estimate,
        sleeves=sleeves,
        data_health_status=health,
        data_health_assessment_ids=(HEALTH_ID,),
        constructed_at=NOW,
    )


class PortfolioConstructionV2Tests(unittest.TestCase):
    def test_deterministic_constrained_candidate_binds_all_authorities(self) -> None:
        sleeves = (sleeve("trend", volatility="0.30"), sleeve("breakout", volatility="0.20"))
        first = run(sleeves)
        second = run(sleeves)

        self.assertEqual(first.run_id, second.run_id)
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertEqual(first.status, ConstructionStatus.REVIEW_REQUIRED)
        self.assertEqual(first.target.status, ConstructionStatus.REVIEW_REQUIRED)
        self.assertTrue(first.risk_gate.approved)
        self.assertFalse(first.target.automatic_authority)
        self.assertFalse(first.risk_gate.automatic_authority)
        self.assertLessEqual(first.target.gross_weight, first.policy.maximum_gross_leverage)
        self.assertLessEqual(first.target.stressed_volatility, first.policy.target_volatility)
        self.assertGreater(first.target.cash_weight, Decimal("0"))
        self.assertEqual(tuple(item.strategy_key for item in first.sleeves), ("breakout", "trend"))
        self.assertTrue(all(item.scorecard_id for item in first.sleeves))
        self.assertTrue(all(item.validation_package_id for item in first.sleeves))
        self.assertTrue(all(item.regime_candidate_id for item in first.sleeves))
        self.assertIn("SYNTHETIC_ENGINEERING_EVIDENCE_ONLY", first.limitations)
        self.assertIn("NO_SIGNAL_ORDER_OMS_BROKER_OR_EXECUTION_AUTHORITY", first.limitations)

    def test_regime_uncertainty_capacity_liquidity_drawdown_and_decay_only_reduce(self) -> None:
        baseline = sleeve("breakout", volatility="0.20")
        reduced = sleeve("trend", volatility="0.30", regime="0.5")
        result = run((reduced, baseline))
        weights = {item.strategy_key: item for item in result.target.sleeves}
        self.assertIn("regime_reduction", weights["trend"].adjustment_reasons)
        self.assertIn("capacity_reduction", weights["trend"].adjustment_reasons)

        disabled = replace(
            reduced,
            liquidity_score=Decimal("0.1"),
            drawdown=Decimal("0.3"),
            decay_score=Decimal("0.1"),
        )
        disabled_result = run((disabled, baseline))
        disabled_weight = next(
            item for item in disabled_result.target.sleeves if item.strategy_key == "trend"
        )
        self.assertEqual(disabled_weight.target_weight, Decimal("0"))
        self.assertEqual(
            set(disabled_weight.adjustment_reasons),
            {
                "regime_reduction",
                "capacity_reduction",
                "liquidity_disabled",
                "drawdown_disabled",
                "signal_decay_disabled",
            },
        )
        raw_off_diagonal = covariance().matrix[0][1]
        self.assertGreater(result.stressed_covariance[0][1], raw_off_diagonal)

    def test_ineligible_or_blocked_data_health_fails_closed_with_zero_candidate(self) -> None:
        invalid = replace(
            sleeve("trend", volatility="0.30"),
            validation_integrity="LEGACY_UNVERIFIABLE",
        )
        other = sleeve("breakout", volatility="0.20")
        ineligible = run((invalid, other))
        self.assertEqual(ineligible.status, ConstructionStatus.BLOCKED)
        self.assertEqual(ineligible.target.gross_weight, Decimal("0"))
        self.assertIn("trend:validation_package_not_verified", ineligible.reasons)

        blocked_health = run((invalid, other), health="BLOCKED")
        self.assertEqual(blocked_health.status, ConstructionStatus.BLOCKED)
        self.assertEqual(blocked_health.target.gross_weight, Decimal("0"))
        self.assertIn("portfolio_data_health_blocked", blocked_health.reasons)

    def test_binding_future_covariance_risk_increase_and_hidden_leverage_are_rejected(self) -> None:
        trend = sleeve("trend", volatility="0.30")
        breakout = sleeve("breakout", volatility="0.20")
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "covariance_strategy_binding_mismatch"):
            run((trend, breakout), estimate=covariance(("breakout", "missing")))
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "future_covariance_rejected"):
            run(
                (trend, breakout),
                estimate=replace(covariance(), as_of=NOW + timedelta(seconds=1)),
            )

        increased = replace(trend, regime_proposed_multiplier=Decimal("1.1"))
        increase_run = run((increased, breakout))
        self.assertEqual(increase_run.status, ConstructionStatus.BLOCKED)
        self.assertIn("trend:regime_risk_increase_prohibited", increase_run.reasons)
        self.assertEqual(increase_run.target.gross_weight, Decimal("0"))

        hidden = replace(trend, pending_order_weight=Decimal("1.2"))
        hidden_run = run((hidden, breakout))
        self.assertEqual(hidden_run.status, ConstructionStatus.BLOCKED)
        self.assertIn("pending_or_fx_hidden_leverage_exceeds_policy", hidden_run.reasons)
        self.assertFalse(hidden_run.risk_gate.approved)
        state = next(
            item.state for item in hidden_run.constraints if item.name == "aggregate_exposure_limits"
        )
        self.assertEqual(state, ConstraintState.BLOCKED)

    def test_a_sleeve_must_state_its_eligibility_evidence(self) -> None:
        complete = sleeve("trend", volatility="0.30")
        values = {item.name: getattr(complete, item.name) for item in fields(complete) if item.init}
        for name in ("scorecard_status", "validation_integrity", "regime_status"):
            with self.subTest(name=name), self.assertRaisesRegex(TypeError, name):
                StrategySleeveInputV2(**{key: value for key, value in values.items() if key != name})

    def test_every_persisted_value_is_at_column_scale_and_keeps_its_limit_after_rounding(self) -> None:
        """Seeded books whose weights never terminate: long, short, mixed, with pending and FX weights."""
        generator = random.Random(20260816)
        third = Decimal(1) / Decimal(3)
        reviewed = reduced = 0
        for case in range(120):
            sleeves = tuple(
                replace(
                    sleeve(key, volatility=volatility),
                    normalized_signal=generator.choice((-1, 1)) * third * generator.randint(1, 3),
                    risk_budget=Decimal(generator.randint(1, 9)) / 7,
                    capacity_weight=Decimal(generator.randint(1, 13)) / 13,
                    delta_adjusted_multiplier=Decimal(generator.randint(5, 20)) / 11,
                    pending_order_weight=Decimal(generator.randint(-3, 3)) / 97,
                    fx_weight=Decimal(generator.randint(-3, 3)) / 89,
                )
                for key, volatility in (("breakout", "0.20"), ("trend", "0.30"))
            )
            limits = replace(
                policy(),
                equity=Decimal("1234567.890123456789"),
                target_volatility=Decimal(generator.randint(2, 20)) / 100,
                maximum_gross_leverage=Decimal(generator.randint(20, 120)) / 100,
                maximum_net_leverage=Decimal(generator.randint(10, 60)) / 7 / 10,
                maximum_sleeve_weight=Decimal(generator.randint(3, 6)) / 7,
                group_weight_limits=(("asset_class:EQUITY", Decimal(generator.randint(10, 60)) / 70),),
            )
            result = construct_multi_strategy_portfolio(
                limits, regime_run_id=REGIME_RUN_ID, regime_content_hash=REGIME_HASH, covariance=covariance(),
                sleeves=sleeves, data_health_status="HEALTHY", data_health_assessment_ids=(HEALTH_ID,), constructed_at=NOW,
            )
            target, gate = result.target, result.risk_gate
            values = [target.cash_weight, target.gross_weight, target.net_weight, target.portfolio_volatility, target.stressed_volatility, gate.gross_notional, gate.net_notional, gate.stress_loss]
            for item in target.sleeves:
                values += [item.target_weight, item.effective_notional, item.marginal_risk, item.component_risk]
            values += [value for item in result.constraints for value in (item.observed, item.limit) if value is not None]
            with self.subTest(case=case):
                self.assertTrue(all(value == value.quantize(Decimal("1E-12")) for value in values))
                self.assertEqual(Decimal(1), target.cash_weight + target.net_weight)
                self.assertEqual(gate.gross_notional, sum(abs(item.effective_notional) for item in target.sleeves))
                self.assertEqual(gate.net_notional, sum(item.effective_notional for item in target.sleeves))
                self.assertTrue(all(abs(item.target_weight) <= limits.maximum_sleeve_weight for item in target.sleeves))
                self.assertLessEqual(target.stressed_volatility, limits.target_volatility)
                if "aggregate_constraints_not_satisfied" not in result.reasons:
                    self.assertLessEqual(target.gross_weight, limits.maximum_gross_leverage)
                    self.assertLessEqual(abs(target.net_weight), limits.maximum_net_leverage)
                    self.assertLessEqual(abs(gate.net_notional), limits.maximum_net_leverage * limits.equity)
                    self.assertLessEqual(abs(target.net_weight), limits.group_weight_limits[0][1])
                    self.assertFalse([reason for reason in result.reasons if "exposure_limit" in reason])
            reviewed += result.status is ConstructionStatus.REVIEW_REQUIRED
            reduced += any("aggregate_constraint_reduction" in item.adjustment_reasons for item in target.sleeves)
        self.assertGreater(reviewed, 20)
        self.assertGreater(reduced, 20)

    def test_evidence_with_unrounded_values_cannot_be_hashed(self) -> None:
        result = run((sleeve("trend", volatility="0.30"), sleeve("breakout", volatility="0.20")))
        excess = Decimal("0.0000000000001")
        for name in ("gross_weight", "portfolio_volatility"):
            with self.subTest(name=name), self.assertRaisesRegex(PortfolioConstructionV2Error, f"not_at_column_scale:{name}"):
                replace(result.target, **{name: getattr(result.target, name) + excess})
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "cash_residual_mismatch"):
            replace(result.target, cash_weight=result.target.cash_weight + Decimal("0.000000000001"))
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "not_at_column_scale:target_weight"):
            replace(result.target.sleeves[0], target_weight=excess)
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "not_at_column_scale:stress_loss"):
            replace(result.risk_gate, stress_loss=excess)
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "not_at_column_scale:observed"):
            replace(result.constraints[-1], observed=excess)
        with self.assertRaisesRegex(PortfolioConstructionV2Error, "exceeds_column_range:target_weight"):
            replace(result.target.sleeves[0], target_weight=Decimal("1000000"))

    def test_a_policy_value_that_its_column_cannot_hold_is_refused_not_rounded(self) -> None:
        for name in ("equity", "target_volatility", "maximum_gross_leverage", "covariance_uncertainty", "correlation_stress"):
            with self.subTest(name=name), self.assertRaisesRegex(PortfolioConstructionV2Error, f"not_at_column_scale:{name}"):
                replace(policy(), **{name: Decimal("0.1234567890123")})

    def test_hash_text_keeps_every_digit_of_a_thirty_digit_amount(self) -> None:
        self.assertEqual("123456789012345678.123456789012", _decimal(Decimal("123456789012345678.123456789012")))
        self.assertEqual(("100", "0", "0.1", "-2.5"), tuple(_decimal(Decimal(text)) for text in ("1E+2", "-0.00", "0.100", "-2.50")))

    def test_hash_does_not_depend_on_the_time_zone_of_the_construction_time(self) -> None:
        result = run((sleeve("trend", volatility="0.30"), sleeve("breakout", volatility="0.20")))
        elsewhere = NOW.astimezone(timezone(timedelta(hours=3)))
        self.assertEqual(result.target.content_hash, replace(result.target, created_at=elsewhere).content_hash)
        self.assertEqual(result.content_hash, replace(result, constructed_at=elsewhere).content_hash)


if __name__ == "__main__":
    unittest.main()
