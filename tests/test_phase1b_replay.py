"""Offline-only checks for the one-day Phase 1B replay and its refusal boundaries."""

from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from scripts import phase1b_replay as phase
from tests.test_strategy_lab_e2e_fixture import day_csv
from trade_platform.bybit_public_archive_v1 import (
    ArchiveFileManifestV1,
    BybitPublicArchiveError,
    bybit_public_trade_archive_contract_v1,
)
from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1


def write_probe_input(
    root: Path, text: str | None = None, symbol: str = phase.SYMBOL,
) -> tuple[Path, Path]:
    """Generate an in-memory archive fixture, never a publisher claim."""
    contract = bybit_public_trade_archive_contract_v1()
    file_name = contract.file_name(symbol, phase.DAY)
    raw = root / file_name
    source = root / "synthetic-probe-source.manifest.json"
    body = text if text is not None else day_csv(phase.DAY, 37).replace(",BTCUSDT,", f",{symbol},")
    clear = body.encode("utf-8")
    compressed = gzip.compress(clear, mtime=0)
    raw.write_bytes(compressed)
    manifest = ArchiveFileManifestV1(
        source_id=str(contract.source_id),
        symbol=symbol,
        utc_day=phase.DAY.isoformat(),
        url=contract.url(symbol, phase.DAY),
        file_name=file_name,
        bytes=len(compressed),
        sha256=hashlib.sha256(compressed).hexdigest(),
        uncompressed_bytes=len(clear),
        uncompressed_sha256=hashlib.sha256(clear).hexdigest(),
        http_last_modified=None,
        http_etag=None,
        retrieved_at="2026-08-02T00:00:00+00:00",
    )
    source.write_text(json.dumps(asdict(manifest)), encoding="utf-8")
    return raw, source


