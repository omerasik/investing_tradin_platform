"""Real PostgreSQL: migration, persistence, immutability, idempotence, read-back and the read-only API."""
from __future__ import annotations

import hashlib
import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from urllib.parse import urlparse, urlunparse
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import psycopg
from fastapi.testclient import TestClient

from tests.test_trend_research_v2 import (
    dataset,
    feature_definition,
    health,
    materializations,
    request,
)
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.backtest_trade_ledger_v1 import (
    CALCULATION_VERSION_V1,
    AggregateExpectationV1,
    PostgresTradeLedgerStoreV1,
    TradeLedgerError,
    build_ledger_from_trend_run_v1,
)
from trade_platform.config import PlatformConfig
from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.experiment_benchmark_association_v1 import (
    BenchmarkAssociationError,
    BenchmarkAssociationV1,
    PostgresBenchmarkAssociationStoreV1,
)
from trade_platform.operator_dashboard import PostgresOperatorDashboardQueries
from trade_platform.persistence import PersistenceError
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

TOKEN = "ledger-test-token"
BENCH_INSTRUMENT = "synthetic:BENCH"
# One close per fixture bar: a deterministic, non-monotonic synthetic series (exact two-decimal values).
BENCH_CLOSES = tuple(str(D(5000 + 37 * ((index * 7) % 23) + 11 * index) / 100) for index in range(200))


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class TradeLedgerPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from alembic import command
        from alembic.config import Config

        from trade_platform.data_health import PostgresDataHealthStore
        from trade_platform.feature_authority import FeatureFamily, PostgresFeatureAuthority
        from trade_platform.persistence import PostgresDatabase
        from trade_platform.trend_research_v2 import (
            PostgresTrendResearchV2Store,
            TrendResearchOrchestratorV2,
        )

        # A distinct database: the Trend V2 fixture registers fixed identities that other suites also register.
        source_dsn = os.environ["POSTGRES_TEST_DSN"]
        if urlparse(source_dsn).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise unittest.SkipTest("the trade-ledger suite needs a local or CI disposable PostgreSQL DSN")
        cls.source_dsn = source_dsn
        cls.database_name = f"trade_ledger_v1_{os.getpid()}"
        dsn = urlunparse(urlparse(source_dsn)._replace(path=f"/{cls.database_name}"))
        with psycopg.connect(source_dsn, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{cls.database_name}" WITH (FORCE)')
            cursor.execute(f'CREATE DATABASE "{cls.database_name}"')
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        config.set_main_option("sqlalchemy.url", dsn.replace("postgresql://", "postgresql+psycopg://", 1))
        os.environ["POSTGRES_TEST_DSN"] = dsn
        try:
            command.upgrade(config, "head")
        finally:
            os.environ["POSTGRES_TEST_DSN"] = source_dsn
        cls.database = PostgresDatabase(dsn)
        data = dataset()
        feature = feature_definition("multi_horizon_momentum", FeatureFamily.MOMENTUM)
        dataset_hash = hashlib.sha256(data.version.encode()).hexdigest()
        source_id = uuid5(NAMESPACE_URL, "cycle202:historical-source")
        with cls.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO datasets VALUES (%s,%s,'synthetic-fixture','terms-test-only',%s) "
                           "ON CONFLICT (dataset_id) DO NOTHING",
                           (data.dataset_id, "cycle202-trend-engineering-fixture", data.bars[0].occurred_at))
            cursor.execute("INSERT INTO dataset_versions VALUES (%s,%s,%s,%s,NULL,NULL,%s) "
                           "ON CONFLICT (dataset_version_id) DO NOTHING",
                           (data.dataset_version_id, data.dataset_id, data.version, dataset_hash, data.bars[0].occurred_at))
            cursor.execute("INSERT INTO historical_data_sources VALUES "
                           "(%s,'synthetic-fixture','cycle202-trend','FIXTURE','terms-test-only','test-only:cycle202',%s,"
                           "'US_EQUITIES_ETFS',%s) ON CONFLICT (source_id) DO NOTHING",
                           (source_id, data.bars[0].occurred_at, data.bars[0].occurred_at))
            cursor.execute("INSERT INTO historical_dataset_versions VALUES "
                           "(%s,%s,%s,'synthetic-normalization-v1',%s,%s,NULL,%s,'SEALED') "
                           "ON CONFLICT (dataset_version_id) DO NOTHING",
                           (data.dataset_version_id, source_id, data.version, dataset_hash, data.bars[0].occurred_at,
                            data.bars[0].occurred_at))
        authority = PostgresFeatureAuthority(cls.database)
        authority.register(feature)
        for item in materializations(feature, data):
            authority.materialize(item)
        PostgresDataHealthStore(cls.database).persist(health(data))
        cls.trend_request = request(feature, data)
        outcome = TrendResearchOrchestratorV2(authority).launch(cls.trend_request)
        assert outcome.run is not None
        cls.trend_run = outcome.run
        PostgresTrendResearchV2Store(cls.database).persist_complete(cls.trend_run)
        cls.store = PostgresTradeLedgerStoreV1(cls.database)
        cls.ledger = build_ledger_from_trend_run_v1(
            cls.trend_run, costs=cls.trend_request.costs, cost_model_version=cls.trend_request.cost_model_version,
            evidence_tier=EvidenceTierV1.T0_SYNTHETIC)
        cls.queries = PostgresOperatorDashboardQueries(cls.database)
        cls.client = TestClient(build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(TOKEN),
                                          InMemoryRateLimiter(max_requests=1000), operator_dashboard_queries=cls.queries))
        cls.headers = {"Authorization": f"Bearer {TOKEN}"}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.database.close()
        with psycopg.connect(cls.source_dsn, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{cls.database_name}" WITH (FORCE)')

    def test_materialisation_is_idempotent_and_reads_back_to_the_same_hash(self) -> None:
        first = self.store.persist(self.ledger)
        second = self.store.persist(self.ledger)
        self.assertEqual((first, second), (self.ledger.ledger_id, self.ledger.ledger_id))
        stored = self.store.get_for_experiment(self.trend_run.run_id)
        assert stored is not None
        self.assertEqual(stored.content_hash, self.ledger.content_hash)
        self.assertEqual([t.payload() for t in stored.trades], [t.payload() for t in self.ledger.trades])
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM backtest_trade_ledgers WHERE experiment_id=%s", (self.trend_run.run_id,))
            self.assertEqual(int(cursor.fetchone()[0]), 1)
            cursor.execute("SELECT COUNT(*) FROM backtest_trades WHERE ledger_id=%s", (self.ledger.ledger_id,))
            self.assertEqual(int(cursor.fetchone()[0]), len(self.ledger.trades))

    def test_the_persisted_experiment_aggregate_reconciles_with_the_stored_ledger(self) -> None:
        self.store.persist(self.ledger)
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT report->'vector_result' FROM research_experiments WHERE experiment_id=%s", (self.trend_run.run_id,))
            wire = cursor.fetchone()[0]
        aggregate = AggregateExpectationV1.from_wire(wire)
        self.assertEqual(aggregate.total_return, self.ledger.reconciliation.total_return)
        self.assertEqual(aggregate.turnover, self.ledger.reconciliation.turnover)
        rebuilt = build_ledger_from_trend_run_v1(
            self.trend_run, costs=self.trend_request.costs, cost_model_version=self.trend_request.cost_model_version,
            evidence_tier=EvidenceTierV1.T0_SYNTHETIC)
        self.assertEqual(rebuilt.content_hash, self.ledger.content_hash)
        from trade_platform.backtest_trade_ledger_v1 import build_trade_ledger_v1
        from_report = build_trade_ledger_v1(
            experiment_id=self.trend_run.run_id, strategy_version_id=self.trend_run.definition.strategy_version_id,
            dataset_version_id=self.trend_run.dataset.dataset_version_id, strategy_version=self.trend_run.definition.strategy_version,
            dataset_version=self.trend_run.dataset.version, instrument_id=self.trend_run.dataset.instrument_id,
            cost_model_version=self.trend_request.cost_model_version, costs=self.trend_request.costs,
            bar_times=[b.occurred_at for b in self.trend_run.dataset.bars], closes=[b.close for b in self.trend_run.dataset.bars],
            exposures=self.trend_run.signal_series.require_available(), evidence_tier=EvidenceTierV1.T0_SYNTHETIC,
            aggregate=aggregate)
        self.assertEqual(from_report.content_hash, self.ledger.content_hash)

    def test_ledgers_and_trades_are_immutable(self) -> None:
        self.store.persist(self.ledger)
        for statement in ("UPDATE backtest_trade_ledgers SET trade_count=trade_count+1 WHERE ledger_id=%s",
                          "DELETE FROM backtest_trade_ledgers WHERE ledger_id=%s",
                          "UPDATE backtest_trades SET net_return=0 WHERE ledger_id=%s",
                          "DELETE FROM backtest_trades WHERE ledger_id=%s"):
            with self.subTest(statement=statement), self.assertRaises(PersistenceError), \
                    self.database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(statement, (self.ledger.ledger_id,))

    def test_database_checks_reject_a_ledger_that_would_not_reconcile_or_an_unadmitted_tier(self) -> None:
        from trade_platform.persistence import PersistenceError
        with self.assertRaises(PersistenceError), self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO backtest_trade_ledgers (ledger_id,experiment_id,strategy_version_id,dataset_version_id,"
                "strategy_version,dataset_version,instrument_id,cost_model_version,cost_fixed_per_turnover,"
                "cost_percentage_per_turnover,cost_spread_fraction_per_turnover,evidence_tier,claim_ceiling,schema_version,"
                "calculation_version,execution_model_version,exposure_unit,first_bar_at,last_bar_at,bar_count,trade_count,"
                "reconciliation,content_hash) SELECT %s,experiment_id,strategy_version_id,dataset_version_id,'a','b','c','d',"
                "0,0,0,'T3_PUBLICATION_TIME','x','backtest-trade-ledger-v1','x','x','FRACTION_OF_EQUITY',now(),now()+interval '1 day',"
                "2,0,'{\"reconciled\":\"true\"}'::jsonb,%s FROM research_experiments WHERE experiment_id=%s",
                (uuid4(), "a" * 64, self.trend_run.run_id))

    def test_persisting_a_ledger_for_another_identity_or_a_missing_experiment_is_refused(self) -> None:
        import dataclasses
        wrong = dataclasses.replace(self.ledger, dataset_version_id=uuid4())
        with self.assertRaisesRegex(TradeLedgerError, "ledger_identity_differs_from_experiment"):
            self.store.persist(wrong)
        wrong_text = dataclasses.replace(self.ledger, dataset_version="another-dataset-version")
        with self.assertRaisesRegex(TradeLedgerError, "ledger_identity_differs_from_experiment"):
            self.store.persist(wrong_text)
        wrong_strategy = dataclasses.replace(self.ledger, strategy_version="another-strategy-version")
        with self.assertRaisesRegex(TradeLedgerError, "ledger_identity_differs_from_experiment"):
            self.store.persist(wrong_strategy)
        missing = dataclasses.replace(self.ledger, experiment_id=uuid4())
        with self.assertRaisesRegex(TradeLedgerError, "experiment_not_found"):
            self.store.persist(missing)

    def test_a_tier_that_contradicts_the_dataset_provenance_is_refused(self) -> None:
        import dataclasses
        relabelled = dataclasses.replace(self.ledger, evidence_tier=EvidenceTierV1.T1_RETROSPECTIVE)
        with self.assertRaisesRegex(TradeLedgerError, "evidence_tier_differs_from_dataset_provenance"):
            self.store.persist(relabelled)

    def test_api_returns_the_paged_ledger_and_never_stop_target_or_r_multiple(self) -> None:
        self.store.persist(self.ledger)
        path = f"/operator-dashboard/experiments/{self.trend_run.run_id}/trade-ledger"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.headers).status_code, 405)
        response = self.client.get(path, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["state"], "AVAILABLE")
        self.assertEqual(body["ledger_id"], str(self.ledger.ledger_id))
        self.assertEqual(body["content_hash"], self.ledger.content_hash)
        self.assertEqual(body["evidence_tier"], "T0_SYNTHETIC")
        self.assertEqual(body["evidence_classification"], "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")
        self.assertEqual(body["calculation_version"], CALCULATION_VERSION_V1)
        self.assertEqual(body["not_recorded"]["stop_loss"], "NOT_RECORDED")
        self.assertEqual(body["trade_count"], len(self.ledger.trades))
        self.assertEqual(body["reconciliation"]["reconciled"], True)
        self.assertEqual(body["trades"][0], {**self.ledger.trades[0].payload()})
        for forbidden in ("stop_loss", "take_profit", "r_multiple"):
            self.assertNotIn(forbidden, body["trades"][0])
        if len(self.ledger.trades) > 1:
            paged = self.client.get(path + "?limit=1&offset=1", headers=self.headers).json()
            self.assertEqual([t["trade_index"] for t in paged["trades"]], [1])
            self.assertEqual(paged["page"]["returned"], 1)
        self.assertEqual(self.client.get(path + "?limit=0", headers=self.headers).status_code, 422)

    def test_an_experiment_without_a_ledger_is_not_recorded_and_an_unknown_one_is_404(self) -> None:
        experiment = uuid4()
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO research_experiments (experiment_id,strategy_version_id,dataset_version_id,parameters,report,"
                "content_hash,created_at) SELECT %s,strategy_version_id,dataset_version_id,'{}'::jsonb,"
                "'{\"total_return\":\"0.01\"}'::jsonb,%s,created_at FROM research_experiments WHERE experiment_id=%s",
                (experiment, hashlib.sha256(str(experiment).encode()).hexdigest(), self.trend_run.run_id))
        body = self.client.get(f"/operator-dashboard/experiments/{experiment}/trade-ledger", headers=self.headers).json()
        self.assertEqual((body["state"], body["trades"], body["trade_count"]), ("NOT_RECORDED", [], 0))
        self.assertEqual(body["reason"], "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT")
        self.assertIsNone(body["ledger_id"])
        self.assertEqual(self.client.get(f"/operator-dashboard/experiments/{uuid4()}/trade-ledger",
                                         headers=self.headers).status_code, 404)

    def test_equity_drawdown_is_derived_from_the_persisted_vector_result_and_reconciles(self) -> None:
        self.store.persist(self.ledger)
        path = f"/operator-dashboard/experiments/{self.trend_run.run_id}/equity-drawdown"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.headers).status_code, 405)
        response = self.client.get(path, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["state"], "AVAILABLE", body.get("reason"))
        engine = self.trend_run.vector_result
        self.assertEqual(body["bar_count"], len(engine.equity_curve))
        self.assertEqual(body["page"]["returned"], len(engine.equity_curve))
        self.assertEqual([D(p["strategy_equity"]) for p in body["series"]], [D(str(x)) for x in engine.equity_curve])
        self.assertEqual(D(body["summary"]["max_drawdown"]), engine.max_drawdown)
        self.assertEqual(body["reconciliation"]["reconciled"], True)
        self.assertEqual(body["reconciliation"]["ledger_content_hash"], self.ledger.content_hash)
        self.assertEqual((body["evidence_tier"], body["valuation_frequency"]), ("T0_SYNTHETIC", "BAR_CLOSE"))
        self.assertEqual(body["intraperiod_risk"]["state"], "UNAVAILABLE")
        self.assertEqual(body["realized_balance_basis"], "CLOSED_TRADES_ONLY_NOT_MARK_TO_MARKET")
        self.assertEqual(body["evidence_classification"], "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")
        paged = self.client.get(path + "?limit=5&offset=2", headers=self.headers).json()
        self.assertEqual([p["bar_index"] for p in paged["series"]], [2, 3, 4, 5, 6])
        self.assertTrue(paged["page"]["has_more"])
        self.assertEqual(paged["content_hash"], body["content_hash"])
        self.assertEqual(self.client.get(path + "?limit=0", headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get(f"/operator-dashboard/experiments/{uuid4()}/equity-drawdown",
                                         headers=self.headers).status_code, 404)

    def test_equity_drawdown_is_unavailable_without_a_ledger_or_with_an_incomplete_vector_result(self) -> None:
        experiment = uuid4()
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO research_experiments (experiment_id,strategy_version_id,dataset_version_id,parameters,report,"
                "content_hash,created_at) SELECT %s,strategy_version_id,dataset_version_id,'{}'::jsonb,"
                "'{\"total_return\":\"0.01\"}'::jsonb,%s,created_at FROM research_experiments WHERE experiment_id=%s",
                (experiment, hashlib.sha256(str(experiment).encode()).hexdigest(), self.trend_run.run_id))
        body = self.client.get(f"/operator-dashboard/experiments/{experiment}/equity-drawdown", headers=self.headers).json()
        self.assertEqual((body["state"], body["series"]), ("UNAVAILABLE", []))
        self.assertEqual(body["reason"], "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT")
        self.assertIsNone(body["evidence_id"])

    def _clear_members(self) -> None:
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("ALTER TABLE historical_dataset_members DISABLE TRIGGER ALL")
            cursor.execute("DELETE FROM historical_dataset_members WHERE dataset_version_id=%s",
                           (dataset().dataset_version_id,))
            cursor.execute("ALTER TABLE historical_dataset_members ENABLE TRIGGER ALL")

    def _seal_members(self, *, drop_last: bool = False) -> None:
        """Sealed OHLCV members of the fixture dataset; the instrument master is not under test, so FKs are deferred."""
        data = dataset()
        source_id = uuid5(NAMESPACE_URL, "cycle202:historical-source")
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
            for bar in data.bars[:-1] if drop_last else data.bars:
                raw, normalized = uuid4(), uuid4()
                cursor.execute(
                    "INSERT INTO historical_raw_observations VALUES (%s,%s,'OHLCV',%s,'SPY','TEST',%s,%s,%s,'RAW',0,"
                    "'test-only:perf','{}'::jsonb,%s)",
                    (raw, source_id, str(raw), bar.occurred_at, bar.occurred_at, bar.occurred_at,
                     hashlib.sha256(str(raw).encode()).hexdigest()))
                cursor.execute(
                    "INSERT INTO historical_normalized_observations VALUES (%s,%s,'fixture:SPY','synthetic-normalization-v1',"
                    "'{}'::jsonb,'VALIDATED','[]'::jsonb,%s)", (normalized, raw, bar.occurred_at))
                cursor.execute("INSERT INTO historical_dataset_members (dataset_version_id,normalized_observation_id) "
                               "VALUES (%s,%s)", (data.dataset_version_id, normalized))

    def _performance(self, query: str = "?window_length=5&periods_per_year=365&risk_free_per_period=0.0001"):
        return self.client.get(f"/operator-dashboard/experiments/{self.trend_run.run_id}/performance{query}",
                               headers=self.headers)

    def test_performance_without_recoverable_bar_times_keeps_index_based_drawdown_and_marks_calendar_unavailable(self) -> None:
        self.store.persist(self.ledger)
        self._clear_members()
        path = f"/operator-dashboard/experiments/{self.trend_run.run_id}/performance"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.headers).status_code, 405)
        response = self._performance()
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["state"], "AVAILABLE", body.get("reason"))
        self.assertEqual(body["sections"], {"drawdown": "AVAILABLE", "rolling": "UNAVAILABLE", "calendar": "UNAVAILABLE"})
        self.assertEqual(body["time_mapping"]["reason"], "NO_SEALED_DATASET_BAR_TIMES_FOR_THIS_EXPERIMENT")
        self.assertEqual(body["drawdown"]["dates"], "BAR_INDEX_ONLY")
        self.assertEqual(D(body["drawdown"]["summary"]["max_drawdown"]).quantize(D("1E-8")),
                         self.trend_run.vector_result.max_drawdown.quantize(D("1E-8")))
        self.assertEqual(body["evidence"]["ledger_content_hash"], self.ledger.content_hash)
        self.assertEqual(body["benchmark"]["state"], "UNAVAILABLE")
        self.assertEqual(body["evidence_classification"], "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")

    def test_performance_with_sealed_members_recovers_dates_exactly_and_reconciles(self) -> None:
        self.store.persist(self.ledger)
        self._clear_members()
        self._seal_members()
        body = self._performance().json()
        self.assertEqual(body["time_mapping"]["state"], "VERIFIED", body["time_mapping"])
        self.assertEqual(body["time_mapping"]["valuation_frequency"], "DAILY")
        self.assertEqual(body["sections"], {"drawdown": "AVAILABLE", "rolling": "AVAILABLE", "calendar": "AVAILABLE"})
        equity = self.client.get(f"/operator-dashboard/experiments/{self.trend_run.run_id}/equity-drawdown",
                                 headers=self.headers).json()
        self.assertLessEqual(abs(D(body["drawdown"]["summary"]["max_drawdown"]) - D(equity["summary"]["max_drawdown"])),
                             D("1E-8"))
        self.assertEqual(body["calendar"]["heatmap"][0]["year"], int(body["time_mapping"]["first_bar_time"][:4]))
        self.assertEqual(body["drawdown"]["dates"], "RECOVERED_UTC_DATES")
        # the same request twice is byte-identical evidence
        self.assertEqual(self._performance().json()["content_hash"], body["content_hash"])

    def test_performance_refuses_sealed_members_of_a_dataset_whose_hash_differs_from_the_experiment_dataset(self) -> None:
        self.store.persist(self.ledger)
        self._clear_members()
        self._seal_members()
        dataset_id = dataset().dataset_version_id

        def set_sealed_hash(value: str) -> None:
            with self.database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("ALTER TABLE historical_dataset_versions DISABLE TRIGGER ALL")
                cursor.execute("UPDATE historical_dataset_versions SET content_hash=%s WHERE dataset_version_id=%s",
                               (value, dataset_id))
                cursor.execute("ALTER TABLE historical_dataset_versions ENABLE TRIGGER ALL")
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT content_hash FROM dataset_versions WHERE dataset_version_id=%s", (dataset_id,))
            genuine = str(cursor.fetchone()[0])
        try:
            self.assertEqual(self._performance().json()["time_mapping"]["state"], "VERIFIED")
            set_sealed_hash(hashlib.sha256(b"a different sealed dataset").hexdigest())
            body = self._performance().json()
            self.assertEqual(body["time_mapping"]["state"], "UNAVAILABLE")
            self.assertEqual(body["time_mapping"]["reason"], "SEALED_DATASET_CONTENT_HASH_DIFFERS_FROM_THE_EXPERIMENT_DATASET")
            self.assertEqual(body["sections"]["calendar"], "UNAVAILABLE")
            self.assertEqual(body["drawdown"]["dates"], "BAR_INDEX_ONLY")
        finally:
            set_sealed_hash(genuine)
            self._clear_members()

    def test_performance_refuses_ambiguous_or_incomplete_sealed_members(self) -> None:
        self.store.persist(self.ledger)
        self._clear_members()
        self._seal_members(drop_last=True)
        body = self._performance().json()
        self.assertEqual(body["time_mapping"]["reason"], "SEALED_DATASET_BAR_COUNT_DIFFERS_FROM_LEDGER")
        self.assertEqual(body["sections"]["calendar"], "UNAVAILABLE")
        self.assertEqual(body["sections"]["drawdown"], "AVAILABLE")

    def test_performance_validates_assumptions_and_reports_missing_evidence_without_a_generic_error(self) -> None:
        self.store.persist(self.ledger)
        for query in ("?window_length=1", "?periods_per_year=7", "?risk_free_per_period=1", "?risk_free_per_period=abc",
                      "?risk_free_per_period=0.1234567890123456789"):
            self.assertEqual(self._performance(query).status_code, 422, query)
        self._clear_members()
        bare = self._performance("").json()
        self.assertTrue(bare["rolling"]["reason"].startswith("TIME_MAPPING_UNAVAILABLE:"), bare["rolling"])
        self._seal_members()
        bare = self._performance("").json()
        self.assertEqual(bare["rolling"]["reason"],
                         "ASSUMPTIONS_NOT_SUPPLIED:window_length,periods_per_year,risk_free_per_period")
        self.assertEqual(self.client.get(f"/operator-dashboard/experiments/{uuid4()}/performance", headers=self.headers).status_code, 404)
        experiment = uuid4()
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO research_experiments (experiment_id,strategy_version_id,dataset_version_id,parameters,report,"
                "content_hash,created_at) SELECT %s,strategy_version_id,dataset_version_id,'{}'::jsonb,"
                "'{\"total_return\":\"0.01\"}'::jsonb,%s,created_at FROM research_experiments WHERE experiment_id=%s",
                (experiment, hashlib.sha256(str(experiment).encode()).hexdigest(), self.trend_run.run_id))
        missing = self.client.get(f"/operator-dashboard/experiments/{experiment}/performance", headers=self.headers)
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.json()["state"], "UNAVAILABLE")
        self.assertEqual(missing.json()["reason"], "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT")

    def test_experiment_detail_is_read_from_postgres_with_persisted_values_only(self) -> None:
        self.store.persist(self.ledger)
        path = f"/operator-dashboard/experiments/{self.trend_run.run_id}"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.headers).status_code, 405)
        body = self.client.get(path, headers=self.headers).json()
        engine = self.trend_run.vector_result
        self.assertEqual(body["experiment_id"], str(self.trend_run.run_id))
        self.assertEqual(body["dataset_version_id"], str(self.trend_run.dataset.dataset_version_id))
        self.assertEqual(body["evidence_classification"], "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")
        self.assertTrue(body["trade_ledger_materialized"])
        self.assertEqual(D(body["report"]["total_return"]), engine.total_return)
        self.assertEqual(D(body["report"]["max_drawdown"]), engine.max_drawdown)
        self.assertEqual(D(body["report"]["turnover"]), engine.turnover)
        # a value this experiment never persisted is absent -- never defaulted to zero
        self.assertNotIn("hit_rate", body["report"])
        self.assertNotIn("annualized_return", body["report"])
        self.assertNotIn("vector_result", body["report"])
        self.assertEqual(self.client.get(f"/operator-dashboard/experiments/{uuid4()}", headers=self.headers).status_code, 404)

    def test_ledger_filters_order_and_paging_are_server_side_stable_and_validated(self) -> None:
        self.store.persist(self.ledger)
        path = f"/operator-dashboard/experiments/{self.trend_run.run_id}/trade-ledger"
        everything = self.client.get(path, headers=self.headers).json()
        total = everything["trade_count"]
        self.assertEqual(everything["filtered_count"], total)
        indexes = [t["trade_index"] for t in everything["trades"]]
        self.assertEqual(indexes, sorted(indexes))
        descending = self.client.get(path + "?order=desc", headers=self.headers).json()
        self.assertEqual([t["trade_index"] for t in descending["trades"]], indexes[::-1])
        for direction in ("LONG", "SHORT"):
            body = self.client.get(path + f"?direction={direction}", headers=self.headers).json()
            self.assertTrue(all(t["direction"] == direction for t in body["trades"]))
            self.assertEqual(body["filtered_count"], len([t for t in everything["trades"] if t["direction"] == direction]))
            self.assertEqual(body["trade_count"], total)
        closed = self.client.get(path + "?status=CLOSED", headers=self.headers).json()
        self.assertTrue(all(t["status"] == "CLOSED" for t in closed["trades"]))
        one = self.client.get(path + f"?trade_index={indexes[0]}", headers=self.headers).json()
        self.assertEqual([t["trade_index"] for t in one["trades"]], [indexes[0]])
        first = everything["trades"][0]
        by_bar = self.client.get(path + f"?q={first['entry_bar_index']}", headers=self.headers).json()
        self.assertIn(first["trade_index"], [t["trade_index"] for t in by_bar["trades"]])
        # one-at-a-time paging visits every trade exactly once, in order
        seen = []
        for offset in range(total):
            page = self.client.get(path + f"?limit=1&offset={offset}", headers=self.headers).json()
            seen += [t["trade_index"] for t in page["trades"]]
            self.assertEqual(page["page"]["has_more"], offset + 1 < total)
        self.assertEqual(seen, indexes)
        for bad in ("?direction=BOTH", "?status=OPEN", "?q=abc", "?q=1%3B", "?order=sideways", "?trade_index=-1", "?limit=501"):
            self.assertEqual(self.client.get(path + bad, headers=self.headers).status_code, 422, bad)

    def test_a_wrong_cost_model_cannot_be_materialised_from_the_run(self) -> None:
        from trade_platform.research import CostModel
        with self.assertRaisesRegex(TradeLedgerError, "engine_replay_differs"):
            build_ledger_from_trend_run_v1(self.trend_run, costs=CostModel(), cost_model_version="wrong",
                                           evidence_tier=EvidenceTierV1.T0_SYNTHETIC)
        self.assertIsInstance(UUID(str(self.trend_run.run_id)), UUID)

    # ---- explicit, immutable benchmark association (migration 20261021_0069) -------------------------------------
    def _clear_association(self) -> None:
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("ALTER TABLE experiment_benchmark_associations DISABLE TRIGGER ALL")
            cursor.execute("DELETE FROM experiment_benchmark_associations")
            cursor.execute("ALTER TABLE experiment_benchmark_associations ENABLE TRIGGER ALL")

    def _instrument(self, instrument_id: str, quote_currency: str = "USD") -> None:
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
            cursor.execute(
                "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
                "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
                "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
                "market_session_type,representation_kind,registered_at) VALUES (%s,'EQUITY','COMMON_STOCK','TEST','TEST',"
                "%s,'2000-01-01',%s,%s,%s,1,1,0.01,1,2,0,'UTC','US_EQUITY','DIRECT','2000-01-01T00:00:00Z') "
                "ON CONFLICT (instrument_id) DO UPDATE SET quote_currency=EXCLUDED.quote_currency",
                (instrument_id, instrument_id.split(":")[-1], quote_currency, quote_currency, quote_currency))

    def _seed_benchmark(self, *, closes=BENCH_CLOSES, shift: timedelta | None = None, seal: bool = True,
                        same_hash: bool = True, drop_last: bool = False, interval: str = "1d") -> UUID:
        """A fresh synthetic benchmark dataset whose bar instants equal the experiment's (unless shifted)."""
        data = dataset()
        version_id, dataset_id, source_id = uuid4(), uuid4(), uuid5(NAMESPACE_URL, "cycle202:historical-source")
        research_hash = hashlib.sha256(version_id.bytes).hexdigest()
        when = data.bars[0].occurred_at
        with self.database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
            cursor.execute("INSERT INTO datasets VALUES (%s,%s,'synthetic-fixture','terms-test-only',%s)",
                           (dataset_id, f"benchmark-{version_id}", when))
            cursor.execute("INSERT INTO dataset_versions VALUES (%s,%s,%s,%s,NULL,NULL,%s)",
                           (version_id, dataset_id, f"benchmark-{version_id}", research_hash, when))
            if seal:
                cursor.execute(
                    "INSERT INTO historical_dataset_versions VALUES (%s,%s,%s,'synthetic-normalization-v1',%s,%s,NULL,%s,'SEALED')",
                    (version_id, source_id, f"benchmark-{version_id}",
                     research_hash if same_hash else hashlib.sha256(b"other").hexdigest(), when, when))
            bars = data.bars[:-1] if drop_last else data.bars
            for bar, close in zip(bars, closes[:len(bars)], strict=True):
                raw, normalized = uuid4(), uuid4()
                at = bar.occurred_at + (shift or timedelta(0))
                cursor.execute(
                    "INSERT INTO historical_raw_observations VALUES (%s,%s,'OHLCV',%s,'BENCH','TEST',%s,%s,%s,'RAW',0,"
                    "'test-only:bench','{}'::jsonb,%s)",
                    (raw, source_id, str(raw), at, at, at, hashlib.sha256(str(raw).encode()).hexdigest()))
                cursor.execute(
                    "INSERT INTO historical_normalized_observations VALUES (%s,%s,%s,'synthetic-normalization-v1',%s::jsonb,"
                    "'VALIDATED','[]'::jsonb,%s)",
                    (normalized, raw, BENCH_INSTRUMENT, json.dumps({"close": close, "interval": interval}), at))
                if seal:
                    cursor.execute("INSERT INTO historical_dataset_members (dataset_version_id,normalized_observation_id) "
                                   "VALUES (%s,%s)", (version_id, normalized))
        return version_id

    def _associate(self, benchmark_dataset: UUID, **overrides) -> BenchmarkAssociationV1:
        fields = {"experiment_id": self.trend_run.run_id, "benchmark_dataset_version_id": benchmark_dataset,
                  "benchmark_instrument_id": BENCH_INSTRUMENT, "benchmark_label": "Synthetic benchmark", "currency": "USD"}
        return PostgresBenchmarkAssociationStoreV1(self.database).associate(
            BenchmarkAssociationV1(**{**fields, **overrides}), created_at=datetime(2026, 1, 1, tzinfo=UTC))

    def _prepare_benchmark_experiment(self) -> None:
        self.store.persist(self.ledger)
        self._clear_association()
        self._clear_members()
        self._seal_members()
        self._instrument("fixture:SPY")
        self._instrument(BENCH_INSTRUMENT)

    def test_association_writer_is_idempotent_and_refuses_conflicts_without_replacing(self) -> None:
        self._prepare_benchmark_experiment()
        try:
            first_dataset = self._seed_benchmark()
            first = self._associate(first_dataset)
            self.assertEqual(self._associate(first_dataset), first)
            with self.database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM experiment_benchmark_associations WHERE experiment_id=%s",
                               (self.trend_run.run_id,))
                self.assertEqual(int(cursor.fetchone()[0]), 1)
            for change in ({"benchmark_label": "Renamed"}, {"benchmark_dataset_version_id": self._seed_benchmark()}):
                with self.assertRaises(BenchmarkAssociationError) as raised:
                    self._associate(first_dataset, **change)
                self.assertEqual(str(raised.exception), "benchmark_association_conflicts_with_the_stored_association", change)
            stored = PostgresBenchmarkAssociationStoreV1(self.database).get_for_experiment(self.trend_run.run_id)
            self.assertEqual(stored, first)
        finally:
            self._clear_association()

    def test_association_writer_refuses_unverified_benchmarks(self) -> None:
        self._prepare_benchmark_experiment()
        try:
            cases = (
                ({"experiment_id": uuid4()}, "experiment_not_found", None),
                ({"benchmark_dataset_version_id": uuid4()}, "benchmark_dataset_version_not_found", None),
                ({}, "benchmark_dataset_not_sealed", {"seal": False}),
                ({}, "benchmark_sealed_dataset_hash_differs_from_its_research_dataset", {"same_hash": False}),
                ({"benchmark_instrument_id": "synthetic:UNLISTED"}, "benchmark_instrument_not_in_the_instrument_master", None),
                ({"currency": "EUR"}, "benchmark_quote_currency_differs_from_the_declared_currency", None),
            )
            for overrides, code, seed in cases:
                dataset_id = self._seed_benchmark(**(seed or {}))
                with self.assertRaises(BenchmarkAssociationError, msg=code) as raised:
                    self._associate(overrides.get("benchmark_dataset_version_id", dataset_id), **{
                        key: value for key, value in overrides.items() if key != "benchmark_dataset_version_id"})
                self.assertEqual(str(raised.exception), code)
            self._instrument("synthetic:EMPTY")
            with self.assertRaises(BenchmarkAssociationError) as raised:
                self._associate(self._seed_benchmark(), benchmark_instrument_id="synthetic:EMPTY")
            self.assertEqual(str(raised.exception), "benchmark_instrument_has_no_member_in_the_benchmark_dataset")
            with self.database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM experiment_benchmark_associations")
                self.assertEqual(int(cursor.fetchone()[0]), 0)
        finally:
            self._clear_association()

    def test_association_table_is_immutable_and_its_checks_hold_at_the_database(self) -> None:
        self._prepare_benchmark_experiment()
        try:
            association = self._associate(self._seed_benchmark())
            for statement in ("UPDATE experiment_benchmark_associations SET benchmark_label='x'",
                              "DELETE FROM experiment_benchmark_associations"):
                with self.assertRaises(PersistenceError), self.database.transaction() as connection, connection.cursor() as cursor:
                    cursor.execute(statement)
            columns = ("association_id,experiment_id,benchmark_dataset_version_id,benchmark_instrument_id,benchmark_label,"
                       "currency,return_convention,valuation_frequency,alignment,schema_version,content_hash,created_at")
            good = [uuid4(), uuid4(), association.benchmark_dataset_version_id, BENCH_INSTRUMENT, "x", "USD",
                    "SIMPLE_CLOSE_TO_CLOSE", "DAILY", "EXACT_TIMESTAMP_MATCH_NO_FILL", "experiment-benchmark-association-v1",
                    hashlib.sha256(b"c").hexdigest(), datetime(2026, 1, 1, tzinfo=UTC)]
            with self.database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SET LOCAL session_replication_role = replica")  # isolate the CHECK/UNIQUE under test from FKs
                for index, bad in ((5, "usd"), (6, "LOG_RETURN"), (7, "WEEKLY"), (8, "FORWARD_FILL"), (9, "other-v1"),
                                   (10, "ABC"), (4, " ")):
                    row = list(good)
                    row[index] = bad
                    cursor.execute("SAVEPOINT s")
                    with self.assertRaises(psycopg.errors.CheckViolation, msg=str(bad)):
                        cursor.execute(f"INSERT INTO experiment_benchmark_associations ({columns}) VALUES "
                                       "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", row)
                    cursor.execute("ROLLBACK TO SAVEPOINT s")
                row = list(good)
                row[1] = association.experiment_id
                row[10] = hashlib.sha256(b"d").hexdigest()
                with self.assertRaises(psycopg.errors.UniqueViolation):  # one association per experiment
                    cursor.execute(f"INSERT INTO experiment_benchmark_associations ({columns}) VALUES "
                                   "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", row)
        finally:
            self._clear_association()

    def test_performance_without_an_association_keeps_the_unavailable_benchmark_and_the_section_map(self) -> None:
        self._prepare_benchmark_experiment()
        body = self._performance().json()
        self.assertEqual(body["benchmark"], {"state": "UNAVAILABLE", "reason": "NO_PERSISTED_BENCHMARK_EVIDENCE_FOR_THIS_EXPERIMENT",
                                             "exposed_metrics": []})
        self.assertEqual(set(body["sections"]), {"drawdown", "rolling", "calendar"})

    def test_performance_exposes_verified_benchmark_metrics_for_an_explicit_association(self) -> None:
        self._prepare_benchmark_experiment()
        try:
            association = self._associate(self._seed_benchmark())
            body = self._performance().json()
            section = body["benchmark"]
            self.assertEqual(section["state"], "AVAILABLE", section.get("reason"))
            self.assertEqual(body["sections"]["benchmark"], "AVAILABLE")
            self.assertEqual(section["association"]["association_id"], str(association.association_id))
            self.assertEqual(section["association"]["content_hash"], association.content_hash)
            self.assertEqual(section["verification"]["aligned_observations"], len(dataset().bars))
            self.assertEqual(section["verification"]["time_mapping_hash"], body["time_mapping"]["mapping_hash"])
            self.assertEqual(len(section["chart"]["points"]), len(dataset().bars))
            self.assertEqual(section["relative"]["state"], "AVAILABLE")
            self.assertIsNotNone(section["metrics"]["beta"]["value"])
            self.assertEqual(self._performance().json()["content_hash"], body["content_hash"])
            # an unsupplied annualisation is reported, never defaulted
            bare = self._performance("?window_length=5&risk_free_per_period=0.0001").json()["benchmark"]
            self.assertEqual(bare["relative"]["reason"], "ASSUMPTIONS_NOT_SUPPLIED:periods_per_year")
        finally:
            self._clear_association()

    def test_performance_refuses_a_misaligned_benchmark_and_currency_drift_after_the_association(self) -> None:
        self._prepare_benchmark_experiment()
        try:
            cases = (
                ({"shift": timedelta(hours=1)}, "BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT"),
                ({"drop_last": True}, "BENCHMARK_BAR_COUNT_DIFFERS_FROM_THE_EXPERIMENT"),
                ({"interval": "1m"}, "BENCHMARK_OBSERVATION_INTERVAL_NOT_DAILY"),
            )
            for seed, reason in cases:
                self._clear_association()
                self._associate(self._seed_benchmark(**seed))
                section = self._performance().json()["benchmark"]
                self.assertEqual((section["state"], section["reason"]), ("UNAVAILABLE", reason), seed)
                self.assertNotIn("chart", section)
            # the master's currency changes after the association was written: the read refuses, nothing is trusted
            self._clear_association()
            self._associate(self._seed_benchmark())
            self._instrument(BENCH_INSTRUMENT, "EUR")
            section = self._performance().json()["benchmark"]
            self.assertEqual(section["reason"], "BENCHMARK_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY")
            self._instrument(BENCH_INSTRUMENT, "USD")
            self._instrument("fixture:SPY", "EUR")
            section = self._performance().json()["benchmark"]
            self.assertEqual(section["reason"], "STRATEGY_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY")
        finally:
            self._instrument("fixture:SPY", "USD")
            self._clear_association()

    def test_a_missing_experiment_time_mapping_keeps_the_benchmark_unavailable(self) -> None:
        self._prepare_benchmark_experiment()
        try:
            self._associate(self._seed_benchmark())
            self._clear_members()
            section = self._performance().json()["benchmark"]
            self.assertEqual(section["state"], "UNAVAILABLE")
            self.assertTrue(section["reason"].startswith("BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:"), section["reason"])
            self.assertEqual(section["association"]["benchmark_instrument_id"], BENCH_INSTRUMENT)
        finally:
            self._clear_association()


if __name__ == "__main__":
    unittest.main()
