"""Refusal boundaries of the Phase 1A disposable synthetic harness."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import phase1a_fixture as fixture


class Phase1AFixtureSafetyTests(unittest.TestCase):
    def test_existing_unmarked_state_is_neither_claimed_nor_modified(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            evidence = root / "existing-data"
            evidence.write_bytes(b"untouched")
            with self.assertRaisesRegex(ValueError, "refuses_existing_data_root"):
                fixture._isolated_root(root, initialize=True)
            self.assertFalse((root / fixture.FIXTURE_MARKER).exists())
            self.assertEqual(evidence.read_bytes(), b"untouched")

    def test_external_dataset_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            top = Path(temporary).resolve()
            root = top / "isolation"
            fixture._isolated_root(root, initialize=True)
            foreign = top / "not-a-fixture"
            foreign.mkdir()
            (root / "data").symlink_to(foreign, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "must_not_include_symlinks"):
                fixture._fixture_bytes(root)

    def test_dsn_cannot_retarget_fixture_to_other_server_or_database(self):
        for dsn in (
            "postgresql://phase1a_owner@192.0.2.1:5432/trade_phase1a_fixture",
            "postgresql://phase1a_owner@127.0.0.1:5432/postgres",
            "postgresql://postgres@127.0.0.1:5432/trade_phase1a_fixture",
            "postgresql://phase1a_owner@127.0.0.1:5432/trade_phase1a_fixture?hostaddr=192.0.2.1",
        ):
            with self.subTest(dsn=dsn), patch("psycopg.connect") as connect:
                with (
                    self.assertRaisesRegex(ValueError, "requires_dedicated_loopback_fixture_dsn"),
                    fixture._fixture_database(dsn, fixture.OWNER),
                ):
                    self.fail("unsafe database was accepted")
                connect.assert_not_called()
