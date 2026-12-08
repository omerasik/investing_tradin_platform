"""Offline rollout check for migration 0063: passes on the repo, fails closed on drift."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from trade_platform.strategy_lab_walk_forward_rollout_v1 import (
    check_walk_forward_rollout_v1,
    default_paths,
)

ROOT = Path(__file__).resolve().parents[1]


def codes(report: dict, status: str) -> list[str]:
    return [c["code"] for c in report["checks"] if c["status"] == status]


class RolloutCheckTests(unittest.TestCase):
    def test_repository_satisfies_requirements(self) -> None:
        migrations, store = default_paths(ROOT)
        report = check_walk_forward_rollout_v1(migrations_dir=migrations, store_source=store)
        self.assertEqual([], codes(report, "VIOLATED"))
        self.assertEqual("REPOSITORY_REQUIREMENTS_SATISFIED", report["status"])
        self.assertEqual("20261016_0063", report["migration_revision"])
        self.assertFalse(report["database_contacted"])
        self.assertTrue(report["expected_alembic_head"])
        self.assertIn("20261006_0053", report["required_prior_revisions"])

    def test_writer_column_drift_is_violation(self) -> None:
        migrations, store = default_paths(ROOT)
        drifted = store.replace("fold_count, ", "", 1)
        report = check_walk_forward_rollout_v1(migrations_dir=migrations, store_source=drifted)
        self.assertIn("WRITER_EXPLICIT_COLUMN_LIST_MATCHES_TABLE", codes(report, "VIOLATED"))

    def test_missing_or_weakened_migration_is_violation(self) -> None:
        migrations, store = default_paths(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for path in migrations.glob("*.py"):
                if "_0063_" not in path.name:
                    shutil.copy(path, copy / path.name)
            report = check_walk_forward_rollout_v1(migrations_dir=copy, store_source=store)
            self.assertIn("MIGRATION_0063_PRESENT", codes(report, "VIOLATED"))
            src = next(migrations.glob("*_0063_*.py")).read_text(encoding="utf-8")
            (copy / "20261016_0063_x.py").write_text(
                src.replace("cost_mode='GROSS_NON_PROMOTABLE'", "cost_mode IS NOT NULL"), encoding="utf-8")
            weak = check_walk_forward_rollout_v1(migrations_dir=copy, store_source=store)
            self.assertIn("CHECK_CONSTRAINT", codes(weak, "VIOLATED"))

    def test_script_runs_offline(self) -> None:
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_walk_forward_rollout.py")],
                              capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(0, done.returncode)
        self.assertIn("REPOSITORY_REQUIREMENTS_SATISFIED", done.stdout)


if __name__ == "__main__":
    unittest.main()
