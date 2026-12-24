"""Testing a rotation or a pair from the terminal: the answer, its warnings, the refusals and the route's guards."""

from __future__ import annotations

import unittest
from datetime import timedelta
from decimal import Decimal
from typing import Any, ClassVar
from unittest.mock import patch

from tests import test_strategy_builder_v1 as single
from tests.rule_strategy_fixtures import random_bars
from tests.test_multi_market_engine_v1 import pair, rotation
from tests.test_multi_market_luck_v1 import MOMENTUM, trending
from trade_platform import multi_market_builder_v1 as page
from trade_platform.instrument_chart_v1 import (
    ChartCandlesView,
    ChartCandleView,
    ChartCoverageView,
    ChartSeriesRefView,
)
from trade_platform.multi_market_engine_v1 import SURVIVORS_V1, parse_multi_market_strategy_v1
from trade_platform.rule_strategy_engine_v1 import BarSeriesV1, CostAssumptionsV1
from trade_platform.rule_strategy_v1 import RuleStrategyRefused
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1


def view(name: str, bars: BarSeriesV1, *, first: int = 0, tier: str = "T0_SYNTHETIC", move: timedelta = timedelta(0)) -> ChartCandlesView:
    ref = ChartSeriesRefView(manifest_hash=(name * 64)[:64], frame_kind="T4_OHLCV_1M", label=f"{name} label", dataset_version_id="0" * 32,  # type: ignore[arg-type]
                             instrument=name, row_count=bars.size, tier_ceiling=tier, timeframes=["1d"])
    items = [ChartCandleView(open_at=bars.open_at[i] + move, close_at=bars.close_at[i] + move, first_bar_at=bars.open_at[i],
                             last_bar_at=bars.open_at[i], bar_count=1, expected_bar_count=1, complete=i != first, open=str(bars.open[i]),
                             high=str(bars.high[i]), low=str(bars.low[i]), close=str(bars.close[i]), volume=str(bars.volume[i]))
             for i in range(first, bars.size)]
    return ChartCandlesView(
        state="AVAILABLE", series=ref, timeframe="1d", candles=items, partial_candles=0, gaps=[], end=None, earlier_end=None,
        limitations=[], coverage=ChartCoverageView(
            first_bar_at=None, last_bar_close_at=None, source_bars=bars.size, source_bar_seconds=60, expected_source_bars=bars.size,
            missing_source_bars=0, holdout_boundary=None))


def markets(edge: float = 1.0, late: int = 0) -> list[ChartCandlesView]:
    return [view(item.name, item.bars, first=late if item.name == "M7" else 0) for item in trending(1, edge).markets]


def answer(views: list[ChartCandlesView], raw: dict[str, Any], check: str = "30") -> dict[str, Any]:
    return page.build_multi_market_test_v1(views, parse_multi_market_strategy_v1(raw), CostAssumptionsV1(*map(Decimal, single.COSTS.values())),
                                           capital=Decimal(1000), check_percent=Decimal(check))


