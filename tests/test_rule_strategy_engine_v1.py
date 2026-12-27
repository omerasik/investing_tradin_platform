"""Exact rule strategy engine: trades worked out by hand, timing, costs, gaps and undefined values."""

from __future__ import annotations

import itertools
import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import (
    DAY,
    START,
    bar,
    costs,
    document,
    flat_bars,
    funded,
    random_bars,
)
from trade_platform.funding_series_v1 import FundingSeriesError, funding_series_v1
from trade_platform.liquidation_price_v1 import calculate_liquidation
from trade_platform.rule_strategy_engine_v1 import (
    BarSeriesV1,
    CostAssumptionsV1,
    MarginTermsV1,
    RuleRunV1,
    RuleStrategyEngineError,
    buy_and_hold_v1,
    continuous_bars_v1,
    feature_line_v1,
    invented_marks_v1,
    measures_v1,
    parse_costs_v1,
    run_rule_strategy_v1,
    with_funding_v1,
    with_marks_v1,
    yearly_returns_v1,
)
from trade_platform.rule_strategy_v1 import FEATURES_V1, RuleStrategyRefused, parse_rule_strategy_v1
from trade_platform.technical_indicators_v1 import (
    IndicatorBarV1,
    compute_indicator_v1,
    parse_indicator_spec_v1,
)

D = Decimal
NEVER = {"left": "close", "op": "<", "right": "0"}
ALWAYS = {"left": "close", "op": ">", "right": "0"}


def series(*rows: tuple[str, str, str, str]) -> BarSeriesV1:
    return continuous_bars_v1([bar(i, *row) for i, row in enumerate(rows)], step_seconds=DAY)


def run(bars: BarSeriesV1, per_side: str = "0", carry: str = "0", start: int = 0, stop: int | None = None,
        **changes: Any) -> RuleRunV1:
    strategy = parse_rule_strategy_v1(document(**changes)).resolve({})
    return run_rule_strategy_v1(bars, strategy, costs(per_side, carry), capital=D(1000), start=start, stop=stop)


#: The close of bar 1 is the first above 100, so the position opens at 102 (bar 2). The close of bar 3 is below, so it is
#: sold at 98 (bar 4).
STORY = series(("99", "99", "99", "99"), ("100", "101", "99", "101"), ("102", "105", "101", "104"),
               ("105", "106", "98", "99"), ("98", "99", "97", "97"), ("97", "98", "96", "97"))


