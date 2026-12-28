import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

import numpy as np

from trade_platform import auto_search_calibration_v1 as cal
from trade_platform.calibration_markets_v1 import (
    CalibrationMarketsError,
    calibration_markets_v1,
    kind_v1,
)

PROTOCOL = Path(__file__).parents[1] / "scripts" / "auto_search_calibration.json"
# calibration-markets-v1, seed 5, 300 bars: normal moves with GARCH and rho 0.8 (a content hash, not a secret)
NORMAL_BARS_V1 = "fcdd56a0a0ab96022d53c9366f566374065b9fb9263e75fa67bb1ebaa9ae086f"  # pragma: allowlist secret


class IntervalTests(unittest.TestCase):
    def test_clopper_pearson_matches_closed_forms_and_known_values(self):
        # k = 0 and k = n have closed forms; 5 of 10 and 17 of 221 are published values of the exact interval.
        self.assertAlmostEqual(cal.clopper_pearson_v1(0, 10)[1], 1 - 0.025 ** (1 / 10), places=9)
        self.assertAlmostEqual(cal.clopper_pearson_v1(10, 10)[0], 0.025 ** (1 / 10), places=9)
        low, high = cal.clopper_pearson_v1(5, 10)
        self.assertAlmostEqual(low, 0.187086, places=5)
        self.assertAlmostEqual(high, 0.812914, places=5)
        low, high = cal.clopper_pearson_v1(19, 221)
        self.assertTrue(0.05 < low < 0.06 and 0.13 < high < 0.135, (low, high))
        for bad in ((-1, 10), (11, 10), (0, 0)):
            with self.assertRaises(cal.CalibrationError):
                cal.clopper_pearson_v1(*bad)


class ProtocolTests(unittest.TestCase):
    def test_the_protocol_is_whole_and_its_stages_use_different_markets(self):
        protocol, digest = cal.load_protocol_v1(PROTOCOL)
        self.assertEqual(len(digest), 64)
        development, acceptance = cal.tasks_v1(protocol, "development"), cal.tasks_v1(protocol, "acceptance")
        nulls = sum(1 for _, kind, _ in acceptance if kind in protocol["null_kinds"])
        self.assertGreaterEqual(nulls, protocol["acceptance"]["min_null_sets"])
        seeds = [{cal.dataset_seed_v1(*task) for task in tasks} for tasks in (development, acceptance)]
        self.assertEqual(seeds[0] & seeds[1], set())
        self.assertEqual(len(seeds[1]), len(acceptance))
        terms = protocol["block_test"]
        self.assertNotEqual(terms["seed"]["development"], terms["seed"]["acceptance"])
        self.assertGreater(abs(terms["seed"]["development"] - terms["seed"]["acceptance"]), 2 * len(terms["kinds"]))
        search = protocol["search"]
        self.assertLess(search["search_bars"][1], search["confirmation_bars"][0])  # the confirmation follows the search, with a gap

    def test_a_protocol_runs_only_on_the_markets_and_the_search_it_was_written_for(self):
        old, _ = cal.load_protocol_v1(PROTOCOL)  # calibration-markets-v1: its figures cannot be made again on today's markets
        new, _ = cal.load_protocol_v1(PROTOCOL.with_name("auto_search_calibration_v3.json"))
        for protocol, code in ((old, "markets_of_another_version"), ({**new, "plan_identity": "auto-search-plan-v3"}, "search_of_another_version")):
            with self.subTest(code=code), self.assertRaises(cal.CalibrationError) as caught:
                cal.run_one_v1(protocol, "development", next(iter(protocol["null_kinds"])), 0)
            self.assertEqual(str(caught.exception), code)
        for missing in ("markets", "plan_identity"):  # a protocol of schema 2 must name both
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "protocol.json"
                path.write_text(json.dumps({key: value for key, value in new.items() if key != missing}), encoding="utf-8")
                with self.subTest(missing=missing), self.assertRaises(cal.CalibrationError):
                    cal.load_protocol_v1(path)
        self.assertNotEqual(cal.dataset_seed_v1("acceptance", "skewed", 0, new["seed_salt"]), cal.dataset_seed_v1("development", "skewed", 0, new["seed_salt"]))

    def test_a_planted_edge_among_the_null_kinds_is_refused(self):
        raw = json.loads(PROTOCOL.read_text(encoding="utf-8"))
        raw["null_kinds"]["hidden"] = {"noise": "normal", "garch": False, "edge": "state", "strength": 0.1}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "protocol.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(cal.CalibrationError):
                cal.load_protocol_v1(path)
            path.write_text(json.dumps({**raw, "schema": "other"}), encoding="utf-8")
            with self.assertRaises(cal.CalibrationError):
                cal.load_protocol_v1(path)

    def test_results_of_another_protocol_are_refused_and_counting_is_exact(self):
        protocol, digest = cal.load_protocol_v1(PROTOCOL)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.jsonl"
            path.write_text(json.dumps(cal.header_v1("0" * 64)) + "\n", encoding="utf-8")
            with self.assertRaises(cal.CalibrationError):
                cal.read_results_v1(path, digest)
        rows = []
        for stage, kind, index in cal.tasks_v1(protocol, "development"):
            null = kind in protocol["null_kinds"]
            family = 0.01 if index == 0 else (None if index == 1 else 0.5)  # one pass, one set without candidates per kind
            rows.append({"stage": stage, "kind": kind, "index": index, "null": null, "family_p": family, "screening_min_p": 0.04 if index < 3 else 0.9,
                         "verdict": "PASSED_LEVEL" if index == 0 else "NOT_BETTER_THAN_LUCK", "seconds": 1.0, "settings": 10, "stored_bytes": 5})
        out = cal.summary_v1(protocol, rows, "development")
        per_kind = protocol["stages"]["development"]["null_sets_per_kind"]
        self.assertTrue(out["complete"])
        self.assertEqual(out["kinds"]["normal"]["confirmation"]["hits"], 1)
        self.assertEqual(out["kinds"]["normal"]["screening_of_the_list"]["hits"], 3)
        self.assertEqual(out["null_together"]["confirmation"]["sets"], per_kind * len(protocol["null_kinds"]))
        self.assertFalse(out["accepted"])  # too few null sets for the acceptance
        self.assertFalse(cal.summary_v1(protocol, rows[1:], "development")["complete"])


