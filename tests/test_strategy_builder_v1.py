"""Strategy builder: the route's guards, and an answer that keeps build, check and buy-and-hold apart."""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from tests import test_instrument_chart_v1 as chart_fixtures
from tests.rule_strategy_fixtures import document, random_bars
from trade_platform import strategy_builder_v1 as builder
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.instrument_chart_v1 import (
    ChartCandlesView,
    ChartCandleView,
    ChartCoverageView,
    ChartSeriesRefView,
)
from trade_platform.rule_strategy_engine_v1 import CostAssumptionsV1, buy_and_hold_v1
from trade_platform.rule_strategy_v1 import RuleStrategyRefused, parse_rule_strategy_v1
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator
from trade_platform.strategy_builder_v1 import (
    bars_from_candles_v1,
    build_strategy_test_v1,
)
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

COSTS = {"fee_percent": "0.05", "half_spread_percent": "0.01", "slippage_percent": "0.02", "long_carry_percent_per_year": "0",
         "short_carry_percent_per_year": "0"}
AVERAGE: dict[str, Any] = {
    "features": {"m": {"kind": "sma", "length": "$n"}}, "long_entry": {"left": "close", "op": ">", "right": "m"},
    "long_exit": {"left": "close", "op": "<", "right": "m"}, "parameters": {"n": {"type": "integer", "values": ["5", "10", "20"]}}}


def candles(count: int = 600) -> ChartCandlesView:
    bars = random_bars(count, 4)
    ref = ChartSeriesRefView(manifest_hash="a" * 64, frame_kind="T4_OHLCV_1M", label="Test", dataset_version_id="0" * 32,  # type: ignore[arg-type]
                             instrument="X", row_count=count, tier_ceiling="T0_SYNTHETIC", timeframes=["1d"])
    items = [ChartCandleView(open_at=bars.open_at[i], close_at=bars.close_at[i], first_bar_at=bars.open_at[i], last_bar_at=bars.open_at[i],
                             bar_count=1, expected_bar_count=1, complete=True, open=str(bars.open[i]), high=str(bars.high[i]),
                             low=str(bars.low[i]), close=str(bars.close[i]), volume=str(bars.volume[i])) for i in range(count)]
    return ChartCandlesView(
        state="AVAILABLE", series=ref, timeframe="1d", candles=items, partial_candles=0, gaps=[], end=None, earlier_end=None,
        limitations=["Ceiling."], coverage=ChartCoverageView(
            first_bar_at=None, last_bar_close_at=None, source_bars=count, source_bar_seconds=60, expected_source_bars=count,
            missing_source_bars=0, holdout_boundary=None))


def answer(view: ChartCandlesView | None = None, check: str = "30", chosen: dict[str, str] | None = None, **changes: Any) -> dict[str, Any]:
    return build_strategy_test_v1(view or candles(), parse_rule_strategy_v1(document(**{**AVERAGE, **changes})),
                                  CostAssumptionsV1(*map(Decimal, COSTS.values())), capital=Decimal(1000), check_percent=Decimal(check),
                                  chosen=chosen)


