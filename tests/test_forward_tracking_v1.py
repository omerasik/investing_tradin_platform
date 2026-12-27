"""The forward tracking against invented files in the published layout. Nothing is downloaded."""
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_binance_vision_um_history_v1 import hours, packed, stamp
from trade_platform import binance_vision_um_history_v1 as bv
from trade_platform import forward_tracking_v1 as ft
from trade_platform.binance_vision_um_history_v1 import ArchiveFileV1, BinanceHistoryError
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

START = datetime(2027, 1, 1, tzinfo=UTC)
TERMS = b"the approved text"


def price(at, turn=45):
    """Up 1 a day until the day ``turn``, then down 2 a day."""
    day = (at - START) / timedelta(days=1)
    return D(1000) + round(D(min(day, turn) - 2 * max(0, day - turn)), 4)


class Archive:
    """What the publisher offers at a moment; ``absent`` holds days that it lacks."""

    def __init__(self, turn=45):
        self.absent, self.asked, self.turn, self.rate, self.lift = set(), [], turn, "0.0001", D(0)
        self.made = {}  # a packed file carries its time, so it is packed once

    def content(self, path):
        parts = path.split("/")
        family, symbol, name = parts[1], parts[2], parts[-1].removesuffix(".zip")
        text = name.split("1h-")[-1] if family != "fundingRate" else name.split("fundingRate-")[-1]
        day = date.fromisoformat(text) if len(text) == 10 else None
        if (symbol, day) in self.absent:
            return None
        file = ArchiveFileV1(family, symbol, date.fromisoformat(text[:7] + "-01"), day)
        if family == "fundingRate":
            rows = [f"{stamp(at)},8,{self.rate}" for at in hours(file) if at.hour % 8 == 0]
        else:
            rows = []
            for at in hours(file):
                opened, close = (price(at + timedelta(hours=n), self.turn) + self.lift for n in (0, 1))
                rows.append(f"{stamp(at)},{opened},{max(opened, close)},{min(opened, close)},{close},1,{stamp(at) + 3_599_999},1,1,1,1,0")
        return self.made.setdefault(path, packed(file, rows))

    def fetch(self, url):
        self.asked.append(url)
        if url == bv.TERMS_URL_V1:
            return TERMS
        path = url.removeprefix(bv.BASE_URL_V1)
        content = self.content(path.removesuffix(".CHECKSUM"))
        if content is None or not path.endswith(".CHECKSUM"):
            return content
        return f"{sha256(content).hexdigest()}  {path.split('/')[-1].removesuffix('.CHECKSUM')}\n".encode()


class TrackingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.archive = Path(folder.name), Archive()
        terms = patch.dict(bv.TERMS_V1, {"sha256": sha256(TERMS).hexdigest()})
        terms.start()
        self.addCleanup(terms.stop)

    def update(self, day, archive=None):
        """What is known on the morning of ``day``."""
        now = datetime(*day.timetuple()[:3], 9, tzinfo=UTC)
        ft.download_tracking_v1(self.root, now, fetch=(archive or self.archive).fetch)
        return ft.tracking_report_v1(self.root, now)

    def test_the_declaration_is_fixed(self):
        # Changing anything here is another tracking: it needs a new version, a new first day and a new declaration.
        self.assertEqual(ft.declaration_hash_v1(), "cedef659b30a447bd3b40700ed83986e10b66c23a740db360c0f51978d047fc2")  # pragma: allowlist secret
        self.assertEqual((ft.FIRST_DECISION_V1, ft.JUDGED_AFTER_V1), (date(2027, 1, 29), date(2029, 1, 27)))
        self.assertLess(date.fromisoformat(ft.DECLARATION_V1["declared_on"]), ft.FIRST_DAY_V1)
        self.assertEqual(ft._rule().fraction, 1)

    def test_nothing_before_the_first_day_is_asked_for(self):
        self.assertEqual(ft.download_tracking_v1(self.root, datetime(2027, 1, 1, 9, tzinfo=UTC), fetch=self.archive.fetch), 0)
        self.assertEqual(self.archive.asked, [])
        self.update(date(2027, 1, 3))
        self.assertFalse([url for url in self.archive.asked if "2026" in url])
        with self.assertRaisesRegex(ft.ForwardTrackingError, "day_before_the_tracking"):
            ft._day_files("BTCUSDT", date(2026, 12, 31))
        self.assertEqual(UNTOUCHED_HOLDOUT_BOUNDARY_V1, datetime(2026, 8, 20, tzinfo=UTC))

    def test_changed_terms_stop_the_download(self):
        with patch.dict(bv.TERMS_V1, {"sha256": "0" * 64}), self.assertRaisesRegex(BinanceHistoryError, "terms_changed"):
            self.update(date(2027, 1, 3))

    def test_the_first_decision_needs_28_days(self):
        self.assertEqual(self.update(date(2027, 1, 1))["through"], None)
        found = self.update(date(2027, 1, 29))
        self.assertEqual((found["state"], found["through"], {row["next_position"] for row in found["markets"]}), ("COLLECTING", "2027-01-28", {"FLAT"}))
        found = self.update(date(2027, 1, 30))
        self.assertEqual((found["state"], found["through"], {row["next_position"] for row in found["markets"]}), ("COLLECTING", "2027-01-29", {"LONG"}))
        found = self.update(date(2027, 1, 31))
        self.assertEqual((found["state"], found["markets"][0]["position"], found["markets"][0]["since"]), ("RUNNING", "LONG", "2027-01-30"))
        # Bought at the open of 30 January (day 29), valued at its close, fee and slippage of 0.04 % paid twice.
        gain = D(1030) / D(1029) * D("0.9996") / D("1.0004") - 1
        self.assertAlmostEqual(D(found["together"]["net_return"]), gain, places=5)
        self.assertEqual((found["settled"], found["together"]["settled_net_return"], found["curve"][0]["rule"]), (None, None, "1.00000000"))

    def test_the_rule_turns_with_the_prices(self):
        found = self.update(date(2027, 3, 20))
        row = found["markets"][2]
        # The close after d days is below the one 28 days before when 45 - 2 (d - 45) < d - 28, first at d = 55: the close of 24 February.
        self.assertEqual((row["position"], row["closed_trades"], row["since"]), ("SHORT", 1, "2027-02-25"))
        self.assertGreater(D(found["together"]["net_return"]), D(found["together"]["with_double_costs"]))

    def test_funding_is_counted_when_its_month_is_published(self):
        early = self.update(date(2027, 2, 28))
        self.assertEqual(early["settled"], "2027-01-30")  # the payment at the end of the month is in the next file
        later = self.update(date(2027, 3, 1))
        self.assertEqual(later["settled"], "2027-02-27")
        free = Archive()
        free.rate = "0"
        with tempfile.TemporaryDirectory() as other:
            self.root = Path(other)
            without = self.update(date(2027, 3, 1), free)
        # Long from 30 January pays 0.01 % three times a day until it turns; then the short side receives it.
        self.assertLess(D(later["curve"][10]["rule"]), D(without["curve"][10]["rule"]))
        self.assertEqual(later["curve"][0]["rule"], without["curve"][0]["rule"])

    def test_a_late_day_is_waited_for_and_a_lost_one_stays_lost(self):
        lost = ("ETHUSDT", date(2027, 2, 10))
        self.archive.absent.add(lost)
        self.assertEqual(self.update(date(2027, 2, 13))["through"], "2027-02-09")  # days 11 and 12 are there, 10 may still come
        found = self.update(date(2027, 2, 14))
        self.assertEqual((found["through"], found["markets"][1]["missing_days"], found["markets"][0]["missing_days"]), ("2027-02-13", ["2027-02-10"], []))
        self.assertEqual((found["markets"][1]["position"], found["markets"][1]["next_position"], found["markets"][0]["position"]), ("FLAT", "FLAT", "LONG"))
        self.archive.absent.clear()
        self.archive.asked.clear()
        self.assertEqual({**self.update(date(2027, 2, 14)), "made_at": 0, "content_hash": 0}, {**found, "made_at": 0, "content_hash": 0})
        self.assertEqual(self.archive.asked, [])

    def test_a_late_day_that_comes_is_used(self):
        self.archive.absent.add(("ETHUSDT", date(2027, 2, 10)))
        self.update(date(2027, 2, 12))
        self.archive.absent.clear()
        found = self.update(date(2027, 2, 13))
        self.assertEqual((found["through"], found["markets"][1]["missing_days"]), ("2027-02-12", []))

    def test_what_was_shown_does_not_change(self):
        before = self.update(date(2027, 2, 10))
        changed = Archive()
        changed.lift = D(50)  # the publisher replaces its files
        after = self.update(date(2027, 2, 20), changed)
        # The last value held the cost of closing on that day, so it is left out.
        self.assertEqual(after["curve"][:len(before["curve"]) - 1], before["curve"][:-1])

    def test_a_damaged_file_is_refused(self):
        self.update(date(2027, 1, 5))
        file = ft._day_files("BTCUSDT", date(2027, 1, 2))[0]
        (self.root / file.path).write_bytes(b"other")
        with self.assertRaisesRegex(ft.ForwardTrackingError, "stored_files_unusable"):
            ft.tracking_report_v1(self.root, datetime(2027, 1, 5, 9, tzinfo=UTC))

    def test_no_early_judgement_and_one_repeatable_one(self):
        with self.assertRaisesRegex(ft.ForwardTrackingError, "too_early_to_judge"):
            self.update(date(2027, 1, 31))
            ft.judge_v1(self.root, datetime(2027, 1, 31, 9, tzinfo=UTC))
        with patch.object(ft, "JUDGED_AFTER_V1", ft.FIRST_DECISION_V1 + timedelta(days=63)):
            self.update(date(2027, 5, 2))
            first, again = (ft.judge_v1(self.root, datetime(2027, 5, day, 9, tzinfo=UTC)) for day in (2, 3))
        self.assertEqual(first, again)
        self.assertEqual((first["promotable"], first["verdict"]), (False, "NOT_SHOWN" if first["reasons"] else "SHOWN_FORWARD"))
        self.assertIn("NOT_RECORDED_IN_THE_REGISTER", first["reasons"])  # no register, no independent claim

    def test_the_days_are_recorded_before_they_are_judged(self):
        from trade_platform.research_registry_uses_v1 import FORWARD_TRACKING_EXPERIMENT_V1
        from trade_platform.research_registry_v1 import RegistryError, ResearchRegistryV1, UseV1

        registry = ResearchRegistryV1(self.root / "registry.sqlite", now=datetime(2026, 12, 27, tzinfo=UTC))
        self.assertEqual(ft.register_tracking_v1(registry, self.root, datetime(2026, 12, 30, tzinfo=UTC), independent=True), [])
        with patch.object(ft, "JUDGED_AFTER_V1", ft.FIRST_DECISION_V1 + timedelta(days=63)):
            self.update(date(2027, 5, 2))
            now = datetime(2027, 5, 2, 9, tzinfo=UTC)
            daily = ft.register_tracking_v1(registry, self.root, now, independent=False)
            again = ft.register_tracking_v1(registry, self.root, now, independent=False)  # a crashed update started again
            self.assertEqual(daily, again)
            self.assertEqual({item.standing for item in daily}, {"UNUSED"})
            uses = [one for one in registry.uses() if one["experiment"] == FORWARD_TRACKING_EXPERIMENT_V1]
            self.assertEqual((len(uses), {one["purpose"] for one in uses}), (3, {"TRACKED"}))
            judged = ft.judge_v1(self.root, now, ft.register_tracking_v1(registry, self.root, now, independent=True))
            self.assertNotIn("NOT_RECORDED_IN_THE_REGISTER", judged["reasons"])
            self.assertEqual((judged["level"], judged["register"]), (float(ft.DECLARATION_V1["judgement"]["level"]) / 2, ["UNUSED"] * 3))
            # Someone searched some of the same days: the daily report goes on, the judgement is refused.
            registry.record(UseV1("someone", "auto-search-v1", "ETHUSDT", datetime(2027, 2, 1, tzinfo=UTC), datetime(2027, 3, 1, tzinfo=UTC), "SEARCHED"), now=now)
            later = datetime(2027, 5, 3, 9, tzinfo=UTC)
            self.update(date(2027, 5, 3))
            self.assertEqual({item.standing for item in ft.register_tracking_v1(registry, self.root, later, independent=False)}, {"UNUSED", "SEARCHED"})
            with self.assertRaisesRegex(RegistryError, "time_was_searched"):
                ft.register_tracking_v1(registry, self.root, later, independent=True)

    def test_the_stored_report(self):
        self.assertIsNone(ft.read_report_v1(self.root))
        report = self.update(date(2027, 2, 5))
        target = ft.write_report_v1(self.root, report)
        self.assertEqual(ft.read_report_v1(self.root), report)
        target.write_text(json.dumps({**report, "through": "2027-02-05"}))
        with self.assertRaisesRegex(ft.ForwardTrackingError, "report_was_altered"):
            ft.read_report_v1(self.root)
        target.write_text("[]")
        with self.assertRaisesRegex(ft.ForwardTrackingError, "report_unreadable"):
            ft.read_report_v1(self.root)

    def test_the_route(self):
        app = FastAPI()
        app.include_router(ft.forward_tracking_router_v1(operator=lambda: None))
        app.state.forward_tracking_root, client = None, TestClient(app)
        body = client.get("/forward-tracking").json()
        self.assertEqual((body["connected"], body["report"], body["declaration"]["money"]), (False, None, "VIRTUAL"))
        app.state.forward_tracking_root = self.root
        ft.write_report_v1(self.root, self.update(date(2027, 1, 5)))
        self.assertEqual(client.get("/forward-tracking").json()["report"]["through"], "2027-01-04")
        (self.root / ft.REPORT_NAME_V1).write_text("{")
        self.assertEqual((client.get("/forward-tracking").status_code, client.get("/forward-tracking").json()["detail"]), (503, "report_unreadable"))


if __name__ == "__main__":
    unittest.main()
