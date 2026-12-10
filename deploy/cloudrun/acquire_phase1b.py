"""Phase 1B bounded acquisition: Bybit V5 public REST, BTCUSDT linear perpetual, 2026-08-01 UTC.

One operator-invoked run of the existing ``HistoricalAcquisitionService`` (no new HTTP,
pagination, normalization or sealing logic). Two modes:

* ``--plan`` (default): validates the window, holdout bound, request fingerprint and the
  database identity, reports whether the source is onboarded and the dataset already sealed,
  and exits. No provider call, no database write.
* ``--verify``: read-only proof of an existing sealed dataset (exact per-kind completeness and
  member multiplicity, identity, every event strictly before the untouched holdout, and the
  manifest hash when present). No provider call, no database write.
* ``--execute --accept-provider-terms``: onboards the canonical BTCUSDT instrument and source
  from the frozen, hash-checked capture (idempotent), runs the acquisition, seals one dataset
  and writes an immutable provenance manifest. ``--accept-provider-terms`` is the explicit
  operator acceptance recorded in the manifest; the service refuses to run without it.

Window: 2026-08-01T00:00Z .. 2026-08-02T00:00Z, strictly before the untouched holdout.
Kinds: OHLCV, MARK_PRICE, INDEX_PRICE, OPEN_INTEREST (funding excluded). No feature
materialization. The database login must be the owner/writer role, never ``lite_reader``.

Environment: OWNER_DSN (secret), ACQUISITION_OUT_DIR (manifest directory, default /out),
optional SOURCE_GIT_SHA. Nothing secret is printed or written.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

WINDOW_START = datetime(2026, 8, 1, tzinfo=UTC)
WINDOW_END = datetime(2026, 8, 2, tzinfo=UTC)
NORMALIZATION_VERSION = "bybit-v5-md-phase3b1"
DATASET_VERSION = "bybit-v5-linear-btcusdt-phase1b-20260801"
MAXIMUM_PAGES_PER_KIND = 8
PROVIDER_BASE_URL = "https://api.bybit.com"
MINIMUM_REQUEST_INTERVAL = timedelta(milliseconds=500)
REQUEST_TIMEOUT_SECONDS = 20.0
DATABASE = "trade_terminal_lite"
READER = "lite_reader"
SCHEMA_REVISION = "20261020_0067"
TERMS_STATEMENT = (
    "Operator accepts Bybit V5 public REST terms of use for one bounded research acquisition; "
    "public unauthenticated endpoints only, no credential, no redistribution of raw data."
)


def build_request(source_id: Any) -> Any:
    from trade_platform.bybit_instrument_onboarding import (
        BYBIT_BTCUSDT_PERPETUAL_INSTRUMENT_ID,
        BYBIT_BTCUSDT_SYMBOL,
    )
    from trade_platform.historical_acquisition import (
        HistoricalAcquisitionRequest,
        acquisition_fingerprint,
    )
    from trade_platform.historical_market_data import ObservationKind
    from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

    if WINDOW_END > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise SystemExit("window_reaches_untouched_holdout")
    request = HistoricalAcquisitionRequest(
        source_id=source_id,
        instrument_id=BYBIT_BTCUSDT_PERPETUAL_INSTRUMENT_ID,
        provider="bybit",
        provider_symbol=BYBIT_BTCUSDT_SYMBOL,
        start=WINDOW_START,
        end=WINDOW_END,
        observation_kinds=frozenset({
            ObservationKind.OHLCV, ObservationKind.MARK_PRICE,
            ObservationKind.INDEX_PRICE, ObservationKind.OPEN_INTEREST,
        }),
        normalization_version=NORMALIZATION_VERSION,
        dataset_version=DATASET_VERSION,
        maximum_pages_per_kind=MAXIMUM_PAGES_PER_KIND,
        materialize_features=False,
        idempotency_key="",
    )
    return replace(request, idempotency_key=acquisition_fingerprint(request))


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


def write_manifest(out_dir: Path, request: Any, result: Any, *, accepted_at: datetime) -> Path:
    """Immutable provenance record: never overwritten, never silently replaced.

    A sealed result has exactly one manifest per request fingerprint. A rerun that replays the
    same sealed dataset finds it and succeeds only when every identity, count and hash field is
    identical; any difference is an error. Failed attempts get their own timestamped file so
    evidence of an attempt is never lost.
    """
    body = manifest_body(request, result, accepted_at=accepted_at)
    out_dir.mkdir(parents=True, exist_ok=True)
    succeeded = result.status.value == "SUCCEEDED"
    suffix = "sealed" if succeeded else f"{result.status.value.lower()}-{accepted_at:%Y%m%dT%H%M%SZ}"
    path = out_dir / f"manifest-{request.idempotency_key[:16]}-{suffix}.json"
    try:
        with path.open("x", encoding="utf-8") as handle:  # "x": fail if it already exists
            json.dump(body, handle, indent=2, sort_keys=True)
            handle.write("\n")
    except FileExistsError:
        existing = json.loads(path.read_text(encoding="utf-8"))
        if any(existing.get(key) != body.get(key) for key in _STABLE_FIELDS):
            raise SystemExit("existing_manifest_conflicts_with_this_result") from None
    return path


def _evidence(database: Any) -> Any:
    from trade_platform.historical_acquisition import PostgresCanonicalAcquisitionEvidence

    return PostgresCanonicalAcquisitionEvidence(database)


def planned_source_id() -> Any:
    from trade_platform.bybit_instrument_onboarding import (
        bybit_authorized_historical_source,
        captured_btcusdt_snapshot_v1,
    )

    return bybit_authorized_historical_source(captured_btcusdt_snapshot_v1(), datetime.now(UTC)).source_id


def verify_sealed_dataset(database: Any, out_dir: Path) -> str:
    """Read-only proof of the sealed dataset; raises SystemExit with a reason on any defect."""
    from trade_platform.historical_acquisition import (
        expected_event_ats,
        sealed_dataset_matches_request,
    )
    from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

    request = build_request(planned_source_id())
    sealed = _evidence(database).existing_sealed_dataset(request.source_id, request.dataset_version)
    if sealed is None:
        raise SystemExit("no_sealed_dataset_for_this_request")
    if not sealed_dataset_matches_request(sealed, request):
        raise SystemExit("sealed_dataset_does_not_match_request_completeness_or_identity")
    latest = max(max(events) for events in sealed.event_ats_by_kind.values())
    if latest >= UNTOUCHED_HOLDOUT_BOUNDARY_V1 or sealed.valid_until > request.end:
        raise SystemExit("sealed_dataset_reaches_untouched_holdout")
    for kind in request.ordered_kinds():
        if sealed.member_count_by_kind.get(kind, 0) != len(expected_event_ats(kind, request.start, request.end)):
            raise SystemExit("member_count_mismatch")
    manifest = out_dir / f"manifest-{request.idempotency_key[:16]}-sealed.json"
    provenance = "manifest=ABSENT"
    if manifest.exists():
        recorded = json.loads(manifest.read_text(encoding="utf-8")).get("dataset_content_hash")
        if recorded != sealed.content_hash:
            raise SystemExit("manifest_hash_differs_from_sealed_dataset")
        provenance = "manifest=MATCHES"
    counts = {kind.value: sealed.member_count_by_kind[kind] for kind in request.ordered_kinds()}
    return (f"VERIFIED sealed=true content_hash={sealed.content_hash} members={counts} "
            f"last_event={latest.isoformat()} holdout_excluded=true {provenance}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--accept-provider-terms", action="store_true")
    args = parser.parse_args(argv)
    if args.verify and args.execute:
        raise SystemExit("verify_and_execute_are_exclusive")
    if args.accept_provider_terms and not args.execute:
        raise SystemExit("accept_provider_terms_only_with_execute")
    if args.execute and not args.accept_provider_terms:
        raise SystemExit("provider_terms_acceptance_required")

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
        out_dir = Path(os.environ.get("ACQUISITION_OUT_DIR", "/out"))
        if args.verify:
            print(verify_sealed_dataset(database, out_dir))
            return 0
        if not args.execute:
            request = build_request(planned_source_id())
            evidence = _evidence(database)
            onboarded = evidence.source_profile(request.source_id) is not None
            sealed = evidence.existing_sealed_dataset(request.source_id, request.dataset_version) is not None
            print(f"STATE source_onboarded={onboarded} dataset_already_sealed={sealed}")
            print(f"PLAN window={request.start.isoformat()}..{request.end.isoformat()} "
                  f"kinds={','.join(sorted(k.value for k in request.observation_kinds))} "
                  f"dataset_version={request.dataset_version} pages<={request.maximum_pages_per_kind}/kind "
                  "provider_calls=NONE database_writes=NONE")
            print("To acquire: --execute --accept-provider-terms (explicit owner authorization). "
                  "To prove an existing result: --verify.")
            return 0
        now = datetime.now(UTC)
        onboarding = onboard_bybit_btcusdt_perpetual_v1(database, captured_btcusdt_snapshot_v1(), now)
        print(f"onboarding already_onboarded={onboarding.already_onboarded}")
        request = build_request(onboarding.source_id)
        configuration = ProviderConfiguration(
            provider="bybit", base_url=PROVIDER_BASE_URL, terms_accepted=True, secret_reference=None,
            request_timeout_seconds=REQUEST_TIMEOUT_SECONDS,
            minimum_request_interval=MINIMUM_REQUEST_INTERVAL,
        )
        result = HistoricalAcquisitionService.for_postgres(database).acquire(request, configuration)
        path = write_manifest(out_dir, request, result, accepted_at=now)
        print(f"acquisition status={result.status.value} already_completed={result.already_completed} "
              f"raw={ {k.value: v for k, v in result.raw_counts.items()} } "
              f"rejected={result.rejected_count} failure_code={result.failure_code} "
              f"dataset_content_hash={result.dataset_content_hash} manifest={path.name}")
        return 0 if result.succeeded else 1
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())