class HandWorkedTests(unittest.TestCase):
    def test_a_decision_at_the_close_is_filled_at_the_next_open(self) -> None:
        result = run(STORY)
        (trade,) = result.trades
        self.assertEqual((trade.entry_price, trade.exit_price, trade.bars_held, trade.exit_reason), (D(102), D(98), 3, "SIGNAL"))
        self.assertAlmostEqual(result.equity[-1], D(1000) * 98 / 102, 9)
        self.assertAlmostEqual(result.equity[2], D(1000) * 104 / 102, 9)
        self.assertEqual(result.held, (0, 0, 1, 1, 0, 0))

    def test_costs_are_charged_on_both_sides_and_never_borrowed(self) -> None:
        result = run(STORY, per_side="1")
        (trade,) = result.trades
        value = D(1000) / D("1.01")  # value plus entry cost is exactly the equity
        self.assertAlmostEqual(trade.trading_cost, value * D("0.01") + value * 98 / 102 * D("0.01"), 9)
        self.assertAlmostEqual(result.equity[-1], value * 98 / 102 * D("0.99"), 9)
        self.assertAlmostEqual(trade.net, result.equity[-1] - 1000, 9)

    def test_holding_cost_runs_by_the_day(self) -> None:
        (trade,) = run(STORY, carry="36.5").trades
        # Bought at the open of bar 2 and sold at the open of bar 4: two days at 0.1 % a day.
        self.assertAlmostEqual(trade.carry, D(1000) * D("0.002"), 9)

    def test_stop_target_and_the_bar_that_reaches_both(self) -> None:
        quiet, start = ("101", "101", "101", "101"), ("100", "100", "100", "100")
        exits = {"stop_loss_percent": "5", "take_profit_percent": "10"}
        rules: dict[str, Any] = {"long_entry": ALWAYS, "long_exit": None, "exits": exits}

        def first(*rows: tuple[str, str, str, str]) -> tuple[Decimal, str, int]:
            result = run(series(quiet, start, *rows, quiet, quiet), **rules)
            return result.trades[0].exit_price, result.trades[0].exit_reason, result.ambiguous_bars

        self.assertEqual(first(("100", "101", "94", "97")), (D(95), "STOP_LOSS", 0))
        self.assertEqual(first(("93", "94", "90", "92")), (D(93), "STOP_LOSS", 0))  # opened below the stop
        self.assertEqual(first(("100", "111", "99", "105")), (D(110), "TAKE_PROFIT", 0))
        self.assertEqual(first(("115", "116", "114", "115")), (D(115), "TAKE_PROFIT", 0))  # opened above the target
        self.assertEqual(first(("100", "112", "94", "105")), (D(95), "STOP_LOSS", 1))  # the worse of the two is assumed
        self.assertEqual(first(("100", "100", "95", "97"))[1], "STOP_LOSS")  # touching is enough

    def test_the_entry_bar_can_stop_out(self) -> None:
        result = run(series(("101", "101", "101", "101"), ("100", "101", "90", "99"), ("99", "99", "99", "99")),
                     long_entry=ALWAYS, long_exit=None, exits={"stop_loss_percent": "5"})
        self.assertEqual((result.trades[0].exit_price, result.trades[0].bars_held), (D(95), 1))

    def test_a_trailing_stop_follows_earlier_bars_only(self) -> None:
        bars = series(("100", "100", "100", "100"), ("100", "101", "100", "101"), ("101", "120", "101", "118"),
                      ("118", "119", "107", "110"), ("110", "110", "110", "110"))
        result = run(bars, long_entry=ALWAYS, long_exit=None, exits={"trailing_stop_percent": "10"})
        # Bar 2 rises to 120 and its low of 101 is no exit: whether the high came first is unknown. Bar 3 meets 120 - 10 %.
        self.assertEqual((result.trades[0].exit_price, result.trades[0].exit_reason), (D(108), "TRAILING_STOP"))
        self.assertEqual(result.trades[0].bars_held, 3)

    def test_a_short_position_mirrors_a_long_one(self) -> None:
        bars = series(("100", "100", "100", "100"), ("100", "100", "95", "96"), ("96", "104", "95", "103"), ("90", "90", "90", "90"))
        rules: dict[str, Any] = {"long_entry": None, "long_exit": None, "short_entry": ALWAYS}
        stopped = run(bars, **rules, exits={"stop_loss_percent": "4"}).trades[0]
        self.assertEqual((stopped.direction, stopped.exit_price, stopped.net), (-1, D(104), D(-40)))
        won = run(bars, **rules, exits={"take_profit_percent": "5"}).trades[0]
        self.assertEqual((won.exit_price, won.net), (D(95), D(50)))

    def test_holding_time_cooldown_and_reversal(self) -> None:
        bars = flat_bars(["100"] * 12)
        timed = run(bars, long_entry=ALWAYS, long_exit=None, exits={"max_holding_bars": "2"}, cooldown_bars="3")
        first, second = timed.trades[:2]
        self.assertEqual(((first.opened_at - START).days, first.bars_held, first.exit_reason), (1, 3, "HOLDING_TIME"))
        # Left at the open of bar 3; the next decision may fall on bar 6 and is filled on bar 7.
        self.assertEqual((second.opened_at - START).days, 7)
        turning = flat_bars(["101", "101", "99", "99", "99", "101", "101"])
        both: dict[str, Any] = {"short_entry": {"left": "close", "op": "<", "right": "100"},
                                "short_exit": {"left": "close", "op": ">", "right": "100"}}
        self.assertEqual([t.direction for t in run(turning, **both).trades], [1, -1, 1])
        self.assertEqual([t.direction for t in run(turning, **both, cooldown_bars="1").trades], [1, -1])

    def test_two_opposite_entries_cancel_and_are_counted(self) -> None:
        result = run(flat_bars(["101"] * 5), short_entry=ALWAYS, short_exit=NEVER)
        self.assertEqual((result.trades, result.conflicting_entries), ((), 4))

    def test_a_hole_in_the_data_ends_the_position_and_the_features(self) -> None:
        rows = [bar(i, "101", "101", "101", "101") for i in (0, 1, 2, 6, 7, 8)]
        bars = continuous_bars_v1(rows, step_seconds=DAY)
        self.assertEqual(feature_line_v1(bars, ("sma", (3,))), [None, None, D(101), None, None, D(101)])
        result = run(bars)
        self.assertEqual([t.exit_reason for t in result.trades], ["DATA_GAP", "WINDOW_END"])
        self.assertEqual((result.trades[1].opened_at - START).days, 7)  # nothing is decided across the hole

    def test_ruin_stops_the_run(self) -> None:
        bars = series(("100", "100", "100", "100"), ("100", "100", "100", "100"), ("100", "260", "100", "250"),
                      ("250", "250", "250", "250"))
        result = run(bars, long_entry=None, long_exit=None, short_entry=ALWAYS, short_exit=NEVER)
        self.assertTrue(result.ruined)
        self.assertEqual((result.equity[-1], len(result.equity)), (D(0), 3))
        self.assertEqual(measures_v1(result)["net_return"], D(-1))

    def test_a_short_that_loses_everything_within_a_bar_is_lost(self) -> None:
        rows = (("100", "100", "100", "100"), ("100", "210", "100", "101"), ("101", "101", "101", "101"))
        short = {"long_entry": None, "long_exit": None, "short_entry": ALWAYS, "short_exit": NEVER}
        result = run(series(*rows), **short)
        self.assertEqual((result.ruined, result.equity[-1], len(result.equity)), (True, D(0), 2))
        self.assertFalse(run(series(*rows), **short, exits={"stop_loss_percent": "5"}).ruined)  # the stop came first
        self.assertFalse(run(series(*rows), **short, sizing={"kind": "fraction", "fraction": "0.5"}).ruined)

    def test_the_yearly_return_counts_the_time_of_a_hole(self) -> None:
        rows = [bar(i, "101", "101", "101", "101") for i in range(200)] + [bar(i, "202", "202", "202", "202") for i in range(530, 730)]
        held = measures_v1(buy_and_hold_v1(continuous_bars_v1(rows, step_seconds=DAY), costs(), capital=D(1)))
        self.assertAlmostEqual(held["yearly_return"], D(2).sqrt() - 1, 9)  # doubled in two years

    def test_a_cost_below_zero_is_refused(self) -> None:
        for values in (("-0.1", "0", "0"), ("0", "-1", "0"), ("0", "0", "NaN")):
            with self.assertRaises(RuleStrategyEngineError):
                CostAssumptionsV1(*map(D, (*values, "0", "0")))
        self.assertEqual(CostAssumptionsV1(*map(D, ("0", "0", "0", "-5", "0"))).carry(1), D("-0.05"))

    def test_buy_and_hold(self) -> None:
        result = buy_and_hold_v1(STORY, costs("1"), capital=D(1000))
        self.assertAlmostEqual(result.equity[-1], D(1000) / D("1.01") * 97 / 99 * D("0.99"), 9)
        self.assertAlmostEqual(result.trades[0].net, result.equity[-1] - 1000, 9)


