"""Probe one predeclared day for an allow-listed symbol using a local synthetic archive.

This offline probe preserves the archive contract and canonical identities.
Public-source replay remains disabled until source rights are verified.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import zlib
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from trade_platform.bybit_public_archive_v1 import ArchiveFileManifestV1
    from trade_platform.research_data_plane_v1 import FrameManifestV1, ResearchFrameStoreV1


SYMBOL = "BTCUSDT"  # default symbol
ALLOWED_SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
DAY = date(2026, 8, 1)
BAR_COUNT = 1440
MAX_COMPRESSED_BYTES = 128 * (1 << 20)
MAX_UNCOMPRESSED_BYTES = 1 << 30
# Canonical derivation currently retains parsed trades in memory. Report a
# refusal rather than beginning an unqualified large derivation.
MAX_TRADE_ROWS = 750_000
MAX_SOURCE_MANIFEST_BYTES = 8 * 1024
MAX_OUTPUT_BYTES = MAX_COMPRESSED_BYTES + 16 * (1 << 20)
CHUNK_BYTES = 1 << 20
RECEIPT_NAME = "phase1b-replay.json"
SCHEMA_VERSION = "phase1b-public-day-replay-v1"


def _require_symbol(symbol: object) -> str:
    if type(symbol) is not str or symbol not in ALLOWED_SYMBOLS:
        raise ValueError("phase1b_symbol_not_allowed")
    return symbol


def _local_file(path: Path) -> None:
    if path.resolve() != path.absolute() or not path.is_file():
        raise ValueError("phase1b_requires_regular_unlinked_input_file")


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("phase1b_source_manifest_duplicate_field")
        value[key] = item
    return value


def _source_manifest(path: Path, symbol: str) -> ArchiveFileManifestV1:
    from trade_platform.bybit_public_archive_v1 import (
        ArchiveFileManifestV1,
        bybit_public_trade_archive_contract_v1,
    )

    _local_file(path)
    with path.open("rb") as handle:
        raw = handle.read(MAX_SOURCE_MANIFEST_BYTES + 1)
    if len(raw) > MAX_SOURCE_MANIFEST_BYTES:
        raise ValueError("phase1b_source_manifest_exceeds_limit")
    try:
        manifest = ArchiveFileManifestV1(**json.loads(raw, object_pairs_hook=_unique_pairs))
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("phase1b_source_manifest_invalid") from error
    contract = bybit_public_trade_archive_contract_v1()
    if (
        manifest.source_id != str(contract.source_id)
        or manifest.symbol != symbol
        or manifest.utc_day != DAY.isoformat()
        or manifest.file_name != contract.file_name(symbol, DAY)
        or manifest.url != contract.url(symbol, DAY)
    ):
        raise ValueError("phase1b_source_manifest_not_predeclared_day")
    for value, maximum in (
        (manifest.bytes, MAX_COMPRESSED_BYTES),
        (manifest.uncompressed_bytes, MAX_UNCOMPRESSED_BYTES),
    ):
        if type(value) is not int or not 0 < value <= maximum:
            raise ValueError("phase1b_source_manifest_size_out_of_bounds")
    for digest in (manifest.sha256, manifest.uncompressed_sha256):
        if not isinstance(digest, str) or re.fullmatch(r"[a-f0-9]{64}", digest) is None:
            raise ValueError("phase1b_source_manifest_digest_invalid")
    if any(v is not None and not isinstance(v, str) for v in (
        manifest.http_last_modified, manifest.http_etag
    )):
        raise ValueError("phase1b_source_manifest_http_fields_invalid")
    try:
        retrieved = datetime.fromisoformat(manifest.retrieved_at)
    except (TypeError, ValueError) as error:
        raise ValueError("phase1b_source_manifest_retrieval_time_invalid") from error
    if (
        retrieved.utcoffset() != timedelta()
        or retrieved < datetime.combine(DAY + timedelta(days=1), datetime.min.time(), UTC)
    ):
        raise ValueError("phase1b_source_manifest_retrieval_time_invalid")
    return manifest


def _copy_verified_input(source: Path, destination: Path, manifest: ArchiveFileManifestV1) -> None:
    _local_file(source)
    if source.stat().st_size != manifest.bytes:
        raise ValueError("phase1b_compressed_size_mismatch")
    destination.parent.mkdir(parents=True)
    checksum = hashlib.sha256()
    size = 0
    with source.open("rb") as read, destination.open("xb") as write:
        while chunk := read.read(CHUNK_BYTES):
            size += len(chunk)
            if size > manifest.bytes:
                raise ValueError("phase1b_compressed_size_mismatch")
            checksum.update(chunk)
            write.write(chunk)
    if size != manifest.bytes or checksum.hexdigest() != manifest.sha256:
        raise ValueError("phase1b_compressed_checksum_mismatch")


def _verify_expansion(path: Path, manifest: ArchiveFileManifestV1) -> int:
    """Bound and prove decompression before the canonical derivation reopens it."""
    checksum = hashlib.sha256()
    size = newlines = 0
    last = b""
    try:
        with gzip.open(path, "rb") as handle:
            while chunk := handle.read(CHUNK_BYTES):
                size += len(chunk)
                if size > manifest.uncompressed_bytes:
                    raise ValueError("phase1b_uncompressed_size_mismatch")
                # Count the physical line endings accepted by the canonical CSV
                # reader, including CR-only files and CRLF across chunk edges.
                newlines += chunk.count(b"\n") + chunk.count(b"\r") - chunk.count(b"\r\n")
                if last == b"\r" and chunk.startswith(b"\n"):
                    newlines -= 1
                if newlines > MAX_TRADE_ROWS + 1:
                    raise ValueError("phase1b_trade_rows_exceed_memory_budget")
                last = chunk[-1:]
                checksum.update(chunk)
    except (OSError, EOFError, zlib.error) as error:
        raise ValueError("phase1b_invalid_or_truncated_gzip") from error
    if size != manifest.uncompressed_bytes or checksum.hexdigest() != manifest.uncompressed_sha256:
        raise ValueError("phase1b_uncompressed_checksum_mismatch")
    # Account for the header and a final row without a trailing newline.
    trade_rows = newlines + int(last not in {b"\n", b"\r"}) - 1
    if not 0 < trade_rows <= MAX_TRADE_ROWS:
        raise ValueError("phase1b_trade_row_count_out_of_bounds")
    return trade_rows


def _coverage(store: ResearchFrameStoreV1, manifest: FrameManifestV1, expected_trade_rows: int) -> dict[str, Any]:
    first = datetime.combine(DAY, datetime.min.time(), UTC)
    step = timedelta(minutes=1)
    seen: set[int] = set()
    trades = 0
    for row in store.iter_rows(manifest):
        at, close, knowledge = row[:3]
        minute = (at - first) // step
        if (
            not 0 <= minute < BAR_COUNT
            or minute in seen
            or at != first + minute * step
            or close != at + step
            or knowledge is not None
        ):
            raise ValueError("phase1b_invalid_minute_grid_or_knowledge_time")
        seen.add(minute)
        trades += int(row[9])
    if trades != expected_trade_rows:
        raise ValueError("phase1b_trade_bar_accounting_mismatch")
    missing = BAR_COUNT - len(seen)
    if missing:
        raise ValueError(f"phase1b_minute_coverage_incomplete:{missing}")
    return {"bars": len(seen), "expected_bars": BAR_COUNT, "missing_minutes": missing, "trades": trades}


def _replay(archive: Path, manifest: ArchiveFileManifestV1, stage: Path, symbol: str) -> dict[str, Any]:
    from trade_platform.bybit_public_archive_v1 import (
        ARCHIVE_BAR_SEMANTIC_VERSION_V1,
        ARCHIVE_NORMALIZATION_SEMANTIC_VERSION_V1,
        T2_PUBLICATION_LAG_SLOT_V1,
        _file_paths,
        bybit_public_trade_archive_contract_v1,
    )
    from trade_platform.public_archive_research_bars_v1 import (
        build_research_bar_dataset_v1,
        derive_archive_day_bars_v1,
        load_research_bar_dataset_v1,
    )
    from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1

    source = bybit_public_trade_archive_contract_v1()
    archive_root = stage / "archive"
    raw, _, manifest_path = _file_paths(archive_root, source, symbol, DAY)
    _copy_verified_input(archive, raw, manifest)
    trade_rows = _verify_expansion(raw, manifest)
    manifest_path.write_text(json.dumps(asdict(manifest), sort_keys=True), encoding="utf-8")
    store = ResearchFrameStoreV1(stage / "data")
    day = derive_archive_day_bars_v1(archive_root, manifest, store=store)
    coverage = _coverage(store, store.load_manifest(day.bar_frame_manifest_hash), trade_rows)
    dataset = build_research_bar_dataset_v1(
        archive_root, symbol, DAY, DAY, store=store, require_continuous=True,
    )
    verified = load_research_bar_dataset_v1(store, dataset.dataset_version_id)
    if dataset != verified:
        raise ValueError("phase1b_canonical_dataset_reverification_failed")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "PROBE_ONLY",
        "data_origin": "SYNTHETIC_PROBE",
        "evidence_tier": "SYNTHETIC",
        "symbol": symbol,
        "utc_day": DAY.isoformat(),
        "dataset_id": str(dataset.dataset_version_id),
        "dataset_content_hash": dataset.content_hash,
        "chart_manifest_hash": dataset.bar_frame_manifest_hash,
        "bar_logical_content_hash": day.bar_logical_content_hash,
        "coverage": coverage,
        "source": asdict(manifest),
        "normalization_version": ARCHIVE_NORMALIZATION_SEMANTIC_VERSION_V1,
        "bar_version": ARCHIVE_BAR_SEMANTIC_VERSION_V1,
        "authorization_reference": None,
        "publication_lag": T2_PUBLICATION_LAG_SLOT_V1,
        "strategy_scoring_enabled": False,
        "costs_verified": False,
        "live_trading_enabled": False,
        "storage": {
            "compressed_bytes": manifest.bytes,
            "uncompressed_bytes": manifest.uncompressed_bytes,
            "chart_parquet_bytes": store.load_manifest(dataset.bar_frame_manifest_hash).total_bytes,
        },
    }


def _peak_rss_bytes() -> int | None:
    if sys.platform != "linux":
        return None
    import resource

    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024


def replay(
    archive: Path, source_manifest: Path, output: Path, *, mode: str, authorization_reference: str | None = None,
    symbol: str = SYMBOL,
) -> dict[str, Any]:
    """Publish a bounded sealed synthetic root from an offline probe receipt."""
    _require_symbol(symbol)
    if mode not in {"probe", "public"}:
        raise ValueError("phase1b_invalid_replay_mode")
    if mode == "public":
        raise ValueError("phase1b_public_mode_blocked_source_rights_unverified")
    if mode == "probe" and authorization_reference is not None:
        raise ValueError("phase1b_probe_cannot_claim_public_authorization")
    if output.parent.resolve() != output.parent.absolute() or not output.parent.is_dir():
        raise ValueError("phase1b_requires_existing_unlinked_output_parent")

    manifest = _source_manifest(source_manifest, symbol)
    start, cpu = time.perf_counter(), time.process_time()
    output.mkdir(mode=0o700, exist_ok=False)
    try:
        with tempfile.TemporaryDirectory(prefix=".phase1b-", dir=output.parent) as temp:
            stage = Path(temp) / "sealed"
            stage.mkdir(mode=0o700)
            receipt = _replay(archive, manifest, stage, symbol)
            storage = sum(path.stat().st_size for path in stage.rglob("*") if path.is_file())
            receipt["storage"]["artifact_bytes_before_receipt"] = storage
            receipt["measurements"] = {
                "wall_seconds": time.perf_counter() - start,
                "cpu_seconds": time.process_time() - cpu,
                "peak_rss_bytes": _peak_rss_bytes(),
            }
            payload = json.dumps(receipt, sort_keys=True, indent=2) + "\n"
            if storage + len(payload.encode("utf-8")) > MAX_OUTPUT_BYTES:
                raise ValueError("phase1b_artifact_exceeds_storage_budget")
            (stage / RECEIPT_NAME).write_text(payload, encoding="utf-8")
            stage.rename(output)
    except BaseException:
        output.rmdir()
        raise
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("probe", "public"), required=True)
    parser.add_argument("--authorization-reference")
    parser.add_argument("--symbol", default=SYMBOL)
    args = parser.parse_args()
    for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[variable] = "1"
    import pyarrow as pa

    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    result = replay(
        args.archive, args.source_manifest, args.output, mode=args.mode,
        authorization_reference=args.authorization_reference, symbol=args.symbol,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
