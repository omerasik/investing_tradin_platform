"""SEC EDGAR PIT fundamentals/filings authority. Module 3G.1f.2.

SEC EDGAR (data.sec.gov) is a free, zero-cost, no-API-key official U.S.
government source. This module registers it through the existing
``AuthorizedFilingSource``/``PostgresPitFundamentalStore`` authority in
``trade_platform.pit_fundamentals`` -- it never introduces a parallel
fundamentals store.

Scope is deliberately bounded to what Module 3G.1f.2 authorizes: company
identity + filing headers via the submissions API, structured facts via the
XBRL company-facts API, for 10-K/10-Q filings and their amendments. 8-K
filing headers are parsed (``select_supported_filings`` includes "8-K"), but
this module's fact-ingestion path only accepts 10-K/10-Q/amendments --
8-K therefore remains header/metadata-only, never claimed as fully ingested.
Form 3/4/5 insider ownership and 13F institutional holdings are explicitly
out of scope (reserved for a future Module 3G.1f.2b) and this module parses
neither.

Two platform-derived policies are used, each versioned and never presented
as an SEC-provided fact:

- ``RESEARCH_AVAILABILITY_POLICY_VERSION`` (``compute_research_available_at``):
  SEC's own documentation states there is no timestamp for the exact moment a
  filing becomes available on sec.gov, and that a submission accepted at/after
  5:30pm ET (or on a non-business day) is not disseminated until the next
  business day. This computes a conservative ``research_available_at`` that is
  never earlier than the real ``accepted_at``, using the existing professional
  market-calendar authority (``PostgresProfessionalInstrumentMaster.is_open``)
  only to determine which calendar days are real trading days -- the 5:30pm ET
  cutoff and the 9:30am ET reopening anchor are fixed, documented constants of
  the policy itself, not calendar facts.
- ``AMENDMENT_LINEAGE_POLICY_VERSION`` (``PostgresPitFundamentalStore
  .latest_revision_for_reporting_period``): amendment-vs-original matching by
  (source, instrument, form family ignoring "/A", reporting period) is a
  platform-derived lineage-matching policy, not an SEC-asserted link between
  accession numbers.

Provenance: the database keeps a SHA-256 of each HTTP response body plus its source
URI, never the body itself. ``trade_platform.sec_fundamentals_refresh_v1`` keeps the
exact bytes in a local archive named by that hash, so its runs can be replayed; a
filing stored by any other caller has only the hash and the URI.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as time_of_day
from decimal import Decimal
from http.client import HTTPException
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID
from zoneinfo import ZoneInfo

from .audit import AuditStore
from .fundamentals import StatementType
from .fundamentals_ratio_engine_v1 import CONCEPT_MAP, DurationClassV1, _duration_class, _Unit
from .pit_fundamentals import (
    FilingFact,
    FundamentalFiling,
    PostgresPitFundamentalStore,
)
from .professional_instruments import (
    IdentifierMapping,
    IdentifierSourceKind,
    PostgresProfessionalInstrumentMaster,
)

SEC_SUBMISSIONS_URL_TEMPLATE = "https://data.sec.gov/submissions/CIK{cik10}.json"
SEC_COMPANYFACTS_URL_TEMPLATE = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"

#: Older filings of a company with many of them, in files the main response names.
SEC_OLDER_FILINGS_URL_TEMPLATE = "https://data.sec.gov/submissions/{name}"
_OLDER_FILE = re.compile(r"CIK(\d{10})-submissions-\d{3}\.json")

SEC_CIK_NAMESPACE = "SEC:CIK"

#: Forms whose *headers* this module parses from the submissions API.
SUPPORTED_HEADER_FORMS = frozenset({"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K"})
#: Forms whose *facts* this module will ingest into pit_fundamental_filings/facts.
#: 8-K is intentionally excluded here -- header-only, per this module's disclosed scope.
SUPPORTED_FACT_FORMS = frozenset({"10-K", "10-K/A", "10-Q", "10-Q/A"})

RESEARCH_AVAILABILITY_POLICY_VERSION = "sec-research-availability-v1"
AMENDMENT_LINEAGE_POLICY_VERSION = "sec-amendment-lineage-v1"
#: v2: statement typing is derived from the ratio engine's own ``CONCEPT_MAP`` (so the two
#: cannot drift) and is unit-aware. v1 typed six concepts and left everything else OTHER.
#: v3 to v5: the names added by ``us-gaap-concept-map-v2`` to ``-v4``. Stored facts keep the typing they were stored
#: with, so a database filled under an older version must be filled again from the archived responses to show the items that v3
#: and v4 added. The share count of v5 was always stored as OTHER, which is how the engine reads it.
CONCEPT_STANDARDIZATION_VERSION = "sec-us-gaap-standardization-v5"
#: Fact-to-filing period alignment: a fact is admitted to a filing only if it belongs to that
#: filing's own reporting period (see ``select_filing_period_facts``).
FACT_PERIOD_POLICY_VERSION = "sec-fact-period-alignment-v1"

_EASTERN = ZoneInfo("America/New_York")
#: SEC's own documented cutoff: submissions accepted at/after this local ET time
#: (or on a non-business day) are not disseminated until the next business day.
_SEC_AFTER_HOURS_CUTOFF_ET = time_of_day(17, 30)
#: Reg NMS core session open, America/New_York -- the conservative "next eligible
#: market session" anchor used when a filing must wait for the next business day.
_REGULAR_SESSION_OPEN_ET = time_of_day(9, 30)
_MAX_BUSINESS_DAY_SCAN_DAYS = 10

_CURRENCIES = frozenset({"USD", "EUR", "GBP", "JPY"})

#: Concept -> (statement_type, standardized_metric, expected unit kind), versioned by
#: ``CONCEPT_STANDARDIZATION_VERSION``. Derived from the ratio engine's ``CONCEPT_MAP`` so that
#: every input the engine can consume is typed the way the engine requires, plus two cash-flow
#: concepts that are standardized but not engine inputs. Concepts NOT listed here are still
#: captured faithfully (raw value, unit) with statement_type=OTHER and no standardized_metric --
#: never guessed. ``dei`` cover-page facts (e.g. shares outstanding) are deliberately not admitted:
#: their ``end`` is the cover date, not the reporting-period end, and the fact table has no column
#: to carry that date, so admitting them would silently re-date them.
_CONCEPT_STANDARDIZATION: dict[tuple[str, str], tuple[StatementType, str, _Unit]] = {
    key: (spec.statement, item.value.lower(), spec.unit)
    for item, spec in CONCEPT_MAP.items()
    for key in spec.concepts
}
_CONCEPT_STANDARDIZATION[("us-gaap", "PaymentsOfDividends")] = (
    StatementType.CASH_FLOW, "dividends_paid", _Unit.MONETARY)
_CONCEPT_STANDARDIZATION[("us-gaap", "PaymentsForRepurchaseOfCommonStock")] = (
    StatementType.CASH_FLOW, "share_repurchases", _Unit.MONETARY)


def _unit_matches(kind: _Unit, unit: str) -> bool:
    if kind is _Unit.MONETARY:
        return unit in _CURRENCIES
    if kind is _Unit.SHARES:
        return unit == "shares"
    return unit.endswith("/shares") and unit[: -len("/shares")] in _CURRENCIES


def _currency_of_unit(unit: str) -> str | None:
    if unit in _CURRENCIES:
        return unit
    if unit.endswith("/shares") and unit[: -len("/shares")] in _CURRENCIES:
        return unit[: -len("/shares")]
    return None


class SecEdgarError(ValueError):
    """Base error for the SEC EDGAR PIT fundamentals adapter."""


class SecUserAgentNotConfiguredError(SecEdgarError):
    """Raised when no SEC_USER_AGENT is configured before a real request."""


class SecRequestError(SecEdgarError):
    """Raised for a transport-level failure calling data.sec.gov."""


class SecRateLimitError(SecEdgarError):
    """Raised when data.sec.gov signals blocking/rate-limiting and retries are exhausted."""


class SecResponseShapeError(SecEdgarError):
    """Raised when a response does not match the documented submissions/companyfacts shape."""


class SecFilingOrderError(SecEdgarError):
    """Raised when a later filing for the same period is already stored.

    The revision number is the order of storage, so storing an original after its
    amendment would let the superseded figures win.
    """


class SecUnsupportedFormError(SecEdgarError):
    """Raised when asked to ingest facts for a form outside SUPPORTED_FACT_FORMS."""


class SecAccessionMismatchError(SecEdgarError):
    """Raised when supplied facts do not all belong to the filing header's own accession."""


