"""The best of the automatic search on invented days in the published layout. Nothing is downloaded."""
import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from functools import cache
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_auto_search_v1 import plan
from tests.test_forward_tracking_v1 import TERMS, Archive
from trade_platform import auto_follow_v1 as af
from trade_platform import auto_search_v1 as au
from trade_platform import binance_vision_um_history_v1 as bv
from trade_platform import forward_tracking_v1 as ft
from trade_platform.rule_strategy_engine_v1 import run_rule_strategy_v1

#: Up 1 a day until day 45, then down 2 a day; 24 hours decide.
RISING = au.GenesV1("momentum", au.NONE_V1, "always", "signal", "both", 1)


def morning(*day):
    return datetime(*day, 9, tzinfo=UTC)


def row(*, fall="0.05", line=(1.0, 2.0, 0.5, 3.0), stop="5", document=None, score=2.0):
    found = au.express_v1(RISING, risk_percent_of_part=D(3)).strategy
    point = {**found.point_at(next(i for i in range(found.cardinality) if found.admissible(found.point_at(i)))), "stop": stop}
    fixed = au._fixed(found, point) if document is None else document
    return {"strategy_hash": fixed.content_hash, "document": fixed.canonical_document(), "rules": {"long_entry": "x"}, "exits": {"stop_loss_percent": stop},
            "reason_to_expect_it": "x", "line": list(line), "score": score,
            "result": {"net_return": "0.5", "with_higher_costs": "0.4", "max_drawdown": fall, "trades": 60, "markets": [], "years": []}}


@cache
def prices(until, turn=45, rate="0.0001"):
    """The stored days on the morning of ``until``."""
    archive = Archive(turn)
    archive.rate = rate
    with tempfile.TemporaryDirectory() as folder, patch.dict(bv.TERMS_V1, {"sha256": sha256(TERMS).hexdigest()}):
        now = datetime(*until.timetuple()[:3], 9, tzinfo=UTC)
        ft.download_tracking_v1(Path(folder), now, fetch=archive.fetch)
        return ft.hourly_prices_v1(Path(folder), now)


class FollowCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = af.AutoFollowStoreV1(self.root)

    def choose(self, board, *day):
        return af.choose_v1(self.store, plan(), board, morning(*day))


class ChoosingTests(FollowCase):
    def test_nothing_before_the_first_day_and_one_each_month(self):
        first, second = row(), row(stop="8", line=(3.0, 0.1, 2.0, 0.2))
        self.assertIsNone(self.choose([first], 2026, 12, 31))
        chosen = self.choose([first, second], 2027, 1, 5)
        self.assertEqual((chosen["number"], chosen["strategy_hash"], D(chosen["level"])), (1, first["strategy_hash"], D("0.025")))
        self.assertIsNone(self.choose([second], 2027, 1, 31))
        self.assertIsNone(self.choose([second], 2026, 12, 31))
        later = self.choose([first, second], 2027, 2, 1)
        self.assertEqual((later["number"], later["strategy_hash"]), (2, second["strategy_hash"]))
        self.assertAlmostEqual(D(later["level"]), D("0.05") / 6)

    def test_the_owners_limit_and_near_copies(self):
        self.assertIsNone(self.choose([row(fall="0.10")], 2027, 1, 5))
        self.assertEqual(self.choose([row(fall="0.10"), row(stop="8")], 2027, 1, 5)["exits"], {"stop_loss_percent": "8"})
        self.assertIsNone(self.choose([row(stop="3")], 2027, 2, 5))  # its results rise and fall with the one that is followed

    def test_a_better_one_without_figures_is_waited_for(self):
        self.assertIsNone(self.choose([{**row(), "result": None}, row(stop="8")], 2027, 1, 5))

    def test_the_places_are_limited_and_an_end_frees_one(self):
        import numpy as np

        lines = np.eye(8)
        for n in range(af.PLACES_V1):
            self.assertIsNotNone(self.choose([row(stop=str(n + 2), line=lines[n])], 2027, n + 1, 2))
        self.assertIsNone(self.choose([row(stop="12", line=lines[6])], 2027, 7, 2))
        self.store.end(2, {"state": "LIMIT_BROKEN", "through": "2027-06-01"})
        self.assertEqual(self.choose([row(stop="12", line=lines[6])], 2027, 7, 2)["number"], 6)

    def test_a_far_look_back_waits_for_its_days_and_no_older_ones_are_used(self):
        genes = au.GenesV1("momentum", au.NONE_V1, "always", "signal", "long", 24)
        found = au.express_v1(genes, risk_percent_of_part=D(3)).strategy
        far = au._fixed(found, found.point_at(next(i for i in reversed(range(found.cardinality)) if found.admissible(found.point_at(i)))))
        longest = max(length for _, lengths in far.resolve({}).features() for length in lengths)
        chosen = self.choose([row(document=far)], 2027, 1, 5)
        self.assertGreaterEqual((date.fromisoformat(chosen["starts_on"]) - ft.FIRST_DAY_V1).days * 24, longest + 2)

    def test_what_was_fixed_cannot_be_changed(self):
        self.choose([row()], 2027, 1, 5)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add({**self.store.rows()[0][0], "number": 2})
        self.store.end(1, {"state": "NOT_SHOWN"})
        self.store.end(1, {"state": "SHOWN_FORWARD"})
        self.assertEqual(self.store.rows()[0][1], {"state": "NOT_SHOWN"})
        db = sqlite3.connect(self.store.path)
        db.execute("UPDATE followed SET declaration = replace(declaration, '0.025', '0.500')")
        db.commit()
        db.close()
        with self.assertRaisesRegex(au.AutoSearchError, "a_fixed_strategy_was_altered"):
            self.store.rows()


