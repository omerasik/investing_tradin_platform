"""Static contract for the keyless Cloud Run workflows and the audit helpers (issue #341).

Pins the invariants that keep agent-triggered automation bounded: manual dispatch only, main
only, no pull_request_target, no stored credentials, a read-only audit identity, tracked-only
Docker context, the accepted real dataset required by the deploy smoke, and a structurally
complete YAML (a block scalar cut short by unindented text parses without error, so the step
keys and run bodies are asserted explicitly). Run actionlint on these files as well.
"""

import importlib.util
import json
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
NAMES = ("deploy-cloudrun", "cloudrun-audit")
STEP_KEYS = {"name", "uses", "with", "run", "env"}
_spec = importlib.util.spec_from_file_location("audit_tools", ROOT / "deploy" / "cloudrun" / "audit_tools.py")
audit_tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit_tools)


def load(name: str) -> tuple[str, dict]:
    raw = (WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8")
    return raw, yaml.safe_load(raw)


def run_text(doc: dict) -> str:
    return "\n".join(s.get("run", "") for j in doc["jobs"].values() for s in j["steps"])


class CloudRunWorkflowContractTests(unittest.TestCase):
    def test_job_runner_workflow_stays_deferred(self) -> None:
        self.assertFalse((WORKFLOWS / "cloudrun-job-run.yml").exists())

    def test_every_workflow_is_manual_main_only_and_keyless(self) -> None:
        for name in NAMES:
            raw, doc = load(name)
            self.assertEqual(set(doc.get("on", doc.get(True))), {"workflow_dispatch"}, name)
            self.assertNotIn("pull_request_target", raw, name)
            self.assertIn('test "$GITHUB_REF" = "refs/heads/main"', raw, name)
            self.assertEqual(doc["permissions"], {"contents": "read", "id-token": "write"}, name)
            self.assertNotRegex(raw, r"credentials_json|GOOGLE_APPLICATION_CREDENTIALS|private_key", name)
            self.assertIn("workload_identity_provider", raw, name)
            steps = next(iter(doc["jobs"].values()))["steps"]
            self.assertTrue(next(iter(doc["jobs"].values()))["environment"], name)
            uses = [s.get("uses", "") for s in steps]
            checkout = next(i for i, u in enumerate(uses) if u.startswith("actions/checkout@"))
            auth = next(i for i, u in enumerate(uses) if u.startswith("google-github-actions/auth@"))
            self.assertLess(checkout, auth, name)
            self.assertEqual(steps[checkout]["with"], {"persist-credentials": False}, name)

    def test_yaml_is_structurally_complete(self) -> None:
        for name in NAMES:
            _, doc = load(name)
            for job in doc["jobs"].values():
                self.assertEqual(set(job), {"runs-on", "timeout-minutes", "environment", "steps"}, name)
                for step in job["steps"]:
                    self.assertLessEqual(set(step), STEP_KEYS, name)
        _, audit = load("cloudrun-audit")
        read = next(s for s in audit["jobs"]["audit"]["steps"] if s.get("name") == "Read")["run"]
        self.assertTrue(read.rstrip().endswith('cat "$W/out.txt" >> "$GITHUB_STEP_SUMMARY"'))
        for needle in ("status)", "cleanup)", "job-logs)", "esac"):
            self.assertIn(needle, read)

    def test_separate_identities_and_environments(self) -> None:
        accounts, envs = set(), set()
        for name in NAMES:
            raw, doc = load(name)
            accounts.add(re.search(r"service_account: \$\{\{ vars\.(\w+) \}\}", raw).group(1))
            envs.add(next(iter(doc["jobs"].values()))["environment"])
        self.assertEqual((len(accounts), len(envs)), (2, 2))

    def test_audit_is_read_only_and_never_swallows_errors(self) -> None:
        _, doc = load("cloudrun-audit")
        code = run_text(doc)
        for forbidden in ("jobs execute", "run deploy", "services update", "jobs update", "docker ", "secrets versions",
                          "add-iam-policy-binding", "delete", "|| echo", "|| true"):
            self.assertNotIn(forbidden, code)
        self.assertIn("set -euo pipefail", code)
        self.assertIn("execution_name", code)

    def test_untrusted_inputs_never_expand_inside_shell(self) -> None:
        for name in NAMES:
            _, doc = load(name)
            code = run_text(doc)
            self.assertNotIn("${{", code, name)
            self.assertNotIn("github.event", code, name)

    def test_deploy_uses_tracked_only_context_and_requires_real_dataset(self) -> None:
        raw, doc = load("deploy-cloudrun")
        code = run_text(doc)
        self.assertIn("git archive --format=tar HEAD | DOCKER_BUILDKIT=1 docker build -f Dockerfile.cloudrun", code)
        self.assertNotRegex(code, r"docker build[^\n]* \.\s*$")
        self.assertIn("SMOKE_EXPECT_REAL_DATASET: bybit-v5-linear-btcusdt-phase1b-20260801", raw)


class AuditToolsTests(unittest.TestCase):
    def test_markers_emit_only_allowlisted_fields(self) -> None:
        text = "\n".join([
            "Traceback (most recent call last): password=hunter2",
            "MEASURED day=2026-08-02 elapsed_seconds=184.8 growth_bytes=7012352 secret_dsn=postgres://u:p@h/db",
            "ACQUISITION_VERIFIED sealed=true content_hash=" + "a" * 64 + " members={'OHLCV': 1440} manifest=VERIFIED",
            "EXPORT_COMPLETE " + json.dumps({"path": "/private/x"}),
            "acquisition day=2026-08-02 status=SUCCEEDED raw={'a': 1} rejected=0",
        ])
        out = audit_tools.safe_marker_lines(text)
        self.assertEqual(out[0], "MEASURED day=2026-08-02 elapsed_seconds=184.8 growth_bytes=7012352")
        self.assertNotIn("{", " ".join(out))
        self.assertNotIn("postgres", " ".join(out))
        self.assertEqual(out[2], "EXPORT_COMPLETE")
        self.assertEqual(len(out), 4)

    def test_cleanup_flags_residual_and_deleted_accounts(self) -> None:
        sa = [{"email": "trade-builder@p.iam.gserviceaccount.com"}, {"email": "123-compute@developer.gserviceaccount.com"}]
        secrets = [{"name": "projects/1/secrets/view-token"}]
        clean = {"bindings": [{"role": "roles/storage.objectViewer",
                               "members": ["serviceAccount:trade-terminal-run@p.iam.gserviceaccount.com"]}]}
        ok, lines = audit_tools.cleanup_report(sa, secrets, [], {"project": clean})
        self.assertTrue(ok, lines)
        dirty = {"bindings": [{"role": "roles/storage.objectCreator",
                               "members": ["deleted:serviceAccount:trade-acquirer@p.iam.gserviceaccount.com?uid=1"]}]}
        ok, lines = audit_tools.cleanup_report(sa, [*secrets, {"name": "projects/1/secrets/owner-dsn"}],
                                               [{"metadata": {"name": "phase1b-acquire"}}], {"bucket": dirty})
        self.assertFalse(ok)
        self.assertEqual(lines[-1], "CLEANUP_NOT_VERIFIED residual_or_unexpected=3")
        self.assertTrue(any("DELETED_ACCOUNT" in line for line in lines))
        self.assertNotIn("@p.iam", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