def _validate_cik10(cik10: str) -> None:
    if len(cik10) != 10 or not cik10.isdigit():
        raise SecEdgarError(f"invalid_cik10:{cik10}")


@dataclass(frozen=True, slots=True)
class SecFilingHeader:
    accession_number: str
    form: str
    filing_date: date
    report_date: date | None
    acceptance_date_time: datetime
    file_number: str | None
    items: str | None
    size: int | None
    is_xbrl: bool
    is_inline_xbrl: bool
    primary_document: str | None
    primary_doc_description: str | None


@dataclass(frozen=True, slots=True)
class SecOlderFilingsFile:
    """A file holding older filings; ``filings`` of the main response is not the whole history."""

    name: str
    filing_from: date
    filing_to: date


@dataclass(frozen=True, slots=True)
class SecSubmissions:
    cik10: str
    entity_name: str
    tickers: tuple[str, ...]
    exchanges: tuple[str, ...]
    filings: tuple[SecFilingHeader, ...]
    older_files: tuple[SecOlderFilingsFile, ...] = ()
    #: The SEC's own name of the industry (SIC) as it is today; empty when it gives none.
    industry: str = ""


@dataclass(frozen=True, slots=True)
class SecXbrlFact:
    taxonomy: str
    concept: str
    unit: str
    value: Decimal
    start: date | None
    end: date
    accession_number: str
    fiscal_year: int
    fiscal_period: str
    form: str
    filed: date
    frame: str | None = None


