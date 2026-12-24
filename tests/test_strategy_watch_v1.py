"""A saved test against the journal: which trades count, what is expected, and what is refused."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from threading import BoundedSemaphore
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from tests.test_multi_market_engine_v1 import rotation
from tests.test_prop_firm_test_v1 import candles, saved, saved_markets, several
from trade_platform import strategy_watch_v1 as page
from trade_platform.instrument_chart_v1 import ChartCandlesView
from trade_platform.personal_revision_log_v1 import Item, Revision
from trade_platform.personal_trade_journal_v1 import JournalTrade, TradeContent
from trade_platform.saved_test_replay_v1 import replay_saved_test_v1

D = Decimal
SAVED = datetime(2024, 6, 3, 22, 30, tzinfo=UTC)
AFTER = date(2024, 6, 4)


def stored(asked: dict[str, Any], result: dict[str, Any]) -> Any:
    return SimpleNamespace(content=SimpleNamespace(request=asked, result=result), recorded_at=SAVED)


def trade(net: str, days: int = 0, *, setup: str | None = "Average", entered: date = AFTER, still_open: bool = False, late: bool = False,
          number: int = 0, **changes: Any) -> JournalTrade:
    """2 units bought at 50, sold after ``days`` for ``net`` in all, of which 1 is a fee."""
    begun = TradeContent(instrument_name="X", currency="USD", direction="LONG", quantity=D(2), entry_date=entered, entry_price=D(50), stop_price=None,
                         setup=setup, reason="r", **changes)
    ended = replace(begun, exit_date=entered + timedelta(days=days), exit_price=D(50) + (D(net) + 1) / 2, fees=D(1))
    at = SAVED + timedelta(minutes=number)
    identity = uuid4()
    first = Revision(identity, 1, "OPEN", ended if late else begun, None, at)
    return Item(first if still_open else Revision(identity, 2, "CLOSED", ended, None, at), first)


class WatchTests(unittest.TestCase):
    view: ChartCandlesView
    saved: Any

    @classmethod
    def setUpClass(cls) -> None:
        cls.view = candles(60)
        cls.saved = stored(*saved(cls.view))

    def answer(self, trades: list[JournalTrade], setup: str = "Average") -> dict[str, Any]:
        return page.strategy_watch_v1([self.view], self.saved, trades, setup)

    def test_what_is_expected_are_the_trades_of_the_check_part(self) -> None:
        asked, result = self.saved.content.request, self.saved.content.result
        tested = replay_saved_test_v1([self.view], asked, result)
        run = tested.run(tested.cut, len(tested.opens), D(1000), None)
        self.assertEqual((len(run.trades), str(run.trades[-1].opened_at.isoformat())), (result["check"]["trades"], run.trades[-1].opened_at.isoformat()))
        results, alone = page.expected_trades_v1(tested)
        self.assertTrue(alone)
        self.assertEqual(len(results), result["check"]["trades"])
        for found, one in zip(results, run.trades, strict=True):
            self.assertAlmostEqual(found, one.net / (one.quantity * one.entry_price), 7)
        body = self.answer([])
        self.assertEqual((body["expected"]["trades"], body["watch"], body["trades"], body["as_far_behind_percent"]), (len(results), len(results), [], None))
        self.assertAlmostEqual(D(body["expected"]["average_percent"]) / 100, sum(results) / len(results), 7)

    def test_a_short_check_part_is_not_enough_alone(self) -> None:
        asked, result = saved(self.view, check="5")
        self.assertLess(result["check"]["trades"], 20)
        body = page.strategy_watch_v1([self.view], stored(asked, result), [], "Average")
        self.assertEqual(body["expected"]["trades"], result["build"]["trades"] + result["check"]["trades"])
        self.assertFalse(body["expected"]["check_part_alone"])
        self.assertIn("The rules were chosen on the first part", body["notes"][0])
        self.assertTrue(self.answer([])["expected"]["check_part_alone"])

    def test_the_last_trades_are_kept_when_there_are_too_many(self) -> None:
        def run(first: int, *_: Any) -> Any:
            return SimpleNamespace(trades=[SimpleNamespace(net=D(first + i), quantity=D(2), entry_price=D(50)) for i in range(1_000 if first == 0 else 10)]
                                   + [SimpleNamespace(net=D(0), quantity=D(0), entry_price=D(50))])  # too small for eight decimals

        tested: Any = SimpleNamespace(parts=[("build", 0, 5_000), ("check", 5_000, 6_000)], capital=D(1), run=run)
        results, alone = page.expected_trades_v1(tested)
        self.assertEqual((len(results), results[0], results[-1], alone), (1_000, D("0.1"), D("50.09"), False))

    def test_a_test_without_an_edge(self) -> None:
        with patch.object(page, "expected_trades_v1", return_value=([D("0.01"), D("-0.02")] * 20, True)):
            body = self.answer([])
        self.assertIsNone(body["noticed_percent"])
        self.assertIn("There is no edge that could fade.", body["notes"][0])
        with patch.object(page, "expected_trades_v1", return_value=([D("0.02"), D("-0.01")] * 20, True)):
            self.assertFalse(any("no edge" in note for note in self.answer([])["notes"]))

    def test_which_trades_count(self) -> None:
        body = self.answer([
            trade("4", 5, number=1), trade("-6", 2, number=2), trade("9", 2, number=1), trade("50", 1, setup="Other"), trade("50", 1, setup=None),
            trade("1", 1, entered=AFTER + timedelta(days=1), number=0), trade("50", 9, entered=AFTER - timedelta(days=1)), trade("50", still_open=True)])
        # A part of the 100 in the trade, by the last day and then by the time of writing.
        self.assertEqual([item["result_percent"] for item in body["trades"]], ["9.00000000", "-6.00000000", "1.00000000", "4.00000000"])
        self.assertEqual([item["closed_on"] for item in body["trades"]], ["2024-06-06", "2024-06-06", "2024-06-06", "2024-06-09"])
        average = D(body["expected"]["average_percent"])
        self.assertAlmostEqual(D(body["trades"][1]["behind_percent"]), 2 * average - 3, 5)
        self.assertEqual(body["left_out"], {"before_the_test": 1, "open": 1, "after_the_watch": 0})
        self.assertEqual((body["saved_on"], body["setup"], body["alarm_after"]), ("2024-06-03", "Average", None))

    def test_the_day_of_the_test_is_a_day_in_utc(self) -> None:
        elsewhere = SimpleNamespace(content=self.saved.content, recorded_at=SAVED.astimezone(timezone(timedelta(hours=3))))
        self.assertEqual(elsewhere.recorded_at.day, 4)
        body = page.strategy_watch_v1([self.view], elsewhere, [trade("4")], "Average")  # type: ignore[arg-type]
        self.assertEqual((body["saved_on"], len(body["trades"])), ("2024-06-03", 1))

    def test_one_generated_market_makes_the_whole_test_generated(self) -> None:
        def of(tiers: tuple[str, ...]) -> tuple[str, int]:
            views = [view.model_copy(update={"series": view.series.model_copy(update={"tier_ceiling": tier})}) for view, tier in zip(several(days=60), tiers, strict=True)]
            tested = replay_saved_test_v1(views, *saved_markets(views))
            return tested.tier, len(tested.price_ceiling)

        self.assertEqual(of(("T1_RETROSPECTIVE",) * 3), ("T1_RETROSPECTIVE", 1))
        self.assertEqual(of(("T1_RETROSPECTIVE", "T0_SYNTHETIC", "T1_RETROSPECTIVE")), ("T0_SYNTHETIC", 2))

    def test_an_alarm(self) -> None:
        body = self.answer([trade("-40", 1, number=1), trade("80", 2, number=2)])
        self.assertEqual(body["alarm_after"], 1)
        self.assertGreater(D(body["trades"][0]["behind_percent"]), D(body["limit_percent"]))
        self.assertLessEqual(D(body["as_far_behind_percent"]), 5)

    def test_notes(self) -> None:
        size = self.saved.content.result["check"]["trades"]
        many = [trade("1", 1, number=number, late=number < 2 or number > size) for number in range(size + 3)]
        body = self.answer(many)
        self.assertEqual((body["left_out"]["after_the_watch"], len(body["trades"])), (3, body["watch"]))
        self.assertTrue(any("3 later trades are not judged" in note for note in body["notes"]))
        self.assertTrue(any(note.startswith("2 of these trades were written down only after the end") for note in body["notes"]))

    def test_several_markets(self) -> None:
        views = several(days=60)
        asked, result = saved_markets(views, rotation(rebalance={"every_bars": "24", "offset_bars": "0"}))
        body = page.strategy_watch_v1(views, stored(asked, result), [trade("1")], "Average")
        self.assertEqual(body["expected"]["trades"], result["check"]["trades"] if result["check"]["trades"] >= 20 else result["check"]["trades"] + result["build"]["trades"])
        self.assertTrue(any("The markets were chosen later" in line for line in body["limitations"]))

    def test_refusals(self) -> None:
        for view, record, code in ((candles(60, seed=5), self.saved, "candles_changed_since_the_test"),
                                   (candles(5), stored(*saved(candles(5), check="0")), "too_few_trades_in_the_test")):
            with self.assertRaisesRegex(page.StrategyWatchRefused, code):
                page.strategy_watch_v1([view], record, [], "Average")


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.view, self.places, self.root = candles(60), BoundedSemaphore(1), "root"
        record, app = stored(*saved(self.view)), FastAPI()
        app.state.personal_trade_journal = SimpleNamespace(trades=lambda: [trade("4")])
        app.include_router(page.strategy_watch_router_v1(operator=lambda: "somebody", queries=lambda: None, series_ref=lambda *_: self.view.series,
                                                         research_root=lambda: self.root, places=self.places, saved=lambda *_: record))  # type: ignore[arg-type, return-value]
        self.app, self.api = app, TestClient(app)
        reader = patch.object(page, "read_test_candles_v1", side_effect=lambda *_: self.view)
        reader.start()
        self.addCleanup(reader.stop)

    def post(self, **changes: Any) -> Any:
        return self.api.post("/strategy-watch", json={"test_id": str(uuid4()), "setup": "Average", **changes})

    def test_answers_and_refusals(self) -> None:
        answered = self.post()
        self.assertEqual((answered.status_code, len(answered.json()["trades"])), (200, 1), answered.text)
        UUID(answered.json()["trades"][0]["trade_id"])
        self.assertEqual([reason["field"] for reason in self.api.post("/strategy-watch", json={}).json()["detail"]["reasons"]], ["test_id", "setup"])
        self.assertEqual(self.post(more=1).status_code, 422)
        self.assertTrue(self.places.acquire(blocking=False))
        self.assertEqual(self.post().status_code, 429)
        self.places.release()
        with patch.object(page, "read_test_candles_v1", side_effect=HTTPException(503, "Chart candles unavailable.")):
            self.assertEqual(self.post().status_code, 503)
        with patch.object(page, "read_test_candles_v1", side_effect=lambda *_: candles(60, seed=9)):
            refused = self.post()
            self.assertEqual((refused.status_code, refused.json()["detail"]["reasons"][0]["code"]), (422, "candles_changed_since_the_test"))
        self.assertEqual(self.post().status_code, 200)  # its place was given back every time
        self.root = None  # type: ignore[assignment]
        self.assertEqual(self.post().status_code, 503)
        self.app.state.personal_trade_journal = None
        self.assertEqual(self.post().status_code, 503)


if __name__ == "__main__":
    unittest.main()
