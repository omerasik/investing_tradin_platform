"""Restore rehearsal: real ephemeral PostgreSQL + age round trip when the tools exist."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1] / "deploy" / "oci" / "terminal"
_spec = importlib.util.spec_from_file_location("oci_restore_rehearsal", BUNDLE / "restore_rehearsal.py")
rr = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(rr)  # type: ignore[union-attr]


def _pg_bin() -> Path | None:
    for candidate in sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True):
        if (candidate / "initdb").exists():
            return candidate
    found = shutil.which("initdb")
    return Path(found).parent if found else None


class ConninfoGuardTest(unittest.TestCase):
    def test_guards_fail_closed(self) -> None:
        ok_src, ok_dst = "host=/x dbname=trade_terminal_lite", "host=/x dbname=restore_drill_a"
        rr.validate_conninfo(ok_src, ok_dst)
        for src, dst in (
            (ok_src, "host=/x dbname=trade_terminal_lite"),
            (ok_src, "host=/x dbname=prod"),
            (ok_src, "host=/x"),
            ("postgresql://u@h/trade", ok_dst),
            ("host=/x dbname=a password=p", ok_dst),
        ):
            with self.assertRaises(rr.RehearsalError, msg=(src, dst)):
                rr.validate_conninfo(src, dst)


TOOLS = bool(_pg_bin() and shutil.which("age") and shutil.which("age-keygen") and shutil.which("psql"))


class RoundTripTest(unittest.TestCase):
    def test_missing_tools_fail_closed(self) -> None:
        if TOOLS:
            return  # the real round trip below runs instead
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(rr.RehearsalError):
            rr.rehearse("host=/x dbname=a", "host=/x dbname=restore_drill_a", Path(tmp), Path(tmp), Path(tmp))

    def test_dump_encrypt_decrypt_restore_matches_and_detects_tamper(self) -> None:
        bindir = _pg_bin()
        if not TOOLS or bindir is None:
            return  # absent tools are covered fail-closed by test_missing_tools_fail_closed
        assert bindir is not None
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            base = Path(tmp)
            os.chmod(base, 0o755)
            drop: list[str] = []
            if os.geteuid() == 0:
                shutil.chown(base, "postgres")
                drop = ["runuser", "-u", "postgres", "--"]
            data = base / "d"
            sock = str(base)
            run = lambda *a: subprocess.run([*drop, *a], check=True, capture_output=True)
            run(str(bindir / "initdb"), "-D", str(data), "-A", "trust", "-U", "rehearsal")
            run(str(bindir / "pg_ctl"), "-D", str(data), "-w", "-l", str(base / "log"), "-o",
                f"-c listen_addresses='' -c unix_socket_directories={sock}", "start")
            self.addCleanup(lambda: subprocess.run(
                [*drop, str(bindir / "pg_ctl"), "-D", str(data), "stop", "-m", "immediate"], capture_output=True, check=False))
            psql = lambda db, sql: subprocess.run(
                ["psql", "-h", sock, "-U", "rehearsal", "-d", db, "-v", "ON_ERROR_STOP=1", "-c", sql],
                check=True, capture_output=True)
            psql("postgres", "CREATE DATABASE trade_terminal_lite")
            psql("postgres", "CREATE DATABASE restore_drill_t1")
            psql("trade_terminal_lite", "CREATE TABLE evidence (id int primary key, body text, amt numeric(18,8));"
                 "INSERT INTO evidence SELECT g, 'row-'||g, g::numeric/7 FROM generate_series(1,50) g")
            key = base / "id.txt"
            out = subprocess.run(["age-keygen", "-o", str(key)], check=True, capture_output=True, text=True)
            key.chmod(0o600)
            recipients = base / "rec.txt"
            recipients.write_text(out.stderr.split("Public key:")[1].strip().splitlines()[0] + "\n", encoding="utf-8")
            work = base / "w"
            work.mkdir()
            src = f"host={sock} user=rehearsal dbname=trade_terminal_lite"
            dst = f"host={sock} user=rehearsal dbname=restore_drill_t1"
            receipt = rr.rehearse(src, dst, recipients, key, work)
            self.assertEqual("REHEARSAL_ROUNDTRIP_MATCHED", receipt["status"])
            self.assertIs(False, receipt["restore_verified"])
            self.assertEqual((1, 50), (receipt["tables_compared"], receipt["rows_compared"]))
            # A second rehearsal into the now non-empty scratch database must refuse.
            with self.assertRaises(rr.RehearsalError):
                rr.rehearse(src, dst, recipients, key, work)
            # Fingerprints detect a single changed row.
            psql("restore_drill_t1", "UPDATE evidence SET body='x' WHERE id=3")
            self.assertNotEqual(rr.fingerprints(src), rr.fingerprints(dst))


if __name__ == "__main__":
    unittest.main()
