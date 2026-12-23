import hashlib
import json
import os
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from tests.test_investment_engine_v2 import (
    HEALTH_ID,
    SCORED_RECORDS,
    fixture_analysis,
    fixture_facts,
    fixture_macro,
    fixture_thesis,
    retired_thesis,
)


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class InvestmentEngineV2PostgresTests(unittest.TestCase):
    def test_complete_authority_is_immutable_restartable_and_non_executing(self) -> None:
        from alembic import command
        from alembic.config import Config

        from trade_platform.investment_engine_v2 import (
            InvestmentEngineV2Error,
            InvestmentPortfolioPolicyV2,
            InvestmentResearchOrchestratorV2,
            PostgresInvestmentEngineV2Store,
            build_rebalance_candidate,
        )
        from trade_platform.persistence import PersistenceError, PostgresDatabase
        from trade_platform.pit_fundamentals import (
            AuthorizedFilingSource,
            PostgresPitFundamentalStore,
        )
        from trade_platform.pit_macro import AuthorizedMacroSource, PostgresPitMacroStore
        from trade_platform.professional_instruments import (
            PostgresProfessionalInstrumentMaster,
            mvp_instrument_universe,
        )

        dsn = os.environ["POSTGRES_TEST_DSN"]
        config = Config("alembic.ini")
        config.set_main_option(
            "sqlalchemy.url", dsn.replace("postgresql://", "postgresql+psycopg://", 1)
        )
        command.upgrade(config, "head")
        database = PostgresDatabase(dsn)
        now = datetime(2025, 5, 1, tzinfo=UTC)
        # The stored scored record below belongs to version 1.0.0 of the same instrument.
        thesis = replace(fixture_thesis(thesis_id=uuid4()), version="1.0.1")
        professional = replace(
            mvp_instrument_universe(now)[0],
            instrument_id=thesis.pit_instrument_id,
            canonical_symbol="CYCLE203",
        )
        PostgresProfessionalInstrumentMaster(database).register(professional)
        exchange_id = uuid4()
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO exchanges VALUES (%s,%s,'Cycle 203','UTC',%s)",
                (exchange_id, f"C{str(exchange_id)[:6]}", now),
            )
            cursor.execute(
                "INSERT INTO instruments VALUES (%s,%s,'CYCLE203','EQUITY','USD',0.01,1,%s,NULL,%s)",
                (thesis.instrument_id, exchange_id, now, now),
            )
            cursor.execute(
                "INSERT INTO accounts VALUES ('investment-cycle203','INVESTMENT','USD',%s)",
                (now,),
            )
            cursor.execute(
                "INSERT INTO accounts VALUES ('paper-cycle203','PAPER','USD',%s)",
                (now,),
            )
            cursor.execute(
                "INSERT INTO data_health_assessments VALUES (%s,NULL,'GLOBAL','*','cycle203-fixture-v1',%s,%s,%s,'INFO',FALSE,%s,'{}'::jsonb)",
                (
                    HEALTH_ID,
                    now,
                    now,
                    now,
                    hashlib.sha256(b"cycle203-data-health").hexdigest(),
                ),
            )

        facts = fixture_facts()
        filing_source = AuthorizedFilingSource(
            "cycle203-fixture", "test-only", "fixture://cycle203/authorization", now, now,
            facts[0].filing.source_id,
        )
        fundamental_store = PostgresPitFundamentalStore(database)
        fundamental_store.register_source(filing_source)
        fundamental_store.ingest(facts[0].filing, tuple(item.fact for item in facts))
        # Accepted and ingested before the analysis, but public for research only after it.
        pending_id = uuid4()
        pending = replace(
            facts[0].filing, filing_id="cycle203-10q", form_type="10-Q", filing_record_id=pending_id,
            filing_at=now - timedelta(hours=2), accepted_at=now - timedelta(hours=2),
            ingested_at=now - timedelta(hours=1), research_available_at=now + timedelta(hours=8),
            reporting_period_start=date(2025, 1, 1), reporting_period_end=date(2025, 3, 31), fiscal_period="Q1",
        )
        fundamental_store.ingest(
            pending, tuple(replace(item.fact, filing_record_id=pending_id, fact_id=uuid4()) for item in facts)
        )
        self.assertIn(
            pending_id,
            {
                item.filing.filing_record_id
                for item in fundamental_store.available_as_of(thesis.pit_instrument_id, now)
            },
        )
        macro_observation = fixture_macro()
        macro_source = AuthorizedMacroSource(
            "cycle203-macro-fixture", "test-only", "fixture://cycle203/macro-authorization",
            now, now, macro_observation.source_id,
        )
        macro_store = PostgresPitMacroStore(database)
        macro_store.register_source(macro_source)
        macro_store.ingest((macro_observation,))

        analysis = InvestmentResearchOrchestratorV2(
            fundamental_store, macro_store
        ).analyze(
            thesis, as_of=now, data_health_status="HEALTHY",
            data_health_assessment_ids=(HEALTH_ID,),
        )
        expected = replace(fixture_analysis(), thesis_id=thesis.thesis_id, thesis_content_hash=thesis.content_hash())
        self.assertEqual(analysis.content_hash, expected.content_hash)
        self.assertEqual({item.period[1] for item in analysis.quality.metrics}, {date(2024, 12, 31)})
        policy = InvestmentPortfolioPolicyV2(
            uuid4(), "1.0.0", "investment-cycle203", "USD", Decimal("100000"),
            Decimal("0.40"), Decimal("0.10"), Decimal("0.30"), "investment-committee", now,
        )
        candidate = build_rebalance_candidate(
            policy,
            as_of=now,
            holdings_snapshot_hash="a" * 64,
            current_weights={thesis.pit_instrument_id: Decimal("0.20")},
            candidate_weights={thesis.pit_instrument_id: Decimal("0.30")},
            analyses=(analysis,),
            portfolio_value=Decimal("100000"),
            portfolio_currency="USD",
        )
        store = PostgresInvestmentEngineV2Store(database)
        self.assertEqual(store.publish_thesis(thesis), thesis.thesis_id)
        self.assertEqual(store.publish_thesis(thesis), thesis.thesis_id)
        # A rule on a macro series the thesis does not list could never be evaluated.
        unlisted = replace(thesis, thesis_id=uuid4(), version="unlisted-series", required_macro_series=())
        with self.assertRaisesRegex(InvestmentEngineV2Error, "macro_rule_series_not_required"):
            store.publish_thesis(unlisted)
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM investment_theses WHERE thesis_id=%s", (unlisted.thesis_id,))
            self.assertEqual(cursor.fetchone()[0], 0)
        self.assertEqual(store.publish_analysis(analysis), analysis.analysis_id)
        self.assertEqual(store.publish_analysis(analysis), analysis.analysis_id)
        stored = store.load_analysis(analysis.analysis_id)
        self.assertFalse(stored.quality_score_withdrawn)
        self.assertEqual(stored.quality_metrics, analysis.quality.metrics)
        with self.assertRaisesRegex(InvestmentEngineV2Error, "investment_analysis_not_found"):
            store.load_analysis(uuid4())
        # A row exactly as the scored engine wrote it stays readable, verified and withdrawn.
        scored = SCORED_RECORDS["measured"]
        stored_thesis = retired_thesis()
        with self.assertRaisesRegex(InvestmentEngineV2Error, "retired_thesis_schema_accepts_no_new_thesis"):
            store.publish_thesis(stored_thesis)
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO investment_theses (thesis_id,instrument_id,version,status,created_at,thesis_schema_version,"
                "pit_instrument_id,parent_thesis_id,knowledge_cutoff,contract,content_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s::jsonb,%s)",
                (stored_thesis.thesis_id, stored_thesis.instrument_id, stored_thesis.version,
                 stored_thesis.status.value, stored_thesis.created_at, stored_thesis.thesis_schema_version,
                 stored_thesis.pit_instrument_id, stored_thesis.knowledge_cutoff,
                 json.dumps(stored_thesis.contract()), scored["payload"]["thesis_content_hash"]),
            )
        self.assertEqual(store.publish_thesis(stored_thesis), stored_thesis.thesis_id)
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO investment_evidence (investment_evidence_id,thesis_id,occurred_at,payload,evidence_type,knowledge_cutoff,content_hash) "
                "VALUES (%s,%s,%s,%s::jsonb,'ANALYSIS_PACKAGE_V2',%s,%s)",
                (scored["analysis_id"], stored_thesis.thesis_id, now, json.dumps(scored["payload"]), now,
                 scored["content_hash"]),
            )
            cursor.execute(
                "INSERT INTO investment_evidence_data_health_assessments (investment_evidence_id,assessment_id) VALUES (%s,%s)",
                (scored["analysis_id"], HEALTH_ID),
            )
        withdrawn = store.load_analysis(UUID(scored["analysis_id"]))
        self.assertTrue(withdrawn.quality_score_withdrawn)
        self.assertEqual(withdrawn.content_hash, scored["content_hash"])
        self.assertEqual(store.publish_policy(policy), policy.policy_version_id)
        self.assertEqual(store.publish_rebalance_candidate(candidate), candidate.candidate_id)
        with self.assertRaisesRegex(InvestmentEngineV2Error, "retired_policy_schema_accepts_no_new_policy"):
            store.publish_policy(replace(policy, version="1.0.1", policy_schema_version="investment-policy-v2"))
        with self.assertRaisesRegex(InvestmentEngineV2Error, "retired_rebalance_schema_accepts_no_new_candidate"):
            store.publish_rebalance_candidate(
                replace(candidate, candidate_schema_version="investment-rebalance-v2")
            )
        with self.assertRaisesRegex(
            InvestmentEngineV2Error, "investment_policy_requires_investment_account"
        ):
            store.publish_policy(replace(policy, account_id="paper-cycle203"))
        with (
            self.assertRaises(PersistenceError),
            database.transaction() as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(
                "UPDATE investment_theses SET status='RETIRED' WHERE thesis_id=%s",
                (thesis.thesis_id,),
            )
        database.close()

        reopened = PostgresDatabase(dsn)
        with reopened.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT content_hash FROM investment_theses WHERE thesis_id=%s",
                (thesis.thesis_id,),
            )
            self.assertEqual(str(cursor.fetchone()[0]), thesis.content_hash())
            cursor.execute(
                "SELECT status,execution_authority FROM investment_rebalance_candidates WHERE candidate_id=%s",
                (candidate.candidate_id,),
            )
            self.assertEqual(cursor.fetchone(), ("REVIEW_REQUIRED", False))
            cursor.execute("SELECT COUNT(*) FROM paper_order_intents WHERE account_id='investment-cycle203'")
            self.assertEqual(int(cursor.fetchone()[0]), 0)
            cursor.execute("SELECT COUNT(*) FROM signals WHERE instrument_id=%s", (thesis.instrument_id,))
            self.assertEqual(int(cursor.fetchone()[0]), 0)
        reopened.close()


if __name__ == "__main__":
    unittest.main()