def select_supported_filings(filings: tuple[SecFilingHeader, ...]) -> tuple[SecFilingHeader, ...]:
    return tuple(header for header in filings if header.form in SUPPORTED_HEADER_FORMS)


def parse_submissions_response(payload: dict[str, Any]) -> SecSubmissions:
    try:
        cik10 = str(payload["cik"]).zfill(10)
        entity_name = str(payload["name"])
        tickers = tuple(str(value) for value in payload.get("tickers", ()))
        exchanges = tuple(str(value) for value in payload.get("exchanges", ()))
        recent = payload["filings"]["recent"]
        older = tuple(
            SecOlderFilingsFile(str(item["name"]), date.fromisoformat(item["filingFrom"]), date.fromisoformat(item["filingTo"]))
            for item in payload["filings"].get("files", ())
        )
    except (KeyError, TypeError, ValueError) as error:
        raise SecResponseShapeError("sec_submissions_response_shape_unexpected") from error
    for item in older:
        named = _OLDER_FILE.fullmatch(item.name)
        if named is None or named.group(1) != cik10:
            raise SecResponseShapeError("sec_submissions_older_file_name_unexpected")
    return SecSubmissions(cik10, entity_name, tickers, exchanges, parse_filing_columns(recent), older, str(payload.get("sicDescription") or ""))


