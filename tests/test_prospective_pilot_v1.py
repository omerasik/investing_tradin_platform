"""The 30-day pilot on invented files in the published layout. Nothing is downloaded, and no figure says anything about a market."""
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from tests.test_forward_tracking_v1 import TERMS, Archive
from trade_platform import binance_vision_um_history_v1 as bv
from trade_platform import forward_tracking_v1 as ft
from trade_platform import prospective_pilot_v1 as pp
from trade_platform.binance_vision_um_history_v1 import BinanceHistoryError
from trade_platform.research_evidence_v1 import report_kind_v1
from trade_platform.research_registry_v1 import ResearchRegistryV1


def morning(day):
    return datetime(*day.timetuple()[:3], 9, tzinfo=UTC)


def body(report):
    return {key: value for key, value in report.items() if key not in ("made_at", "content_hash")}


class PilotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.archive = Path(folder.name) / "tracking", Archive()
        self.registry = ResearchRegistryV1(Path(folder.name) / "registry.sqlite", now=datetime(2026, 12, 29, tzinfo=UTC))
        terms = patch.dict(bv.TERMS_V1, {"sha256": sha256(TERMS).hexdigest()})
        terms.start()
        self.addCleanup(terms.stop)

    def step(self, day, root=None, archive=None):
        root = root or self.root
        pp.update_pilot_v1(root, lambda _: self.registry, morning(day), fetch=(archive or self.archive).fetch)
        return pp.read_pilot_report_v1(root)

    def test_the_declaration_is_fixed_and_leaves_the_tracking_alone(self):
        declared = pp.PILOT_DECLARATION_V1
        self.assertEqual(declared["tracking_declaration_hash"], "cedef659b30a447bd3b40700ed83986e10b66c23a740db360c0f51978d047fc2")  # pragma: allowlist secret
        self.assertEqual((declared["active_first_day"], declared["active_last_day"]), ("2027-01-30", "2027-02-28"))
        self.assertEqual((pp.ACTIVE_LAST_V1 - pp.ACTIVE_FIRST_V1).days + 1, 30)
        self.assertLess(date.fromisoformat(declared["declared_on"]), ft.FIRST_DAY_V1)

    def test_warm_up_has_no_decision_and_no_figure(self):
        report = self.step(date(2027, 1, 20))
        self.assertEqual((report["data_through"], report["account"], report["events"], report["days"]), ("2027-01-19", None, [], []))
        self.assertEqual(pp.pilot_status_v1(report, morning(date(2027, 1, 20))), "WARMING_UP")

    def test_the_first_purchase_and_why(self):
        report = self.step(date(2027, 2, 2))
        first = report["events"][0]
        self.assertEqual((first["day"], first["action"], first["side"], first["reason"]), ("2027-01-30", "OPEN", "LONG", "PRICE_HIGHER_THAN_BEFORE"))
        self.assertEqual((first["evidence"]["decided_on"], first["evidence"]["compared_on"]), ("2027-01-29", "2027-01-01"))
        self.assertGreater(D(first["evidence"]["close"]), D(first["evidence"]["compared_close"]))
        self.assertEqual((report["account"]["open_positions"], report["account"]["places"], report["days"][0]["total"]), (3, 3, "0.00000000"))
        self.assertEqual(pp.pilot_status_v1(report, morning(date(2027, 2, 2))), "RUNNING")
        # The same account as the tracking itself.
        self.assertEqual(report["account"]["net_return"], ft.read_report_v1(self.root)["together"]["net_return"])

    def test_the_window_ends_after_30_days_and_stays_as_it_was(self):
        ended = self.step(date(2027, 3, 1))
        self.assertEqual((ended["days"][-1]["day"], len(ended["days"]) - 1), ("2027-02-28", 30))
        turn = [event for event in ended["events"] if event["day"] == "2027-02-25"]
        self.assertEqual({(event["action"], event["side"]) for event in turn}, {("CLOSE", "LONG"), ("OPEN", "SHORT")})
        self.assertGreater(D(turn[0]["trading_cost"]), 0)
        later = self.step(date(2027, 4, 10))
        self.assertEqual((later["days"], later["events"], later["account"]), (ended["days"], ended["events"], ended["account"]))
        self.assertEqual(pp.pilot_status_v1(later, morning(date(2027, 6, 1))), "COMPLETE")

    def test_no_later_price_reaches_an_earlier_day(self):
        early = self.step(date(2027, 2, 10))
        other = self.root.parent / "other"
        changed = Archive(turn=45)
        self.step(date(2027, 2, 10), root=other, archive=changed)
        changed.lift, changed.made = D(500), {}  # every file published from now on shows other prices
        late = self.step(date(2027, 2, 20), root=other, archive=changed)
        # The newest day of the early report held the cost of closing, so it is compared without it.
        self.assertEqual(late["days"][: len(early["days"]) - 1], early["days"][:-1])
        self.assertEqual([event for event in late["events"] if event["day"] <= early["data_through"]], early["events"])

    def test_restarts_and_replays_give_the_same_report(self):
        for day in (date(2027, 2, 3), date(2027, 2, 9), date(2027, 2, 9), date(2027, 2, 20)):
            stepped = self.step(day)
        at_once = self.step(date(2027, 2, 20), root=self.root.parent / "fresh")
        self.assertEqual(body(stepped), body(at_once))
        # Every look was recorded before it was read, and recording the same days again added nothing.
        uses = self.registry.uses()
        self.assertEqual(len(uses), len({tuple(sorted((key, str(value)) for key, value in one.items() if key != "recorded_at")) for one in uses}))
        self.assertTrue(any(one["purpose"] == "TRACKED" for one in uses))

    def test_an_interrupted_step_keeps_the_figures_says_why_and_recovers(self):
        before = self.step(date(2027, 2, 3))

        def down(url):
            raise BinanceHistoryError("archive_unreachable")

        with self.assertRaises(BinanceHistoryError):
            pp.update_pilot_v1(self.root, lambda _: self.registry, morning(date(2027, 2, 4)), fetch=down)
        blocked = pp.read_pilot_report_v1(self.root)
        self.assertEqual((blocked["problem"], blocked["days"]), ("archive_unreachable", before["days"]))
        self.assertEqual(pp.pilot_status_v1(blocked, morning(date(2027, 2, 4))), "BLOCKED")
        again = self.step(date(2027, 2, 4))
        self.assertEqual((again["problem"], again["data_through"]), (None, "2027-02-03"))

    def test_missing_and_old_data_are_said(self):
        self.assertEqual(pp.pilot_status_v1(None, morning(date(2026, 12, 30))), "NOT_STARTED")
        self.assertEqual(pp.pilot_status_v1(None, morning(date(2027, 1, 10))), "WAITING_FOR_DATA")
        report = self.step(date(2027, 2, 3))
        self.assertEqual(pp.pilot_status_v1(report, morning(date(2027, 2, 3) + timedelta(days=4))), "WAITING_FOR_DATA")

    def test_an_altered_report_is_not_shown_and_the_vault_knows_the_kind(self):
        self.step(date(2027, 2, 3))
        file = self.root / pp.PILOT_REPORT_V1
        self.assertEqual(report_kind_v1(file.read_bytes())[0], pp.PILOT_VERSION_V1)
        file.write_text(file.read_text().replace('"problem": null', '"problem": "x"'))
        view = pp.pilot_view_v1(self.root, morning(date(2027, 2, 3)))
        self.assertEqual((view["status"], view["report"]), ("BLOCKED", None))
        self.assertEqual(pp.pilot_view_v1(None, morning(date(2027, 2, 3)))["status"], "NOT_CONNECTED")


if __name__ == "__main__":
    unittest.main()
