"""Read-only, offline rollout-requirements check for migration 0063 (walk-forward reports).

``RESEARCH_ONLY``. Statically inspects the migration files and the persistence
writer source it is handed and states what a deployed database must provide for
``strategy_lab_walk_forward_reports`` to be usable. It never connects to a
database, never runs or imports a migration, and never edits one (migrations are
additive-only and are never edited after merge).

Each requirement is reported ``SATISFIED`` or ``VIOLATED`` against the repository
text, with a stable code. Whether a *deployed* database actually matches is not
decided here: the report lists the exact checks an operator must run
(``alembic current`` / catalog queries) as ``operator_checks``.
"""

from __future__ import annotations

import ast
import hashlib
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

MIGRATION_PREFIX: Final = "20261016_0063"
TABLE: Final = "strategy_lab_walk_forward_reports"
EXPECTED_COLUMNS: Final = (
    "report_hash", "study_id", "split_hash", "fold_count", "evaluation_class", "numeric_tier", "cost_mode",
    "evaluation_end_exclusive", "identity", "recorded_at",
)
EXPECTED_CHECKS: Final = (
    "report_hash ~ '^[0-9a-f]{64}$'", "split_hash ~ '^[0-9a-f]{64}$'", "fold_count>0",
    "evaluation_class='WALK_FORWARD_DEVELOPMENT'", "numeric_tier='SEARCH_NON_AUTHORITATIVE'",
    "cost_mode='GROSS_NON_PROMOTABLE'", "evaluation_end_exclusive <= TIMESTAMPTZ '2026-08-20 00:00:00+00'",
    "jsonb_typeof(identity)='object'",
)
WRITER_IDENTITY_KEYS: Final = ("split_hash", "folds", "evaluation_class", "numeric_tier", "cost_mode", "plan")


def _module_constants(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value.value, str):
                    out[target.id] = node.value.value
    return out


def _graph(migrations_dir: Path) -> tuple[dict[str, str | None], dict[str, Path]]:
    parents: dict[str, str | None] = {}
    files: dict[str, Path] = {}
    for path in sorted(migrations_dir.glob("*.py")):
        consts = _module_constants(path.read_text(encoding="utf-8"))
        if "revision" in consts:
            parents[consts["revision"]] = consts.get("down_revision")
            files[consts["revision"]] = path
    return parents, files


def _ancestors(parents: Mapping[str, str | None], start: str) -> list[str]:
    chain: list[str] = []
    seen: set[str] = set()
    cursor: str | None = start
    while cursor is not None and cursor not in seen and cursor in parents:
        seen.add(cursor)
        chain.append(cursor)
        cursor = parents[cursor]
    return chain


def _check(code: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"code": code, "status": "SATISFIED" if ok else "VIOLATED", "detail": detail}