class MarketTests(unittest.TestCase):
    def test_markets_are_repeatable_and_kinds_are_checked(self):
        kind = kind_v1({"noise": "crash", "garch": True, "rho": 0.5})
        first, again = calibration_markets_v1(kind, seed=7, bars=300), calibration_markets_v1(kind, seed=7, bars=300)
        self.assertEqual([market.bars.close for market in first], [market.bars.close for market in again])
        self.assertNotEqual(first[0].bars.close, calibration_markets_v1(kind, seed=8, bars=300)[0].bars.close)
        for raw in ({"noise": "cauchy", "garch": False}, {"noise": "normal", "garch": False, "edge": "state"},
                    {"noise": "normal", "garch": False, "strength": 0.1}, {"noise": "normal", "garch": False, "colour": 1}):
            with self.assertRaises(CalibrationMarketsError):
                kind_v1(raw)

    def test_a_stop_or_a_target_finds_no_edge_inside_the_bars_of_a_world_without_one(self):
        # Version 1 let a crash slide through a stop inside its bar: a long with a stop 2 % below gained about 1 basis point a bar.
        for raw in ({"noise": "crash", "garch": True}, {"noise": "t5", "garch": True, "rho": 0.8}, {"noise": "skewed", "garch": True}):
            hold, stopped, aimed = [], [], []
            for market in calibration_markets_v1(kind_v1(raw), seed=11, bars=12_000):
                o, h, low, c = (np.array([float(x) for x in getattr(market.bars, f)]) for f in ("open", "high", "low", "close"))
                before = np.concatenate([[o[0]], c[:-1]])
                stop, target = before * 0.98, before * 1.02
                hold.append(c / before - 1)
                stopped.append(np.where(o <= stop, o / before - 1, np.where(low <= stop, -0.02, c / before - 1)))
                aimed.append(np.where(o >= target, o / before - 1, np.where(h >= target, 0.02, c / before - 1)))
            hold = np.concatenate(hold)
            for other in (np.concatenate(stopped), np.concatenate(aimed)):
                self.assertLess(abs(other.mean() - hold.mean()), 3e-5, raw)  # version 1: about 1e-4 for the crash with its stop
        # Closes are those of version 1; normal bars are unchanged as a whole.
        normal = calibration_markets_v1(kind_v1({"noise": "normal", "garch": True, "rho": 0.8}), seed=5, bars=300)
        digest = sha256(repr([(m.bars.open, m.bars.high, m.bars.low, m.bars.close) for m in normal]).encode()).hexdigest()
        self.assertEqual(digest, NORMAL_BARS_V1)

    def test_the_skewed_returns_of_the_block_test_have_mean_zero(self):
        rng = np.random.default_rng(3)
        for kind in ("crash_0.005", "jackpot_0.005", "partly_invested_crash", "t3"):
            values = np.concatenate([cal.strategy_returns_v1(kind, rng, 2048) for _ in range(200)])
            self.assertLess(abs(values.mean()), 4 * values.std() / np.sqrt(values.size), kind)


if __name__ == "__main__":
    unittest.main()