class FollowingTests(FollowCase):
    def test_the_days_followed_are_recorded_in_the_register_first(self):
        from trade_platform.research_registry_v1 import ResearchRegistryV1

        registry = ResearchRegistryV1(self.store.root / "registry.sqlite", now=datetime(2026, 12, 27, tzinfo=UTC))
        self.choose([row()], 2027, 1, 5)
        af.follow_v1(self.store, prices(date(2027, 1, 20)), morning(2027, 1, 20), registry)
        af.follow_v1(self.store, prices(date(2027, 1, 20)), morning(2027, 1, 20), registry)  # again: nothing new
        uses = registry.uses()
        self.assertEqual([(u["purpose"], u["instrument"].split(":")[1]) for u in uses],
                         [("TRACKED", coin + "-USDT") for coin in ("BTC", "ETH", "SOL")])
        declared = self.store.rows()[0][0]
        self.assertEqual({(u["start"][:10], u["stop"][:10]) for u in uses}, {(declared["starts_on"], "2027-01-20")})  # through the last day read, 2027-01-19

    def test_waiting_then_the_same_as_the_engine_alone(self):
        chosen = self.choose([row()], 2027, 1, 5)
        self.assertEqual(af.follow_v1(self.store, None, morning(2027, 1, 5))["followed"][0]["state"], "WAITING")
        self.assertEqual(af.follow_v1(self.store, prices(date(2027, 1, 6)), morning(2027, 1, 6))["followed"][0]["state"], "WAITING")
        given = prices(date(2027, 1, 20))
        found = af.follow_v1(self.store, given, morning(2027, 1, 20))["followed"][0]
        self.assertEqual((found["state"], found["through"], len(found["curve"])), ("RUNNING", "2027-01-19", 14))
        self.assertEqual({item["position"] for item in found["markets"]}, {"LONG"})
        fixed, ends = au.parse_rule_strategy_v1(row()["document"]).resolve({}), []
        for market in given.markets:
            start = market.bars.open_at.index(datetime.fromisoformat(f"{chosen['starts_on']}T00:00:00+00:00"))
            ends.append(run_rule_strategy_v1(market.bars, fixed, plan().costs, capital=D(1), start=start, funding=market.funding).equity[-1])
        self.assertAlmostEqual(D(found["net_return"]), sum(ends) / 3 - 1, 6)
        self.assertGreater(D(found["net_return"]), D(found["with_higher_costs"]))

    def test_a_rule_that_reads_the_funding_is_followed_as_far_as_it_is_published(self):
        genes = au.GenesV1("eager", au.NONE_V1, "always", "signal", "both", 1)
        found = au.express_v1(genes, risk_percent_of_part=D(3)).strategy
        point = {"push_length": "24", "push_low": "0", "push_middle": "8", "push_high": "15", "stop": "5"}
        chosen = self.choose([row(document=au._fixed(found, point))], 2027, 1, 5)
        self.assertEqual(af.follow_v1(self.store, prices(date(2027, 1, 30), rate="0.0002"), morning(2027, 1, 30))["followed"][0]["state"], "WAITING")
        given = prices(date(2027, 2, 27), rate="0.0002")
        seen = af.follow_v1(self.store, given, morning(2027, 2, 27))["followed"][0]
        self.assertEqual((seen["state"], seen["through"]), ("RUNNING", given.settled.isoformat()))
        self.assertLess(chosen["starts_on"], seen["through"])
        self.assertEqual({item["position"] for item in seen["markets"]}, {"LONG"})  # 0.02 % three times a day is 21.9 % a year

    def test_later_days_do_not_change_earlier_ones(self):
        self.choose([row()], 2027, 1, 5)
        early = af.follow_v1(self.store, prices(date(2027, 1, 20)), morning(2027, 1, 20))["followed"][0]["curve"]
        # Both are read before the funding of January is published. The last value holds the cost of closing, so it is left out.
        late = af.follow_v1(self.store, prices(date(2027, 1, 30)), morning(2027, 1, 30))["followed"][0]["curve"]
        self.assertEqual(late[:len(early) - 1], early[:-1])

    def test_the_limit_ends_it_for_good_once_the_funding_is_known(self):
        self.choose([row()], 2027, 1, 5)
        db = sqlite3.connect(self.store.path)
        text = db.execute("SELECT declaration FROM followed").fetchone()[0].replace('"drawdown_limit": "0.10"', '"drawdown_limit": "0.0008"')
        db.execute("UPDATE followed SET declaration = ?, declaration_hash = ?", (text, sha256(text.encode()).hexdigest()))
        db.commit()
        db.close()
        given = prices(date(2027, 2, 27))
        found = af.follow_v1(self.store, given, morning(2027, 2, 27))["followed"][0]
        self.assertEqual(found["state"], "LIMIT_BROKEN")
        self.assertGreater(found["through"], given.settled.isoformat())
        self.assertIsNone(self.store.rows()[0][1])
        final = af.follow_v1(self.store, prices(date(2027, 3, 5)), morning(2027, 3, 5))["followed"][0]
        self.assertEqual((final["state"], self.store.rows()[0][1]["state"]), ("LIMIT_BROKEN", "LIMIT_BROKEN"))
        self.assertGreaterEqual(D(final["max_drawdown"]), D("0.0008"))
        self.assertEqual(final["curve"][-1]["at"][:10], final["through"])
        self.assertEqual(af.follow_v1(self.store, None, morning(2027, 3, 6))["followed"][0], final)

    def test_one_judgement_after_the_declared_time(self):
        with patch.object(af, "LENGTH_V1", timedelta(days=40)):
            chosen = self.choose([row()], 2027, 1, 5)
        self.assertEqual(chosen["judged_after"], "2027-02-14")
        early = af.follow_v1(self.store, prices(date(2027, 2, 27)), morning(2027, 2, 27))["followed"][0]
        self.assertEqual((early["state"], early["through"]), ("RUNNING", "2027-02-14"))  # its funding is not published yet
        judged = af.follow_v1(self.store, prices(date(2027, 3, 5)), morning(2027, 3, 5))["followed"][0]
        self.assertIn(judged["state"], ("SHOWN_FORWARD", "NOT_SHOWN"))
        self.assertEqual(judged["state"] == "NOT_SHOWN", bool(judged["reasons"]))
        self.assertEqual(len(judged["curve"]), 40)
        self.assertEqual(self.store.rows()[0][1]["p_value"], judged["p_value"])

    def test_the_judgement_can_still_be_passed_after_five_years(self):
        number = 5 * 12
        self.assertLess(D(1) / (af._DRAWS + 1), af._LEVEL / (number * (number + 1)))

    def test_the_report_and_the_route(self):
        self.choose([row()], 2027, 1, 5)
        report = af.follow_v1(self.store, prices(date(2027, 1, 20)), morning(2027, 1, 20))
        self.assertEqual((report["authority"], report["promotable"], report["money"]), ("RESEARCH_ONLY", False, "VIRTUAL"))
        app = FastAPI()
        app.include_router(au.auto_search_router_v1(operator=lambda: None))
        app.state.auto_search_root, client = self.root, TestClient(app)
        self.assertEqual(client.get("/auto-search").json()["follow"], json.loads(json.dumps(report)))
        (self.root / af.FOLLOW_REPORT_V1).write_text(json.dumps({**report, "places": 9}))
        self.assertEqual((client.get("/auto-search").status_code, client.get("/auto-search").json()["detail"]), (503, "report_was_altered"))


class ScriptTests(FollowCase):
    def test_a_run_fixes_follows_and_then_rests_until_the_next_day(self):
        import runpy
        from types import SimpleNamespace

        script, notes = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "auto_search.py")), []
        search = SimpleNamespace(plan=plan(), store=SimpleNamespace(state=lambda: (1, [row()], None)))
        asked: list[datetime] = []

        def known(root, now):
            asked.append(now)
            return prices(date(2027, 1, 20))

        script["follow"].__globals__["hourly_prices_v1"] = known

        def run(*day):
            script["follow"](self.root, self.root, search, morning(*day), lambda **what: notes.append(what))

        run(2026, 12, 30)
        self.assertEqual((asked, af.read_follow_report_v1(self.root)["followed"]), ([], []))
        run(2027, 1, 5)
        self.assertEqual((len(asked), notes[-2]["starts"]), (1, "2027-01-06"))
        run(2027, 1, 20)
        run(2027, 1, 20)
        self.assertEqual((len(asked), af.read_follow_report_v1(self.root)["followed"][0]["state"]), (2, "RUNNING"))
        run(2027, 1, 21)
        self.assertEqual(len(asked), 3)


if __name__ == "__main__":
    unittest.main()
