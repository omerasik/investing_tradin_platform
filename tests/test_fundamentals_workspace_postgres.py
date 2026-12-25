"""Disposable-PostgreSQL coverage of the fundamentals workspace read path and its API (fictional filings)."""

from __future__ import annotations

import hashlib
import os
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlparse, urlunparse

import psycopg
from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.fundamentals import StatementType
from trade_platform.operator_dashboard import (
    DashboardObjectNotFound,
    PostgresOperatorDashboardQueries,
)
from trade_platform.persistence import PostgresDatabase
from trade_platform.pit_fundamentals import (
    AuthorizedFilingSource,
    FilingFact,
    FundamentalFiling,
    PostgresPitFundamentalStore,
)
from trade_platform.professional_instruments import (
    PostgresProfessionalInstrumentMaster,
    mvp_instrument_universe,
)
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
IS, BS = StatementType.INCOME_STATEMENT, StatementType.BALANCE_SHEET
D = Decimal


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class FundamentalsWorkspacePostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        source_dsn = os.environ["POSTGRES_TEST_DSN"]
        if urlparse(source_dsn).hostname not in LOCAL_HOSTS:
            raise unittest.SkipTest("requires a local or CI disposable PostgreSQL DSN")
        cls.database_name = f"fundamentals_workspace_{os.getpid()}"
        cls.dsn = urlunparse(urlparse(source_dsn)._replace(path=f"/{cls.database_name}"))
        with psycopg.connect(source_dsn, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{cls.database_name}" WITH (FORCE)')
            cursor.execute(f'CREATE DATABASE "{cls.database_name}"')
        from alembic import command
        from alembic.config import Config

        config = Config("alembic.ini")
        config.set_main_option("sqlalchemy.url", cls.dsn.replace("postgresql://", "postgresql+psycopg://", 1))
        previous = os.environ.get("POSTGRES_TEST_DSN")
        try:
            os.environ["POSTGRES_TEST_DSN"] = cls.dsn
            command.upgrade(config, "head")
        finally:
            if previous is not None:
                os.environ["POSTGRES_TEST_DSN"] = previous
        cls.database = PostgresDatabase(cls.dsn)
        cls.queries = PostgresOperatorDashboardQueries(cls.database)
        cls._seed()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.database.close()
        with psycopg.connect(os.environ["POSTGRES_TEST_DSN"], autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{cls.database_name}" WITH (FORCE)')

    @classmethod
    def _seed(cls) -> None:
        registered = datetime(2020, 1, 1, tzinfo=UTC)
        universe = mvp_instrument_universe(registered)
        cls.equity = replace(universe[0], instrument_id="US:XNAS:FWSEQ", canonical_symbol="FWSEQ")
        cls.crypto = replace(universe[4], instrument_id="CRYPTO:SPOT:FWSCR", canonical_symbol="FWSCR")
        cls.empty_equity = replace(universe[0], instrument_id="US:XNAS:FWSNO", canonical_symbol="FWSNO")
        master = PostgresProfessionalInstrumentMaster(cls.database)
        for instrument in (cls.equity, cls.crypto, cls.empty_equity):
            master.register(instrument)
        store = PostgresPitFundamentalStore(cls.database)
        source = AuthorizedFilingSource("fws_fixture", "terms-v1", "auth://fws", registered, registered)
        store.register_source(source)

        def add(fid: str, form: str, accepted: datetime, end: date, revision: int, revenue: str, ingest_days: int = 0):
            filing = FundamentalFiling(
                source.source_id, cls.equity.instrument_id, fid, form, accepted - timedelta(minutes=5), accepted,
                date(end.year, 1, 1), end, end.year, "FY", revision, accepted + timedelta(days=ingest_days),
                f"fixture://fws/{fid}", hashlib.sha256(fid.encode()).hexdigest(), accepted, "fixture-policy-v1")
            facts = (
                FilingFact(filing.filing_record_id, "us-gaap", "Revenues", IS, D(revenue), "USD", "USD"),
                FilingFact(filing.filing_record_id, "us-gaap", "NetIncomeLoss", IS, D("100"), "USD", "USD"),
                FilingFact(filing.filing_record_id, "us-gaap", "StockholdersEquity", BS, D("500"), "USD", "USD"),
                # A dimensional fact must never reach the engine.
                FilingFact(filing.filing_record_id, "us-gaap", "Revenues", IS, D("999999"), "USD", "USD",
                           dimensions={"segment": "x"}),
            )
            store.ingest(filing, facts)

        cls.t24 = datetime(2025, 2, 20, 14, tzinfo=UTC)
        cls.t25 = datetime(2026, 2, 20, 14, tzinfo=UTC)
        cls.t25a = datetime(2026, 5, 20, 14, tzinfo=UTC)
        add("F24", "10-K", cls.t24, date(2024, 12, 31), 0, "1000")
        add("F25", "10-K", cls.t25, date(2025, 12, 31), 0, "1500")
        add("F25A", "10-K/A", cls.t25a, date(2025, 12, 31), 1, "1600")

    def _view(self, as_of: datetime):
        return self.queries.fundamentals_workspace(instrument_id=self.equity.instrument_id, as_of=as_of)

    def _revenue(self, view, end="2025-12-31"):
        period = next(p for p in view.periods["annual"] if p["period_end"] == end)
        return next(i for i in period["line_items"] if i["line_item"] == "REVENUE")

    def test_pit_restatement_is_visible_only_from_its_availability(self) -> None:
        before = self._view(self.t25a - timedelta(days=1))
        after = self._view(self.t25a + timedelta(days=1))
        self.assertEqual((D(self._revenue(before)["value"]), self._revenue(before)["revision"]), (D("1500"), 0))
        self.assertEqual((D(self._revenue(after)["value"]), self._revenue(after)["revision"]), (D("1600"), 1))
        self.assertEqual(before.state, "AVAILABLE")
        self.assertEqual(before.evidence_classification, "FIXTURE_OR_UNVERIFIED")
        growth = next(r for r in next(p for p in after.periods["annual"] if p["period_end"] == "2025-12-31")["ratios"]
                      if r["ratio_id"] == "revenue_growth_yoy")
        self.assertEqual(growth["value"], "0.60000000")  # 1600 / 1000 - 1 under the restated revenue

    def test_dimensional_facts_and_future_filings_are_excluded(self) -> None:
        view = self._view(self.t25 + timedelta(days=1))
        self.assertEqual(D(self._revenue(view)["value"]), D("1500"))
        self.assertEqual(view.coverage["filing_count"], 2)
        early = self._view(self.t24 + timedelta(days=1))
        self.assertEqual([p["period_end"] for p in early.periods["annual"]], ["2024-12-31"])

    def test_before_any_filing_is_explicitly_unavailable(self) -> None:
        view = self._view(self.t24 - timedelta(days=1))
        self.assertEqual((view.state, view.reason), ("UNAVAILABLE", "NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF"))

    def test_non_equity_and_empty_and_unknown_instruments_fail_closed(self) -> None:
        crypto = self.queries.fundamentals_workspace(instrument_id=self.crypto.instrument_id, as_of=self.t25a)
        self.assertEqual(crypto.state, "UNAVAILABLE")
        self.assertTrue((crypto.reason or "").startswith("COMPANY_FUNDAMENTALS_NOT_APPLICABLE_TO_ASSET_CLASS"))
        empty = self.queries.fundamentals_workspace(instrument_id=self.empty_equity.instrument_id, as_of=self.t25a)
        self.assertEqual((empty.state, empty.reason), ("UNAVAILABLE", "NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF"))
        with self.assertRaises(DashboardObjectNotFound):
            self.queries.fundamentals_workspace(instrument_id="US:XNAS:NOPE", as_of=self.t25a)

    def test_api_requires_auth_validates_as_of_and_returns_the_view(self) -> None:
        app = build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("fws-token"),
            InMemoryRateLimiter(max_requests=100), operator_dashboard_queries=self.queries)
        client = TestClient(app)
        headers = {"Authorization": "Bearer fws-token"}
        path = f"/operator-dashboard/fundamentals/{self.equity.instrument_id}"
        self.assertEqual(client.get(path).status_code, 401)
        ok = client.get(path, params={"as_of": "2026-06-01T00:00:00Z"}, headers=headers)
        self.assertEqual(ok.status_code, 200, ok.text)
        body = ok.json()
        self.assertEqual((body["schema_version"], body["state"]), ("fundamentals-workspace-view-v1", "AVAILABLE"))
        self.assertEqual(len(body["content_hash"]), 64)
        self.assertEqual(client.get(path, params={"as_of": "2026-06-01T00:00:00"}, headers=headers).status_code, 422)
        self.assertEqual(client.get(path, params={"as_of": "garbage"}, headers=headers).status_code, 422)
        self.assertEqual(client.get("/operator-dashboard/fundamentals/US:XNAS:NOPE", headers=headers).status_code, 404)
        self.assertEqual(client.post(path, headers=headers).status_code, 405)
        self.assertEqual(client.get(path, headers=headers).status_code, 200)  # default as_of = now
        board = "/operator-dashboard/share-price-board"
        self.assertEqual(client.get(board).status_code, 401)
        self.assertEqual(client.get(board, headers=headers).json()["reason"], "SHARE_PRICES_NOT_CONNECTED")
        opportunities = "/operator-dashboard/investment-opportunities"
        self.assertEqual(client.get(opportunities).status_code, 401)
        self.assertEqual(client.get(opportunities, headers=headers).json()["version"], "investment-opportunities-v1")
        chart, asked = "/operator-dashboard/share-price-chart", {"instrument_id": self.equity.instrument_id}
        self.assertEqual(client.get(chart, params=asked).status_code, 401)
        body = client.get(chart, params=asked, headers=headers).json()
        self.assertEqual((body["version"], body["state"], body["reason"]), ("share-price-chart-v1", "UNAVAILABLE", "SHARE_PRICES_NOT_CONNECTED"))
        self.assertEqual(client.get(chart, params={**asked, "as_of": "2026-06-01T00:00:00"}, headers=headers).status_code, 422)
        self.assertEqual(client.get(chart, params={"instrument_id": "US:XNAS:NOPE"}, headers=headers).status_code, 404)


if __name__ == "__main__":
    unittest.main()
