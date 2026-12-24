"""Regression coverage for SEC EDGAR company-facts -> PIT fundamentals period alignment.

Two defects were found when the first real filings (Apple 10-K, 2025/2026) were pushed through
the ingestion path; both made every ratio-engine input UNAVAILABLE:

1. every fact stored its own period metadata in ``dimensions`` (the engine treats any non-empty
   dimensions as a segment fact and ignores it), and a filing was handed every comparative /
   year-to-date / cover-page fact its accession reported, all under the filing's own period;
2. only six concepts were typed (the rest ``OTHER``), so the engine refused the statement type.

The pure tests pin the selection/standardization rules; the PostgreSQL test drives synthetic
payloads (shaped like real company-facts entries, including the 8-K entry with null fy/fp that
crashed the parser) through the real ingestion path and the real ratio engine. No network call.
"""

import os
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from trade_platform.fundamentals import StatementType
from trade_platform.fundamentals_ratio_engine_v1 import (
    CONCEPT_MAP,
    DurationClassV1,
    RatioStatusV1,
    ReasonV1,
    compute_ratio_set_v1,
)
from trade_platform.sec_edgar import (
    CONCEPT_STANDARDIZATION_VERSION,
    SecEdgarError,
    SecFilingHeader,
    SecResponseShapeError,
    SecXbrlFact,
    build_filing_fact,
    parse_company_facts_response,
    select_filing_period_facts,
    standardize_xbrl_fact,
)

FY26_ACCN = "0000999999-26-000026"
FY25_ACCN = "0000999999-25-000079"


def _header(accession: str, form: str, report: date) -> SecFilingHeader:
    return SecFilingHeader(
        accession_number=accession, form=form, filing_date=report, report_date=report,
        acceptance_date_time=datetime(2026, 10, 30, 14, 0, tzinfo=UTC),
        file_number=None, items=None, size=None, is_xbrl=True, is_inline_xbrl=True,
        primary_document=None, primary_doc_description=None,
    )


def _fact(concept: str, unit: str, value: str, end: date, start: date | None = None, *,
          accession: str = FY26_ACCN, form: str = "10-K", taxonomy: str = "us-gaap") -> SecXbrlFact:
    return SecXbrlFact(
        taxonomy=taxonomy, concept=concept, unit=unit, value=Decimal(value), start=start, end=end,
        accession_number=accession, fiscal_year=2026, fiscal_period="FY", form=form,
        filed=date(2026, 10, 30), frame=None,
    )


FY26_START, FY26_END = date(2025, 9, 28), date(2026, 9, 26)
FY25_START, FY25_END = date(2024, 9, 29), date(2025, 9, 27)


class ParserAdmissionTests(unittest.TestCase):
    def _payload(self, entries: list[dict[str, object]]) -> dict[str, object]:
        return {"facts": {"us-gaap": {"Assets": {"units": {"USD": entries}}}}}

    def test_unsupported_form_entry_with_null_fiscal_fields_is_skipped_not_fatal(self) -> None:
        entries = [
            {"end": "2013-09-28", "val": 1, "accn": "x", "fy": None, "fp": None, "form": "8-K",
             "filed": "2015-01-28", "frame": "CY2013Q3I"},
            {"end": "2026-09-26", "val": 2, "accn": FY26_ACCN, "fy": 2026, "fp": "FY", "form": "10-K",
             "filed": "2026-10-30"},
        ]
        facts = parse_company_facts_response(self._payload(entries))
        self.assertEqual([f.form for f in facts], ["10-K"])

    def test_supported_form_entry_with_null_fiscal_fields_still_fails_closed(self) -> None:
        entries = [{"end": "2026-09-26", "val": 2, "accn": FY26_ACCN, "fy": None, "fp": None,
                    "form": "10-K", "filed": "2026-10-30"}]
        with self.assertRaises(SecResponseShapeError):
            parse_company_facts_response(self._payload(entries))


