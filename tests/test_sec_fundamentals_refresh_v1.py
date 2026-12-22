import copy
import json
import os
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from trade_platform.sec_edgar import SecRateLimitError, SecRequestError
from trade_platform.sec_fundamentals_refresh_v1 import (
    CompanyListV1,
    LiveFetcherV1,
    ReplayFetcherV1,
    ResponseArchiveV1,
    SecRefreshError,
    nyse_holidays_v1,
    parse_company_list_v1,
    run_refresh_v1,
)

ROOT = Path(__file__).resolve().parents[1]
#: Real responses, trimmed: two amended quarters, and a 10-K/A that repeats only the cover page.
REAL = json.loads((ROOT / "tests/fixtures/sec_edgar_gamestop_2024.json").read_bytes())
CIK = "0001326380"
INDEX_URL = f"https://data.sec.gov/submissions/CIK{CIK}.json"
FACTS_URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json"
OLDER_URL = f"https://data.sec.gov/submissions/CIK{CIK}-submissions-001.json"


def company_list(*companies: dict[str, str], start: str = "2024-01-01") -> CompanyListV1:
    entries = companies or ({"symbol": "GME", "venue": "XNYS", "cik": CIK, "listing_date": "2002-02-13"},)
    return parse_company_list_v1(json.dumps(
        {"schema": "sec-company-list-v1", "min_filing_date": start, "companies": list(entries)}).encode())


class FakeClient:
    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses, self.requested = responses, list[str]()

    def fetch(self, url: str) -> bytes:
        self.requested.append(url)
        answer = self.responses[url]
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer).encode()


def real_responses() -> dict[str, Any]:
    return {INDEX_URL: copy.deepcopy(REAL["submissions"]), FACTS_URL: copy.deepcopy(REAL["companyfacts"])}


class CompanyListTests(unittest.TestCase):
    def test_the_shipped_list_is_valid(self) -> None:
        shipped = parse_company_list_v1((ROOT / "scripts/sec_companies.json").read_bytes())
        self.assertEqual(len(shipped.companies), 20)

    def test_unusable_lists_are_refused(self) -> None:
        good = {"symbol": "GME", "venue": "XNYS", "cik": CIK, "listing_date": "2002-02-13"}
        for bad in ({**good, "cik": "1326380"}, {**good, "venue": "XLON"}, {**good, "symbol": "gme"},
                    {**good, "listing_date": ""}, {k: v for k, v in good.items() if k != "listing_date"}):
            with self.subTest(bad), self.assertRaises(SecRefreshError):
                company_list(bad)
        with self.assertRaisesRegex(SecRefreshError, "duplicate"):
            company_list(good, {**good, "symbol": "GMX"})
        with self.assertRaisesRegex(SecRefreshError, "holidays"):
            company_list(start="2009-01-01")
        for body in (b"[]", b"{}", b"x", b'{"schema": "other"}'):
            with self.assertRaises(SecRefreshError):
                parse_company_list_v1(body)


class HolidayTests(unittest.TestCase):
    def test_matches_the_published_calendars(self) -> None:
        published = {
            2021: "01-01 01-18 02-15 04-02 05-31 07-05 09-06 11-25 12-24",  # Christmas on a Saturday
            2022: "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26",  # New Year's Day on a Saturday
            2023: "01-02 01-16 02-20 04-07 05-29 06-19 07-04 09-04 11-23 12-25",
            2024: "01-01 01-15 02-19 03-29 05-27 06-19 07-04 09-02 11-28 12-25",
            2025: "01-01 01-09 01-20 02-17 04-18 05-26 06-19 07-04 09-01 11-27 12-25",  # and a day of mourning
            2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
        }
        for year, days in published.items():
            with self.subTest(year):
                self.assertEqual({f"{d:%m-%d}" for d in nyse_holidays_v1(year)}, set(days.split()))

    def test_unknown_years_are_refused(self) -> None:
        with self.assertRaises(SecRefreshError):
            nyse_holidays_v1(2011)


class RefreshPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.archive = ResponseArchiveV1(self.root)

    def plan(self, responses: dict[str, Any], companies: CompanyListV1 | None = None) -> dict[str, Any]:
        self.client = FakeClient(responses)
        return run_refresh_v1(companies or company_list(), LiveFetcherV1(self.client, self.archive))

    def test_real_filings_each_have_an_outcome(self) -> None:
        receipt = self.plan(real_responses())
        row = receipt["companies"][0]
        self.assertEqual((receipt["status"], receipt["written"]), ("OK", False))
        self.assertEqual((row["filings"], row["would_store"], row["stored_now"]), (6, 5, 0))
        self.assertEqual(row["not_stored"], [{
            "accession": "0001326380-24-000016", "form": "10-K/A", "period_end": "2024-02-03",
            "reason": "NO_FACTS_FOR_ITS_OWN_PERIOD"}])
        self.assertEqual(row["latest_period_end"], "2024-08-03")

    def test_replay_gives_the_same_evidence_without_the_network(self) -> None:
        first = self.plan(real_responses())
        again = run_refresh_v1(company_list(), ReplayFetcherV1(json.loads(json.dumps(first)), self.archive))
        self.assertEqual(again["companies"], first["companies"])

    def test_evidence_changes_with_one_value(self) -> None:
        first = self.plan(real_responses())["companies"][0]["evidence_sha256"]
        changed = real_responses()
        changed[FACTS_URL]["facts"]["us-gaap"]["Assets"]["units"]["USD"][-1]["val"] += 1
        self.assertNotEqual(self.plan(changed)["companies"][0]["evidence_sha256"], first)

    def test_an_altered_archive_entry_is_refused(self) -> None:
        receipt = self.plan(real_responses())
        import gzip

        sha = receipt["companies"][0]["responses"][FACTS_URL]
        (self.root / sha[:2] / f"{sha}.json.gz").write_bytes(gzip.compress(b"{}"))
        replayed = run_refresh_v1(company_list(), ReplayFetcherV1(receipt, self.archive))
        self.assertEqual(replayed["companies"][0]["status"], "FAILED")
        self.assertIn("archive_entry_altered", replayed["companies"][0]["reason"])

    def test_the_company_number_must_belong_to_the_symbol(self) -> None:
        cases = (("tickers", ["XYZ"], "does_not_list"), ("tickers", [], "does_not_list"),
                 ("exchanges", ["Nasdaq"], "another_exchange"), ("exchanges", [None], "another_exchange"),
                 ("cik", "0000320193", "another_company"))
        for key, value, reason in cases:
            with self.subTest(key=key, value=value):
                responses = real_responses()
                responses[INDEX_URL][key] = value
                row = self.plan(responses)["companies"][0]
                self.assertEqual(row["status"], "FAILED")
                self.assertIn(reason, row["reason"])
                self.assertNotIn(FACTS_URL, self.client.requested)

    def test_facts_of_another_company_are_refused(self) -> None:
        responses = real_responses()
        responses[FACTS_URL]["cik"] = 320193
        self.assertIn("another_company", self.plan(responses)["companies"][0]["reason"])

    def split_history(self) -> dict[str, Any]:
        """The same filings, with all but the newest moved to an older file as SEC does for busy filers."""
        responses = real_responses()
        recent = responses[INDEX_URL]["filings"]["recent"]
        responses[OLDER_URL] = {k: v[1:] for k, v in recent.items()}
        responses[INDEX_URL]["filings"] = {
            "recent": {k: v[:1] for k, v in recent.items()},
            "files": [{"name": OLDER_URL.rsplit("/", 1)[1], "filingCount": 5, "filingFrom": "2024-03-26",
                       "filingTo": "2024-10-25"}]}
        return responses

    def test_older_files_complete_the_history(self) -> None:
        whole = self.plan(real_responses())["companies"][0]
        row = self.plan(self.split_history())["companies"][0]
        self.assertEqual((row["filings"], row["evidence_sha256"]), (6, whole["evidence_sha256"]))

    def test_older_files_before_the_start_are_not_read(self) -> None:
        self.plan(self.split_history(), company_list(start="2024-10-26"))
        self.assertNotIn(OLDER_URL, self.client.requested)

    def test_an_older_file_of_another_company_is_refused(self) -> None:
        responses = self.split_history()
        responses[INDEX_URL]["filings"]["files"][0]["name"] = "CIK0000320193-submissions-001.json"
        self.assertEqual(self.plan(responses)["companies"][0]["status"], "FAILED")

    def test_facts_under_another_form_are_reported(self) -> None:
        responses = real_responses()
        for entry in responses[FACTS_URL]["facts"]["us-gaap"]["Assets"]["units"]["USD"]:
            if entry["accn"] == "0001326380-24-000160":
                entry["form"] = "10-Q"
        reasons = {n["accession"]: n["reason"] for n in self.plan(responses)["companies"][0]["not_stored"]}
        self.assertEqual(reasons["0001326380-24-000160"], "FORM_OF_FACTS_DIFFERS_FROM_FILING")

    def two(self) -> CompanyListV1:
        return company_list(
            {"symbol": "AAPL", "venue": "XNAS", "cik": "0000320193", "listing_date": "1980-12-12"},
            {"symbol": "GME", "venue": "XNYS", "cik": CIK, "listing_date": "2002-02-13"})

    def test_one_failure_does_not_stop_the_others(self) -> None:
        responses = {**real_responses(), "https://data.sec.gov/submissions/CIK0000320193.json": SecRequestError("down")}
        receipt = self.plan(responses, self.two())
        self.assertEqual([r["status"] for r in receipt["companies"]], ["FAILED", "OK"])
        self.assertEqual(receipt["status"], "INCOMPLETE")

    def test_a_refusal_by_sec_stops_the_run(self) -> None:
        for code in ("403", "429"):
            responses = {**real_responses(), "https://data.sec.gov/submissions/CIK0000320193.json":
                         SecRateLimitError(f"sec_edgar_request_failed:{code}")}
            receipt = self.plan(responses, self.two())
            self.assertEqual([r["status"] for r in receipt["companies"]], ["FAILED", "NOT_ATTEMPTED"])
            self.assertEqual(len(self.client.requested), 1)


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class RefreshPostgresTests(unittest.TestCase):
    """The database is shared by the suite, so the real filings appear under symbols and numbers of their own.

    Runs use the real clock: another test may have recorded the shared exchange calendar moments ago.
    """

    def setUp(self) -> None:
        from alembic import command
        from alembic.config import Config

        from trade_platform.persistence import PostgresDatabase

        config = Config("alembic.ini")
        config.set_main_option("sqlalchemy.url", os.environ["POSTGRES_TEST_DSN"].replace(
            "postgresql://", "postgresql+psycopg://", 1))
        command.upgrade(config, "head")
        self.database = PostgresDatabase(os.environ["POSTGRES_TEST_DSN"])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.archive = ResponseArchiveV1(Path(directory.name))
        self.record_shared_calendars()
        unique = uuid4()
        self.symbol, self.number = f"ZZSEC{unique.hex[:8].upper()}", str(unique.int)[-10:]

    def record_shared_calendars(self) -> None:
        """Record the exchange calendars as known long ago, as the other tests do: whoever comes first decides."""
        from trade_platform.professional_instruments import (
            PostgresProfessionalInstrumentMaster,
            ProfessionalCalendarError,
            standard_calendars,
        )

        master = PostgresProfessionalInstrumentMaster(self.database)
        for calendar, sessions in standard_calendars(datetime(2023, 1, 1, tzinfo=UTC)):
            try:
                master.add_calendar(calendar)
            except ProfessionalCalendarError:
                continue
            for session in sessions:
                master.add_weekly_session(session)

    def run_for(self, symbol: str, number: str, keep: tuple[str, ...] | None, at: datetime) -> dict[str, Any]:
        from trade_platform.audit import SQLiteAuditStore
        from trade_platform.sec_fundamentals_refresh_v1 import RefreshTargetV1

        responses = json.loads(json.dumps(real_responses()).replace(CIK, number))
        index = responses[INDEX_URL.replace(CIK, number)]
        index.update(cik=number, tickers=[symbol])
        # Accession numbers are unique per source, and this source is shared.
        text = json.dumps(responses).replace("0001326380-24-", f"{number}-24-")
        responses = json.loads(text)
        responses[FACTS_URL.replace(CIK, number)]["cik"] = int(number)
        if keep is not None:
            recent = responses[INDEX_URL.replace(CIK, number)]["filings"]["recent"]
            chosen = [i for i, a in enumerate(recent["accessionNumber"]) if a[-3:] in keep]
            for column, values in recent.items():
                recent[column] = [values[i] for i in chosen]
        companies = company_list({"symbol": symbol, "venue": "XNYS", "cik": number, "listing_date": "2002-02-13"})
        target = RefreshTargetV1(self.database, SQLiteAuditStore(":memory:"), authorization_reference="test://sec-refresh",
                                 started_at=at)
        return run_refresh_v1(companies, LiveFetcherV1(FakeClient(responses), self.archive), target=target,
                              clock=lambda: at + timedelta(seconds=1))

    def test_store_repeat_and_amendment(self) -> None:
        from trade_platform.pit_fundamentals import PostgresPitFundamentalStore

        at = datetime.now(UTC)
        first = self.run_for(self.symbol, self.number, None, at)["companies"][0]
        self.assertEqual((first["status"], first["stored_now"], len(first["not_stored"])), ("OK", 5, 1), first)
        again = self.run_for(self.symbol, self.number, None, at + timedelta(seconds=5))["companies"][0]
        self.assertEqual((again["stored_now"], again["stored_before"]), (0, 5))
        self.assertEqual(again["evidence_sha256"], first["evidence_sha256"])

        store, instrument = PostgresPitFundamentalStore(self.database), first["instrument_id"]
        known = at + timedelta(seconds=10)
        original_accepted = datetime(2024, 9, 10, 20, 29, 22, tzinfo=UTC)
        amended_accepted = datetime(2024, 10, 25, 20, 52, 57, tzinfo=UTC)

        def second_quarter(effective: datetime, when: datetime) -> list[tuple[str, int, Decimal]]:
            return [(f.filing.form_type, f.filing.revision, f.fact.as_reported_value)
                    for f in store.available_point_in_time(instrument, effective, when, standardized_metric="net_income")
                    if f.filing.reporting_period_end == date(2024, 8, 3)]

        self.assertEqual(second_quarter(original_accepted - timedelta(seconds=1), known), [])
        self.assertEqual(second_quarter(original_accepted, known), [("10-Q", 0, Decimal(14800000))])
        self.assertEqual(second_quarter(amended_accepted - timedelta(seconds=1), known)[0][:2], ("10-Q", 0))
        self.assertEqual(second_quarter(amended_accepted, known)[0][:2], ("10-Q/A", 1))
        # The platform did not know any of this before the run.
        self.assertEqual(second_quarter(amended_accepted, at - timedelta(days=1)), [])

    def test_an_original_after_its_amendment_is_refused(self) -> None:
        at = datetime.now(UTC)
        self.run_for(self.symbol, self.number, ("160",), at)
        late = self.run_for(self.symbol, self.number, ("109", "160"), at + timedelta(seconds=5))["companies"][0]
        self.assertEqual((late["stored_now"], late["stored_before"]), (0, 1))
        self.assertEqual([n["reason"] for n in late["not_stored"]], ["LATER_FILING_ALREADY_STORED"])

    def test_a_number_bound_to_another_instrument_is_refused(self) -> None:
        at = datetime.now(UTC)
        self.run_for(self.symbol, self.number, ("012",), at)
        row = self.run_for(self.symbol + "B", self.number, ("012",), at + timedelta(seconds=5))["companies"][0]
        self.assertEqual((row["status"], row["reason"]), ("FAILED", "cik_is_bound_to_another_instrument"))

    def test_evening_filing_before_a_holiday_waits_for_the_next_session(self) -> None:
        from trade_platform.professional_instruments import PostgresProfessionalInstrumentMaster
        from trade_platform.sec_edgar import compute_research_available_at

        at = datetime.now(UTC)
        self.run_for(self.symbol, self.number, ("012",), at)
        accepted = datetime(2024, 3, 28, 22, 0, tzinfo=UTC)  # Thursday 18:00 in New York; Good Friday follows
        visible = compute_research_available_at(
            accepted, venue="XNYS", calendar_master=PostgresProfessionalInstrumentMaster(self.database),
            known_at=at + timedelta(seconds=1))
        self.assertEqual(visible.astimezone(UTC), datetime(2024, 4, 1, 13, 30, tzinfo=UTC))


if __name__ == "__main__":
    unittest.main()
