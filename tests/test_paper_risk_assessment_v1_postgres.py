"""Paper risk assessment read path over the real account policy tables (fixture values, never owner decisions)."""

from __future__ import annotations

import os
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from tests.test_paper_risk_assessment_v1 import VALUES
from trade_platform.account_policy_v1 import AccountContextV1, AccountKindV1, AccountPolicyV1
from trade_platform.paper_risk_assessment_v1 import (
    ALLOWED,
    UNRESOLVED,
    ExecutionContextV1,
    PaperRiskRequestV1,
    read_paper_risk_assessment_v1,
)
from trade_platform.paper_risk_evidence_v1 import KillSwitchHistoryV1, read_kill_switch_history_v1


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "POSTGRES_TEST_DSN not configured")
class PaperRiskAssessmentPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from alembic import command
        from alembic.config import Config

        config = Config("alembic.ini")
        config.set_main_option(
            "sqlalchemy.url", os.environ["POSTGRES_TEST_DSN"].replace("postgresql://", "postgresql+psycopg://", 1)
        )
        command.upgrade(config, "head")

    def test_the_stored_latest_version_decides_and_a_draft_supersedes_it(self) -> None:
        from trade_platform.account_policy_v1 import PostgresAccountPolicyStoreV1
        from trade_platform.persistence import PostgresDatabase

        account = AccountContextV1(f"test-{uuid.uuid4().hex[:12]}", AccountKindV1.PERSONAL_PAPER, "Fixture", "USDT")
        cycle = f"test-cycle-{uuid.uuid4().hex[:12]}"  # no fills, no opened holdout: gross, flat
        database = PostgresDatabase(os.environ["POSTGRES_TEST_DSN"])

        def assess(expected: str | None = None) -> dict[str, object]:
            as_of = datetime.now(UTC)
            request = PaperRiskRequestV1(account.account_id, "s1", "t1", "BTCUSDT", 1, as_of,
                                         ExecutionContextV1.PAPER_INCUBATION, expected,
                                         as_of - timedelta(seconds=1), Decimal("100"),
                                         as_of - timedelta(seconds=1))
            with database.transaction() as connection, connection.cursor() as cursor:
                return read_paper_risk_assessment_v1(cursor, request, cycle_id=cycle)

        try:
            store = PostgresAccountPolicyStoreV1(database)
            store.register_account(account)
            active = AccountPolicyV1(account, VALUES, "fixture-owner", "2026-09-01")
            store.record_policy(active)
            out = assess(str(active.policy_version_id))
            self.assertEqual(ALLOWED, out["verdict"], out)
            self.assertEqual("10", out["sizing"]["open_quantity"])  # type: ignore[index]
            store.record_policy(AccountPolicyV1(account, {"paper_starting_capital": "1"}))
            out = assess()
            self.assertEqual(UNRESOLVED, out["verdict"])
            self.assertIn("ACCOUNT_POLICY_UNCONFIGURED", out["unresolved_reasons"])  # type: ignore[operator]
            self.assertIsNone(out["sizing"])
        finally:
            database.close()

    def test_the_stored_kill_switch_log_decides_and_an_unreadable_one_refuses(self) -> None:
        from trade_platform.persistence import PostgresDatabase
        from trade_platform.risk import PostgresKillSwitchRegistry

        database = PostgresDatabase(os.environ["POSTGRES_TEST_DSN"])
        registry = PostgresKillSwitchRegistry(database)
        scope = f"ACCOUNT:test-{uuid.uuid4().hex[:12]}"

        def refusal(as_of: datetime) -> dict[str, object] | None:
            at = (as_of - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1)
            with database.transaction() as connection, connection.cursor() as cursor:
                history = read_kill_switch_history_v1(cursor, as_of=as_of)
                own = KillSwitchHistoryV1(history.readable, tuple(e for e in history.events if e.scope == scope))
            return own.refusal(since_micros=at, at_micros=at, account_id=scope.partition(":")[2], symbol="BTCUSDT",
                               study_id="s1", trial_id="t1", family="F")

        try:
            on = registry.activate(scope, actor="fixture")
            off = registry.deactivate(scope, explicit_operator_approval=True, actor="fixture")
            self.assertIsNone(refusal(on.occurred_at - timedelta(microseconds=1)))
            self.assertEqual([str(on.event_id)], (refusal(on.occurred_at) or {})["event_ids"])
            self.assertIsNone(refusal(off.occurred_at))
            with database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SET LOCAL search_path = pg_catalog")  # the log cannot be found
                self.assertFalse(read_kill_switch_history_v1(cursor, as_of=datetime.now(UTC)).readable)
                cursor.execute("SELECT 1")  # and the caller's transaction is still usable
                self.assertEqual(1, cursor.fetchone()[0])
        finally:
            database.close()

    def test_a_switch_waits_for_a_deciding_transaction_and_stops_the_next(self) -> None:
        import threading

        from trade_platform.persistence import PostgresDatabase
        from trade_platform.risk import (
            PostgresKillSwitchRegistry,
            active_kill_switch_scopes_in_transaction,
        )

        database = PostgresDatabase(os.environ["POSTGRES_TEST_DSN"])
        other = PostgresDatabase(os.environ["POSTGRES_TEST_DSN"])
        scope = f"ACCOUNT:test-{uuid.uuid4().hex[:12]}"
        writer = threading.Thread(target=lambda: PostgresKillSwitchRegistry(other).activate(scope, actor="fixture"))
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                self.assertNotIn(scope, active_kill_switch_scopes_in_transaction(cursor))
                writer.start()
                writer.join(0.5)
                self.assertTrue(writer.is_alive(), "the switch must be ordered after the open decision")
                self.assertNotIn(scope, active_kill_switch_scopes_in_transaction(cursor))
            writer.join(10)
            self.assertFalse(writer.is_alive())
            with database.transaction() as connection, connection.cursor() as cursor:
                self.assertIn(scope, active_kill_switch_scopes_in_transaction(cursor))
            PostgresKillSwitchRegistry(other).deactivate(scope, explicit_operator_approval=True)
        finally:
            database.close()
            other.close()


if __name__ == "__main__":
    unittest.main()
