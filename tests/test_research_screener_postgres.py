"""Disposable-PostgreSQL coverage of the screener read path and API (fictional filings, one engine)."""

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
from trade_platform.research_screener_v1 import parse_filter_v1, parse_sort_v1
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
IS, BS = StatementType.INCOME_STATEMENT, StatementType.BALANCE_SHEET
D = Decimal


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class ScreenerPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        source_dsn = os.environ["POSTGRES_TEST_DSN"]
        if urlparse(source_dsn).hostname not in LOCAL_HOSTS:
            raise unittest.SkipTest("requires a local or CI disposable PostgreSQL DSN")
        cls.database_name = f"research_screener_{os.getpid()}"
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
        cls.high = replace(universe[0], instrument_id="US:XNAS:RSHI", canonical_symbol="RSHI")
        cls.low = replace(universe[0], instrument_id="US:XNAS:RSLO", canonical_symbol="RSLO")
        cls.empty = replace(universe[0], instrument_id="US:XNAS:RSNO", canonical_symbol="RSNO")
        cls.etf = replace(universe[1], instrument_id="US:ARCX:RSETF", canonical_symbol="RSETF")
        cls.crypto = replace(universe[4], instrument_id="CRYPTO:SPOT:RSCR", canonical_symbol="RSCR")
        master = PostgresProfessionalInstrumentMaster(cls.database)
        for instrument in (cls.high, cls.low, cls.empty, cls.etf, cls.crypto):
            master.register(instrument)
        store = PostgresPitFundamentalStore(cls.database)
        source = AuthorizedFilingSource("rs_fixture", "terms-v1", "auth://rs", registered, registered)
        store.register_source(source)

        def add(instrument, fid, accepted, end, revenue, net_income, gross=None):
            filing = FundamentalFiling(
                source.source_id, instrument.instrument_id, fid, "10-K", accepted - timedelta(minutes=5), accepted,
                date(end.year, 1, 1), end, end.year, "FY", 0, accepted,
                f"fixture://rs/{fid}", hashlib.sha256(fid.encode()).hexdigest(), accepted, "fixture-policy-v1")
            facts = [
                FilingFact(filing.filing_record_id, "us-gaap", "Revenues", IS, D(revenue), "USD", "USD"),
                FilingFact(filing.filing_record_id, "us-gaap", "NetIncomeLoss", IS, D(net_income), "USD", "USD"),
            ]
            if gross is not None:
                facts.append(FilingFact(filing.filing_record_id, "us-gaap", "GrossProfit", IS, D(gross), "USD", "USD"))
            store.ingest(filing, tuple(facts))

        cls.t24 = datetime(2025, 2, 20, 14, tzinfo=UTC)
        cls.t25 = datetime(2026, 2, 20, 14, tzinfo=UTC)
        add(cls.high, "H24", cls.t24, date(2024, 12, 31), "1000", "100", "500")
        add(cls.high, "H25", cls.t25, date(2025, 12, 31), "2000", "400", "1200")
        add(cls.low, "L24", cls.t24, date(2024, 12, 31), "1000", "100")
        add(cls.low, "L25", cls.t25, date(2025, 12, 31), "1100", "50")  # no gross profit: gross margin unavailable

    def _screen(self, **kw):
        return self.queries.screener(as_of=datetime(2026, 6, 1, tzinfo=UTC), **kw)

    def test_the_opportunities_are_the_screener_rows_under_seven_questions(self) -> None:
        view = self.queries.investment_opportunities(as_of=datetime(2026, 6, 1, tzinfo=UTC))
        ours = {c.symbol: c for c in view.companies}
        self.assertEqual(set(ours) & {"RSHI", "RSLO", "RSNO", "RSETF", "RSCR"}, {"RSHI", "RSLO"})
        self.assertIn("RSNO", view.without_report)
        growth = {f.key: f for f in ours["RSHI"].figures}["growth"]
        self.assertEqual((growth.value, growth.verdict, growth.reason), ("1.00000000", "UNKNOWN", "TOO_FEW_COMPANIES_TO_COMPARE"))
        self.assertEqual((ours["RSHI"].status, ours["RSHI"].close, view.price_provider), ("TOO_LITTLE_KNOWN", None, None))

    @staticmethod
    def _by_symbol(view):
        return {r["symbol"]: r for r in view.rows}

    def test_universe_is_equity_and_etf_only_and_rows_match_the_workspace(self) -> None:
        view = self._screen(query="RS")
        rows = self._by_symbol(view)
        self.assertEqual(sorted(rows), ["RSETF", "RSHI", "RSLO", "RSNO"])  # crypto is not in the universe
        self.assertEqual((rows["RSETF"]["state"], rows["RSNO"]["state"]), ("NOT_APPLICABLE", "NO_ADMITTED_FILINGS"))
        workspace = self.queries.fundamentals_workspace(
            instrument_id=self.high.instrument_id, as_of=datetime(2026, 6, 1, tzinfo=UTC))
        period = workspace.periods["annual"][0]
        for ratio in period["ratios"]:
            self.assertEqual(rows["RSHI"]["metrics"][ratio["ratio_id"]]["value"], ratio["value"])
        self.assertEqual(rows["RSHI"]["metrics"]["revenue_growth_yoy"]["value"], "1.00000000")
        self.assertEqual(view.with_fundamentals, 2)

    def test_filters_never_treat_missing_as_zero_and_sort_puts_missing_last(self) -> None:
        view = self._screen(query="RS", filters=(parse_filter_v1("gross_margin:gte:0"),),
                            sort=parse_sort_v1("gross_margin:desc"))
        self.assertEqual([r["symbol"] for r in view.rows], ["RSHI"])
        self.assertEqual(view.excluded_unavailable, {"gross_margin:gte:0": 3})  # RSLO, RSNO, RSETF not evaluable
        view = self._screen(query="RS", sort=parse_sort_v1("revenue_growth_yoy:desc"))
        self.assertEqual([r["symbol"] for r in view.rows][:2], ["RSHI", "RSLO"])
        self.assertEqual(self._by_symbol(view)["RSLO"]["metrics"]["revenue_growth_yoy"]["value"], "0.10000000")

    def test_point_in_time_hides_filings_learned_after_as_of(self) -> None:
        view = self.queries.screener(as_of=self.t25 - timedelta(days=1), query="RSHI")
        row = view.rows[0]
        self.assertEqual(row["period"]["period_end"], "2024-12-31")
        self.assertEqual(row["metrics"]["revenue_growth_yoy"]["value"], None)  # needs the later, invisible period

    def test_an_instrument_registered_after_as_of_is_not_in_the_universe(self) -> None:
        before_registration = datetime(2019, 12, 31, tzinfo=UTC)
        self.assertEqual(self.queries.screener(as_of=before_registration, query="RS").rows, [])
        self.assertEqual(self.queries.screener(
            as_of=before_registration, instrument_ids=(self.high.instrument_id,)).rows, [])

    def test_comparison_set_and_bounded_universe(self) -> None:
        view = self._screen(instrument_ids=(self.high.instrument_id, self.low.instrument_id))
        self.assertEqual(sorted(r["symbol"] for r in view.rows), ["RSHI", "RSLO"])
        self.assertEqual(self._screen(query="ZZZ-no-match").state, "UNAVAILABLE")

    def test_api_auth_validation_and_pass_through(self) -> None:
        app = build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("rs-token"),
            InMemoryRateLimiter(max_requests=1000), operator_dashboard_queries=self.queries)
        client = TestClient(app)
        headers = {"Authorization": "Bearer rs-token"}
        path = "/operator-dashboard/screener"
        self.assertEqual(client.get(path).status_code, 401)
        ok = client.get(path, params={"query": "RS", "filter": ["gross_margin:gte:0"], "sort": "gross_margin:desc",
                                      "as_of": "2026-06-01T00:00:00Z"}, headers=headers)
        self.assertEqual(ok.status_code, 200, ok.text)
        body = ok.json()
        self.assertEqual((body["schema_version"], [r["symbol"] for r in body["rows"]]), ("research-screener-v1", ["RSHI"]))
        self.assertEqual(len(body["content_hash"]), 64)
        for params in ({"filter": "nope:gte:1"}, {"filter": "gross_margin:gte:abc"}, {"sort": "score"},
                       {"as_of": "2026-06-01T00:00:00"}, {"asset_class": "CRYPTO"}, {"limit": 0}):
            self.assertEqual(client.get(path, params=params, headers=headers).status_code, 422, params)
        self.assertEqual(client.post(path, headers=headers).status_code, 405)
        self.assertEqual(client.get(path, headers={"Authorization": "Bearer wrong"}).status_code, 401)
        for params in ({"instrument_id": ["x"] * 26}, {"filter": ["gross_margin:gte:0"] * 7}):
            self.assertEqual(client.get(path, params=params, headers=headers).status_code, 422, params)


if __name__ == "__main__":
    unittest.main()
