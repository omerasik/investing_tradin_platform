"""Refresh the stored SEC filings of a fixed company list. ``RESEARCH_ONLY``.

One run fetches, for every company of the list, its filing index and its reported facts from data.sec.gov and
stores the 10-K and 10-Q filings (and their amendments) that are not stored yet, through the existing authority in
``sec_edgar`` and ``pit_fundamentals``. No formula, concept map or availability rule is defined here.

* **Plan by default.** Without a database the run reports what it would store and writes nothing but the archive.
* **Every filing has an outcome.** Stored now, stored before, or not stored with a reason. None is dropped silently.
* **The company number is checked, not trusted.** A CIK is accepted only when SEC itself lists the symbol on the
  expected exchange. Otherwise that company is refused and the others continue.
* **The whole requested period is read.** For a company with many filings SEC's main response covers only months;
  the older files it names are read back to ``min_filing_date``.
* **Exact bytes are kept.** Each response is archived under its SHA-256. A run can be replayed from the archive
  without network access, and an equal ``evidence_sha256`` shows that the same filings and facts came out.
* **Time.** ``ingested_at`` is the real time of the run, never the filing date. Exchange holidays are computed from
  the published NYSE rules, so a filing accepted in the evening before a holiday becomes visible after it.
* A refusal by SEC (403 or 429) ends the run: the remaining companies are reported as not attempted.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol
from uuid import NAMESPACE_URL, uuid4, uuid5

from .audit import AuditStore
from .domain import AssetClass
from .nyse_calendar_v1 import FIRST_YEAR_V1, nyse_holidays_v1, nyse_session_days_v1
from .persistence import PersistenceError, PostgresDatabase
from .pit_fundamentals import (
    AuthorizedFilingSource,
    AvailableFilingFact,
    FundamentalFiling,
    PitFundamentalError,
    PostgresPitFundamentalStore,
)
from .professional_instruments import (
    CalendarException,
    CalendarExceptionType,
    InstrumentMasterError,
    InstrumentResolutionError,
    InstrumentType,
    PostgresProfessionalInstrumentMaster,
    ProfessionalInstrument,
    RepresentationKind,
    SessionType,
    standard_calendars,
)
from .sec_edgar import (
    RESEARCH_AVAILABILITY_POLICY_VERSION,
    SEC_CIK_NAMESPACE,
    SEC_COMPANYFACTS_URL_TEMPLATE,
    SEC_OLDER_FILINGS_URL_TEMPLATE,
    SEC_SUBMISSIONS_URL_TEMPLATE,
    SUPPORTED_FACT_FORMS,
    SecEdgarError,
    SecFilingHeader,
    SecRateLimitError,
    SecSubmissions,
    SecXbrlFact,
    build_filing_fact,
    compute_research_available_at,
    decode_response,
    ingest_filing_from_company_facts,
    parse_company_facts_response,
    parse_filing_columns,
    parse_submissions_response,
    register_sec_cik_mapping,
    select_filing_period_facts,
)
from .strategy_lab_study_v1 import identity_hash_v1

LIST_SCHEMA: Final = "sec-company-list-v1"
RECEIPT_SCHEMA: Final = "sec-fundamentals-refresh-receipt-v1"
PROVIDER: Final = "SEC_EDGAR"
TERMS_VERSION: Final = "sec-fair-access"
#: The screener refuses a larger universe, so a longer list could not be shown.
MAX_COMPANIES: Final = 100
#: A company needing more older files than this is refused rather than read in part.
MAX_OLDER_FILES: Final = 150
_VENUE_OF_EXCHANGE: Final = {"Nasdaq": "XNAS", "NYSE": "XNYS"}
HOLIDAY_SOURCE: Final = "computed://nyse-rule-7.2-holidays-v1"


class SecRefreshError(ValueError):
    """The list, archive or one company cannot be used as given."""


# -- company list ----------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompanyV1:
    symbol: str
    venue: str
    cik10: str
    listing_date: date


@dataclass(frozen=True, slots=True)
class CompanyListV1:
    min_filing_date: date
    companies: tuple[CompanyV1, ...]
    sha256: str


def parse_company_list_v1(body: bytes) -> CompanyListV1:
    try:
        raw = json.loads(body)
        if raw["schema"] != LIST_SCHEMA:
            raise SecRefreshError("company_list_schema_unexpected")
        start = date.fromisoformat(raw["min_filing_date"])
        companies = tuple(
            CompanyV1(str(c["symbol"]), str(c["venue"]), str(c["cik"]), date.fromisoformat(c["listing_date"]))
            for c in raw["companies"])
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, SecRefreshError):
            raise
        raise SecRefreshError("company_list_unreadable") from error
    if not 1 <= len(companies) <= MAX_COMPANIES:
        raise SecRefreshError("company_list_size_out_of_bounds")
    if start.year < FIRST_YEAR_V1:
        raise SecRefreshError("min_filing_date_before_known_holidays")
    for company in companies:
        if company.venue not in _VENUE_OF_EXCHANGE.values() or not company.symbol.isupper():
            raise SecRefreshError(f"company_list_entry_invalid:{company.symbol}")
        if len(company.cik10) != 10 or not company.cik10.isdigit():
            raise SecRefreshError(f"company_list_cik_invalid:{company.symbol}")
    for values in ([c.symbol for c in companies], [c.cik10 for c in companies]):
        repeated = [v for v, n in Counter(values).items() if n > 1]
        if repeated:
            raise SecRefreshError(f"company_list_duplicate:{repeated[0]}")
    return CompanyListV1(start, companies, hashlib.sha256(body).hexdigest())


# -- archive and fetching ------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FetchedV1:
    url: str
    body: bytes
    sha256: str


class FetcherV1(Protocol):
    def get(self, url: str) -> FetchedV1: ...


class ResponseArchiveV1:
    """Exact response bodies, compressed, one file per SHA-256. A file is never overwritten."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, sha256: str) -> Path:
        if len(sha256) != 64 or set(sha256) - set("0123456789abcdef"):
            raise SecRefreshError("archive_hash_invalid")
        return self._root / sha256[:2] / f"{sha256}.json.gz"

    def put(self, body: bytes) -> str:
        digest = hashlib.sha256(body).hexdigest()
        path = self._path(digest)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_name(f"{path.name}.{uuid4().hex}.partial")
            partial.write_bytes(gzip.compress(body, mtime=0))
            os.replace(partial, path)
        return digest

    def get(self, sha256: str) -> bytes:
        try:
            body = gzip.decompress(self._path(sha256).read_bytes())
        except (OSError, EOFError) as error:
            raise SecRefreshError(f"archive_entry_unreadable:{sha256[:12]}") from error
        if hashlib.sha256(body).hexdigest() != sha256:
            raise SecRefreshError(f"archive_entry_altered:{sha256[:12]}")
        return body


