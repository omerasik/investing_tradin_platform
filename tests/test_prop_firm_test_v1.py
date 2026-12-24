"""A saved test under typed evaluation rules: reading the rules, both parts, refusals and the route.

Every rule here is invented; its numbers are chosen for the arithmetic.
"""

from __future__ import annotations

import unittest
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from threading import BoundedSemaphore
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from tests import test_strategy_builder_v1 as single
from tests.rule_strategy_fixtures import document, random_bars
from tests.test_multi_market_engine_v1 import pair, rotation
from trade_platform import multi_market_builder_v1, saved_test_replay_v1
from trade_platform import prop_firm_test_v1 as page
from trade_platform.instrument_chart_v1 import ChartCandlesView, ChartCandleView
from trade_platform.multi_market_builder_v1 import (
    MultiMarketTestRequest,
    build_multi_market_test_v1,
    panel_from_candles_v1,
)
from trade_platform.multi_market_engine_v1 import (
    SURVIVORS_V1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
)
from trade_platform.prop_firm_rulebook_v1 import (
    BEST_DAY_V1,
    NOT_IN_RULEBOOK,
    RULE_FIELDS_V1,
    DrawdownLockV1,
    PropFirmRulebookV1,
    RulebookSourceKindV1,
)
from trade_platform.prop_firm_simulation_v1 import (
    DRAWDOWN,
    OUTCOMES_V1,
    TARGET,
    UNRESOLVED,
)
from trade_platform.rule_strategy_engine_v1 import parse_costs_v1
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1
from trade_platform.strategy_builder_v1 import (
    StrategyTestRequest,
    build_strategy_test_v1,
    candles_hash_v1,
)
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1
from trade_platform.strategy_log_v1 import tested_content_v1, tested_markets_content_v1

TODAY = date(2026, 12, 24)
INVENTED = {"kind": "FICTIONAL_FIXTURE"}
PUBLISHED = {"kind": "FIRM_PUBLISHED_DOCUMENT", "firm": " Example Firm ", "program": "One step", "document_url": "https://example.com/rules",
             "document_version": "2026-12", "retrieved_on": "2026-12-20"}
RULES: dict[str, Any] = {
    "currency": "USD", "initial_balance": "10000", "money_quantum": "0.01", "time_zone": "UTC", "daily_reset_local_time": "00:00",
    "limit_comparison": "BREACH_AT_OR_BELOW_FLOOR",
    "daily_loss": {"amount": "400", "reference": "START_OF_DAY_BALANCE", "measured_on": "EQUITY"},
    "maximum_drawdown": {"kind": "TRAILING_END_OF_DAY", "amount": "600", "peak_basis": "BALANCE", "measured_on": "EQUITY", "lock": "LOCK_AT_INITIAL_BALANCE"},
    "profit_target": {"amount": "300", "measured_on": "BALANCE"}, "minimum_trading_days": 2, "allowed_instruments": ["X", "Y"], "maximum_leverage": "2",
    "news_event_restriction": NOT_IN_RULEBOOK, "weekend_restriction": NOT_IN_RULEBOOK, "best_day_share_percent": NOT_IN_RULEBOOK}


def parsed(source: dict[str, Any] | None = None, **changes: Any) -> PropFirmRulebookV1:
    return page.parse_rulebook_v1({**RULES, **changes}, source or INVENTED, reader="operator", today=TODAY)


def refused(source: dict[str, Any] | None = None, **changes: Any) -> list[tuple[str, str | None]]:
    try:
        parsed(source, **changes)
    except page.PropFirmTestRefused as error:
        return [(reason.code, reason.field) for reason in error.reasons]
    return []


