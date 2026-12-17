"""Phase 1B bounded acquisition: Bybit V5 public REST, BTCUSDT linear perpetual, 2026-08-01 UTC.

One operator-invoked run of the existing ``HistoricalAcquisitionService`` (no new HTTP,
pagination, normalization or sealing logic). Two modes:

* ``--plan`` (default): validates the window, holdout bound, request fingerprint and the
  database identity, reports whether the source is onboarded and the dataset already sealed,
  and exits. No provider call, no database write.
* ``--verify``: read-only proof of an existing sealed dataset (exact per-kind completeness and
  member multiplicity, identity, every event strictly before the untouched holdout, and the
  the manifest, which must exist and must match the sealed dataset). No provider call, no write.
* ``--execute --accept-provider-terms``: onboards the canonical BTCUSDT instrument and source
  from the frozen, hash-checked capture (idempotent), runs the acquisition, seals one dataset
  and writes an immutable provenance manifest. ``--accept-provider-terms`` is the explicit
  operator acceptance recorded in the manifest; the service refuses to run without it.

Window: one UTC day, default 2026-08-01T00:00Z .. 2026-08-02T00:00Z. ``--day YYYY-MM-DD`` selects another
day in 2026-08-01 .. 2026-08-18 (Phase 2A-0 pilot); ``--max-days N`` (default 1) with ``--through`` walks
consecutive days, oldest first, skipping days whose sealed dataset and manifest already verify (no provider
call) and stopping at the first failure. Every EVENT of every requested kind must be strictly before the
untouched holdout: mark/index events are bar CLOSES, so 2026-08-19 (last event 2026-08-20T00:00Z) is refused,
never admitted by relaxing the boundary. Before any write, ``--execute`` refuses when the database size plus
the per-day estimate would pass ``ACQUISITION_STORAGE_LIMIT_MB`` (default 400 MiB, below Neon Free 512 MiB).
Kinds: OHLCV, MARK_PRICE, INDEX_PRICE, OPEN_INTEREST (funding excluded). No feature
materialization. The database login must be the owner/writer role, never ``lite_reader``.

Environment: OWNER_DSN (secret), ACQUISITION_BUCKET (private bucket receiving the manifest through
the Cloud Storage JSON API with ifGenerationMatch=0), optional SOURCE_GIT_SHA; ACQUISITION_OUT_DIR is a
local-directory alternative for development. Nothing secret is printed or written.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

WINDOW_START = datetime(2026, 8, 1, tzinfo=UTC)
WINDOW_END = datetime(2026, 8, 2, tzinfo=UTC)
NORMALIZATION_VERSION = "bybit-v5-md-phase3b1"
DATASET_VERSION = "bybit-v5-linear-btcusdt-phase1b-20260801"
DATASET_VERSION_PREFIX = "bybit-v5-linear-btcusdt-phase1b-"
FIRST_DAY = date(2026, 8, 1)
LAST_ADMISSIBLE_DAY = date(2026, 8, 18)  # 2026-08-19 mark/index close events sit exactly on the holdout
DEFAULT_STORAGE_LIMIT_MB = 400
DEFAULT_ESTIMATE_MB_PER_DAY = 12  # conservative placeholder until the pilot measures real growth
MAXIMUM_PAGES_PER_KIND = 8
PROVIDER_BASE_URL = "https://api.bybit.com"
MINIMUM_REQUEST_INTERVAL = timedelta(milliseconds=500)
REQUEST_TIMEOUT_SECONDS = 20.0
DATABASE = "trade_terminal_lite"
READER = "lite_reader"
SCHEMA_REVISION = "20261021_0068"
TERMS_STATEMENT = (
    "Operator accepts Bybit V5 public REST terms of use for one bounded research acquisition; "
    "public unauthenticated endpoints only, no credential, no redistribution of raw data."
)


def parse_day(text: str) -> date:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise SystemExit("day_invalid") from None
    if not FIRST_DAY <= day <= LAST_ADMISSIBLE_DAY:
        raise SystemExit("day_outside_admissible_range_2026-08-01_to_2026-08-18")
    return day


def day_window(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return start, start + timedelta(days=1)


def build_request(source_id: Any, day: date | None = None) -> Any:
    from trade_platform.bybit_instrument_onboarding import (
        BYBIT_BTCUSDT_PERPETUAL_INSTRUMENT_ID,
        BYBIT_BTCUSDT_SYMBOL,
    )
    from trade_platform.historical_acquisition import (
        HistoricalAcquisitionRequest,
        acquisition_fingerprint,
        expected_event_ats,
    )
    from trade_platform.historical_market_data import ObservationKind
    from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

    if day is None:
        start, end, version = WINDOW_START, WINDOW_END, DATASET_VERSION
    else:
        start, end = day_window(day)
        version = f"{DATASET_VERSION_PREFIX}{day:%Y%m%d}"
    if end > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise SystemExit("window_reaches_untouched_holdout")
    kinds = frozenset({
        ObservationKind.OHLCV, ObservationKind.MARK_PRICE,
        ObservationKind.INDEX_PRICE, ObservationKind.OPEN_INTEREST,
    })
    # Event times, not the window end: mark/index events are bar closes (start, end].
    if any(max(expected_event_ats(kind, start, end)) >= UNTOUCHED_HOLDOUT_BOUNDARY_V1 for kind in kinds):
        raise SystemExit("window_event_reaches_untouched_holdout")
    request = HistoricalAcquisitionRequest(
        source_id=source_id,
        instrument_id=BYBIT_BTCUSDT_PERPETUAL_INSTRUMENT_ID,
        provider="bybit",
        provider_symbol=BYBIT_BTCUSDT_SYMBOL,
        start=start,
        end=end,
        observation_kinds=kinds,
        normalization_version=NORMALIZATION_VERSION,
        dataset_version=version,
        maximum_pages_per_kind=MAXIMUM_PAGES_PER_KIND,
        materialize_features=False,
        idempotency_key="",
    )
    return replace(request, idempotency_key=acquisition_fingerprint(request))


def storage_limit_bytes() -> int:
    raw = os.environ.get("ACQUISITION_STORAGE_LIMIT_MB", str(DEFAULT_STORAGE_LIMIT_MB))
    if not raw.isdigit() or not 1 <= int(raw) <= 450:
        raise SystemExit("storage_limit_invalid_must_be_1_to_450_mb")
    return int(raw) * 1024 * 1024


def estimate_bytes_per_day() -> int:
    raw = os.environ.get("ACQUISITION_ESTIMATE_MB_PER_DAY", str(DEFAULT_ESTIMATE_MB_PER_DAY))
    if not raw.isdigit() or not 1 <= int(raw) <= 100:
        raise SystemExit("estimate_per_day_invalid")
    return int(raw) * 1024 * 1024


def database_size_bytes(database: Any) -> int:
    with database.transaction() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT pg_database_size(current_database())")
        return int(cursor.fetchone()[0])


MIB = 1024 * 1024
PILOT_DAY = date(2026, 8, 2)


def check_storage_guard(size_bytes: int, measured_growth_bytes: int = 0, reported_project_mb: int | None = None) -> None:
    """Fail closed before any provider call or write when one more day could pass the limit.

    The 12 MiB estimate is provisional, so the larger of it and the growth already measured in this run is
    used. ``reported_project_mb`` is the owner's reading of Neon project storage (console), which can exceed
    ``pg_database_size``; the larger of the two is checked.
    """
    effective = max(size_bytes, (reported_project_mb or 0) * MIB)
    if effective + max(estimate_bytes_per_day(), measured_growth_bytes) > storage_limit_bytes():
        raise SystemExit("storage_guard_refused_database_size_plus_daily_estimate_exceeds_limit")


def check_owner_dsn(dsn: str) -> None:
    from psycopg.conninfo import conninfo_to_dict

    target = conninfo_to_dict(dsn)
    if target.get("dbname") != DATABASE or target.get("sslmode") not in {"require", "verify-full"}:
        raise SystemExit("owner_dsn_must_name_trade_terminal_lite_with_sslmode_require")
    if target.get("user") == READER:
        raise SystemExit("owner_dsn_must_not_be_the_reader")


def check_database(database: Any) -> None:
    with database.transaction() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, current_setting('server_version_num')::int")
        name, user, version = cursor.fetchone()
        cursor.execute("SELECT version_num FROM alembic_version")
        revisions = cursor.fetchall()
    if name != DATABASE or user == READER or not 160000 <= version < 170000:
        raise SystemExit("database_identity_mismatch")
    if revisions != [(SCHEMA_REVISION,)]:
        raise SystemExit("schema_revision_mismatch")


_STABLE_FIELDS = (
    "schema", "provider", "instrument_id", "provider_symbol", "window_start", "window_end",
    "observation_kinds", "normalization_version", "dataset_version", "idempotency_key",
    "status", "dataset_content_hash", "raw_counts", "normalized_counts", "rejected_count",
    "untouched_holdout_excluded",
)


def manifest_body(request: Any, result: Any, *, accepted_at: datetime) -> dict[str, Any]:
    return {
        "schema": "phase1b_acquisition_manifest_v1",
        "provider": "bybit_v5_public_rest",
        "instrument_id": request.instrument_id,
        "provider_symbol": request.provider_symbol,
        "window_start": request.start.isoformat(),
        "window_end": request.end.isoformat(),
        "observation_kinds": sorted(kind.value for kind in request.observation_kinds),
        "normalization_version": request.normalization_version,
        "dataset_version": request.dataset_version,
        "idempotency_key": request.idempotency_key,
        "provider_terms_acceptance": {"statement": TERMS_STATEMENT, "recorded_at": accepted_at.isoformat()},
        "status": result.status.value,
        "already_completed": result.already_completed,
        "dataset_version_id": str(result.dataset_version_id) if result.dataset_version_id else None,
        "dataset_content_hash": result.dataset_content_hash,
        "raw_counts": {kind.value: count for kind, count in result.raw_counts.items()},
        "normalized_counts": {kind.value: count for kind, count in result.normalized_counts.items()},
        "rejected_count": result.rejected_count,
        "failure_code": result.failure_code,
        "untouched_holdout_excluded": True,
        "runner_git_sha": os.environ.get("SOURCE_GIT_SHA", "unknown"),
    }


class ManifestStore(Protocol):
    def create(self, name: str, data: bytes) -> bool:
        """Create the object only if absent; ``False`` when it already exists."""

    def read(self, name: str) -> bytes | None: ...


class DirectoryStore:
    """Local-directory store for development and tests."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def create(self, name: str, data: bytes) -> bool:
        if name.startswith("/") or ".." in Path(name).parts:
            raise SystemExit("invalid_object_name")
        path = self._directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as handle:
                handle.write(data)
        except FileExistsError:
            return False
        return True

    def read(self, name: str) -> bytes | None:
        try:
            return (self._directory / name).read_bytes()
        except FileNotFoundError:
            return None


