"""Configuration-driven, plan-by-default provider ingestion into a LOCAL disposable PostgreSQL.

``RESEARCH_ONLY``. Reproduces the Apple valuation pilot with the existing evidence infrastructure
(instrument master and calendars, point-in-time fundamentals, historical market-data pipeline,
provider capability gate) and without any hand-set rights.

Safety properties, each covered by tests:

* **Plan by default.** Nothing is written unless ``execute`` is true.
* **Rights gate.** The capability is built only through ``provider_rights_basis_v1``: storage is
  ``ALLOWED`` solely from a provider grant verified against its document. An owner determination is
  recorded in the receipt as ``is_provider_granted_right: false`` and never changes a right. If the
  capability is ``BLOCKED`` for ``PERSISTED_EVIDENCE`` the run ends ``BLOCKED_RIGHTS`` *before any
  database connection is opened*.
* **Local database only.** The DSN comes from a named environment variable and its host must be
  loopback; anything else is refused.
* **Credentials.** A live Alpha Vantage run reads its key from a named environment variable into a
  ``SecretValue``; it is redacted from every receipt, error and diagnostic.
* **Timing.** Bars are stamped with the calendar's real session close (early closes and holidays from
  declared evidence), partial/future bars cannot be stored, and the as-of chain is verified.
* **Fixture mode** reads saved provider response files and makes no network call.

Config (``provider-ingestion-config-v1`` JSON; file paths are relative to the config and may not escape it)::

    provider_id, dataset_name, authorization_reference (who authorised the acquisition, not a provider right)
    instrument {instrument_id, symbol, venue, mic?, listing_date?}
    acquisition {mode: "fixture", ingested_at, daily_file, splits_file}
             or {mode: "live", api_key_env: NAME_OF_ENV_VAR}            # Alpha Vantage only, <= 2 requests
    calendar {holidays: [date], early_closes: {date: "HH:MM"}}           # declared session evidence (New York time)
    capability {evidence {url, retrieved_at, sha256}, quota_per_day, history_start?, currency?,
                provider_grant? {document {url, retrieved_at, sha256}, document_file, storage_clause, no_deletion_clause?}}
    owner_determination? {reference, statement, determined_at}          # recorded only; grants nothing
    sec? {cik10, min_filing_date, mode?: "live", submissions_file, companyfacts_file}
    database {dsn_env}                                                   # loopback host required
    execute                                                              # also needs --execute on the command line

Without a verifiable ``provider_grant`` the capability stays ``UNVERIFIED`` for storage and persistence is
refused; that is the correct outcome for Alpha Vantage, whose terms were read as silent on storage.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlparse

from .alpha_vantage_ingestion_v1 import (
    AlphaVantageClientV1,
    FixtureSessionCalendarV1,
    IngestionRefusalError,
    parse_daily_response_v1,
    parse_splits_response_v1,
    time_bars_v1,
    verify_as_of_chain_v1,
)
from .provider_capability_v1 import AdjustmentV1 as AdjV1
from .provider_capability_v1 import (
    CoverageV1,
    EvidenceRefV1,
    ProviderCapabilityRegistryV1,
    PurposeV1,
    QuotaV1,
    SemanticsOriginV1,
    SemanticsV1,
    TimestampConventionV1,
    assess_capability_v1,
)
from .provider_redaction_v1 import SecretConfigurationError, SecretValue, redact_text, redact_value
from .provider_rights_basis_v1 import (
    OwnerDeterminationV1,
    ProviderGrantV1,
    RightsBasisError,
    build_capability_v1,
)

SCHEMA: Final = "provider-ingestion-config-v1"
RECEIPT_SCHEMA: Final = "provider-ingestion-receipt-v1"
LOCAL_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "::1"})
LIVE_PROVIDERS: Final = frozenset({"alpha-vantage"})
MAX_LIVE_REQUESTS: Final = 2
NORMALIZER: Final = "us-equity-normalizer-v1"


class IngestionConfigError(ValueError):
    pass


def _dt(value: object, name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        raise IngestionConfigError(f"{name}_not_iso_datetime") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise IngestionConfigError(f"{name}_must_be_timezone_aware")
    return parsed.astimezone(UTC)


def _req(mapping: Mapping[str, Any], key: str, where: str) -> Any:
    if key not in mapping or mapping[key] in (None, ""):
        raise IngestionConfigError(f"{where}.{key}_required")
    return mapping[key]


@dataclass(frozen=True, slots=True)
class IngestionConfigV1:
    raw: Mapping[str, Any]
    base_dir: Path

    @classmethod
    def load(cls, path: Path) -> IngestionConfigV1:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise IngestionConfigError("config_unreadable") from None
        if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
            raise IngestionConfigError("config_schema_mismatch")
        # Credentials are never accepted by value: only the NAME of an environment variable.
        blob = json.dumps(raw).lower()
        for forbidden in ('"apikey"', '"api_key"', '"password"', '"secret"', '"token"'):
            if forbidden in blob:
                raise IngestionConfigError("config_must_not_contain_credential_values")
        return cls(raw, path.resolve().parent)

    def file(self, relative: str) -> bytes:
        target = (self.base_dir / relative).resolve()
        if self.base_dir not in target.parents and target != self.base_dir:
            raise IngestionConfigError("config_file_outside_config_directory")
        try:
            return target.read_bytes()
        except OSError:
            raise IngestionConfigError(f"config_file_unreadable:{relative}") from None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.raw, sort_keys=True).encode()).hexdigest()


def _calendar(raw: Mapping[str, Any]) -> FixtureSessionCalendarV1:
    cal = raw.get("calendar") or {}
    early = {date.fromisoformat(k): time.fromisoformat(v) for k, v in (cal.get("early_closes") or {}).items()}
    return FixtureSessionCalendarV1(
        holidays=frozenset(date.fromisoformat(d) for d in (cal.get("holidays") or [])), early_closes=early)


def _owner(raw: Mapping[str, Any]) -> OwnerDeterminationV1 | None:
    owner = raw.get("owner_determination")
    if not owner:
        return None
    return OwnerDeterminationV1(str(_req(owner, "reference", "owner_determination")),
                                str(_req(owner, "statement", "owner_determination")),
                                _dt(_req(owner, "determined_at", "owner_determination"), "owner_determination.determined_at"))


def _local_dsn(environ: Mapping[str, str], name: str) -> str:
    dsn = environ.get(name, "")
    if not dsn or urlparse(dsn).hostname not in LOCAL_HOSTS:
        raise IngestionConfigError("database_must_be_a_local_disposable_postgres")
    return dsn


def capability_from_config_v1(config: IngestionConfigV1) -> tuple[Any, Any, EvidenceRefV1]:
    """The capability the runner will assess, built only from a verified provider grant (or none)."""
    raw = config.raw
    provider, dataset = str(_req(raw, "provider_id", "config")), str(_req(raw, "dataset_name", "config"))
    inst = _req(raw, "instrument", "config")
    venue = str(inst["venue"])
    cap = _req(raw, "capability", "config")
    ev = _req(cap, "evidence", "capability")
    evidence = EvidenceRefV1(str(ev["url"]), _dt(ev["retrieved_at"], "capability.evidence.retrieved_at"), str(ev["sha256"]))
    grant = None
    grant_bytes = None
    if cap.get("provider_grant"):
        g = cap["provider_grant"]
        gev = g["document"]
        grant = ProviderGrantV1(EvidenceRefV1(str(gev["url"]), _dt(gev["retrieved_at"], "grant.retrieved_at"), str(gev["sha256"])),
                                str(g["storage_clause"]), g.get("no_deletion_clause"))
        grant_bytes = config.file(g["document_file"])
    capability, basis = build_capability_v1(
        provider_id=provider, endpoint_id=dataset, schema_id=str(cap.get("schema_id", "ohlcv-1d")),
        coverage=CoverageV1(("equity",), date.fromisoformat(cap["history_start"]) if cap.get("history_start") else None, None),
        plan_required=str(cap.get("plan_required", "free")), quota=QuotaV1("request", per_day=int(cap["quota_per_day"])),
        semantics=SemanticsV1(AdjV1.RAW, TimestampConventionV1.BAR_CLOSE, str(cap.get("currency", "USD")),
                              str(inst.get("mic", venue)), SemanticsOriginV1.PUBLISHED),
        evidence=evidence, grant=grant, grant_document=grant_bytes)
    return capability, basis, evidence


def run_ingestion_v1(
    config: IngestionConfigV1, *, environ: Mapping[str, str], now: Callable[[], datetime] = lambda: datetime.now(UTC),
    client_factory: Callable[[SecretValue], AlphaVantageClientV1] | None = None,
    database_factory: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Run (or plan) one ingestion and return a redacted, hash-bearing receipt."""
    raw = config.raw
    secrets: tuple[SecretValue, ...] = ()
    receipt: dict[str, Any] = {"schema": RECEIPT_SCHEMA, "config_sha256": config.sha256, "status": "PLANNED", "persisted": False}
    try:
        provider = str(_req(raw, "provider_id", "config"))
        dataset = str(_req(raw, "dataset_name", "config"))
        inst = _req(raw, "instrument", "config")
        symbol, instrument_id = str(inst["symbol"]), str(inst["instrument_id"])
        execute = bool(raw.get("execute", False))
        acq = _req(raw, "acquisition", "config")
        mode = str(_req(acq, "mode", "acquisition"))
        receipt.update(provider=provider, dataset=dataset, instrument_id=instrument_id, mode=mode, execute=execute)

        # -- acquisition (fixture files, or a budgeted live Alpha Vantage pull) ---------------
        if mode == "fixture":
            ingested_at = _dt(_req(acq, "ingested_at", "acquisition"), "acquisition.ingested_at")
            daily_body, splits_body = config.file(acq["daily_file"]), config.file(acq["splits_file"])
        elif mode == "live":
            if provider not in LIVE_PROVIDERS:
                raise IngestionConfigError("live_mode_not_available_for_provider")
            key = SecretValue.from_env(str(_req(acq, "api_key_env", "acquisition")), environ)
            secrets = (key,)
            client = client_factory(key) if client_factory else AlphaVantageClientV1(key, max_requests=MAX_LIVE_REQUESTS)
            daily = client.fetch("TIME_SERIES_DAILY", symbol, outputsize="compact", datatype="json")
            splits = client.fetch("SPLITS", symbol)
            daily_body, splits_body, ingested_at = daily.body, splits.body, max(daily.retrieved_at, splits.retrieved_at)
            receipt["requests"] = {"used": client.requests_used, "daily_url": daily.request_url_redacted,
                                   "splits_url": splits.request_url_redacted}
        else:
            raise IngestionConfigError("acquisition_mode_invalid")

        series = parse_daily_response_v1(daily_body, symbol=symbol, secrets=secrets)
        split_series = parse_splits_response_v1(splits_body, symbol=symbol, secrets=secrets)
        calendar = _calendar(raw)
        batch = time_bars_v1(series, session_close=calendar.close_at, ingested_at=ingested_at)
        receipt["observations"] = {
            "daily_response_sha256": series.body_sha256, "splits_response_sha256": split_series.body_sha256,
            "bars_accepted": len(batch.accepted), "bars_withheld_incomplete": [d.isoformat() for d in batch.withheld_incomplete],
            "early_close_bars": [t.bar.trading_date.isoformat() for t in batch.accepted if t.early_close],
            "last_close_at": batch.accepted[-1].close_at.isoformat(), "split_events": len(split_series.events)}

        # -- rights: capability only from a verified provider grant ------------------------
        capability, basis, evidence = capability_from_config_v1(config)
        owner = _owner(raw)
        as_of = now()
        verify_as_of_chain_v1(close_at=batch.accepted[-1].close_at, ingested_at=ingested_at, as_of=as_of,
                              evidence_retrieved_at=evidence.retrieved_at)
        assessment = assess_capability_v1(capability, PurposeV1.PERSISTED_EVIDENCE, as_of=as_of)
        receipt["rights"] = {
            "basis": basis.value, "persisted_evidence_verdict": assessment.verdict.value, "reasons": list(assessment.reasons),
            "storage": capability.rights.storage.value, "capability_hash": capability.content_hash,
            "owner_determination": None if owner is None else owner.receipt()}
        if not assessment.allowed:
            receipt["status"] = "BLOCKED_RIGHTS" if execute else "PLANNED_BLOCKED_RIGHTS"
            return redact_value(receipt, secrets)
        if not execute:
            receipt["status"] = "PLANNED"
            return redact_value(receipt, secrets)

        # -- persistence (local disposable database only) --------------------------------------
        dsn = _local_dsn(environ, str(_req(_req(raw, "database", "config"), "dsn_env", "database")))
        database = database_factory(dsn) if database_factory else None
        receipt.update(_persist(config, database, dsn, capability, inst, series, split_series, batch, ingested_at, evidence,
                                str(_req(raw, "authorization_reference", "config")), calendar, now))
        receipt.update(status="PERSISTED", persisted=True,
                       registry_capability_hash=ProviderCapabilityRegistryV1.of([capability]).content_hash)
        return redact_value(receipt, secrets)
    except (IngestionRefusalError, IngestionConfigError, RightsBasisError, SecretConfigurationError, KeyError, ValueError) as error:
        receipt.update(status="REFUSED", persisted=False, error={
            "code": getattr(error, "code", type(error).__name__), "detail": redact_text(str(error), secrets)[:240]})
        return redact_value(receipt, secrets)