def parse_filing_columns(recent: dict[str, Any]) -> tuple[SecFilingHeader, ...]:
    """The filings of one block of parallel arrays: ``filings.recent``, or a whole older-filings file."""
    try:
        accession_numbers = recent["accessionNumber"]
        forms = recent["form"]
        filing_dates = recent["filingDate"]
        report_dates = recent["reportDate"]
        acceptance_date_times = recent["acceptanceDateTime"]
        file_numbers = recent.get("fileNumber", [None] * len(accession_numbers))
        items = recent.get("items", [None] * len(accession_numbers))
        sizes = recent.get("size", [None] * len(accession_numbers))
        is_xbrl_flags = recent.get("isXBRL", [0] * len(accession_numbers))
        is_inline_xbrl_flags = recent.get("isInlineXBRL", [0] * len(accession_numbers))
        primary_documents = recent.get("primaryDocument", [None] * len(accession_numbers))
        primary_doc_descriptions = recent.get("primaryDocDescription", [None] * len(accession_numbers))
    except (KeyError, TypeError) as error:
        raise SecResponseShapeError("sec_submissions_response_shape_unexpected") from error
    count = len(accession_numbers)
    parallel_lengths = {
        len(forms), len(filing_dates), len(report_dates), len(acceptance_date_times),
        len(file_numbers), len(items), len(sizes), len(is_xbrl_flags), len(is_inline_xbrl_flags),
        len(primary_documents), len(primary_doc_descriptions),
    }
    if parallel_lengths != {count}:
        raise SecResponseShapeError("sec_submissions_parallel_arrays_length_mismatch")
    headers = []
    for index in range(count):
        report_date_raw = report_dates[index]
        headers.append(
            SecFilingHeader(
                accession_number=str(accession_numbers[index]),
                form=str(forms[index]),
                filing_date=date.fromisoformat(str(filing_dates[index])),
                report_date=None if not report_date_raw else date.fromisoformat(str(report_date_raw)),
                acceptance_date_time=_parse_sec_datetime(str(acceptance_date_times[index])),
                file_number=None if file_numbers[index] is None else str(file_numbers[index]),
                items=None if items[index] is None else str(items[index]),
                size=None if sizes[index] is None else int(sizes[index]),
                is_xbrl=bool(is_xbrl_flags[index]),
                is_inline_xbrl=bool(is_inline_xbrl_flags[index]),
                primary_document=None if primary_documents[index] is None else str(primary_documents[index]),
                primary_doc_description=(
                    None if primary_doc_descriptions[index] is None else str(primary_doc_descriptions[index])
                ),
            )
        )
    return tuple(headers)


def _parse_sec_datetime(value: str) -> datetime:
    """SEC's acceptanceDateTime is documented as UTC ("Z"-suffixed or offset-naive-UTC)."""
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as error:
        raise SecResponseShapeError(f"sec_acceptance_date_time_unparseable:{value}") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_EASTERN)
    return parsed


def parse_company_facts_response(payload: dict[str, Any]) -> tuple[SecXbrlFact, ...]:
    try:
        taxonomies = payload["facts"]
    except (KeyError, TypeError) as error:
        raise SecResponseShapeError("sec_companyfacts_response_shape_unexpected") from error
    facts: list[SecXbrlFact] = []
    for taxonomy, concepts in taxonomies.items():
        if not isinstance(concepts, dict):
            raise SecResponseShapeError("sec_companyfacts_taxonomy_shape_unexpected")
        for concept, concept_body in concepts.items():
            units = concept_body.get("units", {}) if isinstance(concept_body, dict) else {}
            for unit, entries in units.items():
                for entry in entries:
                    # Real company-facts payloads also carry 8-K (and other) entries whose
                    # fy/fp are null. Only forms whose facts this module ingests are parsed;
                    # a supported-form entry that is malformed still fails closed below.
                    if isinstance(entry, dict) and entry.get("form") not in SUPPORTED_FACT_FORMS:
                        continue
                    try:
                        facts.append(
                            SecXbrlFact(
                                taxonomy=str(taxonomy),
                                concept=str(concept),
                                unit=str(unit),
                                value=Decimal(str(entry["val"])),
                                start=date.fromisoformat(entry["start"]) if entry.get("start") else None,
                                end=date.fromisoformat(entry["end"]),
                                accession_number=str(entry["accn"]),
                                fiscal_year=int(entry["fy"]),
                                fiscal_period=str(entry["fp"]),
                                form=str(entry["form"]),
                                filed=date.fromisoformat(entry["filed"]),
                                frame=entry.get("frame"),
                            )
                        )
                    except (KeyError, TypeError, ValueError) as error:
                        raise SecResponseShapeError(
                            f"sec_companyfacts_entry_shape_unexpected:{taxonomy}:{concept}"
                        ) from error
    return tuple(facts)


