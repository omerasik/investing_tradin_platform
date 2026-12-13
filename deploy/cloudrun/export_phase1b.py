"""Phase 1B export: the sealed real dataset -> research frames -> hosted evidence bucket + catalog.

Read-only toward the provider (no provider call, ever). It publishes the sealed Phase 1B dataset to the
terminal through the existing R2B research data plane, with no new format:

* ``export_dataset_frames_v1`` streams the sealed members into three content-addressed Parquet frames
  (OHLCV, REFERENCE_PRICE for mark/index, OPEN_INTEREST) under a scratch root;
* every frame is reconciled against PostgreSQL by an independent digest and fully re-hashed;
* objects and manifests are created in the evidence bucket (create-only, ``ifGenerationMatch=0``;
  an existing object must be byte-identical);
* only then are immutable rows written to ``research_frame_manifests`` -- the catalogue the terminal's
  SELECT-only account reads. The catalogue never references an object that is not already published.

Nothing is re-derived: market knowledge stays NULL and the source's granted tier (T1) is recorded as is.
The dataset must already pass the acquisition acceptance (sealed, complete, holdout-excluded, manifest
VERIFIED) before anything is written.

Modes: plan (default, read-only), ``--verify`` (read-only re-proof from the published bytes),
``--execute`` (the only mode that writes). Environment: OWNER_DSN, ACQUISITION_BUCKET, EVIDENCE_BUCKET.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import acquire_phase1b as acquisition

EXPECTED_ROWS = {"OHLCV": 1440, "REFERENCE_PRICE": 2880, "OPEN_INTEREST": 288}


def evidence_store_from_environment() -> Any:
    bucket = os.environ.get("EVIDENCE_BUCKET", "").strip()
    directory = os.environ.get("EXPORT_EVIDENCE_DIR", "").strip()
    if bucket and directory:
        raise SystemExit("evidence_store_ambiguous")
    if bucket:
        return acquisition.GcsObjectStore(bucket)
    if directory:
        return acquisition.DirectoryStore(Path(directory))
    raise SystemExit("evidence_store_not_configured")


def _sealed(database: Any, acquisition_store: Any, day: Any = None) -> tuple[Any, str]:
    """The acquisition acceptance, unchanged: sealed, complete, holdout-excluded, manifest VERIFIED."""
    verified = acquisition.verify_sealed_dataset(database, acquisition_store, day)
    request = acquisition.build_request(acquisition.planned_source_id(), day)
    sealed = acquisition._evidence(database).existing_sealed_dataset(request.source_id, request.dataset_version)
    if sealed is None:  # verify_sealed_dataset already refused this; defence in depth
        raise SystemExit("no_sealed_dataset_for_this_request")
    return sealed, verified


def _relative_files(store: Any, manifest: Any) -> list[tuple[str, Path]]:
    """Objects first, the manifest last, as bucket names (``v1/...``) and their scratch files."""
    files = [(f"v1/{item.relative_path()}", store.object_path(item)) for item in manifest.objects]
    files.append((f"v1/manifests/{manifest.manifest_hash}.json", store.manifest_path(manifest.manifest_hash)))
    return files


def _publish(evidence_store: Any, name: str, data: bytes) -> str:
    if evidence_store.create(name, data):
        return "created"
    if evidence_store.read(name) != data:
        raise SystemExit("evidence_object_conflict_with_existing_bytes")
    return "present"


def export_and_register(
    database: Any, acquisition_store: Any, evidence_store: Any, scratch: Path, progress: Any = print,
    day: Any = None,
) -> dict[str, Any]:
    from trade_platform.research_data_export_v1 import (
        PostgresResearchFrameCatalogV1,
        export_dataset_frames_v1,
        reconcile_frame_with_source_v1,
    )
    from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1

    sealed, _ = _sealed(database, acquisition_store, day)
    catalog = PostgresResearchFrameCatalogV1(database)
    registered = {row["frame_kind"]: row for row in catalog.manifests_for_dataset(sealed.dataset_version_id)}
    store = ResearchFrameStoreV1(scratch)
    manifests = export_dataset_frames_v1(database, store, sealed.dataset_version_id)
    if {kind: item.row_count for kind, item in manifests.items()} != EXPECTED_ROWS:
        raise SystemExit("exported_frames_do_not_match_the_expected_shape")
    progress(f"PROGRESS stage=exported frames={ {kind: item.row_count for kind, item in manifests.items()} }")
    for kind, manifest in sorted(manifests.items()):
        if (
            manifest.lineage.get("dataset_version_id") != str(sealed.dataset_version_id)
            or manifest.lineage.get("dataset_content_hash") != sealed.content_hash
        ):
            raise SystemExit(f"frame_lineage_mismatch:{kind}")
        if kind in registered and registered[kind]["manifest_hash"] != manifest.manifest_hash:
            raise SystemExit(f"frame_catalogued_with_a_different_identity:{kind}")
        if not reconcile_frame_with_source_v1(database, store, manifest).reconciled:
            raise SystemExit(f"frame_reconciliation_failed:{kind}")
        store.verify(manifest)
    progress("PROGRESS stage=reconciled frames=3 (independent PostgreSQL digest equals the Parquet digest)")
    published = {"created": 0, "present": 0}
    for _kind, manifest in sorted(manifests.items()):
        for name, path in _relative_files(store, manifest):
            published[_publish(evidence_store, name, path.read_bytes())] += 1
    progress(f"PROGRESS stage=published objects_created={published['created']} objects_present={published['present']}")
    for _kind, manifest in sorted(manifests.items()):
        catalog.register(manifest)
    return {
        "dataset_version_id": str(sealed.dataset_version_id),
        "dataset_content_hash": sealed.content_hash,
        "frames": {kind: item.manifest_hash for kind, item in sorted(manifests.items())},
        "published": published,
    }


def verify_export(
    database: Any, acquisition_store: Any, evidence_store: Any, scratch: Path, day: Any = None
) -> str:
    """Re-prove the catalogue and the published bytes without trusting the export run."""
    from trade_platform.research_data_export_v1 import (
        PostgresResearchFrameCatalogV1,
        reconcile_frame_with_source_v1,
    )
    from trade_platform.research_data_plane_v1 import FrameManifestV1, ResearchFrameStoreV1

    sealed, _ = _sealed(database, acquisition_store, day)
    rows = PostgresResearchFrameCatalogV1(database).manifests_for_dataset(sealed.dataset_version_id)
    # Only the three exported source frames are asserted; a later derived frame (for example a feature
    # frame built from them) may also be catalogued for the dataset and is not this export's concern.
    expected_rows = [row for row in rows if row["frame_kind"] in EXPECTED_ROWS]
    by_kind = {row["frame_kind"]: row for row in expected_rows}
    if len(expected_rows) != len(by_kind) or {kind: row["row_count"] for kind, row in by_kind.items()} != EXPECTED_ROWS:
        raise SystemExit("catalogued_frames_do_not_match_the_expected_shape")
    store = ResearchFrameStoreV1(scratch)
    for kind, row in sorted(by_kind.items()):
        raw = evidence_store.read(f"v1/manifests/{row['manifest_hash']}.json")
        if raw is None:
            raise SystemExit(f"published_manifest_missing:{kind}")
        manifest = FrameManifestV1.from_payload(json.loads(raw))
        if (
            manifest.manifest_hash != row["manifest_hash"]
            or not manifest.integrity_verified()
            or manifest.logical_content_hash != row["logical_content_hash"]
            or manifest.row_count != row["row_count"]
            or manifest.lineage.get("dataset_version_id") != str(sealed.dataset_version_id)
            or manifest.lineage.get("dataset_content_hash") != sealed.content_hash
        ):
            raise SystemExit(f"published_manifest_mismatch:{kind}")
        for item in manifest.objects:
            data = evidence_store.read(f"v1/{item.relative_path()}")
            if data is None:
                raise SystemExit(f"published_object_missing:{kind}")
            if len(data) != item.bytes or hashlib.sha256(data).hexdigest() != item.sha256:
                raise SystemExit(f"published_object_corrupt:{kind}")
            path = store.object_path(item)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        path = store.manifest_path(manifest.manifest_hash)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        store.verify(manifest)
        if not reconcile_frame_with_source_v1(database, store, manifest).reconciled:
            raise SystemExit(f"frame_reconciliation_failed:{kind}")
    frames = {kind: row["manifest_hash"][:16] for kind, row in sorted(by_kind.items())}
    return (f"EXPORT_VERIFIED frames={frames} rows={EXPECTED_ROWS} reconciled=true "
            f"dataset_content_hash={sealed.content_hash} tier=T1_RETROSPECTIVE market_knowledge_at=NULL")


def plan_line(database: Any, acquisition_store: Any, evidence_store: Any, day: Any = None) -> str:
    from trade_platform.research_data_export_v1 import PostgresResearchFrameCatalogV1

    try:
        sealed, _ = _sealed(database, acquisition_store, day)
    except SystemExit as refusal:
        return f"EXPORT_STATE acquisition_accepted=False reason={refusal} database_writes=NONE"
    rows = PostgresResearchFrameCatalogV1(database).manifests_for_dataset(sealed.dataset_version_id)
    published = sum(evidence_store.read(f"v1/manifests/{row['manifest_hash']}.json") is not None for row in rows)
    return (f"EXPORT_STATE acquisition_accepted=True catalogued_frames={ {r['frame_kind']: r['row_count'] for r in rows} } "
            f"published_manifests={published} provider_calls=NONE database_writes=NONE")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true", help="publish frames and register the catalogue (writes)")
    parser.add_argument("--verify", action="store_true", help="read-only re-proof of the catalogue and published bytes")
    parser.add_argument("--day", help="UTC day YYYY-MM-DD (2026-08-01..2026-08-18); default 2026-08-01")
    args = parser.parse_args(argv)
    if args.execute and args.verify:
        raise SystemExit("verify_and_execute_are_exclusive")
    day = acquisition.parse_day(args.day) if args.day else None
    dsn = os.environ.get("OWNER_DSN", "").strip()
    if not dsn:
        raise SystemExit("OWNER_DSN_required")
    acquisition.check_owner_dsn(dsn)
    acquisition_store = acquisition.store_from_environment()
    evidence_store = evidence_store_from_environment()

    from trade_platform.persistence import PostgresDatabase

    database = PostgresDatabase(dsn)
    try:
        acquisition.check_database(database)
        with tempfile.TemporaryDirectory(prefix="phase1b-export-") as scratch:
            if args.verify:
                print(verify_export(database, acquisition_store, evidence_store, Path(scratch), day))
            elif args.execute:
                size_before = acquisition.database_size_bytes(database)
                summary = export_and_register(
                    database, acquisition_store, evidence_store, Path(scratch),
                    progress=lambda message: print(message, flush=True), day=day,
                )
                print(f"EXPORT_COMPLETE {json.dumps(summary, sort_keys=True)}")
                size_after = acquisition.database_size_bytes(database)  # includes catalogue rows
                print(f"EXPORT_MEASURED database_bytes_before={size_before} database_bytes_after={size_after} "
                      f"growth_bytes={size_after - size_before}")
            else:
                print(plan_line(database, acquisition_store, evidence_store, day))
                print("PLAN publish_frames=OHLCV,REFERENCE_PRICE,OPEN_INTEREST provider_calls=NONE "
                      "database_writes=NONE (plan mode). To publish: --execute. To prove: --verify.")
        return 0
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())
