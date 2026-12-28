"""The search that goes on by itself, on invented markets."""
import json
import os
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from trade_platform import auto_search_v1 as au
from trade_platform.fixed_rule_trial_v1 import TrialMarketV1
from trade_platform.rule_strategy_engine_v1 import CostAssumptionsV1
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1
from trade_platform.synthetic_markets_v1 import synthetic_market_v1

NOW = datetime(2026, 12, 24, tzinfo=UTC)
COSTS = CostAssumptionsV1(D("0.05"), D(0), D("0.02"), D(0), D(0))


@cache
def markets(persistence=0.25):
    return tuple(TrialMarketV1(f"M{i}", synthetic_market_v1(seed=40 + i, bars=3800, step_seconds=3600, volatility=0.006, drift=0.0, persistence=persistence)) for i in range(3))


@cache
def funded_markets():
    """Prices that drift for ten days the way the funding of those days points to; the next days say nothing about the ones before."""
    from trade_platform.funding_series_v1 import funding_series_v1
    from trade_platform.rule_strategy_engine_v1 import continuous_bars_v1, invented_marks_v1

    out = []
    for i, market in enumerate(markets(0.0)):
        rng, bars, level, rows = np.random.default_rng(i), market.bars, 1.0, []
        ways = rng.choice((-1, 1), size=bars.size // 240 + 2)
        for n in range(bars.size):
            before, level = level, level * (1 + 0.0008 * ways[n // 240])
            values = (bars.open[n] * D(before), bars.high[n] * D(max(before, level)), bars.low[n] * D(min(before, level)), bars.close[n] * D(level))
            rows.append((bars.open_at[n], *(value.quantize(D("0.000001")) for value in values), bars.volume[n]))
        first = bars.open_at[0]
        funding = funding_series_v1([(first + timedelta(hours=8 * k), D("0.0005") * int(ways[min(8 * k // 240, len(ways) - 1)]), D(100), 28_800) for k in range(bars.size // 8 + 1)])
        out.append(TrialMarketV1(market.name, invented_marks_v1(continuous_bars_v1(rows, step_seconds=3600)), funding))
    return tuple(out)


def plan(given=None, **change):
    given = given or markets()
    bars = given[0].bars
    terms = {"synthetic": True, "start": bars.open_at[1700], "stop": bars.close_at[3199], "confirm_start": bars.open_at[3200], "confirm_stop": bars.close_at[-1],
             "confirm_after": 2, "candidates": 3, "confirm_blocks": 32, "alpha": D("0.1"), "costs": COSTS, "cost_stress": D(2), "risk_percent": D(1),
             "minimum_trades": 10, "strategies": 6, "settings": 24, "seed": 3, "draws": 199}
    return au.plan_v1(given, **{**terms, **change})


def run(root, rounds, **change):
    search = au.AutoSearchV1(plan(**change), markets(), root)
    return search, [search.round(lambda: NOW) for _ in range(rounds)]


class MakingTests(unittest.TestCase):
    def test_every_combination_is_one_strategy_with_a_stop_and_the_declared_risk(self):
        import itertools

        choices, made = au._choices(), Counter()
        # Each pair of parts once would hide a fault in a third, so a fixed sample of all combinations is taken.
        for index, values in enumerate(itertools.product(*choices.values())):
            if index % 23:
                continue
            found = au.express_v1(au.GenesV1(*values), risk_percent_of_part=D(3))
            made[found is not None] += 1
            if found is None:
                continue
            document = found.strategy.document
            self.assertIsNotNone(document["exits"]["stop_loss_percent"])
            self.assertEqual(document["sizing"], {"kind": "risk", "risk_percent": "3", "max_fraction": "1"})
            for name, domain in document["parameters"].items():
                if name.endswith("_length"):
                    self.assertLessEqual(max(int(value) for value in domain["values"]), au._LONGEST)
        self.assertGreater(made[True], 300)

    def test_the_pace_stretches_lengths_and_the_second_signal_must_agree(self):
        one = au.express_v1(au.GenesV1("trend", au.NONE_V1, "always", "signal", "long", 1), risk_percent_of_part=D(3)).strategy.document
        eight = au.express_v1(au.GenesV1("trend", "momentum", "always", "signal", "long", 8), risk_percent_of_part=D(3)).strategy.document
        name = next(name for name in one["parameters"] if name.endswith("_length"))
        self.assertEqual([int(value) * 8 for value in one["parameters"][name]["values"]][:2], [int(value) for value in eight["parameters"][name]["values"]][:2])
        self.assertIn("all", eight["long_entry"])
        self.assertIsNone(au.express_v1(au.GenesV1("trend", "trend", "always", "signal", "long", 1), risk_percent_of_part=D(3)))


    def test_funding_parts_need_markets_with_funding(self):
        self.assertFalse({"crowded", "eager"} & set(au._choices(False)["signal"]) or "cheap_to_hold" in au._choices(False)["condition"])
        self.assertTrue({"crowded", "eager", "hour"} <= set(au._choices(True)["signal"]))
        self.assertIsNone(au.express_v1(au.GenesV1("hour", au.NONE_V1, "always", "time", "both", 1), risk_percent_of_part=D(3)))
        long = au.express_v1(au.GenesV1("crowded", au.NONE_V1, "cheap_to_hold", "signal", "both", 2), risk_percent_of_part=D(3)).strategy.document
        self.assertEqual([part["op"] for part in long["long_entry"]["all"]], ["<", "<"])
        self.assertEqual([part["op"] for part in long["short_entry"]["all"]], [">", ">"])

    def test_the_search_finds_an_edge_that_only_the_funding_shows(self):
        given = funded_markets()
        search = au.AutoSearchV1(plan(given), given, Path(self.enterContext(tempfile.TemporaryDirectory())))
        from trade_platform.alpha_discovery_v1 import bars_hash_v1

        self.assertEqual(search.plan.markets[0][1], bars_hash_v1(given[0].bars))  # the plan names the recorded bars
        scores = {}
        for signal in ("eager", "momentum"):
            found = au.express_v1(au.GenesV1(signal, au.NONE_V1, "always", "signal", "both", 1), risk_percent_of_part=D(3))
            scores[signal] = search.bench.search(found, np.full(search.plan.draws, -np.inf))
        self.assertIsNone(scores["eager"].reason)
        fixed = au._fixed(scores["eager"].strategy, scores["eager"].point)
        self.assertGreater(D(search.bench.exact(fixed)["net_return"]), 0)
        self.assertGreater(scores["eager"].score, scores["momentum"].score or 0)


class PlanTests(unittest.TestCase):
    def test_what_a_plan_refuses(self):
        holdout = {"start": UNTOUCHED_HOLDOUT_BOUNDARY_V1 - timedelta(days=9), "stop": UNTOUCHED_HOLDOUT_BOUNDARY_V1 + timedelta(hours=1)}
        for change, code in (({"risk_percent": D(0)}, "plan_out_of_range"), ({"risk_percent": D(40)}, "plan_out_of_range"), ({"cost_stress": D("0.5")}, "plan_out_of_range"),
                             ({"costs": replace(COSTS, long_carry_percent_per_year=D(-1))}, "holding_income_is_not_evidence"),
                             (holdout, "window_reaches_into_the_untouched_holdout")):
            with self.subTest(code=code), self.assertRaises(au.AutoSearchError) as caught:
                plan(**change)
            self.assertEqual(caught.exception.code, code)

    def test_other_markets_or_too_little_past_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            for given, chosen, code in ((markets(0.0), plan(), "markets_are_not_the_planned_ones"),
                                        (markets(), plan(start=markets()[0].bars.open_at[100]), "too_few_bars_before_the_window"),
                                        (markets(), plan(start=markets()[0].bars.open_at[1700] + timedelta(minutes=1)), "window_does_not_fit_the_bars")):
                with self.subTest(code=code), self.assertRaises(au.AutoSearchError) as caught:
                    au.AutoSearchV1(chosen, given, Path(folder))
                self.assertEqual(caught.exception.code, code)

    def test_every_term_changes_the_file(self):
        hashes = {plan(**change).plan_hash for change in ({}, {"seed": 4}, {"minimum_trades": 11}, {"risk_percent": D(2)}, {"cost_stress": D(3)}, {"draws": 299})}
        self.assertEqual(len(hashes), 6)


class RoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        cls.search, cls.reports = run(cls.root, 3)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_every_try_is_counted_and_none_is_made_twice(self):
        last = self.reports[-1]
        self.assertEqual((last["rounds"], last["strategies"], sum(last["outcomes"].values())), (3, 18, 18))
        self.assertEqual(last["settings"], sum(row["settings"] for row in last["last_rounds"]))
        self.assertLessEqual(set(last["outcomes"]), {"LISTED", *au.REASONS_V1})

    def test_the_list_is_ordered_and_holds_no_near_copies(self):
        _, board, _ = self.search.store.state()
        self.assertGreater(len(board), 1)
        scores = [row["score"] for row in board]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for i, row in enumerate(board):
            for other in board[:i]:
                self.assertLessEqual(np.corrcoef(row["line"], other["line"])[0, 1], au.SAME_IDEA_V1)

    def test_a_chance_never_improves_by_searching_on(self):
        seen: dict[str, float] = {}
        for report in self.reports:
            for row in report["board"]:
                self.assertGreaterEqual(row["chance_of_luck"], seen.get(row["strategy_hash"], 0))
                seen[row["strategy_hash"]] = row["chance_of_luck"]

    def test_a_stopped_search_continues_with_the_same_results(self):
        with tempfile.TemporaryDirectory() as folder:
            for _ in range(3):
                _, (report,) = run(Path(folder), 1)
        self.assertEqual(report, self.reports[-1])

    def test_the_exact_figures_belong_to_the_stored_document(self):
        row = next(row for row in self.reports[-1]["board"] if row["result"] is not None)
        fixed = au.parse_rule_strategy_v1(row["document"])
        self.assertEqual(fixed.content_hash, row["strategy_hash"])
        self.assertEqual(self.search.bench.exact(fixed), row["result"])
        growth = D(1)
        for year in row["result"]["years"]:
            growth *= 1 + D(year["net_return"])
        self.assertAlmostEqual(growth - 1, D(row["result"]["net_return"]), 4)
        self.assertAlmostEqual(sum(D(part["net_return"]) for part in row["result"]["markets"]) / 3, D(row["result"]["net_return"]), 5)

    def test_the_fast_and_the_exact_engine_agree_on_the_listed(self):
        from trade_platform.alpha_discovery_v1 import exact_timing_v1
        from trade_platform.rule_strategy_engine_v1 import run_rule_strategy_v1

        _, board, _ = self.search.store.state()
        fixed = au.parse_rule_strategy_v1(board[0]["document"]).resolve({})
        bench, lines = self.search.bench, []
        for market, given, (start, stop) in zip(bench.markets, bench.given, bench.spans, strict=True):
            exact = run_rule_strategy_v1(market.bars, fixed, COSTS, capital=D(1), start=start, stop=stop)
            lines.append(exact_timing_v1(exact, float(fixed.fraction), given, stop - start))
        np.testing.assert_allclose(np.mean(lines, axis=0), board[0]["line"], atol=1e-9)

    def test_a_round_that_fails_leaves_nothing_behind(self):
        with tempfile.TemporaryDirectory() as folder:
            search, (before,) = run(Path(folder), 1)
            state = search.store.state()
            with self.assertRaises(RuntimeError):
                search.round(self.broken)
            self.assertEqual(search.store.history(), {key: before[key] for key in search.store.history()})
            np.testing.assert_array_equal(search.store.state()[2], state[2])

    @staticmethod
    def broken():
        raise RuntimeError

    def test_two_processes_cannot_both_store_one_round(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as folder:
            search, _ = run(Path(folder), 1)
            _, board, maxima = search.store.state()
            with self.assertRaises(sqlite3.IntegrityError):
                search.store.finish(1, NOW, [("x", 1, None, "NO_EDGE")], [], maxima)
            self.assertEqual(search.store.state()[1], board)

    @staticmethod
    def mark(search, keys):
        """Say that these combinations were tried, as a search that ran for days would."""
        with search.store._open() as db:
            db.executemany("INSERT INTO tried (key, round, settings, score, outcome) VALUES (?, 0, 0, NULL, 'NO_EDGE')", [(key,) for key in keys])

    def test_the_end_of_all_combinations_is_said_when_all_were_tried(self):
        with tempfile.TemporaryDirectory() as folder:
            search, _ = run(Path(folder), 1)
            self.mark(search, [genes.key for genes, _ in au._untried(search.plan, search.store.keys().__contains__)])
            while (last := search.round(lambda: NOW)) is not None:
                self.assertTrue(last["complete"])
            report = au.read_report_v1(Path(folder))
        self.assertTrue(report["complete"])
        self.assertEqual((report["rounds"], report["combinations"]), (1, 20_160))
        self.assertTrue(all(row["result"] is not None for row in report["board"]))

    def test_tries_of_a_search_with_other_terms_are_named(self):
        with tempfile.TemporaryDirectory() as folder:
            first, reports = run(Path(folder), 1)
            self.assertEqual(reports[-1]["uncounted_settings"], 0)
            (Path(folder) / "search-damaged.sqlite").write_bytes(b"no database" * 100)
            other = au.AutoSearchV1(plan(seed=99), markets(), Path(folder)).report(NOW)
        self.assertNotEqual(other["plan_hash"], first.plan.plan_hash)
        self.assertEqual((other["settings"], other["uncounted_settings"]), (0, reports[-1]["settings"]))

    def test_draws_that_find_nothing_new_are_not_the_end(self):
        with tempfile.TemporaryDirectory() as folder:
            search, _ = run(Path(folder), 1)
            left = [genes.key for genes, _ in au._untried(search.plan, search.store.keys().__contains__)]
            # Every combination but three that the random draws of the next round happen to miss.
            _, board, _ = search.store.state()
            drawn = set()
            self.assertEqual(list(au._make(search.plan, 2, board, lambda key: drawn.add(key) or True)), [])
            missed = [key for key in left if key not in drawn][:3]
            self.assertEqual(len(missed), 3)
            self.mark(search, set(left) - set(missed))
            self.assertEqual(list(au._make(search.plan, 2, board, search.store.keys().__contains__)), [])  # the draws give up
            report = search.round(lambda: NOW)
            self.assertFalse(report["complete"])
            self.assertEqual(report["rounds"], 2)
            self.assertTrue(set(missed) <= search.store.keys())  # and yet these were made and tried
            while (report := search.round(lambda: NOW)) is not None:
                self.assertTrue(report["complete"])

    def test_evaluations_describe_the_best_and_decide_nothing(self):
        from trade_platform.prop_firm_test_v1 import parse_rulebook_v1

        asked = json.loads((Path(__file__).parents[1] / "scripts" / "ftmo_programs.json").read_text(encoding="utf-8"))
        books = [parse_rulebook_v1(item["rules"], item["source"], reader="test", today=NOW.date()) for item in asked]
        self.assertEqual(len(books), 5)
        with tempfile.TemporaryDirectory() as folder:
            search = au.AutoSearchV1(plan(), markets(), Path(folder), rulebooks=books[:1], days=20, details=1)
            report = search.round(lambda: NOW)
            self.assertEqual([len(row["evaluations"]) for row in report["board"]], [1] + [0] * (len(report["board"]) - 1))
            # Counts of an older simulation are made again, but never before the figures that are still missing.
            with patch("trade_platform.prop_firm_simulation_v1.PROP_FIRM_SIMULATION_VERSION_V1", "newer"), patch.object(search, "details", 100):
                _, board, _ = search.store.state()
                self.assertEqual(search._describe(board), len(board))
                self.assertEqual({row["simulation"] for row in board}, {"newer"})
                self.assertEqual(search._describe(board), 0)
        self.assertEqual([row["strategy_hash"] for row in report["board"]], [row["strategy_hash"] for row in self.reports[0]["board"]])
        found = report["board"][0]["evaluations"][0]
        self.assertEqual(sum(found["counts"].values()), found["first_days"])

    def test_an_evaluation_that_cannot_be_made_does_not_stop_the_search(self):
        refused = au.RuleStrategyEngineError("a_part_of_the_account_was_lost")
        with tempfile.TemporaryDirectory() as folder, patch("trade_platform.fixed_rule_evaluation_v1.evaluate_fixed_rule_v1", side_effect=refused):
            report = au.AutoSearchV1(plan(), markets(), Path(folder), rulebooks=[object()]).round(lambda: NOW)
        self.assertEqual((report["rounds"], report["board"][0]["evaluations"]), (1, []))
        self.assertIsNotNone(report["board"][0]["result"])

    def test_the_route(self):
        app = FastAPI()
        app.include_router(au.auto_search_router_v1(operator=lambda: None))
        app.state.auto_search_root = None
        client = TestClient(app)
        self.assertEqual((client.get("/auto-search").json()["connected"], client.get("/auto-search").json()["report"]), (False, None))
        app.state.auto_search_root = self.root
        self.assertEqual(client.get("/auto-search").json()["report"], json.loads(json.dumps(self.reports[-1])))
        with tempfile.TemporaryDirectory() as folder:
            app.state.auto_search_root = Path(folder)
            self.assertIsNone(client.get("/auto-search").json()["report"])
            self.assertIsNone(client.get("/auto-search").json()["run"])
            au.write_run_v1(Path(folder), "BUDGET_USED", NOW)
            self.assertEqual(client.get("/auto-search").json()["run"]["state"], "BUDGET_USED")
            with self.assertRaises(au.AutoSearchError):
                au.write_run_v1(Path(folder), "FAILED", NOW)
            au.write_run_v1(Path(folder), "WORKING", NOW)  # a program that was killed cannot say so
            self.assertEqual([au.read_run_v1(Path(folder), NOW + wait)["state"] for wait in (timedelta(hours=2), timedelta(hours=2, seconds=1))], ["WORKING", "SILENT"])
            (Path(folder) / au.REPORT_NAME_V1).write_text(json.dumps({**self.reports[-1], "rounds": 99}))
            self.assertEqual((client.get("/auto-search").status_code, client.get("/auto-search").json()["detail"]), (503, "report_was_altered"))


class ScriptTests(unittest.TestCase):
    def outcome(self, rounds, *, minutes="1"):
        """What the program says about its end when its rounds go like this."""
        import runpy
        import signal
        from contextlib import redirect_stdout
        from io import StringIO
        from types import SimpleNamespace

        script, before = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "auto_search.py")), signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, before)
        answers = iter(rounds)

        def answer(_now):
            found = next(answers)
            if isinstance(found, BaseException):
                raise found
            return found

        scope = script["main"].__globals__
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), patch.dict(scope, {
                "prices": lambda *_: markets(), "plan_v1": lambda *_, **__: plan(), "AutoSearchV1": lambda *_, **__: SimpleNamespace(round=answer, store=None),
                "registered": lambda *_: (lambda store: None, lambda plan: None), "default_registry_v1": lambda *_: None}):
            code = scope["main"](["--root", folder, "--minutes", minutes])
            said = au.read_run_v1(Path(folder), datetime.now(UTC))
        self.assertIn(said["state"], au.RUN_STATES_V1)
        return code, said["state"], said["problem"]

    def test_the_end_of_a_run_has_its_own_name(self):
        done = {"rounds": 1, "strategies": 1, "settings": 1, "board": []}
        self.assertEqual(self.outcome([done, None]), (0, "EXHAUSTED", None))
        self.assertEqual(self.outcome([], minutes="0"), (0, "BUDGET_USED", None))
        self.assertEqual(self.outcome([done, KeyboardInterrupt()]), (0, "STOPPED", None))
        self.assertEqual(self.outcome([done, KeyError("x")]), (1, "FAILED", "KeyError"))
        self.assertEqual(self.outcome([au.AutoSearchError("x")]), (1, "FAILED", "AutoSearchError"))

    def test_the_search_and_its_confirmation_are_recorded_in_the_shared_register(self):
        import runpy

        from trade_platform.research_registry_v1 import ResearchRegistryV1

        registered = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "auto_search.py"))["registered"]
        named = tuple(replace(market, name=name) for market, name in zip(markets(), ("BTCUSDT", "ETHUSDT", "SOLUSDT"), strict=True))
        given = plan()
        with tempfile.TemporaryDirectory() as folder:
            known = ResearchRegistryV1(Path(folder) / "known.sqlite", now=datetime(2000, 1, 1, tzinfo=UTC))  # invented prices of 2010
            counted, open_confirmation = registered(known, given, named, lambda: NOW)
            counted(SimpleNamespace(rounds=lambda: [(1, 96), (2, 96)]))
            counted(SimpleNamespace(rounds=lambda: [(1, 96), (2, 96), (3, 90)]))  # a round is counted once
            self.assertEqual(open_confirmation(given), 1)
            self.assertEqual(open_confirmation(given), 1)  # again after a crash: the same use
            other = au.plan_v1(named, **{**{name: getattr(given, name) for name in au.SearchPlanV1.__dataclass_fields__ if name != "markets"}, "seed": 99})
            self.assertEqual(registered(known, other, named, lambda: NOW)[1](other), 2)  # the second confirmation on this time: a stricter level
            uses = known.uses()
            fresh = ResearchRegistryV1(Path(folder) / "fresh.sqlite", now=NOW)
            self.assertIsNone(registered(fresh, given, named, lambda: NOW)[1](given))  # an unknown history gives no level
        self.assertEqual({(row["purpose"], row["evaluations"]) for row in uses if row["experiment"] == given.plan_hash},
                         {("SEARCHED", 282), ("CONFIRMED", None)})
        self.assertEqual(len(uses), 12)

    def test_the_terms_of_the_owners_search(self):
        import runpy

        script = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "auto_search.py"))
        terms = script["TERMS"]
        self.assertEqual((terms["risk_percent"], terms["stop"], terms["confirm_stop"], script["LAST_MONTH"].isoformat()),
                         (D(1), datetime(2023, 5, 1, tzinfo=UTC), datetime(2024, 8, 22, tzinfo=UTC), "2024-08-01"))
        self.assertEqual([name for name, _ in script["MARKETS"]], ["BTCUSDT", "ETHUSDT", "SOLUSDT"])


class IdentityTests(unittest.TestCase):
    """A-4: the identity holds the parts, the engine and the judgement, not only their version words."""

    def setUp(self):
        self.base = plan().plan_hash

    def changed(self, target, name, value, *, space=False):
        """Each recount of the parts takes some seconds, so it is made only where a part changes."""
        clear = [au.probes_v1, *([au.search_space_v1] if space else [])]
        try:
            with patch.object(target, name, value):
                for cached in clear:
                    cached.cache_clear()
                return plan().plan_hash
        finally:
            for cached in clear:
                cached.cache_clear()

    def test_a_changed_part_rule_or_range_changes_the_identity(self):
        from trade_platform import alpha_hypotheses_v1 as library

        part = library.SIGNALS_V1["trend"]
        name = next(iter(part.parameters))
        wider = replace(part, parameters={**part.parameters, name: {**part.parameters[name], "values": [*part.parameters[name]["values"], "999"]}})
        hashes = {self.base,
                  self.changed(library, "SIGNALS_V1", {**library.SIGNALS_V1, "trend": wider}, space=True),
                  self.changed(au, "STOPS_V1", ("2", "3", "5", "8"), space=True),
                  self.changed(au, "_COOLDOWN", "12", space=True)}
        self.assertEqual(len(hashes), 4)
        self.assertEqual(plan().plan_hash, self.base)  # nothing stays changed

    def test_a_changed_engine_kernel_drawing_or_test_changes_the_identity(self):
        from trade_platform import rule_strategy_kernel_v1 as kernel
        from trade_platform import search_statistics_v1 as statistics

        original_run, original_points, original_score = au.run_rule_strategy_v1, kernel.RuleKernelV1.evaluate_points, statistics.block_score_v1

        def dearer(bars, strategy, costs, **rest):  # the same version word, other costs charged
            return original_run(bars, strategy, replace(costs, fee_percent=costs.fee_percent * 2), **rest)

        def fewer(self, strategy, indices, costs, **rest):
            return original_points(self, strategy, indices, replace(costs, slippage_percent=costs.slippage_percent + D("0.01")), **rest)

        hashes = {self.base,
                  self.changed(au, "run_rule_strategy_v1", dearer),
                  self.changed(kernel.RuleKernelV1, "evaluate_points", fewer),
                  self.changed(statistics, "block_score_v1", lambda sums: original_score(sums) * 1.01),
                  self.changed(au, "MUTATE_EVERY_V1", 3),
                  self.changed(au, "SAMPLE_FACTOR_V1", 9)}
        self.assertEqual(len(hashes), 6)

    def test_the_probes_see_trades_and_equal_input_in_another_order_is_the_same_identity(self):
        probes = au.probes_v1()
        self.assertEqual(set(probes), {"generation", "settings", "engine", "kernel", "statistics", "judgement"})
        terms = {name: getattr(plan(), name) for name in au.SearchPlanV1.__dataclass_fields__ if name != "markets"}
        backwards = dict(reversed(list(terms.items())))
        self.assertEqual(au.plan_v1(markets(), **terms).plan_hash, au.plan_v1(markets(), **backwards).plan_hash)
        self.assertEqual(au.plan_v1(markets(), **{**terms, "risk_percent": D("1.0")}).plan_hash, au.plan_v1(markets(), **terms).plan_hash)
        payload = plan().payload()
        self.assertEqual(payload["identity"], au.PLAN_IDENTITY_V2)
        self.assertEqual(payload["space"]["combinations"], 20_160)  # markets without funding
        self.assertGreater(payload["space"]["strategies"], 5_000)
        found = au.express_v1(au.GenesV1("trend", au.NONE_V1, "always", "signal", "both", 1), risk_percent_of_part=D(3)).strategy
        from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1

        reordered = parse_rule_strategy_v1(json.loads(json.dumps(dict(reversed(list(found.canonical_document().items()))))))
        self.assertEqual(reordered.content_hash, found.content_hash)

    def test_the_probe_strategies_use_every_part_and_trade(self):
        import numpy as np

        from trade_platform.alpha_discovery_v1 import bars_hash_v1
        from trade_platform.rule_strategy_kernel_v1 import RuleKernelV1

        genes, choices = au.probe_genes_v1(), au._choices()
        for name in ("signal", "condition", "exit", "direction"):
            self.assertEqual({getattr(one, name) for one in genes}, set(choices[name]), name)
        signals, conditions = au._parts(True)
        used = {feature["kind"] for part in (*signals.values(), *conditions.values()) for feature in part.features.values()}
        bars, probe_markets = au._probe_markets()
        given = au.SearchPlanV1(tuple((m.name, bars_hash_v1(m.bars), m.funding.content_hash) for m in probe_markets), True, bars.open_at[au.PROBE_START_V1],
                                bars.close_at[-1], bars.close_at[-1] + timedelta(hours=1), bars.close_at[-1] + timedelta(hours=2), 1, 1, 8, D("0.1"),
                                COSTS, D(2), D("0.5"), 2, 4, 6, 1, 99)
        bench = au._Bench(given, probe_markets)
        kernel, (start, stop), kinds = RuleKernelV1(bench.markets[0].bars), bench.spans[0], set()
        for one in genes:
            found = au.express_v1(one, risk_percent_of_part=D(1))
            kinds |= {feature["kind"] for feature in found.strategy.canonical_document()["features"].values()}
            result = kernel.evaluate_points(found.strategy, au.settings_of_v1(given, found.strategy), COSTS, start=start, stop=stop, blocks=8,
                                            funding=bench.markets[0].funding)
            self.assertGreaterEqual(int(np.max(result.trades)), 2, one.key)
        self.assertEqual(kinds, used)

    def test_a_changed_judgement_or_a_feature_one_bar_late_changes_the_identity(self):
        import numpy as np

        from trade_platform import alpha_discovery_v1 as discovery
        from trade_platform import rule_strategy_kernel_v1 as kernel

        original_feature, original_costs, original_exact = kernel._run_feature, discovery.scaled_costs_v1, au._Bench.exact

        def late(kind, *rest):  # a look-ahead or alignment slip of one bar
            out = original_feature(kind, *rest)
            return np.concatenate([[np.nan], out[:-1]]) if kind == "funding_percent_per_year" else out

        def shallower(self, fixed):
            return {**original_exact(self, fixed), "max_drawdown": "0.000000"}

        hashes = {self.base,
                  self.changed(kernel, "_run_feature", late),
                  self.changed(au, "SAME_IDEA_V1", 0.5),
                  self.changed(discovery, "scaled_costs_v1", lambda costs, factor: original_costs(costs, factor * 10)),
                  self.changed(au._Bench, "exact", shallower)}
        self.assertEqual(len(hashes), 5)

    def test_one_instant_in_another_zone_is_the_same_plan(self):
        from zoneinfo import ZoneInfo

        given = plan()
        berlin = replace(given, start=given.start.astimezone(ZoneInfo("Europe/Berlin")), stop=given.stop.astimezone(ZoneInfo("Europe/Berlin")))
        self.assertEqual(berlin.plan_hash, given.plan_hash)
        self.assertNotEqual(berlin.legacy_plan_hash_v1, given.legacy_plan_hash_v1)  # the first plans are recognised as they were written

    def test_a_file_of_another_plan_is_refused_and_a_first_plan_is_named(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            search, _ = run(root, 1)
            with closing(sqlite3.connect(search.store.path)) as db, db:
                db.execute("UPDATE plan SET document = replace(document, '\"seed\": 3', '\"seed\": 4')")
            with self.assertRaises(au.AutoSearchError) as caught:
                au.AutoSearchStoreV1(root, search.plan)
            self.assertEqual(caught.exception.code, "plan_conflict")
            # A file of the first plans: version words only. It is listed with its tries, never resumed.
            old = plan(seed=7)
            with closing(sqlite3.connect(root / f"search-{old.legacy_plan_hash_v1[:16]}.sqlite")) as db, db:
                db.execute("CREATE TABLE plan (plan_hash TEXT PRIMARY KEY, document TEXT NOT NULL)")
                db.execute("CREATE TABLE round (number INTEGER PRIMARY KEY, finished_at TEXT NOT NULL, strategies INTEGER NOT NULL, settings INTEGER NOT NULL, listed INTEGER NOT NULL)")
                db.execute("INSERT INTO plan VALUES (?, ?)", (old.legacy_plan_hash_v1, json.dumps(old.legacy_payload_v1(), sort_keys=True)))
                db.execute("INSERT INTO round VALUES (1, '2026-12-24T00:00:00+00:00', 16, 1536, 3)")
            # A file of the whole identity before the confirmation (auto-search-plan-v2): listed as such, never resumed.
            with closing(sqlite3.connect(root / "search-1111111111111111.sqlite")) as db, db:
                db.execute("CREATE TABLE plan (plan_hash TEXT PRIMARY KEY, document TEXT NOT NULL)")
                db.execute("CREATE TABLE round (number INTEGER PRIMARY KEY, finished_at TEXT NOT NULL, strategies INTEGER NOT NULL, settings INTEGER NOT NULL, listed INTEGER NOT NULL)")
                db.execute("INSERT INTO plan VALUES (?, ?)", ("1" * 64, json.dumps({**old.payload(), "identity": au.PLAN_IDENTITY_UNCONFIRMED}, sort_keys=True)))
            listed = {row["file"]: row for row in au.searches_in_folder_v1(root)}
            with closing(sqlite3.connect(root / "search-0000000000000000.sqlite")) as db, db:  # a plan that is no document
                db.execute("CREATE TABLE plan (plan_hash TEXT PRIMARY KEY, document TEXT NOT NULL)")
                db.execute("INSERT INTO plan VALUES ('x', '[1, 2]')")
            here = Path.cwd()
            try:  # a folder given relative to the working one
                os.chdir(root.parent)
                relative = {row["file"]: row["identity"] for row in au.searches_in_folder_v1(Path(root.name))}
            finally:
                os.chdir(here)
            fresh = au.AutoSearchV1(plan(seed=8), markets(), root).report(NOW)
        legacy = listed[f"search-{old.legacy_plan_hash_v1[:16]}.sqlite"]
        self.assertEqual((legacy["identity"], legacy["settings"], legacy["strategies"]), ("INCOMPLETE_V1", 1536, 16))
        self.assertEqual(listed[search.store.path.name]["identity"], "COMPLETE_V2")
        self.assertEqual(listed["search-1111111111111111.sqlite"]["identity"], "COMPLETE_UNCONFIRMED")
        self.assertEqual(relative, {**{name: row["identity"] for name, row in listed.items()}, "search-0000000000000000.sqlite": "UNREADABLE"})
        self.assertEqual(old.legacy_payload_v1()["versions"][0], au.AUTO_SEARCH_VERSION_V1)
        self.assertNotEqual(old.legacy_plan_hash_v1, old.plan_hash)
        self.assertGreaterEqual(fresh["uncounted_settings"], 1536)
        self.assertIn("INCOMPLETE_V1", {row["identity"] for row in fresh["other_searches"]})


class ConfirmationTests(unittest.TestCase):
    """A-11: the best of the list are tested once on time the search never read."""

    def test_the_confirmation_is_made_once_after_its_round_and_says_what_it_may(self):
        with tempfile.TemporaryDirectory() as folder:
            search, reports = run(Path(folder), 3)
            first = reports[0]["confirmation"]
            done = reports[1]["confirmation"]
            again = search.confirm(NOW + timedelta(days=1))
            with self.assertRaises(au.AutoSearchError) as caught:
                search.store.confirm({"verdict": "NOT_BETTER_THAN_LUCK"})
        self.assertEqual(first["verdict"], "PENDING")
        self.assertEqual(done, reports[2]["confirmation"])
        self.assertEqual(again, done)
        self.assertEqual(caught.exception.code, "confirmation_already_made")
        # Without a register of earlier research nobody knows the time was unused: no level, no pass, but the test is shown.
        self.assertEqual((done["verdict"], done["level"], done["use_of_the_time"]), ("WINDOW_NOT_INDEPENDENT", None, None))
        self.assertEqual(len(done["candidates"]), 3)
        self.assertTrue(all(0 < row["adjusted_p_value"] <= 1 and not row["passes"] for row in done["candidates"]))
        self.assertEqual(done["family_p_value"], min(row["adjusted_p_value"] for row in done["candidates"]))
        self.assertFalse(reports[2]["screening"]["calibrated"])

    def test_a_known_first_use_gets_its_level_and_the_search_never_reads_the_confirmation_time(self):
        uses = []
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            search = au.AutoSearchV1(plan(), markets(), Path(one), open_confirmation=lambda p: uses.append(p.plan_hash) or 1)
            reports = [search.round(lambda: NOW) for _ in range(2)]
            # Other prices in the confirmation time only: the search must find exactly the same.
            other = tuple(replace(m, bars=_spliced(m.bars, markets(0.0)[i].bars, 3200)) for i, m in enumerate(markets()))
            changed = au.AutoSearchV1(plan(other), other, Path(two), open_confirmation=lambda p: 1)
            again = [changed.round(lambda: NOW) for _ in range(2)]
        done = reports[1]["confirmation"]
        self.assertEqual(uses, [search.plan.plan_hash])
        self.assertEqual(done["level"], 0.1 / 2)
        self.assertIn(done["verdict"], {"PASSED_LEVEL", "NOT_BETTER_THAN_LUCK"})
        self.assertEqual([row["score"] for row in reports[1]["board"]], [row["score"] for row in again[1]["board"]])
        self.assertEqual([row["chance_of_luck"] for row in reports[1]["board"]], [row["chance_of_luck"] for row in again[1]["board"]])
        self.assertNotEqual(done["candidates"], again[1]["confirmation"]["candidates"])

    def test_the_market_mean_of_the_confirmation_comes_from_the_search_time(self):
        # Other prices in the confirmation time only: the confirmation changes, the search time it takes the mean from does not.
        with tempfile.TemporaryDirectory() as one:
            search = au.AutoSearchV1(plan(), markets(), Path(one), open_confirmation=lambda p: 1)
            done = [search.round(lambda: NOW) for _ in range(2)][1]["confirmation"]
        self.assertTrue(all(row["t_value"] is None or abs(row["t_value"]) < 50 for row in done["candidates"]))
        with patch("trade_platform.search_statistics_v1.TwoWindowMaxTestV1.adjusted_p_values", autospec=True,
                        side_effect=lambda self, returns, exposure, earlier, bars: np.ones(returns.shape[1])) as called, \
                tempfile.TemporaryDirectory() as two:
            search = au.AutoSearchV1(plan(), markets(), Path(two), open_confirmation=lambda p: 1)
            [search.round(lambda: NOW) for _ in range(2)]
        _, returns, exposure, earlier, bars = called.call_args.args
        self.assertEqual(bars, search.bench.spans[0][1] - search.bench.spans[0][0])  # the search time, not the confirmation's
        self.assertEqual(earlier.shape, (len(markets()), search.plan.confirm_blocks))
        self.assertEqual(exposure.shape, (len(markets()), *returns.shape))

    def test_only_a_candidate_with_enough_to_judge_can_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            search = au.AutoSearchV1(plan(), markets(), Path(folder), open_confirmation=lambda p: 1)
            done = [search.round(lambda: NOW) for _ in range(2)][1]["confirmation"]
        self.assertTrue(done["candidates"])
        for row in done["candidates"]:
            enough = row["trades"] >= search.plan.minimum_trades and row["active_blocks"] * au.CONFIRM_ACTIVE_SHARE_V1 >= search.plan.confirm_blocks
            self.assertEqual(row["judgeable"], enough)
            self.assertTrue(row["judgeable"] or not row["passes"])
            self.assertLessEqual(row["active_blocks"], search.plan.confirm_blocks)

    def test_a_short_position_counts_as_active_and_the_judged_p_value_is_kept(self):
        # Block sums of the exposure are signed: a rule that only sells short is in the market as much as one that only buys.
        only_short, opposite = -np.ones((3, 8)), np.vstack([np.ones(8), -np.ones(8), np.zeros(8)])
        sometimes = np.zeros((3, 8))
        sometimes[1, :2] = -0.5
        self.assertEqual([au.active_blocks_v1(x) for x in (only_short, opposite, sometimes, np.zeros((3, 8)))], [8, 8, 2, 0])
        with tempfile.TemporaryDirectory() as folder:
            search = au.AutoSearchV1(plan(), markets(), Path(folder), open_confirmation=lambda p: 1)
            done = [search.round(lambda: NOW) for _ in range(2)][1]["confirmation"]
        judged = [row["adjusted_p_value"] for row in done["candidates"] if row["judgeable"]]
        self.assertEqual(done["judged_p_value"], min(judged, default=None))

    def test_a_confirmation_that_does_not_follow_the_search_is_refused(self):
        bars = markets()[0].bars
        for change in ({"confirm_start": bars.open_at[3100]}, {"confirm_stop": bars.open_at[3200]}):
            with self.subTest(change=change), self.assertRaises(au.AutoSearchError) as caught:
                plan(**change)
            self.assertEqual(caught.exception.code, "confirmation_must_follow_the_search")
        with self.assertRaises(au.AutoSearchError):
            plan(candidates=0)


def _spliced(bars, other, at):
    """``bars`` up to ``at``, then the moves of ``other`` from the last close on."""
    from trade_platform.rule_strategy_engine_v1 import continuous_bars_v1

    rows, scale = [], bars.close[at - 1] / other.close[at - 1]
    for n in range(bars.size):
        if n < at:
            rows.append((bars.open_at[n], bars.open[n], bars.high[n], bars.low[n], bars.close[n], bars.volume[n]))
        else:
            rows.append((bars.open_at[n], *((value * scale).quantize(D("0.00000001")) for value in (other.open[n], other.high[n], other.low[n], other.close[n])), other.volume[n]))
    return continuous_bars_v1(rows, step_seconds=3600)


if __name__ == "__main__":
    unittest.main()