def decode_response(raw_body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw_body)
    except ValueError as error:
        raise SecResponseShapeError("sec_edgar_response_undecodable") from error
    if not isinstance(payload, dict):
        raise SecResponseShapeError("sec_edgar_response_not_an_object")
    return payload


class SecEdgarClient:
    """Fair-access, rate-limited HTTP client for data.sec.gov. No account, no API key.

    Never exceeds an internal safety ceiling stricter than SEC's documented 10
    requests/second (see ``min_request_interval_seconds``). 429/403/5xx responses
    fail closed with bounded exponential backoff, then raise rather than retry
    forever.
    """

    def __init__(
        self,
        *,
        user_agent: str | None = None,
        min_request_interval_seconds: float = 0.25,
        timeout_seconds: float = 10.0,
        max_retries: int = 3,
    ) -> None:
        resolved = user_agent if user_agent is not None else os.environ.get("SEC_USER_AGENT")
        if resolved is None or not resolved.strip():
            raise SecUserAgentNotConfiguredError("SEC_USER_AGENT_NOT_CONFIGURED")
        if min_request_interval_seconds < 0.1:
            raise SecEdgarError("sec_min_request_interval_below_safety_ceiling")
        self._user_agent = resolved.strip()
        self._min_request_interval_seconds = min_request_interval_seconds
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._last_request_monotonic: float | None = None

    def _throttle(self) -> None:
        if self._last_request_monotonic is not None:
            elapsed = time.monotonic() - self._last_request_monotonic
            remaining = self._min_request_interval_seconds - elapsed
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_monotonic = time.monotonic()

    def fetch(self, url: str) -> bytes:
        """The exact response body of a data.sec.gov URL."""
        if not url.startswith("https://data.sec.gov/"):
            raise SecEdgarError("sec_url_outside_data_sec_gov")
        attempt = 0
        while True:
            self._throttle()
            request = Request(
                url, headers={"User-Agent": self._user_agent, "Accept": "application/json"}
            )
            try:
                # The host is fixed by the check above.
                with urlopen(request, timeout=self._timeout_seconds) as response:  # nosec B310
                    body: bytes = response.read()
                return body
            except HTTPError as error:
                if error.code in (403, 429, 500, 502, 503, 504) and attempt < self._max_retries:
                    attempt += 1
                    time.sleep(min(2**attempt, 8))
                    continue
                raise SecRateLimitError(f"sec_edgar_request_failed:{error.code}") from error
            except (URLError, TimeoutError, ConnectionError, HTTPException) as error:
                raise SecRequestError("sec_edgar_request_failed") from error

    def _get_json(self, url: str) -> tuple[dict[str, Any], str]:
        raw_body = self.fetch(url)
        payload = decode_response(raw_body)
        return payload, hashlib.sha256(raw_body).hexdigest()

    def get_submissions(self, cik10: str) -> tuple[SecSubmissions, str]:
        _validate_cik10(cik10)
        payload, response_hash = self._get_json(SEC_SUBMISSIONS_URL_TEMPLATE.format(cik10=cik10))
        return parse_submissions_response(payload), response_hash

    def get_company_facts(self, cik10: str) -> tuple[tuple[SecXbrlFact, ...], str]:
        _validate_cik10(cik10)
        payload, response_hash = self._get_json(SEC_COMPANYFACTS_URL_TEMPLATE.format(cik10=cik10))
        return parse_company_facts_response(payload), response_hash


def register_sec_cik_mapping(
    master: PostgresProfessionalInstrumentMaster,
    *,
    instrument_id: str,
    cik10: str,
    captured_at: datetime,
    source_reference: str,
) -> IdentifierMapping:
    """Map a CIK to an *explicitly caller-chosen* instrument -- never inferred.

    A CIK identifies the SEC registrant/entity, not automatically every
    separately-traded security/share class it may issue; the caller (an
    onboarding script or operator action, not this function) is responsible
    for confirming that ``instrument_id`` is the correct security for
    ``cik10`` before calling this. Like OpenFIGI's FIGI, a CIK is permanent
    once assigned by SEC -- ``valid_until=None``, current-identity only, never
    a historical-lineage claim.
    """
    _validate_cik10(cik10)
    mapping = IdentifierMapping(
        instrument_id=instrument_id,
        source_kind=IdentifierSourceKind.STANDARD,
        namespace=SEC_CIK_NAMESPACE,
        value=cik10,
        valid_from=captured_at,
        valid_until=None,
        ingested_at=captured_at,
        source_reference=source_reference,
    )
    master.add_identifier_mapping(mapping)
    return mapping


