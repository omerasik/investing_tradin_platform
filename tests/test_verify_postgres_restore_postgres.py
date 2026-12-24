"""Real PostgreSQL: the restore verifier's schema-revision handling on representative databases.

A restored backup must reconcile against its source at the schema revision it was taken at: tables that
did not exist yet are legitimately absent (and must be absent from both), tables that do exist are
hash-reconciled, and an unrecognised or unexpected revision fails closed. Databases are disposable
clones (``CREATE DATABASE ... TEMPLATE``) of a migrated source, so no pg_dump binary is needed.
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess  # nosec B404: fixed argv, test-only
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("verify_postgres_restore_under_test", ROOT / "scripts" / "verify_postgres_restore.py")
assert _spec is not None and _spec.loader is not None
vr = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = vr
_spec.loader.exec_module(vr)

REVISION_0067 = "20261020_0067"
REVISION_0068 = "20261021_0068"
REVISION_0069 = "20261021_0069"
REVISION_0070 = "20261022_0070"
REVISION_0071 = "20261023_0071"
HEAD_REVISION = "20261101_0080"
PERSONAL_TABLES = {"personal_portfolios", "personal_portfolio_transactions", "personal_portfolio_transaction_voids", "personal_portfolio_valuations"}
WATCHLIST_TABLE = "personal_watchlist_events"
RATES_TABLE = "personal_exchange_rates"
JOURNAL_TABLE = "personal_trade_journal_revisions"
SCREENS_TABLE = "personal_saved_screen_events"
IDEAS_TABLE = "personal_idea_revisions"
TESTS_TABLE = "personal_strategy_test_revisions"
SEARCHES_TABLE = "strategy_search_reports"
RULEBOOKS_TABLE = "personal_rulebook_revisions"
PRICE_ALERTS_TABLE = "personal_price_alert_events"
BENCHMARK_TABLE = "experiment_benchmark_associations"


class RevisionTableMapTests(unittest.TestCase):
    """Offline invariants the lexicographic revision comparison relies on."""

    def test_history_is_linear_and_lexicographically_ordered(self) -> None:
        revisions: dict[str, str | None] = {}
        for path in (ROOT / "migrations" / "versions").glob("*.py"):
            if not re.match(r"^\d{8}_\d{4}_", path.name):
                continue
            text = path.read_text(encoding="utf-8")
            revision = re.search(r'^revision\s*(?::\s*str)?\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
            down = re.search(r'^down_revision[^=]*=\s*(None|["\']([^"\']+)["\'])', text, re.MULTILINE)
            self.assertIsNotNone(revision, path.name)
            self.assertIsNotNone(down, f"{path.name}: down_revision must be a single revision")
            assert revision is not None and down is not None
            revisions[revision.group(1)] = down.group(2)
        self.assertEqual(sum(1 for parent in revisions.values() if parent is None), 1, "exactly one root")
        for revision, parent in revisions.items():
            if parent is not None:
                self.assertIn(parent, revisions)
                self.assertLess(parent, revision, "revision ids must sort chronologically")
        self.assertEqual(len(set(revisions.values()) - {None}), len(revisions) - 1, "no branching: one child each")

    def test_introduced_at_revisions_are_real_and_tables_are_critical(self) -> None:
        known = vr.known_revisions()
        for table, revision in vr.TABLE_INTRODUCED_AT.items():
            self.assertIn(revision, known)
            self.assertIn(table, vr.CRITICAL_TABLES)

    def test_applicable_tables_split_by_revision(self) -> None:
        known = vr.known_revisions()
        present, absent = vr.applicable_tables(REVISION_0067, known)
        self.assertEqual(set(absent), {"backtest_trade_ledgers", "backtest_trades", BENCHMARK_TABLE, WATCHLIST_TABLE, RATES_TABLE, JOURNAL_TABLE, SCREENS_TABLE, IDEAS_TABLE, TESTS_TABLE, SEARCHES_TABLE, RULEBOOKS_TABLE, PRICE_ALERTS_TABLE} | PERSONAL_TABLES)
        self.assertIn("runner_consumed_live_bars", present)
        present, absent = vr.applicable_tables(REVISION_0068, known)
        self.assertEqual(set(absent), {BENCHMARK_TABLE, WATCHLIST_TABLE, RATES_TABLE, JOURNAL_TABLE, SCREENS_TABLE, IDEAS_TABLE, TESTS_TABLE, SEARCHES_TABLE, RULEBOOKS_TABLE, PRICE_ALERTS_TABLE} | PERSONAL_TABLES)
        self.assertIn("backtest_trades", present)
        present, absent = vr.applicable_tables(REVISION_0069, known)
        self.assertEqual(set(absent), {WATCHLIST_TABLE, RATES_TABLE, JOURNAL_TABLE, SCREENS_TABLE, IDEAS_TABLE, TESTS_TABLE, SEARCHES_TABLE, RULEBOOKS_TABLE, PRICE_ALERTS_TABLE} | PERSONAL_TABLES)
        self.assertIn(BENCHMARK_TABLE, present)
        present, absent = vr.applicable_tables(REVISION_0070, known)
        self.assertEqual(set(absent), {WATCHLIST_TABLE, RATES_TABLE, JOURNAL_TABLE, SCREENS_TABLE, IDEAS_TABLE, TESTS_TABLE, SEARCHES_TABLE, RULEBOOKS_TABLE, PRICE_ALERTS_TABLE})
        self.assertTrue(PERSONAL_TABLES <= set(present))
        present, absent = vr.applicable_tables(REVISION_0071, known)
        self.assertEqual(set(absent), {RATES_TABLE, JOURNAL_TABLE, SCREENS_TABLE, IDEAS_TABLE, TESTS_TABLE, SEARCHES_TABLE, RULEBOOKS_TABLE, PRICE_ALERTS_TABLE})
        self.assertIn(WATCHLIST_TABLE, present)
        self.assertEqual(vr.applicable_tables(HEAD_REVISION, known)[1], ())
        with self.assertRaises(RuntimeError) as raised:
            vr.applicable_tables("99999999_9999", known)
        self.assertEqual(str(raised.exception), "restore_unknown_alembic_revision")


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class RestoreVerifierRevisionPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        admin = os.environ["POSTGRES_TEST_DSN"]
        if urlparse(admin).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise unittest.SkipTest("needs a local or CI disposable PostgreSQL DSN")
        cls.admin = admin
        cls.created: list[str] = []
        cls.head_source = cls._migrated("head", seed=True)
        cls.old_source = cls._migrated(REVISION_0067, seed=False)
        cls.mid_source = cls._migrated(REVISION_0068, seed=False)

    @classmethod
    def tearDownClass(cls) -> None:
        with psycopg.connect(cls.admin, autocommit=True) as connection, connection.cursor() as cursor:
            for name in cls.created:
                cursor.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')

    @classmethod
    def _dsn(cls, name: str) -> str:
        return urlunparse(urlparse(cls.admin)._replace(path=f"/{name}"))

    @classmethod
    def _create(cls, name: str, template: str | None = None) -> str:
        with psycopg.connect(cls.admin, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            cursor.execute(f'CREATE DATABASE "{name}"' + (f' TEMPLATE "{template}"' if template else ""))
        cls.created.append(name)
        return cls._dsn(name)

    @classmethod
    def _migrated(cls, revision: str, *, seed: bool) -> str:
        name = f"restore_verify_{os.getpid()}_{'head' if revision == 'head' else revision[-4:]}"
        dsn = cls._create(name)
        env = {**os.environ, "POSTGRES_TEST_DSN": dsn, "PYTHONPATH": str(ROOT / "src")}
        subprocess.run([sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", revision],  # nosec B603
                       check=True, env=env, cwd=ROOT, capture_output=True)
        if seed:
            subprocess.run([sys.executable, str(ROOT / "scripts" / "seed_demo_evidence.py"), "--postgres-dsn", dsn],  # nosec B603
                           check=True, env=env, cwd=ROOT, capture_output=True)
        return dsn

    def _restore_of(self, source_dsn: str, label: str) -> str:
        source_name = urlparse(source_dsn).path.lstrip("/")
        return self._create(f"{source_name}_{label}", template=source_name)

    def test_head_source_with_evidence_reconciles_every_table(self) -> None:
        restored = self._restore_of(self.head_source, "ok")
        result = vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE, expected_revision=HEAD_REVISION)
        self.assertEqual(result["alembic_revision"], HEAD_REVISION)
        self.assertEqual(result["profile"], "evidence")
        self.assertEqual(result["reconciliation"], "MATCHED")
        self.assertTrue(all(entry["state"] == "RECONCILED" for entry in result["tables"].values()))
        self.assertGreater(result["tables"]["research_experiments"]["rows"], 0)
        self.assertIn("backtest_trade_ledgers", result["tables"])
        self.assertEqual(result["tables"][BENCHMARK_TABLE]["state"], "RECONCILED")

    def test_full_profile_still_requires_paper_oms_state(self) -> None:
        restored = self._restore_of(self.head_source, "full")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, restored)
        self.assertTrue(str(raised.exception).startswith("restore_has_no_"), str(raised.exception))

    def test_pre_ledger_revision_restore_marks_ledger_tables_not_applicable(self) -> None:
        restored = self._restore_of(self.old_source, "ok")
        result = vr.verify_restore(self.old_source, restored, profile=vr.PROFILE_EVIDENCE, expected_revision=REVISION_0067)
        self.assertEqual(result["alembic_revision"], REVISION_0067)
        for table in ("backtest_trade_ledgers", "backtest_trades"):
            self.assertEqual(result["tables"][table]["state"], "NOT_APPLICABLE_AT_REVISION")
            self.assertEqual(result["tables"][table]["introduced_at"], REVISION_0068)
        self.assertEqual(result["tables"][BENCHMARK_TABLE]["state"], "NOT_APPLICABLE_AT_REVISION")
        self.assertEqual(result["tables"][BENCHMARK_TABLE]["introduced_at"], REVISION_0069)
        self.assertEqual(result["tables"]["runner_consumed_live_bars"]["state"], "RECONCILED")

    def test_pre_benchmark_revision_restore_marks_only_the_association_table_not_applicable(self) -> None:
        restored = self._restore_of(self.mid_source, "mid")
        result = vr.verify_restore(self.mid_source, restored, profile=vr.PROFILE_EVIDENCE, expected_revision=REVISION_0068)
        self.assertEqual(result["alembic_revision"], REVISION_0068)
        self.assertEqual(result["tables"][BENCHMARK_TABLE]["state"], "NOT_APPLICABLE_AT_REVISION")
        for table in ("backtest_trade_ledgers", "backtest_trades"):
            self.assertEqual(result["tables"][table]["state"], "RECONCILED")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE)
        self.assertEqual(str(raised.exception), "restore_alembic_revision_mismatch")

    def test_benchmark_migration_is_additive_and_reversible(self) -> None:
        dsn = self._create(f"restore_verify_{os.getpid()}_bench_cycle")
        env = {**os.environ, "POSTGRES_TEST_DSN": dsn, "PYTHONPATH": str(ROOT / "src")}

        def alembic(*args: str) -> None:
            subprocess.run([sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],  # nosec B603
                           check=True, env=env, cwd=ROOT, capture_output=True)

        def has_table() -> bool:
            with psycopg.connect(dsn, autocommit=True) as connection, connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.experiment_benchmark_associations') IS NOT NULL")
                return bool(cursor.fetchone()[0])
        alembic("upgrade", REVISION_0068)
        self.assertFalse(has_table())
        alembic("upgrade", REVISION_0069)
        self.assertTrue(has_table())
        with psycopg.connect(dsn, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute("SELECT tgname FROM pg_trigger WHERE tgrelid='experiment_benchmark_associations'::regclass "
                           "AND NOT tgisinternal")
            self.assertEqual([row[0] for row in cursor.fetchall()], ["experiment_benchmark_associations_immutable"])
        alembic("downgrade", REVISION_0068)
        self.assertFalse(has_table())
        alembic("upgrade", "head")
        self.assertTrue(has_table())

    def test_benchmark_table_before_its_revision_fails_closed(self) -> None:
        restored = self._restore_of(self.mid_source, "earlybench")
        with psycopg.connect(restored, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute(f"CREATE TABLE {BENCHMARK_TABLE} (x integer)")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.mid_source, restored, profile=vr.PROFILE_EVIDENCE)
        self.assertEqual(str(raised.exception), f"restore_table_present_before_its_revision:{BENCHMARK_TABLE}")

    def test_ledger_table_before_its_revision_fails_closed(self) -> None:
        restored = self._restore_of(self.old_source, "early")
        with psycopg.connect(restored, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute("CREATE TABLE backtest_trades (x integer)")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.old_source, restored, profile=vr.PROFILE_EVIDENCE)
        self.assertEqual(str(raised.exception), "restore_table_present_before_its_revision:backtest_trades")

    def test_missing_table_in_restore_fails_closed(self) -> None:
        restored = self._restore_of(self.head_source, "missing")
        with psycopg.connect(restored, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute("DROP TABLE backtest_trades")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE)
        self.assertEqual(str(raised.exception), "restore_table_missing:backtest_trades")

    def test_lost_rows_fail_closed(self) -> None:
        restored = self._restore_of(self.head_source, "lost")
        with psycopg.connect(restored, autocommit=True) as connection, connection.cursor() as cursor:
            cursor.execute("TRUNCATE research_experiments CASCADE")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE)
        self.assertTrue(str(raised.exception).startswith("restore_table_mismatch:"))

    def test_unknown_revision_and_unexpected_revision_fail_closed(self) -> None:
        restored = self._restore_of(self.head_source, "rev")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE, expected_revision=REVISION_0068)
        self.assertEqual(str(raised.exception), "restore_alembic_revision_not_expected")
        for dsn in (self.head_source, restored):
            with psycopg.connect(dsn, autocommit=True) as connection, connection.cursor() as cursor:
                cursor.execute("UPDATE alembic_version SET version_num = '99999999_9999'")
        try:
            with self.assertRaises(RuntimeError) as raised:
                vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE)
            self.assertEqual(str(raised.exception), "restore_unknown_alembic_revision")
        finally:
            with psycopg.connect(self.head_source, autocommit=True) as connection, connection.cursor() as cursor:
                cursor.execute("UPDATE alembic_version SET version_num = %s", (REVISION_0069,))

    def test_revision_mismatch_between_source_and_restore_fails_closed(self) -> None:
        restored = self._restore_of(self.old_source, "mismatch")
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, restored, profile=vr.PROFILE_EVIDENCE)
        self.assertEqual(str(raised.exception), "restore_alembic_revision_mismatch")

    def test_unknown_profile_is_rejected(self) -> None:
        with self.assertRaises(RuntimeError) as raised:
            vr.verify_restore(self.head_source, self.head_source, profile="lenient")
        self.assertEqual(str(raised.exception), "restore_unknown_profile")


if __name__ == "__main__":
    unittest.main()