def _persist(
    config: IngestionConfigV1, database: Any, dsn: str, capability: Any, inst: Mapping[str, Any], series: Any, splits: Any,
    batch: Any, ingested_at: datetime, evidence: EvidenceRefV1, authorization_reference: str, calendar: FixtureSessionCalendarV1,
    now: Callable[[], datetime],
) -> dict[str, Any]:
    from .domain import AssetClass
    from .historical_market_data import (
        AdjustmentStatus,
        AuthorizedHistoricalSource,
        ObservationKind,
        PostgresHistoricalMarketDataPipeline,
        RawHistoricalObservation,
    )
    from .persistence import PostgresDatabase
    from .professional_instruments import (
        CalendarException,
        CalendarExceptionType,
        IdentifierMapping,
        IdentifierSourceKind,
        InstrumentMasterError,
        InstrumentType,
        LifecycleStatus,
        PostgresProfessionalInstrumentMaster,
        ProfessionalCalendarError,
        ProfessionalInstrument,
        RepresentationKind,
        SessionType,
        standard_calendars,
    )

    db = database if database is not None else PostgresDatabase(dsn)
    master = PostgresProfessionalInstrumentMaster(db)
    registered = ingested_at - timedelta(minutes=5)
    instrument_id, symbol, venue = str(inst["instrument_id"]), str(inst["symbol"]), str(inst["venue"])
    try:
        master.register(ProfessionalInstrument(
            instrument_id=instrument_id, asset_class=AssetClass.EQUITY, instrument_type=InstrumentType.COMMON_STOCK,
            exchange_name=venue, venue=venue, mic=str(inst.get("mic", venue)), canonical_symbol=symbol,
            listing_date=date.fromisoformat(str(inst.get("listing_date", "1990-01-01"))), base_currency="USD",
            quote_currency="USD", settlement_currency="USD", contract_multiplier=Decimal(1), contract_size=Decimal(1),
            tick_size=Decimal("0.01"), lot_size=Decimal(1), price_precision=2, quantity_precision=0,
            trading_timezone="America/New_York", market_session_type=SessionType.US_EQUITY,
            representation_kind=RepresentationKind.DIRECT, registered_at=registered, lifecycle_status=LifecycleStatus.ACTIVE))
    except InstrumentMasterError:  # already registered: the idempotent re-run case
        pass
    calendar_ids = []
    for cal, sessions in standard_calendars(registered):
        if cal.venue != venue:
            continue
        calendar_ids.append(cal.calendar_id)
        try:
            master.add_calendar(cal)
            for s in sessions:
                master.add_weekly_session(s)
        except ProfessionalCalendarError:
            pass
    ref = f"ingestion-config://{config.sha256[:16]}"
    for cid in calendar_ids:
        for day in sorted(calendar.holidays):
            try:
                master.add_calendar_exception(CalendarException(cid, day, CalendarExceptionType.HOLIDAY, registered, ref))
            except ProfessionalCalendarError:
                pass
        for day, closes in sorted((calendar.early_closes or {}).items()):
            try:
                master.add_calendar_exception(CalendarException(cid, day, CalendarExceptionType.EARLY_CLOSE, registered, ref, closes))
            except ProfessionalCalendarError:
                pass
    namespace = f"{capability.provider_id.upper()}:SYMBOL"
    try:
        master.add_identifier_mapping(IdentifierMapping(
            instrument_id, IdentifierSourceKind.PROVIDER, namespace, symbol, datetime(2000, 1, 1, tzinfo=UTC), None, registered,
            f"ingestion-config://{config.sha256[:16]}"))
    except InstrumentMasterError:  # mapping already present: idempotent re-run
        pass

    pipeline = PostgresHistoricalMarketDataPipeline(db)
    source = AuthorizedHistoricalSource(
        capability.provider_id, capability.endpoint_id, namespace, f"{capability.provider_id}-terms-sha256-{evidence.sha256[:12]}",
        authorization_reference, registered, registered)
    pipeline.register_source(source)
    observations = [
        RawHistoricalObservation(
            source.source_id, ObservationKind.OHLCV, symbol, symbol, venue, t.close_at, t.close_at, ingested_at,
            AdjustmentStatus.RAW, 0, f"{evidence.url}#response_sha256={series.body_sha256}&date={t.bar.trading_date}", t.bar.payload())
        for t in batch.accepted]
    for event in splits.events:
        at = datetime.combine(event.effective_date, time(0), UTC)
        observations.append(RawHistoricalObservation(
            source.source_id, ObservationKind.SPLIT, symbol, symbol, venue, at, at, ingested_at, AdjustmentStatus.RAW, 0,
            f"{evidence.url}#response_sha256={splits.body_sha256}&date={event.effective_date}",
            {"ratio": str(event.factor), "effective_date": event.effective_date.isoformat()}))
    ids = pipeline.capture_raw(observations)
    normalized_at = max(ingested_at, now())
    members = [pipeline.normalize(i, NORMALIZER, normalized_at) for i in ids]
    sealed_at = max(normalized_at, now())
    verify_as_of_chain_v1(close_at=batch.accepted[-1].close_at, ingested_at=ingested_at, as_of=sealed_at,
                          evidence_retrieved_at=evidence.retrieved_at, normalized_at=normalized_at, sealed_at=sealed_at)
    sec = _persist_sec(config, db, master, instrument_id, max(ingested_at, now()), registered)
    version = f"{capability.provider_id}-{symbol.lower()}-{series.body_sha256[:12]}"
    dataset = pipeline.seal_dataset(source.source_id, version, NORMALIZER, tuple(m.normalized_observation_id for m in members), sealed_at)
    return {"persisted_observations": len(ids), "dataset_version": getattr(dataset, "version", version),
            "normalized_at": normalized_at.isoformat(), "sealed_at": sealed_at.isoformat(), "sec": sec}