class _Client(Protocol):
    def fetch(self, url: str) -> bytes: ...


class LiveFetcherV1:
    def __init__(self, client: _Client, archive: ResponseArchiveV1) -> None:
        self._client, self._archive = client, archive

    def get(self, url: str) -> FetchedV1:
        body = self._client.fetch(url)
        return FetchedV1(url, body, self._archive.put(body))


class ReplayFetcherV1:
    """Serves the responses a former receipt names, from the archive. Never uses the network."""

    def __init__(self, receipt: Mapping[str, Any], archive: ResponseArchiveV1) -> None:
        if receipt.get("schema") != RECEIPT_SCHEMA:
            raise SecRefreshError("replay_receipt_schema_unexpected")
        self._archive = archive
        self._sha = {url: sha for c in receipt["companies"] for url, sha in c.get("responses", {}).items()}

    def get(self, url: str) -> FetchedV1:
        if url not in self._sha:
            raise SecRefreshError("replay_response_not_in_receipt")
        return FetchedV1(url, self._archive.get(self._sha[url]), self._sha[url])


# -- one company ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompanyEvidenceV1:
    submissions: SecSubmissions
    headers: tuple[SecFilingHeader, ...]
    facts: Mapping[str, tuple[SecXbrlFact, ...]]
    facts_sha256: str
    facts_url: str
    responses: Mapping[str, str]


def _check_identity(company: CompanyV1, submissions: SecSubmissions) -> None:
    if submissions.cik10 != company.cik10:
        raise SecRefreshError("sec_response_is_for_another_company")
    listed = dict(zip(submissions.tickers, submissions.exchanges, strict=False))
    symbol = company.symbol.replace(".", "-")  # the SEC writes the class of a share so: BRK-B
    if symbol not in listed:
        raise SecRefreshError("sec_does_not_list_this_symbol_for_the_company")
    if _VENUE_OF_EXCHANGE.get(listed[symbol]) != company.venue:
        raise SecRefreshError("sec_lists_this_symbol_on_another_exchange")