class OpenDaysV1(Protocol):
    def is_open(self, venue: str, at: datetime, /, *, known_at: datetime) -> bool: ...


def _is_business_day(
    calendar_master: OpenDaysV1, venue: str, day: date, known_at: datetime,
) -> bool:
    noon = datetime.combine(day, time_of_day(12, 0), _EASTERN)
    return calendar_master.is_open(venue, noon, known_at=known_at)


def compute_research_available_at(
    accepted_at: datetime,
    *,
    venue: str,
    calendar_master: OpenDaysV1,
    known_at: datetime,
) -> datetime:
    """Conservative, versioned, platform-derived research-availability estimate.

    Never earlier than ``accepted_at``. Not an SEC-provided fact: SEC's own
    documentation states there is no timestamp for the exact moment a filing
    becomes available on sec.gov. If the filing was accepted on a business day
    at/before 5:30pm ET, it is treated as available at ``accepted_at`` itself;
    otherwise it is pushed to the next eligible market session's open (using
    the real calendar to skip weekends/holidays, but a fixed 9:30am ET as the
    reopening anchor -- a policy constant, not a calendar-sourced fact).
    """
    if accepted_at.tzinfo is None or accepted_at.utcoffset() is None:
        raise SecEdgarError("accepted_at_must_be_timezone_aware")
    local = accepted_at.astimezone(_EASTERN)
    if local.timetz().replace(tzinfo=None) <= _SEC_AFTER_HOURS_CUTOFF_ET and _is_business_day(
        calendar_master, venue, local.date(), known_at
    ):
        return accepted_at
    candidate = local.date() + timedelta(days=1)
    for _ in range(_MAX_BUSINESS_DAY_SCAN_DAYS):
        if _is_business_day(calendar_master, venue, candidate, known_at):
            return datetime.combine(candidate, _REGULAR_SESSION_OPEN_ET, _EASTERN)
        candidate += timedelta(days=1)
    raise SecEdgarError("research_availability_business_day_not_found")


def standardize_xbrl_fact(fact: SecXbrlFact) -> tuple[StatementType, str | None, Decimal | None, str | None]:
    """Explicit, versioned, unit-aware standardization (``CONCEPT_STANDARDIZATION_VERSION``).

    Unmapped concepts -- and mapped concepts reported in a unit the concept's semantics do not
    allow (e.g. a monetary concept in ``shares``) -- are NOT guessed: they return
    (OTHER, None, None, None), preserved as raw facts only.
    """
    mapped = _CONCEPT_STANDARDIZATION.get((fact.taxonomy, fact.concept))
    if mapped is None or not _unit_matches(mapped[2], fact.unit):
        return StatementType.OTHER, None, None, None
    return mapped[0], mapped[1], fact.value, CONCEPT_STANDARDIZATION_VERSION


def build_filing_fact(fact: SecXbrlFact, filing_record_id: UUID) -> FilingFact:
    statement_type, standardized_metric, standardized_value, standardization_version = (
        standardize_xbrl_fact(fact)
    )
    return FilingFact(
        filing_record_id=filing_record_id,
        taxonomy_namespace=fact.taxonomy,
        concept=fact.concept,
        statement_type=statement_type,
        as_reported_value=fact.value,
        unit=fact.unit,
        currency=_currency_of_unit(fact.unit),
        standardized_metric=standardized_metric,
        standardized_value=standardized_value,
        standardization_version=standardization_version,
        # companyfacts carries only consolidated (undimensioned) facts, and ``select_filing_period_facts``
        # admits only facts whose interval IS the filing's own reporting period, so the period lives
        # on the filing row and ``dimensions`` stays empty (non-empty means a segment/axis fact).
        dimensions={},
    )


