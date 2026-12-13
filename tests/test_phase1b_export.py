"""Phase 1B export: sealed dataset -> frames -> evidence store + catalogue, read back as the terminal does."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import tests.test_research_data_plane_postgres as base

_SPEC = importlib.util.spec_from_file_location(
    "phase1b_export", Path(__file__).resolve().parents[1] / "deploy" / "cloudrun" / "export_phase1b.py"
)
assert _SPEC is not None and _SPEC.loader is not None
exporter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(exporter)

FIXTURE_ROWS = {"OHLCV": 12, "REFERENCE_PRICE": 24, "OPEN_INTEREST": 3}


class ExportConfigurationTests(unittest.TestCase):
    def test_evidence_store_selection_is_explicit(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit) as raised:
            exporter.evidence_store_from_environment()
        self.assertEqual(str(raised.exception), "evidence_store_not_configured")
        with mock.patch.dict(os.environ, {"EVIDENCE_BUCKET": "b", "EXPORT_EVIDENCE_DIR": "/x"}, clear=True), \
                self.assertRaises(SystemExit) as raised:
            exporter.evidence_store_from_environment()
        self.assertEqual(str(raised.exception), "evidence_store_ambiguous")
        with mock.patch.dict(os.environ, {"EVIDENCE_BUCKET": "proj-evidence"}, clear=True):
            self.assertIsInstance(exporter.evidence_store_from_environment(), exporter.acquisition.GcsObjectStore)

    def test_existing_object_must_be_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = exporter.acquisition.DirectoryStore(Path(directory))
            self.assertEqual(exporter._publish(store, "v1/objects/ab/x.parquet", b"one"), "created")
            self.assertEqual(exporter._publish(store, "v1/objects/ab/x.parquet", b"one"), "present")
            with self.assertRaises(SystemExit) as raised:
                exporter._publish(store, "v1/objects/ab/x.parquet", b"two")
            self.assertEqual(str(raised.exception), "evidence_object_conflict_with_existing_bytes")

    def test_directory_store_refuses_names_outside_its_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = exporter.acquisition.DirectoryStore(Path(directory))
            for name in ("../x", "/abs", "v1/../../x"):
                with self.assertRaises(SystemExit):
                    store.create(name, b"x")

    def test_plan_reports_a_refused_acquisition_without_writing(self) -> None:
        with mock.patch.object(exporter, "_sealed", side_effect=SystemExit("manifest_missing")):
            line = exporter.plan_line(object(), object(), object())
        self.assertIn("acquisition_accepted=False reason=manifest_missing database_writes=NONE", line)

    def test_day_is_threaded_to_the_acquisition_acceptance_and_the_holdout_day_is_refused(self) -> None:
        for day in ("2026-08-19", "2026-08-20", "bad"):
            with mock.patch.dict(os.environ, {"OWNER_DSN": "x"}), self.assertRaises(SystemExit) as raised:
                exporter.main(["--day", day])
            self.assertTrue(str(raised.exception).startswith("day_"), str(raised.exception))
        seen: list[object] = []
        day = exporter.acquisition.parse_day("2026-08-02")
        with mock.patch.object(exporter.acquisition, "verify_sealed_dataset",
                               side_effect=lambda _db, _store, d=None: seen.append(d) or "OK"), \
                mock.patch.object(exporter.acquisition, "build_request", side_effect=SystemExit("stop")), \
                self.assertRaises(SystemExit):
            exporter._sealed(object(), object(), day)
        self.assertEqual(seen, [day])

    def test_execute_and_verify_are_exclusive(self) -> None:
        with mock.patch.dict(os.environ, {"OWNER_DSN": "x"}), self.assertRaises(SystemExit) as raised:
            exporter.main(["--execute", "--verify"])
        self.assertEqual(str(raised.exception), "verify_and_execute_are_exclusive")


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
@unittest.skipUnless(base._ANALYTICS, "analytics extra (pyarrow, duckdb) not installed")
class Phase1BExportPostgresTests(base.ResearchDataPlanePostgresTests):
    """Reuses the R2B sealed-dataset fixture; adds the publish/catalogue/terminal-read proof."""

    def _patched(self):
        sealed = SimpleNamespace(dataset_version_id=self.dataset.dataset_version_id, content_hash=self.dataset.content_hash)
        return (
            mock.patch.object(exporter, "_sealed", return_value=(sealed, "ACQUISITION_VERIFIED")),
            mock.patch.object(exporter, "EXPECTED_ROWS", FIXTURE_ROWS),
        )

    def _export(self, evidence: Path) -> dict:
        store = exporter.acquisition.DirectoryStore(evidence)
        with tempfile.TemporaryDirectory() as scratch:
            return exporter.export_and_register(self.database, object(), store, Path(scratch), progress=lambda _m: None)

    def test_export_publishes_catalogues_verifies_and_is_idempotent(self) -> None:
        sealed_patch, shape_patch = self._patched()
        with tempfile.TemporaryDirectory() as directory, sealed_patch, shape_patch:
            evidence = Path(directory)
            first = self._export(evidence)
            self.assertEqual(set(first["frames"]), set(FIXTURE_ROWS))
            self.assertGreater(first["published"]["created"], 0)
            self.assertEqual(first["published"]["present"], 0)
            again = self._export(evidence)
            self.assertEqual(again["frames"], first["frames"])
            self.assertEqual(again["published"]["created"], 0)
            self.assertEqual(len(list((evidence / "v1" / "manifests").glob("*.json"))), 3)
            store = exporter.acquisition.DirectoryStore(evidence)
            with tempfile.TemporaryDirectory() as scratch:
                text = exporter.verify_export(self.database, object(), store, Path(scratch))
            self.assertIn("EXPORT_VERIFIED", text)
            self.assertIn("reconciled=true", text)
            self.assertIn("market_knowledge_at=NULL", text)

    def test_the_terminal_reads_the_published_frame_through_its_own_catalogue_path(self) -> None:
        from trade_platform.instrument_chart_v1 import list_chart_series_v1, read_chart_series_v1

        sealed_patch, shape_patch = self._patched()
        with tempfile.TemporaryDirectory() as directory, sealed_patch, shape_patch:
            evidence = Path(directory)
            self._export(evidence)
            with self.database.transaction() as connection, connection.cursor() as cursor:
                items = list_chart_series_v1(cursor).items
            series = next(item for item in items if item.dataset_version_id == self.dataset.dataset_version_id)
            self.assertEqual(series.frame_kind, "OHLCV")
            self.assertEqual(series.row_count, FIXTURE_ROWS["OHLCV"])
            view = read_chart_series_v1(series, research_root=evidence, instrument=None, max_points=50)
            self.assertEqual(view.state, "AVAILABLE")
            self.assertEqual(view.bars_in_frame_for_instrument, FIXTURE_ROWS["OHLCV"])

    def test_tampered_or_missing_published_evidence_fails_verification(self) -> None:
        sealed_patch, shape_patch = self._patched()
        with tempfile.TemporaryDirectory() as directory, sealed_patch, shape_patch:
            evidence = Path(directory)
            self._export(evidence)
            store = exporter.acquisition.DirectoryStore(evidence)
            victim = next((evidence / "v1" / "objects").rglob("*.parquet"))
            original = victim.read_bytes()
            victim.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            with tempfile.TemporaryDirectory() as scratch, self.assertRaises(SystemExit) as raised:
                exporter.verify_export(self.database, object(), store, Path(scratch))
            self.assertTrue(str(raised.exception).startswith("published_object_corrupt:"), str(raised.exception))
            victim.write_bytes(original)
            next((evidence / "v1" / "manifests").glob("*.json")).unlink()
            with tempfile.TemporaryDirectory() as scratch, self.assertRaises(SystemExit) as raised:
                exporter.verify_export(self.database, object(), store, Path(scratch))
            self.assertTrue(str(raised.exception).startswith("published_manifest_missing:"))

    def test_a_conflicting_existing_object_aborts_before_the_catalogue_is_written(self) -> None:
        sealed_patch, shape_patch = self._patched()
        with tempfile.TemporaryDirectory() as directory, sealed_patch, shape_patch:
            evidence = Path(directory)
            self._export(evidence)
            victim = next((evidence / "v1" / "objects").rglob("*.parquet"))
            victim.write_bytes(b"not the frame")
            with self.assertRaises(SystemExit) as raised:
                self._export(evidence)
            self.assertEqual(str(raised.exception), "evidence_object_conflict_with_existing_bytes")

    def test_an_unexpected_frame_shape_is_refused_before_anything_is_published(self) -> None:
        sealed_patch, _ = self._patched()
        with tempfile.TemporaryDirectory() as directory, sealed_patch:
            with self.assertRaises(SystemExit) as raised:
                self._export(Path(directory))
            self.assertEqual(str(raised.exception), "exported_frames_do_not_match_the_expected_shape")
            self.assertFalse((Path(directory) / "v1").exists())


if __name__ == "__main__":
    unittest.main()
