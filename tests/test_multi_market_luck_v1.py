"""The luck test of a ranking: what it exchanges, what it leaves alone, and that it finds an edge that is really there."""

from __future__ import annotations

import random
import unittest
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import DAY, bar, costs, random_bars
from tests.test_multi_market_engine_v1 import BUSY, CAPITAL, pair, panel, random_panel, rotation
from trade_platform.multi_market_engine_v1 import (
    CHOSEN_AS_KNOWN_THEN,
    MarketPanelV1,
    MarketV1,
    _swapped,
    decide_v1,
    market_panel_v1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
)
from trade_platform.multi_market_luck_v1 import (
    _in_another_order,
    coming_back_luck_v1,
    other_days_v1,
    ranking_luck_v1,
)
from trade_platform.rule_strategy_engine_v1 import (
    RuleStrategyEngineError,
    continuous_bars_v1,
    measures_v1,
)

D = Decimal
MOMENTUM: dict[str, Any] = rotation(features={"move": {"kind": "return_percent", "length": "10"}},
                                    long={"count": "2", "keep": "2", "only_if": None},
                                    rebalance={"every_bars": "5", "offset_bars": "0"}, minimum_markets="6")


def trending(seed: int, edge: float) -> MarketPanelV1:
    """Eight markets whose average daily move is ``edge`` percent up or down, and turns every 40 days on average."""
    rng = random.Random(seed)
    markets = []
    for m in range(8):
        price, state, rows = 100.0, rng.choice((-1, 1)), []
        for i in range(400):
            state = -state if rng.random() < 0.025 else state
            opened, price = price, price * (1 + rng.gauss(edge * state, 2) / 100)
            o, c = f"{opened:.6f}", f"{price:.6f}"
            rows.append(bar(i, o, max(o, c, key=float), min(o, c, key=float), c))
        bars = continuous_bars_v1(rows, step_seconds=DAY)
        markets.append(MarketV1(f"M{m}", bars, bars.open_at[0]))
    return market_panel_v1(markets, chosen=CHOSEN_AS_KNOWN_THEN)


def two_markets(seed: int, pull: float, bars: int = 250) -> MarketPanelV1:
    """Two markets that move together; ``pull`` is the part of their distance that disappears every day."""
    rng, last, apart = random.Random(seed), [100.0, 100.0], 0.0
    rows: list[list[Any]] = [[], []]
    for i in range(bars):
        common, own = rng.gauss(0, 1.5), rng.gauss(0, 1.2) - pull * apart
        apart += own
        for m, move in enumerate((common + own / 2, common - own / 2)):
            opened, last[m] = last[m], last[m] * (1 + move / 100)
            o, c = f"{opened:.6f}", f"{last[m]:.6f}"
            rows[m].append(bar(i, o, max(o, c, key=float), min(o, c, key=float), c))
    return panel(A=continuous_bars_v1(rows[0], step_seconds=DAY), B=continuous_bars_v1(rows[1], step_seconds=DAY))


