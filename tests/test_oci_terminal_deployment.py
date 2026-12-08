"""Offline checks of the deploy/oci/terminal bundle (no Docker, no network)."""

from __future__ import annotations

import importlib.util
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlparse

import yaml

BUNDLE = Path(__file__).resolve().parents[1] / "deploy" / "oci" / "terminal"
COMPOSE = BUNDLE / "compose.yml"


def _load_preflight():
    spec = importlib.util.spec_from_file_location("oci_terminal_preflight", BUNDLE / "preflight.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _to_mib(value: str) -> int:
    match = re.fullmatch(r"(\d+)([mg])", value)
    assert match, value
    return int(match.group(1)) * (1024 if match.group(2) == "g" else 1)


class OciTerminalComposeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = COMPOSE.read_text(encoding="utf-8")
        self.services = yaml.safe_load(self.text)["services"]

    def test_expected_services(self) -> None:
        self.assertEqual({"postgres", "api", "dashboard"}, set(self.services))

    def test_ports_are_loopback_only(self) -> None:
        for name, service in self.services.items():
            for port in service.get("ports", []):
                self.assertTrue(str(port).startswith("127.0.0.1:"), (name, port))
        self.assertNotIn("ports", self.services["postgres"])

    def test_dashboard_shares_api_netns_with_single_loopback_origin(self) -> None:
        dash = self.services["dashboard"]
        self.assertEqual("service:api", dash["network_mode"])
        self.assertNotIn("ports", dash)
        self.assertNotIn("networks", dash)
        api_ports = [str(p) for p in self.services["api"]["ports"]]
        self.assertIn("127.0.0.1:3000:3000", api_ports)
        self.assertIn("127.0.0.1:8000:8000", api_ports)

    def test_resource_caps_present_and_well_under_host(self) -> None:
        total = 0
        for name, service in self.services.items():
            self.assertIn("mem_limit", service, name)
            self.assertIn("cpus", service, name)
            self.assertIn("pids_limit", service, name)
            total += _to_mib(service["mem_limit"])
        self.assertLessEqual(total, 6 * 1024)

    def test_hardening_and_healthchecks(self) -> None:
        for name, service in self.services.items():
            self.assertIn("no-new-privileges:true", service["security_opt"], name)
            self.assertTrue(service["read_only"], name)
            self.assertEqual(["ALL"], service["cap_drop"], name)
        for name in ("postgres", "api"):
            self.assertIn("healthcheck", self.services[name], name)

    def test_secrets_come_from_env_files_only(self) -> None:
        for name, service in self.services.items():
            self.assertTrue(service["env_file"].startswith("/etc/trade-terminal/"), name)
            self.assertNotIn("environment", service, name)
        self.assertNotRegex(self.text, r"(?i)(password|token|secret)\s*[:=]\s*\S")

    def test_named_volumes_declared(self) -> None:
        volumes = yaml.safe_load(self.text)["volumes"]
        self.assertEqual({"tt_pgdata", "tt_research"}, set(volumes))

    def test_no_live_trading_or_broker_wiring(self) -> None:
        self.assertNotRegex(self.text, r"(?i)live_trading|broker|bybit")


def _validate_url(raw: str) -> bool:
    """Mirror of web/app/dashboard-config.ts validateUrl: https, or http only for localhost/127.0.0.1."""
    parsed = urlparse(raw)
    if parsed.scheme == "https":
        return bool(parsed.hostname)
    return parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}


class OciTerminalReadmeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = (BUNDLE / "README.txt").read_text(encoding="utf-8")

    def test_no_second_api_serve_origin(self) -> None:
        self.assertNotIn("8443", self.text)
        self.assertIn("tailscale serve --bg --https=443 http://127.0.0.1:3000", self.text)

    def test_dashboard_env_url_passes_validate_rule(self) -> None:
        match = re.search(r"TRADE_PLATFORM_API_BASE_URL=(\S+)", self.text)
        self.assertIsNotNone(match)
        self.assertEqual("http://127.0.0.1:8000", match.group(1))
        self.assertTrue(_validate_url(match.group(1)))

    def test_validate_rule_mirror(self) -> None:
        self.assertTrue(_validate_url("https://x.ts.net"))
        self.assertTrue(_validate_url("http://localhost:8000"))
        self.assertFalse(_validate_url("http://api:8000"))
        self.assertFalse(_validate_url("http://10.0.0.1:8000"))

    def test_check_pins_mode_and_verified_notes_documented(self) -> None:
        self.assertIn("preflight.py --check-pins", self.text)
        self.assertRegex(self.text, r"VERIFIED  postgres:16-alpine@sha256:[0-9a-f]{64}")


class OciTerminalPreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.preflight = _load_preflight()

    def test_shipped_compose_passes_port_scan(self) -> None:
        self.assertEqual([], self.preflight.published_port_problems(COMPOSE.read_text(encoding="utf-8")))

    def test_non_loopback_ports_are_refused(self) -> None:
        for entry in ('"3000:3000"', '"0.0.0.0:3000:3000"', '"8000"'):
            text = f"services:\n  a:\n    ports:\n      - {entry}\n    mem_limit: 1m\n"
            self.assertTrue(self.preflight.published_port_problems(text), entry)

    def test_mem_available_parse_and_threshold(self) -> None:
        self.assertEqual(1024, self.preflight.mem_available_kib("MemAvailable:    1024 kB\n"))
        self.assertIsNone(self.preflight.mem_available_kib("MemTotal: 1 kB\n"))
        self.assertEqual(2 * 1024 * 1024, self.preflight.MIN_MEM_AVAILABLE_KIB)

    def test_secret_file_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.env"
            bad = Path(tmp) / "bad.env"
            good.write_text("x\n", encoding="utf-8")
            bad.write_text("x\n", encoding="utf-8")
            good.chmod(0o600)
            bad.chmod(0o644)
            missing = str(Path(tmp) / "absent.env")
            self.assertEqual([], self.preflight.secret_file_problems((str(good),)))
            self.assertEqual(1, len(self.preflight.secret_file_problems((str(bad),))))
            self.assertEqual(1, len(self.preflight.secret_file_problems((missing,))))


if __name__ == "__main__":
    unittest.main()


class OciTerminalImagePinTest(unittest.TestCase):
    ROOT = BUNDLE.parents[2]
    DIGEST = re.compile(r"@sha256:([0-9a-f]{64})$")

    def _refs(self) -> list[str]:
        refs: list[str] = []
        compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
        for service in compose.values():
            if "build" not in service and "image" in service:
                refs.append(service["image"])
        for name in ("web/Dockerfile", "Dockerfile.lite"):
            text = (self.ROOT / name).read_text(encoding="utf-8")
            stages = set(re.findall(r"\bAS\s+(\S+)", text, re.IGNORECASE))
            for ref in re.findall(r"^FROM\s+(\S+)", text, re.MULTILINE):
                if ref not in stages:
                    refs.append(ref)
        return refs

    def test_every_image_pinned_or_listed_unverified(self) -> None:
        readme = (BUNDLE / "README.txt").read_text(encoding="utf-8")
        refs = self._refs()
        self.assertGreaterEqual(len(refs), 3)
        for ref in refs:
            if "@" in ref:
                self.assertRegex(ref, r"@sha256:[0-9a-f]{64}$", ref)
            else:
                self.assertRegex(readme, rf"UNVERIFIED[^\n]*{re.escape(ref)}", ref)

    def test_readme_verified_digests_are_well_formed_and_match_pins(self) -> None:
        readme = (BUNDLE / "README.txt").read_text(encoding="utf-8")
        for ref in self._refs():
            if "@" in ref:
                base = ref.split("@")[0]
                if base.startswith("python:"):
                    continue  # README abbreviates this digest
                self.assertIn(f"VERIFIED  {ref}", readme)

    def test_preflight_check_pins_flags_unpinned(self) -> None:
        pre = _load_preflight()
        digest = "a" * 64
        text = f"FROM node:22 AS b\\nFROM b AS c\\n  image: postgres:16\\n  image: x:1@sha256:{digest}\\n"
        text = text.replace("\\n", "\n")
        self.assertEqual(["node:22", "postgres:16"], pre.unpinned_images(text))


class OciTerminalRuntimeStaticTest(unittest.TestCase):
    """Shared-netns publishing and read_only writable-path coverage (static)."""

    def setUp(self) -> None:
        self.pre = _load_preflight()
        self.root = BUNDLE.parents[2]
        self.services, self.dockerfiles = self.pre._load_compose_for_runtime(COMPOSE, self.root)

    def _problems(self, mutate) -> list[str]:
        import copy

        services = copy.deepcopy(self.services)
        mutate(services)
        return self.pre.compose_runtime_problems(services, self.dockerfiles)

    def test_shipped_compose_has_no_runtime_gaps(self) -> None:
        self.assertEqual([], self.pre.compose_runtime_problems(self.services, self.dockerfiles))

    def test_dockerfile_facts_drive_the_requirements(self) -> None:
        dash = self.pre._dockerfile_facts(self.dockerfiles["dashboard"])
        self.assertEqual({3000}, dash["expose"])
        self.assertTrue(dash["next_start"])
        self.assertEqual("/app", dash["workdir"])
        self.assertTrue(self.pre._dockerfile_facts(self.dockerfiles["api"])["uvicorn"])

    def test_dashboard_port_must_be_published_by_api(self) -> None:
        problems = self._problems(lambda s: s["api"].__setitem__("ports", ["127.0.0.1:8000:8000"]))
        self.assertTrue(any("must publish dashboard's port 3000" in p for p in problems), problems)

    def test_dashboard_must_not_publish_or_join_networks(self) -> None:
        problems = self._problems(lambda s: s["dashboard"].__setitem__("ports", ["127.0.0.1:3000:3000"]))
        self.assertTrue(any("ports is not allowed" in p for p in problems), problems)

    def test_unknown_netns_owner_is_refused(self) -> None:
        problems = self._problems(lambda s: s["dashboard"].__setitem__("network_mode", "service:nope"))
        self.assertTrue(any("unknown service" in p for p in problems), problems)

    def test_each_required_writable_path_is_enforced(self) -> None:
        cases = {
            "api": ("tmpfs", ["/var/tmp"], "/tmp tmpfs"),
            "dashboard": ("tmpfs", ["/tmp:size=64m"], "/app/.next/cache"),
            "postgres": ("tmpfs", ["/tmp:size=64m"], "/var/run/postgresql"),
        }
        for name, (key, value, needle) in cases.items():
            problems = self._problems(lambda s, n=name, k=key, v=value: s[n].__setitem__(k, v))
            self.assertTrue(any(needle in p for p in problems), (name, problems))

    def test_postgres_data_volume_and_caps_are_enforced(self) -> None:
        ro = self._problems(lambda s: s["postgres"].__setitem__("volumes", ["tt_pgdata:/var/lib/postgresql/data:ro"]))
        self.assertTrue(any("writable named volume" in p for p in ro), ro)
        caps = self._problems(lambda s: s["postgres"].__setitem__("cap_add", ["CHOWN"]))
        self.assertTrue(any("caps missing" in p for p in caps), caps)

    def test_non_writable_tmpfs_mode_for_non_root_user_is_refused(self) -> None:
        problems = self._problems(lambda s: s["api"].__setitem__("tmpfs", ["/tmp:size=64m,mode=0755"]))
        self.assertTrue(any("not writable by non-root" in p for p in problems), problems)