def select_filing_period_facts(
    filing_header: SecFilingHeader, facts: tuple[SecXbrlFact, ...],
) -> tuple[date | None, tuple[SecXbrlFact, ...]]:
    """Facts that belong to ``filing_header``'s own reporting period, and that period's start.

    A company-facts entry carries the accession of the filing that *reported* it, and a 10-K/10-Q
    also reports comparative figures (prior year, prior quarter, year-to-date) under its own
    accession. Those must not be attached to this filing's period. A fact is admitted only if:

    - its accession is this filing's and its form matches the header's form;
    - it ends on the filing's ``report_date``;
    - it is an instant (no start), or a duration whose length is the filing form's own class
      (annual for 10-K family, quarter for 10-Q family -- the ratio engine's own bounds), so
      year-to-date and prior-period durations ending on the same date are excluded.

    The period start is **taken from the admitted duration facts**, never inferred from the form.
    Facts that disagree on the start are refused, as is a filing with admitted facts but no
    duration fact to read the start from. Comparatives are not lost: each belongs to the earlier
    filing that reported that period as its own. A later restatement of a comparative is not
    captured here (it needs a per-fact period the fact table cannot hold); a restated period is
    admitted through its own amendment filing and the existing revision lineage.
    ``dei`` cover-page facts are not admitted (see ``_CONCEPT_STANDARDIZATION``).
    """
    if filing_header.report_date is None:
        raise SecEdgarError(f"filing_missing_report_date:{filing_header.accession_number}")
    wanted_class = DurationClassV1.ANNUAL if filing_header.form.startswith("10-K") else DurationClassV1.QUARTER
    admitted: list[SecXbrlFact] = []
    seen: set[tuple[object, ...]] = set()
    for fact in facts:
        if fact.accession_number != filing_header.accession_number or fact.form != filing_header.form:
            continue
        if fact.taxonomy == "dei" or fact.end != filing_header.report_date:
            continue
        if fact.start is not None and _duration_class(fact.start, fact.end) is not wanted_class:
            continue
        key = (fact.taxonomy, fact.concept, fact.unit, fact.start, fact.end, fact.value)
        if key in seen:
            continue  # exact duplicate listing of the same fact
        seen.add(key)
        admitted.append(fact)
    if not admitted:
        return None, ()
    starts = {fact.start for fact in admitted if fact.start is not None}
    if not starts:
        raise SecEdgarError(f"filing_period_start_not_derivable:{filing_header.accession_number}")
    if len(starts) > 1:
        raise SecEdgarError(f"filing_period_start_ambiguous:{filing_header.accession_number}")
    fiscal = {(fact.fiscal_year, fact.fiscal_period) for fact in admitted}
    if len(fiscal) > 1:
        raise SecEdgarError(f"filing_fiscal_period_ambiguous:{filing_header.accession_number}")
    return next(iter(starts)), tuple(admitted)