class RankingLuckTests(unittest.TestCase):
    def test_every_score_is_used_once_and_missing_ones_are_passed_over(self) -> None:
        rng = random.Random(1)
        for _ in range(200):
            swap = list(range(7))
            rng.shuffle(swap)
            scores = {m: D(m) for m in range(7) if rng.random() < 0.6}
            found = _swapped(scores, swap)
            self.assertEqual(sorted(found.values()), sorted(scores.values()))
            self.assertEqual(set(found), set(scores))
            if len(scores) == 7:
                self.assertEqual([found[m] for m in range(7)], [D(m) for m in swap])

    def test_the_same_places_give_the_same_decisions(self) -> None:
        for raw in (BUSY, MOMENTUM):
            where, strategy = random_panel(4, count=6), parse_multi_market_strategy_v1(raw)
            real = decide_v1(where, strategy)
            self.assertEqual(decide_v1(where, strategy, swap=range(6)), real)
            wrong = decide_v1(where, strategy, swap=[1, 2, 3, 4, 5, 0])
            self.assertNotEqual(wrong, real)
            self.assertEqual(list(wrong), list(real))  # the same schedule
        self.assertEqual([len(parts) for parts in wrong.values()], [len(parts) for parts in real.values()])

    def test_wrong_scores_keep_the_rule_and_the_size_of_the_market_itself(self) -> None:
        up, down = [f"{100 + i}" for i in range(12)], [f"{100 - i}" for i in range(12)]
        flat = ["100", "101"] * 6
        where = panel(**{name: continuous_bars_v1([bar(i, p, p, p, p) for i, p in enumerate(prices)], step_seconds=DAY)
                         for name, prices in (("A", up), ("B", down), ("C", flat))})
        raw = rotation(features={"move": {"kind": "return_percent", "length": "4"}},
                       long={"count": "1", "keep": "1", "only_if": {"left": "move", "op": ">", "right": "1"}})
        strategy = parse_multi_market_strategy_v1(raw)
        self.assertEqual(list(decide_v1(where, strategy)[8]), [0])
        # B gets the best score, and stays in cash all the same because B itself is falling.
        self.assertEqual(decide_v1(where, strategy, swap=[1, 0, 2])[8], {})

    def test_a_real_ranking_passes_and_chance_does_not(self) -> None:
        strategy = parse_multi_market_strategy_v1(MOMENTUM)
        edge = ranking_luck_v1(trending(1, 1.0), strategy, costs("0.1"), capital=CAPITAL, runs=99, seed=5)
        self.assertEqual((edge.as_good, edge.chance), (0, D("0.0100")))
        assert edge.sharpe is not None and edge.typical_sharpe is not None
        self.assertGreater(edge.sharpe, edge.typical_sharpe + 1)
        chances = [ranking_luck_v1(trending(seed, 0.0), strategy, costs("0.1"), capital=CAPITAL, runs=19, seed=5).chance
                   for seed in range(12)]
        self.assertLessEqual(sum(chance <= D("0.05") for chance in chances), 2)
        self.assertGreater(max(chances), D("0.5"))

    def test_the_answer_repeats_and_matches_the_run(self) -> None:
        where, strategy = random_panel(2, count=6), parse_multi_market_strategy_v1(BUSY)
        one = ranking_luck_v1(where, strategy, costs("0.1"), capital=CAPITAL, runs=19, seed=3, start=15, stop=100)
        self.assertEqual(one, ranking_luck_v1(where, strategy, costs("0.1"), capital=CAPITAL, runs=19, seed=3, start=15, stop=100))
        run = run_multi_market_v1(where, strategy, costs("0.1"), capital=CAPITAL, start=15, stop=100)
        self.assertEqual(one.sharpe, measures_v1(run.account)["sharpe"])
        self.assertEqual(one.chance, (D(1 + one.as_good) / 20).quantize(D("0.0001")))

    def test_two_markets_cannot_prove_a_ranking(self) -> None:
        where = panel(A=random_bars(200, 1), B=random_bars(200, 2))
        found = ranking_luck_v1(where, parse_multi_market_strategy_v1(rotation()), costs(), capital=CAPITAL, runs=199, seed=1)
        self.assertGreater(found.chance, D("0.4"))

    def test_a_tie_counts_as_luck(self) -> None:
        same = random_bars(60, 1)
        found = ranking_luck_v1(panel(A=same, B=same), parse_multi_market_strategy_v1(rotation()), costs(), capital=CAPITAL,
                                runs=19, seed=1)
        self.assertEqual((found.as_good, found.chance), (19, D(1)))

    def test_a_strategy_that_never_trades_is_luck(self) -> None:
        where = panel(A=random_bars(50, 1), B=random_bars(50, 2))
        never = rotation(long={"count": "1", "keep": "1", "only_if": {"left": "move", "op": ">", "right": "1000"}})
        found = ranking_luck_v1(where, parse_multi_market_strategy_v1(never), costs(), capital=CAPITAL, runs=19, seed=1)
        self.assertEqual((found.chance, found.sharpe, found.typical_sharpe), (D(1), None, None))

    def test_other_days(self) -> None:
        where, strategy = random_panel(3), parse_multi_market_strategy_v1(BUSY)
        found = other_days_v1(where, strategy, costs("0.1"), capital=CAPITAL, at_most=10)
        self.assertEqual([item.offset_bars for item in found], [0, 1, 2])
        run = run_multi_market_v1(where, strategy, costs("0.1"), capital=CAPITAL)
        self.assertEqual(found[1].net_return, measures_v1(run.account)["net_return"])
        self.assertEqual(len({item.net_return for item in found}), 3)
        long = parse_multi_market_strategy_v1({**BUSY, "rebalance": {"every_bars": "30", "offset_bars": "7"}})
        self.assertEqual([item.offset_bars for item in other_days_v1(where, long, costs(), capital=CAPITAL, at_most=4)], [7, 14, 22, 29])

    def test_another_order_keeps_everything_but_the_order(self) -> None:
        where = random_panel(5, count=2)
        for start, stop in ((0, where.size), (20, 90)):
            mixed = _in_another_order(where, start, stop, random.Random(1))
            self.assertEqual((mixed.slots, mixed.at, mixed.chosen), (where.slots, where.at, where.chosen))
            moved: list[dict[int, tuple[Decimal, ...]]] = []
            for places, old, new in zip(where.at, where.markets, mixed.markets, strict=True):
                self.assertEqual((new.name, new.listed_at, new.bars.open_at, new.bars.run_start, new.bars.volume),
                                 (old.name, old.listed_at, old.bars.open_at, old.bars.run_start, old.bars.volume))

                def moves(bars: Any, places: Any = places) -> dict[int, tuple[Decimal, ...]]:
                    return {s: tuple((column[i] / bars.close[i - 1]).quantize(D("1e-15")) for column in (bars.open, bars.high, bars.low, bars.close))
                            for s, i in enumerate(places) if i}

                before, after = moves(old.bars), moves(new.bars)
                self.assertEqual(sorted(before.values()), sorted(after.values()))
                for s, i in enumerate(places):
                    if i is not None and s < start:
                        self.assertEqual(new.bars.close[i], old.bars.close[i])
                    if i and s >= stop:
                        self.assertEqual(before[s], after[s])
                    if i is not None:
                        self.assertTrue(new.bars.low[i] <= min(new.bars.open[i], new.bars.close[i]) <= max(new.bars.open[i], new.bars.close[i]) <= new.bars.high[i])
                end = max(i for s, i in enumerate(places) if i is not None and s < stop)
                self.assertAlmostEqual(new.bars.close[end] / old.bars.close[end], D(1), 15)
                moved.append({s: before[s] for s in before} | {-1 - s: after[s] for s in after})
            both = [s for s in range(start, stop) if all(s in found for found in moved)]
            self.assertGreater(len(both), 30)
            self.assertEqual(sorted((moved[0][s], moved[1][s]) for s in both), sorted((moved[0][-1 - s], moved[1][-1 - s]) for s in both))
            self.assertNotEqual([moved[0][s] for s in both], [moved[0][-1 - s] for s in both])
            for found in moved:  # what only one market did stays where it was
                self.assertTrue(all(found[s] == found[-1 - s] for s in found if s >= 0 and s not in both))

    def test_a_ratio_that_comes_back_passes_and_chance_does_not(self) -> None:
        strategy = parse_multi_market_strategy_v1(pair(length="20"))
        real = coming_back_luck_v1(two_markets(3, 0.3), strategy, costs("0.1"), capital=CAPITAL, runs=99, seed=5)
        self.assertEqual((real.as_good, real.chance), (0, D("0.0100")))
        chances = [coming_back_luck_v1(two_markets(seed, 0.0), strategy, costs("0.1"), capital=CAPITAL, runs=19, seed=5).chance
                   for seed in range(20)]
        self.assertLessEqual(sum(chance <= D("0.05") for chance in chances), 3)
        self.assertGreater(max(chances), D("0.5"))

    def test_a_pair_repeats_and_ignores_what_follows_the_window(self) -> None:
        strategy, long, short = parse_multi_market_strategy_v1(pair(length="20")), two_markets(4, 0.1), two_markets(4, 0.1, bars=180)
        one = coming_back_luck_v1(long, strategy, costs("0.1"), capital=CAPITAL, runs=19, seed=3, start=20, stop=180)
        self.assertEqual(one, coming_back_luck_v1(short, strategy, costs("0.1"), capital=CAPITAL, runs=19, seed=3, start=20))
        self.assertEqual(one.sharpe, measures_v1(run_multi_market_v1(short, strategy, costs("0.1"), capital=CAPITAL, start=20).account)["sharpe"])
        never = parse_multi_market_strategy_v1(pair(length="20", enter_at="50"))
        self.assertEqual(coming_back_luck_v1(short, never, costs(), capital=CAPITAL, runs=19, seed=3).chance, D(1))

    def test_refusals(self) -> None:
        where, rotating, two = random_panel(1), parse_multi_market_strategy_v1(BUSY), parse_multi_market_strategy_v1(pair())
        with self.assertRaisesRegex(RuleStrategyEngineError, "no_ranking"):
            ranking_luck_v1(where, two, costs(), capital=CAPITAL, runs=19, seed=1)
        with self.assertRaisesRegex(RuleStrategyEngineError, "no_calendar"):
            other_days_v1(where, two, costs(), capital=CAPITAL, at_most=3)
        with self.assertRaisesRegex(RuleStrategyEngineError, "out_of_range"):
            ranking_luck_v1(where, rotating, costs(), capital=CAPITAL, runs=18, seed=1)
        with self.assertRaisesRegex(RuleStrategyEngineError, "no_ratio"):
            coming_back_luck_v1(where, rotating, costs(), capital=CAPITAL, runs=19, seed=1)
        with self.assertRaisesRegex(RuleStrategyEngineError, "exactly_two"):
            coming_back_luck_v1(where, two, costs(), capital=CAPITAL, runs=19, seed=1)
        with self.assertRaisesRegex(RuleStrategyEngineError, "out_of_range"):
            coming_back_luck_v1(two_markets(1, 0), two, costs(), capital=CAPITAL, runs=18, seed=1)
        with self.assertRaisesRegex(RuleStrategyEngineError, "swapped"):
            decide_v1(where, rotating, swap=[0, 0, 1, 2, 3])


if __name__ == "__main__":
    unittest.main()
