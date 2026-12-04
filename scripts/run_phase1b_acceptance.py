"""Read the single-day Phase 1B replay in the terminal on disposable services."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from scripts.phase1a_fixture import READER, _fixture_database
from scripts.run_phase1a_acceptance import ROOT, WEB, port, serve, start_disposable_database

RECEIPT = "phase1b-replay.json"
PROBE_ORIGIN = "SYNTHETIC_PROBE"
DAY = "2026-08-01"


def read_receipt(root: Path) -> dict:
    if root != root.resolve() or any(path.is_symlink() for path in root.rglob("*")):
        raise ValueError("Phase 1B requires an isolated, unlinked replay root")
    receipt = json.loads((root / RECEIPT).read_text(encoding="utf-8"))
    if (receipt["data_origin"], receipt["status"], receipt["evidence_tier"]) != (
        PROBE_ORIGIN, "PROBE_ONLY", "SYNTHETIC",
    ):
        raise ValueError("Only a synthetic probe is admitted until source rights are verified")
    return receipt


def create_api() -> FastAPI:
    from trade_platform.api import build_app
    from trade_platform.bybit_public_archive_v1 import T2_PUBLICATION_LAG_SLOT_V1
    from trade_platform.config import PlatformConfig
    from trade_platform.instrument_chart_v1 import list_research_window_series_v1
    from trade_platform.operator_dashboard import PostgresOperatorDashboardQueries
    from trade_platform.persistence import PersistenceTarget
    from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

    root = Path(os.environ["PHASE1B_ROOT"])
    receipt = read_receipt(root)
    series = list_research_window_series_v1(root / "data")
    if len(series) != 1:
        raise ValueError("Expected exactly one Phase 1B chart series")
    item = series[0]
    window = item.window
    if (
        item.instrument != "BTCUSDT" or window is None
        or window.first_utc_day != DAY or window.last_utc_day != DAY
        or str(item.dataset_version_id) != receipt["dataset_id"]
        or item.manifest_hash != receipt["chart_manifest_hash"]
        or window.content_hash != receipt["dataset_content_hash"]
        or window.bar_logical_content_hash != receipt["bar_logical_content_hash"]
        or item.tier_ceiling != "NO_TIMING_AUTHORITY"
    ):
        raise ValueError("Phase 1B series does not match replay receipt")

    dsn = os.environ["PHASE1B_DSN"]
    db_context = _fixture_database(dsn, READER)
    database = db_context.__enter__()
    try:
        with database.transaction() as connection:
            if connection.execute("SELECT EXISTS (SELECT 1 FROM strategy_lab_studies)").fetchone() != (False,):
                raise ValueError("Phase 1B reader requires an empty study ledger")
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
        db_context.__exit__(None, None, None)
        raise

    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        try:
            async with previous_lifespan(application) as state:
                yield state
        finally:
            db_context.__exit__(None, None, None)

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def read_only(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            return JSONResponse(status_code=403, content={"detail": "LITE_READ_ONLY"})
        response = await call_next(request)
        response.headers["X-Trade-Platform-Data-Origin"] = receipt["data_origin"]
        return response

    @app.get("/health/lite-ready")
    def readiness():
        return {
            "status": "ready",
            "environment": "lite",
            "data_origin": receipt["data_origin"],
            "dataset_id": str(item.dataset_version_id),
            "publication_lag": T2_PUBLICATION_LAG_SLOT_V1,
            "strategy_scoring_enabled": False,
            "paper_execution_enabled": False,
            "live_trading_enabled": False,
            "research_commands_enabled": False,
        }

    return app


def run(root: Path, temp: Path, container: str) -> dict:
    read_receipt(root)
    _, reader, env = start_disposable_database(container)
    operator, view, session = (secrets.token_hex(24) for _ in range(3))
    api_port, web_port = port(), port()
    api_url, web_url = (f"http://127.0.0.1:{value}" for value in (api_port, web_port))
    dashboard_config = temp / "dashboard.json"
    dashboard_config.write_text(json.dumps({"api_base_url": api_url, "dashboard_origin": web_url}))
    api_env = dict(env, PHASE1B_DSN=reader, PHASE1B_ROOT=str(root), TRADE_PLATFORM_OPERATOR_TOKEN=operator)
    dashboard_env = dict(
        env, TRADE_PLATFORM_LITE="1", TRADE_PLATFORM_PHASE1B_REPLAY="1",
        TRADE_PLATFORM_PHASE1B_SYNTHETIC="1",
        TRADE_PLATFORM_DASHBOARD_CONFIG_PATH=str(dashboard_config),
        TRADE_PLATFORM_API_BASE_URL=api_url, TRADE_PLATFORM_DASHBOARD_ORIGIN=web_url,
        TRADE_PLATFORM_OPERATOR_TOKEN=operator, TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN=view,
        TRADE_PLATFORM_SESSION_SECRET=session, NEXT_TELEMETRY_DISABLED="1",
        PHASE1B_RECEIPT=str(root / RECEIPT), DASHBOARD_URL=web_url,
    )
    api = [sys.executable, "-m", "uvicorn", "scripts.run_phase1b_acceptance:create_api",
           "--factory", "--host", "127.0.0.1", "--port", str(api_port)]
    dashboard = ["node", "node_modules/next/dist/bin/next", "start",
                 "--hostname", "127.0.0.1", "--port", str(web_port)]
    with (
        serve(api, ROOT, api_env, api_url + "/health/lite-ready"),
        serve(dashboard, WEB, dashboard_env, web_url + "/login"),
    ):
        output = subprocess.check_output(["node", "scripts/smoke-phase1b.mjs"], cwd=WEB,
                                         env=dashboard_env, timeout=90, text=True)
    return json.loads(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    args = parser.parse_args()
    if sys.platform != "linux" or not (WEB / ".next" / "BUILD_ID").is_file():
        raise SystemExit("Run on Linux with a production Next.js build in web/.next")
    if any((WEB / name).exists() for name in (".env", ".env.local", ".env.production", ".env.production.local")):
        raise SystemExit("Use a fixture checkout without dashboard dotenv files")
    container = f"trade-phase1b-{uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="trade-phase1b-") as directory:
        try:
            print(json.dumps(run(args.replay.absolute(), Path(directory), container), indent=2))
        finally:
            subprocess.run(["docker", "stop", container], check=False, timeout=20,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