class TruthTests(unittest.TestCase):
    def test_unknown_is_not_false(self) -> None:
        bars = flat_bars(["101"] * 6)
        average = {"features": {"m": {"kind": "sma", "length": "4"}}}
        # Without a value for the average, "not above it" is unknown too, so nothing is bought during warm-up.
        result = run(bars, **average, long_entry={"not": {"left": "m", "op": ">", "right": "200"}}, long_exit=NEVER)
        self.assertEqual((result.trades[0].opened_at - START).days, 4)
        known = run(bars, **average, long_entry={"any": [ALWAYS, {"left": "m", "op": ">", "right": "0"}]}, long_exit=NEVER)
        self.assertEqual((known.trades[0].opened_at - START).days, 1)

    def test_a_value_without_variation_is_undefined(self) -> None:
        bars = flat_bars(["100"] * 30)
        for kind in ("zscore", "rsi", "efficiency_percent", "channel_percent", "autocorrelation"):
            self.assertEqual(set(feature_line_v1(bars, (kind, (5,)))), {None}, kind)
        self.assertEqual(feature_line_v1(bars, ("volatility_percent", (5,)))[-1], 0)

    def test_running_windows_equal_the_definition(self) -> None:
        bars = random_bars(160, 11, decimals=1)
        returns = [b / a - 1 for a, b in zip(bars.close, bars.close[1:], strict=False)]
        for n in (3, 8, 40):
            lines = {kind: feature_line_v1(bars, (kind, (n,))) for kind in ("autocorrelation", "highest", "lowest", "channel_percent")}
            for i in range(n, bars.size):
                part = returns[i - n:i]
                centred = [value - sum(part) / n for value in part]
                expected = sum(a * b for a, b in itertools.pairwise(centred)) / sum(value * value for value in centred)
                self.assertAlmostEqual(lines["autocorrelation"][i], expected, 20)
                self.assertEqual((lines["highest"][i], lines["lowest"][i]), (max(bars.high[i - n:i]), min(bars.low[i - n:i])))
                top, bottom = max(bars.high[i - n + 1:i + 1]), min(bars.low[i - n + 1:i + 1])
                self.assertAlmostEqual(lines["channel_percent"][i], 100 * (bars.close[i] - bottom) / (top - bottom), 20)

    def test_equal_averages_do_not_cross(self) -> None:
        bars = flat_bars(["100.1"] * 20)
        result = run(bars, features={"a": {"kind": "sma", "length": "3"}, "b": {"kind": "sma", "length": "7"}},
                     long_entry={"left": "a", "op": ">", "right": "b"}, long_exit={"left": "a", "op": "<", "right": "b"})
        self.assertEqual(result.trades, ())


