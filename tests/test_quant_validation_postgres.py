import hashlib
import json
import os
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from tests.test_quant_validation import legacy_bootstrap_payload
from trade_platform.quant_validation import QuantValidationError, evaluate_bootstrap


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

    def test_a_record_stored_before_v2_still_verifies_and_a_tampered_one_does_not(self) -> None:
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
        tampered = json.loads(json.dumps(legacy))
        tampered["seed"] = 8
        tampered["identity"].update(artifact_id=str(uuid4()), content_hash=hashlib.sha256(uuid4().bytes).hexdigest())
        with self.assertRaisesRegex(QuantValidationError, "content_hash_mismatch"):
            self.store.get(insert(tampered))


if __name__ == "__main__":
    unittest.main()
