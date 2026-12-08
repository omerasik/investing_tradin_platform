#!/usr/bin/env python3
"""Offline pg_dump -> age -> pg_restore round-trip rehearsal for the terminal's Postgres.

Stdlib only; shells out to pg_dump, pg_restore, psql and age (owner/CI installed). Makes
no network call. It proves only that THIS toolchain can dump, encrypt, decrypt and
restore a database into an empty scratch database and that every public table's
row-content fingerprint (md5 over sorted row text, plus count) is identical afterwards.

It is a REHEARSAL, never a verification of a stored artifact: the receipt always says
`restore_verified: false`. An off-host object counts as RESTORE_VERIFIED only after
that very object has been downloaded and restored on another host (see
deploy/oci/postgres_restore_drill.py and deploy/oci/capture_offsite.py accept-restore);
UPLOADED means "accepted by the service" and nothing more. The scratch database name
must start with `restore_drill_` and must not equal the source database.

Connections use libpq conninfo strings WITHOUT passwords (PGPASSFILE / peer / trust).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess  # nosec B404 - fixed argv, no shell
import sys
from pathlib import Path

RECEIPT_FORMAT = "trade-terminal-restore-rehearsal-v1"
SAFE_PREFIX = "restore_drill_"
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


class RehearsalError(RuntimeError):
    """Closed failure; messages never carry a DSN, key or file content."""


def _dbname(conninfo: str) -> str:
    match = re.search(r"(?:^|\s)dbname=(\S+)", conninfo)
    if match is None:
        raise RehearsalError("conninfo_needs_explicit_dbname")
    return match.group(1)


def validate_conninfo(source: str, scratch: str) -> None:
    for conninfo in (source, scratch):
        if re.search(r"(?:^|\s)password=", conninfo) or "://" in conninfo:
            raise RehearsalError("use_key_value_conninfo_without_password")
    if not _dbname(scratch).startswith(SAFE_PREFIX):
        raise RehearsalError("scratch_database_name_must_start_with_safe_prefix")
    if _dbname(source) == _dbname(scratch):
        raise RehearsalError("source_and_scratch_must_differ")


def _run(argv: list[str], *, stdin=None, stdout=subprocess.PIPE) -> subprocess.Popen:
    return subprocess.Popen(argv, stdin=stdin, stdout=stdout, stderr=subprocess.DEVNULL)  # nosec B603


def _pipeline(first: list[str], second: list[str], out_file: Path | None, in_file: Path | None) -> list[int]:
    if in_file is not None:
        with in_file.open("rb") as src:
            p1 = _run(first, stdin=src)
            p2 = _run(second, stdin=p1.stdout, stdout=subprocess.DEVNULL)
    else:
        with out_file.open("wb") as dst:  # type: ignore[union-attr]
            p1 = _run(first)
            p2 = _run(second, stdin=p1.stdout, stdout=dst)
    if p1.stdout is not None:
        p1.stdout.close()
    return [p1.wait(), p2.wait()]


def fingerprints(conninfo: str) -> dict[str, tuple[int, str]]:
    base = ["psql", "--no-psqlrc", "--no-password", "-Atq", "--dbname", conninfo]
    listing = subprocess.run(  # nosec B603
        [*base, "-c", "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1"],
        capture_output=True, text=True, check=False,
    )
    if listing.returncode != 0:
        raise RehearsalError("table_listing_failed")
    result: dict[str, tuple[int, str]] = {}
    for table in filter(None, (t.strip() for t in listing.stdout.splitlines())):
        if not _IDENT.match(table):
            raise RehearsalError("unsupported_table_name")
        query = (
            f"SELECT count(*), coalesce(md5(string_agg(t::text, E'\\n' ORDER BY t::text)), '') "  # nosec B608 - validated identifier
            f'FROM public."{table}" t'
        )
        out = subprocess.run([*base, "-F", "|", "-c", query], capture_output=True, text=True, check=False)  # nosec B603
        count, _, digest = out.stdout.strip().partition("|")
        if out.returncode != 0 or not count.isdigit():
            raise RehearsalError("table_fingerprint_failed")
        result[table] = (int(count), digest)
    return result


def rehearse(source: str, scratch: str, recipients: Path, identity: Path, workdir: Path) -> dict[str, object]:
    try:
        return _rehearse(source, scratch, recipients, identity, workdir)
    except FileNotFoundError:
        raise RehearsalError("required_tool_missing") from None


def _rehearse(source: str, scratch: str, recipients: Path, identity: Path, workdir: Path) -> dict[str, object]:
    validate_conninfo(source, scratch)
    before = fingerprints(source)
    if not before:
        raise RehearsalError("source_has_no_public_tables")
    if fingerprints(scratch):
        raise RehearsalError("scratch_database_not_empty")
    encrypted = workdir / "rehearsal.dump.age"
    codes = _pipeline(
        ["pg_dump", "--format=custom", "--no-password", "--dbname", source],
        ["age", "--encrypt", "-R", str(recipients)], encrypted, None,
    )
    if codes != [0, 0] or encrypted.stat().st_size == 0:
        raise RehearsalError(f"dump_pipeline_failed:{codes}")
    digest = hashlib.sha256(encrypted.read_bytes()).hexdigest()
    codes = _pipeline(
        ["age", "--decrypt", "-i", str(identity)],
        ["pg_restore", "--no-owner", "--no-password", "--exit-on-error", "--dbname", scratch], None, encrypted,
    )
    if codes != [0, 0]:
        raise RehearsalError(f"restore_pipeline_failed:{codes}")
    after = fingerprints(scratch)
    if after != before:
        raise RehearsalError("restored_content_differs_from_source")
    return {
        "format": RECEIPT_FORMAT,
        "status": "REHEARSAL_ROUNDTRIP_MATCHED",
        "restore_verified": False,
        "note": "rehearsal of the toolchain only; no stored artifact was restored; UPLOADED is never RESTORE_VERIFIED",
        "encrypted_sha256": digest,
        "tables_compared": len(after),
        "rows_compared": sum(c for c, _ in after.values()),
        "plaintext_written_to_disk": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline restore rehearsal (not a verification).")
    parser.add_argument("--source", required=True, help="libpq key=value conninfo, no password")
    parser.add_argument("--scratch", required=True, help="empty restore_drill_* database conninfo")
    parser.add_argument("--recipients", required=True, type=Path)
    parser.add_argument("--identity", required=True, type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        receipt = rehearse(args.source, args.scratch, args.recipients, args.identity, args.workdir)
    except RehearsalError as exc:
        print(f"REFUSE: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
