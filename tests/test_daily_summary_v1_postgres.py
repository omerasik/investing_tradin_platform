"""Daily summary against PostgreSQL. Every test writes in one transaction and rolls it back."""

import json
import os
import unittest
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import psycopg

from trade_platform.daily_summary_v1 import DailySummaryView, read_daily_summary_v1
from trade_platform.operational_jobs import (
    OperationalJobPolicy,
    OperationalJobStatus,
    build_job_policy,
    build_job_run,
)

DSN = os.environ.get("POSTGRES_TEST_DSN")
NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class DailySummaryPostgresTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = psycopg.connect(DSN)
        self.addCleanup(self.connection.close)  # closing without a commit rolls back
        self.cursor = self.connection.cursor()
        self.tag = uuid4().hex[:10]

    def read(self, now: datetime = NOW, day: date | None = None) -> DailySummaryView:
        return read_daily_summary_v1(self.cursor, now=now, day=day)

    def mine(self, now: datetime = NOW):
        return [item for item in self.read(now).attention or [] if self.tag in item.subject]

    def job(self, name: str, *, approved_at: datetime = NOW - timedelta(days=2), enabled: bool = True) -> OperationalJobPolicy:
        policy = build_job_policy(job_name=f"{name}-{self.tag}", version="v1", interval=timedelta(hours=6), grace=timedelta(hours=1),
                                  owner="t", runbook_uri="runbook://t", approved_by="t", approved_at=approved_at, enabled=enabled)
        self.cursor.execute(
            "INSERT INTO operational_job_policy_versions (policy_id,job_name,version,interval_seconds,grace_seconds,owner,runbook_uri,"
            "approved_by,approved_at,enabled,content_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (policy.policy_id, policy.job_name, policy.version, policy.interval_seconds, policy.grace_seconds, policy.owner,
             policy.runbook_uri, policy.approved_by, policy.approved_at, policy.enabled, policy.content_hash))
        return policy

    def run_job(self, policy: OperationalJobPolicy, at: datetime, status: OperationalJobStatus) -> str:
        run = build_job_run(policy_id=policy.policy_id, idempotency_key=f"{policy.job_name}:{at.isoformat()}", scheduled_for=at,
                            started_at=at, completed_at=at, status=status, summary={"t": "t"})
        self.cursor.execute(
            "INSERT INTO operational_job_runs (run_id,policy_id,idempotency_key,scheduled_for,started_at,completed_at,status,summary,"
            "content_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)",
            (run.run_id, run.policy_id, run.idempotency_key, at, at, at, status.value, json.dumps(run.summary), run.content_hash))
        return str(run.run_id)

    def alert(self, source: str, code: str, resource: str, at: datetime, *, severity: str = "WARNING", status: str = "OPEN") -> str:
        alert_id = uuid4()
        self.cursor.execute(
            "INSERT INTO operational_alerts (alert_id,alert_type,severity,status,opened_at,acknowledged_at,payload) "
            "VALUES (%s,%s,%s,%s,%s,NULL,%s::jsonb)",
            (alert_id, code, severity, status, at, json.dumps({"fingerprint": f"{source}:{code}:{resource}", "source": source,
                                                              "code": code, "resource": resource, "details": {}})))
        return str(alert_id)

    def test_a_failed_job_is_one_entry_until_it_succeeds(self) -> None:
        policy = self.job("import")
        self.run_job(policy, NOW - timedelta(hours=5), OperationalJobStatus.SUCCEEDED)
        first = NOW - timedelta(hours=4)
        self.run_job(policy, first, OperationalJobStatus.FAILED)
        newest = self.run_job(policy, NOW - timedelta(hours=2), OperationalJobStatus.FAILED)
        self.alert("scheduler_worker", "OPERATIONAL_JOB_EXECUTION_FAILED", f"job:{policy.job_name}", first)
        (item,) = self.mine()
        self.assertEqual((item.kind, item.subject, item.since, item.count), ("JOB_FAILED", policy.job_name, first, 2))
        self.assertEqual((item.evidence_table, item.evidence_id), ("operational_job_runs", newest))
        # The same records give the same entry: nothing is repeated after a restart.
        self.assertEqual(self.mine(), [item])
        self.assertFalse(any(self.tag in other.evidence_id for other in self.read().attention or []))
        self.run_job(policy, NOW - timedelta(hours=1), OperationalJobStatus.SUCCEEDED)
        self.assertEqual(self.mine(), [])

    def test_a_job_is_late_only_after_its_own_grace_and_a_switched_off_job_never(self) -> None:
        late = self.job("late", approved_at=NOW - timedelta(hours=8))
        self.job("in-grace", approved_at=NOW - timedelta(hours=6, minutes=30))
        self.job("off", approved_at=NOW - timedelta(days=30), enabled=False)
        (item,) = self.mine()
        self.assertEqual((item.kind, item.subject, item.since), ("JOB_OVERDUE", late.job_name, NOW - timedelta(hours=2)))

    def test_alerts_of_one_code_are_one_entry_with_the_newest_as_evidence(self) -> None:
        code = f"CODE_{self.tag}"
        self.alert("risk_engine", code, "intent:1", NOW - timedelta(hours=3))
        newest = self.alert("risk_engine", code, "intent:2", NOW - timedelta(hours=1), severity="CRITICAL")
        self.alert("risk_engine", code, "intent:3", NOW - timedelta(minutes=5), status="RESOLVED")
        self.alert("risk_engine", code, "intent:4", NOW + timedelta(minutes=5))
        (item,) = self.mine()
        self.assertEqual((item.kind, item.severity, item.count, item.since, item.evidence_id),
                         ("ALERT_OPEN", "CRITICAL", 2, NOW - timedelta(hours=3), newest))

    def test_a_stop_follows_its_newest_event_and_serious_entries_come_first(self) -> None:
        self.job("late", approved_at=NOW - timedelta(days=9))
        scope = f"STRATEGY:{self.tag}"
        for active, at in ((True, NOW - timedelta(days=20)), (False, NOW - timedelta(days=19)), (True, NOW - timedelta(days=18))):
            self.cursor.execute("INSERT INTO kill_switch_events (event_id,scope,active,actor,occurred_at) VALUES (%s,%s,%s,'t',%s)",
                                (uuid4(), scope, active, at))
        self.assertEqual([(item.kind, item.since) for item in self.mine()],
                         [("EMERGENCY_STOP", NOW - timedelta(days=18)), ("JOB_OVERDUE", NOW - timedelta(days=9) + timedelta(hours=6))])

    def test_a_data_check_counts_only_while_the_newest_one_blocks(self) -> None:
        def check(blocking: bool, at: datetime) -> str:
            identity = uuid4()
            self.cursor.execute(
                "INSERT INTO data_health_assessments (assessment_id,dataset_version_id,scope_type,scope_value,policy_version,evaluated_at,"
                "expected_start,expected_end,max_action,blocking,content_hash,summary) VALUES (%s,NULL,'INSTRUMENT',%s,'t',%s,%s,%s,%s,%s,%s,"
                "'{}'::jsonb)", (identity, self.tag, at, at, at, "BLOCK_INSTRUMENT" if blocking else "INFO", blocking, uuid4().hex * 2))
            return str(identity)

        check(False, NOW - timedelta(hours=3))
        newest = check(True, NOW - timedelta(hours=2))
        (item,) = self.mine()
        self.assertEqual((item.kind, item.subject, item.evidence_id), ("DATA_CHECK_BLOCKS", f"INSTRUMENT:{self.tag}", newest))
        ages = {view.id: view for view in self.read().data_age}
        self.assertGreaterEqual(ages["data_checks"].recorded_at, NOW - timedelta(hours=2))
        check(False, NOW - timedelta(hours=1))
        self.assertEqual(self.mine(), [])

    def test_a_day_counts_what_was_written_on_it_and_an_earlier_day_claims_no_attention(self) -> None:
        policy = self.job("import", approved_at=NOW - timedelta(days=5))
        midnight = NOW.replace(hour=0)
        day = NOW.date() - timedelta(days=1)

        def failed(summary: DailySummaryView) -> int:
            return next(item.count for item in summary.recorded if item.id == "jobs_failed")

        today, yesterday = failed(self.read()), failed(self.read(day=day))
        self.run_job(policy, midnight, OperationalJobStatus.FAILED)
        self.run_job(policy, midnight - timedelta(microseconds=1), OperationalJobStatus.FAILED)
        self.assertEqual((failed(self.read()), failed(self.read(day=day))), (today + 1, yesterday + 1))
        earlier = self.read(day=day)
        self.assertEqual((earlier.current, earlier.attention, earlier.day), (False, None, day))

    def test_a_future_day_or_a_time_without_a_zone_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "daily_summary_day_is_in_the_future"):
            self.read(day=NOW.date() + timedelta(days=1))
        with self.assertRaisesRegex(ValueError, "daily_summary_time_must_be_timezone_aware"):
            self.read(now=NOW.replace(tzinfo=None))


if __name__ == "__main__":
    unittest.main()
