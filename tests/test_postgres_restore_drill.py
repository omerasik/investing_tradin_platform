"""Offline tests for deploy/oci/postgres_restore_drill.py (injected runner, tmp files)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "postgres_restore_drill_under_test", ROOT / "deploy" / "oci" / "postgres_restore_drill.py"
)
assert _spec is not None and _spec.loader is not None
rd = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = rd
_spec.loader.exec_module(rd)

SCRATCH = "postgresql://" + "127.0.0.1" + ":5432/" + "restore_drill_a"
TABLES = rd._critical_tables()


class FakeRunner:
    def __init__(self, codes: list[int] | None = None, tables: Sequence[str] | None = None, revision: str = "20261030_0078") -> None:
        self.codes = codes or [0, 0]
        self.tables = list(TABLES if tables is None else tables)
        self.revision = revision
        self.pipelines: list[tuple[list[list[str]], Path]] = []
        self.captured: list[list[str]] = []

    def pipeline(self, commands: Sequence[Sequence[str]], stdin_path: Path, env: Mapping[str, str]) -> list[int]:
        self.pipelines.append(([list(c) for c in commands], stdin_path))
        return self.codes

    def capture(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.captured.append(list(argv))
        if "alembic_version" in argv[-1]:
            return 0, self.revision + "\n"
        return 0, "\n".join(self.tables) + "\n"


class RestoreDrillTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        body = b"ciphertext-bytes"
        self.enc = self.base / "pg-20261201T024000Z.dump.age"
        self.enc.write_bytes(body)
        self.manifest = self.base / "manifest.json"
        self._write_manifest(hashlib.sha256(body).hexdigest(), len(body))
        self.identity = self.base / "identity.txt"
        self.identity.write_text("placeholder", encoding="utf-8")
        os.chmod(self.identity, 0o600)

    def _write_manifest(self, sha: str, size: int) -> None:
        self.manifest.write_text(
            json.dumps(
                {"format": rd.MANIFEST_FORMAT, "created_utc": "20261201T024000Z", "object": self.enc.name,
                 "sha256": sha, "size_bytes": size}
            ),
            encoding="utf-8",
        )

    def _run(self, runner=None, **kw):
        runner = runner or FakeRunner()
        args = {
            "encrypted": self.enc, "manifest_path": self.manifest, "identity": self.identity,
            "scratch_dsn": SCRATCH, "runner": runner, "environ": {"PATH": "/usr/bin"},
            "now": lambda: datetime(2026, 12, 7, tzinfo=UTC),
        }
        args.update(kw)
        return rd.run_drill(**args), runner

    def test_sanity_only_receipt_is_honest(self) -> None:
        receipt, runner = self._run()
        self.assertEqual(receipt["status"], rd.STATUS_SANITY_ONLY)
        self.assertIs(receipt["production_ready"], False)
        self.assertNotIn("PRODUCTION_READY", json.dumps(receipt))
        self.assertFalse(receipt["source_reconciliation"]["performed"])
        self.assertEqual(receipt["schema_sanity"]["alembic_revision"], "20261030_0078")
        cmds, stdin = runner.pipelines[0]
        self.assertEqual(stdin, self.enc)
        self.assertEqual(cmds[0][:3], ["age", "--decrypt", "-i"])
        self.assertEqual(cmds[1][0], "pg_restore")
        self.assertIn("--no-owner", cmds[1])
        self.assertNotIn(str(self.identity), json.dumps(receipt))

    def test_source_reconciliation_called(self) -> None:
        source = "postgresql://" + "127.0.0.1/trade_src"
        seen = []

        def verifier(src: str, dst: str) -> dict[str, object]:
            seen.append((src, dst))
            return {"reconciliation": "MATCHED", "alembic_revision": "20261030_0078", "tables": {"a": {}}}

        receipt, _ = self._run(source_dsn=source, verifier=verifier)
        self.assertEqual(seen, [(source, SCRATCH)])
        self.assertEqual(receipt["status"], rd.STATUS_SOURCE_RECONCILED)
        self.assertIs(receipt["production_ready"], False)

    def test_reconciliation_failure_and_revision_mismatch_fail(self) -> None:
        source = "postgresql://" + "127.0.0.1/trade_src"

        def boom(src: str, dst: str) -> dict[str, object]:
            raise RuntimeError("restore_table_mismatch:x")

        with self.assertRaises(rd.DrillError):
            self._run(source_dsn=source, verifier=boom)
        with self.assertRaises(rd.DrillError):
            self._run(source_dsn=source, verifier=lambda s, d: {"reconciliation": "MATCHED", "alembic_revision": "other"})

    def test_sha_and_size_mismatch_refused_before_decrypt(self) -> None:
        self._write_manifest("0" * 64, len(b"ciphertext-bytes"))
        runner = FakeRunner()
        with self.assertRaisesRegex(rd.DrillError, "sha256_mismatch"):
            self._run(runner)
        self.assertEqual(runner.pipelines, [])
        self._write_manifest(hashlib.sha256(b"ciphertext-bytes").hexdigest(), 3)
        with self.assertRaisesRegex(rd.DrillError, "size_mismatch"):
            self._run(runner)
        self.assertEqual(runner.pipelines, [])

    def test_bad_manifest(self) -> None:
        self.manifest.write_text("{}", encoding="utf-8")
        with self.assertRaises(rd.DrillError):
            self._run()
        self.manifest.write_text("not json", encoding="utf-8")
        with self.assertRaises(rd.DrillError):
            self._run()

    def test_identity_permissions_and_missing(self) -> None:
        os.chmod(self.identity, 0o644)
        with self.assertRaisesRegex(rd.DrillError, "accessible"):
            self._run()
        os.chmod(self.identity, 0o640)
        with self.assertRaises(rd.DrillError):
            self._run()
        with self.assertRaises(rd.DrillError):
            self._run(identity=self.base / "missing")

    def test_scratch_dsn_rules(self) -> None:
        def dsn(host: str, db: str, auth: str = "", query: str = "") -> str:
            return "postgresql://" + auth + host + "/" + db + query

        for bad in (
            dsn("db.example.org", "restore_drill_a"),
            dsn("127.0.0.1", "trade_platform"),
            dsn("127.0.0.1", "restore_drill_a", auth="user:" + "pw" + "@"),
            dsn("127.0.0.1", "restore_drill_a", query="?host=db.example.org"),
            dsn("127.0.0.1", "restore_drill_a", query="?password=" + "x"),
            "postgresql:///restore_drill_a",
            "host=127.0.0.1 dbname=restore_drill_a",
            dsn("127.0.0.1", "restore_drill_a/extra"),
        ):
            with self.subTest(bad=bad), self.assertRaises(rd.DrillError):
                rd.validate_scratch_dsn(bad)
        self.assertEqual(rd.validate_scratch_dsn(dsn("localhost", "restore_drill_b", auth="drill@")), "restore_drill_b")
        self.assertEqual(rd.validate_scratch_dsn(dsn("[::1]", "restore_drill_b")), "restore_drill_b")
        with self.assertRaises(rd.DrillError):
            rd.validate_scratch_dsn(dsn("localhost", "x_a"), safe_prefix="x_")

    def test_unsafe_dsn_stops_before_any_command(self) -> None:
        runner = FakeRunner()
        with self.assertRaises(rd.DrillError):
            self._run(runner, scratch_dsn="postgresql://" + "127.0.0.1/trade_platform")
        self.assertEqual(runner.pipelines, [])

    def test_pipeline_failure_closed(self) -> None:
        with self.assertRaisesRegex(rd.DrillError, "restore_pipeline_failed"):
            self._run(FakeRunner(codes=[1, 0]))
        with self.assertRaisesRegex(rd.DrillError, "restore_pipeline_failed"):
            self._run(FakeRunner(codes=[0, 1]))

    def test_missing_tables_fail(self) -> None:
        with self.assertRaisesRegex(rd.DrillError, "critical_tables_missing"):
            self._run(FakeRunner(tables=TABLES[1:]))

    def test_main_writes_receipt_and_fails_closed(self) -> None:
        receipt_path = self.base / "receipt.json"
        argv = ["--encrypted", str(self.enc), "--manifest", str(self.manifest),
                "--identity-file", str(self.identity), "--scratch-dsn", "postgresql://" + "127.0.0.1/prod"]
        self.assertEqual(rd.main([*argv, "--receipt", str(receipt_path)]), 1)
        self.assertFalse(receipt_path.exists())


if __name__ == "__main__":
    unittest.main()
