"""Read-only Lite composition of the existing API, queries and chart data plane.

No execution authority, command ledger, scheduler, provider or broker is wired.
Use a SELECT-only PostgreSQL login, independently migrated by the local launcher.
The platform's legacy `paper_trading_enabled` flag describes build capability;
it does not enable paper execution in this composition.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .api import build_app
from .config import PlatformConfig
from .operator_dashboard import DashboardQueryError, PostgresOperatorDashboardQueries
from .persistence import PersistenceError, PersistenceTarget, PostgresDatabase
from .security import InMemoryRateLimiter, OperatorAuthenticator
from .terminal_lite_evidence_v1 import verify_lite_subset


def _assert_lite_session(connection: Any) -> None:
    """Fail closed unless this session is the SELECT-only Lite reader on the pinned schema."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, current_setting('server_version_num')::int")
        name, user, version = cursor.fetchone()
        cursor.execute("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user")
        privileges = cursor.fetchone()
        cursor.execute("SHOW default_transaction_read_only")
        readonly = cursor.fetchone()[0]
        if (name, user) != ("trade_terminal_lite", "lite_reader") or not 160000 <= version < 170000:
            raise ValueError("lite_database_identity_or_version_mismatch")
        cursor.execute(
            "SELECT has_database_privilege(current_user, current_database(), 'CREATE'), "
            "has_schema_privilege(current_user, 'public', 'CREATE'), "
            "EXISTS (SELECT 1 FROM information_schema.role_table_grants "
            "WHERE grantee=current_user AND table_schema='public' AND privilege_type<>'SELECT')"
        )
        if any(privileges) or readonly != "on" or any(cursor.fetchone()):
            raise ValueError("lite_reader_must_be_select_only")
        cursor.execute("SELECT version_num FROM alembic_version")
        if cursor.fetchall() != [("20261021_0068",)]:
            raise ValueError("lite_schema_revision_mismatch")


class _LiteDatabase(PostgresDatabase):
    """The Lite reader's single connection, replaced when the server has dropped it.

    Managed free-tier PostgreSQL suspends idle computes and ends their sessions; a long-lived
    connection then fails every query until restart. Before each transaction the session is
    pinged and, only if it is dead, replaced by a new connection to the same DSN that must pass
    the full SELECT-only identity, privilege and schema checks again, so reconnecting can never
    widen what the Lite API may do.
    """

    def __post_init__(self) -> None:
        super().__post_init__()
        self._reconnect_lock = threading.Lock()

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        self._ensure_live()
        with super().transaction() as connection:
            yield connection

    def _ensure_live(self) -> None:
        import psycopg

        with self._reconnect_lock:
            try:
                if self.connection.closed:
                    raise psycopg.OperationalError("connection_closed")
                with self.connection.transaction():
                    self.connection.execute("SELECT 1")
                return
            except psycopg.Error:
                pass
            try:
                self.connection.close()
            except psycopg.Error:
                pass
            try:
                replacement = psycopg.connect(self.dsn, connect_timeout=10)
                with replacement.transaction():
                    _assert_lite_session(replacement)
            except (psycopg.Error, ValueError) as error:
                raise PersistenceError("postgres_connection_failed") from error
            self.connection = replacement


def lite_operator_token() -> str:
    """The operator token with surrounding whitespace removed; fail closed when nothing is left.

    Secret stores commonly hold a trailing newline (``openssl rand | create --data-file=-``).
    The dashboard forwards the token as an HTTP header, and the fetch specification strips
    leading and trailing whitespace from header values, so an un-normalized comparison here
    would reject every forwarded request with 401. Interior whitespace stays a hard error.
    """
    token = os.environ["TRADE_PLATFORM_OPERATOR_TOKEN"].strip()
    if not token or any(character.isspace() for character in token):
        raise ValueError("lite_operator_token_invalid")
    return token


def create_lite_app() -> FastAPI:
    from psycopg.conninfo import conninfo_to_dict

    dsn = os.environ["LITE_READ_DSN"]  # deliberately never reads POSTGRES_DSN
    settings = conninfo_to_dict(dsn)
    if settings.get("dbname") != "trade_terminal_lite" or settings.get("user") != "lite_reader":
        raise ValueError("lite_requires_separate_database_and_reader")
    if os.environ.get("TRADE_PLATFORM_LITE") != "1":
        raise ValueError("lite_query_resource_profile_required")
    root = Path(os.environ["LITE_RESEARCH_ROOT"])
    verify_lite_subset(root)
    database = _LiteDatabase(dsn)
    try:
        with database.connection.transaction():
            _assert_lite_session(database.connection)
        queries = PostgresOperatorDashboardQueries(database)
        app = build_app(
            config=PlatformConfig(
                environment="local_research",
                persistence_target=PersistenceTarget.POSTGRES,
                persistence_location=dsn,
            ),
            authenticator=OperatorAuthenticator(lite_operator_token()),
            rate_limiter=InMemoryRateLimiter(max_requests=300),
            operator_dashboard_queries=queries,
            research_data_root=root,
            # The bucket of the daily pilot job, mounted read-only (pilot_hosting_v1). Without it the pages say "not connected".
            pilot_snapshot_root=Path(os.environ["TRADE_PLATFORM_PILOT_SNAPSHOTS"]) if os.environ.get("TRADE_PLATFORM_PILOT_SNAPSHOTS") else None,
        )
    except Exception:
        database.close()
        raise

    @app.middleware("http")
    async def read_only(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            return JSONResponse(
                status_code=403,
                content={
                    "detail": "LITE_READ_ONLY: research commands, holdout, paper execution and brokers disabled"
                },
            )
        return await call_next(request)

    @app.get("/health/lite-ready")
    def lite_ready():
        # The generic local health route describes platform build capabilities;
        # this deployment probe describes only Lite's actual execution surface.
        try:
            queries.workspace_references()
        except DashboardQueryError:
            return JSONResponse(status_code=503, content={"status": "unavailable"})
        return {
            "status": "ready",
            "environment": "lite",
            "paper_execution_enabled": False,
            "live_trading_enabled": False,
            "research_commands_enabled": False,
        }

    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        try:
            async with previous_lifespan(application) as state:
                yield state
        finally:
            database.close()

    app.router.lifespan_context = lifespan

    return app
