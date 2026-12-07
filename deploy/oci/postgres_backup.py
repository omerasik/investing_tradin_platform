"""Nightly encrypted PostgreSQL backup: pg_dump -> age -> SHA-256 manifest -> write-only PAR.

Standard library only; shells out to ``pg_dump`` and ``age`` (both must be installed
by the owner). Backs up the platform's own database; no exchange, broker or provider
credential is involved. Every configuration item is read from the environment (the
unit's EnvironmentFile) and every failure is closed: a missing recipient file, a
recipient file that is empty or contains a private key, a missing PAR file, a DSN
that embeds a password, a non-zero ``pg_dump``/``age`` exit, or an upload that did
not create a new object stops the run non-zero (``OnFailure`` pages) and keeps
whatever local generations already exist.

Confidentiality: the dump is streamed ``pg_dump | age -R <recipients>`` and the
plaintext is never written to disk. Only a PUBLIC recipient list is read; the
private identity must live off-host, so the VM cannot decrypt its own backups.
Integrity: ``manifest.json`` carries the SHA-256 and size of the *encrypted* object
that is uploaded; the manifest is uploaded beside it. The write-only PAR cannot read
objects back, so upload success means "accepted", never "restorable": restore
into a scratch database and run ``scripts/verify_postgres_restore.py`` periodically.

Environment (see pg-backup.env.example):
  PG_BACKUP_DBNAME            libpq database name or URI WITHOUT a password (required)
  PG_BACKUP_AGE_RECIPIENTS    path to an age recipients file, public keys only (required)
  PG_BACKUP_PAR_FILE          path to a file holding a write-only bucket PAR URL (required)
  PG_BACKUP_DIR               local generation directory (default /var/lib/trade-capture-pg-backup)
  PG_BACKUP_KEEP              local generations to keep, integer >= 1 (default 7)
  PG_BACKUP_OBJECT_PREFIX     object-name prefix (default "postgres")
Connection secrets belong in a libpq passfile (PGPASSFILE) or peer auth, never here.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess  # nosec B404 - fixed argv, no shell
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

MANIFEST_FORMAT = "trade-platform-pg-backup-manifest-v1"
DEFAULT_DIR = "/var/lib/trade-capture-pg-backup"
DEFAULT_KEEP = 7
DEFAULT_PREFIX = "postgres"
_STAMP_RE = re.compile(r"^pg-(\d{8}T\d{6}Z)\.dump\.age$")
_PREFIX_RE = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
_RECIPIENT_RE = re.compile(r"^(age1[0-9a-z]+|ssh-(ed25519|rsa) \S+.*)$")
_CHUNK = 1024 * 1024


class BackupError(RuntimeError):
    """A configuration or step failure; the message never contains a URL or key."""


class CommandRunner(Protocol):
    def pipeline(self, commands: Sequence[Sequence[str]], output: Path, env: Mapping[str, str]) -> list[int]:
        """Run ``commands`` piped stdout->stdin, last stdout to ``output``; exit codes in order."""


class SubprocessRunner:
    def pipeline(self, commands: Sequence[Sequence[str]], output: Path, env: Mapping[str, str]) -> list[int]:
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        processes: list[subprocess.Popen[bytes]] = []
        try:
            with os.fdopen(fd, "wb") as sink:
                previous = None
                for index, argv in enumerate(commands):
                    last = index == len(commands) - 1
                    process = subprocess.Popen(  # nosec B603 - fixed argv, no shell
                        list(argv),
                        stdin=previous,
                        stdout=sink if last else subprocess.PIPE,
                        env=dict(env),
                    )
                    if previous is not None:
                        previous.close()
                    previous = process.stdout
                    processes.append(process)
                return [process.wait() for process in processes]
        except OSError as error:
            for process in processes:
                process.kill()
            raise BackupError(f"command_failed_to_start:{type(error).__name__}") from None


class ObjectStore(Protocol):
    def put_new(self, name: str, body: bytes) -> bool: ...


@dataclass(frozen=True)
class BackupConfig:
    dbname: str
    recipients_file: Path
    par_file: Path
    directory: Path
    keep: int
    prefix: str


def load_config(environ: Mapping[str, str]) -> BackupConfig:
    def required(name: str) -> str:
        value = environ.get(name, "").strip()
        if not value:
            raise BackupError(f"missing_config:{name}")
        return value

    dbname = required("PG_BACKUP_DBNAME")
    if re.search(r"password\s*=", dbname, re.IGNORECASE) or re.search(r"://[^/@]*:[^/@]*@", dbname):
        raise BackupError("dbname_must_not_embed_a_password:use_PGPASSFILE")
    raw_keep = environ.get("PG_BACKUP_KEEP", str(DEFAULT_KEEP)).strip()
    if not raw_keep.isdigit() or int(raw_keep) < 1:
        raise BackupError("PG_BACKUP_KEEP_must_be_an_integer_>=_1")
    prefix = environ.get("PG_BACKUP_OBJECT_PREFIX", DEFAULT_PREFIX).strip().strip("/")
    if not _PREFIX_RE.match(prefix) or ".." in prefix.split("/"):
        raise BackupError("invalid_object_prefix")
    return BackupConfig(
        dbname=dbname,
        recipients_file=Path(required("PG_BACKUP_AGE_RECIPIENTS")),
        par_file=Path(required("PG_BACKUP_PAR_FILE")),
        directory=Path(environ.get("PG_BACKUP_DIR", DEFAULT_DIR).strip() or DEFAULT_DIR),
        keep=int(raw_keep),
        prefix=prefix,
    )


def check_recipients(path: Path) -> str:
    """SHA-256 of a non-empty recipients file of PUBLIC keys only; anything else fails closed."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise BackupError(f"recipients_unreadable:{type(error).__name__}") from None
    recipients = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "SECRET-KEY" in line or "PRIVATE KEY" in line:
            raise BackupError("recipients_file_contains_a_private_key")
        if not _RECIPIENT_RE.match(line):
            raise BackupError("recipients_file_has_an_unrecognised_line")
        recipients += 1
    if recipients == 0:
        raise BackupError("recipients_file_has_no_recipient")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _default_store(par_file: Path) -> ObjectStore:
    """The write-only PAR transport of capture_offsite.py (same URL validation)."""
    spec = importlib.util.spec_from_file_location("capture_offsite", Path(__file__).with_name("capture_offsite.py"))
    if spec is None or spec.loader is None:
        raise BackupError("capture_offsite_unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("capture_offsite", module)
    spec.loader.exec_module(module)
    try:
        url = module.read_url_file(par_file, par=True)
    except module.OffsiteError as error:
        raise BackupError(str(error)) from None
    store: ObjectStore = module.ParObjectStoreV1(url, timeout=600.0)
    return store


def prune_generations(directory: Path, keep: int) -> list[str]:
    """Delete all but the newest ``keep`` generations (dump + manifest); returns removed dumps."""
    stamps = sorted(
        (m.group(1) for p in directory.iterdir() if (m := _STAMP_RE.match(p.name))), reverse=True
    )
    removed: list[str] = []
    for stamp in stamps[keep:]:
        for name in (f"pg-{stamp}.dump.age", f"pg-{stamp}.manifest.json"):
            (directory / name).unlink(missing_ok=True)
        removed.append(f"pg-{stamp}.dump.age")
    return removed


def run_backup(
    config: BackupConfig,
    *,
    runner: CommandRunner | None = None,
    store: ObjectStore | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    environ: Mapping[str, str] | None = None,
) -> dict[str, object]:
    runner = runner or SubprocessRunner()
    recipients_sha256 = check_recipients(config.recipients_file)
    # Build the store first: a missing or malformed PAR fails before any dump is taken.
    store = store or _default_store(config.par_file)
    config.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = now().astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    dump = config.directory / f"pg-{stamp}.dump.age"
    manifest_path = config.directory / f"pg-{stamp}.manifest.json"
    partial = config.directory / f".pg-{stamp}.dump.age.part"
    if dump.exists() or manifest_path.exists():
        raise BackupError("generation_already_exists")
    partial.unlink(missing_ok=True)

    env = dict(os.environ if environ is None else environ)
    commands = (
        ["pg_dump", "--format=custom", "--no-password", "--dbname", config.dbname],
        ["age", "--encrypt", "-R", str(config.recipients_file)],
    )
    try:
        codes = runner.pipeline(commands, partial, env)
        if codes != [0, 0]:
            raise BackupError(f"pipeline_failed:pg_dump={codes[0]},age={codes[-1]}")
        digest, size = sha256_file(partial)
        if size == 0:
            raise BackupError("empty_encrypted_dump")
        os.replace(partial, dump)
    finally:
        partial.unlink(missing_ok=True)

    manifest = {
        "format": MANIFEST_FORMAT,
        "created_utc": stamp,
        "database": config.dbname.split("?")[0].rsplit("/", 1)[-1],
        "dump_format": "pg_dump_custom",
        "encryption": "age",
        "recipients_file_sha256": recipients_sha256,
        "object": dump.name,
        "sha256": digest,
        "size_bytes": size,
    }
    manifest_bytes = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
    fd = os.open(manifest_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(manifest_bytes)

    base = f"{config.prefix}/{stamp}"
    # Manifest last: its presence off-host means the dump object was accepted first.
    for name, body in ((f"{base}/{dump.name}", dump.read_bytes()), (f"{base}/{manifest_path.name}", manifest_bytes)):
        if not store.put_new(name, body):
            raise BackupError("remote_object_already_exists")
    removed = prune_generations(config.directory, config.keep)
    return {"object": f"{base}/{dump.name}", "sha256": digest, "size_bytes": size, "pruned": removed}


def main(argv: list[str] | None = None) -> int:
    del argv
    try:
        result = run_backup(load_config(os.environ))
    except BackupError as error:
        print(f"pg-backup FAILED {error}", file=sys.stderr)
        return 1
    print(f"pg-backup OK object={result['object']} sha256={result['sha256']} bytes={result['size_bytes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