def _persist_sec(
    config: IngestionConfigV1, db: Any, master: Any, instrument_id: str, ingested_at: datetime, registered: datetime,
) -> dict[str, Any] | None:
    """Optional public SEC EDGAR filings (no key, no provider rights issue): same path as the pilot."""
    block = config.raw.get("sec")
    if not block:
        return None
    from .audit import SQLiteAuditStore
    from .pit_fundamentals import AuthorizedFilingSource, PostgresPitFundamentalStore
    from .sec_edgar import (
        SUPPORTED_FACT_FORMS,
        SecEdgarClient,
        ingest_filing_from_company_facts,
        parse_company_facts_response,
        parse_submissions_response,
        register_sec_cik_mapping,
        select_supported_filings,
    )

    cik10 = str(_req(block, "cik10", "sec"))
    min_filed = date.fromisoformat(str(_req(block, "min_filing_date", "sec")))
    if block.get("mode") == "live":
        sec_client = SecEdgarClient()
        submissions, _ = sec_client.get_submissions(cik10)
        facts, facts_hash = sec_client.get_company_facts(cik10)
    else:
        submissions = parse_submissions_response(json.loads(config.file(block["submissions_file"])))
        facts_bytes = config.file(block["companyfacts_file"])
        facts, facts_hash = parse_company_facts_response(json.loads(facts_bytes)), hashlib.sha256(facts_bytes).hexdigest()
    store = PostgresPitFundamentalStore(db)
    terms = str(block.get("terms_version", "sec-fair-access"))
    source_id = store.find_source_id("SEC_EDGAR", terms)
    if source_id is None:
        source = AuthorizedFilingSource(
            "SEC_EDGAR", terms, str(_req(config.raw, "authorization_reference", "config")), registered, registered)
        store.register_source(source)
        source_id = source.source_id
    register_sec_cik_mapping(master, instrument_id=instrument_id, cik10=cik10, captured_at=registered,
                             source_reference=f"https://data.sec.gov/submissions/CIK{cik10}.json")
    audit = SQLiteAuditStore(":memory:")
    ingested = 0
    for header in sorted(select_supported_filings(submissions.filings), key=lambda h: h.acceptance_date_time):
        if header.filing_date < min_filed or header.report_date is None or header.form not in SUPPORTED_FACT_FORMS:
            continue
        own = tuple(f for f in facts if f.accession_number == header.accession_number)
        filing = ingest_filing_from_company_facts(
            store, master, audit, source_id=source_id, instrument_id=instrument_id, venue=str(block.get("venue", "XNAS")),
            filing_header=header, facts_for_this_accession=own, companyfacts_response_hash=facts_hash,
            companyfacts_source_uri=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json", ingested_at=ingested_at)
        ingested += filing is not None
    return {"filings_ingested": ingested, "companyfacts_sha256": facts_hash}


__all__ = ["RECEIPT_SCHEMA", "SCHEMA", "IngestionConfigError", "IngestionConfigV1", "run_ingestion_v1"]
