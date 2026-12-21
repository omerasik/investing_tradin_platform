"""Disposable-PostgreSQL run of the ingestion command on fixture data (fictional provider, fictional issuer).

Proves the persisted path end to end: a verified *provider grant* releases persistence, early-close bars carry
their true close, and the fundamentals workspace releases the price and P/E. The same config without a provider
grant (owner determination only) persists nothing.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg

from tests.provider_ingestion_fixtures import NOW, write_tree
from trade_platform.operator_dashboard import PostgresOperatorDashboardQueries
from trade_platform.persistence import PostgresDatabase
from trade_platform.provider_capability_v1 import ProviderCapabilityRegistryV1
from trade_platform.provider_ingestion_runner_v1 import (
    IngestionConfigV1,
    capability_from_config_v1,
    run_ingestion_v1,
)

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
SEC_SUBMISSIONS = {
    "cik": 1234567, "name": "Fictional Corp", "tickers": ["ZZTEST"], "exchanges": ["Nasdaq"],
    "filings": {"recent": {
        "accessionNumber": ["0001234567-26-000001"], "form": ["10-K"], "filingDate": ["2026-11-03"], "reportDate": ["2026-09-26"],
        "acceptanceDateTime": ["2026-11-03T15:00:00.000Z"], "fileNumber": ["001-00001"], "items": [""], "size": [1],
        "isXBRL": [1], "isInlineXBRL": [1], "primaryDocument": ["a.htm"], "primaryDocDescription": ["10-K"]}},
}
SEC_FACTS = {"cik": 1234567, "entityName": "Fictional Corp", "facts": {"us-gaap": {
    "EarningsPerShareDiluted": {"units": {"USD/shares": [
        {"start": "2025-09-28", "end": "2026-09-26", "val": 2.5, "accn": "0001234567-26-000001", "fy": 2026, "fp": "FY",
         "form": "10-K", "filed": "2026-11-03"}]}}}}}


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class ProviderIngestionPostgresTests(unittest.TestCase):
    def setUp(self) -> None:
        source = os.environ["POSTGRES_TEST_DSN"]
        if urlparse(source).hostname not in LOCAL_HOSTS:
            self.skipTest("requires a local or CI disposable PostgreSQL DSN")
        self.name = f"provider_ingest_{os.getpid()}_{id(self) % 100000}"
        self.dsn = urlunparse(urlparse(source)._replace(path=f"/{self.name}"))
        with psycopg.connect(source, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{self.name}" WITH (FORCE)')
            c.execute(f'CREATE DATABASE "{self.name}"')
        from alembic import command
        from alembic.config import Config

        config = Config("alembic.ini")
        config.set_main_option("sqlalchemy.url", self.dsn.replace("postgresql://", "postgresql+psycopg://", 1))
        previous = os.environ.get("POSTGRES_TEST_DSN")
        try:
            os.environ["POSTGRES_TEST_DSN"] = self.dsn
            command.upgrade(config, "head")
        finally:
            os.environ["POSTGRES_TEST_DSN"] = previous or source
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self._drop, source)

    def _drop(self, source: str) -> None:
        with psycopg.connect(source, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{self.name}" WITH (FORCE)')

    def config(self, *, grant: bool, owner: bool = False) -> IngestionConfigV1:
        (self.root / "sub.json").write_text(json.dumps(SEC_SUBMISSIONS))
        (self.root / "facts.json").write_text(json.dumps(SEC_FACTS))
        path = write_tree(self.root, grant=grant, owner=owner, extra={
            "execute": True, "sec": {"cik10": "0001234567", "min_filing_date": "2026-01-01", "submissions_file": "sub.json",
                                      "companyfacts_file": "facts.json"}})
        return IngestionConfigV1.load(path)

    def test_verified_provider_grant_persists_and_the_workspace_releases_the_price(self) -> None:
        config = self.config(grant=True)
        out = run_ingestion_v1(config, environ={"INGEST_DATABASE_URL": self.dsn}, now=lambda: NOW)
        self.assertEqual(out["status"], "PERSISTED", out)
        self.assertEqual(out["persisted_observations"], 7)  # 6 bars + 1 split
        self.assertEqual(out["sec"]["filings_ingested"], 1)
        self.assertEqual(out["rights"]["basis"], "PROVIDER_GRANT")

        database = PostgresDatabase(self.dsn)
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT event_at FROM historical_raw_observations WHERE observation_kind='OHLCV' ORDER BY event_at")
            closes = [row[0] for row in cursor.fetchall()]
        self.assertIn(datetime(2026, 11, 27, 18, 0, tzinfo=UTC), closes)  # early close 13:00 EST, not 16:00
        self.assertNotIn(datetime(2026, 11, 27, 21, 0, tzinfo=UTC), closes)

        capability, _, _ = capability_from_config_v1(config)
        queries = PostgresOperatorDashboardQueries(
            database, equity_price_capabilities=ProviderCapabilityRegistryV1.of([capability]),
            equity_split_coverage_attested=frozenset({(capability.provider_id, capability.endpoint_id)}))
        sealed = datetime.fromisoformat(out["sealed_at"])
        view = queries.fundamentals_workspace(instrument_id="US:XNAS:ZZTEST", as_of=sealed)
        self.assertEqual(view.market["state"], "AVAILABLE", view.market)
        self.assertEqual(view.market["price"], "25.000000000000")
        annual = next(p for p in view.periods["annual"] if p["period_end"] == "2026-09-26")
        pe = next(r for r in annual["ratios"] if r["ratio_id"] == "pe_annual")
        self.assertEqual((pe["state"], pe["value"]), ("AVAILABLE", "10.00000000"))
        # As of a moment before the early-close bar existed nothing from it is visible.
        before = queries.fundamentals_workspace(instrument_id="US:XNAS:ZZTEST", as_of=datetime(2026, 11, 27, 18, 0, tzinfo=UTC))
        self.assertEqual(before.market["state"], "UNAVAILABLE")
        database.close()

    def test_owner_determination_alone_persists_nothing(self) -> None:
        config = self.config(grant=False, owner=True)
        out = run_ingestion_v1(config, environ={"INGEST_DATABASE_URL": self.dsn}, now=lambda: NOW)
        self.assertEqual((out["status"], out["persisted"]), ("BLOCKED_RIGHTS", False))
        database = PostgresDatabase(self.dsn)
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM historical_raw_observations")
            self.assertEqual(cursor.fetchone()[0], 0)
            cursor.execute("SELECT count(*) FROM historical_data_sources")
            self.assertEqual(cursor.fetchone()[0], 0)
        database.close()


if __name__ == "__main__":
    unittest.main()