def read_company_v1(company: CompanyV1, min_filing_date: date, fetcher: FetcherV1) -> CompanyEvidenceV1:
    """Everything SEC reports for the company's periodic filings since ``min_filing_date``."""
    index = fetcher.get(SEC_SUBMISSIONS_URL_TEMPLATE.format(cik10=company.cik10))
    submissions = parse_submissions_response(decode_response(index.body))
    _check_identity(company, submissions)
    responses = {index.url: index.sha256}
    filings = list(submissions.filings)
    needed = [f for f in submissions.older_files if f.filing_to >= min_filing_date]
    if len(needed) > MAX_OLDER_FILES:
        raise SecRefreshError("too_many_older_filing_files")
    for older in needed:
        part = fetcher.get(SEC_OLDER_FILINGS_URL_TEMPLATE.format(name=older.name))
        responses[part.url] = part.sha256
        filings.extend(parse_filing_columns(decode_response(part.body)))
    # A filing can move between files while they are read; one accession is one filing.
    unique = {
        f.accession_number: f for f in filings if f.form in SUPPORTED_FACT_FORMS and f.filing_date >= min_filing_date}
    reported = fetcher.get(SEC_COMPANYFACTS_URL_TEMPLATE.format(cik10=company.cik10))
    responses[reported.url] = reported.sha256
    payload = decode_response(reported.body)
    if str(payload.get("cik", "")).zfill(10) != company.cik10:
        raise SecRefreshError("sec_response_is_for_another_company")
    facts: dict[str, list[SecXbrlFact]] = {accession: [] for accession in unique}
    for fact in parse_company_facts_response(payload):
        if fact.accession_number in facts:
            facts[fact.accession_number].append(fact)
    headers = tuple(sorted(unique.values(), key=lambda h: (h.acceptance_date_time, h.accession_number)))
    return CompanyEvidenceV1(submissions, headers, {k: tuple(v) for k, v in facts.items()},
                             reported.sha256, reported.url, responses)


def _own_facts(
    header: SecFilingHeader, facts: tuple[SecXbrlFact, ...],
) -> tuple[str | None, date | None, tuple[SecXbrlFact, ...]]:
    """Why the filing cannot be stored (or None), its period start, and the facts of its own period."""
    if not facts:
        return "NO_FACTS_PUBLISHED_BY_SEC", None, ()
    if any(f.form != header.form for f in facts):
        return "FORM_OF_FACTS_DIFFERS_FROM_FILING", None, ()
    try:
        start, own = select_filing_period_facts(header, facts)
    except SecEdgarError as error:
        return str(error).split(":")[0].upper(), None, ()
    return (None if own else "NO_FACTS_FOR_ITS_OWN_PERIOD"), start, own


def _filing_evidence(header: SecFilingHeader, start: date | None, own: Sequence[SecXbrlFact]) -> dict[str, Any]:
    return {
        "accession": header.accession_number, "form": header.form,
        "accepted_at": header.acceptance_date_time.astimezone(UTC).isoformat(),
        "period": [str(start), str(header.report_date)],
        "facts": sorted([f.taxonomy, f.concept, f.unit, str(f.start), format(f.value, "f")] for f in own),
    }


class _ExchangeDaysV1:
    """The sessions of the exchanges by their own rules, for :func:`filed_facts_v1`, which has no database."""

    def is_open(self, _venue: str, at: datetime, *, known_at: datetime) -> bool:
        day = at.date()  # the caller asks at noon in New York
        return bool(nyse_session_days_v1(day, day))


def filed_facts_v1(
    company: CompanyV1, evidence: CompanyEvidenceV1, *, instrument_id: str, known_at: datetime,
) -> tuple[tuple[AvailableFilingFact, ...], tuple[tuple[str, str], ...]]:
    """The filings of one company as :class:`RefreshTargetV1` would store them, without a database, and what was left out and why.

    The same functions choose the facts of a filing's own period and the moment from which research may know them. ``known_at``
    is when the answers were read from SEC.
    """
    found: list[AvailableFilingFact] = []
    left_out: list[tuple[str, str]] = []
    revisions: Counter[tuple[str, date]] = Counter()
    for header in evidence.headers:  # in the order of acceptance
        reason, start, own = _own_facts(header, evidence.facts[header.accession_number])
        if reason is not None or start is None or header.report_date is None:
            left_out.append((header.accession_number, reason or "NO_FACTS_FOR_ITS_OWN_PERIOD"))
            continue
        accepted, period = header.acceptance_date_time, (header.form, header.report_date)
        filing = FundamentalFiling(
            source_id=uuid5(NAMESPACE_URL, f"{PROVIDER}:{TERMS_VERSION}"), instrument_id=instrument_id, filing_id=header.accession_number,
            form_type=header.form, filing_at=accepted, accepted_at=accepted, reporting_period_start=start,
            reporting_period_end=header.report_date, fiscal_year=own[0].fiscal_year, fiscal_period=own[0].fiscal_period,
            revision=revisions[period], ingested_at=known_at, provenance_uri=evidence.facts_url, raw_payload_sha256=evidence.facts_sha256,
            research_available_at=compute_research_available_at(
                accepted, venue=company.venue, calendar_master=_ExchangeDaysV1(), known_at=known_at),
            availability_policy_version=RESEARCH_AVAILABILITY_POLICY_VERSION,
            filing_record_id=uuid5(NAMESPACE_URL, f"{PROVIDER}:{header.accession_number}"))
        filing.validate()
        revisions[period] += 1
        found.extend(AvailableFilingFact(filing, build_filing_fact(fact, filing.filing_record_id)) for fact in own)
    return tuple(found), tuple(left_out)