class Phase1BReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_probe_reproves_same_identity_and_exact_grid_without_network(self) -> None:
        raw, manifest = write_probe_input(self.root)
        hashes = ("dataset_id", "dataset_content_hash", "chart_manifest_hash", "bar_logical_content_hash")
        first_root = self.root / "first"
        with patch("urllib.request.urlopen", side_effect=AssertionError("network is not permitted")):
            first = phase.replay(raw, manifest, first_root, mode="probe")
            second = phase.replay(raw, manifest, self.root / "second", mode="probe")
        self.assertEqual([first[key] for key in hashes], [second[key] for key in hashes])
        self.assertEqual(first["status"], "PROBE_ONLY")
        self.assertEqual(first["data_origin"], "SYNTHETIC_PROBE")
        self.assertEqual(first["evidence_tier"], "SYNTHETIC")
        self.assertFalse(first["strategy_scoring_enabled"])
        self.assertFalse(first["costs_verified"])
        self.assertFalse(first["live_trading_enabled"])
        self.assertEqual(first["coverage"], {
            "bars": 1440, "expected_bars": 1440, "missing_minutes": 0, "trades": 2880,
        })
        self.assertEqual(first["publication_lag"], "UNSET_PENDING_OWNER_DECISION_OR_5")
        self.assertEqual(first, json.loads((first_root / phase.RECEIPT_NAME).read_text()))
        store = ResearchFrameStoreV1(first_root / "data")
        frame = store.load_manifest(first["chart_manifest_hash"])
        self.assertTrue(all(row[2] is None for row in store.iter_rows(frame)))

    def test_public_replay_is_blocked_even_with_an_authorization_reference(self) -> None:
        raw, manifest = write_probe_input(self.root)
        for reference in (None, "arbitrary reference"):
            with (
                self.subTest(reference=reference),
                self.assertRaisesRegex(ValueError, "public_mode_blocked_source_rights_unverified"),
            ):
                phase.replay(raw, manifest, self.root / "no-public", mode="public", authorization_reference=reference)
        self.assertFalse((self.root / "no-public").exists())
        with self.assertRaisesRegex(ValueError, "probe_cannot_claim_public_authorization"):
            phase.replay(raw, manifest, self.root / "no-probe", mode="probe", authorization_reference="test-only")

    def test_rejects_mismatched_official_source_without_publishing(self) -> None:
        raw, manifest = write_probe_input(self.root)
        payload = json.loads(manifest.read_text())
        payload["url"] = payload["url"].replace("https://public.bybit.com/", "https://example.invalid/")
        manifest.write_text(json.dumps(payload))
        output = self.root / "refused"
        with self.assertRaisesRegex(ValueError, "source_manifest_not_predeclared_day"):
            phase.replay(raw, manifest, output, mode="probe")
        self.assertFalse(output.exists())

    def test_rejects_tampered_bytes_and_keeps_existing_output_unchanged(self) -> None:
        raw, manifest = write_probe_input(self.root)
        compressed = bytearray(raw.read_bytes())
        compressed[-8] ^= 0x01
        raw.write_bytes(compressed)
        with self.assertRaisesRegex(ValueError, "compressed_checksum_mismatch"):
            phase.replay(raw, manifest, self.root / "refused", mode="probe")
        self.assertFalse((self.root / "refused").exists())
        existing = self.root / "existing"
        existing.mkdir()
        original = existing / "original.txt"
        original.write_text("unchanged")
        with self.assertRaises(FileExistsError):
            phase.replay(raw, manifest, existing, mode="probe")
        self.assertEqual(original.read_text(), "unchanged")

    def test_rejects_duplicate_trade_and_never_fills_a_missing_minute(self) -> None:
        header, first, second, *rest = day_csv(phase.DAY, 37).splitlines()
        for lines, error, code in (
            ([header, first, first, second, *rest], BybitPublicArchiveError, "archive_trade_id_repeated"),
            ([header, *rest], ValueError, "minute_coverage_incomplete:1"),
        ):
            with self.subTest(code=code):
                raw, manifest = write_probe_input(self.root, "\n".join(lines) + "\n")
                with self.assertRaisesRegex(error, code):
                    phase.replay(raw, manifest, self.root / "refused", mode="probe")
                self.assertFalse((self.root / "refused").exists())

    def test_row_admission_counts_crlf_and_cr_records(self) -> None:
        for delimiter in ("\r\n", "\r"):
            with self.subTest(delimiter=repr(delimiter)):
                raw, manifest = write_probe_input(self.root, day_csv(phase.DAY, 37).replace("\n", delimiter))
                with (
                    patch.object(phase, "MAX_TRADE_ROWS", 2),
                    patch.object(phase, "CHUNK_BYTES", 89),
                    self.assertRaisesRegex(ValueError, "trade_rows_exceed_memory_budget"),
                ):
                    phase.replay(raw, manifest, self.root / "refused", mode="probe")
                self.assertFalse((self.root / "refused").exists())

    def test_decompressed_bound_is_enforced_before_canonical_derivation(self) -> None:
        raw, manifest = write_probe_input(self.root)
        payload = json.loads(manifest.read_text())
        payload["uncompressed_bytes"] = 1024
        manifest.write_text(json.dumps(payload))
        with self.assertRaisesRegex(ValueError, "uncompressed_size_mismatch"):
            phase.replay(raw, manifest, self.root / "refused", mode="probe")
        self.assertFalse((self.root / "refused").exists())

    def test_truncated_gzip_with_matching_compressed_receipt_does_not_publish(self) -> None:
        raw, manifest = write_probe_input(self.root)
        truncated = raw.read_bytes()[:-4]
        raw.write_bytes(truncated)
        payload = json.loads(manifest.read_text())
        payload["bytes"] = len(truncated)
        payload["sha256"] = hashlib.sha256(truncated).hexdigest()
        manifest.write_text(json.dumps(payload))
        with self.assertRaisesRegex(ValueError, "invalid_or_truncated_gzip"):
            phase.replay(raw, manifest, self.root / "refused", mode="probe")
        self.assertFalse((self.root / "refused").exists())

    def test_eth_and_sol_probes_are_deterministic_and_distinct_per_symbol(self) -> None:
        hashes = ("dataset_id", "dataset_content_hash", "chart_manifest_hash", "bar_logical_content_hash")
        receipts: dict[str, dict[str, object]] = {}
        for symbol in phase.ALLOWED_SYMBOLS:
            root = self.root / symbol
            root.mkdir()
            raw, manifest = write_probe_input(root, symbol=symbol)
            with patch("urllib.request.urlopen", side_effect=AssertionError("network is not permitted")):
                first = phase.replay(raw, manifest, root / "first", mode="probe", symbol=symbol)
                second = phase.replay(raw, manifest, root / "second", mode="probe", symbol=symbol)
            self.assertEqual([first[key] for key in hashes], [second[key] for key in hashes])
            self.assertEqual(first["symbol"], symbol)
            self.assertEqual(first["source"]["symbol"], symbol)
            self.assertEqual(first["coverage"]["bars"], 1440)
            self.assertEqual(first["status"], "PROBE_ONLY")
            receipts[symbol] = first
        # Identical synthetic bars may share a logical hash; symbol-bound identities may not.
        for key in hashes[:3]:
            self.assertEqual(len({receipts[s][key] for s in phase.ALLOWED_SYMBOLS}), 3, key)

    def test_symbol_mismatch_with_source_manifest_is_refused(self) -> None:
        raw, manifest = write_probe_input(self.root, symbol="ETHUSDT")
        for symbol in ("BTCUSDT", "SOLUSDT"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(
                ValueError, "source_manifest_not_predeclared_day"
            ):
                phase.replay(raw, manifest, self.root / "refused", mode="probe", symbol=symbol)
            self.assertFalse((self.root / "refused").exists())

    def test_unknown_symbol_is_refused_before_any_work(self) -> None:
        raw, manifest = write_probe_input(self.root)
        for symbol in ("XRPUSDT", "btcusdt", "", "BTCUSDT ", "../BTCUSDT"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError, "phase1b_symbol_not_allowed"):
                phase.replay(raw, manifest, self.root / "refused", mode="probe", symbol=symbol)
            self.assertFalse((self.root / "refused").exists())
        with self.assertRaisesRegex(ValueError, "phase1b_symbol_not_allowed"):
            phase.replay(raw, manifest, self.root / "refused", mode="public", symbol="XRPUSDT")