class GcsObjectStore:
    """Cloud Storage JSON API with the job service account's own token (standard library only).

    Cloud Storage FUSE cannot write to a bucket with a retention policy, so the manifest is created
    with a single request carrying ``ifGenerationMatch=0``: the object is created only if no live
    object of that name exists, so an existing manifest can never be overwritten. The account needs
    only object create and object read (``objectCreator`` + ``objectViewer``); it cannot overwrite
    or delete.
    """

    _METADATA_TOKEN = (
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
    )

    def __init__(self, bucket: str, *, opener: Any = urllib.request.urlopen) -> None:
        if not bucket or "/" in bucket:
            raise SystemExit("invalid_acquisition_bucket")
        self._bucket = bucket
        self._open = opener

    def _token(self) -> str:
        request = urllib.request.Request(self._METADATA_TOKEN, headers={"Metadata-Flavor": "Google"})
        with self._open(request, timeout=10) as response:  # fixed metadata-server URL
            return str(json.loads(response.read())["access_token"])

    def create(self, name: str, data: bytes) -> bool:
        url = (
            f"https://storage.googleapis.com/upload/storage/v1/b/{self._bucket}/o"
            f"?uploadType=media&ifGenerationMatch=0&name={urllib.parse.quote(name, safe='')}"
        )
        request = urllib.request.Request(
            url, data=data, method="POST",
            headers={
                "Authorization": f"Bearer {self._token()}",
                "Content-Type": "application/json" if name.endswith(".json") else "application/octet-stream",
            },
        )
        try:
            with self._open(request, timeout=30):
                return True
        except urllib.error.HTTPError as error:
            if error.code == 412:  # precondition failed: the object already exists
                return False
            raise SystemExit(f"manifest_create_failed:http_{error.code}") from None

    def read(self, name: str) -> bytes | None:
        url = (
            f"https://storage.googleapis.com/storage/v1/b/{self._bucket}/o/"
            f"{urllib.parse.quote(name, safe='')}?alt=media"
        )
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token()}"})
        try:
            with self._open(request, timeout=30) as response:
                return bytes(response.read())
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise SystemExit(f"manifest_read_failed:http_{error.code}") from None


