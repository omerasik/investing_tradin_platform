"""Static contract for the keyless Cloud Run operations workflows (issue #341).

Pins the invariants that keep agent-triggered automation bounded: manual dispatch only, main
only, no pull_request_target, no stored credentials, allowlisted fixed jobs, no argument or
override pass-through, a read-only audit identity, and a protected environment per privilege.
"""

import re
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
NAMES = ("deploy-cloudrun", "cloudrun-audit", "cloudrun-job-run")
JOBS = {"p2a0-plan", "p2a0-acquire", "p2a0-verify", "p2a0-export", "p2a0-export-verify"}


def load(name: str) -> tuple[str, dict]:
    raw = (WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8")
    return raw, yaml.safe_load(raw)


def run_text(doc: dict) -> str:
    return "\n".join(s.get("run", "") for j in doc["jobs"].values() for s in j["steps"])


class CloudRunWorkflowContractTests(unittest.TestCase):
    def test_every_workflow_is_manual_main_only_and_keyless(self) -> None:
        for name in NAMES:
            raw, doc = load(name)
            trigger = doc.get("on", doc.get(True))
            self.assertEqual(set(trigger), {"workflow_dispatch"}, name)
            self.assertNotIn("pull_request_target", raw, name)
            self.assertIn('test "$GITHUB_REF" = "refs/heads/main"', raw, name)
            self.assertEqual(doc["permissions"], {"contents": "read", "id-token": "write"}, name)
            self.assertNotRegex(raw, r"credentials_json|GOOGLE_APPLICATION_CREDENTIALS|private_key", name)
            self.assertIn("workload_identity_provider", raw, name)
            self.assertIsNotNone(next(iter(doc["jobs"].values()))["environment"], name)

    def test_privileges_use_separate_identities_and_environments(self) -> None:
        accounts, envs = {}, {}
        for name in NAMES:
            raw, doc = load(name)
            accounts[name] = re.search(r"service_account: \$\{\{ vars\.(\w+) \}\}", raw).group(1)
            envs[name] = next(iter(doc["jobs"].values()))["environment"]
        self.assertEqual(len(set(accounts.values())), 3)
        self.assertEqual(len(set(envs.values())), 3)

    def test_job_run_is_fixed_argument_and_allowlisted(self) -> None:
        raw, doc = load("cloudrun-job-run")
        inputs = doc.get("on", doc.get(True))["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs["job"]["options"]), JOBS)
        self.assertEqual(set(inputs), {"job", "source_sha"})
        code = run_text(doc)
        for forbidden in ("--args", "--update-", "--set-", "--image", "--command", "overrides", "secrets"):
            self.assertNotIn(forbidden, code)
        self.assertIn('"$GITHUB_SHA" = "$SOURCE_SHA"', raw)
        self.assertIn("--async", raw)

    def test_audit_is_read_only(self) -> None:
        _, doc = load("cloudrun-audit")
        raw = run_text(doc)
        for forbidden in ("jobs execute", "run deploy", "services update", "jobs update", "docker ",
                          "secrets versions", "add-iam-policy-binding", "delete", "secrets: "):
            self.assertNotIn(forbidden, raw)
        self.assertNotIn("secrets.", raw)

    def test_untrusted_inputs_never_expand_inside_shell(self) -> None:
        for name in NAMES:
            _, doc = load(name)
            code = run_text(doc)
            self.assertNotIn("${{", code, name)
            self.assertNotIn("github.event", code, name)


if __name__ == "__main__":
    unittest.main()