def check_walk_forward_rollout_v1(*, migrations_dir: Path, store_source: str) -> dict[str, Any]:
    """Return the rollout requirements and whether the repository text meets them."""
    parents, files = _graph(migrations_dir)
    child_of = {p for p in parents.values() if p}
    heads = sorted(rev for rev in parents if rev not in child_of)
    revision = next((r for r in parents if r.startswith(MIGRATION_PREFIX)), None)
    checks: list[dict[str, Any]] = [
        _check("ALEMBIC_SINGLE_HEAD", len(heads) == 1, f"heads={heads}"),
        _check("MIGRATION_0063_PRESENT", revision is not None, f"revision={revision}"),
    ]
    sha = None
    prerequisites: list[str] = []
    if revision is not None:
        text = files[revision].read_text(encoding="utf-8")
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        compact = re.sub(r"\s+", "", text)
        lineage = _ancestors(parents, revision)
        prerequisites = lineage[1:]
        checks.append(_check("ALEMBIC_HEAD_DESCENDS_FROM_0063",
                             len(heads) == 1 and revision in _ancestors(parents, heads[0]),
                             f"head={heads[0] if heads else None}"))
        checks.append(_check("PARENT_REVISION_PRESENT", parents[revision] in parents, f"down_revision={parents[revision]}"))
        checks.append(_check("TABLE_CREATED", f"CREATETABLE{TABLE}(" in compact, TABLE))
        for column in EXPECTED_COLUMNS:
            checks.append(_check(f"COLUMN_{column.upper()}", re.search(rf"\b{column}\b", text) is not None, column))
        for clause in EXPECTED_CHECKS:
            checks.append(_check("CHECK_CONSTRAINT", re.sub(r"\s+", "", clause) in compact, clause))
        checks.append(_check("FK_STUDY_ID", "REFERENCESstrategy_lab_studies(study_id)" in compact,
                             "study row must exist before a report can be written"))
        checks.append(_check("STUDY_INDEX", f"ON{TABLE}(study_id)" in compact, "index on study_id"))
        checks.append(_check("IMMUTABLE_TRIGGER", f'immutable_trigger_sql("{TABLE}")' in text,
                             "requires prevent_immutable_mutation() function from the baseline migrations"))
        checks.append(_check("DOWNGRADE_DROPS_TABLE", f"DROPTABLEIFEXISTS{TABLE}" in compact,
                             "downgrade destroys all stored reports"))
        checks.append(_check("HOLDOUT_BOUNDARY_MATCHES_CODE",
                             UNTOUCHED_HOLDOUT_BOUNDARY_V1.strftime("%Y-%m-%d %H:%M:%S+00") in text,
                             UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat()))
        study_rev = next((r for r in prerequisites if r.startswith("20261006_0053")), None)
        checks.append(_check("PREREQUISITE_STUDY_LEDGER_0053_IN_LINEAGE", study_rev is not None, "strategy_lab_studies"))
    # The parser joins adjacent string literals, so multi-line SQL is matched as written.
    statements = [n.value for n in ast.walk(ast.parse(store_source))
                  if isinstance(n, ast.Constant) and isinstance(n.value, str) and "INSERT INTO" in n.value]
    sql = statements[0] if len(statements) == 1 else ""
    insert = re.search(r"INSERT INTO " + TABLE + r" \(([^)]*)\)", sql)
    writer_columns = tuple(c.strip() for c in insert.group(1).split(",")) if insert else ()
    checks.append(_check("WRITER_EXPLICIT_COLUMN_LIST_MATCHES_TABLE", writer_columns == EXPECTED_COLUMNS,
                         f"writer={list(writer_columns)}"))
    checks.append(_check("WRITER_IDEMPOTENT_BY_HASH", "ON CONFLICT (report_hash) DO NOTHING" in sql,
                         "re-recording the same report is a no-op"))
    checks.append(_check("WRITER_VERIFIES_HASH_BEFORE_INSERT", "report_hash_mismatch" in store_source, "fail closed"))
    checks.append(_check("WRITER_USES_PARAMETERS_NOT_CONCATENATION", "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)" in sql,
                         "bound parameters"))
    missing_keys = [k for k in WRITER_IDENTITY_KEYS if f'"{k}"' not in store_source and f"identity['{k}']" not in store_source]
    checks.append(_check("WRITER_IDENTITY_KEYS_READ", not missing_keys, f"missing={missing_keys}"))
    ok = all(c["status"] == "SATISFIED" for c in checks)
    return {
        "schema_version": "strategy-lab-walk-forward-rollout-v1",
        "status": "REPOSITORY_REQUIREMENTS_SATISFIED" if ok else "REPOSITORY_REQUIREMENTS_VIOLATED",
        "migration_revision": revision, "migration_file_sha256": sha,
        "expected_alembic_head": heads[0] if len(heads) == 1 else None,
        "required_prior_revisions": prerequisites,
        "table": TABLE, "columns": list(EXPECTED_COLUMNS),
        "checks": checks,
        "writer_requirements": [
            "a strategy_lab_studies row with the report's study_id must already exist (foreign key)",
            "identity must hash to report_hash (identity_hash_v1) and carry " + ", ".join(WRITER_IDENTITY_KEYS),
            "plan.evaluation_end_exclusive must not pass 2026-08-20T00:00Z (CHECK would reject the row)",
            "evaluation_class, numeric_tier, cost_mode are CHECK-pinned development/gross values",
            "rows are immutable: UPDATE and DELETE are rejected by trigger; the writer only inserts",
        ],
        "idempotency": "INSERT ... ON CONFLICT (report_hash) DO NOTHING; retries and replays are safe",
        "rollback_considerations": [
            "downgrade drops the table and with it every stored report; never downgrade a database holding evidence",
            "the immutable trigger blocks row-level cleanup, so rollback is whole-table only",
            "the migration is additive and never edited after merge; fix forward with a new revision",
            "backup (pg_dump) before upgrade; the upgrade itself only creates a new table, index and trigger",
        ],
        "operator_checks": [
            "alembic current  -> must show the expected head above or a descendant",
            "SELECT to_regclass('strategy_lab_walk_forward_reports') IS NOT NULL",
            "inspect pg_constraint for the CHECK and foreign-key constraints listed in checks",
            "inspect pg_trigger for strategy_lab_walk_forward_reports_immutable",
        ],
        "database_contacted": False,
    }


def default_paths(repo_root: Path) -> tuple[Path, str]:
    store = repo_root / "src" / "trade_platform" / "strategy_lab_walk_forward_v1.py"
    return repo_root / "migrations" / "versions", store.read_text(encoding="utf-8")


__all__ = ["EXPECTED_COLUMNS", "TABLE", "check_walk_forward_rollout_v1", "default_paths"]
