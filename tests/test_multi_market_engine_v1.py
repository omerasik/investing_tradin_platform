"""Several markets, one account: fills, money, listing times, holes and decisions, checked by hand and by identities."""

from __future__ import annotations

import random
import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import DAY, START, bar, costs, random_bars
from trade_platform.multi_market_engine_v1 import (
    CHOSEN_AS_KNOWN_THEN,
    CHOSEN_LATER,
    SURVIVORS_V1,
    MarketPanelV1,
    MarketV1,
    _equity_after_costs,
    decide_v1,
    equal_parts_v1,
    market_panel_v1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
    trade_targets_v1,
)
from trade_platform.rule_strategy_engine_v1 import (
    BarSeriesV1,
    RuleStrategyEngineError,
    buy_and_hold_v1,
    continuous_bars_v1,
    measures_v1,
)
from trade_platform.rule_strategy_v1 import RuleStrategyRefused

D = Decimal
CAPITAL = D(1000)
TINY = D("1E-9")


def series(prices: list[str | None], *, first: int = 0) -> BarSeriesV1:
    """Bars of one price each, on the days ``first``, ``first + 1``, ...; ``None`` is a missing bar."""
    return continuous_bars_v1([bar(first + i, p, p, p, p) for i, p in enumerate(prices) if p is not None], step_seconds=DAY)


def panel(chosen: str = CHOSEN_AS_KNOWN_THEN, **markets: BarSeriesV1) -> MarketPanelV1:
    return market_panel_v1([MarketV1(name, bars, bars.open_at[0]) for name, bars in markets.items()], chosen=chosen)


def rotation(**changes: Any) -> dict[str, Any]:
    return {"schema": "multi-market-strategy-v1", "kind": "rotation", "name": "", "note": "", "invested": "1",
            "features": {"move": {"kind": "return_percent", "length": "1"}}, "score": {"feature": "move", "prefer": "highest"},
            "long": {"count": "1", "keep": "1", "only_if": None}, "short": None, "weighting": {"kind": "equal"},
            "rebalance": {"every_bars": "1", "offset_bars": "0"}, "minimum_markets": "2", **changes}


def pair(**changes: Any) -> dict[str, Any]:
    return {"schema": "multi-market-strategy-v1", "kind": "pair", "name": "", "note": "", "invested": "1", "length": "4",
            "enter_at": "1.5", "leave_at": "0.5", "give_up_at": None, "max_holding_bars": None, **changes}


def decided(where: MarketPanelV1, raw: dict[str, Any], **window: int) -> dict[int, dict[str, Decimal]]:
    found = decide_v1(where, parse_multi_market_strategy_v1(raw), **window)
    return {slot: {where.markets[m].name: part.quantize(D("0.0001")) for m, part in parts.items()} for slot, parts in found.items()}


def random_panel(seed: int, count: int = 5, bars: int = 120) -> MarketPanelV1:
    """Markets that are listed at different times, end at different times and have holes."""
    rng = random.Random(seed)
    markets = []
    for index in range(count):
        whole = random_bars(bars, seed * 100 + index, volatility=0.05)
        first, last = (0 if index < 2 else rng.randrange(40)), (bars if index % 2 == 0 else rng.randrange(80, bars))
        holes = {rng.randrange(bars) for _ in range(3)}
        rows = [(whole.open_at[i], whole.open[i], whole.high[i], whole.low[i], whole.close[i], whole.volume[i])
                for i in range(first, last) if i not in holes]
        found = continuous_bars_v1(rows, step_seconds=DAY)
        markets.append(MarketV1(f"M{index}", found, found.open_at[0]))
    return market_panel_v1(markets, chosen=CHOSEN_AS_KNOWN_THEN)


BUSY = rotation(
    features={"move": {"kind": "return_percent", "length": "5"}, "mean": {"kind": "sma", "length": "10"}},
    long={"count": "2", "keep": "2", "only_if": {"left": "close", "op": ">", "right": "mean"}},
    short={"count": "1", "keep": "1", "only_if": None}, weighting={"kind": "inverse_volatility", "length": "6"},
    rebalance={"every_bars": "3", "offset_bars": "1"}, minimum_markets="3")


