"""Offline tests for deploy/oci/postgres_backup.py (injected runner and object store)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from collections.abc import Mapping, Sequence
from configparser import ConfigParser
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "oci"
_spec = importlib.util.spec_from_file_location("postgres_backup_under_test", DEPLOY / "postgres_backup.py")
assert _spec is not None and _spec.loader is not None
pb = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = pb
_spec.loader.exec_module(pb)

PUBLIC_KEY = "age1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"


class FakeRunner:
    def __init__(self, codes: list[int] | None = None, payload: bytes = b"ciphertext") -> None:
        self.codes = codes or [0, 0]
        self.payload = payload
        self.calls: list[tuple[list[list[str]], dict[str, str]]] = []

    def pipeline(self, commands: Sequence[Sequence[str]], output: Path, env: Mapping[str, str]) -> list[int]:
        self.calls.append(([list(c) for c in commands], dict(env)))
        output.write_bytes(self.payload)
        return self.codes


class FakeStore:
    def __init__(self, accept: bool = True) -> None:
        self.accept = accept
        self.objects: dict[str, bytes] = {}

    def put_new(self, name: str, body: bytes) -> bool:
        if not self.accept:
            return False
        self.objects[name] = body
        return True


class PostgresBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.recipients = self.base / "recipients.txt"
        self.recipients.write_text(f"# owner\n{PUBLIC_KEY}\n", encoding="utf-8")
        self.par = self.base / "par"
        self.par.write_text("https://example.invalid/p/x/n/ns/b/bk/o/", encoding="utf-8")
        self.env = {
            "PG_BACKUP_DBNAME": "trade_platform",
            "PG_BACKUP_AGE_RECIPIENTS": str(self.recipients),
            "PG_BACKUP_PAR_FILE": str(self.par),
            "PG_BACKUP_DIR": str(self.base / "gens"),
            "PG_BACKUP_KEEP": "2",
        }
        self.clock = datetime(2026, 12, 1, 2, 40, tzinfo=UTC)

    def _run(self, runner: FakeRunner | None = None, store: FakeStore | None = None, config=None):
        runner = runner or FakeRunner()
        store = store if store is not None else FakeStore()
        result = pb.run_backup(
            config or pb.load_config(self.env),
            runner=runner,
            store=store,
            now=lambda: self.clock,
            environ={"PATH": "/usr/bin"},
        )
        return result, runner, store

    def test_happy_path_streams_encrypts_hashes_and_uploads(self) -> None:
        result, runner, store = self._run()
        pg_dump, age = runner.calls[0][0]
        self.assertEqual(pg_dump[:3], ["pg_dump", "--format=custom", "--no-password"])
        self.assertEqual(age[:3], ["age", "--encrypt", "-R"])
        self.assertEqual(age[3], str(self.recipients))
        digest = hashlib.sha256(b"ciphertext").hexdigest()
        self.assertEqual(result["sha256"], digest)
        dump_name = "postgres/20261201T024000Z/pg-20261201T024000Z.dump.age"
        manifest_name = "postgres/20261201T024000Z/pg-20261201T024000Z.manifest.json"
        self.assertEqual(list(store.objects), [dump_name, manifest_name])
        manifest = json.loads(store.objects[manifest_name])
        self.assertEqual(manifest["sha256"], digest)
        self.assertEqual(manifest["size_bytes"], len(b"ciphertext"))
        self.assertEqual(manifest["encryption"], "age")
        self.assertEqual(manifest["database"], "trade_platform")
        local = sorted(p.name for p in (self.base / "gens").iterdir())
        self.assertEqual(local, ["pg-20261201T024000Z.dump.age", "pg-20261201T024000Z.manifest.json"])
        self.assertFalse(any(name.startswith(".") for name in local))  # no plaintext/partial left

    def test_keeps_only_n_local_generations(self) -> None:
        for day in range(4):
            self.clock = datetime(2026, 12, 1, 2, 40, tzinfo=UTC) + timedelta(days=day)
            self._run()
        dumps = sorted(p.name for p in (self.base / "gens").glob("*.dump.age"))
        self.assertEqual(dumps, ["pg-20261203T024000Z.dump.age", "pg-20261204T024000Z.dump.age"])
        self.assertEqual(len(list((self.base / "gens").glob("*.manifest.json"))), 2)

    def test_missing_config_fails_closed(self) -> None:
        for name in ("PG_BACKUP_DBNAME", "PG_BACKUP_AGE_RECIPIENTS", "PG_BACKUP_PAR_FILE"):
            env = {k: v for k, v in self.env.items() if k != name}
            with self.assertRaisesRegex(pb.BackupError, f"missing_config:{name}"):
                pb.load_config(env)

    def test_bad_recipients_fail_before_any_dump(self) -> None:
        cases = {
            "missing": None,
            "empty": "# nothing\n",
            "private": "AGE-SECRET-KEY-1ABCDEF\n",
            "garbage": "hello\n",
        }
        for label, text in cases.items():
            if text is None:
                self.recipients.unlink()
            else:
                self.recipients.write_text(text, encoding="utf-8")
            runner = FakeRunner()
            with self.assertRaises(pb.BackupError, msg=label):
                self._run(runner)
            self.assertEqual(runner.calls, [], label)

    def test_missing_par_file_fails_before_any_dump(self) -> None:
        self.par.unlink()
        runner = FakeRunner()
        with self.assertRaises(pb.BackupError):
            pb.run_backup(pb.load_config(self.env), runner=runner, now=lambda: self.clock)
        self.assertEqual(runner.calls, [])

    def test_non_bucket_par_is_rejected_by_the_shared_validator(self) -> None:
        self.par.write_text("https://example.invalid/not-a-par", encoding="utf-8")
        with self.assertRaises(pb.BackupError):
            pb.run_backup(pb.load_config(self.env), runner=FakeRunner(), now=lambda: self.clock)

    def test_dsn_with_password_is_rejected(self) -> None:
        # Composed at runtime so no credential-shaped literal sits in the source.
        userinfo_dsn = "postgresql://" + "u" + ":" + "dummy" + "@h/db"
        for dsn in (userinfo_dsn, "host=h password=x dbname=d"):
            with self.assertRaises(pb.BackupError):
                pb.load_config({**self.env, "PG_BACKUP_DBNAME": dsn})

    def test_keep_must_be_positive_integer(self) -> None:
        for bad in ("0", "-1", "x", ""):
            with self.assertRaises(pb.BackupError):
                pb.load_config({**self.env, "PG_BACKUP_KEEP": bad})

    def test_command_failure_keeps_no_generation_and_uploads_nothing(self) -> None:
        store = FakeStore()
        with self.assertRaisesRegex(pb.BackupError, "pipeline_failed"):
            self._run(FakeRunner(codes=[1, 0]), store)
        self.assertEqual(store.objects, {})
        self.assertEqual(list((self.base / "gens").iterdir()), [])

    def test_empty_output_fails(self) -> None:
        with self.assertRaisesRegex(pb.BackupError, "empty_encrypted_dump"):
            self._run(FakeRunner(payload=b""))

    def test_existing_remote_object_is_a_failure_not_success(self) -> None:
        with self.assertRaisesRegex(pb.BackupError, "remote_object_already_exists"):
            self._run(store=FakeStore(accept=False))

    def test_failed_upload_does_not_prune_older_generations(self) -> None:
        for day in range(2):
            self.clock = datetime(2026, 12, 1, 2, 40, tzinfo=UTC) + timedelta(days=day)
            self._run()
        self.clock += timedelta(days=1)
        with self.assertRaises(pb.BackupError):
            self._run(store=FakeStore(accept=False))
        self.assertEqual(len(list((self.base / "gens").glob("*.dump.age"))), 3)

    def test_units_are_wired_and_ship_no_url_or_key(self) -> None:
        service = ConfigParser(strict=False, interpolation=None)
        service.optionxform = str  # type: ignore[assignment,method-assign]
        service.read(DEPLOY / "systemd" / "trade-capture-pg-backup.service")
        self.assertEqual(service["Service"]["User"], "trade-capture")
        self.assertEqual(service["Service"]["EnvironmentFile"], "/etc/trade-capture/pg-backup.env")
        self.assertIn("postgres_backup.py", service["Service"]["ExecStart"])
        self.assertEqual(service["Unit"]["OnFailure"], "trade-capture-alert@%n.service")
        self.assertNotIn("ConditionPathExists", service["Unit"])  # missing config must fail, not skip
        timer = ConfigParser(strict=False, interpolation=None)
        timer.optionxform = str  # type: ignore[assignment,method-assign]
        timer.read(DEPLOY / "systemd" / "trade-capture-pg-backup.timer")
        self.assertEqual(timer["Timer"]["OnCalendar"], "*-*-* 02:40:00 UTC")
        install = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        self.assertIn("trade-capture-pg-backup.timer", install)
        self.assertNotIn("enable --now trade-capture-pg-backup", install)
        for path in list((DEPLOY / "systemd").glob("trade-capture-pg-backup.*")) + [
            DEPLOY / "pg-backup.env.example"
        ]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("https://", text, path.name)
            self.assertNotIn("SECRET-KEY", text, path.name)


if __name__ == "__main__":
    unittest.main()
