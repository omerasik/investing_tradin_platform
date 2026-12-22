import unittest
from decimal import Decimal

from trade_platform.portfolio_risk import (
    PortfolioExposure,
    PortfolioRiskPolicy,
    PortfolioRiskPolicyError,
    StressScenario,
    concentration_breaches,
    evaluate_portfolio,
    factor_exposures,
    gross_and_net,
    grouped_exposures,
    historical_var_cvar,
    maximum_drawdown_loss,
    stress,
    uncovered_exposures,
    weighted_exposure,
)

# "No shock" is a statement about every asset class held, never an omission.
UNSHOCKED = StressScenario("none", {"EQUITY": Decimal("0"), "COMMODITY": Decimal("0")})


class PortfolioRiskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.exposures = [PortfolioExposure("US:NYSE:SPY", Decimal("600"), "EQUITY", "INDEX"), PortfolioExposure("XAU:USD", Decimal("-100"), "COMMODITY", "METALS")]

    def test_gross_net_and_concentration(self) -> None:
        self.assertEqual(gross_and_net(self.exposures), (Decimal("700"), Decimal("500")))
        self.assertEqual(concentration_breaches(self.exposures, Decimal("1000"), Decimal("0.5")), ("US:NYSE:SPY",))

    def test_generalized_stress_records_contributions(self) -> None:
        result = stress(self.exposures, StressScenario("risk_off", {"EQUITY": Decimal("-0.1"), "COMMODITY": Decimal("0.05")}))
        self.assertEqual(result.loss, Decimal("-65"))
        self.assertEqual(result.contributions["US:NYSE:SPY"], Decimal("-60"))

    def test_policy_produces_explainable_risk_block(self) -> None:
        decision = evaluate_portfolio(self.exposures, Decimal("1000"), StressScenario("risk_off", {"EQUITY": Decimal("-0.1"), "COMMODITY": Decimal("0")}), PortfolioRiskPolicy(Decimal("650"), Decimal("0.5"), Decimal("50")))
        self.assertFalse(decision.approved)
        self.assertIn("gross_exposure_limit", decision.reasons)
        self.assertIn("concentration:US:NYSE:SPY", decision.reasons)
        self.assertIn("scenario_loss_limit:risk_off", decision.reasons)

    def test_every_stress_scenario_is_evaluated_and_worst_loss_is_retained(self) -> None:
        policy = PortfolioRiskPolicy(Decimal("1000"), Decimal("1"), Decimal("50"))
        decision = evaluate_portfolio(self.exposures, Decimal("1000"), (
            StressScenario("mild", {"EQUITY": Decimal("-0.01"), "COMMODITY": Decimal("0")}),
            StressScenario("severe", {"EQUITY": Decimal("-0.1"), "COMMODITY": Decimal("0.05")}),
        ), policy)
        self.assertFalse(decision.approved)
        self.assertEqual(decision.stress_loss, Decimal("-65"))
        self.assertEqual(tuple(result.scenario for result in decision.stress_results), ("mild", "severe"))
        self.assertEqual(decision.reasons, ("scenario_loss_limit:severe",))

    def test_group_limits_and_historical_var_cvar_are_explicit(self) -> None:
        exposures = [PortfolioExposure("US:NYSE:SPY", Decimal("600"), "EQUITY", "INDEX", country="US", currency="USD"), PortfolioExposure("XAU:USD", Decimal("-100"), "COMMODITY", "METALS", country="GLOBAL", currency="USD")]
        self.assertEqual(grouped_exposures(exposures, "currency"), {"USD": Decimal("500")})
        metrics = historical_var_cvar([Decimal("-0.05"), Decimal("-0.03"), Decimal("0.01"), Decimal("0.02"), Decimal("0.04")], tail_probability=Decimal("0.4"))
        self.assertEqual((metrics.var_loss, metrics.cvar_loss), (Decimal("0.03"), Decimal("0.04")))
        policy = PortfolioRiskPolicy(Decimal("1000"), Decimal("1"), Decimal("1000"), maximum_net_notional=Decimal("400"), maximum_var_loss=Decimal("0.02"), maximum_cvar_loss=Decimal("0.03"), minimum_historical_observations=5, tail_probability=Decimal("0.4"), maximum_group_notionals={"currency:USD": Decimal("400")})
        decision = evaluate_portfolio(exposures, Decimal("1000"), UNSHOCKED, policy, historical_returns=[Decimal("-0.05"), Decimal("-0.03"), Decimal("0.01"), Decimal("0.02"), Decimal("0.04")])
        self.assertEqual(decision.tail_probability, Decimal("0.4"))
        self.assertFalse(decision.approved)
        self.assertEqual(set(decision.reasons), {"net_exposure_limit", "group_exposure_limit:currency:USD", "var_limit", "cvar_limit"})

    def test_configured_var_limit_rejects_missing_history(self) -> None:
        decision = evaluate_portfolio(self.exposures, Decimal("1000"), UNSHOCKED, PortfolioRiskPolicy(Decimal("1000"), Decimal("1"), Decimal("1000"), maximum_var_loss=Decimal("0.1"), minimum_historical_observations=1, tail_probability=Decimal("0.05")))
        self.assertIn("missing_var_history", decision.reasons)

    def test_a_tail_metric_is_never_computed_at_an_assumed_probability(self) -> None:
        with self.assertRaises(TypeError):
            historical_var_cvar([Decimal("-0.05")])  # type: ignore[call-arg]
        history = [Decimal("-0.05"), Decimal("0.01")]
        limits = (Decimal("1000"), Decimal("1"), Decimal("1000"))
        for name in ("maximum_var_loss", "maximum_cvar_loss"):
            policy = PortfolioRiskPolicy(*limits, minimum_historical_observations=1, **{name: Decimal("1")})
            decision = evaluate_portfolio(self.exposures, Decimal("1000"), UNSHOCKED, policy, historical_returns=history)
            self.assertEqual((False, ("missing_tail_probability",)), (decision.approved, decision.reasons))
        unlimited = evaluate_portfolio(self.exposures, Decimal("1000"), UNSHOCKED, PortfolioRiskPolicy(*limits), historical_returns=history)
        self.assertEqual((None, None, None), (unlimited.var_loss, unlimited.cvar_loss, unlimited.tail_probability))
        with self.assertRaisesRegex(ValueError, "portfolio_policy_field_invalid:tail_probability"):
            PortfolioRiskPolicy(*limits, tail_probability=Decimal("1"))

    def test_a_policy_refuses_infinite_nan_negative_and_float_limits(self) -> None:
        required = {name: Decimal("1") for name in ("maximum_gross_notional", "maximum_single_weight", "maximum_scenario_loss")}
        optional = ("maximum_net_notional", "maximum_var_loss", "maximum_cvar_loss", "maximum_beta_notional", "maximum_duration_notional", "maximum_drawdown_loss")
        for bad in (Decimal("Infinity"), Decimal("NaN"), Decimal("sNaN"), Decimal("-1"), 1.0):
            for name in (*required, *optional):
                with self.subTest(name=name, bad=str(bad)), self.assertRaisesRegex(PortfolioRiskPolicyError, f"^portfolio_policy_field_invalid:{name}$"):
                    PortfolioRiskPolicy(**{**required, "minimum_historical_observations": 1, name: bad})
            for name in ("maximum_group_notionals", "maximum_factor_notionals"):
                with self.subTest(name=name, bad=str(bad)), self.assertRaisesRegex(PortfolioRiskPolicyError, f"^portfolio_policy_field_invalid:{name}:sector:TECH$"):
                    PortfolioRiskPolicy(**required, **{name: {"sector:TECH": bad}})
        with self.assertRaisesRegex(PortfolioRiskPolicyError, "field_missing:maximum_gross_notional"):
            PortfolioRiskPolicy(**{**required, "maximum_gross_notional": None})

    def test_a_historical_limit_states_its_minimum_observations(self) -> None:
        for name in ("maximum_var_loss", "maximum_cvar_loss", "maximum_drawdown_loss"):
            with self.subTest(name=name), self.assertRaisesRegex(PortfolioRiskPolicyError, "field_missing:minimum_historical_observations"):
                PortfolioRiskPolicy(Decimal("1"), Decimal("1"), Decimal("1"), tail_probability=Decimal("0.05"), **{name: Decimal("1")})
        for count in (0, True):
            with self.subTest(count=count), self.assertRaisesRegex(PortfolioRiskPolicyError, "field_invalid:minimum_historical_observations"):
                PortfolioRiskPolicy(Decimal("1"), Decimal("1"), Decimal("1"), minimum_historical_observations=count)

    def test_minimum_historical_observations_blocks_short_history(self) -> None:
        policy = PortfolioRiskPolicy(Decimal("1000"), Decimal("1"), Decimal("1000"), maximum_var_loss=Decimal("1"), minimum_historical_observations=3, tail_probability=Decimal("0.05"))
        decision = evaluate_portfolio(self.exposures, Decimal("1000"), UNSHOCKED, policy, historical_returns=[Decimal("-0.01")])
        self.assertIn("insufficient_historical_return_observations", decision.reasons)

    def test_factor_beta_duration_cluster_and_drawdown_limits_are_explicit(self) -> None:
        exposures = [PortfolioExposure("US:NYSE:SPY", Decimal("600"), "EQUITY", "INDEX", correlation_cluster="risk", beta=Decimal("1"), duration=Decimal("0"), factors={"market": Decimal("1")}), PortfolioExposure("US:NASDAQ:QQQ", Decimal("300"), "EQUITY", "TECH", correlation_cluster="risk", beta=Decimal("1.2"), duration=Decimal("0"), factors={"market": Decimal("1.2")})]
        self.assertEqual(factor_exposures(exposures), {"market": Decimal("960")})
        self.assertEqual(weighted_exposure(exposures, "beta"), Decimal("960"))
        self.assertEqual(maximum_drawdown_loss([Decimal("0.1"), Decimal("-0.2"), Decimal("0.05")]), Decimal("0.2"))
        policy = PortfolioRiskPolicy(Decimal("2000"), Decimal("1"), Decimal("2000"), maximum_group_notionals={"correlation_cluster:risk": Decimal("800")}, maximum_factor_notionals={"market": Decimal("900")}, maximum_beta_notional=Decimal("900"), maximum_drawdown_loss=Decimal("0.1"), minimum_historical_observations=3)
        decision = evaluate_portfolio(exposures, Decimal("1000"), UNSHOCKED, policy, historical_returns=[Decimal("0.1"), Decimal("-0.2"), Decimal("0.05")])
        self.assertFalse(decision.approved)
        self.assertEqual(set(decision.reasons), {"group_exposure_limit:correlation_cluster:risk", "factor_exposure_limit:market", "beta_exposure_limit", "drawdown_limit"})

    def test_an_exposure_no_scenario_shocks_is_blocked_not_assumed_safe(self) -> None:
        exposures = [PortfolioExposure("ETHUSDT", Decimal("1000"), "CRYPTO", "")]
        equity_only = StressScenario("equity_only", {"EQUITY": Decimal("-0.5")})
        policy = PortfolioRiskPolicy(Decimal("9999"), Decimal("1"), Decimal("9999"))
        decision = evaluate_portfolio(exposures, Decimal("1000"), equity_only, policy)
        self.assertFalse(decision.approved)
        self.assertEqual(decision.reasons, ("stress_scenario_uncovered:equity_only:ETHUSDT",))
        self.assertEqual(decision.stress_results[0].contributions, {})
        with self.assertRaisesRegex(ValueError, "stress_scenario_incomplete_coverage"):
            stress(exposures, equity_only)
        for key in ("CRYPTO", "ETHUSDT"):
            self.assertTrue(evaluate_portfolio(exposures, Decimal("1000"), StressScenario("s", {key: Decimal("0")}), policy).approved)
        self.assertEqual(uncovered_exposures([PortfolioExposure("ETHUSDT", Decimal("0"), "CRYPTO", "")], equity_only), ())

    def test_one_covering_scenario_does_not_excuse_an_uncovering_one(self) -> None:
        exposures = [PortfolioExposure("ETHUSDT", Decimal("1000"), "CRYPTO", "")]
        policy = PortfolioRiskPolicy(Decimal("9999"), Decimal("1"), Decimal("9999"))
        decision = evaluate_portfolio(exposures, Decimal("1000"), (StressScenario("a", {"CRYPTO": Decimal("-0.1")}), StressScenario("b", {"EQUITY": Decimal("-0.1")})), policy)
        self.assertEqual(decision.reasons, ("stress_scenario_uncovered:b:ETHUSDT",))

    def test_exposures_sharing_an_instrument_add_up_in_the_stress_loss(self) -> None:
        exposures = [PortfolioExposure("ETHUSDT", Decimal("600"), "CRYPTO", ""), PortfolioExposure("ETHUSDT", Decimal("400"), "CRYPTO", "")]
        self.assertEqual(stress(exposures, StressScenario("s", {"CRYPTO": Decimal("-0.1")})).loss, Decimal("-100"))

    def test_a_configured_limit_blocks_exposures_it_cannot_measure(self) -> None:
        exposures = [PortfolioExposure("US:NYSE:SPY", Decimal("100"), "EQUITY", "")]
        policy = PortfolioRiskPolicy(Decimal("9999"), Decimal("1"), Decimal("9999"), maximum_group_notionals={"sector:TECH": Decimal("500")}, maximum_factor_notionals={"market": Decimal("500")}, maximum_beta_notional=Decimal("500"), maximum_duration_notional=Decimal("500"))
        decision = evaluate_portfolio(exposures, Decimal("1000"), UNSHOCKED, policy)
        self.assertEqual(set(decision.reasons), {"group_exposure_unclassified:sector:US:NYSE:SPY", "missing_factor_loading:market:US:NYSE:SPY", "missing_beta:US:NYSE:SPY", "missing_duration:US:NYSE:SPY"})
        known = [PortfolioExposure("US:NYSE:SPY", Decimal("100"), "EQUITY", "INDEX", beta=Decimal("1"), duration=Decimal("0"), factors={"market": Decimal("0")})]
        self.assertTrue(evaluate_portfolio(known, Decimal("1000"), UNSHOCKED, policy).approved)
        with self.assertRaisesRegex(ValueError, "missing_beta"):
            weighted_exposure(exposures, "beta")


if __name__ == "__main__":
    unittest.main()