class PeriodAlignmentTests(unittest.TestCase):
    def test_only_the_filings_own_period_is_admitted_and_start_is_read_from_facts(self) -> None:
        facts = (
            _fact("RevenueFromContractWithCustomerExcludingAssessedTax", "USD", "478", FY26_END, FY26_START),
            # comparative prior-year figure reported under the same accession: not this period
            _fact("RevenueFromContractWithCustomerExcludingAssessedTax", "USD", "416", FY25_END, FY25_START),
            # a quarter ending on the fiscal year end: not an annual-duration fact
            _fact("RevenueFromContractWithCustomerExcludingAssessedTax", "USD", "100", FY26_END,
                  date(2026, 6, 28)),
            _fact("Assets", "USD", "900", FY26_END),  # instant at the period end
            _fact("Assets", "USD", "800", FY25_END),  # prior-year instant (comparative)
            _fact("EntityCommonStockSharesOutstanding", "shares", "15", date(2026, 10, 23), taxonomy="dei"),
            _fact("Assets", "USD", "700", FY26_END, accession="0000999999-26-000099"),  # other accession
        )
        start, admitted = select_filing_period_facts(_header(FY26_ACCN, "10-K", FY26_END), facts)
        self.assertEqual(start, FY26_START)  # taken from the facts, not floor-inferred from the form
        self.assertEqual({(f.concept, f.value) for f in admitted},
                         {("RevenueFromContractWithCustomerExcludingAssessedTax", Decimal("478")),
                          ("Assets", Decimal("900"))})

    def test_quarterly_filing_excludes_year_to_date_durations_ending_the_same_day(self) -> None:
        q_end = date(2026, 6, 27)
        facts = (
            _fact("NetIncomeLoss", "USD", "25", q_end, date(2026, 3, 29), form="10-Q"),
            _fact("NetIncomeLoss", "USD", "80", q_end, date(2025, 9, 28), form="10-Q"),  # 9-month YTD
        )
        start, admitted = select_filing_period_facts(_header(FY26_ACCN, "10-Q", q_end), facts)
        self.assertEqual(start, date(2026, 3, 29))
        self.assertEqual([f.value for f in admitted], [Decimal("25")])

    def test_exact_duplicate_listings_collapse_but_conflicting_values_are_kept_for_the_engine(self) -> None:
        a = _fact("NetIncomeLoss", "USD", "5", FY26_END, FY26_START)
        b = _fact("NetIncomeLoss", "USD", "6", FY26_END, FY26_START)
        _, admitted = select_filing_period_facts(_header(FY26_ACCN, "10-K", FY26_END), (a, a, b))
        self.assertEqual(sorted(f.value for f in admitted), [Decimal("5"), Decimal("6")])

    def test_no_duration_fact_means_start_is_refused_not_inferred(self) -> None:
        facts = (_fact("Assets", "USD", "900", FY26_END),)
        with self.assertRaises(SecEdgarError):
            select_filing_period_facts(_header(FY26_ACCN, "10-K", FY26_END), facts)

    def test_disagreeing_starts_are_refused(self) -> None:
        facts = (
            _fact("NetIncomeLoss", "USD", "5", FY26_END, FY26_START),
            _fact("OperatingIncomeLoss", "USD", "7", FY26_END, date(2025, 9, 29)),
        )
        with self.assertRaises(SecEdgarError):
            select_filing_period_facts(_header(FY26_ACCN, "10-K", FY26_END), facts)

    def test_nothing_in_period_means_nothing_to_ingest(self) -> None:
        facts = (_fact("NetIncomeLoss", "USD", "5", FY25_END, FY25_START),)
        self.assertEqual(select_filing_period_facts(_header(FY26_ACCN, "10-K", FY26_END), facts), (None, ()))


