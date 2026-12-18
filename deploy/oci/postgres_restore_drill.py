"""Off-host restore drill for the encrypted PostgreSQL backup (postgres_backup.py).

Standard library only; shells out to ``age``, ``pg_restore`` and ``psql`` (owner-installed).
Run it on a DIFFERENT host than the backup VM, with the downloaded encrypted dump and
its ``manifest.json``. Every failure is closed and raises ``DrillError`` (non-zero exit).

Steps: (1) SHA-256 and size of the *encrypted* object must equal the manifest before
any decryption; (2) ``age -d -i <identity> | pg_restore --no-owner --dbname <scratch>``
streamed, plaintext never written to disk; (3) the scratch DSN must be loopback with
an explicit host, no password (use PGPASSFILE), no host-overriding query parameters, and
a database name starting with the safe prefix (default ``restore_drill_``) so a
production database cannot be targeted; (4) with ``--source-dsn`` the existing
``scripts/verify_postgres_restore.py`` reconciliation runs, otherwise only a
restored-schema sanity check (alembic_version row and critical tables) runs and the
receipt states source reconciliation was NOT performed; (5) a JSON receipt.

The age identity is an operator-supplied FILE PATH: it is never read by this module,
never logged and never stored; a file readable by group/other is refused. The receipt
status is a RESTORE_DRILL_* value and never claims production readiness: a restore
drill is evidence about one backup object, not an executable authority.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess  # nosec B404 - fixed argv, no shell
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import parse_qsl, unquote, urlsplit

RECEIPT_FORMAT = "trade-platform-pg-restore-drill-receipt-v1"
MANIFEST_FORMAT = "trade-platform-pg-backup-manifest-v1"
DEFAULT_SAFE_PREFIX = "restore_drill_"
STATUS_SOURCE_RECONCILED = "RESTORE_DRILL_SOURCE_RECONCILED"
STATUS_SANITY_ONLY = "RESTORE_DRILL_SCHEMA_SANITY_ONLY_SOURCE_NOT_RECONCILED"
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_ALLOWED_QUERY = frozenset({"sslmode", "connect_timeout", "application_name"})
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_PREFIX_RE = re.compile(r"^[a-z][a-z0-9_]*_$")
_CHUNK = 1024 * 1024
_ROOT = Path(__file__).resolve().parents[2]
_VERIFY_SCRIPT = _ROOT / "scripts" / "verify_postgres_restore.py"


class DrillError(RuntimeError):
    """A validation or step failure; the message never contains a DSN, key or path secret."""


class CommandRunner(Protocol):
    def pipeline(
        self, commands: Sequence[Sequence[str]], stdin_path: Path, env: Mapping[str, str]
    ) -> list[int]:
        """Pipe ``stdin_path`` into commands[0], stdout->stdin along; last stdout discarded."""

    def capture(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        """Run one command; return (exit code, stdout)."""


class SubprocessRunner:
    def pipeline(
        self, commands: Sequence[Sequence[str]], stdin_path: Path, env: Mapping[str, str]
    ) -> list[int]:
        processes: list[subprocess.Popen[bytes]] = []
        try:
            with stdin_path.open("rb") as source:
                previous: object = source
                for index, argv in enumerate(commands):
                    last = index == len(commands) - 1
                    process = subprocess.Popen(  # nosec B603 - fixed argv, no shell
                        list(argv),
                        stdin=previous,  # type: ignore[arg-type]
                        stdout=subprocess.DEVNULL if last else subprocess.PIPE,
                        env=dict(env),
                    )
                    if index > 0 and hasattr(previous, "close"):
                        previous.close()  # type: ignore[attr-defined]
                    previous = process.stdout
                    processes.append(process)
                return [process.wait() for process in processes]
        except OSError as error:
            for process in processes:
                process.kill()
            raise DrillError(f"command_failed_to_start:{type(error).__name__}") from None

    def capture(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        try:
            done = subprocess.run(  # nosec B603 - fixed argv, no shell
                list(argv), env=dict(env), capture_output=True, text=True, check=False, timeout=300
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise DrillError(f"command_failed_to_start:{type(error).__name__}") from None
        return done.returncode, done.stdout


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def check_identity_file(path: Path) -> None:
    """Existence and permissions only; the key material is never read."""
    try:
        info = path.stat()
    except OSError as error:
        raise DrillError(f"identity_unreadable:{type(error).__name__}") from None
    if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
        raise DrillError("identity_must_be_a_non_empty_regular_file")
    if info.st_mode & 0o077:
        raise DrillError("identity_file_must_not_be_group_or_world_accessible")


def load_manifest(path: Path) -> dict[str, object]:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise DrillError(f"manifest_unreadable:{type(error).__name__}") from None
    if not isinstance(manifest, dict) or manifest.get("format") != MANIFEST_FORMAT:
        raise DrillError("manifest_format_unrecognised")
    sha = manifest.get("sha256")
    size = manifest.get("size_bytes")
    if not isinstance(sha, str) or not _SHA_RE.match(sha):
        raise DrillError("manifest_sha256_invalid")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise DrillError("manifest_size_invalid")
    return manifest


def verify_encrypted_object(encrypted: Path, manifest: Mapping[str, object]) -> tuple[str, int]:
    if encrypted.name != manifest.get("object"):
        raise DrillError("encrypted_object_name_differs_from_manifest")
    try:
        digest, size = sha256_file(encrypted)
    except OSError as error:
        raise DrillError(f"encrypted_object_unreadable:{type(error).__name__}") from None
    if size != manifest["size_bytes"]:
        raise DrillError("encrypted_object_size_mismatch")
    if digest != manifest["sha256"]:
        raise DrillError("encrypted_object_sha256_mismatch")
    return digest, size


def validate_scratch_dsn(dsn: str, safe_prefix: str = DEFAULT_SAFE_PREFIX) -> str:
    """Return the scratch database name, or fail closed."""
    if not _PREFIX_RE.match(safe_prefix) or len(safe_prefix) < 6:
        raise DrillError("safe_prefix_invalid")
    parts = urlsplit(dsn)
    if parts.scheme not in {"postgresql", "postgres"}:
        raise DrillError("scratch_dsn_must_be_a_postgresql_uri")
    if parts.password is not None or ":" in (parts.netloc.rsplit("@", 1)[0] if "@" in parts.netloc else ""):
        raise DrillError("scratch_dsn_must_not_embed_a_password:use_PGPASSFILE")
    if (parts.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise DrillError("scratch_dsn_host_must_be_explicit_loopback")
    if "," in parts.netloc:
        raise DrillError("scratch_dsn_must_name_exactly_one_host")
    query = parse_qsl(parts.query, keep_blank_values=True)
    if any(key.lower() not in _ALLOWED_QUERY for key, _ in query):
        raise DrillError("scratch_dsn_query_parameter_not_allowed")
    name = unquote(parts.path.lstrip("/"))
    if not name or "/" in name or not name.startswith(safe_prefix):
        raise DrillError("scratch_database_name_must_start_with_safe_prefix")
    return name


def _static_literal(name: str) -> object:
    """A module-level literal parsed statically from the verifier (no psycopg import needed)."""
    try:
        tree = ast.parse(_VERIFY_SCRIPT.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                return ast.literal_eval(node.value)
    except (OSError, ValueError, SyntaxError):
        pass
    raise DrillError(f"{name.lower()}_unavailable")


def _critical_tables() -> tuple[str, ...]:
    """CRITICAL_TABLES parsed statically from the verifier."""
    tables = _static_literal("CRITICAL_TABLES")
    if isinstance(tables, tuple) and tables and all(isinstance(t, str) for t in tables):
        return tables
    raise DrillError("critical_table_list_unavailable")


def _table_introduced_at() -> dict[str, str]:
    introduced = _static_literal("TABLE_INTRODUCED_AT")
    if isinstance(introduced, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in introduced.items()):
        return dict(introduced)
    raise DrillError("table_introduced_at_unavailable")


def _default_verifier() -> Callable[[str, str], dict[str, object]]:
    spec = importlib.util.spec_from_file_location("verify_postgres_restore_drill", _VERIFY_SCRIPT)
    if spec is None or spec.loader is None:
        raise DrillError("verify_postgres_restore_unavailable")
    try:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except ImportError as error:
        raise DrillError(f"verify_postgres_restore_import_failed:{type(error).__name__}") from None
    verify: Callable[[str, str], dict[str, object]] = module.verify_restore
    return verify


def schema_sanity(
    runner: CommandRunner, scratch_dsn: str, env: Mapping[str, str], tables: Sequence[str]
) -> dict[str, object]:
    base = ["psql", "--no-psqlrc", "--no-password", "--tuples-only", "--no-align", "--dbname", scratch_dsn]
    code, out = runner.capture([*base, "-c", "SELECT version_num FROM alembic_version"], env)
    revisions = [line.strip() for line in out.splitlines() if line.strip()]
    if code != 0 or len(revisions) != 1:
        raise DrillError("restored_alembic_version_missing_or_ambiguous")
    code, out = runner.capture(
        [*base, "-c", "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"], env
    )
    if code != 0:
        raise DrillError("restored_table_listing_failed")
    present = {line.strip() for line in out.splitlines() if line.strip()}
    revision = revisions[0]
    # Fail closed on an unrecognisable revision; date-prefixed ids make lexicographic order chronological.
    if not re.fullmatch(r"\d{8}_\d{4}", revision):
        raise DrillError("restored_alembic_revision_unrecognized")
    introduced = _table_introduced_at()
    expected = [t for t in tables if not (t in introduced and revision < introduced[t])]
    early = sorted(t for t in tables if t in introduced and revision < introduced[t] and t in present)
    if early:
        raise DrillError(f"restored_table_present_before_its_revision:{early[0]}")
    missing = sorted(set(expected) - present)
    if missing:
        raise DrillError(f"restored_critical_tables_missing:{len(missing)}:{missing[0]}")
    return {
        "alembic_revision": revision,
        "critical_tables_checked": len(expected),
        "critical_tables_not_applicable_at_revision": len(tables) - len(expected),
        "critical_tables_missing": 0,
    }


def run_drill(
    *,
    encrypted: Path,
    manifest_path: Path,
    identity: Path,
    scratch_dsn: str,
    source_dsn: str | None = None,
    safe_prefix: str = DEFAULT_SAFE_PREFIX,
    runner: CommandRunner | None = None,
    verifier: Callable[[str, str], dict[str, object]] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    environ: Mapping[str, str] | None = None,
) -> dict[str, object]:
    runner = runner or SubprocessRunner()
    scratch_name = validate_scratch_dsn(scratch_dsn, safe_prefix)
    if source_dsn is not None:
        if source_dsn == scratch_dsn:
            raise DrillError("source_and_scratch_dsn_must_differ")
        if not urlsplit(source_dsn).scheme.startswith("postgres"):
            raise DrillError("source_dsn_must_be_a_postgresql_uri")
    check_identity_file(identity)
    manifest = load_manifest(manifest_path)
    tables = _critical_tables()
    reconcile = (verifier or _default_verifier()) if source_dsn is not None else None
    digest, size = verify_encrypted_object(encrypted, manifest)

    env = dict(os.environ if environ is None else environ)
    codes = runner.pipeline(
        (
            ["age", "--decrypt", "-i", str(identity)],
            ["pg_restore", "--no-owner", "--no-password", "--exit-on-error", "--dbname", scratch_dsn],
        ),
        encrypted,
        env,
    )
    if codes != [0, 0]:
        raise DrillError(f"restore_pipeline_failed:age={codes[0]},pg_restore={codes[-1]}")

    sanity = schema_sanity(runner, scratch_dsn, env, tables)
    reconciliation: dict[str, object]
    if source_dsn is not None and reconcile is not None:
        try:
            result = reconcile(source_dsn, scratch_dsn)
        except Exception as error:  # noqa: BLE001  # fail closed; message omits detail that could embed a DSN
            raise DrillError(f"source_reconciliation_failed:{type(error).__name__}") from None
        if result.get("reconciliation") != "MATCHED" or result.get("alembic_revision") != sanity["alembic_revision"]:
            raise DrillError("source_reconciliation_not_matched")
        reconciliation = {"performed": True, "result": "MATCHED", "tables_compared": len(result.get("tables", {}))}  # type: ignore[arg-type]
        status = STATUS_SOURCE_RECONCILED
    else:
        reconciliation = {
            "performed": False,
            "result": "NOT_PERFORMED",
            "note": "no source DSN supplied: only restored-schema sanity was checked; row counts and hashes were NOT reconciled",
        }
        status = STATUS_SANITY_ONLY
    return {
        "format": RECEIPT_FORMAT,
        "status": status,
        "production_ready": False,
        "note": "restore drill evidence only; not production readiness and not executable authority",
        "completed_utc": now().astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"),
        "encrypted_object": encrypted.name,
        "encrypted_sha256": digest,
        "encrypted_size_bytes": size,
        "manifest_created_utc": manifest.get("created_utc"),
        "scratch_database": scratch_name,
        "plaintext_written_to_disk": False,
        "schema_sanity": sanity,
        "source_reconciliation": reconciliation,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--encrypted", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--identity-file", required=True, type=Path)
    parser.add_argument("--scratch-dsn", required=True)
    parser.add_argument("--source-dsn")
    parser.add_argument("--safe-prefix", default=DEFAULT_SAFE_PREFIX)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args(argv)
    try:
        receipt = run_drill(
            encrypted=args.encrypted,
            manifest_path=args.manifest,
            identity=args.identity_file,
            scratch_dsn=args.scratch_dsn,
            source_dsn=args.source_dsn,
            safe_prefix=args.safe_prefix,
        )
    except DrillError as error:
        print(f"pg-restore-drill FAILED {error}", file=sys.stderr)
        return 1
    text = json.dumps(receipt, sort_keys=True, indent=2) + "\n"
    if args.receipt is not None:
        fd = os.open(args.receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