# -- database side ---------------------------------------------------------------------------------------------------


class RefreshTargetV1:
    """The stores one run writes to, and the reference rows a filing needs before it can be stored."""

    def __init__(
        self, database: PostgresDatabase, audit: AuditStore, *, authorization_reference: str, started_at: datetime,
    ) -> None:
        self._database, self._audit = database, audit
        self._master = PostgresProfessionalInstrumentMaster(database)
        self._store = PostgresPitFundamentalStore(database)
        self._authorization, self._started_at = authorization_reference, started_at

    def prepare(self, first_year: int) -> None:
        source_id = self._store.find_source_id(PROVIDER, TERMS_VERSION)
        if source_id is None:
            source = AuthorizedFilingSource(
                PROVIDER, TERMS_VERSION, self._authorization, self._started_at, self._started_at)
            self._store.register_source(source)
            source_id = source.source_id
        self._source_id = source_id
        for calendar, sessions in standard_calendars(self._started_at):
            if calendar.venue not in _VENUE_OF_EXCHANGE.values():
                continue
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT calendar_id FROM professional_calendar_definitions WHERE venue=%s", (calendar.venue,))
                known = [row[0] for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT session_date FROM professional_calendar_exceptions WHERE calendar_id=ANY(%s)", (known,))
                recorded = {row[0] for row in cursor.fetchall()}
            if len(known) > 1:
                raise SecRefreshError(f"more_than_one_calendar:{calendar.venue}")
            if not known:
                self._master.add_calendar(calendar)
                for session in sessions:
                    self._master.add_weekly_session(session)
            calendar_id = known[0] if known else calendar.calendar_id
            for year in range(first_year, self._started_at.year + 2):
                for day in sorted(nyse_holidays_v1(year) - recorded):
                    self._master.add_calendar_exception(CalendarException(
                        calendar_id, day, CalendarExceptionType.HOLIDAY, self._started_at, HOLIDAY_SOURCE))

    def instrument_for(self, company: CompanyV1, now: datetime) -> str:
        """The registered instrument of the company, bound to its CIK; registers it when the master has none."""
        with self._database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT instrument_id FROM professional_instruments WHERE canonical_symbol=%s AND venue=%s "
                "AND asset_class='EQUITY'", (company.symbol, company.venue))
            found = [str(row[0]) for row in cursor.fetchall()]
        if len(found) > 1:
            raise SecRefreshError("more_than_one_registered_instrument_for_symbol")
        instrument_id = found[0] if found else f"US:{company.venue}:{company.symbol}"
        try:
            bound = self._master.resolve_identifier(SEC_CIK_NAMESPACE, company.cik10, now).instrument_id
        except InstrumentResolutionError:
            bound = None
        if bound is not None and bound != instrument_id:
            raise SecRefreshError("cik_is_bound_to_another_instrument")
        if not found:
            self._master.register(ProfessionalInstrument(
                instrument_id=instrument_id, asset_class=AssetClass.EQUITY, instrument_type=InstrumentType.COMMON_STOCK,
                exchange_name={"XNAS": "NASDAQ", "XNYS": "New York Stock Exchange"}[company.venue], venue=company.venue,
                mic=company.venue, canonical_symbol=company.symbol, listing_date=company.listing_date,
                base_currency="USD", quote_currency="USD", settlement_currency="USD", contract_multiplier=Decimal(1),
                contract_size=Decimal(1), tick_size=Decimal("0.01"), lot_size=Decimal(1), price_precision=2,
                quantity_precision=0, trading_timezone="America/New_York", market_session_type=SessionType.US_EQUITY,
                representation_kind=RepresentationKind.DIRECT, registered_at=self._started_at))
        if bound is None:
            register_sec_cik_mapping(
                self._master, instrument_id=instrument_id, cik10=company.cik10, captured_at=self._started_at,
                source_reference=SEC_SUBMISSIONS_URL_TEMPLATE.format(cik10=company.cik10))
        return instrument_id

    def is_stored(self, accession: str) -> bool:
        return self._store.find_by_accession(self._source_id, accession) is not None

    def store(self, company: CompanyV1, instrument_id: str, header: SecFilingHeader, evidence: CompanyEvidenceV1,
              now: datetime) -> None:
        ingest_filing_from_company_facts(
            self._store, self._master, self._audit, source_id=self._source_id, instrument_id=instrument_id,
            venue=company.venue, filing_header=header,
            facts_for_this_accession=evidence.facts[header.accession_number],
            companyfacts_response_hash=evidence.facts_sha256, companyfacts_source_uri=evidence.facts_url, ingested_at=now)


