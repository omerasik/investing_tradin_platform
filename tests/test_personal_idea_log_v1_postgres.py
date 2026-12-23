"""Idea log against PostgreSQL: versions, conflicts, overdue ideas, access and the page contract."""

import os
import unittest
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.personal_idea_log_v1 import PostgresPersonalIdeaLogV1
from trade_platform.security import OperatorAuthenticator, OperatorRole

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/personal-ideas"
END = {"end_date": "2026-03-31", "end_price": "110", "end_reason": "EXPIRED", "benchmark_end": "5250", "acted": False, "lesson": "Too timid"}


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class IdeaLogPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)

    def setUp(self) -> None:
        self.api = self.client()
        self.made: list[str] = []
        self.addCleanup(self._remove)

    def _remove(self) -> None:
        """Take this test's ideas off the log, so that the shared database keeps no visible idea."""
        api = self.client()
        for idea_id in self.made:
            last = api.get(f"{URL}/{idea_id}").json()["revisions"][-1]
            if last["status"] != "VOIDED":
                api.post(f"{URL}/{idea_id}/void", json={"expected_revision": last["revision"], "reason": "test", "idempotency_key": uuid4().hex})

    def client(self, role: OperatorRole = OperatorRole.OPERATOR, *, configured: bool = True, today: datetime | None = None) -> TestClient:
        store = PostgresPersonalIdeaLogV1(self.db, clock=(lambda: today) if today else None) if configured else None
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN, role=role), personal_idea_log=store)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    @staticmethod
    def body(**change: object) -> dict[str, object]:
        return {"instrument_name": "ABC", "currency": "USD", "direction": "UP", "start_date": "2026-01-05", "start_price": "100", "expires_on": "2026-03-31",
                "thesis": "Margins recover", "evidence": "Annual report", "risks": "Demand falls", "invalidation": "Margin below 20 %",
                "benchmark_name": "Index", "benchmark_start": "5000", "idempotency_key": uuid4().hex} | change

    def record(self, api: TestClient | None = None, **change: object) -> dict[str, object]:
        response = (api or self.api).post(URL, json=self.body(**change))
        self.assertEqual(response.status_code, 200, response.text)
        self.made.append(response.json()["idea_id"])
        return response.json()

    def test_an_idea_runs_gets_its_outcome_and_every_version_stays(self) -> None:
        begin = self.client(today=datetime(2026, 1, 5, 12, tzinfo=UTC))
        made = self.record(begin)
        self.assertEqual((made["status"], made["move"]), ("OPEN", None))
        path = f"{URL}/{made['idea_id']}"
        early = begin.post(f"{path}/revisions", json=self.body(**END | {"end_date": "2026-01-05"}, expected_revision=1))
        self.assertEqual((early.status_code, early.json()["detail"]), (422, "idea_has_not_expired_yet"))
        row = next(i for i in self.api.get(URL).json()["ideas"] if i["idea_id"] == made["idea_id"])
        self.assertEqual((row["overdue"], row["days_written_late"], row["changed_plan_fields"]), (True, 0, []))
        done = self.api.post(f"{path}/revisions", json=self.body(**END, expected_revision=1)).json()
        self.assertEqual((done["status"], done["move"], done["against_benchmark"]), ("CLOSED", "0.10000000", "0.05000000"))
        self.api.post(f"{path}/revisions", json=self.body(**END, thesis="It was obvious", expected_revision=2))
        view = self.api.get(URL).json()
        row = next(i for i in view["ideas"] if i["idea_id"] == made["idea_id"])
        self.assertEqual((row["overdue"], row["changed_plan_fields"]), (False, ["thesis"]))
        self.assertGreaterEqual(view["statistics"]["changed_later"], 1)
        self.assertEqual(view["total"], view["open"] + view["statistics"]["ideas"])
        history = self.api.get(path).json()["revisions"]
        self.assertEqual([(r["revision"], r["status"], r["thesis"]) for r in history],
                         [(1, "OPEN", "Margins recover"), (2, "CLOSED", "Margins recover"), (3, "CLOSED", "It was obvious")])

    def test_repeats_conflicts_and_removal(self) -> None:
        body = self.body()
        first = self.api.post(URL, json=body).json()
        self.made.append(first["idea_id"])
        self.assertEqual(self.api.post(URL, json=body).json(), first)
        path = f"{URL}/{first['idea_id']}"
        self.assertEqual(self.api.post(f"{path}/revisions", json=self.body(expected_revision=1, risks="More")).status_code, 200)
        stale = self.api.post(f"{path}/revisions", json=self.body(expected_revision=1, risks="Other"))
        self.assertEqual((stale.status_code, stale.json()["detail"]), (409, "idea_changed_since_it_was_read"))
        gone = self.api.post(f"{path}/void", json={"expected_revision": 2, "reason": "Entered twice", "idempotency_key": uuid4().hex}).json()
        self.assertEqual((gone["status"], gone["void_reason"], gone["risks"]), ("VOIDED", "Entered twice", "More"))
        self.assertNotIn(first["idea_id"], [i["idea_id"] for i in self.api.get(URL).json()["ideas"]])

    def test_refusals(self) -> None:
        for change, detail in (({"evidence": " "}, "evidence_required"), ({"start_date": "2999-01-01", "expires_on": "2999-02-01"}, "idea_date_must_not_be_in_the_future"),
                               (END | {"end_date": "2026-04-01"}, "outcome_must_lie_between_start_and_expiry"), ({"end_price": "3"}, "outcome_needs_a_date_a_price_and_a_reason")):
            with self.subTest(detail=detail):
                response = self.api.post(URL, json=self.body(**change))
                self.assertEqual((response.status_code, response.json()["detail"]), (422, detail))
        for change in ({"direction": "LONG"}, {"start_price": "1e3"}, {"end_reason": "WON"}, {"score": 1}):
            with self.subTest(change=change):
                self.assertEqual(self.api.post(URL, json=self.body(**change)).status_code, 422)
        self.assertEqual(self.api.get(f"{URL}/{uuid4()}").json()["detail"], "idea_not_found")

    def test_open_ideas_come_first_by_their_last_day(self) -> None:
        for change in (END | {"end_date": "2026-02-01", "end_reason": "INVALIDATED"}, {"expires_on": "2026-05-01"}, {"expires_on": "2026-02-01"}):
            self.record(currency="XQJ", **change)
        rows = [i for i in self.api.get(URL, params={"limit": 100}).json()["ideas"] if i["currency"] == "XQJ"]
        self.assertEqual([(i["status"], i["expires_on"]) for i in rows], [("OPEN", "2026-02-01"), ("OPEN", "2026-05-01"), ("CLOSED", "2026-03-31")])

    def test_only_a_writer_may_write_and_a_missing_store_says_so(self) -> None:
        viewer = self.client(OperatorRole.VIEWER)
        self.assertEqual((viewer.get(URL).status_code, viewer.post(URL, json=self.body()).status_code), (200, 403))
        self.assertEqual(TestClient(self.api.app).get(URL).status_code, 401)
        self.assertEqual(self.client(configured=False).get(URL).status_code, 503)

    def test_a_stored_version_cannot_be_changed(self) -> None:
        made = self.record()
        for statement in ("UPDATE personal_idea_revisions SET start_price=1 WHERE idea_id=%s", "DELETE FROM personal_idea_revisions WHERE idea_id=%s"):
            with self.subTest(statement=statement), self.assertRaises(PersistenceError), self.db.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(statement, (made["idea_id"],))


if __name__ == "__main__":
    unittest.main()