class RuleTests(unittest.TestCase):
    def test_typed_rules_are_the_rulebook(self) -> None:
        book = parsed()
        self.assertEqual((book.firm, book.missing, book.rules["daily_reset_local_time"]), ("FICTIONAL rules", (), time(0, 0)))
        self.assertIs(book.rules["maximum_drawdown"].lock, DrawdownLockV1.LOCK_AT_INITIAL_BALANCE)
        # What a rulebook writes about itself is read back as the same rulebook.
        again = page.parse_rulebook_v1(book.identity()["rules"], INVENTED, reader="operator", today=TODAY)
        self.assertEqual(again.content_hash, book.content_hash)
        self.assertEqual(parsed(minimum_trading_days="2", allowed_instruments=["Y", "X", "X"]).content_hash, book.content_hash)
        self.assertNotEqual(parsed(profit_target={"amount": "301", "measured_on": "BALANCE"}).content_hash, book.content_hash)
        without = {name: NOT_IN_RULEBOOK for name in ("daily_loss", "maximum_drawdown", "profit_target", "minimum_trading_days", "allowed_instruments", "maximum_leverage")}
        self.assertEqual(parsed(**without).rules["daily_loss"], NOT_IN_RULEBOOK)

    def test_a_firm_needs_its_document(self) -> None:
        book = parsed(PUBLISHED)
        self.assertEqual((book.firm, book.program, book.rulebook_version, book.source.retrieved_on, book.source.selected_by, book.source.selected_on),
                         ("Example Firm", "One step", "2026-12", date(2026, 12, 20), "operator", TODAY))
        self.assertNotEqual(parsed({**PUBLISHED, "document_version": "2027-01"}).content_hash, book.content_hash)
        for change, code in (({"document_url": "http://example.com"}, ("https_required", "source.document_url")), ({"firm": " "}, ("missing_input", "source.firm")),
                             ({"document_version": None}, ("missing_input", "source.document_version")), ({"retrieved_on": "yesterday"}, ("not_a_date", "source.retrieved_on")),
                             ({"retrieved_on": "2026-12-26"}, ("in_the_future", "source.retrieved_on")), ({"firm": "FICTIONAL Firm"}, ("name_reserved", "source.firm")),
                             ({"kind": "RUMOR"}, ("not_an_option", "source.kind"))):
            with self.subTest(change=change):
                self.assertEqual(refused({**PUBLISHED, **change}), [code])

    def test_nothing_has_a_default(self) -> None:
        with self.assertRaises(page.PropFirmTestRefused) as caught:
            page.parse_rulebook_v1({}, {}, reader="operator", today=TODAY)
        self.assertEqual([reason.field for reason in caught.exception.reasons], ["source.kind", *RULE_FIELDS_V1, BEST_DAY_V1])
        self.assertEqual(refused(maximum_drawdown={}), [("missing_input", f"maximum_drawdown.{part}") for part in ("amount", "measured_on", "kind", "peak_basis", "lock")])

    def test_refused_rules_name_their_field(self) -> None:
        drawdown = RULES["maximum_drawdown"]
        for change, code, field in (
            ({"currency": "usd"}, "currency_must_be_an_upper_case_code", "currency"), ({"currency": 5}, "text_required", "currency"),
            ({"time_zone": "Mars/Base"}, "time_zone_unknown_in_tzdata", "time_zone"), ({"time_zone": "../etc"}, "time_zone_must_be_an_iana_key", "time_zone"),
            ({"daily_reset_local_time": "5pm"}, "not_a_time", "daily_reset_local_time"), ({"daily_reset_local_time": "25:00"}, "not_a_time", "daily_reset_local_time"),
            ({"money_quantum": "0.05"}, "money_quantum_must_be_a_power_of_ten", "money_quantum"),
            ({"initial_balance": "10000.001"}, "initial_balance_not_on_money_quantum", "initial_balance"),
            ({"initial_balance": NOT_IN_RULEBOOK}, "initial_balance_cannot_be_not_in_rulebook", "initial_balance"),
            ({"profit_target": {"amount": "0.001", "measured_on": "BALANCE"}}, "profit_target_amount_not_on_money_quantum", "profit_target.amount"),
            ({"profit_target": {"amount": "-1", "measured_on": "BALANCE"}}, "must_be_positive", "profit_target.amount"),
            ({"profit_target": {"amount": "1", "measured_on": "BALANCE", "x": 1}}, "rule_malformed", "profit_target"), ({"profit_target": "300"}, "rule_malformed", "profit_target"),
            ({"maximum_drawdown": {**drawdown, "kind": "STATIC"}}, "static_drawdown_cannot_lock", "maximum_drawdown.lock"),
            ({"minimum_trading_days": "0"}, "not_a_whole_number", "minimum_trading_days"), ({"minimum_trading_days": True}, "not_a_whole_number", "minimum_trading_days"),
            ({"minimum_trading_days": "1.5"}, "not_a_whole_number", "minimum_trading_days"), ({"allowed_instruments": []}, "markets_not_readable", "allowed_instruments"),
            ({"allowed_instruments": "X"}, "markets_not_readable", "allowed_instruments"), ({"maximum_leverage": 2}, "decimal_text_required", "maximum_leverage"),
            ({"news_event_restriction": "SOMETIMES"}, "not_an_option", "news_event_restriction"), ({"extra": "1"}, "rule_unknown", None),
            ({"best_day_share_percent": "0"}, "must_be_positive", "best_day_share_percent"), ({"best_day_share_percent": "101"}, "out_of_range", "best_day_share_percent"),
            ({"best_day_share_percent": None}, "missing_input", "best_day_share_percent"),
        ):
            with self.subTest(change=change):
                self.assertEqual(refused(**change), [(code, field)])


