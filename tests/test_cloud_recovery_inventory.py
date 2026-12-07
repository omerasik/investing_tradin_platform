import errno
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import cloud_recovery_inventory as recovery


@unittest.skipUnless(os.name == "posix", "Inventory traversal uses POSIX directory descriptors")
class CloudRecoveryInventoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root = base / "source"
        self.root.mkdir()
        self.outside = base / "outside"
        self.outside.mkdir()
        (self.outside / "private.dump").write_bytes(b"fixture")

    def test_lists_only_regular_candidates_in_scope(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "sample.SQL.GZ").write_bytes(b"fixture")
        (self.root / "settings.txt").touch()
        (self.root / "external").symlink_to(self.outside, target_is_directory=True)
        (self.root / "external.backup").symlink_to(self.outside / "private.dump")
        os.mkfifo(self.root / "pipe.dump")

        result = recovery.inventory(self.root)

        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["classification"], "UNVERIFIED_CANDIDATES")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["candidates"], [
            {"relative_path": "nested/sample.SQL.GZ", "bytes": 7},
        ])

    def test_refuses_symlink_root_and_symlink_ancestor(self):
        nested = self.outside / "nested"
        nested.mkdir()
        (nested / "private.dump").touch()
        link = self.root / "external"
        link.symlink_to(self.outside, target_is_directory=True)

        for root in (link, link / "nested", self.root / ".." / "outside"):
            with self.subTest(root=root):
                result = recovery.inventory(root)
                self.assertEqual(result["status"], "INCOMPLETE")
                self.assertEqual(result["candidates"], [])
                self.assertEqual(result["errors"][0]["path"], ".")

    def test_refuses_directory_replaced_by_symlink_during_scan(self):
        target = self.root / "target"
        target.mkdir()
        real_open = os.open

        def replace_before_open(path, flags, *, dir_fd=None):
            if path == target.name:
                target.rename(self.root / "moved")
                target.symlink_to(self.outside, target_is_directory=True)
            return real_open(path, flags, dir_fd=dir_fd)

        with patch.object(recovery.os, "open", side_effect=replace_before_open):
            result = recovery.inventory(self.root)

        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["candidates"], [])
        self.assertEqual([error["path"] for error in result["errors"]], ["target"])

    def test_unreadable_subtree_keeps_candidates_and_reports_incomplete(self):
        (self.root / "valid.dump").touch()
        blocked = self.root / "blocked"
        blocked.mkdir()
        blocked_inode = blocked.stat().st_ino
        real_scandir = os.scandir

        def fail_for_blocked(fd):
            if os.fstat(fd).st_ino == blocked_inode:
                raise PermissionError(errno.EACCES, "fixture denial")
            return real_scandir(fd)

        with patch.object(recovery.os, "scandir", side_effect=fail_for_blocked):
            result = recovery.inventory(self.root)

        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["errors"], [{"path": "blocked", "error": "EACCES"}])
        self.assertEqual(result["candidates"], [{"relative_path": "valid.dump", "bytes": 0}])

    def test_root_scan_io_error_is_not_an_empty_success(self):
        with patch.object(recovery.os, "scandir", side_effect=OSError(errno.EIO, "fixture I/O")):
            result = recovery.inventory(self.root)

        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(result["errors"], [{"path": ".", "error": "EIO"}])

    def test_cli_distinguishes_empty_root_from_missing_root(self):
        for root, code, status in (
            (self.root, 0, "COMPLETE"),
            (self.root / "missing", 1, "INCOMPLETE"),
        ):
            with self.subTest(root=root):
                process = subprocess.run(
                    [sys.executable, recovery.__file__, str(root)],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(process.returncode, code)
                self.assertEqual(process.stderr, "")
                result = json.loads(process.stdout)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["candidates"], [])
                if code:
                    self.assertEqual(result["errors"], [{"path": ".", "error": "ENOENT"}])