def persisted_counts_line(database: Any, source_id: Any) -> str:
    """Read-only counts of the evidence already persisted for this source (resume state)."""
    with database.transaction() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.observation_kind,count(*),count(n.normalized_observation_id) "
            "FROM historical_raw_observations r LEFT JOIN historical_normalized_observations n "
            "ON n.raw_observation_id=r.raw_observation_id WHERE r.source_id=%s "
            "GROUP BY r.observation_kind ORDER BY r.observation_kind",
            (source_id,),
        )
        rows = cursor.fetchall()
        cursor.execute(
            "SELECT state,count(*),COALESCE(sum(captured_count),0) FROM historical_ingestion_checkpoints "
            "WHERE source_id=%s GROUP BY state ORDER BY state",
            (source_id,),
        )
        checkpoint_rows = cursor.fetchall()
    raw = {str(row[0]): int(row[1]) for row in rows}
    normalized = {str(row[0]): int(row[2]) for row in rows}
    checkpoints = {str(row[0]): f"{int(row[1])}x/captured={int(row[2])}" for row in checkpoint_rows}
    return f"STATE_PERSISTED raw={raw} normalized={normalized} checkpoints={checkpoints}"


DEFAULT_NORMALIZE_WORKERS = 8


def normalize_workers_from_environment() -> int:
    """Concurrent normalization connections (the remote database is latency-bound)."""
    raw = os.environ.get("ACQUISITION_NORMALIZE_WORKERS", str(DEFAULT_NORMALIZE_WORKERS))
    if not raw.isdigit() or not 1 <= int(raw) <= 16:
        raise SystemExit("normalize_workers_invalid")
    return int(raw)


