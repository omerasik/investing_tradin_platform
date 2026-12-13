"""Pure helpers for the read-only cloudrun-audit workflow (no cloud calls, no secrets).

``markers``: reads job log text on stdin and prints only allowlisted marker names with
allowlisted ``key=value`` fields whose values are short and charset-restricted. Everything else
(free text, dicts, JSON bodies, tracebacks) is dropped, because the repository and its Actions
logs are public.

``cleanup``: reads gcloud JSON listings and prints CLEANUP_VERIFIED_SCOPED only when none of the
exact known temporary identities (live or deleted form), the temporary secret or pilot jobs remain;
otherwise CLEANUP_NOT_VERIFIED and exit status 1. Unrelated entries (Google-managed service agents,
kept accounts) are only counted. The scope is the listed resources and policies: not Neon password
rotation and not inherited folder/organization policy. The project id is never printed.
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

TEMPORARY_ACCOUNTS = frozenset({"trade-acquirer", "trade-exporter", "trade-job-runner"})
TEMPORARY_SECRETS = frozenset({"owner-dsn"})
TEMPORARY_JOB = re.compile(r"(phase1b|p2a0)-[a-z0-9-]+")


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


def _service_account_members(policy: dict) -> list[tuple[str, str, bool]]:
    """(role, exact email, deleted) for every service-account member of a policy."""
    found = []
    for binding in policy.get("bindings", []):
        for member in binding.get("members", []):
            if "serviceAccount:" in member:
                email = member.split("serviceAccount:", 1)[1].split("?", 1)[0]
                found.append((binding.get("role", "?").rsplit("/", 1)[-1], email, member.startswith("deleted:")))
    return found


def cleanup_report(project_id: str, service_accounts: list, secrets: list, jobs: list,
                   policies: dict[str, dict]) -> tuple[bool, list[str]]:
    """Residue = exactly the known temporary identities (in live or deleted form), the temporary
    secret and pilot jobs. Anything else (Google-managed service agents, the default compute
    account, kept accounts) is counted as unrelated and never reported as residue or deletable."""
    temporary_emails = {f"{name}@{project_id}.iam.gserviceaccount.com" for name in TEMPORARY_ACCOUNTS}
    residue: list[str] = []
    other = 0
    for item in service_accounts:
        if item["email"] in temporary_emails:
            residue.append(f"service_account {item['email'].split('@', 1)[0]}")
        else:
            other += 1
    for item in secrets:
        name = item["name"].rsplit("/", 1)[-1]
        if name in TEMPORARY_SECRETS:
            residue.append(f"secret {name}")
        else:
            other += 1
    for item in jobs:
        name = item["metadata"]["name"]
        if TEMPORARY_JOB.fullmatch(name):
            residue.append(f"job {name}")
        else:
            other += 1
    for scope, policy in sorted(policies.items()):
        for role, email, deleted in sorted(_service_account_members(policy)):
            if email in temporary_emails:
                residue.append(f"binding {scope} {role} {email.split('@', 1)[0]}{' (deleted form)' if deleted else ''}")
            else:
                other += 1
    lines = [("scope: listed service accounts, secrets, region jobs and the three IAM policies only; "
              "not Neon password rotation, not inherited folder/organization policy")]
    lines += [f"RESIDUE {item}" for item in residue]
    lines.append(f"unrelated_entries_not_pilot_residue={other} (never delete these on this check's account)")
    lines.append("CLEANUP_VERIFIED_SCOPED" if not residue else f"CLEANUP_NOT_VERIFIED residue={len(residue)}")
    return not residue, lines


def main(argv: list[str]) -> int:
    if argv[:1] == ["markers"]:
        lines = safe_marker_lines(sys.stdin.read())
        print("\n".join(lines) if lines else "NO_MARKER_LINES_FOR_THIS_EXECUTION")
        return 0
    if argv[:1] == ["cleanup"] and len(argv) == 8:
        load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
        ok, lines = cleanup_report(argv[7], load(argv[1]), load(argv[2]), load(argv[3]),
                                   {"bucket-acquisition": load(argv[4]), "bucket-evidence": load(argv[5]), "project": load(argv[6])})
        print("\n".join(lines))
        return 0 if ok else 1
    print("usage: audit_tools.py markers | cleanup SA SECRETS JOBS ACQ_POLICY EVID_POLICY PROJECT_POLICY PROJECT_ID", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
