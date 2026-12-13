"""Pure helpers for the read-only cloudrun-audit workflow (no cloud calls, no secrets).

``markers``: reads job log text on stdin and prints only allowlisted marker names with
allowlisted ``key=value`` fields whose values are short and charset-restricted. Everything else
(free text, dicts, JSON bodies, tracebacks) is dropped, because the repository and its Actions
logs are public.

``cleanup``: reads gcloud JSON listings and prints CLEANUP_VERIFIED only when no residual
temporary resource or binding (deleted service accounts included) is present; otherwise
CLEANUP_NOT_VERIFIED and exit status 1. Resource and account names are printed without the project
id. Inherited (folder/organization) policy is outside what this check reads.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MARKERS = frozenset({
    "SUCCEEDED", "FAILED", "STORAGE", "STATE", "PLAN", "MEASURED", "EXPORT_MEASURED", "EXPORT_COMPLETE",
    "POST_ACQUISITION_VERIFIED", "POST_ACQUISITION_VERIFICATION_FAILED", "SKIP_VERIFIED",
    "STORAGE_BUDGET_EXCEEDED", "ACQUISITION_VERIFIED", "EXPORT_VERIFIED", "acquisition",
})
SAFE_KEYS = frozenset({
    "day", "status", "already_completed", "rejected", "failure_code", "elapsed_seconds",
    "database_bytes_before", "database_bytes_after", "growth_bytes", "database_bytes", "limit_bytes",
    "sealed", "content_hash", "dataset_content_hash", "last_event", "holdout_excluded", "manifest",
    "reconciled", "tier", "market_knowledge_at", "rows", "provider_calls", "source_onboarded",
    "dataset_already_sealed",
})
SAFE_VALUE = re.compile(r"[A-Za-z0-9_.:+\-]{1,80}")
FIELD = re.compile(r"\b([a-z_]+)=(\S+)")

ALLOWED_SERVICE_ACCOUNTS = frozenset({
    "trade-builder", "trade-terminal-run", "provider-probe", "trade-deployer", "trade-auditor",
})
ALLOWED_SECRETS = frozenset({"lite-reader-dsn", "operator-token", "view-token", "session-secret"})
ALLOWED_JOBS = frozenset({"provider-probe"})
FORBIDDEN_ACCOUNTS = frozenset({"trade-acquirer", "trade-exporter", "trade-job-runner"})
DEFAULT_COMPUTE = re.compile(r"\d+-compute")


def safe_marker_lines(text: str) -> list[str]:
    out: list[str] = []
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if not parts or parts[0] not in MARKERS:
            continue
        fields = [f"{k}={v}" for k, v in FIELD.findall(parts[1] if len(parts) > 1 else "")
                  if k in SAFE_KEYS and SAFE_VALUE.fullmatch(v)]
        out.append(" ".join([parts[0], *fields]))
    return out


def _account_name(member: str) -> tuple[str, bool]:
    deleted = member.startswith("deleted:")
    email = member.split("serviceAccount:", 1)[1].split("?", 1)[0]
    return email.split("@", 1)[0], deleted


def _service_account_bindings(policy: dict) -> list[tuple[str, str, bool]]:
    found = []
    for binding in policy.get("bindings", []):
        for member in binding.get("members", []):
            if "serviceAccount:" in member:
                name, deleted = _account_name(member)
                found.append((binding.get("role", "?").rsplit("/", 1)[-1], name, deleted))
    return found


def cleanup_report(service_accounts: list, secrets: list, jobs: list, policies: dict[str, dict]) -> tuple[bool, list[str]]:
    lines, bad = [], 0
    for item in service_accounts:
        name = item["email"].split("@", 1)[0]
        ok = name in ALLOWED_SERVICE_ACCOUNTS or DEFAULT_COMPUTE.fullmatch(name) is not None
        bad += not ok
        lines.append(f"service_account {'default-compute' if DEFAULT_COMPUTE.fullmatch(name) else name} {'ok' if ok else 'RESIDUAL_OR_UNEXPECTED'}")
    for item in secrets:
        name = item["name"].rsplit("/", 1)[-1]
        ok = name in ALLOWED_SECRETS
        bad += not ok
        lines.append(f"secret {name} {'ok' if ok else 'RESIDUAL_OR_UNEXPECTED'}")
    for item in jobs:
        name = item["metadata"]["name"]
        ok = name in ALLOWED_JOBS
        bad += not ok
        lines.append(f"job {name} {'ok' if ok else 'RESIDUAL_OR_UNEXPECTED'}")
    for scope, policy in sorted(policies.items()):
        for role, name, deleted in sorted(_service_account_bindings(policy)):
            ok = not deleted and name not in FORBIDDEN_ACCOUNTS and (
                name in ALLOWED_SERVICE_ACCOUNTS or DEFAULT_COMPUTE.fullmatch(name) is not None)
            bad += not ok
            label = "default-compute" if DEFAULT_COMPUTE.fullmatch(name) else name
            lines.append(f"binding {scope} {role} {label}{' DELETED_ACCOUNT' if deleted else ''} {'ok' if ok else 'RESIDUAL'}")
    lines.append("CLEANUP_VERIFIED" if bad == 0 else f"CLEANUP_NOT_VERIFIED residual_or_unexpected={bad}")
    return bad == 0, lines


def main(argv: list[str]) -> int:
    if argv[:1] == ["markers"]:
        lines = safe_marker_lines(sys.stdin.read())
        print("\n".join(lines) if lines else "NO_MARKER_LINES_FOR_THIS_EXECUTION")
        return 0
    if argv[:1] == ["cleanup"] and len(argv) == 7:
        load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
        ok, lines = cleanup_report(load(argv[1]), load(argv[2]), load(argv[3]),
                                   {"bucket-acquisition": load(argv[4]), "bucket-evidence": load(argv[5]), "project": load(argv[6])})
        print("\n".join(lines))
        return 0 if ok else 1
    print("usage: audit_tools.py markers | cleanup SA SECRETS JOBS ACQ_POLICY EVID_POLICY PROJECT_POLICY", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
