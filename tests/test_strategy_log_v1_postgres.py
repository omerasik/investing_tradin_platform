"""Log of strategy tests against PostgreSQL: the server's own result, decisions, finding a tried idea, access."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from tests import test_instrument_chart_v1 as chart_fixtures
from tests.rule_strategy_fixtures import document
from tests.test_multi_market_engine_v1 import pair, rotation
from tests.test_prop_firm_test_v1 import INVENTED, RULES
from tests.test_strategy_builder_v1 import AVERAGE, COSTS
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.prop_firm_rulebook_v1 import NOT_IN_RULEBOOK
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole
from trade_platform.strategy_log_v1 import PostgresStrategyLogV1

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/strategy-log"


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class StrategyLogPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self._temp = Path(folder.name), folder
        rows = [chart_fixtures._row(chart_fixtures.START + timedelta(minutes=m), m % 7) for m in range(200)]
        self.series = chart_fixtures.ChartCandleTests._series(self, rows)  # type: ignore[arg-type]
        # The market is unique, so that saved tests of other test runs in a shared database are never counted here.
        self.series = self.series.model_copy(update={"instrument": f"T{uuid4().hex[:12]}"})
        others = [chart_fixtures._row(chart_fixtures.START + timedelta(minutes=m), m * m % 11) for m in range(200)]
        self.second = chart_fixtures.ChartCandleTests._series(self, others, instrument=f"T{uuid4().hex[:12]}")  # type: ignore[arg-type]
        self.api = self.client()
        self.made: list[str] = []
        self.addCleanup(self._remove)

    def _remove(self) -> None:
        for test_id in self.made:
            last = self.api.get(f"{URL}/{test_id}").json()["revisions"][-1]
            if last["status"] != "VOIDED":
                self.api.post(f"{URL}/{test_id}/void", json={"expected_revision": last["revision"], "reason": "test", "idempotency_key": uuid4().hex})

    def client(self, role: OperatorRole = OperatorRole.OPERATOR, *, configured: bool = True) -> TestClient:
        queries = Mock()
        known = {item.manifest_hash: item for item in (self.series, self.second)}
        queries.chart_series_ref.side_effect = lambda manifest, *_, **__: known[manifest]
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(TOKEN, role=role), InMemoryRateLimiter(max_requests=500),
                        operator_dashboard_queries=queries, research_data_root=self.root,
                        strategy_log=PostgresStrategyLogV1(self.db) if configured else None)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    def request_body(self, **changes: Any) -> dict[str, Any]:
        return {"series": self.series.manifest_hash, "timeframe": "1m", "strategy": document(**AVERAGE), "costs": COSTS,
                "capital": "1000", "check_percent": "30", "chosen": {"n": "10"}, **changes}

    def save(self, body: dict[str, Any] | None = None, **typed: Any) -> dict[str, Any]:
        body = body or self.request_body()
        seen = self.api.post("/strategy-builder/test", json=body).json()
        response = self.api.post(URL, json={**body, "name": "Average", "candles_sha256": seen["data"]["candles_sha256"],
                                            "idempotency_key": uuid4().hex, **typed})
        self.assertEqual(response.status_code, 200, response.text)
        self.made.append(response.json()["test_id"])
        return response.json()

    def test_the_server_stores_its_own_result_and_every_decision_stays(self) -> None:
        body = self.request_body()
        shown = self.api.post("/strategy-builder/test", json=body).json()
        made = self.save(body)
        self.assertEqual((made["status"], made["verdict"]), ("OPEN", None))
        path = f"{URL}/{made['test_id']}"
        test = self.api.get(path).json()["test"]
        for key in ("build", "check", "build_hold", "data", "variant_hash", "notes"):
            self.assertEqual(test["result"][key], shown[key])
        self.assertEqual((test["result"]["versions"], test["result"]["authority"]), (3, "RESEARCH_ONLY"))
        # What was stored runs again as it is and gives the same answer.
        self.assertEqual(self.api.post("/strategy-builder/test", json=test["request"]).json(), shown)
        decided = self.api.post(f"{path}/revisions", json={"name": "Average", "verdict": "REJECTED", "reason": "Costs eat it",
                                                           "next_question": "Longer candles?", "expected_revision": 1, "idempotency_key": uuid4().hex})
        self.assertEqual((decided.status_code, decided.json()["status"]), (200, "CLOSED"), decided.text)
        stale = self.api.post(f"{path}/revisions", json={"name": "Other", "expected_revision": 1, "idempotency_key": uuid4().hex})
        self.assertEqual((stale.status_code, stale.json()["detail"]), (409, "test_changed_since_it_was_read"))
        history = self.api.get(path).json()
        self.assertEqual([(row["revision"], row["verdict"]) for row in history["revisions"]], [(1, None), (2, "REJECTED")])
        self.assertEqual(history["test"]["result"], test["result"])
        row = next(row for row in self.api.get(URL, params={"limit": 100}).json()["tests"] if row["test_id"] == made["test_id"])
        self.assertEqual((row["verdict"], row["reason"]), ("REJECTED", "Costs eat it"))

    def test_a_tried_idea_is_found_inside_a_range_and_the_check_wears_out(self) -> None:
        first = self.save(verdict="REJECTED", reason="Too few trades")
        inside = document(**{**AVERAGE, "features": {"x": {"kind": "sma", "length": "20"}}, "parameters": {},
                             "long_entry": {"left": "close", "op": ">", "right": "x"}, "long_exit": {"left": "close", "op": "<", "right": "x"}})
        found = self.api.post(f"{URL}/find", json={"strategy": inside}).json()
        self.assertIn(first["test_id"], [row["test_id"] for row in found["tests"]])
        other = {**inside, "features": {"x": {"kind": "sma", "length": "17"}}}
        self.assertEqual(self.api.post(f"{URL}/find", json={"strategy": other}).json(), {"version": "strategy-log-v1", "total": 0, "tests": []})
        self.assertEqual(self.api.post(f"{URL}/find", json={"strategy": {}}).status_code, 422)
        second = self.save(self.request_body(strategy={**inside, "features": {"x": {"kind": "sma", "length": "12"}}}, chosen=None))
        used = {test["test_id"]: test["earlier_tests_on_check"] for test in self.api.get(URL, params={"limit": 100}).json()["tests"]}
        self.assertEqual((used[first["test_id"]], used[second["test_id"]]), (0, 1))
        # Removing the first test does not unsee it.
        self.api.post(f"{URL}/{first['test_id']}/void", json={"expected_revision": 1, "reason": "Mistake", "idempotency_key": uuid4().hex})
        self.assertEqual(self.api.get(f"{URL}/{second['test_id']}").json()["test"]["earlier_tests_on_check"], 1)
        self.assertNotIn(first["test_id"], [row["test_id"] for row in self.api.get(URL, params={"limit": 100}).json()["tests"]])

    def markets_body(self, **changes: Any) -> dict[str, Any]:
        return {"markets": [self.series.manifest_hash, self.second.manifest_hash], "timeframe": "1m", "strategy": rotation(name="Mine"), "costs": COSTS,
                "capital": "1000", "check_percent": "30", **changes}

    def save_markets(self, **changes: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        body = self.markets_body(**changes)
        shown = self.api.post("/strategy-builder/markets-test", json=body)
        self.assertEqual(shown.status_code, 200, shown.text)
        response = self.api.post(URL, json={**body, "name": "Rotation", "candles_sha256": shown.json()["data"]["candles_sha256"], "idempotency_key": uuid4().hex})
        self.assertEqual(response.status_code, 200, response.text)
        self.made.append(response.json()["test_id"])
        return response.json(), shown.json()

    def test_a_test_over_several_markets_is_in_the_same_log(self) -> None:
        single = self.save()
        made, shown = self.save_markets()
        test = self.api.get(f"{URL}/{made['test_id']}").json()["test"]
        for key in ("kind", "build", "check", "build_simple", "check_simple", "data", "luck", "other_days", "strategy_hash", "notes"):
            self.assertEqual(test["result"][key], shown[key])
        self.assertNotIn("curve", test["result"])
        self.assertEqual([item["name"] for item in test["result"]["markets"]], sorted([str(self.series.instrument), str(self.second.instrument)]))
        # What was stored runs again as it is and gives the same answer.
        self.assertEqual(self.api.post("/strategy-builder/markets-test", json=test["request"]).json(), shown)
        self.assertEqual((test["earlier_tests_on_check"], test["luck_with_tries"]["tries"]), (1, 1))
        self.assertEqual(float(test["luck_with_tries"]["chance"]), float(shown["luck"]["chance"]))
        # The same rules under other names are found, and only they.
        found = self.api.post(f"{URL}/find", json={"strategy": rotation(invested="0.4")}).json()
        self.assertIn(made["test_id"], [row["test_id"] for row in found["tests"]])
        self.assertNotIn(made["test_id"], [row["test_id"] for row in self.api.post(f"{URL}/find", json={"strategy": pair()}).json()["tests"]])
        self.assertEqual(self.api.post(f"{URL}/find", json={"strategy": {"schema": "multi-market-strategy-v1"}}).status_code, 422)
        # A second rotation makes the luck of both worth less, and a removed one still counts.
        other, _ = self.save_markets(strategy=rotation(score={"feature": "move", "prefer": "lowest"}))
        self.api.post(f"{URL}/{other['test_id']}/void", json={"expected_revision": 1, "reason": "Mistake", "idempotency_key": uuid4().hex})
        self.assertEqual(self.api.get(f"{URL}/{made['test_id']}").json()["test"]["luck_with_tries"]["tries"], 2)
        self.assertIsNone(self.api.get(f"{URL}/{single['test_id']}").json()["test"]["luck_with_tries"])
        rules = {"test_id": made["test_id"], "days": "1", "source": INVENTED, "rules": {**RULES, "allowed_instruments": NOT_IN_RULEBOOK}}
        answer = self.api.post("/prop-firm/test", json=rules)
        self.assertEqual((answer.status_code, [r["code"] for r in answer.json()["detail"]["reasons"]]), (422, ["no_whole_window"]), answer.text)

    def test_a_test_over_several_markets_is_refused_like_any_other(self) -> None:
        base = {**self.markets_body(), "name": "A", "candles_sha256": "0" * 64, "idempotency_key": uuid4().hex}
        changed = self.api.post(URL, json=base)
        self.assertEqual((changed.status_code, changed.json()["detail"]), (409, "candles_changed_since_the_test"))
        for change in ({"result": {}}, {"series": self.series.manifest_hash}, {"capital": None}, {"markets": [self.series.manifest_hash]}):
            with self.subTest(change=change):
                self.assertEqual(self.api.post(URL, json={**base, **change}).status_code, 422)
        self.assertEqual(self.client(OperatorRole.VIEWER).post(URL, json=base).status_code, 403)

    def test_evaluation_rules_read_the_saved_test(self) -> None:
        made = self.save()
        body = {"test_id": made["test_id"], "days": "1", "source": INVENTED, "rules": {**RULES, "allowed_instruments": NOT_IN_RULEBOOK}}
        answer = self.api.post("/prop-firm/test", json=body)
        # The saved test was found and its candles are the same; its three hours hold no whole day.
        self.assertEqual((answer.status_code, [r["code"] for r in answer.json()["detail"]["reasons"]]), (422, ["no_whole_window"]), answer.text)
        self.assertEqual(self.api.post("/prop-firm/test", json={**body, "test_id": str(uuid4())}).status_code, 404)
        self.api.post(f"{URL}/{made['test_id']}/void", json={"expected_revision": 1, "reason": "Mistake", "idempotency_key": uuid4().hex})
        self.assertEqual(self.api.post("/prop-firm/test", json=body).status_code, 404)
        self.assertEqual(self.client(configured=False).post("/prop-firm/test", json=body).status_code, 503)
        self.assertEqual(TestClient(self.api.app).post("/prop-firm/test", json=body).status_code, 401)

    def test_refusals(self) -> None:
        seen = self.api.post("/strategy-builder/test", json=self.request_body()).json()["data"]["candles_sha256"]
        base = {**self.request_body(), "name": "A", "candles_sha256": seen, "idempotency_key": uuid4().hex}
        changed = self.api.post(URL, json={**base, "candles_sha256": "0" * 64})
        self.assertEqual((changed.status_code, changed.json()["detail"]), (409, "candles_changed_since_the_test"))
        half = self.api.post(URL, json={**base, "verdict": "KEPT"})
        self.assertEqual((half.status_code, half.json()["detail"]), (422, "decision_needs_a_verdict_and_a_reason"))
        for change in ({"verdict": "ADMITTED", "reason": "x"}, {"name": ""}, {"result": {}}, {"capital": None}, {"chosen": {"n": "7"}}):
            with self.subTest(change=change):
                self.assertEqual(self.api.post(URL, json={**base, **change}).status_code, 422)
        self.assertEqual(self.api.get(f"{URL}/{uuid4()}").json()["detail"], "test_not_found")

    def test_a_repeated_request_is_stored_once(self) -> None:
        key = uuid4().hex
        self.assertEqual(self.save(idempotency_key=key), self.save(idempotency_key=key))
        del self.made[1]

    def test_only_a_writer_may_write_and_a_missing_store_says_so(self) -> None:
        viewer, body = self.client(OperatorRole.VIEWER), {**self.request_body(), "name": "A", "candles_sha256": "0" * 64, "idempotency_key": "k"}
        self.assertEqual((viewer.get(URL).status_code, viewer.post(URL, json=body).status_code), (200, 403))
        self.assertEqual(TestClient(self.api.app).get(URL).status_code, 401)
        self.assertEqual(self.client(configured=False).get(URL).status_code, 503)

    def test_a_stored_version_cannot_be_changed(self) -> None:
        made = self.save()
        for statement in ("UPDATE personal_strategy_test_revisions SET result='{}' WHERE test_id=%s",
                          "DELETE FROM personal_strategy_test_revisions WHERE test_id=%s"):
            with self.subTest(statement=statement), self.assertRaises(PersistenceError), self.db.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(statement, (made["test_id"],))


if __name__ == "__main__":
    unittest.main()