def marked(rows: tuple[tuple[str, str, str, str], ...], marks: tuple[tuple[str, str, str, str], ...]) -> BarSeriesV1:
    """Traded bars and their published marks, one row each."""
    return with_marks_v1(series(*rows), [(START + timedelta(days=i), *map(D, row)) for i, row in enumerate(marks)])


SHORT: dict[str, Any] = {"long_entry": None, "long_exit": None, "short_entry": ALWAYS, "short_exit": NEVER}


def margined(bars: BarSeriesV1, rate: str | None, per_side: str = "0", funding: Any = None, **changes: Any) -> RuleRunV1:
    strategy = parse_rule_strategy_v1(document(**changes)).resolve({})
    terms = None if rate is None else MarginTermsV1(D(rate), "test")
    return run_rule_strategy_v1(bars, strategy, costs(per_side), capital=D(1000), margin=terms, funding=funding)


class MarkPriceTests(unittest.TestCase):
    """A-7: liquidation at the mark price with a declared maintenance rate; stops on traded prices."""

    def test_a_liquidation_at_a_pending_exit_closes_no_trade_after_it(self):
        flat = ("100", "100", "100", "100")
        bars = marked((flat, flat, flat), (flat, flat, ("200", "200", "100", "100")))
        run = margined(bars, "0.05", **SHORT, exits={"max_holding_bars": "1"})
        self.assertEqual((run.liquidated, run.ruined, run.equity[-1]), (True, True, D(0)))
        self.assertEqual(run.trades, ())  # the account is lost at the open; nothing is closed at the end of the window
        import numpy as np

        from trade_platform.rule_strategy_kernel_v1 import RuleKernelV1
        found = RuleKernelV1(bars).evaluate_points(parse_rule_strategy_v1(document(**SHORT, exits={"max_holding_bars": "1"})),
                                                   np.zeros(1, dtype=np.int64), costs("0"), start=0, stop=3, blocks=1,
                                                   margin=MarginTermsV1(D("0.05"), "test"))
        self.assertEqual((int(found.trades[0]), bool(found.liquidated[0])), (0, True))

    def liquidation_price(self, side: str, rate: str) -> Decimal:
        # The independent calculator: one position of 10 units at 100, with the whole account of 1000 behind it.
        answer = calculate_liquidation({"side": side, "entry_price": "100", "quantity": "10", "contract_multiplier": "1",
                                        "margin": "1000", "maintenance_percent": str(D(rate) * 100), "maintenance_deduction": "0",
                                        "liquidation_fee_percent": "0"})
        return D(str(answer["liquidation_price"]))

    def test_a_short_is_liquidated_where_the_calculator_says(self) -> None:
        price = self.liquidation_price("SHORT", "0.05")  # 2000 / (10 * 1.05) = 190.476...
        self.assertAlmostEqual(price, D(2000) / D("10.5"), 6)
        traded = (("100", "100", "100", "100"), ("100", "101", "99", "100"), ("100", "100", "100", "100"))
        for high, lost in ((price - D("0.01"), False), (price + D("0.01"), True)):
            bars = marked(traded, (("100", "100", "100", "100"), ("100", str(high), "99", "100"), ("100", "100", "100", "100")))
            result = margined(bars, "0.05", **SHORT)
            self.assertEqual((result.ruined, result.liquidated), (lost, lost), high)
            self.assertEqual(result.liquidation_basis, "MARK")
            if lost:
                self.assertEqual((result.equity[-1], len(result.equity)), (D(0), 2))
            else:
                # Equity at the worst mark over the value there: (2000 - 10 high) / (10 high), just above the rate.
                self.assertAlmostEqual(result.lowest_margin_ratio, ((2000 - 10 * high) / (10 * high)).quantize(D("1E-12")), 11)

    def test_a_long_is_liquidated_only_once_funding_has_used_its_margin(self) -> None:
        # Fully paid, a long position keeps its whole value as equity: no rate below 100 % liquidates it by price alone.
        self.assertEqual(calculate_liquidation({"side": "LONG", "entry_price": "100", "quantity": "10", "contract_multiplier": "1",
                                                "margin": "1000", "maintenance_percent": "5", "maintenance_deduction": "0",
                                                "liquidation_fee_percent": "0"})["liquidation_price"], None)
        crash = (("100", "100", "100", "100"), ("100", "100", "100", "100"), ("100", "100", "2", "3"), ("3", "3", "3", "3"))
        held = margined(marked(crash, crash), "0.05", long_entry=ALWAYS, long_exit=NEVER)
        self.assertFalse(held.ruined)
        self.assertAlmostEqual(held.lowest_margin_ratio, D(1), 9)
        # Funding of 10 % at the open of bar 2 takes 100 of the 1000: equity at a mark of 9 is 10 * 9 - 100 + ... <= 5 % of 90.
        payments = funding_series_v1([(START + timedelta(days=d), D(rate), D(100), DAY) for d, rate in enumerate(("0", "0", "0.1", "0", "0"))])
        drop = (("100", "100", "100", "100"), ("100", "100", "100", "100"), ("100", "100", "10", "12"), ("12", "12", "12", "12"))
        lost = margined(marked(drop, drop), "0.05", funding=payments, long_entry=ALWAYS, long_exit=NEVER)
        # At 10: equity 1000 - 100 (paid) + 10 * (10 - 100) = 0, needed 5 % of 100 = 5.
        self.assertEqual((lost.ruined, lost.liquidated, len(lost.equity)), (True, True, 3))

    def test_a_traded_wick_without_a_mark_wick_does_not_ruin(self) -> None:
        # ETHUSDT on 2020-03-13: traded far above while the mark stayed near; only the mark liquidates.
        traded = (("100", "100", "100", "100"), ("100", "260", "99", "100"), ("100", "100", "100", "100"))
        marks = (("100", "100", "100", "100"), ("100", "103", "99", "100"), ("100", "100", "100", "100"))
        old = run(series(*traded), **SHORT)
        new = margined(marked(traded, marks), "0.05", **SHORT)
        self.assertEqual((old.ruined, old.liquidation_basis), (True, "TRADED"))  # what the traded prices said
        self.assertEqual((new.ruined, new.liquidated, new.equity[-1]), (False, False, D(1000)))
        # And the reverse: a mark wick with calm trades liquidates.
        spike = margined(marked(marks, traded), "0.05", **SHORT)
        self.assertEqual((spike.ruined, spike.liquidated), (True, True))

    def test_a_stop_on_traded_prices_against_a_mark_liquidation_in_one_bar(self) -> None:
        traded = (("100", "100", "100", "100"), ("100", "110", "99", "100"), ("100", "100", "100", "100"))
        marks = (("100", "100", "100", "100"), ("100", "200", "99", "100"), ("100", "100", "100", "100"))
        result = margined(marked(traded, marks), "0.05", **SHORT, exits={"stop_loss_percent": "5"})
        # Which came first cannot be told: the worse one is taken and counted.
        self.assertEqual((result.ruined, result.liquidated, result.ambiguous_liquidations), (True, True, 1))
        # On one price series the stop is passed first, so it is taken.
        alone = margined(series(*marks), "0.05", **SHORT, exits={"stop_loss_percent": "5"})
        self.assertEqual((alone.ruined, alone.trades[0].exit_price, alone.trades[0].exit_reason), (False, D(105), "STOP_LOSS"))
        # A stop beyond the liquidation price on one series is never reached.
        far = margined(series(*marks), "0.05", **SHORT, exits={"stop_loss_percent": "95"})
        self.assertEqual((far.ruined, far.liquidated, far.trades), (True, True, ()))

    def test_a_gap_beyond_the_stop_is_judged_at_the_mark_of_the_open(self) -> None:
        traded = (("100", "100", "100", "100"), ("100", "100", "100", "100"), ("150", "150", "150", "150"), ("150", "150", "150", "150"))
        marks = (("100", "100", "100", "100"), ("100", "100", "100", "100"), ("195", "195", "195", "195"), ("150", "150", "150", "150"))
        result = margined(marked(traded, marks), "0.05", **SHORT, exits={"stop_loss_percent": "5"})
        self.assertEqual((result.ruined, result.liquidated, result.ambiguous_liquidations), (True, True, 0))
        calm = margined(marked(traded, traded), "0.05", **SHORT, exits={"stop_loss_percent": "5"})
        self.assertEqual((calm.ruined, calm.trades[0].exit_price, calm.trades[0].exit_reason), (False, D(150), "STOP_LOSS"))
        self.assertAlmostEqual(calm.equity[-1], D(500), 9)  # filled at the open of the gap, not at the stop

    def test_a_liquidated_account_is_lost_for_good(self) -> None:
        # After the liquidation the prices fall back far below the entry; a short would earn, but nothing is left to trade.
        traded = (("100", "100", "100", "100"), ("100", "196", "99", "150"), ("50", "50", "50", "50"), ("10", "10", "10", "10"))
        result = margined(marked(traded, traded), "0.05", **SHORT)
        self.assertEqual((result.ruined, result.liquidated, len(result.equity), result.equity[-1]), (True, True, 2, D(0)))
        self.assertEqual(measures_v1(result)["net_return"], D(-1))

    def test_costs_and_funding_reconcile_with_the_equity(self) -> None:
        payments = funding_series_v1([(START + timedelta(days=d), D(rate), D(100), DAY) for d, rate in enumerate(("0", "0.001", "-0.002", "0.003", "0", "0", "0"))])
        rows = (("100", "100", "100", "100"), ("100", "104", "97", "101"), ("101", "130", "99", "120"), ("120", "121", "110", "111"),
                ("111", "112", "100", "100"), ("100", "100", "100", "100"))
        result = margined(marked(rows, rows), "0.05", per_side="0.1", funding=payments, short_entry=ALWAYS, short_exit=NEVER,
                          long_entry=None, long_exit=None, exits={"max_holding_bars": "3"})
        self.assertFalse(result.ruined)
        total = sum((t.net for t in result.trades), D(0))
        self.assertAlmostEqual(result.equity[-1] - D(1000), total, 9)

    def test_missing_or_misaligned_marks_are_refused(self) -> None:
        rows = (("100", "100", "100", "100"), ("100", "101", "99", "100"))
        with self.assertRaisesRegex(RuleStrategyEngineError, "mark_price_missing"):
            with_marks_v1(series(*rows), [(START, *map(D, rows[0]))])
        with self.assertRaisesRegex(RuleStrategyEngineError, "mark_price_without_a_bar"):
            with_marks_v1(series(*rows), [(START + timedelta(days=i), *map(D, rows[0])) for i in range(3)])
        with self.assertRaisesRegex(RuleStrategyEngineError, "mark_values_contradict"):
            with_marks_v1(series(*rows), [(START + timedelta(days=i), D(100), D(99), D(101), D(100)) for i in range(2)])
        with self.assertRaisesRegex(RuleStrategyEngineError, "mark_price_missing"):
            with_marks_v1(series(*rows), [(START + timedelta(days=i, hours=1), *map(D, rows[0])) for i in range(2)])
        payments = funding_series_v1([(START + timedelta(days=d), D(0), D(100), DAY) for d in range(3)])
        with self.assertRaisesRegex(RuleStrategyEngineError, "mark_price_required_with_funding"):
            margined(series(*rows), None, funding=payments)
        with self.assertRaisesRegex(RuleStrategyEngineError, "bars_carry_published_marks"):
            invented_marks_v1(marked(rows, rows))
        for rate, source in (("1", "x"), ("-0.1", "x"), ("0.05", " ")):
            with self.assertRaises(RuleStrategyEngineError):
                MarginTermsV1(D(rate), source)

    def test_spot_and_long_only_equity_are_unchanged(self) -> None:
        bars = random_bars(300, 4)
        strategy = {"features": {"m": {"kind": "sma", "length": "10"}}, "long_entry": {"left": "close", "op": ">", "right": "m"},
                    "long_exit": {"left": "close", "op": "<", "right": "m"}, "exits": {"stop_loss_percent": "3"}}
        traded = run(bars, "0.1", **strategy)
        self.assertEqual(traded.liquidation_basis, "TRADED")
        # The same prices as their own mark (an invented market) and as published marks give the same account.
        for same in (invented_marks_v1(bars), with_marks_v1(bars, zip(bars.open_at, bars.open, bars.high, bars.low, bars.close, strict=True))):
            again = run(same, "0.1", **strategy)
            self.assertEqual((again.equity, again.trades), (traded.equity, traded.trades))
        self.assertGreater(traded.lowest_margin_ratio, D("0.99"))