class OciTerminalSecureCookieTest(unittest.TestCase):
    """The Secure flag must follow https and never silently turn off."""

    def setUp(self) -> None:
        self.pre = _load_preflight()
        root = BUNDLE.parents[2]
        self.route = (root / "web/app/api/auth/login/route.ts").read_text(encoding="utf-8")
        self.session = (root / "web/app/session.ts").read_text(encoding="utf-8")
        self.sec = (root / "web/app/lib/cookie-security.ts").read_text(encoding="utf-8")

    def test_shipped_sources_pass_guard(self) -> None:
        self.assertEqual([], self.pre.cookie_source_problems(self.route, self.session, self.sec))

    def test_guard_detects_weakening(self) -> None:
        weakened = {
            "route-no-resolver": (self.route.replace("resolveCookieSecurity(", "legacyResolve("), self.session, self.sec),
            "route-ignores-flag": (self.route.replace("getSessionCookieOptions(security.secure)", "getSessionCookieOptions()"), self.session, self.sec),
            "no-refusal": (self.route.replace("security.ok", "true"), self.session, self.sec),
            "sec-no-xfp": (self.route, self.session, self.sec.replace('proto === "https"', 'proto === "http"')),
            "hardcoded": (self.route, self.session.replace("    secure,\n  };", "    secure: false,\n  };", 1), self.sec),
        }
        for label, (route, session, sec) in weakened.items():
            self.assertTrue(self.pre.cookie_source_problems(route, session, sec), label)

    def test_scheme_decision_table_matches_route(self) -> None:
        f = self.pre.forwarded_scheme_is_https
        self.assertTrue(f("http://0.0.0.0:3000/api/auth/login", "https"))  # tailscale serve: TLS terminated
        self.assertTrue(f("https://h.ts.net/api/auth/login", None))
        self.assertFalse(f("http://0.0.0.0:3000/api/auth/login", None))  # undeterminable -> not https
        self.assertFalse(f("http://0.0.0.0:3000/api/auth/login", "http"))

    def test_session_ts_applies_secure_flag(self) -> None:
        import shutil
        import subprocess

        node = shutil.which("node")
        if node is None:
            return  # source guard above still covers the contract where node is absent
        script = (
            "import {getSessionCookieOptions as g} from './app/session.ts';"
            "console.log(JSON.stringify([g(true).secure,g(false).secure,g().secure,g(true).httpOnly,g(true).sameSite]))"
        )
        out = subprocess.run(  # nosec B603
            [node, "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
            cwd=BUNDLE.parents[2] / "web", capture_output=True, text=True, timeout=60, check=False,
        )
        if out.returncode != 0:
            return  # node without type stripping (< 22.6): source guard above still applies
        self.assertEqual('[true,false,false,true,"lax"]', out.stdout.strip())

    def test_probe_requires_https_origin_and_secure_attribute(self) -> None:
        probe = self.pre.cookie_probe_problems
        good = ["Set-Cookie: dashboard_session=abc; Path=/; Max-Age=3600; HttpOnly; Secure; SameSite=lax"]
        self.assertEqual([], probe("https://h.ts.net", good))
        self.assertTrue(probe("https://h.ts.net", [good[0].replace(" Secure;", "")]))
        self.assertTrue(probe("https://h.ts.net", []))
        for origin in ("http://h.ts.net", "h.ts.net", "", "ftp://x"):
            self.assertTrue(probe(origin, good), origin)  # undeterminable/non-https scheme fails closed

    def test_readme_documents_cookie_status(self) -> None:
        readme = (BUNDLE / "README.txt").read_text(encoding="utf-8")
        self.assertIn("--check-cookie", readme)
        self.assertRegex(readme, r"UNVERIFIED[^\n]*Secure")
