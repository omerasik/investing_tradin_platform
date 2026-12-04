"""Generate and serve a disposable, synthetic-only Strategy Lab browser fixture.

This module is a cloud test harness, never a deployment entry point. The
synthetic archive exercises T2 timing internally without claiming market origin.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from collections.abc import Iterator

    from fastapi import FastAPI

    from trade_platform.persistence import PostgresDatabase


DATABASE = "trade_phase1a_fixture"
OWNER = "phase1a_owner"
READER = "phase1a_reader"
ORIGIN = "SYNTHETIC"
FIXTURE_MARKER = "phase1a-synthetic.json"
FIXTURE_VERSION = "phase1a-synthetic-v1"
TRIAL_COUNT = 4
BAR_COUNT = 2880
DISK_LIMIT = 16 * 1024**2
WRITER_LOCK = 140101


@contextmanager
def _fixture_database(dsn: str, user: str) -> Iterator[PostgresDatabase]:
    from psycopg.conninfo import conninfo_to_dict

    from trade_platform.persistence import PostgresDatabase

    settings = conninfo_to_dict(dsn)
    if (
        settings.keys() - {"dbname", "host", "port", "user", "password"}
        or settings.get("host") != "127.0.0.1"
        or not settings.get("port", "").isdecimal()
        or settings.get("dbname") != DATABASE
        or settings.get("user") != user
        or os.environ.get("PGHOSTADDR", "127.0.0.1") != "127.0.0.1"
    ):
        raise ValueError("phase1a_requires_dedicated_loopback_fixture_dsn")

    database = PostgresDatabase(dsn)
    try:
        with database.transaction() as connection:
            name, current_user, server, version = connection.execute(
                "SELECT current_database(), current_user, host(inet_server_addr()), "
                "current_setting('server_version_num')::int"
            ).fetchone()
            # A loopback-published Docker port reaches the container's own
            # address, so validate the name and role independently of it.
            if (name, current_user) != (DATABASE, user) or server is None:
                raise ValueError("phase1a_database_identity_mismatch")
            if not 160000 <= version < 170000:
                raise ValueError("phase1a_requires_postgres16")
            unsafe, = connection.execute(
                "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls "
                "OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member=r.oid) "
                "FROM pg_roles r WHERE rolname=current_user"
            ).fetchone()
            if unsafe:
                raise ValueError("phase1a_requires_unprivileged_database_role")
            if user == READER:
                _assert_read_only(connection)
        yield database
    finally:
        database.close()


def _assert_read_only(connection: Any) -> None:
    readonly, = connection.execute("SHOW default_transaction_read_only").fetchone()
    capabilities = connection.execute(
        "SELECT has_database_privilege(current_database(), 'CREATE, TEMP'), "
        "has_schema_privilege('public', 'CREATE'), "
        "EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f') "
        "AND has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'))"
    ).fetchone()
    if readonly != "on" or any(capabilities):
        raise ValueError("phase1a_reader_must_be_select_only")


def _isolated_root(root: Path, *, initialize: bool) -> dict[str, Any]:
    if root.is_symlink() or root.resolve() != root.absolute():
        raise ValueError("phase1a_requires_an_isolated_unlinked_root")
    marker = root / FIXTURE_MARKER
    if marker.is_symlink():
        raise ValueError("phase1a_fixture_marker_must_not_be_symlink")
    if marker.is_file():
        payload = json.loads(marker.read_text(encoding="utf-8"))
        if payload.get("version") == FIXTURE_VERSION and payload.get("data_origin") == ORIGIN:
            return payload
        raise ValueError("phase1a_invalid_fixture_marker")
    if not initialize:
        raise ValueError("phase1a_fixture_marker_required")
    root.mkdir(exist_ok=True, mode=0o700)
    if any(root.iterdir()):
        raise ValueError("phase1a_refuses_existing_data_root")
    payload = {"version": FIXTURE_VERSION, "data_origin": ORIGIN}
    with marker.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle)
    return payload


def _fixture_bytes(root: Path) -> int:
    total = 0
    for entry in root.rglob("*"):
        if entry.is_symlink():
            raise ValueError("phase1a_fixture_must_not_include_symlinks")
        if entry.is_file():
            total += entry.stat().st_size
            if total > DISK_LIMIT:
                raise ValueError("phase1a_fixture_exceeds_disk_budget")
    return total


def _check_fixture_store(root: Path, dataset_id: UUID, chart_manifest_hash: str) -> int:
    from trade_platform.public_archive_research_bars_v1 import load_research_bar_dataset_v1
    from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1

    directory = root / "data" / "v1" / "datasets" / "public-archive-bars"
    if {item.name for item in directory.glob("*.json")} != {f"{dataset_id}.json"}:
        raise ValueError("phase1a_expected_exactly_one_fixture_dataset")
    dataset = load_research_bar_dataset_v1(ResearchFrameStoreV1(root / "data"), dataset_id)
    if (
        dataset.bar_frame_manifest_hash != chart_manifest_hash
        or dataset.identity["bar_frame"]["row_count"] != BAR_COUNT
        or dataset.identity["symbol"] != "BTCUSDT"
        or dataset.identity["day_gaps"]
        or dataset.identity["not_published_days"]
        or dataset.identity.get("rejected_days")
    ):
        raise ValueError("phase1a_fixture_dataset_identity_mismatch")
    dataset_bytes = ResearchFrameStoreV1(root / "data").load_manifest(chart_manifest_hash).total_bytes
    if dataset_bytes > DISK_LIMIT:
        raise ValueError("phase1a_fixture_exceeds_dataset_budget")
    return dataset_bytes


def _persisted_accounting(database: PostgresDatabase, study_id: UUID) -> dict[str, Any]:
    # The canonical manifest carries the trial denominator and result hashes in
    # ordinal order. Verify it and the exact database contents before serving.
    from trade_platform.strategy_lab_ledger_v1 import TrialOutcomeV1, result_content_hash_v1
    from trade_platform.strategy_lab_study_v1 import identity_hash_v1

    with database.transaction() as connection:
        studies = connection.execute("SELECT study_id, identity FROM strategy_lab_studies").fetchall()
        if len(studies) != 1 or studies[0][0] != study_id:
            raise ValueError("phase1a_expected_exactly_one_fixture_study")
        manifests = connection.execute(
            "SELECT manifest_hash, planned_trial_count, result_count, identity "
            "FROM strategy_lab_study_manifests WHERE study_id=%s",
            (study_id,),
        ).fetchall()
        if len(manifests) != 1:
            raise ValueError("phase1a_expected_exactly_one_study_manifest")
        manifest_hash, planned, result_count, payload = manifests[0]
        manifest_hash = str(manifest_hash).strip()
        counts = connection.execute(
            "SELECT (SELECT count(*) FROM strategy_lab_trials), "
            "(SELECT count(*) FROM strategy_lab_trial_results)"
        ).fetchone()
        if (
            identity_hash_v1(payload) != manifest_hash
            or counts != (TRIAL_COUNT, TRIAL_COUNT)
            or planned != result_count
            or planned != TRIAL_COUNT
            or payload["outcomes"]["EVALUATED"] != TRIAL_COUNT
            or payload["final_states"] != {"SUCCEEDED": TRIAL_COUNT}
        ):
            raise ValueError("phase1a_fixture_manifest_or_accounting_mismatch")
        rows = connection.execute(
            "SELECT t.trial_id, t.ordinal, t.content_hash, r.result_content_hash, r.outcome, "
            "r.cost_policy_slot, r.metrics FROM strategy_lab_trials t "
            "JOIN strategy_lab_trial_results r USING (trial_id) WHERE t.study_id=%s ORDER BY t.ordinal",
            (study_id,),
        ).fetchall()
        canonical = []
        for trial_id, ordinal, trial_hash, result_hash, outcome, cost, metrics in rows:
            trial_hash, result_hash = str(trial_hash).strip(), str(result_hash).strip()
            if result_content_hash_v1(
                trial_content_hash=trial_hash,
                outcome=TrialOutcomeV1(outcome),
                metrics=metrics,
                cost_policy_slot=cost,
            ) != result_hash:
                raise ValueError("phase1a_persisted_result_hash_mismatch")
            canonical.append({
                "trial_id": str(trial_id), "ordinal": ordinal, "trial_content_hash": trial_hash,
                "result_content_hash": result_hash, "outcome": outcome, "metrics": metrics,
            })
        if canonical != payload["results"]:
            raise ValueError("phase1a_persisted_manifest_differs_from_results")
        return {
            "study_manifest_hash": manifest_hash,
            "result_hashes": {row["trial_id"]: row["result_content_hash"] for row in canonical},
            "trial_count": planned,
            "outcomes": payload["outcomes"],
            "dataset_id": studies[0][1]["datasets"][0]["dataset_version_id"],
        }


def seed(dsn: str, root: Path) -> dict[str, Any]:
    # Set native numerical thread limits before importing Arrow and NumPy.
    for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[variable] = "1"

    import pyarrow as pa

    from scripts.research_performance import _resources
    from tests.test_strategy_lab_e2e_fixture import build_window_and_study
    from trade_platform.public_archive_research_bars_v1 import load_research_bar_dataset_v1
    from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1
    from trade_platform.strategy_lab_data_loading_v1 import BarStrategyEvaluatorV1
    from trade_platform.strategy_lab_ledger_v1 import PostgresStrategyLabLedgerV1
    from trade_platform.strategy_lab_manifest_v1 import (
        PostgresStrategyLabManifestStoreV1,
        build_study_manifest_v1,
    )
    from trade_platform.strategy_lab_study_v1 import ParameterDomainV1 as Domain
    from trade_platform.strategy_lab_study_v1 import ParameterSpaceV1
    from trade_platform.strategy_lab_worker_v1 import run_trial_worker_v1

    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    root = root.absolute()
    with _fixture_database(dsn, OWNER) as database:
        with database.transaction() as connection:
            locked, = connection.execute("SELECT pg_try_advisory_lock(%s)", (WRITER_LOCK,)).fetchone()
            if not locked:
                raise ValueError("phase1a_fixture_writer_already_running")
            study_rows = connection.execute("SELECT study_id FROM strategy_lab_studies").fetchall()
        marker = _isolated_root(root, initialize=not study_rows)
        _fixture_bytes(root)
        params = ParameterSpaceV1.of(
            Domain.integer_values("entry_bars", [60, 120]),
            Domain.integer_values("exit_bars", [15, 30]),
            Domain.categorical_set("direction", ["long_only"]),
        )
        study, data_root = build_window_and_study(
            root, family="breakout_channel", days=2, space=params
        )
        study = dataclasses.replace(study, label="Synthetic BTCUSDT breakout fixture")
        dataset_id = study.datasets[0].dataset_version_id
        window = load_research_bar_dataset_v1(ResearchFrameStoreV1(data_root), dataset_id)
        chart_manifest_hash = window.bar_frame_manifest_hash
        dataset_bytes = _check_fixture_store(root, dataset_id, chart_manifest_hash)
        _fixture_bytes(root)
        if study_rows and study_rows != [(study.study_id,)]:
            raise ValueError("phase1a_refuses_nonfixture_study")

        ledger = PostgresStrategyLabLedgerV1(database)
        wall_start, cpu_start = time.perf_counter(), time.process_time()
        report = run_trial_worker_v1(
            ledger, study, BarStrategyEvaluatorV1(data_root), worker="phase1a-fixture", batch_size=TRIAL_COUNT,
        )
        wall_seconds = time.perf_counter() - wall_start
        cpu_seconds = time.process_time() - cpu_start
        if report.failed or report.lost_leases or report.stopped:
            raise ValueError("phase1a_canonical_worker_did_not_finish")
        manifest = build_study_manifest_v1(ledger, study)
        PostgresStrategyLabManifestStoreV1(database).record_manifest(manifest)
        identity = {
            "study_id": str(study.study_id),
            "chart_manifest_hash": chart_manifest_hash,
            **_persisted_accounting(database, study.study_id),
        }
        if identity["dataset_id"] != str(dataset_id) or identity["study_manifest_hash"] != manifest.manifest_hash:
            raise ValueError("phase1a_persisted_study_does_not_bind_fixture")
        if "identity" in marker and marker["identity"] != identity:
            raise ValueError("phase1a_fixture_rerun_changed_identity")
        if "identity" not in marker:
            temporary = root / f"{FIXTURE_MARKER}.new"
            with temporary.open("x", encoding="utf-8") as handle:
                json.dump({**marker, "identity": identity}, handle, sort_keys=True)
            temporary.replace(root / FIXTURE_MARKER)
        return {
            "data_origin": ORIGIN,
            "identity": identity,
            "measurements": {
                "worker_wall_seconds": wall_seconds,
                "worker_cpu_seconds": cpu_seconds,
                "peak_rss_bytes": _resources()["peak_rss_bytes"],
                "dataset_bytes": dataset_bytes,
                "fixture_bytes": _fixture_bytes(root),
                "numeric_threads": 1,
            },
            "worker": dataclasses.asdict(report),
        }


def create_api() -> FastAPI:
    from fastapi import Request
    from fastapi.responses import JSONResponse

    from trade_platform.api import build_app
    from trade_platform.config import PlatformConfig
    from trade_platform.operator_dashboard import PostgresOperatorDashboardQueries
    from trade_platform.persistence import PersistenceTarget
    from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

    root = Path(os.environ["PHASE1A_ROOT"])
    marker = _isolated_root(root, initialize=False)
    identity = marker["identity"]
    _fixture_bytes(root)
    study_id = UUID(identity["study_id"])
    _check_fixture_store(root, UUID(identity["dataset_id"]), identity["chart_manifest_hash"])
    dsn = os.environ["PHASE1A_DSN"]
    database_context = _fixture_database(dsn, READER)

    # Resolve before startup so unsafe credentials fail before the API can
    # accept requests; release the dedicated connection through its lifespan.
    database = database_context.__enter__()
    try:
        persisted = _persisted_accounting(database, study_id)
        if any(identity[key] != value for key, value in persisted.items()):
            raise ValueError("phase1a_persisted_identity_mismatch")
        app = build_app(
            config=PlatformConfig(
                environment="local_research",
                persistence_target=PersistenceTarget.POSTGRES,
                persistence_location=dsn,
            ),
            authenticator=OperatorAuthenticator(os.environ["TRADE_PLATFORM_OPERATOR_TOKEN"]),
            rate_limiter=InMemoryRateLimiter(max_requests=1000),
            operator_dashboard_queries=PostgresOperatorDashboardQueries(database),
            research_data_root=root / "data",
        )
    except BaseException:
        database_context.__exit__(None, None, None)
        raise

    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        try:
            async with previous_lifespan(application) as state:
                yield state
        finally:
            database_context.__exit__(None, None, None)

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def read_only(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            return JSONResponse(status_code=403, content={"detail": "LITE_READ_ONLY"})
        response = await call_next(request)
        response.headers["X-Trade-Platform-Data-Origin"] = ORIGIN
        return response

    @app.get("/health/lite-ready")
    def readiness():
        return {
            "status": "ready",
            "environment": "lite",
            "data_origin": ORIGIN,
            "dataset_id": identity["dataset_id"],
            "paper_execution_enabled": False,
            "live_trading_enabled": False,
            "research_commands_enabled": False,
        }

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seed"])
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(seed(os.environ["PHASE1A_DSN"], args.root), sort_keys=True))


if __name__ == "__main__":
    main()