class AccountTests(unittest.TestCase):
    def test_one_target_equals_buy_and_hold_of_the_other_engine(self) -> None:
        a, b = random_bars(60, 1), random_bars(60, 2)
        where, price = panel(A=a, B=b), costs("0.3")
        one = trade_targets_v1(where, {0: {0: D(1)}}, price, capital=CAPITAL, identity="x")
        alone = buy_and_hold_v1(a, price, capital=CAPITAL, start=1)
        self.assertEqual(one.account.equity[0], CAPITAL)
        for ours, theirs in zip(one.account.equity[1:], alone.equity, strict=True):
            self.assertLess(abs(ours - theirs), TINY)
        self.assertEqual(one.account.trades[0].bars_held, alone.trades[0].bars_held)

        # Two halves that are never touched again are two accounts with half the money each.
        both = trade_targets_v1(where, {0: {0: D("0.5"), 1: D("0.5")}}, price, capital=CAPITAL, identity="x")
        halves = [buy_and_hold_v1(bars, price, capital=CAPITAL / 2, start=1) for bars in (a, b)]
        self.assertLess(abs(both.account.equity[-1] - sum(half.equity[-1] for half in halves)), TINY)
        self.assertEqual((both.orders, both.missed_orders, both.closed_at_holes), (4, 0, 0))

    def test_a_rebalance_by_hand(self) -> None:
        # Half each at 100. A doubles, B stays: 1500. Back to 750 each: 250 of A are sold and 250 of B are bought.
        where = panel(A=series(["100", "100", "200", "200", "400"]), B=series(["100", "100", "100", "100", "100"]))
        half = {0: D("0.5"), 1: D("0.5")}
        run = trade_targets_v1(where, {0: half, 2: half}, costs(), capital=CAPITAL, identity="x")
        self.assertEqual(run.account.equity, (D(1000), D(1000), D(1500), D(1500), D(2250)))
        a, b = run.account.trades
        self.assertEqual((a.net, b.net, a.quantity, a.entry_price), (D(1250), D(0), D(5), D(100)))
        self.assertEqual(a.exit_price, D(350))  # 1.25 units at 200 and 3.75 at 400
        self.assertEqual(run.highest_exposure, D(1))

    def test_equity_after_costs_solves_its_equation(self) -> None:
        rng = random.Random(3)
        for _ in range(300):
            count = rng.randint(1, 6)
            raw = [D(rng.randint(-100, 100)) for _ in range(count)]
            size = sum(abs(v) for v in raw) or D(1)
            orders = [(part / size * D("0.9"), D(rng.randint(-400, 400))) for part in raw]
            rate, equity = D(rng.randint(0, 200)) / 1000, D(1000)
            left = _equity_after_costs(equity, rate, orders)
            self.assertLess(abs(left + rate * sum(abs(p * left - v) for p, v in orders) - equity), D("1E-20"))

    def test_short_positions_holding_cost_and_ruin(self) -> None:
        where = panel(A=series(["100", "100", "150", "50"]), B=series(["100"] * 4))
        run = trade_targets_v1(where, {0: {0: D(-1)}}, costs(), capital=CAPITAL, identity="x")
        self.assertEqual(run.account.equity, (D(1000), D(1000), D(500), D(1500)))
        self.assertEqual(run.highest_exposure, D(3))  # 1500 short on an equity of 500
        carried = trade_targets_v1(where, {0: {0: D(-1)}}, costs(carry="36.5"), capital=CAPITAL, identity="x")
        self.assertEqual(carried.account.trades[0].carry, D(3))  # 0.1 % a day of 1000, then of 1500 and of 500
        lost = trade_targets_v1(panel(A=series(["100", "100", "210", "50"]), B=series(["100"] * 4)), {0: {0: D(-1)}},
                                costs(), capital=CAPITAL, identity="x")
        self.assertTrue(lost.account.ruined)
        self.assertEqual(lost.account.equity, (D(1000), D(1000), D(0)))

    def test_a_missing_bar_closes_and_misses_but_moves_no_money(self) -> None:
        a = series(["100", "100", "110", None, None, "90", "90"])
        where = panel(A=a, B=series(["100"] * 7))
        run = trade_targets_v1(where, {0: {0: D(1)}, 2: {0: D(1)}, 3: {}}, costs(), capital=CAPITAL, identity="x")
        self.assertEqual((run.closed_at_holes, run.missed_orders), (1, 1))
        self.assertEqual(run.account.trades[0].exit_reason, "DATA_GAP")
        self.assertEqual(run.account.equity[2:], (D(1100),) * 5)  # sold at the last known price, and never bought B instead
        self.assertEqual(run.account.held, (0, 1, 1, 0, 0, 0, 0))

    def test_a_hole_in_every_market_is_a_hole(self) -> None:
        prices: list[str | None] = ["100", "100", None, "50", "50", "50"]
        where = panel(A=series(prices), B=series(["100", "100", None, "100", "100", "100"]))
        run = trade_targets_v1(where, {0: {0: D(1)}, 1: {0: D(1)}}, costs(), capital=CAPITAL, identity="x")
        self.assertEqual((run.closed_at_holes, run.missed_orders), (1, 1))
        self.assertEqual(run.account.equity, (CAPITAL,) * 5)
        # The schedule runs on the clock: every second day from the first one, although day 3 is only the third bar.
        self.assertEqual(sorted(equal_parts_v1(where, every_bars=2, offset_bars=0)), [0, 3])
        self.assertEqual(where.slots[3], START + timedelta(days=4))

    def test_the_worst_price_within_a_bar_and_the_value_at_its_open_count(self) -> None:
        a = continuous_bars_v1([bar(0, "100", "100", "100", "100"), bar(1, "100", "150", "90", "120"),
                                bar(2, "120", "201", "100", "120"), bar(3, "120", "120", "120", "120")], step_seconds=DAY)
        where = panel(A=a, B=series(["100"] * 4))
        run = trade_targets_v1(where, {0: {0: D(-1)}}, costs(), capital=CAPITAL, identity="x")
        self.assertEqual(run.account.equity, (D(1000), D(800), D(0)))  # 201 was reached, although the bar closed at 120
        carried = trade_targets_v1(where, {0: {0: D(1)}}, costs(carry="36.5"), capital=CAPITAL, identity="x")
        self.assertEqual(carried.account.trades[0].carry, D("3.4"))  # 1000 + 1200 + 1200 at the opens, 0.1 % a day

    def test_every_run_reconciles(self) -> None:
        seen = 0
        for seed in range(6):
            where, price = random_panel(seed), costs("0.1", "8")
            run = run_multi_market_v1(where, parse_multi_market_strategy_v1(BUSY), price, capital=CAPITAL)
            account = run.account
            seen += len(account.trades)
            self.assertFalse(account.ruined)
            self.assertLess(abs(CAPITAL + sum(t.net for t in account.trades) - account.equity[-1]), TINY)
            self.assertLess(abs(sum(run.net_by_market().values()) - measures_v1(account)["net_profit"]), TINY)  # type: ignore[operator]
            self.assertLess(abs(sum(t.trading_cost for t in account.trades) - account.turnover * price.per_side), TINY)
            for trade in account.trades:
                self.assertLess(abs(trade.net - (trade.gross - trade.trading_cost - trade.carry)), TINY)
                moved = trade.direction * trade.quantity * (trade.exit_price - trade.entry_price)
                self.assertLess(abs(trade.gross - moved), D("1E-6"))
        self.assertGreater(seen, 100)

    def test_no_market_is_used_before_its_listing(self) -> None:
        whole = random_bars(20, 1)
        with self.assertRaisesRegex(RuleStrategyEngineError, "bars_before_the_listing:B"):
            market_panel_v1([MarketV1("A", whole, whole.open_at[0]), MarketV1("B", whole, whole.open_at[3])],
                            chosen=CHOSEN_AS_KNOWN_THEN)
        for seed in range(6):
            where = random_panel(seed)
            listed = {item.name: item.listed_at for item in where.markets}
            run = run_multi_market_v1(where, parse_multi_market_strategy_v1(BUSY), costs(), capital=CAPITAL)
            for name, trade in zip(run.markets, run.account.trades, strict=True):
                self.assertGreaterEqual(trade.opened_at, listed[name] + timedelta(days=5))  # the score needs five moves

    def test_no_result_depends_on_later_bars_or_on_the_order_of_the_markets(self) -> None:
        strategy, price = parse_multi_market_strategy_v1(BUSY), costs("0.1")
        where = random_panel(9)
        end = 70
        cut = []
        for item in where.markets:
            b = item.bars
            rows = [row for row in zip(b.open_at, b.open, b.high, b.low, b.close, b.volume, strict=True) if row[0] < where.slots[end]]
            cut.append(MarketV1(item.name, continuous_bars_v1(rows, step_seconds=DAY), item.listed_at))
        short = market_panel_v1(cut[::-1], chosen=CHOSEN_AS_KNOWN_THEN)
        self.assertEqual(short.slots, where.slots[:end])
        self.assertEqual(run_multi_market_v1(where, strategy, price, capital=CAPITAL, start=20, stop=end),
                         run_multi_market_v1(short, strategy, price, capital=CAPITAL, start=20))

    def test_bad_input_is_refused(self) -> None:
        a = random_bars(20, 1)
        good = [MarketV1("A", a, a.open_at[0]), MarketV1("B", a, a.open_at[0])]
        later = continuous_bars_v1([(START + timedelta(days=i, hours=1), *(D(1),) * 5) for i in range(5)], step_seconds=DAY)
        for markets, chosen, code in (
            (good, "", "say_how"), (good[:1], CHOSEN_LATER, "number_of_markets"),
            ([good[0], replace(good[1], name=" a")], CHOSEN_LATER, "name_invalid"),
            ([good[0], replace(good[1], name="a")], CHOSEN_LATER, "named_twice"),
            ([good[0], MarketV1("B", later, START)], CHOSEN_LATER, "share_their_bar_times"),
            ([good[0], replace(good[1], listed_at=START.replace(tzinfo=None))], CHOSEN_LATER, "timezone"),
        ):
            with self.assertRaisesRegex(RuleStrategyEngineError, code):
                market_panel_v1(markets, chosen=chosen)
        where = market_panel_v1(good, chosen=CHOSEN_LATER)
        self.assertIn(SURVIVORS_V1, where.limitations)
        for targets, code in (({0: {0: D("0.6"), 1: D("-0.6")}}, "borrowed"), ({0: {2: D(1)}}, "outside"), ({20: {}}, "outside")):
            with self.assertRaisesRegex(RuleStrategyEngineError, code):
                trade_targets_v1(where, targets, costs(), capital=CAPITAL, identity="x")
        with self.assertRaisesRegex(RuleStrategyEngineError, "whole_order"):
            trade_targets_v1(where, {}, replace(costs("60"), slippage_percent=D(40)), capital=CAPITAL, identity="x")


