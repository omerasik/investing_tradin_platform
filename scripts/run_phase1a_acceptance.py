"""Run Phase 1A in a fresh loopback-only PG16 container and temporary data root."""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DB = "trade_phase1a_fixture"
OWNER = "phase1a_owner"
READER = "phase1a_reader"
SEED_MEMORY_BYTES = 1024**3
SEED_TIMEOUT_SECONDS = 120


def port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url: str, process: subprocess.Popen) -> None:
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Service exited before readiness: {url}")
        try:
            with opener.open(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            time.sleep(0.25)
    raise RuntimeError(f"Service did not become ready: {url}")


def configure_database(admin: str, owner: str, reader: str, env: dict[str, str]) -> None:
    deadline = time.monotonic() + 30
    while True:
        try:
            connection = psycopg.connect(admin, hostaddr="127.0.0.1", connect_timeout=2)
            break
        except psycopg.OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)
    with connection as conn:
        for role, password in ((OWNER, owner), (READER, reader)):
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)
            ))
        conn.execute(f"ALTER DATABASE {DB} OWNER TO {OWNER}")
        conn.execute(f"REVOKE ALL ON DATABASE {DB} FROM PUBLIC")
        conn.execute(f"GRANT CONNECT ON DATABASE {DB} TO {READER}")
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        conn.execute(f"GRANT USAGE ON SCHEMA public TO {READER}")
        conn.execute(f"ALTER ROLE {READER} SET default_transaction_read_only = on")
        conn.execute(f"ALTER ROLE {READER} SET statement_timeout = '5s'")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=ROOT, env=env, check=True, timeout=90)
    with psycopg.connect(admin, hostaddr="127.0.0.1") as conn:
        conn.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}")


def seed(root: Path, env: dict[str, str], output: Path) -> dict:
    """Bound elapsed time and resident memory of the single seed/worker process."""
    with output.open("w") as receipt, subprocess.Popen(
        [sys.executable, "-m", "scripts.phase1a_fixture", "seed", "--root", str(root)],
        cwd=ROOT, env=env, stdout=receipt,
    ) as process:
        deadline = time.monotonic() + SEED_TIMEOUT_SECONDS
        try:
            while process.poll() is None:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Seed exceeded the 120 second limit")
                try:
                    status = Path(f"/proc/{process.pid}/status").read_text()
                except FileNotFoundError:
                    break
                for line in status.splitlines():
                    if line.startswith("VmRSS:") and int(line.split()[1]) * 1024 > SEED_MEMORY_BYTES:
                        raise RuntimeError("Seed exceeded the 1 GiB RSS limit")
                time.sleep(0.05)
        finally:
            if process.poll() is None:
                process.kill()
        if process.wait():
            raise RuntimeError("Synthetic study seed failed")
    result = json.loads(output.read_text())
    if not 0 < result["measurements"]["peak_rss_bytes"] <= SEED_MEMORY_BYTES:
        raise RuntimeError("Synthetic worker exceeded the recorded memory limit")
    return result


@contextlib.contextmanager
def serve(command: list[str], cwd: Path, env: dict[str, str], url: str):
    with tempfile.TemporaryFile(mode="w+t") as log, subprocess.Popen(
        command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
    ) as process:
        try:
            wait_http(url, process)
            yield
        except Exception:
            log.seek(0)
            print(log.read()[-6000:], file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


def check_database_reader(dsn: str) -> None:
    """Disable the session default to prove privileges independently of read-only mode."""
    with psycopg.connect(dsn, hostaddr="127.0.0.1", autocommit=True) as conn:
        if conn.execute("SHOW default_transaction_read_only").fetchone() != ("on",):
            raise RuntimeError("Fixture reader lacks the read-only session default")
        conn.execute("SET default_transaction_read_only = off")
        conn.execute("SELECT study_id FROM strategy_lab_studies LIMIT 0")
        for statement in (
            "CREATE TABLE phase1a_forbidden(id int)",
            "CREATE TEMP TABLE phase1a_forbidden(id int)",
            "DELETE FROM strategy_lab_studies WHERE false",
        ):
            try:
                conn.execute(statement)
            except psycopg.errors.InsufficientPrivilege:
                continue
            raise RuntimeError("Fixture reader has write privileges")


def start_disposable_database(container: str) -> tuple[str, str, dict[str, str]]:
    """Create the isolated acceptance cluster used by both replay checks."""
    admin, owner, reader = (secrets.token_hex(24) for _ in range(3))
    subprocess.run([
        "docker", "run", "--pull", "never", "--rm", "-d", "--name", container,
        "--memory", "256m", "--memory-swap", "256m", "--cpus", "0.5",
        "--publish", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD",
        "-e", f"POSTGRES_DB={DB}", "postgres:16-alpine", "-c", "shared_buffers=32MB",
        "-c", "work_mem=2MB", "-c", "max_connections=16",
    ], env=dict(os.environ, POSTGRES_PASSWORD=admin), check=True, timeout=30,
        stdout=subprocess.DEVNULL)
    address = subprocess.check_output(["docker", "port", container, "5432/tcp"],
                                      text=True, timeout=10).strip()
    if not address.startswith("127.0.0.1:"):
        raise RuntimeError("Disposable database port is not loopback-only")
    owner_dsn = f"postgresql://{OWNER}:{owner}@{address}/{DB}"
    reader_dsn = f"postgresql://{READER}:{reader}@{address}/{DB}"
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("PG", "POSTGRES_", "TRADE_PLATFORM_", "LITE_", "PHASE1A_", "PHASE1B_"))
        and key != "DATABASE_URL"
    }
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
               NUMEXPR_NUM_THREADS="1", ARROW_NUM_THREADS="1")
    configure_database(f"postgresql://postgres:{admin}@{address}/{DB}", owner, reader,
                       dict(env, POSTGRES_DSN=owner_dsn))
    check_database_reader(reader_dsn)
    return owner_dsn, reader_dsn, env