class AnswerTests(unittest.TestCase):
    def test_versions_share_one_window_and_the_choice_is_shown(self) -> None:
        body = answer(chosen={"n": "20"})
        self.assertEqual((body["data"]["warm_up"], body["chosen"], len(body["versions"])), (21, {"n": "20"}, 3))
        self.assertEqual(body["versions"][2]["net_return"], body["build"]["net_return"])
        self.assertIn("You compared 3 versions. The best of several always looks better than it is.", body["notes"])
        self.assertEqual(body["words"]["long_entry"], "close is above sma($n)")
        self.assertEqual((body["authority"], body["words"]["short_entry"]), ("RESEARCH_ONLY", "never"))

    def test_the_check_part_is_separate(self) -> None:
        body = answer()
        self.assertEqual(body["data"]["check_from"], body["data"]["build_to"])
        self.assertEqual(body["build"]["bars"] + body["check"]["bars"] + body["data"]["warm_up"], 600)
        self.assertEqual(body["check"]["bars"], 173)
        # Later candles must not change what the build part shows.
        view = candles()
        for candle in view.candles[-173:]:
            candle.open = candle.high = candle.low = candle.close = "500"
        self.assertEqual(answer(view)["build"], body["build"])
        self.assertNotEqual(answer(view)["check"], body["check"])
        self.assertIsNone(answer(check="0")["check"])
        self.assertEqual(body["limitations"][-1], "These prices are generated. They say nothing about a market.")

    def test_curve_and_trades(self) -> None:
        body = answer()
        self.assertEqual(body["curve"][-1]["at"], body["data"]["build_to"])
        self.assertAlmostEqual(float(body["curve"][-1]["strategy"]), 1000 * (1 + float(body["build"]["net_return"])), 1)
        self.assertEqual(sum(body["exits"].values()), body["build"]["trades"])
        self.assertLessEqual(len(body["curve"]), 401)

    def test_refusals(self) -> None:
        def code(**options: Any) -> str:
            with self.assertRaises(RuleStrategyRefused) as caught:
                answer(**options)
            return caught.exception.reasons[0].code

        self.assertEqual(code(view=self._other()), "trading_hours_unknown")
        self.assertEqual(code(view=candles(60)), "too_few_candles")
        self.assertEqual(code(chosen={"n": "7"}), "version_unknown")
        many = {"n": {"type": "integer", "values": [str(n) for n in range(2, 60)]}}
        self.assertEqual(code(parameters=many), "too_many_versions")

    def test_the_holdout_is_never_tested(self) -> None:
        view = candles()
        shift = UNTOUCHED_HOLDOUT_BOUNDARY_V1 - view.candles[499].close_at
        for candle in view.candles:
            candle.open_at, candle.close_at = candle.open_at + shift, candle.close_at + shift
        body = answer(view)
        self.assertEqual((body["data"]["candles"], body["data"]["holdout_candles_left_out"]), (500, 100))
        self.assertEqual(body["data"]["check_to"], UNTOUCHED_HOLDOUT_BOUNDARY_V1.isoformat())
        self.assertTrue(any("kept closed" in note for note in body["notes"]))
        late = view.model_copy(update={"candles": view.candles[500:]})
        for use in (answer, bars_from_candles_v1):
            with self.assertRaises(RuleStrategyRefused) as caught:
                use(late)
            self.assertEqual(caught.exception.reasons[0].code, "holdout_closed")

    def test_incomplete_candles_are_stated(self) -> None:
        view = candles()
        for candle in view.candles[:3]:
            candle.complete = False
        self.assertTrue(any(note.startswith("3 of 600 candles lack") for note in answer(view)["notes"]))

    def test_work_is_bounded_by_indicator_lines(self) -> None:
        with patch.object(builder, "MAX_WORK_V1", 600 * 5), self.assertRaises(RuleStrategyRefused) as caught:
            answer()  # 3 versions and 3 lines
        self.assertEqual(caught.exception.reasons[0].code, "too_much_work")

    @staticmethod
    def _other() -> ChartCandlesView:
        view = candles()
        object.__setattr__(view.series, "frame_kind", "SESSION_MARKET")
        return view


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        rows = [chart_fixtures._row(chart_fixtures.START + timedelta(minutes=m), m % 7) for m in range(200)]
        self._temp = folder
        self.series = chart_fixtures.ChartCandleTests._series(self, rows)  # type: ignore[arg-type]

    def client(self, configured: bool = True) -> TestClient:
        queries = Mock()
        queries.chart_series_ref.return_value = self.series
        return TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"), InMemoryRateLimiter(max_requests=100),
            operator_dashboard_queries=queries, research_data_root=self.root if configured else None))

    def body(self, **changes: Any) -> dict[str, Any]:
        return {"series": self.series.manifest_hash, "timeframe": "1m", "strategy": document(**AVERAGE), "costs": COSTS,
                "capital": "1000", "check_percent": "30", **changes}

    def test_a_test_runs_on_the_chart_candles(self) -> None:
        response = self.client().post("/strategy-builder/test", json=self.body(), headers={"Authorization": "Bearer test-token"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["data"]["candles"], response.json()["data"]["series"]), (200, self.series.manifest_hash))

    def test_guards(self) -> None:
        self.assertIn(self.client().post("/strategy-builder/test", json=self.body()).status_code, (401, 403))
        self.assertIn(self.client().get("/strategy-builder/catalogue").status_code, (401, 403))
        headers = {"Authorization": "Bearer test-token"}
        self.assertEqual(self.client(False).post("/strategy-builder/test", json=self.body(), headers=headers).status_code, 503)
        self.assertEqual(self.client().post("/strategy-builder/test", json={"live": "yes"}, headers=headers).status_code, 422)

    def test_only_a_few_tests_run_at_once_and_the_places_are_given_back(self) -> None:
        headers = {"Authorization": "Bearer test-token"}
        with patch.object(builder, "MAX_AT_ONCE_V1", 0):
            busy = self.client().post("/strategy-builder/test", json=self.body(), headers=headers)
        self.assertEqual(busy.status_code, 429)
        client = self.client()
        for _ in range(builder.MAX_AT_ONCE_V1 + 1):
            self.assertEqual(client.post("/strategy-builder/test", json=self.body(chosen={"n": "7"}), headers=headers).status_code, 422)
        self.assertEqual(client.post("/strategy-builder/test", json=self.body(), headers=headers).status_code, 200)

    def test_malformed_rules_are_refused_not_crashed(self) -> None:
        headers = {"Authorization": "Bearer test-token"}
        for broken in ({"features": {"m": {"kind": ["sma"], "length": "3"}}}, {"constraints": [[["a"], "<", "b"]]}):
            response = self.client().post("/strategy-builder/test", json=self.body(strategy=document(**{**AVERAGE, **broken})), headers=headers)
            self.assertEqual(response.status_code, 422)

    def test_everything_missing_is_named_at_once(self) -> None:
        response = self.client().post("/strategy-builder/test", json={}, headers={"Authorization": "Bearer test-token"})
        self.assertEqual(response.status_code, 422)
        fields = {reason["field"] for reason in response.json()["detail"]["reasons"]}
        self.assertLessEqual({"series", "timeframe", "capital", "check_percent", "fee_percent", "exits", "sizing"}, fields)

    def test_catalogue(self) -> None:
        body = self.client().get("/strategy-builder/catalogue", headers={"Authorization": "Bearer test-token"}).json()
        self.assertNotIn("funding_percent_per_year", [item["kind"] for item in body["features"]])  # the candles of the builder carry none
        self.assertEqual(len(body["features"]), 17)


class CurveTests(unittest.TestCase):
    def test_a_lost_holder_stays_at_zero_beside_the_strategy(self) -> None:
        bars, costs = random_bars(7, 40), CostAssumptionsV1(*map(Decimal, "00000"))
        whole = buy_and_hold_v1(bars, costs, capital=Decimal(1000))
        lost = replace(whole, equity=(*whole.equity[:3], Decimal(0)), times=whole.times[:4])
        self.assertEqual([row["hold"] for row in builder.account_curve_v1(whole, lost)][3:], ["0"] * (len(whole.equity) - 3))


if __name__ == "__main__":
    unittest.main()
