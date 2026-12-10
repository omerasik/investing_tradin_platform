"""One-time, owner-run bootstrap of the hosted Lite database (Neon or any PostgreSQL 16).

Applies the canonical schema (alembic head) with the OWNER login, creates the SELECT-only
`lite_reader` login the terminal uses, proves it cannot write, and writes the reader DSN to a
0600 file for Secret Manager. No secret is printed. Mirrors scripts/terminal_lite.py's
initialize_database; that function accepts loopback targets only and is left unchanged.

    OWNER_DSN='postgresql://<owner>:<pw>@<host>/trade_terminal_lite?sslmode=require' \
    LITE_READER_PASSWORD='<new long random>' \
    python deploy/cloudrun/bootstrap_hosted_db.py --reader-dsn-out reader.dsn
"""

from __future__ import annotations

import argparse
import os
import subprocess  # nosec B404 - fixed argv, no shell
import sys
from pathlib import Path
from urllib.parse import quote

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[2]
DATABASE = "trade_terminal_lite"
READER = "lite_reader"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reader-dsn-out", required=True, type=Path)
    args = parser.parse_args()
    owner_dsn = os.environ["OWNER_DSN"]
    password = os.environ["LITE_READER_PASSWORD"]
    if len(password) < 24:
        raise SystemExit("reader_password_too_short")
    target = conninfo_to_dict(owner_dsn)
    if target.get("dbname") != DATABASE or target.get("sslmode") not in {"require", "verify-full"}:
        raise SystemExit("owner_dsn_must_name_trade_terminal_lite_with_sslmode_require")
    if target.get("user") == READER:
        raise SystemExit("owner_dsn_must_not_be_the_reader")
    with psycopg.connect(owner_dsn, connect_timeout=30) as conn:
        name, user, version = conn.execute(
            "SELECT current_database(), current_user, current_setting('server_version_num')::int"
        ).fetchone()
        if name != DATABASE or not 160000 <= version < 170000:
            raise SystemExit("database_identity_or_postgres_version_mismatch (PostgreSQL 16 required)")
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("POSTGRES_", "LITE_")) and key not in {"DATABASE_URL", "OWNER_DSN"}}
    env["POSTGRES_DSN"] = owner_dsn
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],  # nosec B603
                   cwd=ROOT, env=env, check=True, timeout=300)
    with psycopg.connect(owner_dsn, connect_timeout=30, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (READER,)).fetchone():
            conn.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(READER), sql.Literal(password)))
        else:
            conn.execute(sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(sql.Identifier(READER), sql.Literal(password)))
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DATABASE)))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(DATABASE), sql.Identifier(READER)))
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(READER)))
        conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(sql.Identifier(READER)))
        conn.execute(sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT SELECT ON TABLES TO {}"
        ).format(sql.Identifier(user), sql.Identifier(READER)))
        conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(sql.Identifier(READER)))
        conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(sql.Identifier(READER)))
    host = target["host"] + (f":{target['port']}" if target.get("port") else "")
    reader_dsn = (f"postgresql://{READER}:{quote(password, safe='')}@{host}/{DATABASE}"
                  f"?sslmode={target['sslmode']}")
    with psycopg.connect(reader_dsn, connect_timeout=30) as conn:
        for statement in ("CREATE TABLE forbidden(x int)", "DELETE FROM strategy_lab_studies"):
            try:
                conn.execute(statement)
            except (psycopg.errors.ReadOnlySqlTransaction, psycopg.errors.InsufficientPrivilege):
                conn.rollback()
            else:
                raise SystemExit("reader_mutation_not_refused")
        revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    descriptor = os.open(args.reader_dsn_out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(reader_dsn)
    print(f"bootstrap_ok schema={revision} reader=SELECT_ONLY mutations=REFUSED reader_dsn_file={args.reader_dsn_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
