"""Discovery campaigns on invented markets: identity, resuming, honest counting, locked windows, silence and discovery."""

from __future__ import annotations

import dataclasses
import importlib.util
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

from trade_platform.alpha_hypotheses_v1 import compose_v1, library_v1
from trade_platform.rule_strategy_engine_v1 import (
    BarSeriesV1,
    CostAssumptionsV1,
    continuous_bars_v1,
)
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1

HAS_ANALYTICS = importlib.util.find_spec("numba") is not None and importlib.util.find_spec("numpy") is not None
if HAS_ANALYTICS:
    import numpy as np

    from trade_platform import alpha_discovery_v1 as discovery
    from trade_platform.alpha_discovery_v1 import (
        AlphaDiscoveryError,
        CampaignV1,
        DiscoveryLedgerV1,
        GatesV1,
        bars_hash_v1,
        level_v1,
        neighbours_v1,
        run_campaign_v1,
        variant_indices_v1,
    )
    from trade_platform.synthetic_markets_v1 import synthetic_market_v1

NOW = datetime(2026, 6, 1, tzinfo=UTC)


class LibraryTests(unittest.TestCase):
    def test_every_hypothesis_is_a_distinct_strategy_with_a_reason(self) -> None:
        library = library_v1()
        self.assertGreater(len(library), 300)
        self.assertEqual(len({item.strategy.content_hash for item in library}), len(library))
        self.assertTrue(all(item.reason and item.strategy.name == item.key for item in library))

    def test_parts_that_make_no_strategy_are_left_out(self) -> None:
        self.assertIsNone(compose_v1("pullback", "always", "signal", "short"))  # no short side is defined
        self.assertIsNone(compose_v1("weekday", "always", "signal", "long"))  # nothing would close it
        self.assertIsNotNone(compose_v1("weekday", "always", "time", "long"))


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class CampaignTests(unittest.TestCase):
    bars: BarSeriesV1
    edge: BarSeriesV1

    @classmethod
    def setUpClass(cls) -> None:
        cls.bars = synthetic_market_v1(seed=3, bars=2_400)
        cls.edge = synthetic_market_v1(seed=3, bars=2_400, persistence=0.35)

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "ledger.sqlite"

    def campaign(self, bars: BarSeriesV1, **changes: Any) -> CampaignV1:
        base = CampaignV1(
            market="SYNTHETIC-1", synthetic=True, bars_hash=bars_hash_v1(bars),
            hypotheses=library_v1(["trend", "momentum", "reversion"], ["always"], ["signal"], ["long", "both"]),
            costs=CostAssumptionsV1(*map(Decimal, ("0.05", "0.01", "0.02", "0", "0"))),
            gates=GatesV1(alpha=0.1, minimum_trades=20, maximum_overfit=0.5, minimum_neighbours=0.5, cost_stress=Decimal(2)),
            search_start=260, search_stop=1_700, validation_start=1_700, validation_stop=2_400, variants_per_hypothesis=200,
            seed=1, draws=199, folds=3, incomplete_bars=0)
        return dataclasses.replace(base, **changes)

    def run_it(self, bars: BarSeriesV1, campaign: CampaignV1, path: Path | None = None, **options: Any) -> dict[str, Any]:
        report = run_campaign_v1(bars, campaign, DiscoveryLedgerV1(path or self.path), now=NOW, **options)
        assert report is not None
        return report

    def test_silent_without_an_edge(self) -> None:
        report = self.run_it(self.bars, self.campaign(self.bars))
        self.assertEqual((report["candidates"], report["validation"]), (0, {"opened": False}))
        self.assertEqual((report["authority"], report["promotable"], report["data"]), ("RESEARCH_ONLY", False, "SYNTHETIC"))
        self.assertTrue(all(result["reasons"] for result in report["results"]))
        self.assertEqual(len(report["results"]), 6)  # rejections are kept

    def test_a_planted_edge_is_found_and_confirmed(self) -> None:
        report = self.run_it(self.edge, self.campaign(self.edge))
        self.assertGreaterEqual(report["candidates"], 1)
        best = report["results"][0]
        self.assertEqual(best["verdict"], "CANDIDATE")
        self.assertGreater(best["validation"]["net_return"], 0)
        self.assertLessEqual(best["validation"]["p_value"], report["validation"]["level"])
        self.assertFalse(report["promotable"])

    def test_a_stopped_campaign_continues_to_the_same_report(self) -> None:
        campaign = self.campaign(self.edge)
        whole = self.run_it(self.edge, campaign)
        other = self.path.with_name("other.sqlite")
        ledger = DiscoveryLedgerV1(other)
        for _ in range(2):
            self.assertIsNone(run_campaign_v1(self.edge, campaign, ledger, now=NOW, stop_after_chunks=2))
        self.assertEqual(len(ledger.finished_chunks(campaign)), 4)
        self.assertEqual(self.run_it(self.edge, campaign, other, workers=2), whole)

    def test_a_replay_spends_nothing(self) -> None:
        campaign = self.campaign(self.bars)
        first = self.run_it(self.bars, campaign)
        self.assertEqual(self.run_it(self.bars, campaign), first)
        self.assertEqual(first["search"]["use_of_this_window"], 1)

    def test_asking_again_lowers_the_level(self) -> None:
        self.run_it(self.bars, self.campaign(self.bars))
        second = self.run_it(self.bars, self.campaign(self.bars, seed=2))
        self.assertEqual(second["search"]["use_of_this_window"], 2)
        self.assertAlmostEqual(second["search"]["level"], 0.1 / 6)
        apart = self.run_it(self.bars, self.campaign(self.bars, market="SYNTHETIC-2"))
        self.assertEqual(apart["search"]["use_of_this_window"], 1)
        self.assertLess(sum(level_v1(0.1, k) for k in range(1, 5_000)), 0.1)

    def test_what_was_searched_cannot_validate(self) -> None:
        # The first campaign searches the bars on which the second one wants to validate.
        earlier = self.campaign(self.edge, search_start=1_700, search_stop=2_000, validation_start=2_000, validation_stop=2_400)
        self.run_it(self.edge, earlier)
        with self.assertRaisesRegex(AlphaDiscoveryError, "searched_by_another"):
            self.run_it(self.edge, self.campaign(self.edge, market=" synthetic-1"))  # another spelling is the same market
        # The same when the other campaign comes in between.
        late, ledger = self.campaign(self.edge), DiscoveryLedgerV1(self.path.with_name("late.sqlite"))
        self.assertIsNone(run_campaign_v1(self.edge, late, ledger, now=NOW, stop_after_chunks=1))
        run_campaign_v1(self.edge, earlier, ledger, now=NOW)
        finished = ledger.open_window(late, "SEARCH", self.edge.open_at[260], self.edge.close_at[1_699], NOW)
        self.assertEqual((finished.ordinal, finished.campaigns), (1, 1))  # what it was when the window was opened
        with patch.object(ledger, "use_of_window", side_effect=[dataclasses.replace(finished, searched=False), finished,
                                                                dataclasses.replace(finished, searched=True)]):
            report = run_campaign_v1(self.edge, late, ledger, now=NOW)
        assert report is not None
        self.assertEqual((report["candidates"], report["validation"]), (0, {"opened": False}))
        self.assertIn("VALIDATION_WINDOW_WAS_SEARCHED", {reason for result in report["results"] for reason in result["reasons"]})

    def test_a_window_validated_before_validates_again_at_a_lower_level(self) -> None:
        first = self.run_it(self.edge, self.campaign(self.edge))
        second = self.run_it(self.edge, self.campaign(self.edge, seed=2))
        self.assertEqual([r["validation"]["use_of_this_window"] for r in (first, second)], [1, 2])
        self.assertEqual(second["search"]["campaigns_on_this_market"], 2)

    def test_a_test_too_coarse_for_its_level_does_not_start(self) -> None:
        with self.assertRaisesRegex(AlphaDiscoveryError, "too_few_draws"):
            self.run_it(self.bars, self.campaign(self.bars, gates=dataclasses.replace(self.campaign(self.bars).gates, alpha=0.005)))
        self.assertEqual(DiscoveryLedgerV1(self.path).reports(), [])

    def test_holding_income_is_refused_as_evidence(self) -> None:
        for income in (("-1", "0"), ("0", "-1")):
            costs = CostAssumptionsV1(*map(Decimal, ("0.05", "0.01", "0.02", *income)))
            with self.assertRaisesRegex(AlphaDiscoveryError, "holding_income"):
                self.run_it(self.bars, self.campaign(self.bars, costs=costs))

    def test_a_gate_that_cannot_be_calculated_is_not_passed(self) -> None:
        found = self.run_it(self.edge, self.campaign(self.edge))["results"][0]
        item = next(h for h in self.campaign(self.edge).hypotheses if h.key == found["hypothesis"])
        document = {**item.strategy.document, "parameters": {
            name: {**domain, "values": [found["parameters"][name]]} for name, domain in item.strategy.document["parameters"].items()}}
        single = dataclasses.replace(item, strategy=parse_rule_strategy_v1(document))
        only = self.campaign(self.edge, hypotheses=(single,))
        report = self.run_it(self.edge, only, self.path.with_name("one.sqlite"))
        self.assertLessEqual({"NEIGHBOURS_NOT_TESTABLE", "OVERFITTING_NOT_TESTABLE"}, set(report["results"][0]["reasons"]))
        gates = dataclasses.replace(only.gates, minimum_neighbours=0, maximum_overfit=1)  # declared as not required
        report = self.run_it(self.edge, dataclasses.replace(only, gates=gates), self.path.with_name("two.sqlite"))
        self.assertEqual(report["results"][0]["verdict"], "CANDIDATE")

    def test_the_search_does_not_depend_on_later_bars(self) -> None:
        rows = [list(row) for row in zip(self.edge.open_at, self.edge.open, self.edge.high, self.edge.low, self.edge.close,
                                         self.edge.volume, strict=True)]
        changed = continuous_bars_v1([(r[0], *((v * 2 for v in r[1:]) if i >= 1_700 else r[1:])) for i, r in enumerate(rows)],
                                     step_seconds=86_400)
        a = self.run_it(self.edge, self.campaign(self.edge))
        b = self.run_it(changed, self.campaign(changed), self.path.with_name("b.sqlite"))
        self.assertEqual(a["search"], b["search"])

    def test_variants_are_a_seeded_sample_without_repetition(self) -> None:
        item = compose_v1("pullback", "calm", "stop", "long")
        assert item is not None
        campaign = self.campaign(self.bars, hypotheses=(item,), variants_per_hypothesis=500)
        indices = variant_indices_v1(campaign, item)
        self.assertEqual((len(indices), len(set(indices.tolist()))), (500, 500))
        np.testing.assert_array_equal(indices, variant_indices_v1(campaign, item))
        self.assertFalse(np.array_equal(indices, variant_indices_v1(dataclasses.replace(campaign, seed=2), item)))
        for near in neighbours_v1(item, int(indices[0])):
            point, other = item.strategy.point_at(int(indices[0])), item.strategy.point_at(int(near))
            self.assertEqual(sum(point[name] != other[name] for name in point), 1)

    def test_a_tiny_budget_still_draws_admissible_variants(self) -> None:
        # Two averages with fast < slow: many points are inadmissible, and one draw must not land on one of them.
        campaign = self.campaign(self.bars, variants_per_hypothesis=1)
        report = self.run_it(self.bars, campaign)
        self.assertEqual({result["variants_tried"] for result in report["results"]}, {1})

    def test_a_planned_chunk_without_admissible_variants_is_neutral(self) -> None:
        campaign = self.campaign(self.bars, hypotheses=(self.campaign(self.bars).hypotheses[0],))
        whole = self.run_it(self.bars, campaign)
        item = campaign.hypotheses[0]
        self.assertGreater(min(item.strategy.cardinality, 200), variant_indices_v1(campaign, item).size - 1)
        with patch.object(discovery, "CHUNK_V1", 200 // 3):  # the last planned chunk may be empty
            searcher = discovery._Searcher(self.bars, campaign)
            self.assertIsInstance(searcher.chunk(0, 99), bytes)
        self.assertEqual(whole["search"]["variants_tried"], variant_indices_v1(campaign, item).size)

    def test_refusals(self) -> None:
        with self.assertRaises(AlphaDiscoveryError):
            self.run_it(self.edge, self.campaign(self.bars))  # other bars than declared
        for change in ({"validation_start": 1_600}, {"search_start": 1_690}, {"validation_stop": 2_401}, {"hypotheses": ()},
                       {"market": " "}):
            with self.assertRaises(AlphaDiscoveryError, msg=str(change)):
                self.run_it(self.bars, self.campaign(self.bars, **change))
        with self.assertRaises(AlphaDiscoveryError):
            GatesV1(alpha=0, minimum_trades=20, maximum_overfit=0.5, minimum_neighbours=0.5, cost_stress=Decimal(2))

    def test_the_holdout_stays_closed(self) -> None:
        shift = discovery.UNTOUCHED_HOLDOUT_BOUNDARY_V1 - self.bars.close_at[-2]
        late = continuous_bars_v1([(at + shift, *values) for at, *values in zip(
            self.bars.open_at, self.bars.open, self.bars.high, self.bars.low, self.bars.close, self.bars.volume, strict=True)],
            step_seconds=86_400)
        self.assertEqual(late.close_at[-1], discovery.UNTOUCHED_HOLDOUT_BOUNDARY_V1 + timedelta(days=1))
        with self.assertRaisesRegex(AlphaDiscoveryError, "holdout"):
            self.run_it(late, self.campaign(late))
        self.run_it(late, self.campaign(late, validation_stop=2_399))


if __name__ == "__main__":
    unittest.main()


@dataclasses.dataclass(frozen=True)
class _Entry:
    market: str
    campaign_hash: str

    def payload(self) -> dict[str, Any]:
        return {"market": self.market}


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class SharedRegisterTests(unittest.TestCase):
    """A-3: ledgers in different files count each other's uses through one register, and an unknown history is not unused."""

    def test_ledgers_in_other_files_see_each_other(self) -> None:
        from trade_platform.alpha_discovery_v1 import AlphaDiscoveryError, DiscoveryLedgerV1
        from trade_platform.research_registry_v1 import ResearchRegistryV1, UseV1

        now, day = datetime(2029, 6, 1, tzinfo=UTC), lambda text: datetime.fromisoformat(text).replace(tzinfo=UTC)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            registry = ResearchRegistryV1(root / "registry.sqlite", now=datetime(2027, 1, 1, tzinfo=UTC))
            first = DiscoveryLedgerV1(root / "first.sqlite", registry=registry)
            second = DiscoveryLedgerV1(root / "second.sqlite", registry=registry, kind="fixed-rule-trial-v1")
            a, b, c = _Entry("BTCUSDT", "a" * 64), _Entry("bybit-linear:BTCUSDT", "b" * 64), _Entry("BTCUSDT perpetual, Binance", "c" * 64)
            for ledger, entry in ((first, a), (second, b), (second, c)):
                ledger.declare(entry, now)
            self.assertEqual(first.open_window(a, "VALIDATION", day("2028-01-01"), day("2028-03-01"), now).ordinal, 1)
            # Another file, another provider's name for the same market, a partly overlapping time: the second use.
            self.assertEqual(second.open_window(b, "VALIDATION", day("2028-02-01"), day("2028-04-01"), now).ordinal, 2)
            self.assertEqual(second.open_window(b, "VALIDATION", day("2028-02-01"), day("2028-04-01"), now).ordinal, 2)  # again: unchanged
            first.open_window(a, "SEARCH", day("2028-05-01"), day("2028-06-01"), now)
            self.assertTrue(second.use_of_window(c, "VALIDATION", day("2028-05-15"), day("2028-07-01")).searched)
            with self.assertRaises(AlphaDiscoveryError) as caught:  # before the register knew every use
                second.open_window(c, "VALIDATION", day("2026-04-01"), day("2026-05-01"), now)
            self.assertEqual(caught.exception.args[0], "window_history_unknown")
            self.assertEqual(second.open_window(c, "SEARCH", day("2026-04-01"), day("2026-05-01"), now).ordinal, 1)  # a search may learn there
            registry.reserve("BTCUSDT", day("2028-09-01"), day("2028-10-01"), statement="kept back", source="test", now=now)
            with self.assertRaises(AlphaDiscoveryError) as caught:
                first.open_window(a, "SEARCH", day("2028-09-15"), day("2028-11-01"), now)
            self.assertEqual(caught.exception.args[0], "window_is_reserved")
            # Openings a ledger made before it had a register are copied in, and every experiment counts once.
            old = DiscoveryLedgerV1(root / "old.sqlite")
            d, e, f = _Entry("ETHUSDT", "d" * 64), _Entry("ETHUSDT", "e" * 64), _Entry("ETHUSDT", "f" * 64)
            for entry in (d, e, f):
                old.declare(entry, now)
            old.open_window(d, "VALIDATION", day("2028-01-01"), day("2028-02-01"), now)
            old.open_window(e, "VALIDATION", day("2028-01-01"), day("2028-02-01"), now)
            for name in ("x", "y"):
                registry.record(UseV1(name * 64, "auto-search-v1", "ETHUSDT", day("2028-01-01"), day("2028-02-01"), "CONFIRMED"), now=now)
            self.assertEqual(old.open_window(f, "VALIDATION", day("2028-01-10"), day("2028-01-20"), now).ordinal, 3)  # without the register
            shared_old = DiscoveryLedgerV1(root / "old.sqlite", registry=registry)
            self.assertEqual(shared_old.use_of_window(f, "VALIDATION", day("2028-01-10"), day("2028-01-20")).ordinal, 5)  # d, e, x, y and itself
            self.assertEqual(registry.standing("ETHUSDT", day("2028-01-01"), day("2028-02-01")).experiments, 5)  # d, e, f copied in
            # A search that another process records between the check and the opening stops the validation.
            g = _Entry("ETHUSDT", "9" * 64)
            shared_old.declare(g, now)
            self.assertFalse(shared_old.use_of_window(g, "VALIDATION", day("2028-03-01"), day("2028-04-01")).searched)
            registry.record(UseV1("s" * 64, "auto-search-v1", "ETHUSDT", day("2028-03-10"), day("2028-03-11"), "SEARCHED"), now=now)
            with self.assertRaises(AlphaDiscoveryError) as caught:
                shared_old.open_window(g, "VALIDATION", day("2028-03-01"), day("2028-04-01"), now)
            self.assertEqual(caught.exception.args[0], "window_searched")
            self.assertIsNone(registry.recorded(UseV1(g.campaign_hash, "alpha-discovery-v1", "ETHUSDT", day("2028-03-01"), day("2028-04-01"), "EVALUATED")))
            # The ledger file is lost: the register still holds every use.
            (root / "first.sqlite").unlink()
            fresh = DiscoveryLedgerV1(root / "first.sqlite", registry=registry)
            fresh.declare(_Entry("ETHUSDT", "d" * 64), now)
            self.assertEqual(fresh.use_of_window(_Entry("BTCUSDT", "d" * 64), "VALIDATION", day("2028-01-15"), day("2028-02-15")).ordinal, 3)
            self.assertEqual({(row["kind"], row["purpose"]) for row in registry.uses()},
                             {("alpha-discovery-v1", "EVALUATED"), ("fixed-rule-trial-v1", "EVALUATED"), ("alpha-discovery-v1", "SEARCHED"),
                              ("fixed-rule-trial-v1", "SEARCHED"), ("auto-search-v1", "SEARCHED"), ("auto-search-v1", "CONFIRMED")})