class StatementMappingTests(unittest.TestCase):
    def test_every_engine_input_is_typed_the_way_the_engine_requires(self) -> None:
        unit_for = {"MONETARY": "USD", "SHARES": "shares", "PER_SHARE": "USD/shares"}
        for item, spec in CONCEPT_MAP.items():
            for namespace, concept in spec.concepts:
                fact = _fact(concept, unit_for[spec.unit.value], "1", FY26_END, FY26_START if spec.flow else None,
                             taxonomy=namespace)
                statement_type, metric, value, version = standardize_xbrl_fact(fact)
                self.assertEqual(statement_type, spec.statement, (item, concept))
                self.assertEqual(metric, item.value.lower())
                self.assertEqual(value, Decimal("1"))
                self.assertEqual(version, CONCEPT_STANDARDIZATION_VERSION)

    def test_all_four_statement_families_are_covered(self) -> None:
        covered = {standardize_xbrl_fact(_fact(c, "USD", "1", FY26_END, FY26_START))[0]
                   for c in ("NetIncomeLoss", "AssetsCurrent", "NetCashProvidedByUsedInOperatingActivities")}
        self.assertEqual(covered, {StatementType.INCOME_STATEMENT, StatementType.BALANCE_SHEET,
                                   StatementType.CASH_FLOW})
        eps = standardize_xbrl_fact(_fact("EarningsPerShareDiluted", "USD/shares", "1", FY26_END, FY26_START))
        self.assertEqual(eps[:2], (StatementType.INCOME_STATEMENT, "eps_diluted"))
        shares = standardize_xbrl_fact(
            _fact("WeightedAverageNumberOfSharesOutstandingBasic", "shares", "1", FY26_END, FY26_START))
        self.assertEqual(shares[:2], (StatementType.INCOME_STATEMENT, "weighted_shares_basic"))

    def test_unit_that_contradicts_concept_semantics_is_not_standardized(self) -> None:
        for concept, unit in (("NetIncomeLoss", "shares"), ("EarningsPerShareDiluted", "USD"),
                              ("WeightedAverageNumberOfSharesOutstandingBasic", "USD"),
                              ("Assets", "USD"), ("AssetsCurrent", "pure")):
            result = standardize_xbrl_fact(_fact(concept, unit, "1", FY26_END, FY26_START))
            self.assertEqual(result, (StatementType.OTHER, None, None, None), (concept, unit))

    def test_cover_page_dei_facts_are_not_standardized(self) -> None:
        fact = _fact("EntityCommonStockSharesOutstanding", "shares", "1", date(2026, 10, 23), taxonomy="dei")
        self.assertEqual(standardize_xbrl_fact(fact), (StatementType.OTHER, None, None, None))
        balance_sheet = _fact("CommonStockSharesOutstanding", "shares", "1", FY26_END)
        self.assertEqual(standardize_xbrl_fact(balance_sheet)[:2], (StatementType.OTHER, "shares_outstanding"))

    def test_built_fact_keeps_period_out_of_dimensions_and_types_per_share_currency(self) -> None:
        built = build_filing_fact(_fact("EarningsPerShareDiluted", "USD/shares", "7.5", FY26_END, FY26_START),
                                  uuid4())
        self.assertEqual(built.dimensions, {})
        self.assertEqual((built.unit, built.currency), ("USD/shares", "USD"))
        shares = build_filing_fact(
            _fact("WeightedAverageNumberOfSharesOutstandingBasic", "shares", "2", FY26_END, FY26_START), uuid4())
        self.assertIsNone(shares.currency)


