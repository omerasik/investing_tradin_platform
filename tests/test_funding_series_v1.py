"""Dated funding: records without holes, payments worked out by hand, and one answer from both engines and the campaign."""

from __future__ import annotations

import importlib.util
import json
import random
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

from tests.rule_strategy_fixtures import DAY, START, bar, costs, document
from tests.rule_strategy_fixtures import flat_bars as _flat_bars
from tests.rule_strategy_fixtures import random_bars as _random_bars
from trade_platform.funding_series_v1 import (
    FundingSeriesError,
    FundingSeriesV1,
    funding_by_bar_v1,
    funding_series_v1,
)
from trade_platform.rule_strategy_engine_v1 import (
    AccountBarV1,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    RuleStrategyEngineError,
    buy_and_hold_v1,
    invented_marks_v1,
    measures_v1,
    run_rule_strategy_v1,
)
from trade_platform.rule_strategy_engine_v1 import continuous_bars_v1 as _continuous_bars_v1
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1


# Funding is paid on perpetual contracts, which need a mark price: these invented bars declare theirs (A-7).
def continuous_bars_v1(*args: Any, **kwargs: Any) -> BarSeriesV1:
    return invented_marks_v1(_continuous_bars_v1(*args, **kwargs))


def flat_bars(*args: Any, **kwargs: Any) -> BarSeriesV1:
    return invented_marks_v1(_flat_bars(*args, **kwargs))


def random_bars(*args: Any, **kwargs: Any) -> BarSeriesV1:
    return invented_marks_v1(_random_bars(*args, **kwargs))

D = Decimal
HOUR = 3_600
EIGHT = 8 * HOUR
HAS_ANALYTICS = importlib.util.find_spec("numba") is not None and importlib.util.find_spec("numpy") is not None
ALWAYS = {"left": "close", "op": ">", "right": "0"}


def funding(rates: list[str], *, price: str = "100", first: int = 0, step: int = EIGHT) -> FundingSeriesV1:
    """One payment every ``step`` seconds from ``first`` seconds after the first bar opens."""
    return funding_series_v1([(START + timedelta(seconds=first + i * step), D(rate), D(price), step) for i, rate in enumerate(rates)])