class RotationTests(unittest.TestCase):
    A = ("100", "110", "110", "110", "110", "110")
    B = ("100", "100", "105", "115", "115", "115")
    C = ("100", "90", "90", "90", "99", "99")

    def markets(self) -> MarketPanelV1:
        return panel(A=series(list(self.A)), B=series(list(self.B)), C=series(list(self.C)))

    def test_the_strongest_market_is_held(self) -> None:
        one = D(1).quantize(D("0.0001"))
        self.assertEqual(decided(self.markets(), rotation()),
                         {0: {}, 1: {"A": one}, 2: {"B": one}, 3: {"B": one}, 4: {"C": one}})
        # On a tie the name decides, so the last move of 0 for A and B gives A when the weakest is wanted.
        self.assertEqual(decided(self.markets(), rotation(score={"feature": "move", "prefer": "lowest"}))[4], {"A": one})

    def test_a_held_market_stays_down_to_the_rank_to_keep(self) -> None:
        one = D(1).quantize(D("0.0001"))
        keep = decided(self.markets(), rotation(long={"count": "1", "keep": "2", "only_if": None}))
        self.assertEqual([keep[slot] for slot in (1, 2, 3, 4)], [{"A": one}] * 4)

    def test_both_sides_and_the_schedule(self) -> None:
        raw = rotation(short={"count": "1", "keep": "1", "only_if": None}, rebalance={"every_bars": "3", "offset_bars": "1"},
                       invested="0.8")
        self.assertEqual(decided(self.markets(), raw), {1: {"A": D("0.4000"), "C": D("-0.4000")}, 4: {"C": D("0.4000"), "B": D("-0.4000")}})
        self.assertEqual(sorted(decided(self.markets(), raw, start=1)), [2])

    def test_a_rule_that_is_not_true_leaves_cash(self) -> None:
        raw = rotation(long={"count": "2", "keep": "2", "only_if": {"left": "move", "op": ">", "right": "0"}})
        self.assertEqual(decided(self.markets(), raw)[1], {"A": D("0.5000")})

    def test_a_rule_without_a_value_yet_leaves_cash(self) -> None:
        raw = rotation(features={**rotation()["features"], "mean": {"kind": "sma", "length": "4"}},
                       long={"count": "1", "keep": "1", "only_if": {"left": "mean", "op": ">", "right": "0"}})
        self.assertEqual([bool(parts) for parts in decided(self.markets(), raw).values()], [False, False, False, True, True])

    def test_quieter_markets_get_more(self) -> None:
        calm, wild = ["100", "101", "100", "101", "100", "101"], ["100", "104", "100", "104", "100", "104"]
        raw = rotation(long={"count": "2", "keep": "2", "only_if": None}, weighting={"kind": "inverse_volatility", "length": "4"})
        found = decided(panel(A=series(list(calm)), B=series(list(wild))), raw)[4]
        self.assertEqual(sum(found.values()), D(1))
        self.assertAlmostEqual(float(found["A"] / found["B"]), 3.95, delta=0.05)

    def test_too_few_ranked_markets_means_cash(self) -> None:
        where = panel(A=series(list(self.A)), B=series(list(self.B)), C=series(["100", "120", "150"], first=3))
        found = decided(where, rotation(minimum_markets="3"))
        self.assertEqual({slot: bool(parts) for slot, parts in found.items()}, {0: False, 1: False, 2: False, 3: False, 4: True})
        self.assertEqual(list(found[4]), ["C"])

    def test_nothing_is_kept_over_a_time_without_a_ranking(self) -> None:
        where = panel(A=series(["100", "110", "111", "112", "113"]), B=series(["100", "100", None, "100", "120", "130"]))
        found = decided(where, rotation(long={"count": "1", "keep": "2", "only_if": None}))
        self.assertEqual({slot: list(parts) for slot, parts in found.items()}, {0: [], 1: ["A"], 2: [], 3: [], 4: ["B"]})

    def test_equal_parts(self) -> None:
        where = panel(A=series(["1"] * 5), B=series(["1"] * 3, first=2))
        self.assertEqual({slot: len(parts) for slot, parts in equal_parts_v1(where, every_bars=2, offset_bars=0).items()}, {0: 1, 2: 2})

    def test_declarations(self) -> None:
        strategy = parse_multi_market_strategy_v1(rotation(name="One"))
        self.assertEqual(strategy.content_hash, parse_multi_market_strategy_v1(rotation(name="Two", invested="1.0")).content_hash)
        again = parse_multi_market_strategy_v1({"name": "", "note": "", **strategy.document})
        self.assertEqual(again.content_hash, strategy.content_hash)
        self.assertEqual(parse_multi_market_strategy_v1({"name": "", "note": "", **parse_multi_market_strategy_v1(BUSY).document}).plan,
                         parse_multi_market_strategy_v1(BUSY).plan)
        side = {"count": "1", "keep": "1", "only_if": None}
        price = {"mean": {"kind": "sma", "length": "3"}}
        for changes, code, where in (
            ({"long": None}, "no_entry", "long"),
            ({"long": {**side, "keep": "0"}}, "out_of_range", "long.keep"),
            ({"short": side, "minimum_markets": "1"}, "out_of_range", "minimum_markets"),
            ({"long": {**side, "keep": "3"}}, "out_of_range", "minimum_markets"),
            ({"features": price, "score": {"feature": "mean", "prefer": "highest"}}, "score_not_comparable", "score.feature"),
            ({"score": {"feature": "other", "prefer": "highest"}}, "feature_not_declared", "score.feature"),
            ({"long": {**side, "only_if": {"left": "other", "op": ">", "right": "0"}}}, "feature_not_declared", "long.only_if"),
            ({"features": {**rotation()["features"], **price}}, "feature_not_used", "features.mean"),
            ({"rebalance": {"every_bars": "5", "offset_bars": "5"}}, "out_of_range", "rebalance.offset_bars"),
            ({"weighting": {"kind": "best"}}, "choice_unknown", "weighting"),
            ({"invested": "1.1"}, "out_of_range", "invested"),
            ({"invested": 1.0}, "decimal_text_required", "invested"),
            ({"stop": "1"}, "fields_do_not_match", "schema"),
        ):
            with self.subTest(where=where, code=code), self.assertRaises(RuleStrategyRefused) as caught:
                parse_multi_market_strategy_v1(rotation(**changes))
            self.assertIn((code, where), [(reason.code, reason.field) for reason in caught.exception.reasons])