def _progress(message: str) -> None:
    """Counts and stage names only; flushed so Cloud Logging shows live progress."""
    print(message, flush=True)


def store_from_environment() -> ManifestStore:
    bucket = os.environ.get("ACQUISITION_BUCKET", "").strip()
    if bucket:
        return GcsObjectStore(bucket)
    directory = os.environ.get("ACQUISITION_OUT_DIR", "").strip()
    if directory:
        return DirectoryStore(Path(directory))
    raise SystemExit("manifest_store_not_configured")


def manifest_name(request: Any, status: str, accepted_at: datetime | None = None) -> str:
    suffix = "sealed" if status == "SUCCEEDED" else f"{status.lower()}-{accepted_at:%Y%m%dT%H%M%SZ}"
    return f"manifest-{request.idempotency_key[:16]}-{suffix}.json"


def write_manifest(store: ManifestStore, request: Any, result: Any, *, accepted_at: datetime) -> str:
    """Immutable provenance record: created once, never overwritten, never silently replaced.

    A sealed result has exactly one manifest per request fingerprint. A rerun that replays the
    same sealed dataset finds it and succeeds only when every identity, count and hash field is
    identical; any difference is an error. Failed attempts get their own timestamped object so
    evidence of an attempt is never lost.
    """
    body = manifest_body(request, result, accepted_at=accepted_at)
    name = manifest_name(request, result.status.value, accepted_at)
    data = (json.dumps(body, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not store.create(name, data):
        existing = store.read(name)
        recorded = json.loads(existing) if existing else {}
        if any(recorded.get(key) != body.get(key) for key in _STABLE_FIELDS):
            raise SystemExit("existing_manifest_conflicts_with_this_result")
    return name


def _evidence(database: Any) -> Any:
    from trade_platform.historical_acquisition import PostgresCanonicalAcquisitionEvidence

    return PostgresCanonicalAcquisitionEvidence(database)


def planned_source_id() -> Any:
    from trade_platform.bybit_instrument_onboarding import (
        bybit_authorized_historical_source,
        captured_btcusdt_snapshot_v1,
    )

    return bybit_authorized_historical_source(captured_btcusdt_snapshot_v1(), datetime.now(UTC)).source_id


def verify_manifest(store: ManifestStore, request: Any, sealed: Any, expected_counts: dict[str, int]) -> None:
    """The manifest is mandatory and must agree with the request and the sealed dataset."""
    raw = store.read(manifest_name(request, "SUCCEEDED"))
    if raw is None:
        raise SystemExit("manifest_missing")
    recorded = json.loads(raw)
    expected = {
        "schema": "phase1b_acquisition_manifest_v1",
        "provider": "bybit_v5_public_rest",
        "status": "SUCCEEDED",
        "instrument_id": request.instrument_id,
        "provider_symbol": request.provider_symbol,
        "window_start": request.start.isoformat(),
        "window_end": request.end.isoformat(),
        "observation_kinds": sorted(kind.value for kind in request.observation_kinds),
        "normalization_version": request.normalization_version,
        "dataset_version": request.dataset_version,
        "idempotency_key": request.idempotency_key,
        "dataset_version_id": str(sealed.dataset_version_id),
        "dataset_content_hash": sealed.content_hash,
        "raw_counts": expected_counts,
        "normalized_counts": expected_counts,
        "rejected_count": 0,
        "untouched_holdout_excluded": True,
    }
    for key, value in expected.items():
        if recorded.get(key) != value:
            raise SystemExit(f"manifest_mismatch:{key}")
    if recorded.get("provider_terms_acceptance", {}).get("statement") != TERMS_STATEMENT:
        raise SystemExit("manifest_mismatch:provider_terms_acceptance")


def verify_sealed_dataset(database: Any, store: ManifestStore, day: date | None = None) -> str:
    """Read-only proof of the sealed dataset and its manifest; SystemExit with a reason on any defect."""
    from trade_platform.historical_acquisition import (
        expected_event_ats,
        sealed_dataset_matches_request,
    )
    from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

    request = build_request(planned_source_id(), day)
    sealed = _evidence(database).existing_sealed_dataset(request.source_id, request.dataset_version)
    if sealed is None:
        raise SystemExit("no_sealed_dataset_for_this_request")
    if not sealed_dataset_matches_request(sealed, request):
        raise SystemExit("sealed_dataset_does_not_match_request_completeness_or_identity")
    latest = max(max(events) for events in sealed.event_ats_by_kind.values())
    if latest >= UNTOUCHED_HOLDOUT_BOUNDARY_V1 or sealed.valid_until > request.end:
        raise SystemExit("sealed_dataset_reaches_untouched_holdout")
    counts: dict[str, int] = {}
    for kind in request.ordered_kinds():
        expected = len(expected_event_ats(kind, request.start, request.end))
        if sealed.member_count_by_kind.get(kind, 0) != expected:
            raise SystemExit("member_count_mismatch")
        counts[kind.value] = expected
    verify_manifest(store, request, sealed, counts)
    return (f"ACQUISITION_VERIFIED sealed=true content_hash={sealed.content_hash} members={counts} "
            f"last_event={latest.isoformat()} holdout_excluded=true manifest=VERIFIED")


def selected_days(first: str | None, through: str | None, max_days: int) -> list[date | None]:
    """``[None]`` is the original single-day default; otherwise consecutive days, oldest first."""
    if first is None:
        if through is not None:
            raise SystemExit("through_requires_day")
        return [None]
    if not 1 <= max_days <= 17:
        raise SystemExit("max_days_invalid")
    start = parse_day(first)
    end = parse_day(through) if through else start
    if end < start:
        raise SystemExit("through_before_day")
    span = (end - start).days + 1
    return [start + timedelta(days=offset) for offset in range(min(span, max_days))]


RESUMABLE_REASONS = frozenset({"no_sealed_dataset_for_this_request", "manifest_missing"})


def already_verified(database: Any, store: ManifestStore, day: date | None) -> str | None:
    """Proof line when sealed dataset and manifest verify; ``None`` when absent or resumable.

    ``manifest_missing`` (sealed dataset intact) and an absent dataset are ordinary resumable states. Any
    other refusal (identity or completeness mismatch, holdout reach, member count, manifest field conflict)
    is an integrity conflict and fails closed; it is never treated as a retry.
    """
    try:
        return verify_sealed_dataset(database, store, day)
    except SystemExit as refusal:
        reason = str(refusal.code)
        if reason in RESUMABLE_REASONS:
            return None
        raise SystemExit(f"integrity_conflict:{reason}") from None


def acquire_days(
    database: Any, store: ManifestStore, days: list[date | None], source_id: Any, acquire: Any, now: datetime,
    reported_project_mb: int | None = None,
) -> int:
    """Oldest first; verified days skip (no guard, no provider call); each acquired day is independently
    re-verified before advancing; stop at the first failure or once measured storage passes the budget."""
    last_growth = 0
    for day in days:
        request = build_request(source_id, day)
        proof = already_verified(database, store, day)
        if proof is not None:
            print(f"SKIP_VERIFIED day={request.start:%Y-%m-%d} provider_calls=NONE {proof}")
            continue
        size_before = database_size_bytes(database)
        check_storage_guard(size_before, last_growth, reported_project_mb)
        started = time.monotonic()
        result = acquire(request)
        name = write_manifest(store, request, result, accepted_at=now)
        elapsed = time.monotonic() - started
        size_after = database_size_bytes(database)
        last_growth = max(size_after - size_before, 0)
        print(f"acquisition day={request.start:%Y-%m-%d} status={result.status.value} "
              f"already_completed={result.already_completed} "
              f"raw={ {k.value: v for k, v in result.raw_counts.items()} } "
              f"rejected={result.rejected_count} failure_code={result.failure_code} "
              f"dataset_content_hash={result.dataset_content_hash} manifest={name}")
        print(f"MEASURED day={request.start:%Y-%m-%d} elapsed_seconds={elapsed:.1f} "
              f"database_bytes_before={size_before} database_bytes_after={size_after} "
              f"growth_bytes={size_after - size_before}")
        if not result.succeeded:
            return 1  # never acquire past a failed day
        try:
            print(f"POST_ACQUISITION_VERIFIED day={request.start:%Y-%m-%d} "
                  f"{verify_sealed_dataset(database, store, day)}")
        except SystemExit as refusal:
            print(f"POST_ACQUISITION_VERIFICATION_FAILED day={request.start:%Y-%m-%d} reason={refusal.code}")
            return 1  # sealed dataset or manifest does not independently verify: do not advance
        if size_after > storage_limit_bytes():
            print(f"STORAGE_BUDGET_EXCEEDED database_bytes={size_after} limit_bytes={storage_limit_bytes()}; "
                  "no further acquisition. Check Neon project storage before continuing.")
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--accept-provider-terms", action="store_true")
    parser.add_argument("--day", help="UTC day YYYY-MM-DD within 2026-08-01..2026-08-18 (default: 2026-08-01)")
    parser.add_argument("--through", help="last day of a consecutive run (with --day)")
    parser.add_argument("--max-days", type=int, default=1, help="days processed per invocation (default 1)")
    parser.add_argument("--neon-project-storage-mb", type=int,
                        help="Neon console project storage reading (MiB); required to execute anything beyond the pilot day")
    args = parser.parse_args(argv)
    if args.verify and args.execute:
        raise SystemExit("verify_and_execute_are_exclusive")
    if args.accept_provider_terms and not args.execute:
        raise SystemExit("accept_provider_terms_only_with_execute")
    if args.execute and not args.accept_provider_terms:
        raise SystemExit("provider_terms_acceptance_required")
    days = selected_days(args.day, args.through, args.max_days)
    if args.execute and (days != [PILOT_DAY] and args.neon_project_storage_mb is None):
        raise SystemExit("beyond_pilot_requires_neon_project_storage_mb_reading")

    dsn = os.environ.get("OWNER_DSN", "").strip()
    if not dsn:
        raise SystemExit("OWNER_DSN_required")
    check_owner_dsn(dsn)

    from trade_platform.bybit_instrument_onboarding import (
        captured_btcusdt_snapshot_v1,
        onboard_bybit_btcusdt_perpetual_v1,
    )
    from trade_platform.data_providers import ProviderConfiguration
    from trade_platform.historical_acquisition import HistoricalAcquisitionService
    from trade_platform.persistence import PostgresDatabase

    database = PostgresDatabase(dsn)
    try:
        check_database(database)
        if args.verify:
            store = store_from_environment()
            for day in days:
                print(verify_sealed_dataset(database, store, day))
            return 0
        store = store_from_environment() if args.execute else None  # fail before any provider call
        if not args.execute:
            evidence = _evidence(database)
            size = database_size_bytes(database)
            try:
                check_storage_guard(size, 0, args.neon_project_storage_mb)
                guard = "OK"
            except SystemExit as refusal:
                guard = f"REFUSED:{refusal}"
            print(f"STORAGE database_bytes={size} limit_bytes={storage_limit_bytes()} "
                  f"estimate_bytes_per_day={estimate_bytes_per_day()} guard={guard}")
            for day in days:
                request = build_request(planned_source_id(), day)
                onboarded = evidence.source_profile(request.source_id) is not None
                sealed = evidence.existing_sealed_dataset(request.source_id, request.dataset_version) is not None
                print(f"STATE day={request.start:%Y-%m-%d} source_onboarded={onboarded} dataset_already_sealed={sealed}")
                print(persisted_counts_line(database, request.source_id))
                print(f"PLAN window={request.start.isoformat()}..{request.end.isoformat()} "
                      f"kinds={','.join(sorted(k.value for k in request.observation_kinds))} "
                      f"dataset_version={request.dataset_version} pages<={request.maximum_pages_per_kind}/kind "
                      "provider_calls=NONE database_writes=NONE")
            print("To acquire: --execute --accept-provider-terms (explicit owner authorization). "
                  "To prove an existing result: --verify.")
            return 0
        if store is None:
            raise SystemExit("manifest_store_required")
        source = planned_source_id()
        pending = [day for day in days if already_verified(database, store, day) is None]  # integrity conflict raises
        if not pending:
            return acquire_days(database, store, days, source, lambda _request: None, datetime.now(UTC))  # skips only
        check_storage_guard(database_size_bytes(database), 0, args.neon_project_storage_mb)  # before onboarding
        now = datetime.now(UTC)
        onboarding = onboard_bybit_btcusdt_perpetual_v1(database, captured_btcusdt_snapshot_v1(), now)
        print(f"onboarding already_onboarded={onboarding.already_onboarded}")
        configuration = ProviderConfiguration(
            provider="bybit", base_url=PROVIDER_BASE_URL, terms_accepted=True, secret_reference=None,
            request_timeout_seconds=REQUEST_TIMEOUT_SECONDS,
            minimum_request_interval=MINIMUM_REQUEST_INTERVAL,
        )
        service = HistoricalAcquisitionService.for_postgres(
            database, normalize_workers=normalize_workers_from_environment(), progress=_progress
        )
        return acquire_days(
            database, store, days, onboarding.source_id,
            lambda request: service.acquire(request, configuration), now, args.neon_project_storage_mb,
        )
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())
