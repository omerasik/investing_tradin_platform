"""The background campaign runner: every setting counted once, safe pause, cancel, kill and resume, deterministic results."""

from __future__ import annotations

import importlib.util
import json
import os
import signal
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

HAS_ANALYTICS = all(importlib.util.find_spec(name) for name in ("numpy", "numba"))
if HAS_ANALYTICS:
    from trade_platform.campaign_definition_v1 import plan_v1
    from trade_platform.campaign_runner_v1 import (
        CampaignError,
        CampaignStoreV1,
        exact_v1,
        export_v1,
        neighbourhood_v1,
        ranked_v1,
        run_v1,
        spawn_v1,
        tasks_v1,
    )
    from trade_platform.research_evidence_v1 import database_kind_v1, report_kind_v1
    from trade_platform.research_results_v1 import view_v1


def declaration(**changes: Any) -> dict[str, Any]:
    found = {
        "schema": "research-campaign-v1", "name": "test",
        "datasets": [
            {"market": market, "timeframe": "1d", "source": {"kind": "synthetic", "seed": seed, "bars": 900, "persistence": "0"},
             "window": {"start": "2010-12-01T00:00:00+00:00", "stop": "2012-06-01T00:00:00+00:00"}}
            for market, seed in (("SYN-A", 1), ("SYN-B", 2))],
        "strategies": [{"library": {"signals": ["trend", "reversion"], "conditions": ["always"], "exits": ["signal", "stop"],
                                    "directions": ["long", "both"]}}],
        "costs": {"fee_percent": "0.05", "half_spread_percent": "0.01", "slippage_percent": "0.02",
                  "long_carry_percent_per_year": "0", "short_carry_percent_per_year": "0"},
        "minimum_trades": 5, "seed": 7, "sample_per_strategy": 40, "exact_checks": 6,
        "budget": {"max_settings": 10_000, "max_evaluations": 20_000, "workers": 2, "max_memory_mb": 8_000, "max_storage_mb": 100,
                   "max_seconds": None},
    }
    found.update(changes)
    return found


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class CampaignRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.plan = plan_v1(declaration())

    def store(self, name: str = "a") -> CampaignStoreV1:
        store = CampaignStoreV1(self.folder / f"{name}.sqlite")
        store.submit(self.plan)
        return store

    def test_every_setting_is_ranked_once_and_the_exact_engine_agrees(self) -> None:
        store = self.store()
        status = run_v1(store, self.plan.campaign_hash, workers=1)
        self.assertEqual((status["state"], status["completed"], status["remaining"]), ("COMPLETED", self.plan.evaluations, 0))
        ranked = ranked_v1(store, self.plan, sort="net_return", limit=None)
        self.assertEqual(len(ranked["rows"]), self.plan.evaluations)
        self.assertEqual(len({(r["setting_id"], r["market"]) for r in ranked["rows"]}), self.plan.evaluations)
        nets = [row["net_return"] for row in ranked["rows"]]
        self.assertEqual(nets, sorted(nets, reverse=True))
        self.assertEqual(ranked_v1(store, self.plan, sort="net_return", offset=5, limit=3)["rows"], ranked["rows"][5:8])
        self.assertEqual(ranked_v1(store, self.plan, sort="net_return", market="SYN-B", limit=None)["matched"], self.plan.settings)
        best = ranked["rows"][0]
        self.assertTrue(exact_v1(self.plan, best)["agrees"])
        self.assertGreater(neighbourhood_v1(store, self.plan, best)["evaluated"], -1)
        report = store.ledger.report(self.plan)
        assert report is not None
        self.assertEqual(report["counts"]["evaluations_completed"], self.plan.evaluations)
        self.assertEqual(report["exact_checks"]["checked"], report["exact_checks"]["agree"])
        self.assertIn("NOT_VALIDATED", report["evidence"])
        self.assertEqual(export_v1(store, self.plan, self.folder / "all.jsonl"), self.plan.evaluations)
        # The evidence vault and the page "Results" read what the campaign leaves.
        kind, read = report_kind_v1(json.dumps(report).encode())
        view = view_v1(read, result_id="x", provenance="SYNTHETIC_TEST")
        self.assertEqual((kind, view["classes"]), ("research-campaign-report-v1", ["SYNTHETIC", "EXPLORATORY", "UNCALIBRATED"]))
        self.assertEqual(database_kind_v1(store.path), "discovery-ledger-v1")
        # A new object on the same file, as after a restart of the application; running again adds nothing.
        again = CampaignStoreV1(store.path)
        self.assertEqual(run_v1(again, self.plan.campaign_hash)["completed"], self.plan.evaluations)
        self.assertEqual(again.ledger.report(self.plan), report)

    def test_pause_and_resume_give_the_bytes_of_an_uninterrupted_run(self) -> None:
        whole, pieces = self.store("whole"), self.store("pieces")
        run_v1(whole, self.plan.campaign_hash, workers=1)
        key = self.plan.campaign_hash
        paused = run_v1(pieces, key, workers=1, stop_after_parts=3)
        self.assertEqual((paused["state"], paused["parts_completed"]), ("PAUSED", 3))
        self.assertGreater(paused["remaining"], 0)
        self.assertIsNone(pieces.ledger.report(self.plan))
        run_v1(pieces, key, workers=2)
        self.assertEqual(pieces.status(key)["parts_completed"], len(tasks_v1(self.plan)))
        self.assertEqual(whole.ledger.report(self.plan), pieces.ledger.report(self.plan))

    def test_cancel_is_final_and_keeps_what_was_done(self) -> None:
        store, key = self.store(), self.plan.campaign_hash
        run_v1(store, key, workers=1, stop_after_parts=2)
        done = store.status(key)["completed"]
        self.assertEqual(store.request(key, "CANCEL"), "CANCELLED")
        with self.assertRaises(CampaignError):
            run_v1(store, key)
        self.assertEqual((store.status(key)["state"], store.status(key)["completed"]), ("CANCELLED", done))

    def test_a_request_to_pause_reaches_a_running_job(self) -> None:
        store, key = self.store(), self.plan.campaign_hash
        owner = store.claim(key, 1)
        self.assertEqual(store.request(key, "PAUSE"), "RUNNING")
        self.assertEqual(store.beat(key, owner, results=[], seconds=0, cpu=0, memory=0), "PAUSE")
        with self.assertRaises(CampaignError):
            run_v1(store, key)

    def test_a_budget_pauses_the_run(self) -> None:
        tight = declaration()
        tight["budget"]["max_memory_mb"] = 1
        plan = plan_v1(tight)
        store = CampaignStoreV1(self.folder / "tight.sqlite")
        status = run_v1(store, store.submit(plan), workers=1)
        self.assertEqual((status["state"], status["reason"]), ("PAUSED", "memory_budget"))
        # The budget is not part of the identity: the same campaign with more of it goes on to the end.
        self.assertEqual(store.submit(self.plan), plan.campaign_hash)
        self.assertEqual(run_v1(store, plan.campaign_hash, workers=1)["state"], "COMPLETED")

    def test_a_killed_process_is_taken_over_without_loss_or_repeat(self) -> None:
        many = declaration(sample_per_strategy=None, strategies=[{"library": {"signals": ["trend", "reversion"]}}])
        many["budget"].update(max_settings=1_000_000, max_evaluations=2_000_000)
        plan = plan_v1(many)
        store = CampaignStoreV1(self.folder / "killed.sqlite")
        key = store.submit(plan)
        saved = os.environ.get("PYTHONPATH")
        os.environ["PYTHONPATH"] = os.pathsep.join(p for p in (str(Path(__file__).parents[1] / "src"), saved) if p)
        try:
            pid = spawn_v1(store, key, self.folder / "log")
        finally:
            os.environ.pop("PYTHONPATH") if saved is None else os.environ.__setitem__("PYTHONPATH", saved)
        until = time.monotonic() + 120
        while store.status(key)["parts_completed"] < 2 and time.monotonic() < until:
            time.sleep(0.05)
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        cut = store.status(key)
        self.assertEqual(cut["state"], "INTERRUPTED")
        self.assertTrue(0 < cut["completed"] < plan.evaluations, cut)
        done = run_v1(store, key, workers=2)
        self.assertEqual((done["state"], done["completed"], done["parts_completed"]), ("COMPLETED", plan.evaluations, len(tasks_v1(plan))))
        self.assertIn("RECOVERED_AFTER_INTERRUPTION", store.events(key))
        self.assertEqual(done["remaining"], 0)


if __name__ == "__main__":
    unittest.main()
