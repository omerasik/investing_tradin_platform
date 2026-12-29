"""The campaign routes: the same identity as the command line, run, pause, resume, cancel, take over, read after a restart."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import signal
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.test_campaign_runner_v1 import declaration
from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

HAS_ANALYTICS = all(importlib.util.find_spec(name) for name in ("numpy", "numba"))
TOKEN = "campaign-test-token"  # pragma: allowlist secret


def large() -> dict[str, Any]:
    """Enough parts to be caught in the middle: every setting of two signals."""
    found = declaration(sample_per_strategy=None, strategies=[{"library": {"signals": ["trend", "reversion"]}}])
    found["budget"].update(max_settings=1_000_000, max_evaluations=2_000_000, workers=1)
    return found


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class CampaignApiTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "campaigns"
        self.client = self.application()

    def application(self, root: Path | None = None) -> TestClient:
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN), campaign_root=root or self.folder,
                        rate_limiter=InMemoryRateLimiter(max_requests=1_000_000))
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    def get(self, path: str, **params: Any) -> Any:
        answer = self.client.get(f"/research-campaigns{path}", params=params)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def post(self, path: str, body: Any = None, status: int = 200) -> Any:
        answer = self.client.post(f"/research-campaigns{path}", json=body)
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()

    def wait(self, key: str, wanted: Any, seconds: float = 180) -> dict[str, Any]:
        until = time.monotonic() + seconds
        while True:
            found: dict[str, Any] = self.get(f"/{key}")
            if wanted(found):
                return found
            self.assertIsNone(found["problem"], (self.folder / "campaigns.log").read_text())
            self.assertNotEqual(found["state"], "FAILED", found["reason"])
            self.assertLess(time.monotonic(), until, found)
            time.sleep(0.05)

    def test_reading_needs_a_login_and_a_folder(self) -> None:
        self.assertIn(self.client.get("/research-campaigns", headers={"Authorization": "Bearer wrong"}).status_code, (401, 403))
        off = TestClient(build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN)),
                         headers={"Authorization": f"Bearer {TOKEN}"})
        answer = off.get("/research-campaigns")
        self.assertEqual((answer.status_code, answer.json()["detail"]["code"]), (503, "campaigns_not_connected"))

    def test_the_offered_datasets_and_parts_make_a_campaign(self) -> None:
        offered = self.get("/options")
        self.assertEqual(offered["data"], "SYNTHETIC")
        whole = declaration(strategies=[{"library": {key: [item["key"] for item in offered[key]] for key in ("signals", "conditions", "exits")}
                                         | {"directions": offered["directions"]}}], sample_per_strategy=None)
        whole["budget"].update(max_settings=10_000_000, max_evaluations=100_000_000)
        for data in offered["datasets"]:
            market = offered["markets"][0]
            whole["datasets"] = [{"market": market["market"], "timeframe": data["timeframe"],
                                  "source": {"kind": "synthetic", "seed": market["seed"], "bars": data["bars"], "persistence": "0"},
                                  "window": {"start": data["start"], "stop": data["stop"]}}]
            found = self.post("/preview", whole)
            self.assertGreater(found["counts"]["settings"], 100_000)
            self.assertEqual(found["counts"]["evaluations"], found["counts"]["settings"])

    def test_refuses_real_data_reserved_periods_and_broken_requests(self) -> None:
        real = declaration()
        real["datasets"][0]["source"] = {"kind": "binance-vision"}
        late = declaration()
        late["datasets"][0]["window"]["stop"] = "2027-01-01T00:00:00+00:00"
        for body, code in ((real, "source_not_supported_in_this_version"), (late, "window_reaches_into_the_untouched_holdout"),
                           ({"schema": "nothing"}, "declaration_incomplete")):
            for path in ("/preview", ""):
                self.assertEqual(self.post(path, body, status=422)["detail"]["code"], code)
        self.assertEqual(self.get("")["campaigns"], [])
        self.assertEqual(self.client.get(f"/research-campaigns/{'0' * 64}").status_code, 404)

    def test_run_read_check_export_and_read_again_after_a_restart(self) -> None:
        from scripts.research_campaign import main

        body = declaration()
        preview = self.post("/preview", body)
        self.assertIsNone(preview["estimate"])  # nothing was measured here yet
        self.assertIsNone(preview["state"])
        key = self.post("", body)["campaign_hash"]
        self.assertEqual(key, preview["campaign_hash"])
        done = self.wait(key, lambda found: found["state"] == "COMPLETED")
        self.assertEqual((done["completed"], done["remaining"]), (preview["counts"]["evaluations"], 0))
        self.assertGreater(done["evaluations_per_second"], 0)
        self.assertEqual(done["report"]["exact_checks"]["checked"], done["report"]["exact_checks"]["agree"])

        # The command line gives the declaration the same identity and finds the same results in the same store.
        written = self.folder.parent / "declaration.json"
        written.write_bytes(self.client.get(f"/research-campaigns/{key}/export", params={"what": "declaration"}).content)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--store", str(self.folder / "campaigns.sqlite"), "submit", str(written)]), 0)
        self.assertEqual((json.loads(out.getvalue())["campaign_hash"], json.loads(out.getvalue())["state"]), (key, "COMPLETED"))

        page = self.get(f"/{key}/results", limit=5)
        self.assertEqual((len(page["rows"]), page["matched"], page["sort"]), (5, done["evaluations"], "return_over_drawdown"))
        self.assertEqual(self.client.get(f"/research-campaigns/{key}/results", params={"limit": 101}).status_code, 422)
        rejected = self.get(f"/{key}/results", outcome="REJECTED", market="SYN-B", limit=1)
        self.assertLessEqual(rejected["matched"], done["counts"]["settings"])
        self.assertTrue(self.get(f"/{key}/compare", by="market")["groups"])

        row = page["rows"][0]
        place = {name: row[name] for name in ("market", "timeframe", "strategy_hash", "index")}
        checked = self.post(f"/{key}/verify", place)
        self.assertTrue(checked["exact"]["agrees"])
        self.assertEqual(checked["setting"]["setting_id"], row["setting_id"])
        self.assertLessEqual(len(checked["curve"]), 400)
        self.assertEqual(checked["trade_count"], row["trades"])
        self.assertAlmostEqual(max(point["drawdown"] for point in checked["curve"]), row["max_drawdown"], places=6)
        self.assertEqual(self.post(f"/{key}/verify", {**place, "index": -1}, status=404)["detail"]["code"], "no_such_setting")

        lines = self.client.get(f"/research-campaigns/{key}/export").text.splitlines()
        self.assertEqual((json.loads(lines[0])["rows"], len(lines) - 1), (done["evaluations"], done["evaluations"]))
        report = self.client.get(f"/research-campaigns/{key}/export", params={"what": "report"}).json()
        self.assertEqual(report["content_hash"], done["report"]["content_hash"])

        again = self.post("/preview", body)
        self.assertEqual(again["state"], "COMPLETED")
        self.assertGreater(again["estimate"]["seconds"], 0)  # from the measured run
        self.assertEqual(self.post("", body)["state"], "COMPLETED")  # nothing is run twice

        self.client = self.application()  # a new server on the same folder
        self.assertEqual(self.get(f"/{key}/results", limit=5)["rows"], page["rows"])
        self.assertEqual([item["setting_id"] for item in self.get(f"/{key}")["verifications"]], [row["setting_id"]])

    def test_pause_resume_interruption_and_cancel(self) -> None:
        key = self.post("", large())["campaign_hash"]
        self.wait(key, lambda found: found["parts_completed"] >= 1)
        self.assertEqual(self.post("", declaration(seed=99), status=409)["detail"]["code"], "another_campaign_is_running")
        self.post(f"/{key}/pause")
        paused = self.wait(key, lambda found: found["state"] == "PAUSED")
        self.assertTrue(0 < paused["completed"] < paused["evaluations"], paused)
        self.assertGreater(len(self.get(f"/{key}/results", limit=3)["rows"]), 0)  # what is done can be read

        self.post(f"/{key}/resume")
        running = self.wait(key, lambda found: found["state"] == "RUNNING" and found["parts_completed"] > paused["parts_completed"])
        self.client = self.application()  # the server restarts while the campaign runs on
        os.kill(self.pid(key), signal.SIGKILL)  # and then its process is lost
        cut = self.wait(key, lambda found: found["state"] == "INTERRUPTED")
        self.assertGreaterEqual(cut["completed"], running["completed"])

        self.post(f"/{key}/resume")
        self.wait(key, lambda found: found["state"] == "RUNNING" and found["parts_completed"] > cut["parts_completed"])
        self.post(f"/{key}/cancel")
        cancelled = self.wait(key, lambda found: found["state"] == "CANCELLED")
        self.assertIn("RECOVERED_AFTER_INTERRUPTION", cancelled["events"])
        self.assertGreater(cancelled["completed"], 0)
        self.assertEqual(self.post(f"/{key}/resume", status=409)["detail"]["code"], "campaign_is_cancelled")
        self.assertEqual(self.post(f"/{key}/pause", status=409)["detail"]["code"], "campaign_is_not_running")

    def pid(self, key: str) -> int:
        from trade_platform.campaign_runner_v1 import CampaignStoreV1

        return int(CampaignStoreV1(self.folder / "campaigns.sqlite").job(key)["pid"])


if __name__ == "__main__":
    unittest.main()
