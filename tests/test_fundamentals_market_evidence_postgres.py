"""Disposable-PostgreSQL coverage of verified equity price evidence reaching the fundamentals workspace.

Fictional instrument, fictional provider, synthetic bars: this proves the read path and its fail-closed
gates, never real market data.
"""

from __future__ import annotations

import hashlib
import os
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from urllib.parse import urlparse, urlunparse

import psycopg

from tests.test_fundamentals_ratio_engine_v1 import cap
from tests.test_share_price_evidence_v1 import price_set
from trade_platform.fundamentals import StatementType
from trade_platform.historical_market_data import (
    AdjustmentStatus,
    AuthorizedHistoricalSource,
    ObservationKind,
    PostgresHistoricalMarketDataPipeline,
    RawHistoricalObservation,
)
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
    IdentifierMapping,
    IdentifierSourceKind,
    PostgresProfessionalInstrumentMaster,
    mvp_instrument_universe,
)
from trade_platform.provider_capability_v1 import ProviderCapabilityRegistryV1
from trade_platform.share_prices_v1 import SharePricesUnavailable

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
IS, BS = StatementType.INCOME_STATEMENT, StatementType.BALANCE_SHEET
D = Decimal
PROVIDER, DATASET = "fictional-provider", "daily-bars"
END = date(2025, 12, 31)
FILED = datetime(2026, 2, 20, 14, tzinfo=UTC)
BAR_DAY = datetime(2026, 2, 24, 21, tzinfo=UTC)  # BAR_CLOSE convention: the stamp is the close
AS_OF = datetime(2026, 2, 26, 12, tzinfo=UTC)


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class FundamentalsMarketEvidencePostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        source_dsn = os.environ["POSTGRES_TEST_DSN"]
        if urlparse(source_dsn).hostname not in LOCAL_HOSTS:
            raise unittest.SkipTest("requires a local or CI disposable PostgreSQL DSN")
        cls.database_name = f"fundamentals_market_{os.getpid()}"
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
        cls._seed()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.database.close()
        with psycopg.connect(os.environ["POSTGRES_TEST_DSN"], autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{cls.database_name}" WITH (FORCE)')

    @classmethod
    def _seed(cls) -> None:
        registered = datetime(2020, 1, 1, tzinfo=UTC)
        cls.instrument = replace(
            mvp_instrument_universe(registered)[0], instrument_id="US:XNAS:FMEQ", canonical_symbol="FMEQ")
        master = PostgresProfessionalInstrumentMaster(cls.database)
        master.register(cls.instrument)
        master.add_identifier_mapping(IdentifierMapping(
            cls.instrument.instrument_id, IdentifierSourceKind.PROVIDER, "FM:SECURITY_ID", "fm-1",
            registered, None, registered, "fixture://fm/map"))
        store = PostgresPitFundamentalStore(cls.database)
        filing_source = AuthorizedFilingSource("fm_fixture", "terms-v1", "auth://fm", registered, registered)
        store.register_source(filing_source)
        filing = FundamentalFiling(
            filing_source.source_id, cls.instrument.instrument_id, "FM25", "10-K", FILED - timedelta(minutes=5), FILED,
            date(2025, 1, 1), END, 2025, "FY", 0, FILED + timedelta(hours=1), "fixture://fm/FM25",
            hashlib.sha256(b"FM25").hexdigest(), FILED, "fixture-policy-v1")
        store.ingest(filing, (
            FilingFact(filing.filing_record_id, "us-gaap", "EarningsPerShareDiluted", IS, D("1.25"), "USD/shares", "USD"),
        ))
        cls.pipeline = PostgresHistoricalMarketDataPipeline(cls.database)
        cls.source = AuthorizedHistoricalSource(
            PROVIDER, DATASET, "FM:SECURITY_ID", "test-terms-v1", "test-authorization://fm-only", registered, registered)
        cls.pipeline.register_source(cls.source)

        def raw(kind, event, ingested, payload, status=AdjustmentStatus.RAW, revision=0):
            return RawHistoricalObservation(
                cls.source.source_id, kind, "fm-1", "FMEQ", "XNAS", event, event, ingested, status, revision,
                f"fixture://fm/{kind.value}/{event.isoformat()}/{revision}", payload)

        def bar(close):
            return {"interval": "1d", "open": close, "high": close, "low": close, "close": close, "volume": "10"}
        observations = [
            raw(ObservationKind.OHLCV, BAR_DAY - timedelta(days=1), BAR_DAY - timedelta(hours=2), bar("29")),
            raw(ObservationKind.OHLCV, BAR_DAY, BAR_DAY + timedelta(hours=1), bar("30")),
            # A later correction is knowable only after AS_OF.
            raw(ObservationKind.OHLCV, BAR_DAY, AS_OF + timedelta(days=3), bar("31"), revision=1),
            # A latest-adjusted bar must never be read.
            raw(ObservationKind.OHLCV, BAR_DAY + timedelta(days=1), BAR_DAY + timedelta(days=1, hours=1), bar("1"),
                status=AdjustmentStatus.LATEST_ADJUSTED),
        ]
        ids = cls.pipeline.capture_raw(observations)
        normalized_at = AS_OF + timedelta(days=5)
        members = [cls.pipeline.normalize(i, "us-equity-normalizer-v1", normalized_at) for i in ids]
        cls.sealed_at = normalized_at + timedelta(hours=1)
        cls.pipeline.seal_dataset(
            cls.source.source_id, "fm-v1", "us-equity-normalizer-v1",
            tuple(m.normalized_observation_id for m in members), cls.sealed_at)

    def view(self, *, registry=None, attested=True, as_of=None):
        queries = PostgresOperatorDashboardQueries(
            self.database,
            equity_price_capabilities=registry,
            equity_split_coverage_attested=frozenset({(PROVIDER, DATASET)}) if attested else frozenset())
        return queries.fundamentals_workspace(instrument_id=self.instrument.instrument_id, as_of=as_of or self.sealed_at)

    def recorded(self, as_of, read, *, registry=None):
        """The view with a store of recorded prices behind it; ``read`` is what reading that store does."""
        queries = PostgresOperatorDashboardQueries(self.database, equity_price_capabilities=registry)
        queries.use_share_prices(SimpleNamespace(read=read))
        return queries, queries.fundamentals_workspace(instrument_id=self.instrument.instrument_id, as_of=as_of)

    @staticmethod
    def pe(view):
        period = next(p for p in view.periods["annual"] if p["period_end"] == END.isoformat())
        return next(r for r in period["ratios"] if r["ratio_id"] == "pe_annual")

    def test_default_has_no_authorized_capability_and_no_price(self) -> None:
        view = self.view()
        self.assertEqual(view.market["state"], "UNAVAILABLE")
        self.assertEqual(view.market["reason"], "NO_AUTHORIZED_EQUITY_PRICE_CAPABILITY")
        self.assertEqual(self.pe(view)["state"], "UNAVAILABLE")

    def test_registered_capability_releases_the_verified_close_and_pe_matches_reference(self) -> None:
        view = self.view(registry=ProviderCapabilityRegistryV1.of([cap()]),
                         as_of=self.sealed_at)
        # The dataset is sealed after the correction became knowable; as-of the seal the revision is visible.
        self.assertEqual(view.market["state"], "AVAILABLE", view.market)
        self.assertEqual(view.market["price"], "31.000000000000")
        self.assertEqual(D(self.pe(view)["value"]).quantize(D("0.00000001")), D("31") / D("1.25"))
        self.assertEqual(self.pe(view)["state"], "AVAILABLE")
        self.assertTrue(view.market["source"]["authorization_reference"].startswith("test-authorization://"))
        early = self.view(registry=ProviderCapabilityRegistryV1.of([cap()]), as_of=AS_OF)
        # AS_OF predates the sealed dataset: nothing is admitted yet, so no price is released.
        self.assertEqual(early.market["state"], "UNAVAILABLE")

    def test_attestation_and_provider_semantics_gate_the_price(self) -> None:
        registry = ProviderCapabilityRegistryV1.of([cap()])
        self.assertEqual(self.view(registry=registry, attested=False).market["reason"],
                         "CORPORATE_ACTION_COVERAGE_NOT_ATTESTED")
        self.assertEqual(self.view(registry=ProviderCapabilityRegistryV1.of([cap(quota=None)])).market["reason"],
                         "PROVIDER_CAPABILITY_BLOCKED")

    def test_never_reads_the_latest_adjusted_bar(self) -> None:
        view = self.view(registry=ProviderCapabilityRegistryV1.of([cap()]))
        self.assertNotEqual(view.market.get("price"), "1.000000000000")

    def test_recorded_share_prices_value_the_company_without_being_stored(self) -> None:
        fetched = datetime(2026, 12, 24, 23, tzinfo=UTC)
        prices = price_set(symbol="FMEQ", first=date(2025, 12, 1), close=D("25"), fetched=fetched)
        counted = "SELECT (SELECT count(*) FROM historical_raw_observations),(SELECT count(*) FROM historical_normalized_observations)"
        with psycopg.connect(self.dsn) as connection:
            before = connection.execute(counted).fetchone()
            queries, view = self.recorded(fetched, lambda: prices)
            self.assertEqual(connection.execute(counted).fetchone(), before)
        self.assertEqual((view.market["price"], view.market["source"]["provider"]), ("25.000000000000", "MASSIVE (invented)"))
        self.assertIn("Neither it nor the ratios are saved", view.market["assumptions"][-1])
        self.assertEqual((self.pe(view)["state"], D(self.pe(view)["value"])), ("AVAILABLE", D("20")))
        row = next(r for r in queries.screener(as_of=fetched).rows if r["instrument_id"] == self.instrument.instrument_id)
        self.assertEqual((row["market"]["state"], D(row["metrics"]["pe_annual"]["value"])), ("AVAILABLE", D("20")))
        # The day before, the price was not here yet.
        _, early = self.recorded(fetched - timedelta(days=1), lambda: prices)
        self.assertEqual((early.market["state"], self.pe(early)["state"]), ("UNAVAILABLE", "UNAVAILABLE"))

    def test_the_price_chart_reads_the_store_each_time(self) -> None:
        fetched = datetime(2026, 12, 24, 23, tzinfo=UTC)
        prices = price_set(symbol="FMEQ", first=date(2026, 12, 1), close=D("25"), fetched=fetched)
        queries, _ = self.recorded(fetched, lambda: prices)
        view = queries.share_price_chart(instrument_id=self.instrument.instrument_id, as_of=fetched)
        self.assertEqual((view.state, view.symbol, view.bars[-1].close, len(view.bars)), ("AVAILABLE", "FMEQ", "25", 18))
        board = queries.share_price_board(as_of=fetched)
        self.assertEqual([(row.instrument_id, row.symbol, row.close) for row in board.rows], [(self.instrument.instrument_id, "FMEQ", "25")])
        with self.assertRaises(DashboardObjectNotFound):
            queries.share_price_chart(instrument_id="US:XNAS:NOPE", as_of=fetched)

        def unreadable():
            raise SharePricesUnavailable("SHARE_PRICES_NOT_READABLE")
        queries, _ = self.recorded(fetched, unreadable)
        self.assertEqual(queries.share_price_chart(instrument_id=self.instrument.instrument_id, as_of=fetched).reason, "SHARE_PRICES_NOT_READABLE")
        self.assertEqual(queries.share_price_board(as_of=fetched).reason, "SHARE_PRICES_NOT_READABLE")
        alone = PostgresOperatorDashboardQueries(self.database)
        self.assertEqual(alone.share_price_board(as_of=fetched).reason, "SHARE_PRICES_NOT_CONNECTED")
        self.assertEqual(alone.share_price_chart(instrument_id=self.instrument.instrument_id, as_of=fetched).reason, "SHARE_PRICES_NOT_CONNECTED")

    def test_recorded_prices_do_not_replace_a_refused_stored_price(self) -> None:
        def unreadable():
            raise SharePricesUnavailable("SHARE_PRICES_NOT_READABLE")
        _, view = self.recorded(self.sealed_at, unreadable)
        self.assertEqual(view.market["reason"], "SHARE_PRICES_NOT_READABLE")
        _, view = self.recorded(self.sealed_at, unreadable, registry=ProviderCapabilityRegistryV1.of([cap(quota=None)]))
        self.assertEqual(view.market["reason"], "PROVIDER_CAPABILITY_BLOCKED")


if __name__ == "__main__":
    unittest.main()