class PairTests(unittest.TestCase):
    #: The ratio is 1 but for one jump, and comes back. The z-score of the jump over four bars is the square root of 3.
    A = ("100", "100", "100", "100", "120", "120", "100", "100")

    def test_a_pair_is_sold_high_and_closed_when_it_comes_back(self) -> None:
        where = panel(A=series(list(self.A)), B=series(["100"] * 8))
        half = D("0.5000")
        self.assertEqual(decided(where, pair()), {4: {"A": -half, "B": half}, 6: {}})
        run = run_multi_market_v1(where, parse_multi_market_strategy_v1(pair()), costs(), capital=CAPITAL)
        self.assertEqual(run.account.equity[-1].quantize(D("0.0001")), D("1083.3333"))  # half of 1000 falls from 120 to 100
        self.assertEqual(sorted(zip(run.markets, (t.direction for t in run.account.trades), strict=True)), [("A", -1), ("B", 1)])

    def test_giving_up_waits_until_the_ratio_has_come_back(self) -> None:
        a = series(["100", "101", "100", "101", "104", "130", "131", "160", "160", "160", "160", "160"])
        where = panel(A=a, B=series(["100"] * 12))
        found = decided(where, pair(enter_at="1.2", give_up_at="1.7", leave_at="0.2"))
        self.assertEqual({slot: bool(parts) for slot, parts in found.items()}, {4: True, 5: False})
        timed = decided(where, pair(enter_at="1.2", leave_at="0.2", max_holding_bars="1"))
        self.assertEqual({slot: bool(parts) for slot, parts in timed.items()}, {4: True, 5: False})

    def test_a_hole_in_one_market_ends_the_other_side_at_the_next_open(self) -> None:
        a = series(["100", "100", "100", "100", "120", "120", None, "100", "100"])
        run = run_multi_market_v1(panel(A=a, B=series(["100"] * 9)), parse_multi_market_strategy_v1(pair()), costs(), capital=CAPITAL)
        ends = {name: (trade.exit_reason, trade.closed_at) for name, trade in zip(run.markets, run.account.trades, strict=True)}
        self.assertEqual(ends, {"A": ("DATA_GAP", START + timedelta(days=6)), "B": ("SIGNAL", START + timedelta(days=7))})

    def test_refusals(self) -> None:
        for changes in ({"leave_at": "1.5"}, {"give_up_at": "1.5"}, {"length": "1"}, {"max_holding_bars": "0"}):
            with self.subTest(changes=changes), self.assertRaises(RuleStrategyRefused):
                parse_multi_market_strategy_v1(pair(**changes))
        with self.assertRaisesRegex(RuleStrategyEngineError, "exactly_two"):
            decide_v1(random_panel(1), parse_multi_market_strategy_v1(pair()))


if __name__ == "__main__":
    unittest.main()
