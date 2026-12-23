import hashlib
import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from tests.test_quant_validation import legacy_bootstrap_payload
from trade_platform.quant_validation import (
    ParameterResult,
    evaluate_bootstrap,
    evaluate_capacity,
    evaluate_latency_sensitivity,
    evaluate_monte_carlo_trade_sequence,
    evaluate_multiple_testing,
    evaluate_parameter_stability,
    evaluate_slippage_sensitivity,
    evaluate_stress,
)
from trade_platform.research import CostModel


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class QuantValidationPostgresTests(unittest.TestCase):
    def setUp(self) -> None:
        import psycopg
        from alembic import command
        from alembic.config import Config

        from trade_platform.persistence import PostgresDatabase
        from trade_platform.postgres_quant_validation import PostgresQuantValidationStore

        self.dsn = os.environ["POSTGRES_TEST_DSN"]
        config = Config("alembic.ini")
        config.set_main_option("sqlalchemy.url", self.dsn.replace("postgresql://", "postgresql+psycopg://", 1))
        command.upgrade(config, "head")
        now = datetime(2025, 1, 1, tzinfo=UTC)
        strategy_id, dataset_id = uuid4(), uuid4()
        self.strategy_version_id, self.dataset_version_id = uuid4(), uuid4()
        with psycopg.connect(self.dsn) as connection, connection.transaction(), connection.cursor() as cursor:
            cursor.execute("INSERT INTO datasets VALUES (%s,%s,'fixture','terms-v1',%s)", (dataset_id, f"quant-{dataset_id}", now))
            cursor.execute(
                "INSERT INTO dataset_versions VALUES (%s,%s,'v1',%s,NULL,NULL,%s)",
                (self.dataset_version_id, dataset_id, hashlib.sha256(str(self.dataset_version_id).encode()).hexdigest(), now),
            )
            cursor.execute("INSERT INTO strategy_definitions VALUES (%s,%s,'fixture',%s)", (strategy_id, f"quant-{strategy_id}", now))
            cursor.execute(
                "INSERT INTO strategy_versions VALUES (%s,%s,'v1','{}'::jsonb,'cost-v1','capacity-v1','{}'::jsonb,%s)",
                (self.strategy_version_id, strategy_id, now),
            )
        # Content hashes are unique in the shared table, so each run names its own versions.
        self.strategy, self.dataset = f"s-{strategy_id}", f"d-{dataset_id}"
        self.store = PostgresQuantValidationStore(
            PostgresDatabase(self.dsn), strategy_versions={self.strategy: self.strategy_version_id}, dataset_versions={self.dataset: self.dataset_version_id},
        )

    def test_bootstrap_reads_back_for_every_annualization(self) -> None:
        for periods in (252, 365):
            evidence = evaluate_bootstrap(
                strategy_version=self.strategy, dataset_version=self.dataset, period_returns=(Decimal("0.01"), Decimal("-0.02")), seed=1, resamples=3, periods_per_year=periods,
            )
            artifact_id = self.store.append(evidence)
            self.assertEqual(self.store.append(evidence), artifact_id)
            self.assertEqual(self.store.get(artifact_id)["periods_per_year"], periods)

    def test_every_calculated_evidence_type_is_storable(self) -> None:
        import psycopg

        ids = {"strategy_version": self.strategy, "dataset_version": self.dataset}
        zero, one = Decimal("0"), Decimal("1")
        closes, signals = (Decimal("100"), Decimal("101"), Decimal("102")), (one, one, one)
        times = tuple(datetime(2025, 1, 1, tzinfo=UTC) + timedelta(days=day) for day in range(3))
        costs = CostModel()
        grid = tuple(ParameterResult((("n", str(value)),), Decimal("0.1"), None) for value in (1, 2))
        evidence = {
            "capacity": evaluate_capacity(
                **ids, instrument_or_universe="X", closes=closes, signals=signals, base_costs=costs, capital_levels=(one,),
                average_daily_volume=Decimal("1000"), order_participation_limit=Decimal("0.1"), spread_assumption=zero,
                spread_deterioration_assumption=zero, impact_coefficient=zero, market_impact_model_version="m1", liquidity_assumptions="fixture", periods_per_year=365,
            ),
            "slippage": evaluate_slippage_sensitivity(**ids, cost_model_version="c1", closes=closes, signals=signals, costs=costs, minimum_economic_return=zero, periods_per_year=365),
            "latency": evaluate_latency_sensitivity(
                **ids, closes=closes, signals=signals, timestamps=times, costs=costs, data_frequency=timedelta(days=1),
                latency_levels=(timedelta(0),), maximum_return_degradation=one, periods_per_year=365,
            ),
            "bootstrap": evaluate_bootstrap(**ids, period_returns=(Decimal("0.01"),), seed=1, resamples=2, periods_per_year=365),
            "monte_carlo": evaluate_monte_carlo_trade_sequence(**ids, trade_returns=(Decimal("0.01"),), seed=1, simulations=2, ruin_threshold=Decimal("0.5")),
            "stress": evaluate_stress(**ids, closes=closes, signals=signals, costs=costs, scenarios=(("s", Decimal("-0.1"), one),), minimum_return=-one),
            "parameter_stability": evaluate_parameter_stability(**ids, results=grid, selected_parameters=grid[0].parameters, minimum_stability=Decimal("0.5")),
            "multiple_testing": evaluate_multiple_testing(
                **ids, p_values={"a": Decimal("0.01")}, observed_sharpe_per_period=one, observed_periods=10, holdout_passed=True, rejected_experiments=(), selected_experiments=("a",),
                parameter_combinations_tested=1, datasets_or_universes_tested=1, feature_combinations_tested=1, oos_results=(True,),
            ),
        }
        stored = {name: self.store.append(item) for name, item in evidence.items()}
        with psycopg.connect(self.dsn) as connection, connection.cursor() as cursor:
            for name, artifact_id in stored.items():
                cursor.execute("SELECT artifact_type FROM quant_validation_artifacts WHERE quant_artifact_id=%s", (artifact_id,))
                self.assertEqual(cursor.fetchone(), (name,))

    def test_a_record_stored_before_v2_still_verifies(self) -> None:
        import psycopg

        def insert(payload: dict) -> UUID:
            identity = payload["identity"]
            with psycopg.connect(self.dsn) as connection, connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO quant_validation_artifacts (quant_artifact_id, artifact_type, strategy_version_id, dataset_version_id, artifact_version, content_hash, passed, evaluated_at, payload) "
                    "VALUES (%s,'bootstrap',%s,%s,%s,%s,NULL,%s,%s::jsonb) ON CONFLICT DO NOTHING",
                    (identity["artifact_id"], self.strategy_version_id, self.dataset_version_id, identity["artifact_version"], identity["content_hash"], identity["evaluated_at"], json.dumps(payload)),
                )
            return UUID(identity["artifact_id"])

        legacy = legacy_bootstrap_payload()
        self.assertEqual(self.store.get(insert(legacy))["return_distribution"], legacy["return_distribution"])


if __name__ == "__main__":
    unittest.main()