def candles(days: int = 40, seed: int = 4, step: int = 3_600, end: datetime | None = None) -> ChartCandlesView:
    count = days * 86_400 // step
    bars = random_bars(count, seed, step=step, volatility=0.004)
    shift = timedelta(0) if end is None else end - bars.close_at[-1]
    items = [ChartCandleView(open_at=bars.open_at[i] + shift, close_at=bars.close_at[i] + shift, first_bar_at=bars.open_at[i], last_bar_at=bars.open_at[i], bar_count=1,
                             expected_bar_count=1, complete=True, open=str(bars.open[i]), high=str(bars.high[i]), low=str(bars.low[i]), close=str(bars.close[i]),
                             volume=str(bars.volume[i])) for i in range(count)]
    return single.candles(2).model_copy(update={"candles": items, "timeframe": {3_600: "1h", 14_400: "4h", 86_400: "1d"}[step]})


def saved(view: ChartCandlesView, check: str = "30", chosen: dict[str, str] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Request and result exactly as the log keeps them."""
    asked = StrategyTestRequest(strategy=document(**single.AVERAGE), costs=single.COSTS, series=view.series.manifest_hash, timeframe=view.timeframe,
                                capital="1000", check_percent=check, chosen=chosen)
    result = build_strategy_test_v1(view, parse_rule_strategy_v1(asked.strategy or {}), parse_costs_v1(single.COSTS), capital=Decimal(1000),
                                    check_percent=Decimal(check), chosen=chosen)
    content = tested_content_v1(asked, result, name="saved")
    return content.request, content.result


def answer(view: ChartCandlesView, days: int = 5, check: str = "30", chosen: dict[str, str] | None = None, **rules: Any) -> dict[str, Any]:
    return page.prop_firm_test_v1([view], *saved(view, check, chosen), parsed(**rules), days=days)


class AnswerTests(unittest.TestCase):
    view = candles()

    def test_both_parts_stay_apart(self) -> None:
        body = answer(self.view)
        build, check = body["parts"]
        self.assertEqual((build["name"], check["name"], body["authority"], body["every"]), ("build", "check", "RESEARCH_ONLY", 1))
        self.assertEqual(build["to"], check["from"])
        self.assertLess(build["attempts"][-1]["started_at"], check["attempts"][0]["started_at"])
        for part in body["parts"]:
            for name, reading in part["readings"].items():
                self.assertEqual(sum(reading["counts"].values()), part["first_days"])
                self.assertAlmostEqual(sum(float(share) for share in reading["shares"].values()), 1, 6)
                self.assertEqual({key: sum(item[name]["outcome"] == key for item in part["attempts"]) for key in OUTCOMES_V1}, reading["counts"])
        # Other prices in the check part do not touch the first part.
        other = self.view.model_copy(deep=True)
        for candle in other.candles[-200:]:
            candle.open = candle.high = candle.low = candle.close = "500"
        self.assertEqual(answer(other)["parts"][0], build)
        self.assertNotEqual(answer(other)["parts"][1], check)

    def test_the_chosen_version_and_the_rules_decide(self) -> None:
        self.assertEqual(answer(self.view, chosen={"n": "20"})["variant_hash"], saved(self.view, chosen={"n": "20"})[1]["variant_hash"])
        self.assertNotEqual(answer(self.view, chosen={"n": "20"})["parts"], answer(self.view)["parts"])
        near = answer(self.view, profit_target={"amount": "1", "measured_on": "EQUITY"}, minimum_trading_days=1)
        self.assertGreater(near["parts"][0]["readings"]["at_closes"]["counts"][TARGET], 0)
        tight = answer(self.view, maximum_drawdown={**RULES["maximum_drawdown"], "amount": "1"})
        self.assertGreater(tight["parts"][0]["readings"]["inside_candles"]["counts"][DRAWDOWN], 0)
        self.assertEqual(near["rulebook"]["content_hash"], parsed(profit_target={"amount": "1", "measured_on": "EQUITY"}, minimum_trading_days=1).content_hash)

    def test_notes_say_what_the_result_rests_on(self) -> None:
        notes = answer(self.view, news_event_restriction="NO_FILLS_IN_WINDOW", profit_target=NOT_IN_RULEBOOK)["notes"]
        self.assertIn("Only 2 separate windows fit into a part. So few can be luck, good or bad.", notes)
        self.assertIn("The restriction around news was not checked. It could change these results.", notes)
        self.assertIn("These rules have no profit target, so no first day can reach one.", notes)
        self.assertNotIn("The target was never reached.", notes)
        self.assertIn("The target was never reached.", answer(self.view, profit_target={"amount": "9999999", "measured_on": "BALANCE"})["notes"])
        short = answer(self.view, days=14)
        self.assertEqual([part["name"] for part in short["parts"]], ["build"])
        self.assertIn("The check part is too short for 14 trading days, so only the first part is shown.", short["notes"])
        self.assertEqual([part["name"] for part in answer(self.view, check="0")["parts"]], ["build"])
        self.assertEqual(short["limitations"][-1], "These prices are generated. They say nothing about a market.")
        spring = candles(20, end=datetime(2026, 3, 20, tzinfo=UTC))
        clocks = answer(spring, days=2, time_zone="America/New_York", daily_reset_local_time="02:00")
        self.assertGreater(clocks["parts"][0]["readings"]["at_closes"]["counts"][UNRESOLVED], 0)
        self.assertTrue(any("because the clocks change" in note for note in clocks["notes"]))

    def test_too_much_work_tries_fewer_first_days(self) -> None:
        full = answer(self.view)["parts"][0]
        with patch.object(page, "MAX_CANDLE_RUNS_V1", 1_500):
            body = answer(self.view)
        self.assertGreater(body["every"], 1)
        self.assertEqual(body["parts"][0]["attempts"], full["attempts"][::body["every"]])
        self.assertTrue(any(note.startswith(f"One of every {body['every']} ") for note in body["notes"]))

    def test_refusals(self) -> None:
        four_hours = candles(120, step=14_400)
        for view, days, rules, code, field in (
            (self.view, 40, {}, "no_whole_window", "days"), (self.view, 5, {"allowed_instruments": ["Y"]}, "market_not_allowed", "allowed_instruments"),
            (four_hours, 5, {"daily_reset_local_time": "17:00"}, "candles_cross_the_daily_reset", "daily_reset_local_time"),
        ):
            with self.subTest(code=code), self.assertRaises(page.PropFirmTestRefused) as caught:
                answer(view, days, **rules)
            self.assertEqual([(reason.code, reason.field) for reason in caught.exception.reasons], [(code, field)])
        asked, result = saved(self.view)
        with self.assertRaisesRegex(page.PropFirmTestRefused, "candles_changed_since_the_test"):
            page.prop_firm_test_v1([candles(seed=5)], asked, result, parsed(), days=5)

    def test_the_holdout_stays_closed(self) -> None:
        late = candles(20, end=UNTOUCHED_HOLDOUT_BOUNDARY_V1 + timedelta(days=2))
        asked, result = saved(late)
        with patch.object(saved_test_replay_v1, "run_rule_strategy_v1", wraps=saved_test_replay_v1.run_rule_strategy_v1) as engine:
            body = page.prop_firm_test_v1([late], asked, result, parsed(), days=2)
        self.assertLessEqual(max(call.args[0].close_at[-1] for call in engine.call_args_list), UNTOUCHED_HOLDOUT_BOUNDARY_V1)
        self.assertTrue(any("later candles were left out" in note for note in body["notes"]))
        self.assertEqual(result["data"]["candles_sha256"], candles_hash_v1(late.model_copy(update={"candles": late.candles[:-48]})))


MARKETS = {"allowed_instruments": ["A", "B", "C"], "maximum_leverage": NOT_IN_RULEBOOK}


def several(days: int = 40, end: datetime | None = None) -> list[ChartCandlesView]:
    return [market(name, candles(days, seed, end=end)) for name, seed in (("C", 1), ("A", 2), ("B", 3))]


def market(name: str, view: ChartCandlesView) -> ChartCandlesView:
    return view.model_copy(update={"series": view.series.model_copy(update={"instrument": name, "manifest_hash": name.lower() * 64})})


def saved_markets(views: list[ChartCandlesView], strategy: dict[str, Any] | None = None, check: str = "30") -> tuple[dict[str, Any], dict[str, Any]]:
    asked = MultiMarketTestRequest(strategy=strategy or rotation(), costs=single.COSTS, markets=[view.series.manifest_hash for view in views], timeframe="1h",
                                   capital="1000", check_percent=check)
    with patch.object(multi_market_builder_v1, "LUCK_RUNS_V1", 19):  # the luck test plays no part here
        result = build_multi_market_test_v1(views, parse_multi_market_strategy_v1(asked.strategy or {}), parse_costs_v1(single.COSTS),
                                            capital=Decimal(1000), check_percent=Decimal(check))
    content = tested_markets_content_v1(asked, result, name="saved")
    return content.request, content.result


class SeveralMarketsTests(unittest.TestCase):
    views = several()

    def answer(self, views: list[ChartCandlesView], strategy: dict[str, Any] | None = None, days: int = 5, **rules: Any) -> dict[str, Any]:
        return page.prop_firm_test_v1(views, *saved_markets(views, strategy), parsed(**{**MARKETS, **rules}), days=days)

    def test_every_first_day_is_a_run_of_the_engine_with_an_empty_account(self) -> None:
        body, (asked, result) = self.answer(self.views), saved_markets(self.views)
        self.assertEqual((body["data"]["market"], body["variant_hash"], body["every"]), ("A, B, C", result["strategy_hash"], 1))
        self.assertEqual([part["from"] for part in body["parts"]], [result["data"]["build_from"], result["data"]["check_from"]])
        # The outcomes again, from the engine and the rules alone: only a total loss limit that never moves and a target.
        plain = {name: NOT_IN_RULEBOOK for name in ("daily_loss", "minimum_trading_days")}
        rules = {**plain, "maximum_drawdown": {"kind": "STATIC", "amount": "300", "peak_basis": "BALANCE", "measured_on": "EQUITY", "lock": "NO_LOCK"},
                 "profit_target": {"amount": "200", "measured_on": "EQUITY"}}
        part = self.answer(self.views, **rules)["parts"][0]
        panel, strategy = panel_from_candles_v1(self.views), parse_multi_market_strategy_v1(asked["strategy"])
        seen = set()
        for attempt in part["attempts"]:
            first, book = panel.slots.index(datetime.fromisoformat(attempt["started_at"])), []
            run_multi_market_v1(panel, strategy, parse_costs_v1(single.COSTS), capital=Decimal(10_000), start=first, stop=first + 121, book=book)
            expected = "STILL_OPEN"
            for bar in book[:120]:
                equity = bar.equity.quantize(Decimal("0.01"))
                if equity <= 9_700 or equity >= 10_200:
                    expected = DRAWDOWN if equity <= 9_700 else TARGET
                    break
            self.assertEqual(attempt["at_closes"]["outcome"], expected)
            seen.add(expected)
        self.assertGreater(len(seen), 1)

    def test_parts_markets_and_limits(self) -> None:
        body = self.answer(self.views)
        later = [view.model_copy(deep=True) for view in self.views]
        for view in later:
            for candle in view.candles[-200:]:
                candle.open = candle.high = candle.low = candle.close = "500"
        self.assertEqual(self.answer(later)["parts"][0], body["parts"][0])
        self.assertNotEqual(self.answer(later)["parts"][1], body["parts"][1])
        self.assertIn(SURVIVORS_V1, body["limitations"])
        self.assertEqual(body["limitations"][-1], "These prices are generated. They say nothing about a market.")
        self.assertEqual(page.prop_firm_test_v1(self.views[::-1], *saved_markets(self.views), parsed(**MARKETS), days=5), body)
        two = self.answer(self.views[:2], pair(length="20", enter_at="1", leave_at="0.2"))
        self.assertEqual((two["data"]["market"], len(two["parts"])), ("A, C", 2))
        with self.assertRaises(page.PropFirmTestRefused) as caught:
            self.answer(self.views, allowed_instruments=["A"])
        self.assertEqual(caught.exception.reasons[0].message, "These rules do not allow every market of this test: B, C.")

    def test_one_changed_market_stops_the_test_and_work_counts_every_market(self) -> None:
        asked, result = saved_markets(self.views)
        changed = [*self.views[:2], market("B", candles(seed=9))]
        with self.assertRaisesRegex(page.PropFirmTestRefused, "candles_changed_since_the_test"):
            page.prop_firm_test_v1(changed, asked, result, parsed(**MARKETS), days=5)
        with patch.object(page, "MAX_CANDLE_RUNS_V1", 4_500):
            one, three = answer(self.views[0], allowed_instruments=NOT_IN_RULEBOOK)["every"], self.answer(self.views)["every"]
        self.assertEqual((one, three), (1, 3))

    def test_the_holdout_stays_closed(self) -> None:
        late = several(20, end=UNTOUCHED_HOLDOUT_BOUNDARY_V1 + timedelta(days=2))
        with patch.object(saved_test_replay_v1, "run_multi_market_v1", wraps=saved_test_replay_v1.run_multi_market_v1) as engine:
            body = self.answer(late, days=2)
        self.assertLessEqual(max(call.args[0].slots[-1] for call in engine.call_args_list), UNTOUCHED_HOLDOUT_BOUNDARY_V1 - timedelta(hours=1))
        self.assertIn("A: 48 later candles were left out. They are kept closed for one final test.", body["notes"])


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.view, self.places = candles(), BoundedSemaphore(1)
        self.root: Any = "root"
        stored, self.asked_for = saved(self.view), []

        def found(_: Request, test_id: Any) -> Any:
            self.asked_for.append(test_id)
            return stored

        app = FastAPI()
        app.include_router(page.prop_firm_test_router_v1(operator=lambda: "somebody", queries=lambda: None, series_ref=lambda *_: self.view.series,
                                                         research_root=lambda: self.root, places=self.places, saved=found))
        self.api = TestClient(app)
        reader = patch.object(page, "read_test_candles_v1", side_effect=lambda *_: self.view)
        reader.start()
        self.addCleanup(reader.stop)

    def post(self, **changes: Any) -> Any:
        return self.api.post("/prop-firm/test", json={"test_id": str(uuid4()), "days": "5", "source": PUBLISHED, "rules": RULES, **changes})

    def test_an_answer_names_its_rules_and_reader(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["rulebook"]["source"]["selected_by"], response.json()["rulebook"]["fictional"]), ("somebody", False))
        self.assertTrue(self.post(source=INVENTED).json()["rulebook"]["fictional"])

    def test_a_test_over_several_markets_reads_each_of_them(self) -> None:
        views = {view.series.manifest_hash: view for view in several()}
        app = FastAPI()
        app.include_router(page.prop_firm_test_router_v1(operator=lambda: "somebody", queries=lambda: None, series_ref=lambda item, _: views[item].series,
                                                         research_root=lambda: self.root, places=self.places, saved=lambda *_: saved_markets(list(views.values()))))
        self.api = TestClient(app)
        with patch.object(page, "read_test_candles_v1", side_effect=lambda series, *_: views[series.manifest_hash]):
            response = self.post(rules={**RULES, **MARKETS})
        self.assertEqual((response.status_code, response.json()["data"]["market"]), (200, "A, B, C"), response.text)

    def test_everything_missing_is_named_at_once(self) -> None:
        response = self.api.post("/prop-firm/test", json={})
        self.assertEqual(response.status_code, 422)
        self.assertEqual([reason["field"] for reason in response.json()["detail"]["reasons"]], ["test_id", "days", "source.kind", *RULE_FIELDS_V1, BEST_DAY_V1])
        for days in ("0", "1.5", "1001", "x"):
            self.assertEqual([reason["field"] for reason in self.post(days=days).json()["detail"]["reasons"]], ["days"])
        self.assertEqual(self.asked_for, [])
        self.assertEqual(self.post(live=True).status_code, 422)

    def test_unavailable_and_busy(self) -> None:
        with self.places:
            self.assertEqual(self.post().status_code, 429)
        self.assertEqual(self.post(rules={**RULES, "allowed_instruments": ["Y"]}).json()["detail"]["reasons"][0]["field"], "allowed_instruments")
        with patch.object(page, "read_test_candles_v1", side_effect=HTTPException(503, "Chart candles unavailable.")):
            self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.post().status_code, 200)  # its place was given back every time
        self.root = None
        self.assertEqual(self.post().status_code, 503)


class SourceTests(unittest.TestCase):
    def test_every_rule_has_words(self) -> None:
        self.assertEqual(set(page.LABELS_V1), {*RULE_FIELDS_V1, BEST_DAY_V1})
        self.assertEqual({item.value for item in RulebookSourceKindV1}, {"FIRM_PUBLISHED_DOCUMENT", "FICTIONAL_FIXTURE"})


if __name__ == "__main__":
    unittest.main()
