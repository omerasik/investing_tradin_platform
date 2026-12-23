import json
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import log, sqrt
from pathlib import Path
from statistics import NormalDist
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import NAMESPACE_URL, UUID, uuid5

from tests.test_strategy_validation import card
from trade_platform.cross_engine import CrossEngineReport
from trade_platform.quant_validation import (
    LatencySensitivityEvidence,
    MultipleTestingEvidence,
    ParameterResult,
    QuantValidationError,
    SQLiteValidationEvidenceStore,
    _wire,
    build_validation_package,
    evaluate_bootstrap,
    evaluate_capacity,
    evaluate_latency_sensitivity,
    evaluate_monte_carlo_trade_sequence,
    evaluate_multiple_testing,
    evaluate_parameter_stability,
    evaluate_slippage_sensitivity,
    evaluate_stress,
    record_external_evidence,
)
from trade_platform.research import CostModel, MovingAverageCrossStrategy
from trade_platform.research_validation import run_purged_walk_forward
from trade_platform.strategy_promotion import (
    PromotionPolicy,
    PromotionStatus,
    evaluate_promotion_package,
)
from trade_platform.strategy_validation import purged_walk_forward_splits


def legacy_bootstrap_payload() -> dict[str, object]:
    """A 252-period record exactly as ``bootstrap-v1`` stored it: no ``periods_per_year``, content hash pinned."""
    evidence = evaluate_bootstrap(strategy_version="legacy-s", dataset_version="legacy-d", period_returns=(Decimal("0.01"), Decimal("-0.02"), Decimal("0.03")), seed=7, resamples=3, periods_per_year=252)
    payload = _wire(evidence)
    del payload["periods_per_year"]
    payload["sharpe_distribution"] = ["-11.224972160321826", "28.062430400804562", "5.150370451673713"]  # not rounded before v3
    payload["identity"].update(artifact_id="4ca93637-5fcc-5a87-8112-e18624eb7168", artifact_version="bootstrap-v1", content_hash="a48afe7e0b2ac62f1677abd7b94f4c91a10d45193b2fa1b200bd8756543ee978")
    return payload


def insert_sqlite_payload(store: SQLiteValidationEvidenceStore, artifact_type: str, payload: dict) -> UUID:
    identity = payload["identity"]
    store._connection.execute("INSERT INTO validation_artifacts VALUES (?, ?, ?, ?, ?, ?, ?)", (identity["artifact_id"], identity["content_hash"], artifact_type, payload["strategy_version"], payload["dataset_version"], json.dumps(payload), identity["evaluated_at"]))
    return UUID(identity["artifact_id"])


class QuantValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.closes = tuple(Decimal(value) for value in range(100, 141))
        self.signals = tuple(Decimal("1") for _ in self.closes)
        self.costs = CostModel(Decimal(".001"), Decimal(".002"), Decimal(".001"))
        self.timestamps = tuple(datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=index) for index in range(len(self.closes)))

    def test_capacity_is_ohlcv_estimate_and_high_participation_fails(self) -> None:
        evidence = evaluate_capacity(strategy_version="trend-v1", dataset_version="daily-v1", instrument_or_universe="US:SPY",
            closes=self.closes, signals=self.signals, base_costs=self.costs, capital_levels=(Decimal("1000"), Decimal("100000000")),
            average_daily_volume=Decimal("1000"), order_participation_limit=Decimal(".1"), spread_assumption=Decimal(".001"),
            spread_deterioration_assumption=Decimal(".001"), impact_coefficient=Decimal(".01"), market_impact_model_version="sqrt-v1", liquidity_assumptions="daily ADV", periods_per_year=252)
        self.assertEqual(evidence.data_quality, "OHLCV_ESTIMATE")
        self.assertTrue(evidence.levels[0].passed)
        self.assertFalse(evidence.levels[-1].passed)
        self.assertLess(evidence.levels[-1].post_impact_return, evidence.levels[0].post_impact_return)

    def test_slippage_and_spread_monotonically_reduce_returns(self) -> None:
        evidence = evaluate_slippage_sensitivity(strategy_version="trend-v1", dataset_version="daily-v1", cost_model_version="cost-v1",
            closes=self.closes, signals=self.signals, costs=self.costs, minimum_economic_return=Decimal("0"), periods_per_year=252)
        by_name = {item.name: item for item in evidence.scenarios}
        self.assertLess(by_name["slippage_3x"].total_return, by_name["base"].total_return)
        self.assertLess(by_name["wider_spread"].total_return, by_name["base"].total_return)

    def test_latency_uses_bars_and_records_missed_or_changed_fills(self) -> None:
        signals = tuple(Decimal("1") if index in {1, len(self.closes) - 1} else Decimal("0") for index in range(len(self.closes)))
        evidence = evaluate_latency_sensitivity(strategy_version="trend-v1", dataset_version="daily-v1", closes=self.closes,
            signals=signals, timestamps=self.timestamps, costs=self.costs, data_frequency=timedelta(days=1),
            latency_levels=(timedelta(days=1), timedelta(days=2)), maximum_return_degradation=Decimal("1"), periods_per_year=252)
        self.assertEqual(evidence.scenarios[0].executable_timestamp, self.timestamps[2])
        self.assertGreater(evidence.scenarios[-1].missed_fills, 0)
        self.assertGreater(evidence.scenarios[0].changed_fills, 0)

    def _latency(self, **overrides: object) -> LatencySensitivityEvidence:
        inputs: dict[str, object] = {"signals": self.signals, "timestamps": self.timestamps, **overrides}
        return evaluate_latency_sensitivity(strategy_version="trend-v1", dataset_version="daily-v1", closes=self.closes, costs=self.costs,
            data_frequency=timedelta(days=1), latency_levels=(timedelta(days=1),), maximum_return_degradation=Decimal("1"), periods_per_year=252, **inputs)  # type: ignore[arg-type]

    def test_latency_evidence_is_reproducible_and_discloses_its_fill_assumptions(self) -> None:
        first, second = self._latency(), self._latency()
        self.assertEqual((first.identity.artifact_id, first.identity.content_hash), (second.identity.artifact_id, second.identity.content_hash))
        self.assertTrue(any("zero market impact" in item and "full participation" in item for item in first.limitations))

    def test_latency_accepts_signals_finer_than_the_order_scale(self) -> None:
        signals = tuple(Decimal(index % 3) / Decimal(3) for index in range(len(self.closes)))
        evidence = self._latency(signals=signals)
        self.assertGreater(evidence.scenarios[0].fill_percentage, Decimal("0"))

    def test_latency_rejects_any_length_mismatch(self) -> None:
        for overrides in ({"timestamps": self.timestamps[:-1]}, {"signals": self.signals[:-1]}):
            with self.assertRaisesRegex(QuantValidationError, "invalid_latency_inputs"):
                self._latency(**overrides)

    def test_slippage_requires_a_stated_economic_threshold(self) -> None:
        with self.assertRaises(TypeError):
            evaluate_slippage_sensitivity(strategy_version="t", dataset_version="d", cost_model_version="c", closes=self.closes, signals=self.signals, costs=self.costs, periods_per_year=252)  # type: ignore[call-arg]

    def test_bootstrap_and_monte_carlo_are_seeded_and_path_analysis_is_disclosed(self) -> None:
        returns = (Decimal(".1"), Decimal("-.08"), Decimal(".03"), Decimal("-.01"))
        first = evaluate_bootstrap(strategy_version="trend-v1", dataset_version="daily-v1", period_returns=returns, seed=7, resamples=30, periods_per_year=252)
        second = evaluate_bootstrap(strategy_version="trend-v1", dataset_version="daily-v1", period_returns=returns, seed=7, resamples=30, periods_per_year=252)
        self.assertEqual(first.return_distribution, second.return_distribution)
        monte = evaluate_monte_carlo_trade_sequence(ruin_threshold=Decimal(".5"), strategy_version="trend-v1", dataset_version="daily-v1", trade_returns=returns, seed=9, simulations=30)
        self.assertIn("not a forecast", monte.limitations[0])
        self.assertEqual(len(monte.maximum_drawdown_distribution), 30)

    def test_bootstrap_evidence_carries_its_annualization_and_reads_back(self) -> None:
        store = SQLiteValidationEvidenceStore()
        hashes = set()
        for periods in (252, 365):
            evidence = evaluate_bootstrap(strategy_version="s", dataset_version="d", period_returns=(Decimal(".01"), Decimal("-.02")), seed=1, resamples=3, periods_per_year=periods)
            stored = store.get(store.append(evidence))
            self.assertEqual((stored["periods_per_year"], stored["identity"]["artifact_version"]), (periods, "bootstrap-v3"))
            hashes.add(evidence.identity.content_hash)
        self.assertEqual(len(hashes), 2)
        store.close()

    def _threshold_evidence(self, name: str, threshold: str) -> object:
        inputs: dict[str, object] = {"strategy_version": "legacy-s", "dataset_version": "legacy-d"}
        value = Decimal(threshold)
        if name == "ruin_threshold":
            return evaluate_monte_carlo_trade_sequence(trade_returns=(Decimal("0.01"), Decimal("-0.02"), Decimal("0.03")), seed=7, simulations=3, ruin_threshold=value, **inputs)  # type: ignore[arg-type]
        if name == "minimum_return":
            return evaluate_stress(closes=(Decimal(100), Decimal(110)), signals=(Decimal(1), Decimal(1)), costs=CostModel(), scenarios=(("x", Decimal("-0.1"), Decimal(1)),), minimum_return=value, **inputs)  # type: ignore[arg-type]
        first, second = (("p", "1"),), (("p", "2"),)
        return evaluate_parameter_stability(results=tuple(ParameterResult(item, Decimal("0.1"), Decimal(1)) for item in (first, second)), selected_parameters=first, minimum_stability=value, **inputs)  # type: ignore[arg-type]

    def test_deciding_thresholds_are_in_the_evidence_and_older_records_verify(self) -> None:
        # Content hashes as the v1 evidence functions produced them for the same inputs and thresholds.
        for name, used, other, version, legacy_hash in (
            ("ruin_threshold", "0.5", "0.4", "-v2", "f89da8591f750105f49c6fe202edc7b5263aa408169a17330e5bab15f9210b29"),  # pragma: allowlist secret
            ("minimum_return", "-1", "-0.9", "-v2", "de897232a18d9276206da29ac924c3b4c0976f57f3f57ffcb06fe31c0893d47e"),  # pragma: allowlist secret
            ("minimum_stability", "0.6", "0.5", "-v3", "5f7aac7a80849a98c5b284d7596ed8abf1911bfa6fc4f39bf3d81e3562958be9"),  # pragma: allowlist secret
        ):
            store = SQLiteValidationEvidenceStore()
            evidence, relaxed = self._threshold_evidence(name, used), self._threshold_evidence(name, other)
            self.assertNotEqual(evidence.identity.content_hash, relaxed.identity.content_hash)  # type: ignore[attr-defined]
            stored = store.get(store.append(evidence))
            self.assertEqual(stored[name], str(Decimal(used)))
            self.assertTrue(stored["identity"]["artifact_version"].endswith(version))
            legacy = _wire(evidence)
            for added in (name, "neighbour_return_share", "plateau_return_share"):
                legacy.pop(added, None)
            legacy["identity"].update(artifact_id=str(uuid5(NAMESPACE_URL, name)), content_hash=legacy_hash)
            self.assertNotIn(name, store.get(insert_sqlite_payload(store, type(evidence).__name__, legacy)))
            tampered = dict(legacy, seed=99, identity=dict(legacy["identity"], artifact_id=str(uuid5(NAMESPACE_URL, name + "x")), content_hash="0" * 64))
            with self.assertRaisesRegex(QuantValidationError, "content_hash_mismatch"):
                store.get(insert_sqlite_payload(store, type(evidence).__name__, tampered))
            store.close()
        self.assertEqual(self._latency().maximum_return_degradation, Decimal("1"))

    def test_bootstrap_records_stored_before_v2_still_verify(self) -> None:
        store = SQLiteValidationEvidenceStore()
        payload = legacy_bootstrap_payload()
        artifact_id = insert_sqlite_payload(store, "BootstrapEvidence", payload)
        self.assertEqual(store.get(artifact_id)["return_distribution"], payload["return_distribution"])
        store.close()

    def test_fragile_parameter_peak_fails_stability(self) -> None:
        selected = (("lookback", "10"),)
        evidence = evaluate_parameter_stability(minimum_stability=Decimal(".6"), strategy_version="trend-v1", dataset_version="daily-v1", selected_parameters=selected,
            results=(ParameterResult((("lookback", "9"),), Decimal(".01"), Decimal(".1")), ParameterResult(selected, Decimal(".5"), Decimal("2")), ParameterResult((("lookback", "11"),), Decimal(".01"), Decimal(".1"))))
        self.assertTrue(evidence.narrow_performance_spike)
        self.assertFalse(evidence.passed)

    def test_multiple_testing_penalizes_many_trials_and_needs_holdout(self) -> None:
        weak = evaluate_multiple_testing(strategy_version="trend-v1", dataset_version="daily-v1", p_values={"trend-v1": Decimal(".01")}, observed_sharpe_per_period=Decimal("0.1"), observed_periods=253, holdout_passed=False,
            rejected_experiments=("x",), selected_experiments=("trend-v1",), parameter_combinations_tested=1000,
            datasets_or_universes_tested=2, feature_combinations_tested=1000, oos_results=(False, True))
        self.assertFalse(weak.passed)
        self.assertGreater(weak.backtest_overfitting_probability, Decimal("0"))

    def _multiple(self, sharpe: str, periods: int, trials: int = 1) -> MultipleTestingEvidence:
        return evaluate_multiple_testing(strategy_version="s", dataset_version="d", p_values={"s": Decimal(".001")}, observed_sharpe_per_period=Decimal(sharpe), observed_periods=periods,
            holdout_passed=True, rejected_experiments=(), selected_experiments=("s",), parameter_combinations_tested=trials, datasets_or_universes_tested=1, feature_combinations_tested=1, oos_results=(True,))

    def test_the_sharpe_score_is_measured_in_standard_errors(self) -> None:
        # 0.1 a period over 101 periods is one standard error, 0.2 over 401 is four.
        self.assertAlmostEqual(float(self._multiple("0.1", 101).probabilistic_sharpe), NormalDist().cdf(1), places=12)
        self.assertAlmostEqual(float(self._multiple("0.1", 101).deflated_sharpe_probability), NormalDist().cdf(1), places=12)
        # The best of 100 trials without an edge is expected about three standard errors up.
        self.assertAlmostEqual(float(self._multiple("0.2", 401, 100).deflated_sharpe_probability), NormalDist().cdf(4 - sqrt(2 * log(100))), places=12)
        self.assertFalse(self._multiple("0.1", 401, 100).passed)
        self.assertTrue(self._multiple("0.2", 401, 100).passed)
        with self.assertRaisesRegex(QuantValidationError, "invalid_multiple_testing_evidence_inputs"):
            self._multiple("0.1", 1)

    def test_float_statistics_enter_a_hash_with_twelve_decimals_only(self) -> None:
        evidence = evaluate_bootstrap(strategy_version="s", dataset_version="d", period_returns=(Decimal(".01"), Decimal("-.02"), Decimal(".03")), seed=7, resamples=20, periods_per_year=365)
        values = [value for value in evidence.sharpe_distribution if value is not None] + [self._multiple("0.1", 101, 7).deflated_sharpe_probability]
        self.assertTrue(values)
        self.assertEqual({value.as_tuple().exponent for value in values}, {-12})

    def test_promotion_thresholds_have_no_default(self) -> None:
        with self.assertRaises(TypeError):
            PromotionPolicy(minimum_held_out_periods=20)  # type: ignore[call-arg]

    def test_evidence_with_a_sharpe_ratio_states_its_periods_per_year(self) -> None:
        sessions, always_open = (evaluate_slippage_sensitivity(strategy_version="s", dataset_version="d", cost_model_version="c", closes=self.closes, signals=self.signals, costs=self.costs,
            minimum_economic_return=Decimal("0"), periods_per_year=periods) for periods in (252, 365))
        self.assertEqual((sessions.periods_per_year, always_open.periods_per_year, always_open.identity.artifact_version), (252, 365, "slippage-v2"))
        assert sessions.scenarios[0].sharpe is not None and always_open.scenarios[0].sharpe is not None
        self.assertAlmostEqual(float(always_open.scenarios[0].sharpe / sessions.scenarios[0].sharpe), sqrt(365 / 252), places=9)
        self.assertEqual(sessions.scenarios[0].total_return, always_open.scenarios[0].total_return)

    def test_persisted_complete_package_only_reaches_review_required(self) -> None:
        run_card = card()
        dataset = run_card.required_datasets[0]
        with TemporaryDirectory() as directory:
            store = SQLiteValidationEvidenceStore(Path(directory) / "validation.sqlite")
            external = {name: record_external_evidence(evidence_type=name, strategy_version=run_card.strategy_version, dataset_version=dataset, passed=True)
                        for name in ("data_quality", "oos_walk_forward", "golden_reconciliation", "execution_realism", "scorecard")}
            capacity = evaluate_capacity(strategy_version=run_card.strategy_version, dataset_version=dataset, instrument_or_universe="US:SPY", closes=self.closes, signals=self.signals, base_costs=self.costs,
                capital_levels=(Decimal("1000"),), average_daily_volume=Decimal("10000000"), order_participation_limit=Decimal(".5"), spread_assumption=Decimal("0"), spread_deterioration_assumption=Decimal("0"), impact_coefficient=Decimal("0"), market_impact_model_version="sqrt-v1", liquidity_assumptions="fixture", periods_per_year=252)
            slippage = evaluate_slippage_sensitivity(strategy_version=run_card.strategy_version, dataset_version=dataset, cost_model_version=run_card.cost_model_version, closes=self.closes, signals=self.signals, costs=self.costs, minimum_economic_return=Decimal("0"), periods_per_year=252)
            latency = evaluate_latency_sensitivity(strategy_version=run_card.strategy_version, dataset_version=dataset, closes=self.closes, signals=self.signals, timestamps=self.timestamps, costs=self.costs, data_frequency=timedelta(days=1), latency_levels=(timedelta(days=1),), maximum_return_degradation=Decimal("1"), periods_per_year=252)
            bootstrap = evaluate_bootstrap(strategy_version=run_card.strategy_version, dataset_version=dataset, period_returns=(Decimal(".01"), Decimal(".02")), seed=1, resamples=5, periods_per_year=252)
            monte = evaluate_monte_carlo_trade_sequence(ruin_threshold=Decimal(".5"), strategy_version=run_card.strategy_version, dataset_version=dataset, trade_returns=(Decimal(".01"), Decimal("-.005")), seed=1, simulations=5)
            stress = evaluate_stress(strategy_version=run_card.strategy_version, dataset_version=dataset, closes=self.closes, signals=self.signals, costs=self.costs, scenarios=(("sharp_equity_selloff", Decimal("-.1"), Decimal("1")),), minimum_return=Decimal("0"))
            stability = evaluate_parameter_stability(minimum_stability=Decimal(".6"), strategy_version=run_card.strategy_version, dataset_version=dataset, selected_parameters=(("lookback", "10"),), results=(ParameterResult((("lookback", "9"),), Decimal(".1"), Decimal("1")), ParameterResult((("lookback", "10"),), Decimal(".11"), Decimal("1")), ParameterResult((("lookback", "11"),), Decimal(".1"), Decimal("1"))))
            multiple = evaluate_multiple_testing(strategy_version=run_card.strategy_version, dataset_version=dataset, p_values={run_card.strategy_version: Decimal(".001")}, observed_sharpe_per_period=Decimal("0.3"), observed_periods=253, holdout_passed=True, rejected_experiments=(), selected_experiments=(run_card.strategy_version,), parameter_combinations_tested=1, datasets_or_universes_tested=1, feature_combinations_tested=1, oos_results=(True, True, True))
            evidence = {name: store.append(item) for name, item in external.items()}
            for name, item in (("capacity", capacity), ("slippage", slippage), ("latency", latency), ("bootstrap", bootstrap), ("monte_carlo", monte), ("stress", stress), ("parameter_stability", stability), ("multiple_testing", multiple)):
                evidence[name] = store.append(item)
            evidence_hashes = {
                name: str(store.get(artifact_id)["identity"]["content_hash"])
                for name, artifact_id in evidence.items()
            }
            strategy_version_id = uuid5(NAMESPACE_URL, f"strategy-version:{run_card.strategy_version}")
            dataset_id = uuid5(NAMESPACE_URL, f"dataset:{dataset}")
            dataset_version_id = uuid5(NAMESPACE_URL, f"dataset-version:{dataset}")
            package = build_validation_package(strategy_id=run_card.strategy_id, strategy_version_id=strategy_version_id,
                strategy_version=run_card.strategy_version, dataset_id=dataset_id, dataset_version_id=dataset_version_id,
                dataset_version=dataset, feature_versions=run_card.feature_versions, cost_model_version=run_card.cost_model_version,
                evidence_ids=evidence, evidence_hashes=evidence_hashes)
            package_id = store.append(package)
            self.assertEqual(store.append(package), package_id)
            splits = purged_walk_forward_splits(len(self.closes), train_size=10, validation_size=5, test_size=5, step=5, purge=1, embargo=1)
            held_out = tuple(run_purged_walk_forward(list(self.closes), MovingAverageCrossStrategy("ma", 2, 4).signals, splits, CostModel()))
            decision = evaluate_promotion_package(run_card=run_card, package_id=package_id, evidence_store=store, walk_forward_results=held_out, cross_engine_report=CrossEngineReport(True, (), Decimal("1"), Decimal("1")), probabilistic_sharpe=Decimal(".99"), policy=PromotionPolicy(20, Decimal("0"), Decimal("0.95"), timedelta(days=90)))
            self.assertEqual(decision.status, PromotionStatus.REVIEW_REQUIRED)
            # Evidence that is too old, or dated after the decision, is not recent.
            for shift in (timedelta(days=91), timedelta(days=-1)):
                with patch("trade_platform.strategy_promotion.utc_now", return_value=datetime.now(timezone.utc) + shift):
                    aged = evaluate_promotion_package(run_card=run_card, package_id=package_id, evidence_store=store, walk_forward_results=held_out, cross_engine_report=CrossEngineReport(True, (), Decimal("1"), Decimal("1")), probabilistic_sharpe=Decimal(".99"), policy=PromotionPolicy(20, Decimal("0"), Decimal("0.95"), timedelta(days=90)))
                self.assertEqual(aged.status, PromotionStatus.BLOCKED)
                self.assertIn("capacity_evidence_stale", aged.reasons)
            # Versions and failed persisted evidence are checked after lookup,
            # rather than trusting an ID supplied to the gate.
            for label, replacement, expected_reason in (
                ("wrong_strategy", record_external_evidence(evidence_type="golden_reconciliation", strategy_version="other-v1", dataset_version=dataset, passed=True), "golden_reconciliation_strategy_mismatch"),
                ("wrong_dataset", record_external_evidence(evidence_type="golden_reconciliation", strategy_version=run_card.strategy_version, dataset_version="other-data-v1", passed=True), "golden_reconciliation_dataset_mismatch"),
                ("failed_golden", record_external_evidence(evidence_type="golden_reconciliation", strategy_version=run_card.strategy_version, dataset_version=dataset, passed=False), "golden_reconciliation_failed"),
                ("weak_stress", record_external_evidence(evidence_type="stress", strategy_version=run_card.strategy_version, dataset_version=dataset, passed=False), "stress_evidence_weak"),
            ):
                changed = dict(evidence); changed["golden_reconciliation" if "golden" in label or label.startswith("wrong") else "stress"] = store.append(replacement)
                changed_hashes = {
                    name: str(store.get(artifact_id)["identity"]["content_hash"])
                    for name, artifact_id in changed.items()
                }
                changed_package = build_validation_package(strategy_id=run_card.strategy_id, strategy_version_id=strategy_version_id,
                    strategy_version=run_card.strategy_version, dataset_id=dataset_id, dataset_version_id=dataset_version_id,
                    dataset_version=dataset, feature_versions=run_card.feature_versions, cost_model_version=run_card.cost_model_version,
                    evidence_ids=changed, evidence_hashes=changed_hashes, limitations=(label,))
                blocked = evaluate_promotion_package(run_card=run_card, package_id=store.append(changed_package), evidence_store=store, walk_forward_results=held_out, cross_engine_report=CrossEngineReport(True, (), Decimal("1"), Decimal("1")), probabilistic_sharpe=Decimal(".99"), policy=PromotionPolicy(20, Decimal("0"), Decimal("0.95"), timedelta(days=90)))
                self.assertEqual(blocked.status, PromotionStatus.BLOCKED)
                self.assertIn(expected_reason, blocked.reasons)
            self.assertFalse(hasattr(store, "submit"))
            store.close()

    def test_missing_or_wrong_persisted_evidence_blocks_promotion(self) -> None:
        # A package cannot be made without all named artefacts, which prevents
        # manually invented IDs from entering the promotion gate.
        with self.assertRaisesRegex(QuantValidationError, "complete_evidence"):
            build_validation_package(strategy_id=card().strategy_id, strategy_version_id=uuid5(NAMESPACE_URL, "strategy-version:trend-v1"),
                strategy_version="trend-v1", dataset_id=uuid5(NAMESPACE_URL, "dataset:daily"),
                dataset_version_id=uuid5(NAMESPACE_URL, "dataset-version:daily-v1"), dataset_version="daily-v1",
                feature_versions=("f-v1",), cost_model_version="cost-v1", evidence_ids={}, evidence_hashes={})


if __name__ == "__main__":
    unittest.main()