def _synthetic_companyfacts() -> dict[str, object]:
    def entry(end: str, val: object, accn: str, form: str, start: str | None = None,
              fy: object = 2026, fp: object = "FY") -> dict[str, object]:
        row: dict[str, object] = {"end": end, "val": val, "accn": accn, "fy": fy, "fp": fp, "form": form,
                                  "filed": "2026-10-30" if accn == FY26_ACCN else "2025-10-31"}
        if start:
            row["start"] = start
        return row

    s26, e26, s25, e25 = "2025-09-28", "2026-09-26", "2024-09-29", "2025-09-27"
    rev = "RevenueFromContractWithCustomerExcludingAssessedTax"
    return {"facts": {
        "us-gaap": {
            rev: {"units": {"USD": [
                entry(e26, 478_834_000_000, FY26_ACCN, "10-K", s26),
                # FY2026 10-K restates FY2025 revenue as a comparative; must NOT alter FY2025's period
                entry(e25, 999_000_000_000, FY26_ACCN, "10-K", s25),
                entry(e26, 111_000_000_000, FY26_ACCN, "10-K", "2026-06-28"),
                entry(e25, 416_161_000_000, FY25_ACCN, "10-K", s25, 2025),
            ]}},
            "GrossProfit": {"units": {"USD": [entry(e26, 228_000_000_000, FY26_ACCN, "10-K", s26)]}},
            "OperatingIncomeLoss": {"units": {"USD": [
                entry(e26, 158_063_000_000, FY26_ACCN, "10-K", s26),
                entry(e25, 133_050_000_000, FY25_ACCN, "10-K", s25, 2025)]}},
            "NetIncomeLoss": {"units": {"USD": [entry(e26, 120_000_000_000, FY26_ACCN, "10-K", s26)]}},
            "AssetsCurrent": {"units": {"USD": [entry(e26, 160_000_000_000, FY26_ACCN, "10-K")]}},
            "LiabilitiesCurrent": {"units": {"USD": [entry(e26, 140_000_000_000, FY26_ACCN, "10-K")]}},
            "StockholdersEquity": {"units": {"USD": [entry(e26, 70_000_000_000, FY26_ACCN, "10-K")]}},
            "EarningsPerShareDiluted": {"units": {"USD/shares": [entry(e26, "8.00", FY26_ACCN, "10-K", s26)]}},
            "WeightedAverageNumberOfSharesOutstandingBasic": {"units": {"shares": [
                entry(e26, 15_000_000_000, FY26_ACCN, "10-K", s26)]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
                entry(e26, 145_097_000_000, FY26_ACCN, "10-K", s26)]}},
            "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
                entry(e26, 9_041_000_000, FY26_ACCN, "10-K", s26)]}},
            "Assets": {"units": {"USD": [
                {"end": "2013-09-28", "val": 1, "accn": "0001193125-15-023732", "fy": None, "fp": None,
                 "form": "8-K", "filed": "2015-01-28", "frame": "CY2013Q3I"},
            ]}},
        },
        "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
            entry("2026-10-23", 15_000_000_000, FY26_ACCN, "10-K")]}}},
    }}


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class RealPipelineEngineTests(unittest.TestCase):
    """Synthetic company-facts through the real ingest + PIT store + ratio engine."""

    def test_ingested_filings_feed_the_engine_with_correct_period_and_pit_selection(self) -> None:
        from alembic import command
        from alembic.config import Config

        from trade_platform.audit import SQLiteAuditStore
        from trade_platform.persistence import PostgresDatabase
        from trade_platform.pit_fundamentals import (
            AuthorizedFilingSource,
            PostgresPitFundamentalStore,
        )
        from trade_platform.professional_instruments import (
            AssetClass,
            InstrumentType,
            LifecycleStatus,
            PostgresProfessionalInstrumentMaster,
            ProfessionalCalendarError,
            ProfessionalInstrument,
            RepresentationKind,
            SessionType,
            standard_calendars,
        )
        from trade_platform.sec_edgar import ingest_filing_from_company_facts

        dsn = os.environ["POSTGRES_TEST_DSN"]
        config = Config("alembic.ini")
        config.set_main_option("sqlalchemy.url", dsn.replace("postgresql://", "postgresql+psycopg://", 1))
        command.upgrade(config, "head")
        database = PostgresDatabase(dsn)
        master = PostgresProfessionalInstrumentMaster(database)
        store = PostgresPitFundamentalStore(database)
        registered = datetime(2023, 1, 1, tzinfo=UTC)
        instrument_id = f"SECALIGN:XNAS:{uuid4().hex[:8].upper()}"
        master.register(ProfessionalInstrument(
            instrument_id=instrument_id, asset_class=AssetClass.EQUITY,
            instrument_type=InstrumentType.COMMON_STOCK, exchange_name="XNAS", venue="XNAS", mic="XNAS",
            canonical_symbol="ZALIGN", listing_date=date(2000, 1, 1), base_currency="USD",
            quote_currency="USD", settlement_currency="USD", contract_multiplier=Decimal(1),
            contract_size=Decimal(1), tick_size=Decimal("0.01"), lot_size=Decimal(1), price_precision=2,
            quantity_precision=0, trading_timezone="America/New_York", market_session_type=SessionType.US_EQUITY,
            representation_kind=RepresentationKind.DIRECT, registered_at=registered,
            lifecycle_status=LifecycleStatus.ACTIVE,
        ))
        for calendar, sessions in standard_calendars(registered):
            try:
                master.add_calendar(calendar)
            except ProfessionalCalendarError:
                pass
            for session in sessions:
                try:
                    master.add_weekly_session(session)
                except ProfessionalCalendarError:
                    pass
        source = AuthorizedFilingSource("SEC_EDGAR", f"align-test-{uuid4().hex[:8]}", "test-authorization://sec-align", registered,
                                        registered)
        store.register_source(source)
        audit = SQLiteAuditStore(":memory:")

        all_facts = parse_company_facts_response(_synthetic_companyfacts())
        self.assertFalse(any(f.form == "8-K" for f in all_facts))  # the null-fy 8-K entry did not crash parsing
        ingested_at = datetime(2026, 12, 1, tzinfo=UTC)
        filings = {}
        for accession, form, report, accepted in (
            (FY25_ACCN, "10-K", FY25_END, datetime(2025, 10, 31, 14, 0, tzinfo=UTC)),
            (FY26_ACCN, "10-K", FY26_END, datetime(2026, 10, 30, 14, 0, tzinfo=UTC)),
        ):
            header = SecFilingHeader(
                accession_number=accession, form=form, filing_date=accepted.date(), report_date=report,
                acceptance_date_time=accepted, file_number=None, items=None, size=None, is_xbrl=True,
                is_inline_xbrl=True, primary_document=None, primary_doc_description=None)
            filings[accession] = ingest_filing_from_company_facts(
                store, master, audit, source_id=source.source_id, instrument_id=instrument_id, venue="XNAS",
                filing_header=header, facts_for_this_accession=tuple(f for f in all_facts
                                                                     if f.accession_number == accession),
                companyfacts_response_hash="a" * 64,
                companyfacts_source_uri="https://data.sec.gov/api/xbrl/companyfacts/CIK0000999999.json",
                ingested_at=ingested_at)
        fy26, fy25 = filings[FY26_ACCN], filings[FY25_ACCN]
        assert fy26 is not None and fy25 is not None
        # real intervals taken from the facts, not floor-inferred from the form
        self.assertEqual((fy26.reporting_period_start, fy26.reporting_period_end), (FY26_START, FY26_END))
        self.assertEqual((fy25.reporting_period_start, fy25.reporting_period_end), (FY25_START, FY25_END))

        def ratios(period_end: date, as_of: datetime):  # type: ignore[no-untyped-def]
            visible = store.available_point_in_time(instrument_id, as_of, ingested_at)
            return compute_ratio_set_v1(
                visible, instrument_id=instrument_id, period_end=period_end,
                duration_class=DurationClassV1.ANNUAL, effective_at=as_of, known_at=ingested_at)

        latest = ratios(FY26_END, fy26.research_available_at)
        growth = latest.get("revenue_growth_yoy")
        self.assertEqual(growth.status, RatioStatusV1.AVAILABLE)
        # FY2025 base is the FY2025 filing's own 416.161B, not the 999B comparative inside the FY2026 filing
        self.assertAlmostEqual(float(growth.value), 478_834_000_000 / 416_161_000_000 - 1, places=7)
        self.assertEqual(latest.get("operating_margin").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("net_margin").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("gross_margin").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("current_ratio").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("roe_annual_ending_equity").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("eps_diluted_reported").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("free_cash_flow").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(latest.get("free_cash_flow").value, Decimal("136056000000"))
        # price-dependent ratios stay unavailable without verified market evidence
        for ratio_id in ("pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual"):
            result = latest.get(ratio_id)
            self.assertEqual(result.status, RatioStatusV1.UNAVAILABLE)
            self.assertIn(ReasonV1.MARKET_INPUT_MISSING, result.reasons)

        # point-in-time: before the FY2026 10-K is available, FY2026 is absent and FY2025 is intact
        before = ratios(FY26_END, fy26.research_available_at.replace(year=2026, month=10, day=29))
        self.assertEqual(before.get("revenue_growth_yoy").status, RatioStatusV1.UNAVAILABLE)
        fy25_set = ratios(FY25_END, fy26.research_available_at)
        revenue_input = next(i for i in fy25_set.get("operating_margin").inputs if str(i.line_item) == "REVENUE")
        self.assertEqual(revenue_input.value, Decimal("416161000000"))
        # the FY2025 filing never carries the FY2026 comparative or quarter values
        fy25_revenue_facts = [
            item for item in store.available_point_in_time(instrument_id, fy26.research_available_at, ingested_at)
            if item.filing.filing_id == FY25_ACCN and item.fact.concept.startswith("RevenueFromContract")
        ]
        self.assertEqual([i.fact.as_reported_value for i in fy25_revenue_facts], [Decimal("416161000000.000000000000")])
        self.assertTrue(all(i.fact.dimensions == {} for i in fy25_revenue_facts))


if __name__ == "__main__":
    unittest.main()