class CausalityTests(unittest.TestCase):
    def test_no_feature_and_no_result_depends_on_later_bars(self) -> None:
        full = funded(random_bars(160, 5, gaps=(60,)))
        for cut in (90, 131):
            rows = list(zip(full.open_at, full.open, full.high, full.low, full.close, full.volume, strict=True))
            changed = [(at, *(value * 3 for value in values)) for at, *values in rows[cut:]]
            assert full.paid is not None
            other = replace(continuous_bars_v1([*rows[:cut], *changed], step_seconds=DAY), paid=(*full.paid[:cut], *(D(9) for _ in full.paid[cut:])),
                            mark_source=full.mark_source)
            for kind, item in FEATURES_V1.items():
                key = (kind, (5, 12)[:len(item.lengths)])
                self.assertEqual(feature_line_v1(full, key)[:cut], feature_line_v1(other, key)[:cut], kind)
            rules: dict[str, Any] = {
                "features": {"m": {"kind": "sma", "length": "5"}}, "long_entry": {"left": "close", "op": ">", "right": "m"},
                "long_exit": {"left": "close", "op": "<", "right": "m"}, "exits": {"trailing_stop_percent": "3"}, "stop": cut}
            self.assertEqual(run(full, "0.1", **rules), run(other, "0.1", **rules))

    def test_funding_by_hand(self) -> None:
        # Payments at the opens of the first and third bar, at the close of the third and inside the hole after it.
        bars = continuous_bars_v1([bar(i, "100", "100", "100", "100", step=28_800) for i in (0, 1, 2, 5, 6)], step_seconds=28_800)
        records = funding_series_v1([(START + timedelta(hours=8 * i), D(rate), D(100), 28_800)
                                     for i, rate in enumerate(("0.0001", "0", "0.0003", "0.05", "0.05", "-0.0002", "0", "0.07"))])
        paid = with_funding_v1(bars, records)
        self.assertEqual(paid.paid, (D("0.0001"), D(0), D("0.0003"), D("-0.0002"), D(0)))
        # 0.01 % three times a day is 10.95 % a year; after the hole the count begins again.
        self.assertEqual(feature_line_v1(paid, ("funding_percent_per_year", (1,)))[0], D("10.95"))
        self.assertEqual(feature_line_v1(paid, ("funding_percent_per_year", (2,))), [None, D("5.475"), D("16.425"), None, D("-10.95")])
        with self.assertRaisesRegex(RuleStrategyEngineError, "bars_carry_no_funding"):
            feature_line_v1(bars, ("funding_percent_per_year", (1,)))
        with self.assertRaisesRegex(FundingSeriesError, "funding_ends_before_the_window"):
            with_funding_v1(bars, funding_series_v1([(START, D(0), D(100), 28_800)]))

    def test_indicators_match_the_chart(self) -> None:
        bars = random_bars(120, 9, gaps=(50,))
        chart = [IndicatorBarV1(at, h, lo, c, v) for at, h, lo, c, v in
                 zip(bars.open_at, bars.high, bars.low, bars.close, bars.volume, strict=True)]
        for kind in ("sma", "ema", "rsi"):
            (line,) = compute_indicator_v1(parse_indicator_spec_v1(f"{kind}:14"), chart, step_seconds=DAY, session=None)
            for ours, theirs in zip(feature_line_v1(bars, (kind, (14,))), line.values, strict=True):
                self.assertEqual(ours is None, theirs is None, kind)
                if ours is not None and theirs is not None:
                    self.assertLess(abs(ours - theirs), D("1E-7"))