def daily(count: int, **at: str) -> FundingSeriesV1:
    """Three payments a day that are zero except those named ``d<day>_<hour>``."""
    rates = ["0"] * (3 * count + 1)
    for name, rate in at.items():
        day, hour = name[1:].split("_")
        rates[3 * int(day) + int(hour) // 8] = rate
    return funding(rates)


def random_funding(bars: BarSeriesV1, seed: int, *, step: int = EIGHT, size: float = 0.004) -> FundingSeriesV1:
    rng = random.Random(seed)
    count = int((bars.close_at[-1] - bars.open_at[0]).total_seconds()) // step + 1
    return funding_series_v1([(bars.open_at[0] + timedelta(seconds=i * step), D(str(round(rng.gauss(0, size), 6))),
                               D(rng.randint(80, 120)), step) for i in range(count)])


def run(bars: BarSeriesV1, paid: FundingSeriesV1 | None, *, per_side: str = "0", book: list[AccountBarV1] | None = None,
        start: int = 0, stop: int | None = None, **changes: Any) -> RuleRunV1:
    strategy = parse_rule_strategy_v1(document(**changes)).resolve({})
    return run_rule_strategy_v1(bars, strategy, costs(per_side), capital=D(1000), funding=paid, book=book, start=start, stop=stop)


class RecordTests(unittest.TestCase):
    def test_a_missing_payment_is_refused(self) -> None:
        rows = [(START + timedelta(hours=8 * i), D("0.0001"), D(100), EIGHT) for i in range(5)]
        self.assertEqual(len(funding_series_v1(rows).at), 5)
        with self.assertRaisesRegex(FundingSeriesError, "missing_or_out_of_order"):
            funding_series_v1([*rows[:2], *rows[3:]])
        with self.assertRaisesRegex(FundingSeriesError, "missing_or_out_of_order"):
            funding_series_v1([rows[1], rows[0]])

    def test_a_venue_may_change_its_interval(self) -> None:
        rows = [(START, D(0), D(1), EIGHT), (START + timedelta(hours=8), D(0), D(1), EIGHT), (START + timedelta(hours=9), D(0), D(1), HOUR)]
        self.assertEqual(funding_series_v1(rows).interval_seconds, (EIGHT, EIGHT, HOUR))

    def test_bad_records_are_refused(self) -> None:
        good = (START, D("0.0001"), D(100), EIGHT)
        for wrong in ((), (good[:3],), ((START.replace(tzinfo=None), *good[1:]),), ((START, 0.0001, D(100), EIGHT),),
                      ((START, D("NaN"), D(100), EIGHT),), ((START, D(1), D(100), EIGHT),), ((START, D(0), D(0), EIGHT),),
                      ((START, D(0), D(100), 0),), ((START, D(0), D(100), True),)):
            with self.assertRaises(FundingSeriesError):
                funding_series_v1(wrong)

    def test_the_identity_covers_every_value(self) -> None:
        base = funding(["0.0001", "0.0002"])
        self.assertEqual(base.content_hash, funding(["0.00010", "0.0002"], price="100.0").content_hash)
        for other in (funding(["0.0001", "0.0003"]), funding(["0.0001", "0.0002"], price="101"),
                      funding(["0.0001", "0.0002"], first=1), funding(["0.0001", "0.0002"], step=HOUR)):
            self.assertNotEqual(base.content_hash, other.content_hash)
        first_interval = funding_series_v1([(START, D("0.0001"), D(100), HOUR), (START + timedelta(hours=8), D("0.0002"), D(100), EIGHT)])
        self.assertNotEqual(base.content_hash, first_interval.content_hash)

    def test_payments_fall_on_their_bar(self) -> None:
        bars = random_bars(4, 1, gaps=(1,))  # days 0, 1, then 5, 6
        paid = funding_by_bar_v1(funding([str(i) + "E-4" for i in range(1, 23)]), bars.open_at, bars.close_at)
        self.assertEqual(paid.at_open, tuple(map(D, ("0.01", "0.04", "0.16", "0.19"))))
        self.assertEqual(paid.inside, tuple(map(D, ("0.05", "0.11", "0.35", "0.41"))))
        self.assertEqual(paid.at_close, tuple(map(D, ("0.04", "0.07", "0.19", "0.22"))))
        mixed = funding_by_bar_v1(funding(["0", "0.01", "-0.03", "0"]), bars.open_at[:1], bars.close_at[:1])
        self.assertEqual((mixed.inside, mixed.long_worst, mixed.short_worst), ((D(-2),), (D(1),), (D(3),)))


class HandWorkedTests(unittest.TestCase):
    """Bars at one price of 100 with 1000 of capital: ten units, so a rate of 0.01 is a payment of ten."""

    bars = flat_bars(["101", *["100"] * 5])
    #: Opens on day 1 and is closed at the open of day 4.
    always: ClassVar[dict[str, Any]] = {"long_entry": ALWAYS, "long_exit": None, "exits": {"max_holding_bars": "3"}, "cooldown_bars": "9"}

    def carry(self, paid: FundingSeriesV1, **changes: Any) -> Decimal:
        result = run(self.bars, paid, **{**self.always, **changes})
        (trade,) = result.trades
        self.assertEqual((trade.opened_at, trade.closed_at), (self.bars.open_at[1], self.bars.open_at[4]))
        self.assertEqual(result.equity[-1], D(1000) - trade.carry)
        self.assertEqual(trade.net, -trade.carry)
        return trade.carry

    def test_only_payments_while_the_position_is_open(self) -> None:
        self.assertEqual(self.carry(daily(6, d0_16="0.01", d4_8="0.01")), 0)
        self.assertEqual(self.carry(daily(6, d1_8="0.01", d2_0="0.02", d3_16="0.03")), 60)
        self.assertEqual(self.carry(daily(6, d1_8="-0.01", d2_0="-0.02", d3_16="-0.03")), -60)

    def test_at_the_instant_of_a_trade_only_a_cost_counts(self) -> None:
        for name in ("d1_0", "d4_0"):
            self.assertEqual(self.carry(daily(6, **{name: "0.01"})), 10)
            self.assertEqual(self.carry(daily(6, **{name: "-0.01"})), 0)

    def test_a_short_receives_what_a_long_pays(self) -> None:
        short = {"long_entry": None, "short_entry": ALWAYS}
        self.assertEqual(self.carry(daily(6, d2_0="0.01", d2_8="-0.03"), **short), 20)
        self.assertEqual(self.carry(daily(6, d1_0="0.01", d4_0="-0.01"), **short), 10)

    def test_a_reversal_pays_once(self) -> None:
        # Long from day 1, short from day 3: whichever side owes the payment of that instant pays it, the other gets nothing.
        bars = flat_bars(["101", "101", "99", "99", "99"])
        for rate in ("0.01", "-0.01"):
            result = run(bars, daily(5, d3_0=rate), long_exit=None, short_entry={"left": "close", "op": "<", "right": "100"})
            self.assertEqual(sorted(trade.carry > 0 for trade in result.trades), [False, True])
            self.assertEqual(min(trade.carry for trade in result.trades), 0)

    def test_the_payment_is_the_value_at_its_own_price(self) -> None:
        paid = funding_series_v1([(START + timedelta(hours=8 * i), D("0.01") if i == 7 else D(0), D(250) if i == 7 else D(100), EIGHT)
                                  for i in range(19)])
        self.assertEqual(self.carry(paid), 25)

    def test_an_exit_somewhere_inside_a_bar(self) -> None:
        bars = continuous_bars_v1([bar(0, "101", "101", "101", "101"), bar(1, "100", "100", "100", "100"),
                                   bar(2, "100", "100", "90", "95"), bar(3, "95", "95", "95", "95")], step_seconds=DAY)
        rules = {**self.always, "exits": {"stop_loss_percent": "5"}}
        for name, rate, carry in (("d2_0", "-0.01", -10), ("d2_0", "0.01", 10), ("d2_8", "0.01", 10), ("d2_8", "-0.01", 0), ("d3_0", "0.01", 0)):
            (trade,) = run(bars, daily(4, **{name: rate}), **rules).trades
            self.assertEqual((trade.exit_price, trade.carry), (D(95), D(carry)), (name, rate))

    def test_an_exit_at_the_open_ends_the_payments(self) -> None:
        bars = continuous_bars_v1([bar(0, "101", "101", "101", "101"), bar(1, "100", "100", "100", "100"),
                                   bar(2, "90", "91", "90", "90"), bar(3, "90", "90", "90", "90")], step_seconds=DAY)
        for name, rate, carry in (("d2_0", "0.01", 10), ("d2_0", "-0.01", 0), ("d2_8", "0.01", 0)):
            (trade,) = run(bars, daily(4, **{name: rate}), **{**self.always, "exits": {"stop_loss_percent": "5"}}).trades
            self.assertEqual((trade.exit_price, trade.carry), (D(90), D(carry)), (name, rate))

    def test_a_position_closed_before_a_hole(self) -> None:
        rows = [bar(i, "101", "101", "101", "101") for i in (0, 1, 5, 6)]
        bars = continuous_bars_v1(rows, step_seconds=DAY)
        for name, rate, paid in (("d2_0", "0.01", True), ("d2_0", "-0.01", False), ("d3_0", "0.01", False)):
            first = run(bars, daily(7, **{name: rate})).trades[0]
            self.assertEqual((first.exit_reason, first.carry > 0), ("DATA_GAP", paid), (name, rate))

    def test_payments_can_ruin(self) -> None:
        result = run(flat_bars(["101"] * 5), daily(5, d2_8="0.6", d2_16="0.6"))
        self.assertTrue(result.ruined)
        self.assertEqual(result.equity, (D(1000), D(1000), D(0)))

    def test_the_account_inside_a_bar(self) -> None:
        book: list[AccountBarV1] = []
        run(self.bars, daily(6, d2_8="0.01", d2_16="-0.03"), book=book, **self.always)
        self.assertEqual((book[2].lowest, book[2].highest, book[2].equity, book[2].balance), (D(990), D(1030), D(1020), D(1020)))

    def test_buy_and_hold(self) -> None:
        bars = flat_bars(["100"] * 4)
        held = buy_and_hold_v1(bars, costs(), capital=D(1000), funding=daily(4, d0_0="0.01", d1_0="0.02", d2_8="-0.03", d4_0="0.04"))
        self.assertEqual(held.equity, (D(990), D(970), D(1000), D(960)))
        self.assertEqual(held.trades[0].carry, 40)
        gifts = buy_and_hold_v1(bars, costs(), capital=D(1000), funding=daily(4, d0_0="-0.01", d4_0="-0.04"))
        self.assertEqual(gifts.equity[-1], 1000)
        part = buy_and_hold_v1(bars, costs(), capital=D(1000), start=1, stop=3, funding=daily(4, d0_8="0.5", d1_8="0.01", d3_8="0.5"))
        self.assertEqual(part.equity, (D(990), D(990)))

    def test_funding_can_use_up_the_account_of_a_holder(self) -> None:
        bars = flat_bars(["100"] * 4)
        held = buy_and_hold_v1(bars, costs(), capital=D(1000), funding=daily(4, d0_8="0.6", d1_8="0.6", d3_8="-0.9"))
        self.assertEqual((held.equity, held.ruined, held.trades), ((D(400), D(0)), True, ()))
        self.assertEqual(measures_v1(held)["net_return"], -1)

    def test_the_same_as_the_flat_rate_when_the_payments_are_level(self) -> None:
        bars = flat_bars(["100"] * 366)
        paid = funding([str(D("0.1") / 365 / 3)] * (3 * 366 + 1))
        flat = buy_and_hold_v1(bars, CostAssumptionsV1(D(0), D(0), D(0), D(10), D(10)), capital=D(1000))
        dated = buy_and_hold_v1(bars, costs(), capital=D(1000), funding=paid)
        self.assertAlmostEqual(flat.equity[-1], dated.equity[-1], 0)


class RefusalTests(unittest.TestCase):
    def test_a_window_that_is_not_covered(self) -> None:
        bars = flat_bars(["100"] * 4)
        full = funding(["0"] * 13)
        run(bars, full)
        for short in (funding(["0"] * 12, first=EIGHT), funding(["0"] * 12)):
            for call in (lambda paid=short: run(bars, paid), lambda paid=short: buy_and_hold_v1(bars, costs(), capital=D(1), funding=paid)):
                with self.assertRaises(FundingSeriesError):
                    call()
        run(bars, funding(["0"] * 12), stop=3)
        run(bars, funding(["0"] * 12, first=EIGHT), start=1)

    def test_a_flat_holding_cost_next_to_it(self) -> None:
        bars, strategy = flat_bars(["100"] * 4), parse_rule_strategy_v1(document()).resolve({})
        for both in (CostAssumptionsV1(D(0), D(0), D(0), D(1), D(0)), CostAssumptionsV1(D(0), D(0), D(0), D(0), D(-1))):
            with self.assertRaisesRegex(RuleStrategyEngineError, "holding_cost_counted_twice"):
                run_rule_strategy_v1(bars, strategy, both, capital=D(1), funding=funding(["0"] * 13))
            with self.assertRaisesRegex(RuleStrategyEngineError, "holding_cost_counted_twice"):
                buy_and_hold_v1(bars, both, capital=D(1), funding=funding(["0"] * 13))


class PropertyTests(unittest.TestCase):
    def test_no_payment_is_the_run_without_funding(self) -> None:
        bars = random_bars(200, 5, gaps=(80,))
        zero = funding(["0"] * (3 * 204 + 1))
        self.assertEqual(run(bars, zero, per_side="0.1"), run(bars, None, per_side="0.1"))

    def test_later_payments_change_nothing_earlier(self) -> None:
        bars = random_bars(120, 6)
        paid = random_funding(bars, 2)
        cut = 3 * 60 + 1
        other = funding_series_v1([(at, rate if i < cut else rate + D("0.01"), price, step) for i, (at, rate, price, step) in
                                   enumerate(zip(paid.at, paid.rate, paid.price, paid.interval_seconds, strict=True))])
        first, second = run(bars, paid), run(bars, other)
        self.assertEqual(first.equity[:60], second.equity[:60])
        self.assertNotEqual(first.equity, second.equity)
        self.assertEqual(run(bars, paid, stop=60).trades, run(bars, other, stop=60).trades)

    def test_profit_reconciles_with_the_trades(self) -> None:
        bars = random_bars(400, 9, gaps=(150,))
        result = run(bars, random_funding(bars, 4), per_side="0.05", short_entry={"left": "close", "op": "<", "right": "100"},
                     exits={"stop_loss_percent": "3", "take_profit_percent": "4"})
        self.assertGreater(len(result.trades), 30)
        self.assertNotEqual(sum(trade.carry for trade in result.trades), 0)
        self.assertAlmostEqual(result.equity[-1] - 1000, sum(trade.net for trade in result.trades), 8)


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class KernelTests(unittest.TestCase):
    def test_both_engines_pay_the_same(self) -> None:
        import numpy as np

        from trade_platform.rule_strategy_kernel_v1 import RuleKernelV1

        cost = CostAssumptionsV1(D("0.05"), D("0.01"), D("0.02"), D(0), D(0))
        rng, trades = random.Random(3), 0

        def chance(value: str) -> str | None:
            return value if rng.random() < 0.5 else None

        for bars, step in ((random_bars(260, 8, gaps=(90,), decimals=0), EIGHT), (random_bars(300, 4, step=HOUR, gaps=(40, 41)), EIGHT),
                           (random_bars(200, 7, volatility=0.2), HOUR)):
            paid = random_funding(bars, step, step=step, size=0.004 if step == EIGHT else 0.03)
            variants = []
            for _ in range(40):
                level = str(rng.randint(90, 110))
                variants.append(parse_rule_strategy_v1(document(
                    long_entry={"left": "close", "op": ">", "right": level}, long_exit={"left": "close", "op": "<", "right": level},
                    short_entry={"left": "close", "op": "<", "right": level} if rng.random() < 0.7 else None,
                    exits={"stop_loss_percent": chance("2"), "take_profit_percent": chance("3"), "trailing_stop_percent": chance("4"),
                           "max_holding_bars": chance("6")}, cooldown_bars=str(rng.randint(0, 2)))).resolve({}))
            fast = RuleKernelV1(bars).evaluate_variants(variants, cost, start=5, stop=bars.size, blocks=4, funding=paid)
            for at, variant in enumerate(variants):
                exact = run_rule_strategy_v1(bars, variant, cost, capital=D(1), start=5, funding=paid)
                measures = measures_v1(exact)
                trades += len(exact.trades)
                self.assertEqual((bool(fast.ruined[at]), int(fast.trades[at])), (exact.ruined, measures["trades"]))
                for name in ("net_return", "max_drawdown", "carry", "trading_cost"):
                    if not exact.ruined or name == "net_return":
                        self.assertAlmostEqual(float(getattr(fast, name)[at]), float(measures[name]), 9, name)
            self.assertGreater(float(np.abs(fast.carry).max()), 0)
        self.assertGreater(trades, 2_000)

    def test_the_kernel_refuses_what_the_engine_refuses(self) -> None:
        from trade_platform.rule_strategy_kernel_v1 import RuleKernelV1

        kernel, variant = RuleKernelV1(flat_bars(["100"] * 4)), parse_rule_strategy_v1(document()).resolve({})
        with self.assertRaises(FundingSeriesError):
            kernel.evaluate_variants([variant], costs(), start=0, stop=4, blocks=1, funding=funding(["0"] * 12))
        with self.assertRaisesRegex(RuleStrategyEngineError, "holding_cost_counted_twice"):
            kernel.evaluate_variants([variant], costs("0", "1"), start=0, stop=4, blocks=1, funding=funding(["0"] * 13))

    def test_another_history_is_not_answered_from_memory(self) -> None:
        from trade_platform.rule_strategy_kernel_v1 import RuleKernelV1

        kernel, variant = RuleKernelV1(flat_bars(["101"] * 4)), parse_rule_strategy_v1(document()).resolve({})
        results = [float(kernel.evaluate_variants([variant], costs(), start=0, stop=4, blocks=1, funding=paid).carry[0])
                   for paid in (daily(4, d2_8="0.01"), daily(4, d2_8="0.02"))]
        self.assertAlmostEqual(results[1], 2 * results[0], 12)


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class CampaignTests(unittest.TestCase):
    def setUp(self) -> None:
        from trade_platform.synthetic_markets_v1 import synthetic_market_v1

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.bars = synthetic_market_v1(seed=3, bars=2_400, persistence=0.35)

    def level(self, rate: str, extra: int = 0) -> FundingSeriesV1:
        step = int((self.bars.close_at[0] - self.bars.open_at[0]).total_seconds())
        return funding_series_v1([(self.bars.open_at[0] + timedelta(seconds=i * step), D(rate), self.bars.open[min(i, self.bars.size - 1)], step)
                                  for i in range(self.bars.size + 1 + extra)])

    def run_it(self, paid: FundingSeriesV1 | None, name: str, workers: int = 1, **changes: Any) -> dict[str, Any]:
        from trade_platform.alpha_discovery_v1 import (
            CampaignV1,
            DiscoveryLedgerV1,
            GatesV1,
            bars_hash_v1,
            run_campaign_v1,
        )
        from trade_platform.alpha_hypotheses_v1 import library_v1

        base: dict[str, Any] = {
            "market": "SYNTHETIC-1", "synthetic": True, "bars_hash": bars_hash_v1(self.bars),
            "hypotheses": library_v1(["trend", "momentum", "reversion"], ["always"], ["signal"], ["long", "both"]),
            "costs": CostAssumptionsV1(*map(D, ("0.05", "0.01", "0.02", "0", "0"))),
            "gates": GatesV1(alpha=0.1, minimum_trades=20, maximum_overfit=0.5, minimum_neighbours=0.5, cost_stress=D(2)),
            "search_start": 260, "search_stop": 1_700, "validation_start": 1_700, "validation_stop": 2_400, "variants_per_hypothesis": 60,
            "seed": 1, "draws": 199, "folds": 3, "incomplete_bars": 0, "funding_hash": None if paid is None else paid.content_hash}
        report = run_campaign_v1(self.bars, CampaignV1(**{**base, **changes}), DiscoveryLedgerV1(self.folder / name),
                                 now=datetime(2026, 6, 1, tzinfo=UTC), funding=paid, workers=workers)
        assert report is not None
        return report

    def test_funding_is_part_of_the_declaration_and_of_every_result(self) -> None:
        plain, paid = self.run_it(None, "a"), self.level("0.0002")
        self.assertNotIn("funding", plain["declaration"])  # campaigns declared before keep their identity
        report = self.run_it(paid, "b")
        self.assertEqual(report["declaration"]["funding"], paid.content_hash)
        self.assertNotEqual(report["campaign_hash"], plain["campaign_hash"])
        self.assertEqual(self.run_it(paid, "c", workers=2), report)
        returns = {result["hypothesis"]: result["net_return"] for result in plain["results"]}
        self.assertTrue(any(result["net_return"] != returns[result["hypothesis"]] for result in report["results"]))
        self.assertFalse(any("ENGINES_DISAGREE" in result["reasons"] for result in report["results"]))
        if plain["validation"]["opened"] and report["validation"]["opened"]:
            self.assertLess(report["validation"]["buy_and_hold"]["net_return"], plain["validation"]["buy_and_hold"]["net_return"])

    def test_the_report_can_be_added_to_the_terminal(self) -> None:
        from trade_platform.strategy_searches_v1 import parse_report_v1

        report = self.run_it(self.level("0.0002"), "a")
        self.assertEqual(parse_report_v1(json.dumps(report)), report)

    def test_what_everybody_received_is_no_timing(self) -> None:
        from trade_platform import alpha_discovery_v1 as discovery

        paid = self.level("-0.003")  # every holder of a long position gets 0.3 % a bar
        campaign = type("C", (), {"seed": 1, "draws": 99, "costs": costs()})()
        with_it, without = (discovery._Searcher(self.bars, campaign, item).market_mean(260, 1_700) for item in (paid, None))
        self.assertAlmostEqual(with_it - without, 0.003, 4)

    def test_refusals(self) -> None:
        from trade_platform.alpha_discovery_v1 import AlphaDiscoveryError

        paid = self.level("0.0001")
        for given, declared in ((paid, None), (None, paid.content_hash), (paid, self.level("0.0002").content_hash)):
            with self.assertRaisesRegex(AlphaDiscoveryError, "funding_is_not_the_declared_one"):
                self.run_it(given, "a", funding_hash=declared)
        with self.assertRaisesRegex(RuleStrategyEngineError, "holding_cost_counted_twice"):
            self.run_it(paid, "a", costs=CostAssumptionsV1(D(0), D(0), D(0), D(1), D(0)))
        far = self.level("0.0001", extra=4_000)
        with self.assertRaisesRegex(AlphaDiscoveryError, "funding_reaches_into_the_untouched_holdout"):
            self.run_it(far, "a")


if __name__ == "__main__":
    unittest.main()