def run(temp: Path, container: str) -> dict:
    started = time.monotonic()
    owner_dsn, reader_dsn, env = start_disposable_database(container)
    operator, view, session = (secrets.token_hex(24) for _ in range(3))
    receipt = temp / "receipt.json"
    root = temp / "synthetic"
    api_port, web_port = port(), port()
    api_url, web_url = (f"http://127.0.0.1:{value}" for value in (api_port, web_port))
    api_env = dict(env, PHASE1A_DSN=reader_dsn, PHASE1A_ROOT=str(root),
                   TRADE_PLATFORM_OPERATOR_TOKEN=operator)
    dashboard_config = temp / "dashboard.json"
    dashboard_config.write_text(json.dumps({"api_base_url": api_url, "dashboard_origin": web_url}))
    dashboard_env = dict(
        env,
        TRADE_PLATFORM_LITE="1", TRADE_PLATFORM_PHASE1A_SYNTHETIC="1",
        TRADE_PLATFORM_DASHBOARD_CONFIG_PATH=str(dashboard_config),
        TRADE_PLATFORM_API_BASE_URL=api_url, TRADE_PLATFORM_DASHBOARD_ORIGIN=web_url,
        TRADE_PLATFORM_OPERATOR_TOKEN=operator, TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN=view,
        TRADE_PLATFORM_SESSION_SECRET=session, NEXT_TELEMETRY_DISABLED="1",
        PHASE1A_RECEIPT=str(receipt), DASHBOARD_URL=web_url,
    )
    seed_env = dict(env, PHASE1A_DSN=owner_dsn)
    first = seed(root, seed_env, receipt)
    browser_runs = []
    for _ in range(2):
        api = [sys.executable, "-m", "uvicorn", "scripts.phase1a_fixture:create_api",
               "--factory", "--host", "127.0.0.1", "--port", str(api_port)]
        dashboard = ["node", "node_modules/next/dist/bin/next", "start",
                     "--hostname", "127.0.0.1", "--port", str(web_port)]
        with (
            serve(api, ROOT, api_env, api_url + "/health/lite-ready"),
            serve(dashboard, WEB, dashboard_env, web_url + "/login"),
        ):
            result = subprocess.check_output(["node", "scripts/smoke-phase1a.mjs"], cwd=WEB,
                                             env=dashboard_env, timeout=90, text=True)
            browser_runs.append(json.loads(result))
    replay = seed(root, seed_env, receipt)
    if first["identity"] != replay["identity"] or replay["worker"]["claimed"] != 0:
        raise RuntimeError("Replay changed canonical identities/results or reclaimed a completed trial")
    with psycopg.connect(owner_dsn, hostaddr="127.0.0.1") as conn:
        database_bytes, = conn.execute("SELECT pg_database_size(current_database())").fetchone()
    return {
        "status": "PASS", "browser_runs": browser_runs, "first_run": first, "replay": replay,
        "database_bytes": database_bytes, "total_wall_seconds": time.monotonic() - started,
    }


def main() -> None:
    if sys.platform != "linux" or not (WEB / ".next" / "BUILD_ID").is_file():
        raise SystemExit("Run on Linux with a production Next.js build in web/.next")
    if any((WEB / name).exists() for name in (".env", ".env.local", ".env.production", ".env.production.local")):
        raise SystemExit("Use a fixture checkout without dashboard dotenv files")
    container = f"trade-phase1a-{uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="trade-phase1a-") as directory:
        try:
            print(json.dumps(run(Path(directory), container), indent=2))
        finally:
            subprocess.run(["docker", "stop", container], check=False, timeout=20,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
