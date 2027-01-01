"""Campaigns on recorded prices (A-6.3): protection before reading, one identity, exact agreement, provenance.

Every price here is invented and written in the format of the archive. A folder marked ``SYNTHETIC`` stands for test files; a
folder without the marker is treated as recorded market data, with a register of research of its own.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

from scripts.research_campaign import main
from tests.test_binance_vision_um_history_v1 import store as store_files
from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

HAS_ANALYTICS = all(importlib.util.find_spec(name) for name in ("numpy", "numba"))
if HAS_ANALYTICS:
    from tests.test_campaign_runner_v1 import declaration
    from trade_platform import campaign_runner_v1 as runner
    from trade_platform.campaign_data_v1 import DataRefused, HistoryV1
    from trade_platform.campaign_definition_v1 import CampaignRefused, plan_v1
    from trade_platform.campaign_runner_v1 import (
        CampaignStoreV1,
        exact_v1,
        load_plan_v1,
        ranked_v1,
        run_v1,
        tasks_v1,
    )
    from trade_platform.research_results_v1 import view_v1

TOKEN = "campaign-test-token"  # pragma: allowlist secret
#: The identity of the declaration of ``tests.test_campaign_runner_v1`` before recorded data existed.
SYNTHETIC_IDENTITY = "2cbcfb73a667ca9dc6587cce92ade7c09fd415f67b495f0189afaf2e51b74349"  # pragma: allowlist secret
WINDOW = {"start": "2026-06-01T00:00:00+00:00", "stop": "2026-08-01T00:00:00+00:00"}


def recorded(**changes: Any) -> dict[str, Any]:
    found = declaration(
        datasets=[{"market": market, "timeframe": "4h", "source": {"kind": "binance-vision-um"}, "window": dict(WINDOW)}
                  for market in ("BTCUSDT", "ETHUSDT")],
        strategies=[{"library": {"signals": ["trend", "reversion"], "conditions": ["always"], "exits": ["signal", "stop"],
                                 "directions": ["long", "both"]}}],
        sample_per_strategy=12, exact_checks=4, minimum_trades=2,
        luck={"draws": 99, "level": "0.05"}, research_use="EXPLORATORY", maintenance={"rate": "0.005", "source": "an assumption of the test"})
    found.update(changes)
    return found


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class RecordedCampaignTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.root = self.folder / "files"
        for symbol in ("BTCUSDT", "ETHUSDT"):
            store_files(self.root, date(2026, 3, 1), date(2026, 7, 1), symbol)
        self.history = HistoryV1(self.root, self.folder / "register.sqlite")

    def run_campaign(self, body: dict[str, Any], name: str = "a", **more: Any) -> tuple[CampaignStoreV1, Any]:
        plan = plan_v1(body, self.history)
        store = CampaignStoreV1(self.folder / f"{name}.sqlite")
        store.submit(plan)
        run_v1(store, plan.campaign_hash, workers=1, history=self.history, **more)
        return store, plan

    def test_synthetic_campaigns_keep_their_identity(self) -> None:
        self.assertEqual(plan_v1(declaration()).campaign_hash, SYNTHETIC_IDENTITY)

    def test_a_protected_window_is_refused_before_any_file_is_touched(self) -> None:
        body = recorded()
        for dataset in body["datasets"]:
            dataset["window"]["stop"] = "2026-08-02T00:00:00+00:00"
        nowhere = HistoryV1(self.folder / "absent", self.folder / "register.sqlite")
        with (patch("trade_platform.campaign_data_v1.stored_months_v1", side_effect=AssertionError("listed")),
              patch("trade_platform.campaign_data_v1.files_identity_v1", side_effect=AssertionError("opened")),
              self.assertRaises(CampaignRefused) as refused):
            plan_v1(body, nowhere)
        self.assertEqual(refused.exception.code, "window_reaches_a_protected_period")

    def test_reserved_time_of_the_register_is_refused_before_any_file_is_touched(self) -> None:
        now = datetime.now(UTC)
        self.history.registry().reserve(
            "ETHUSDT", datetime(2026, 4, 1, tzinfo=UTC), datetime(2026, 5, 1, tzinfo=UTC), statement="kept", source="test", now=now)
        with (patch("trade_platform.campaign_data_v1.files_identity_v1", return_value="a" * 64) as opened,
              self.assertRaises(CampaignRefused) as refused):
            plan_v1(recorded(), self.history)
        self.assertEqual(refused.exception.code, "window_reaches_a_protected_period")
        self.assertEqual([call.args[1] for call in opened.call_args_list], ["BTCUSDT"])  # no file of the reserved market

    def test_the_search_is_recorded_before_prices_are_read(self) -> None:
        plan = plan_v1(recorded(), self.history)
        store = CampaignStoreV1(self.folder / "a.sqlite")
        store.submit(plan)
        seen: list[set[str]] = []
        real = runner.load_v1

        def load(*args: Any, **kwargs: Any) -> Any:
            if not seen:
                seen.append({u["purpose"] for u in self.history.registry().uses() if u["experiment"] == plan.campaign_hash})
            return real(*args, **kwargs)

        with patch.object(runner, "load_v1", load):
            run_v1(store, plan.campaign_hash, workers=1, history=self.history)
        self.assertEqual(seen, [{"SEARCHED", "INSPECTED"}])
        self.assertEqual({row["market"] for row in store.standings(plan.campaign_hash)}, {"BTCUSDT", "ETHUSDT"})

    def test_results_are_counted_once_checked_exactly_labelled_and_survive_the_files(self) -> None:
        store, plan = self.run_campaign(recorded())
        key = plan.campaign_hash
        status = store.status(key)
        self.assertEqual((status["state"], status["completed"]), ("COMPLETED", plan.evaluations))
        report = store.ledger.report(plan)
        assert report is not None
        self.assertEqual((report["data"], report["synthetic"], report["promotable"]), ("RECORDED", False, False))
        self.assertIn("HISTORICAL_REAL", report["evidence"])
        self.assertIn("NOT_VALIDATED", report["evidence"])
        self.assertEqual(report["counts"]["statistically_accepted"], 0)
        self.assertLess(report["counts"]["economic_hypotheses"], report["counts"]["settings"])
        self.assertEqual(report["exact_checks"]["checked"], report["exact_checks"]["agree"])
        self.assertEqual({d["market"] for d in report["datasets"]}, {"BTCUSDT", "ETHUSDT"})
        row = ranked_v1(store, plan, sort="net_return", limit=1)["rows"][0]
        detail = exact_v1(plan, row, detail=True)
        self.assertTrue(detail["agrees"])
        self.assertTrue(all(name in detail["breakdown"] for name in ("trading_cost", "funding", "net_return_at_double_costs", "holding_net_return")))
        view = view_v1(report, result_id="x", provenance="RECORDED_PUBLIC")
        self.assertEqual(view["classes"][0], "HISTORICAL_REAL")
        for file in self.root.rglob("*.zip"):
            file.unlink()
        again = CampaignStoreV1(store.path)
        stored = load_plan_v1(again, key, self.history)
        self.assertEqual(stored.campaign_hash, key)
        self.assertEqual(again.ledger.report(stored), report)
        self.assertEqual(len(ranked_v1(again, stored, sort="luck", limit=None)["rows"]), plan.evaluations)

    def test_very_large_and_lost_accounts_can_still_be_checked(self) -> None:
        body = recorded(sample_per_strategy=None, exact_checks=2)
        for dataset in body["datasets"]:
            dataset.update(timeframe="1h", window={"start": "2026-07-01T00:00:00+00:00", "stop": "2026-08-01T00:00:00+00:00"})
        store, plan = self.run_campaign(body)
        rows = ranked_v1(store, plan, sort="net_return", limit=None)["rows"]
        # The invented prices repeat a pattern, so the best account grows far beyond what a fixed distance could compare.
        self.assertGreater(rows[0]["net_return"], 1_000_000)
        self.assertTrue(exact_v1(plan, rows[0], detail=True)["agrees"])
        lost = exact_v1(plan, rows[-1], detail=True)  # the account falls below the money scale of the exact engine
        self.assertTrue(lost["agrees"] and lost["nearly_lost"])
        self.assertAlmostEqual(lost["exact"]["net_return"], -1.0, places=6)

    def test_a_window_the_candles_do_not_reach_is_refused(self) -> None:
        body = recorded()
        for dataset in body["datasets"]:
            dataset["window"]["stop"] = "2026-07-31T00:00:00+00:00"
        shortened = plan_v1(body, self.history)
        real = runner.load_v1.__globals__["market_history_v1"]

        def cut(*args: Any, **kwargs: Any) -> Any:
            found = real(*args, **kwargs)
            keep = sum(at <= datetime(2026, 7, 9, tzinfo=UTC) for at in found.bars.close_at)
            rows = {name: getattr(found.bars, name)[:keep] for name in found.bars.__dataclass_fields__
                    if isinstance(getattr(found.bars, name), tuple) and len(getattr(found.bars, name)) == found.bars.size}
            return replace(found, bars=replace(found.bars, **rows))

        store = CampaignStoreV1(self.folder / "a.sqlite")
        store.submit(shortened)
        with patch("trade_platform.campaign_data_v1.market_history_v1", cut), self.assertRaises(runner.CampaignError) as refused:
            run_v1(store, shortened.campaign_hash, workers=1, history=self.history)
        self.assertEqual(refused.exception.code, "window_not_covered")

    def test_time_reserved_later_is_not_read_again(self) -> None:
        store, plan = self.run_campaign(recorded())
        row = ranked_v1(store, plan, sort="net_return", limit=1)["rows"][0]
        self.history.registry().reserve("BTCUSDT", datetime(2026, 6, 1, tzinfo=UTC), datetime(2026, 7, 1, tzinfo=UTC),
                                        statement="kept", source="test", now=datetime.now(UTC))
        with self.assertRaises(runner.CampaignError) as refused:
            exact_v1(load_plan_v1(store, plan.campaign_hash, self.history), {**row, "market": "BTCUSDT"})
        self.assertEqual(refused.exception.code, "window_reaches_a_protected_period")

    def test_older_months_imported_later_do_not_change_a_stored_campaign(self) -> None:
        body = recorded()
        for dataset in body["datasets"]:
            dataset["timeframe"] = "1h"
            dataset["window"] = {"start": "2026-07-01T00:00:00+00:00", "stop": "2026-08-01T00:00:00+00:00"}
        late = self.folder / "late"
        for symbol in ("BTCUSDT", "ETHUSDT"):
            store_files(late, date(2026, 6, 1), date(2026, 7, 1), symbol)
        history = HistoryV1(late, self.folder / "register.sqlite")
        plan = plan_v1(body, history)
        store = CampaignStoreV1(self.folder / "a.sqlite")
        store.submit(plan)
        run_v1(store, plan.campaign_hash, workers=1, history=history, stop_after_parts=2)
        for symbol in ("BTCUSDT", "ETHUSDT"):
            store_files(late, date(2026, 5, 1), date(2026, 5, 1), symbol)
        self.assertEqual(run_v1(store, plan.campaign_hash, workers=1, history=history)["state"], "COMPLETED")

    def test_an_interrupted_run_ends_with_the_results_of_an_uninterrupted_one(self) -> None:
        whole, plan = self.run_campaign(recorded(), "whole")
        pieces, _ = self.run_campaign(recorded(), "pieces", stop_after_parts=2)
        self.assertEqual(pieces.status(plan.campaign_hash)["state"], "PAUSED")
        with patch.dict(os.environ, {"TRADE_PLATFORM_HISTORY_ROOT": str(self.root),
                                     "TRADE_PLATFORM_RESEARCH_REGISTRY": str(self.history.registry_path)}):
            run_v1(pieces, plan.campaign_hash, workers=2)
        self.assertEqual(pieces.status(plan.campaign_hash)["parts_completed"], len(tasks_v1(plan)))
        self.assertEqual(whole.ledger.report(plan), pieces.ledger.report(plan))

    def test_changed_or_missing_files_stop_the_campaign(self) -> None:
        plan = plan_v1(recorded(), self.history)
        store = CampaignStoreV1(self.folder / "a.sqlite")
        store.submit(plan)
        store_files_root = next(self.root.rglob("BTCUSDT-4h-2026-06.zip"), None) or next(self.root.rglob("*BTCUSDT*2026-06*.zip"))
        store_files_root.write_bytes(store_files_root.read_bytes() + b" ")
        with self.assertRaises((DataRefused, runner.CampaignError)):
            run_v1(store, plan.campaign_hash, workers=1, history=self.history)
        late = recorded()
        for dataset in late["datasets"]:
            dataset["window"] = {"start": "2026-02-01T00:00:00+00:00", "stop": "2026-04-01T00:00:00+00:00"}
        with self.assertRaises(CampaignRefused) as refused:
            plan_v1(late, self.history)
        self.assertEqual(refused.exception.code, "month_not_stored")

    def test_invalid_inputs_are_refused_by_name(self) -> None:
        mixed = recorded()
        mixed["datasets"][0] = declaration()["datasets"][0]
        carried = recorded()
        carried["costs"]["long_carry_percent_per_year"] = "3"
        cases = {
            "real_and_synthetic_data_mixed": mixed,
            "funding_is_charged_so_holding_costs_must_be_zero": carried,
            "recorded_prices_are_exploratory_only": recorded(research_use="VALIDATION"),
            "maintenance_invalid": recorded(maintenance={"rate": "x", "source": "y"}),
            "luck_level_out_of_range": recorded(luck={"draws": 99, "level": "0.001"}),
        }
        for code, body in cases.items():
            with self.assertRaises(CampaignRefused) as refused:
                plan_v1(body, self.history)
            self.assertEqual(refused.exception.code, code)
        incomplete = recorded()
        del incomplete["luck"]
        with self.assertRaises(CampaignRefused):
            plan_v1(incomplete, self.history)

    def test_the_page_and_the_command_line_give_one_identity_and_one_result(self) -> None:
        body = recorded()
        written = self.folder / "declaration.json"
        written.write_text(json.dumps(body))
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN), campaign_root=self.folder / "campaigns",
                        history_root=self.root, rate_limiter=InMemoryRateLimiter(max_requests=1_000_000))
        client = TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})
        with patch.dict(os.environ, {"TRADE_PLATFORM_RESEARCH_REGISTRY": str(self.history.registry_path)}):
            offered = client.get("/research-campaigns/options").json()["recorded"]
            self.assertEqual(([m["symbol"] for m in offered["markets"]], offered["synthetic"]), (["BTCUSDT", "ETHUSDT"], False))
            preview = client.post("/research-campaigns/preview", json=body).json()
            self.assertEqual((preview["data"], len(preview["register"])), ("RECORDED", 2))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--history-root", str(self.root), "plan", str(written)]), 0)
            key = preview["campaign_hash"]
            self.assertEqual(json.loads(out.getvalue())["campaign_hash"], key)
            self.assertEqual(client.post("/research-campaigns", json=body).json()["campaign_hash"], key)
            until = time.monotonic() + 180
            while (status := client.get(f"/research-campaigns/{key}").json())["state"] != "COMPLETED":
                self.assertNotEqual(status["state"], "FAILED", status)
                self.assertIsNone(status["problem"], (self.folder / "campaigns" / "campaigns.log").read_text())
                self.assertLess(time.monotonic(), until, status)
                time.sleep(0.05)
            self.assertEqual((status["report"]["data"], len(status["register"])), ("RECORDED", 2))
            self.assertFalse(status["report"]["luck"]["calibrated"])
            row = client.get(f"/research-campaigns/{key}/results", params={"sort": "luck", "limit": 1}).json()["rows"][0]
            place = {name: row[name] for name in ("market", "timeframe", "strategy_hash", "index")}
            checked = client.post(f"/research-campaigns/{key}/verify", json=place).json()
            self.assertTrue(checked["exact"]["agrees"])
            self.assertIn("funding", checked["breakdown"])
            late = recorded()
            late["datasets"][0]["window"]["stop"] = "2027-01-01T00:00:00+00:00"
            refused = client.post("/research-campaigns/preview", json=late)
            self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (422, "window_reaches_a_protected_period"))


if __name__ == "__main__":
    unittest.main()