# -- the run -----------------------------------------------------------------------------------------------------------


def _refresh_company(
    company: CompanyV1, companies: CompanyListV1, fetcher: FetcherV1, target: RefreshTargetV1 | None,
    clock: Callable[[], datetime],
) -> dict[str, Any]:
    evidence = read_company_v1(company, companies.min_filing_date, fetcher)
    instrument_id = None if target is None else target.instrument_for(company, clock())
    outcomes: Counter[str] = Counter()
    not_stored: list[dict[str, str]] = []
    normalized = []
    for header in evidence.headers:
        reason, start, own = _own_facts(header, evidence.facts[header.accession_number])
        if reason is None:
            normalized.append(_filing_evidence(header, start, own))
            if target is None or instrument_id is None:
                outcomes["would_store"] += 1
                continue
            if target.is_stored(header.accession_number):
                outcomes["stored_before"] += 1
                continue
            try:
                target.store(company, instrument_id, header, evidence, clock())
                outcomes["stored_now"] += 1
                continue
            except (SecEdgarError, PitFundamentalError) as error:
                reason = str(error).split(":")[0].upper()
        outcomes["not_stored"] += 1
        not_stored.append({"accession": header.accession_number, "form": header.form,
                           "period_end": str(header.report_date), "reason": reason})
    return {
        "status": "OK", "entity_name": evidence.submissions.entity_name, "instrument_id": instrument_id,
        "filings": len(evidence.headers), **{k: outcomes[k] for k in ("would_store", "stored_now", "stored_before")},
        "not_stored": not_stored, "latest_period_end": max((n["period"][1] for n in normalized), default=None),
        "evidence_sha256": identity_hash_v1({"schema": RECEIPT_SCHEMA, "cik": company.cik10, "filings": normalized}),
        "responses": dict(evidence.responses),
    }


def _refused_by_sec(error: Exception) -> bool:
    return isinstance(error, SecRateLimitError) and str(error).rsplit(":", 1)[-1] in {"403", "429"}


def run_refresh_v1(
    companies: CompanyListV1, fetcher: FetcherV1, *, target: RefreshTargetV1 | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, Any]:
    """Refresh every company and return the receipt. ``target`` None plans only."""
    started = clock()
    if target is not None:
        target.prepare(companies.min_filing_date.year)
    rows: list[dict[str, Any]] = []
    stopped = False
    for company in companies.companies:
        row: dict[str, Any] = {"symbol": company.symbol, "cik": company.cik10}
        if stopped:
            row.update(status="NOT_ATTEMPTED", reason="SEC_REFUSED_AN_EARLIER_REQUEST")
        else:
            try:
                row.update(_refresh_company(company, companies, fetcher, target, clock))
            except (SecRefreshError, SecEdgarError, PitFundamentalError, InstrumentMasterError, PersistenceError) as error:
                row.update(status="FAILED", reason=str(error)[:200])
                stopped = _refused_by_sec(error)
        rows.append(row)
    states = Counter(str(row["status"]) for row in rows)
    return {
        "schema": RECEIPT_SCHEMA, "company_list_sha256": companies.sha256, "written": target is not None,
        "min_filing_date": companies.min_filing_date.isoformat(), "started_at": started.isoformat(),
        "finished_at": clock().isoformat(), "status": "OK" if states["OK"] == len(rows) else "INCOMPLETE",
        "company_counts": dict(states), "companies": rows,
    }


__all__ = [
    "LIST_SCHEMA",
    "RECEIPT_SCHEMA",
    "CompanyListV1",
    "CompanyV1",
    "LiveFetcherV1",
    "RefreshTargetV1",
    "ReplayFetcherV1",
    "ResponseArchiveV1",
    "SecRefreshError",
    "filed_facts_v1",
    "parse_company_list_v1",
    "read_company_v1",
    "run_refresh_v1",
]
