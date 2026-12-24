"""One day of the platform in one read: what needs a person now, how old the data is, what was recorded.

Read-only and derived. Nothing is stored, scheduled or sent, so a restart cannot repeat or lose an entry: the same
records always give the same entries, each with a stable ``key`` and the record that proves it.

* **Attention** holds only what is true at the moment of reading, so it exists for the current UTC day alone. For an
  earlier day it is ``None``: the platform does not reconstruct what was open then.
* **Data age** states times and never judges them. No age limit is defined here, because none is recorded.
* **Recorded** counts rows by the time the platform wrote them, not by the time they are about.

Several records of one problem become one entry with a count. A job is one entry whatever the number of its failed runs,
and an open alert about that same job is not listed a second time.

Price alerts are added by the caller (``personal_price_alerts_v1``), because the prices are not in the database.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final, Literal

from pydantic import BaseModel

from .operational_jobs import PostgresOperationalJobStore

DAILY_SUMMARY_VERSION_V1: Final = "daily-summary-v1"

AttentionKind = Literal["EMERGENCY_STOP", "INCIDENT_OPEN", "JOB_FAILED", "JOB_OVERDUE", "DATA_CHECK_BLOCKS", "ALERT_OPEN",
                        "PRICE_REACHED", "PRICE_ALERTS_NOT_CHECKED"]

#: Alert sources that report on a job, whose resource is ``job:<name>``.
_JOB_ALERT_SOURCES: Final = frozenset({"scheduler_worker", "operational_job_monitor"})

#: What was written on a day: entry id, table, the column with the writing time, and an optional condition.
_RECORDED: Final[tuple[tuple[str, str, str, str | None], ...]] = (
    ("datasets", "historical_dataset_versions", "created_at", None),
    ("filings", "pit_fundamental_filings", "ingested_at", None),
    ("data_checks", "data_health_assessments", "evaluated_at", None),
    ("studies", "strategy_lab_study_manifests", "recorded_at", None),
    ("backtests", "research_experiments", "created_at", None),
    ("signals", "runtime_signal_proposals", "created_at", None),
    ("risk_allowed", "risk_decisions", "decided_at", "approved"),
    ("risk_refused", "risk_decisions", "decided_at", "NOT approved"),
    ("paper_orders", "paper_order_intents", "created_at", None),
    ("portfolio_entries", "personal_portfolio_transactions", "recorded_at", None),
    ("jobs_succeeded", "operational_job_runs", "completed_at", "status='SUCCEEDED'"),
    ("jobs_failed", "operational_job_runs", "completed_at", "status='FAILED'"),
)


class AttentionView(BaseModel):
    key: str
    kind: AttentionKind
    #: What it is about: the scope of a stop, the name of a job, the code of an alert.
    subject: str
    severity: Literal["WARNING", "CRITICAL"]
    since: datetime
    #: How many records say the same. The evidence is the newest of them.
    count: int
    evidence_table: str
    evidence_id: str


class DataAgeView(BaseModel):
    id: str
    #: When the platform last wrote such a record; ``None`` when it never has.
    recorded_at: datetime | None
    #: Up to when the newest record speaks, where the record states it.
    covers_until: datetime | None
    evidence_table: str
    evidence_id: str | None


class RecordedView(BaseModel):
    id: str
    count: int


class DailySummaryView(BaseModel):
    version: str = DAILY_SUMMARY_VERSION_V1
    as_of: datetime
    day: date
    current: bool
    attention: list[AttentionView] | None
    data_age: list[DataAgeView]
    recorded: list[RecordedView]


def _entry(kind: AttentionKind, subject: str, severity: Any, since: datetime, table: str, evidence_id: object,
           count: int = 1) -> AttentionView:
    return AttentionView(key=f"{kind}:{subject}", kind=kind, subject=subject, severity=severity, since=since, count=count,
                         evidence_table=table, evidence_id=str(evidence_id))


def _stops(cursor: Any, now: datetime) -> Iterable[AttentionView]:
    # The newest event of a scope decides, as in paper decisions. The log is stamped by the database clock, so an event
    # that is minutes ahead of this process still counts: a stop is never hidden by a slow clock.
    cursor.execute("SELECT DISTINCT ON (scope) scope,active,occurred_at,event_id FROM kill_switch_events "
                   "ORDER BY scope,occurred_at DESC,event_id DESC")
    return [_entry("EMERGENCY_STOP", str(row[0]), "CRITICAL", row[2], "kill_switch_events", row[3])
            for row in cursor.fetchall() if row[1]]


def _incidents(cursor: Any, now: datetime) -> Iterable[AttentionView]:
    cursor.execute("SELECT incident_id,severity,declared_at FROM sre_incidents WHERE status<>'RESOLVED' AND declared_at<=%s "
                   "ORDER BY declared_at,incident_id", (now,))
    return [_entry("INCIDENT_OPEN", str(row[0]), row[1], row[2], "sre_incidents", row[0]) for row in cursor.fetchall()]


def _jobs(cursor: Any, now: datetime) -> Iterable[AttentionView]:
    for state in PostgresOperationalJobStore.due_states_in_transaction(cursor, now):
        policy = state.policy
        if not policy.enabled:
            continue
        cursor.execute("SELECT run_id,status,completed_at FROM operational_job_runs WHERE policy_id=%s AND completed_at<=%s "
                       "AND status<>'SKIPPED' ORDER BY completed_at DESC,run_id DESC LIMIT 1", (policy.policy_id, now))
        run = cursor.fetchone()
        if run is not None and str(run[1]) == "FAILED":
            cursor.execute("SELECT count(*),min(completed_at) FROM operational_job_runs WHERE policy_id=%s AND status='FAILED' "
                           "AND completed_at<=%s AND (CAST(%s AS timestamptz) IS NULL OR completed_at>%s)",
                           (policy.policy_id, now, state.last_successful_at, state.last_successful_at))
            failed = cursor.fetchone()
            yield _entry("JOB_FAILED", policy.job_name, "WARNING", failed[1], "operational_job_runs", run[0], int(failed[0]))
        elif state.overdue:
            yield _entry("JOB_OVERDUE", policy.job_name, "WARNING", state.due_at, "operational_job_policy_versions", policy.policy_id)


def _data_checks(cursor: Any, now: datetime) -> Iterable[AttentionView]:
    cursor.execute("SELECT assessment_id,scope_type,scope_value,evaluated_at FROM (SELECT DISTINCT ON "
                   "(scope_type,scope_value,\"interval\",observation_kind) assessment_id,scope_type,scope_value,evaluated_at,blocking "
                   "FROM data_health_assessments WHERE evaluated_at<=%s ORDER BY scope_type,scope_value,\"interval\",observation_kind,"
                   "evaluated_at DESC,assessment_id DESC) newest WHERE blocking ORDER BY evaluated_at DESC,assessment_id", (now,))
    found: dict[str, list[Any]] = {}
    for row in cursor.fetchall():
        found.setdefault(str(row[1]) if row[1] == "GLOBAL" else f"{row[1]}:{row[2]}", []).append(row)
    return [_entry("DATA_CHECK_BLOCKS", scope, "CRITICAL", min(row[3] for row in rows), "data_health_assessments", rows[0][0], len(rows))
            for scope, rows in found.items()]


def _alerts(cursor: Any, now: datetime, jobs: frozenset[str]) -> Iterable[AttentionView]:
    cursor.execute("SELECT alert_id,severity,opened_at,payload->>'source',payload->>'code',payload->>'resource' FROM operational_alerts "
                   "WHERE status<>'RESOLVED' AND opened_at<=%s ORDER BY opened_at DESC,alert_id", (now,))
    found: dict[str, list[Any]] = {}
    for row in cursor.fetchall():
        if row[3] in _JOB_ALERT_SOURCES and str(row[5]).removeprefix("job:") in jobs:
            continue
        found.setdefault(str(row[4]), []).append(row)
    return [_entry("ALERT_OPEN", code, "CRITICAL" if any(row[1] == "CRITICAL" for row in rows) else "WARNING",
                   min(row[2] for row in rows), "operational_alerts", rows[0][0], len(rows)) for code, rows in found.items()]


def _attention(cursor: Any, now: datetime) -> list[AttentionView]:
    jobs = list(_jobs(cursor, now))
    items = [*_stops(cursor, now), *_incidents(cursor, now), *_data_checks(cursor, now), *jobs,
             *_alerts(cursor, now, frozenset(item.subject for item in jobs))]
    return in_order_v1(items)


def in_order_v1(items: Iterable[AttentionView]) -> list[AttentionView]:
    """Serious first, then the newest. The key makes the order total."""
    return sorted(items, key=lambda item: (item.severity != "CRITICAL", -item.since.timestamp(), item.key))


def _data_age(cursor: Any, until: datetime) -> list[DataAgeView]:
    views = []
    for name, table, identity, recorded, covers in (
        ("datasets", "historical_dataset_versions", "dataset_version_id", "created_at", "valid_until"),
        ("filings", "pit_fundamental_filings", "filing_record_id", "ingested_at", "accepted_at"),
        ("live_prices", "runner_consumed_live_bars", "observation_id", "recorded_at", "to_timestamp(bar_open_micros/1000000.0)"),
        ("data_checks", "data_health_assessments", "assessment_id", "evaluated_at", "expected_end"),
    ):
        cursor.execute(f"SELECT {identity},{recorded},{covers} FROM {table} WHERE {recorded}<%s "  # nosec B608 - constants above
                       f"ORDER BY {recorded} DESC,{identity} DESC LIMIT 1", (until,))
        row = cursor.fetchone()
        views.append(DataAgeView(id=name, recorded_at=None if row is None else row[1], covers_until=None if row is None else row[2],
                                 evidence_table=table, evidence_id=None if row is None else str(row[0])))
    return views


def read_daily_summary_v1(cursor: Any, *, now: datetime, day: date | None = None) -> DailySummaryView:
    """The summary of ``day`` (the current UTC day when ``None``) as the records stand at ``now``."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("daily_summary_time_must_be_timezone_aware")
    now = now.astimezone(UTC)
    chosen = now.date() if day is None else day
    if chosen > now.date():
        raise ValueError("daily_summary_day_is_in_the_future")
    start = datetime.combine(chosen, time.min, UTC)
    end = start + timedelta(days=1)
    current = chosen == now.date()
    recorded = []
    for name, table, column, condition in _RECORDED:
        cursor.execute(f"SELECT count(*) FROM {table} WHERE {column}>=%s AND {column}<%s"  # nosec B608 - constants above
                       + ("" if condition is None else f" AND {condition}"), (start, end))
        recorded.append(RecordedView(id=name, count=int(cursor.fetchone()[0])))
    return DailySummaryView(as_of=now, day=chosen, current=current, attention=_attention(cursor, now) if current else None,
                            data_age=_data_age(cursor, end), recorded=recorded)