def ingest_filing_from_company_facts(
    fundamental_store: PostgresPitFundamentalStore,
    calendar_master: PostgresProfessionalInstrumentMaster,
    audit_store: AuditStore,
    *,
    source_id: UUID,
    instrument_id: str,
    venue: str,
    filing_header: SecFilingHeader,
    facts_for_this_accession: tuple[SecXbrlFact, ...],
    companyfacts_response_hash: str,
    companyfacts_source_uri: str,
    ingested_at: datetime,
) -> FundamentalFiling | None:
    """Ingest one filing's facts, idempotently, preserving amendment lineage.

    Returns the persisted (or already-existing) ``FundamentalFiling``, or
    ``None`` if ``facts_for_this_accession`` is empty (nothing to ingest --
    not an error, since not every supported header form necessarily has
    matching XBRL facts in a given company-facts pull).

    Never overwrites an existing accession (checked via
    ``find_by_accession`` first: idempotent replay, not merely fail-safe).
    Never assigns a revision that would overwrite a different accession's
    row -- amendments get their own, later revision number via
    ``latest_revision_for_reporting_period``, and the original stays exactly
    as first ingested.
    """
    if filing_header.form not in SUPPORTED_FACT_FORMS:
        raise SecUnsupportedFormError(f"unsupported_fact_form:{filing_header.form}")
    if any(fact.accession_number != filing_header.accession_number for fact in facts_for_this_accession):
        raise SecAccessionMismatchError(
            f"fact_accession_mismatch:{filing_header.accession_number}"
        )
    if any(fact.form != filing_header.form for fact in facts_for_this_accession):
        raise SecAccessionMismatchError(f"fact_form_mismatch:{filing_header.accession_number}")
    reporting_period_start, own_period_facts = select_filing_period_facts(
        filing_header, facts_for_this_accession
    )
    if not own_period_facts or reporting_period_start is None:
        return None

    existing = fundamental_store.find_by_accession(source_id, filing_header.accession_number)
    if existing is not None:
        return existing

    reporting_period_end = filing_header.report_date
    assert reporting_period_end is not None  # nosec B101 - select_filing_period_facts refused None
    fiscal_year = own_period_facts[0].fiscal_year
    fiscal_period = own_period_facts[0].fiscal_period

    latest_accepted_at = fundamental_store.latest_accepted_at_for_reporting_period(
        source_id, instrument_id, filing_header.form, reporting_period_end
    )
    if latest_accepted_at is not None and latest_accepted_at > filing_header.acceptance_date_time:
        raise SecFilingOrderError(f"later_filing_already_stored:{filing_header.accession_number}")
    prior_revision = fundamental_store.latest_revision_for_reporting_period(
        source_id, instrument_id, filing_header.form, reporting_period_end
    )
    revision = 0 if prior_revision is None else prior_revision + 1

    research_available_at = compute_research_available_at(
        filing_header.acceptance_date_time, venue=venue, calendar_master=calendar_master, known_at=ingested_at,
    )
    filing = FundamentalFiling(
        source_id=source_id,
        instrument_id=instrument_id,
        filing_id=filing_header.accession_number,
        form_type=filing_header.form,
        # The submissions API's `filingDate` is date-only (no time-of-day), and SEC's
        # documented after-hours rule means a late-evening acceptance can carry an
        # earlier calendar date than the assigned filing_date -- combining filing_date
        # with midnight would then land AFTER acceptance_date_time and fail this
        # dataclass's ordering invariant. `acceptance_date_time` is the only sub-day
        # timestamp SEC actually gives us, so it is used honestly for both fields
        # rather than fabricating a distinct "filed" instant we don't have evidence for.
        filing_at=filing_header.acceptance_date_time,
        accepted_at=filing_header.acceptance_date_time,
        reporting_period_start=reporting_period_start,
        reporting_period_end=reporting_period_end,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        revision=revision,
        ingested_at=ingested_at,
        provenance_uri=companyfacts_source_uri,
        raw_payload_sha256=companyfacts_response_hash,
        research_available_at=research_available_at,
        availability_policy_version=RESEARCH_AVAILABILITY_POLICY_VERSION,
    )
    facts = tuple(build_filing_fact(fact, filing.filing_record_id) for fact in own_period_facts)
    fundamental_store.ingest(filing, facts)
    audit_store.append(
        event_type="sec_edgar_filing_ingested",
        actor="sec_edgar_ingestion",
        payload={
            "instrument_id": instrument_id,
            "source_id": str(source_id),
            "accession_number": filing_header.accession_number,
            "form": filing_header.form,
            "revision": revision,
            "amendment_lineage_policy_version": AMENDMENT_LINEAGE_POLICY_VERSION,
            "availability_policy_version": RESEARCH_AVAILABILITY_POLICY_VERSION,
            "companyfacts_response_content_hash": companyfacts_response_hash,
            "companyfacts_source_uri": companyfacts_source_uri,
            "fact_count": len(facts),
            "fact_period_policy_version": FACT_PERIOD_POLICY_VERSION,
            "concept_standardization_version": CONCEPT_STANDARDIZATION_VERSION,
            "facts_offered": len(facts_for_this_accession),
            "ingested_at": ingested_at.isoformat(),
        },
    )
    return filing
