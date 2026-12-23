"""Trade journal against PostgreSQL: append-only revisions, conflicts, replays, access and the page contract."""

import os
import threading
import unittest
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.personal_trade_journal_v1 import PostgresPersonalTradeJournalV1
from trade_platform.security import OperatorAuthenticator, OperatorRole

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/personal-trade-journal"
CLOSE = {"exit_date": "2026-01-09", "exit_price": "112.5", "fees": "3", "followed_plan": True, "lesson": "Waited"}


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class TradeJournalPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)

    def setUp(self) -> None:
        self.api = self.client()
        self.made: list[str] = []
        self.addCleanup(self._remove)

    def _remove(self) -> None:
        """Take this test's trades off the journal, so that the shared database keeps no visible trade."""
        for trade_id in self.made:
            last = self.api.get(f"{URL}/{trade_id}").json()["revisions"][-1]
            if last["status"] != "VOIDED":
                self.api.post(f"{URL}/{trade_id}/void", json={"expected_revision": last["revision"], "reason": "test", "idempotency_key": uuid4().hex})

    def client(self, role: OperatorRole = OperatorRole.OPERATOR, *, configured: bool = True) -> TestClient:
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN, role=role),
                        personal_trade_journal=PostgresPersonalTradeJournalV1(self.db) if configured else None)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    @staticmethod
    def body(**change: object) -> dict[str, object]:
        return {"instrument_name": "ABC", "currency": "USD", "direction": "LONG", "quantity": "10", "entry_date": "2026-01-05",
                "entry_price": "100", "stop_price": "95", "setup": "Breakout", "reason": "Above the range", "idempotency_key": uuid4().hex} | change

    def record(self, **change: object) -> dict[str, object]:
        response = self.api.post(URL, json=self.body(**change))
        self.assertEqual(response.status_code, 200, response.text)
        self.made.append(response.json()["trade_id"])
        return response.json()

    def rows(self, trade_id: object) -> int:
        with self.db.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM personal_trade_journal_revisions WHERE trade_id=%s", (trade_id,))
            return int(cursor.fetchone()[0])

    def test_a_trade_is_opened_closed_corrected_and_removed_and_every_version_stays(self) -> None:
        made = self.record()
        self.assertEqual((made["status"], made["revision"], made["net_result"], made["planned_risk"]), ("OPEN", 1, None, "50.00000000"))
        path = f"{URL}/{made['trade_id']}"
        done = self.api.post(f"{path}/revisions", json=self.body(**CLOSE, expected_revision=1)).json()
        self.assertEqual((done["status"], done["net_result"], done["r_multiple"]), ("CLOSED", "122.00000000", "2.44000000"))
        self.api.post(f"{path}/revisions", json=self.body(**CLOSE, stop_price="90", expected_revision=2))
        view = self.api.get(URL).json()
        listed = next(row for row in view["trades"] if row["trade_id"] == made["trade_id"])
        self.assertEqual((listed["revision"], listed["changed_plan_fields"], listed["entered_after_the_end"]), (3, ["stop_price"], False))
        gone = self.api.post(f"{path}/void", json={"expected_revision": 3, "reason": "Entered twice", "idempotency_key": uuid4().hex}).json()
        self.assertEqual((gone["status"], gone["void_reason"], gone["exit_price"]), ("VOIDED", "Entered twice", "112.50000000"))
        self.assertNotIn(made["trade_id"], [row["trade_id"] for row in self.api.get(URL).json()["trades"]])
        history = self.api.get(path).json()["revisions"]
        self.assertEqual([(r["revision"], r["status"], r["stop_price"]) for r in history],
                         [(1, "OPEN", "95.00000000"), (2, "CLOSED", "95.00000000"), (3, "CLOSED", "90.00000000"), (4, "VOIDED", "90.00000000")])
        again = self.api.post(f"{path}/revisions", json=self.body(expected_revision=4))
        self.assertEqual((again.status_code, again.json()["detail"]), (409, "trade_was_removed"))

    def test_a_repeated_request_adds_nothing_also_after_the_trade_moved_on(self) -> None:
        body = self.body()
        first = self.api.post(URL, json=body).json()
        self.made.append(first["trade_id"])
        path = f"{URL}/{first['trade_id']}/revisions"
        change = self.body(**CLOSE, expected_revision=1)
        self.assertEqual(self.api.post(path, json=change).json(), self.api.post(path, json=change).json())
        self.assertEqual(self.api.post(URL, json=body).json(), first)
        self.assertEqual(self.rows(first["trade_id"]), 2)
        reused = self.api.post(URL, json=body | {"quantity": "11"})
        self.assertEqual((reused.status_code, reused.json()["detail"]), (409, "idempotency_key_reused_with_different_content"))

    def test_two_windows_cannot_overwrite_each_other(self) -> None:
        made = self.record()
        path, codes = f"{URL}/{made['trade_id']}/revisions", []

        def change(quantity: int) -> None:
            codes.append(self.client().post(path, json=self.body(quantity=str(quantity), expected_revision=1)).status_code)
        threads = [threading.Thread(target=change, args=(n,)) for n in range(1, 5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(codes), [200, 409, 409, 409])
        self.assertEqual(self.rows(made["trade_id"]), 2)

    def test_refusals(self) -> None:
        for change, detail in (
            ({"stop_price": "101"}, "stop_of_a_long_trade_must_be_below_the_entry"), ({"reason": "  "}, "reason_required"),
            ({"quantity": "0"}, "quantity_must_be_positive"), ({"exit_price": "3"}, "closing_needs_exit_date_exit_price_and_fees"),
            ({"entry_date": "2999-01-01"}, "trade_date_must_not_be_in_the_future"),
        ):
            with self.subTest(detail=detail):
                response = self.api.post(URL, json=self.body(**change))
                self.assertEqual((response.status_code, response.json()["detail"]), (422, detail))
        for change in ({"quantity": "1.123456789"}, {"quantity": 10}, {"entry_price": "1e3"}, {"currency": "usd"}, {"direction": "BUY"}, {"extra": 1}):
            with self.subTest(change=change):
                self.assertEqual(self.api.post(URL, json=self.body(**change)).status_code, 422)
        self.assertEqual(self.api.get(f"{URL}/{uuid4()}").status_code, 404)
        self.assertEqual(self.api.post(f"{URL}/{uuid4()}/revisions", json=self.body(expected_revision=1)).status_code, 404)

    def test_open_trades_come_first_and_pages_do_not_change_the_figures(self) -> None:
        self.record(**(CLOSE | {"exit_price": "90"}), currency="XQJ")
        self.record(currency="XQJ")
        self.record(**(CLOSE | {"exit_date": "2026-01-12"}), currency="XQJ")
        whole = self.api.get(URL, params={"limit": 100}).json()
        mine = [row for row in whole["trades"] if row["currency"] == "XQJ"]
        self.assertEqual([(row["status"], row["exit_date"]) for row in mine], [("OPEN", None), ("CLOSED", "2026-01-12"), ("CLOSED", "2026-01-09")])
        self.assertTrue(mine[1]["entered_after_the_end"])
        paged = self.api.get(URL, params={"limit": 1, "offset": 1}).json()
        self.assertEqual((len(paged["trades"]), paged["total"], paged["statistics"]), (1, whole["total"], whole["statistics"]))
        block = next(b for b in whole["statistics"] if b["currency"] == "XQJ")
        self.assertEqual((block["trades"], block["net_result"]), (2, "19.00000000"))

    def test_only_a_writer_may_write_and_a_missing_store_says_so(self) -> None:
        viewer = self.client(OperatorRole.VIEWER)
        self.assertEqual(viewer.get(URL).status_code, 200)
        self.assertEqual(viewer.post(URL, json=self.body()).status_code, 403)
        self.assertEqual(TestClient(self.api.app).get(URL).status_code, 401)
        self.assertEqual(self.client(configured=False).get(URL).status_code, 503)

    def test_a_stored_version_cannot_be_changed(self) -> None:
        made = self.record()
        for statement in ("UPDATE personal_trade_journal_revisions SET quantity=1 WHERE trade_id=%s", "DELETE FROM personal_trade_journal_revisions WHERE trade_id=%s"):
            with self.subTest(statement=statement), self.assertRaises(PersistenceError), self.db.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(statement, (made["trade_id"],))

    def test_the_date_limit_uses_the_clock_of_the_store(self) -> None:
        early = PostgresPersonalTradeJournalV1(self.db, clock=lambda: datetime(2026, 1, 4, tzinfo=UTC))
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN, role=OperatorRole.OPERATOR), personal_trade_journal=early)
        response = TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}).post(URL, json=self.body())
        self.assertEqual(response.json()["detail"], "trade_date_must_not_be_in_the_future")


if __name__ == "__main__":
    unittest.main()