class AnswerTests(unittest.TestCase):
    def test_a_rotation_with_an_edge(self) -> None:
        body = answer(markets(), MOMENTUM)
        self.assertEqual((body["kind"], body["authority"], body["data"]["warm_up"]), ("rotation", "RESEARCH_ONLY", 10))
        self.assertEqual((body["luck"]["runs"], body["luck"]["as_good"], body["luck"]["chance"]), (99, 0, "0.0100"))
        self.assertEqual(body["data"]["check_from"], body["data"]["build_to"])
        self.assertEqual(body["build"]["bars"] + body["check"]["bars"] + 10, 400)
        self.assertEqual([day["offset_bars"] for day in body["other_days"]], [0, 1, 2, 3, 4])
        own = next(day for day in body["other_days"] if day["own"])
        self.assertEqual(own["net_return"], body["build"]["net_return"])
        self.assertAlmostEqual(sum(float(item["net"]) for item in body["markets"]), float(body["build"]["net_profit"]), 5)
        self.assertEqual(sum(item["trades"] for item in body["markets"]), body["build"]["trades"])
        self.assertIn(SURVIVORS_V1, body["limitations"])
        self.assertEqual(body["limitations"][-1], "These prices are generated. They say nothing about a market.")
        self.assertEqual(body["markets"][0]["notes"], ["1 of 400 candles lack some of their minutes. Their highest and lowest price may be wrong."])
        self.assertEqual(body["curve"][-1]["at"], body["data"]["build_to"])

    def test_later_candles_do_not_change_the_first_part(self) -> None:
        one = answer(markets(), MOMENTUM)
        changed = markets()
        for item in changed:
            for candle in item.candles[-one["check"]["bars"]:]:
                candle.open = candle.high = candle.low = candle.close = "500"
        two = answer(changed, MOMENTUM)
        for part in ("build", "build_simple", "luck", "other_days", "curve", "trades"):
            self.assertEqual(one[part], two[part])
        self.assertNotEqual(one["check"], two["check"])
        self.assertIsNone(answer(markets(), MOMENTUM, "0")["check"])

    def test_a_ranking_without_an_edge_is_called_luck(self) -> None:
        body = answer(markets(0.0), MOMENTUM)
        self.assertGreater(Decimal(body["luck"]["chance"]), Decimal("0.05"))
        self.assertTrue(any("The ranking has not shown that it helps." in note for note in body["notes"]))

    def test_the_first_decision_waits_for_enough_markets(self) -> None:
        late = markets(late=60)
        self.assertEqual(answer(late, MOMENTUM)["data"]["warm_up"], 10)
        all_eight = answer(late, {**MOMENTUM, "minimum_markets": "8"})
        self.assertEqual((all_eight["data"]["warm_up"], all_eight["markets"][7]["candles"]), (70, 340))

    def test_a_pair(self) -> None:
        two = [view("A", random_bars(300, 1)), view("B", random_bars(300, 2))]
        body = answer(two, pair(length="20"))
        self.assertEqual((body["kind"], body["luck"]["runs"], body["other_days"], body["data"]["warm_up"]), ("pair", 99, [], 19))
        self.assertGreater(Decimal(body["luck"]["chance"]), Decimal("0.05"))
        self.assertIn(f"With the same price moves in a random order, {body['luck']['as_good']} of 99 runs did at least as well. "
                      "The ratio has not shown that it comes back to its average.", body["notes"])
        with patch.object(page, "MAX_WORK_HERE_V1", 4 * 600 * 25):  # the ratio is worked out again in every run
            self.assertEqual(answer(two, pair(length="20"))["luck"]["runs"], 25)
        self.assertGreater(body["build"]["trades"], 5)
        with self.assertRaisesRegex(RuleStrategyRefused, "a_pair_needs_two"):
            answer(markets(), pair())

    def test_a_strategy_that_never_trades_says_so(self) -> None:
        never = {**MOMENTUM, "long": {"count": "2", "keep": "2", "only_if": {"left": "move", "op": ">", "right": "9999"}}}
        body = answer(markets(), never)
        self.assertEqual((body["notes"], body["luck"], body["words"]),
                         (["The rules never opened a position."], None, {"long": "return_percent(10) is above 9999"}))

    def test_refusals(self) -> None:
        good = random_bars(120, 1)
        for views, raw, code in (
            ([view("A", good), view("A", good)], rotation(), "market_named_twice"),
            ([view("A", good), view("B", good, move=timedelta(hours=1))], rotation(), "markets_do_not_fit"),
            ([view("A", good), view("B", good)], rotation(minimum_markets="3"), "too_few_markets"),
            ([view("A", good), view("B", good, first=80)], rotation(), "too_few_candles"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(RuleStrategyRefused, code):
                answer(views, raw)
        with patch.object(page, "MAX_WORK_HERE_V1", 240 * 25):
            self.assertEqual(answer([view("A", good), view("B", good)], rotation())["luck"]["runs"], 25)
        with patch.object(page, "MAX_WORK_HERE_V1", 240 * 18), self.assertRaisesRegex(RuleStrategyRefused, "too_much_work"):
            answer([view("A", good), view("B", good)], rotation())

    def test_the_holdout_is_never_tested(self) -> None:
        bars = random_bars(200, 1)
        move = UNTOUCHED_HOLDOUT_BOUNDARY_V1 - bars.close_at[149]
        body = answer([view("A", bars, move=move), view("B", random_bars(200, 2), move=move)], rotation())
        self.assertEqual((body["data"]["candles"], body["data"]["check_to"]), (150, UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat()))
        self.assertIn("50 later candles were left out. They are kept closed for one final test.", body["markets"][0]["notes"])


class MarketsRouteTests(unittest.TestCase):
    """The guards of the route, on the app of the single-market builder."""

    URL = "/strategy-builder/markets-test"
    HEADERS: ClassVar[dict[str, str]] = {"Authorization": "Bearer test-token"}

    def setUp(self) -> None:
        self.app = single.RouteTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)

    def body(self, **changes: Any) -> dict[str, Any]:
        return {"markets": ["a" * 64, "b" * 64], "timeframe": "1m", "strategy": rotation(), "costs": single.COSTS, "capital": "1000",
                "check_percent": "30", **changes}

    def test_guards_and_refusals(self) -> None:
        client = self.app.client()
        self.assertIn(client.post(self.URL, json=self.body()).status_code, (401, 403))
        self.assertEqual(self.app.client(False).post(self.URL, json=self.body(), headers=self.HEADERS).status_code, 503)
        self.assertEqual(client.post(self.URL, json={"live": "yes"}, headers=self.HEADERS).status_code, 422)
        empty = client.post(self.URL, json={}, headers=self.HEADERS)
        fields = {reason["field"] for reason in empty.json()["detail"]["reasons"]}
        self.assertLessEqual({"markets", "timeframe", "capital", "check_percent", "fee_percent", "schema"}, fields)
        for change, field in (({"check_percent": "51"}, "check_percent"), ({"markets": [f"{i:064x}" for i in range(13)]}, "markets")):
            refused = client.post(self.URL, json=self.body(**change), headers=self.HEADERS)
            self.assertEqual((refused.status_code, [r["field"] for r in refused.json()["detail"]["reasons"]]), (422, [field]))
        # The catalogue of this app knows one series, so both choices are the same market.
        same = client.post(self.URL, json=self.body(), headers=self.HEADERS)
        self.assertEqual((same.status_code, same.json()["detail"]["reasons"][0]["code"]), (422, "market_named_twice"))

    def test_the_places_are_shared_with_the_single_market_tests(self) -> None:
        with patch.object(single.builder, "MAX_AT_ONCE_V1", 0):
            busy = self.app.client().post(self.URL, json=self.body(), headers=self.HEADERS)
        self.assertEqual(busy.status_code, 429)

    def test_two_markets_are_read_and_tested(self) -> None:
        two = iter([view("A", random_bars(200, 1)), view("B", random_bars(200, 2))] * 3)
        with patch.object(page, "read_test_candles_v1", side_effect=lambda *_: next(two)):
            client = self.app.client()
            for _ in range(3):  # more often than tests may run at once: the places are given back
                response = client.post(self.URL, json=self.body(), headers=self.HEADERS)
                self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["name"] for item in response.json()["markets"]], ["A", "B"])


if __name__ == "__main__":
    unittest.main()
