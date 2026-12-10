"""Phase 1B bounded acquisition: Bybit V5 public REST, BTCUSDT linear perpetual, 2026-08-01 UTC.

One operator-invoked run of the existing ``HistoricalAcquisitionService`` (no new HTTP,
pagination, normalization or sealing logic). Two modes:

* ``--plan`` (default): validates the window, holdout bound, request fingerprint and the
  database identity, prints the plan and exits. No provider call, no database write.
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


def write_manifest(out_dir: Path, request: Any, result: Any, *, accepted_at: datetime) -> Path:
    """Immutable provenance record; an existing file is never overwritten."""
    manifest = {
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
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"manifest-{request.idempotency_key[:16]}-{result.status.value.lower()}.json"
    with path.open("x", encoding="utf-8") as handle:  # "x": fail if it already exists
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--accept-provider-terms", action="store_true")
    args = parser.parse_args(argv)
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
        if not args.execute:
            request = build_request(None)
            print(f"PLAN window={request.start.isoformat()}..{request.end.isoformat()} "
                  f"kinds={','.join(sorted(k.value for k in request.observation_kinds))} "
                  f"dataset_version={request.dataset_version} pages<={request.maximum_pages_per_kind}/kind "
                  "provider_calls=NONE database_writes=NONE")
            print("To acquire: --execute --accept-provider-terms (explicit owner authorization).")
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
        path = write_manifest(Path(os.environ.get("ACQUISITION_OUT_DIR", "/out")), request, result, accepted_at=now)
        print(f"acquisition status={result.status.value} already_completed={result.already_completed} "
              f"raw={ {k.value: v for k, v in result.raw_counts.items()} } "
              f"rejected={result.rejected_count} failure_code={result.failure_code} "
              f"dataset_content_hash={result.dataset_content_hash} manifest={path.name}")
        return 0 if result.succeeded else 1
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())
