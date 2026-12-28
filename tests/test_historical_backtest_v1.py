"""Bounded backtests on invented files in the published layout. Nothing is downloaded."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from tests.test_binance_vision_um_history_v1 import lines, store, write
from trade_platform.binance_vision_um_history_v1 import files_v1
from trade_platform.historical_backtest_v1 import (
    BacktestRefused,
    history_status_v1,
    presets_v1,
    run_historical_backtest_v1,
)
from trade_platform.research_registry_v1 import ResearchRegistryV1
from trade_platform.research_results_v1 import ResultsStoreV1, keep_report_v1

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def request(**change):
    return {
        "markets": ["BTCUSDT"], "timeframe": "1h", "start": "2026-06-03", "end": "2026-07-20", "capital": "10000",
        "costs": {"fee_percent": "0.05", "half_spread_percent": "0", "slippage_percent": "0.02",
                  "long_carry_percent_per_year": "0", "short_carry_percent_per_year": "0"},
        "strategy": {"template": "momentum", "direction": "both", "length": "24", "sizing": {"kind": "fraction", "fraction": "0.5"},
                     "stop_percent": "5"},
        **change,
    }


class BacktestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.root = self.folder / "history"
        for symbol in ("BTCUSDT", "ETHUSDT"):
            store(self.root, date(2026, 6, 1), date(2026, 7, 1), symbol)
        (self.root / "SYNTHETIC").write_text("invented test files\n")
        self.registry = ResearchRegistryV1(self.folder / "registry.sqlite", now=NOW)

    def run_it(self, **change):
        return run_historical_backtest_v1(request(**change), history_root=self.root, registry=self.registry, now=NOW)

    def test_the_status_names_the_stored_months(self):
        status = history_status_v1(self.root)
        self.assertTrue(status["synthetic"])
        self.assertEqual([(m["symbol"], m["first"], m["last"]) for m in status["markets"]],
                         [("BTCUSDT", "2026-06", "2026-07"), ("ETHUSDT", "2026-06", "2026-07")])
        self.assertFalse(history_status_v1(self.folder / "none")["connected"])

    def test_the_same_declaration_is_a_replay_with_the_same_bytes(self):
        (self.root / "SYNTHETIC").unlink()  # the register holds real names only
        first, one = self.run_it()
        second, two = self.run_it()
        self.assertEqual((one["replay"], two["replay"]), (False, True))
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        other, three = self.run_it(capital="20000")
        self.assertFalse(three["replay"])
        self.assertNotEqual(other["experiment"], first["experiment"])

    def test_the_figures_are_there_and_name_themselves_synthetic(self):
        report, usage = self.run_it(markets=["BTCUSDT", "ETHUSDT"])
        self.assertEqual(report["data"], "SYNTHETIC")
        self.assertFalse(report["promotable"])
        self.assertEqual((usage["replay"], usage["standings"]), (None, []))
        market = report["markets"][0]
        self.assertGreater(market["measures"]["trades"], 0)
        self.assertEqual(len(market["trades"]), market["measures"]["trades"])
        self.assertIsNotNone(report["together"])
        self.assertEqual(report["capital_per_market"], "5000.00")

    def test_refusals_read_nothing(self):
        for change, code in (({"end": "2026-08-10"}, "month_not_stored"), ({"markets": ["DOGEUSDT"]}, "markets_invalid"),
                             ({"capital": "-1"}, "capital_invalid"), ({"costs": {}}, "costs_invalid"),
                             ({"start": "2026-07-01", "end": "2026-06-01"}, "window_invalid"),
                             ({"strategy": {"template": "momentum", "direction": "both", "length": "1"}}, "length_invalid"),
                             ({"maintenance": {"rate": "0.01", "source": ""}}, "maintenance_invalid")):
            with self.subTest(code=code):
                with self.assertRaises(BacktestRefused) as caught:
                    self.run_it(**change)
                self.assertEqual(caught.exception.code, code)

    def test_a_real_run_is_recorded_as_searched(self):
        (self.root / "SYNTHETIC").unlink()
        _, usage = self.run_it()
        self.assertEqual([item["instrument"] for item in usage["standings"]], ["crypto-perpetual:BTC-USDT"])
        later = self.registry.standing("BTCUSDT", datetime(2026, 6, 10, tzinfo=UTC), datetime(2026, 6, 20, tzinfo=UTC))
        self.assertEqual(later.experiments, 1)  # the register counts it for this time

    def test_reserved_time_is_refused_before_any_price_is_read(self):
        (self.root / "SYNTHETIC").unlink()  # real names: the register keeps the holdout of the real instrument
        for month in ("2026-08", "2026-09"):  # not readable files: a refusal here shows that nothing was opened
            for path in (f"monthly/klines/BTCUSDT/1h/BTCUSDT-1h-{month}.zip", f"monthly/markPriceKlines/BTCUSDT/1h/BTCUSDT-1h-{month}.zip",
                         f"monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{month}.zip"):
                (self.root / path).write_bytes(b"not a zip")
        with self.assertRaises(BacktestRefused) as caught:
            self.run_it(end="2026-09-20")
        self.assertIn("reserved", caught.exception.code.lower())

    def test_every_preset_runs_or_says_that_the_warm_up_is_missing(self):
        ran = []
        for preset in presets_v1():
            if preset["timeframe"] != "1h":
                continue
            with self.subTest(preset=preset["key"]):
                try:  # two months are too short to warm up the longest of them
                    report, _ = self.run_it(strategy={"preset": preset["key"]}, start="2026-07-20", end="2026-07-30")
                except BacktestRefused as refused:
                    self.assertEqual(refused.code, "warmup_missing")
                else:
                    ran.append(preset["key"])
                    self.assertEqual(report["strategy"]["name"], preset["key"])
        self.assertIn("risk-momentum-28", ran)

    def test_a_first_day_without_warm_up_is_refused_and_not_moved(self):
        with self.assertRaises(BacktestRefused) as caught:
            self.run_it(start="2026-06-01")
        self.assertEqual(caught.exception.code, "warmup_missing")

    def test_every_template_runs_in_every_direction(self):
        lengths = {"momentum": {"length": "24"}, "average": {"length": "24"}, "breakout": {"entry": "20", "exit": "10"}}
        for template, given in lengths.items():
            for direction in ("long", "short", "both"):
                with self.subTest(template=template, direction=direction):
                    report, _ = self.run_it(strategy={"template": template, "direction": direction, "sizing": {"kind": "fraction", "fraction": "1"}, **given})
                    sides = {trade["direction"] for trade in report["markets"][0]["trades"]}
                    self.assertTrue(sides <= ({"LONG", "SHORT"} if direction == "both" else {direction.upper()}))

    def test_the_kept_report_opens_again_after_a_restart(self):
        report, _ = self.run_it()
        vault = self.folder / "vault"
        result_id = keep_report_v1(vault, report, now=NOW)
        view = ResultsStoreV1(vault).get(result_id)
        self.assertEqual(view["content_hash"], report["content_hash"])
        self.assertIn("SYNTHETIC", view["classes"])
        self.assertNotIn("INDEPENDENTLY_VALIDATED", view["classes"])
        self.assertTrue(view["strategies"][0]["curve"])
        self.assertTrue(view["strategies"][0]["trades"])
        self.assertTrue(view["limitations"])
        self.assertEqual(view["strategies"][0]["to"], "2026-07-20")

    def test_the_combined_account_carries_the_conditions_of_its_parts(self):
        report, _ = self.run_it(markets=["BTCUSDT", "ETHUSDT"])
        view = ResultsStoreV1(self.folder / "vault").import_upload("a.json", json.dumps(report).encode(), now=NOW)
        self.assertEqual(view["kept"], 1)
        store_ = ResultsStoreV1(self.folder / "vault")
        combined = store_.get(store_.listing()["results"][0]["id"])["strategies"][0]
        parts = [float(item["lowest_margin_ratio"]) for item in report["markets"]]
        self.assertEqual(combined["metrics"]["lowest_margin_ratio"], min(parts))
        self.assertEqual(combined["metrics"]["liquidations"], 0)

    def test_holding_has_the_same_maintenance_rate_and_the_curve_stays_whole(self):
        import trade_platform.historical_backtest_v1 as module

        full = {**request()["strategy"], "stop_percent": None, "sizing": {"kind": "fraction", "fraction": "1"}}
        calm, _ = self.run_it(strategy=full)
        with patch.object(module, "buy_and_hold_v1", wraps=module.buy_and_hold_v1) as holding:
            lost, _ = self.run_it(strategy=full, maintenance={"rate": "0.99", "source": "a test"})
        self.assertEqual(holding.call_args.kwargs["margin"].maintenance_rate, Decimal("0.99"))
        market, before = lost["markets"][0], calm["markets"][0]
        self.assertTrue(market["liquidated"])
        self.assertIsNotNone(market["liquidated_at"])
        self.assertEqual([row[0] for row in market["curve"]], [row[0] for row in before["curve"]])
        self.assertEqual(market["curve"][-1][1], "0.00")
        self.assertNotEqual(market["curve"][-1][2], "0.00")

    def test_changed_price_files_are_a_new_experiment_and_no_replay(self):
        (self.root / "SYNTHETIC").unlink()
        first, _ = self.run_it()
        july = files_v1("BTCUSDT", date(2026, 7, 1), date(2026, 7, 1))[0]
        write(self.root, july, lines(july, skip={date(2026, 7, 10)}))
        second, usage = self.run_it()
        self.assertEqual(first["declaration"]["strategy_hash"], second["declaration"]["strategy_hash"])
        self.assertNotEqual(first["declaration"]["files"], second["declaration"]["files"])
        self.assertNotEqual(first["experiment"], second["experiment"])
        self.assertFalse(usage["replay"])

    def test_only_the_warm_up_months_are_read_and_the_register_knows_them(self):
        (self.root / "SYNTHETIC").unlink()
        near, _ = self.run_it()
        for symbol in ("BTCUSDT",):
            store(self.root, date(2026, 3, 1), date(2026, 5, 1), symbol)
        far, _ = self.run_it()
        again = self.run_it()[0]
        self.assertEqual(far["content_hash"], again["content_hash"])
        self.assertEqual(far["markets"][0]["measures"], near["markets"][0]["measures"])
        self.assertEqual(far["markets"][0]["candles"], near["markets"][0]["candles"])
        read = self.registry.standing("BTCUSDT", datetime(2026, 5, 2, tzinfo=UTC), datetime(2026, 5, 3, tzinfo=UTC))
        self.assertEqual(read.experiments, 1)
        untouched = self.registry.standing("BTCUSDT", datetime(2026, 3, 2, tzinfo=UTC), datetime(2026, 3, 3, tzinfo=UTC))
        self.assertEqual(untouched.experiments, 0)

    def test_the_command_line_gives_the_same_report(self):
        import importlib.util
        import os

        spec = importlib.util.spec_from_file_location("hb_cli", Path(__file__).resolve().parents[1] / "scripts" / "historical_backtest.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        file = self.folder / "request.json"
        file.write_text(json.dumps(request()))
        out = io.StringIO()
        with patch.dict(os.environ, {"TRADE_PLATFORM_RESEARCH_REGISTRY": str(self.folder / "cli-registry.sqlite")}), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["run", "--request", str(file), "--root", str(self.root), "--vault", str(self.folder / "vault")]), 0)
        here, _ = self.run_it()
        self.assertEqual(json.loads(out.getvalue())["content_hash"], here["content_hash"])


if __name__ == "__main__":
    unittest.main()