class AccountingTests(unittest.TestCase):
    def test_profit_reconciles_with_the_trades(self) -> None:
        bars = random_bars(400, 2, gaps=(150,))
        result = run(bars, "0.1", "8", long_entry={"left": "close", "op": ">", "right": "open"},
                     long_exit={"left": "close", "op": "<", "right": "open"},
                     short_entry={"left": "close", "op": "<", "right": "open"}, short_exit=None,
                     exits={"stop_loss_percent": "2", "take_profit_percent": "3"},
                     sizing={"kind": "fraction", "fraction": "0.6"})
        measures = measures_v1(result)
        self.assertGreater(len(result.trades), 50)
        self.assertAlmostEqual(sum((t.net for t in result.trades), D(0)), result.equity[-1] - 1000, 8)
        gross, paid, carry, net = (measures[k] for k in ("gross_profit", "trading_cost", "carry", "net_profit"))
        assert isinstance(gross, Decimal) and isinstance(paid, Decimal) and isinstance(carry, Decimal)
        assert isinstance(net, Decimal)
        self.assertAlmostEqual(gross - paid - carry, net, 8)
        compound = D(1)
        for _, value in yearly_returns_v1(result):
            compound *= 1 + value
        total = measures["net_return"]
        assert isinstance(total, Decimal)
        self.assertAlmostEqual(compound - 1, total, 9)

    def test_undefined_measures_are_none(self) -> None:
        measures = measures_v1(run(flat_bars(["99"] * 10)))
        for name in ("sharpe", "sortino", "calmar", "win_rate", "profit_factor", "average_trade", "yearly_return"):
            self.assertIsNone(measures[name], name)
        self.assertEqual((measures["net_return"], measures["trades"]), (D(0), 0))

    def test_bad_input_is_refused(self) -> None:
        with self.assertRaises(RuleStrategyRefused):
            parse_costs_v1({"fee_percent": "0.1"})  # four costs are not stated
        with self.assertRaises(RuleStrategyEngineError):
            run(STORY, start=5, stop=6)
        for rows in ([bar(0, "1", "1", "1", "1")], [bar(1, "1", "1", "1", "1"), bar(0, "1", "1", "1", "1")],
                     [bar(0, "1", "1", "1", "1"), bar(1, "2", "1", "1", "1")],
                     [bar(0, "1", "1", "1", "1"), bar(1, "0", "0", "0", "0")]):
            with self.assertRaises(RuleStrategyEngineError):
                continuous_bars_v1(rows, step_seconds=DAY)


if __name__ == "__main__":
    unittest.main()
