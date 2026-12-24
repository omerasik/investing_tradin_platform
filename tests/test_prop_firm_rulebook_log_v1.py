"""Saved evaluation rules without a database: what is stored of a rulebook and what is refused before storing."""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from tests.test_prop_firm_test_v1 import INVENTED, PUBLISHED, RULES, TODAY, parsed
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.personal_revision_log_v1 import RevisionError
from trade_platform.prop_firm_rulebook_log_v1 import MAX_CHARACTERS, rulebook_content_v1
from trade_platform.prop_firm_rulebook_v1 import NOT_IN_RULEBOOK
from trade_platform.prop_firm_test_v1 import parse_rulebook_v1
from trade_platform.security import (
    InMemoryRateLimiter,
    OperatorAuthenticator,
    OperatorRole,
)

TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/prop-firm/rulebooks"


class RulebookContentTests(unittest.TestCase):
    def test_saved_rules_give_the_same_rulebook_again(self) -> None:
        unlimited = {name: NOT_IN_RULEBOOK for name in ("daily_loss", "maximum_drawdown", "minimum_trading_days", "allowed_instruments", "maximum_leverage")}
        for source in (INVENTED, PUBLISHED):
            for changes in ({}, unlimited, {"initial_balance": "10000.00", "news_event_restriction": "NO_FILLS_IN_WINDOW"}):
                with self.subTest(source=source["kind"], changes=changes):
                    book = parsed(source, **changes)
                    content = rulebook_content_v1(" Mine ", book)
                    again = parse_rulebook_v1(content.rules, content.rules_source, reader="operator", today=TODAY)
                    self.assertEqual((content.name, again.content_hash), ("Mine", book.content_hash))
                    self.assertNotIn("selected_by", content.rules_source)

    def test_text_that_the_database_cannot_hold_is_refused(self) -> None:
        for name, source in (("A\0", INVENTED), ("A", {**PUBLISHED, "firm": "B\0"}), ("A", {**PUBLISHED, "program": "\ud800"}),
                             ("A", {**PUBLISHED, "program": "x" * MAX_CHARACTERS})):
            with self.subTest(name=name), self.assertRaisesRegex(RevisionError, "rules_cannot_be_stored"):
                rulebook_content_v1(name, parsed(source))
        with self.assertRaisesRegex(RevisionError, "name_required"):
            rulebook_content_v1("  ", parsed())


class RulebookRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Mock()

    def client(self, role: OperatorRole = OperatorRole.OPERATOR, *, configured: bool = True) -> TestClient:
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(TOKEN, role=role), InMemoryRateLimiter(max_requests=500),
                        prop_firm_rulebooks=self.store if configured else None)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    def body(self, **changes: Any) -> dict[str, Any]:
        return {"name": "Mine", "source": PUBLISHED, "rules": RULES, "idempotency_key": uuid4().hex, **changes}

    def test_missing_rules_are_named_and_nothing_is_stored(self) -> None:
        for path, body in ((URL, self.body(rules={**RULES, "profit_target": None}, source={**PUBLISHED, "document_url": "http://example.com"})),
                           (f"{URL}/{uuid4()}/revisions", self.body(rules={**RULES, "profit_target": None, "currency": ""}, expected_revision=1))):
            with self.subTest(path=path):
                answer = self.client().post(path, json=body)
                self.assertEqual(answer.status_code, 422)
                self.assertIn("profit_target", [reason["field"] for reason in answer.json()["detail"]["reasons"]])
        self.assertEqual(self.client().post(URL, json=self.body(name=" ")).json()["detail"], "name_required")
        self.assertEqual(self.client().post(URL, json=self.body(extra=1)).status_code, 422)
        self.store.record.assert_not_called()

    def test_access(self) -> None:
        self.store.books.return_value = []
        viewer, name = self.client(OperatorRole.VIEWER), uuid4()
        self.assertEqual(viewer.get(URL).json()["rulebooks"], [])
        for path, body in ((URL, self.body()), (f"{URL}/{name}/revisions", self.body(expected_revision=1)),
                           (f"{URL}/{name}/void", {"expected_revision": 1, "reason": "x", "idempotency_key": "k"})):
            with self.subTest(path=path):
                self.assertEqual(viewer.post(path, json=body).status_code, 403)
                self.assertEqual(TestClient(viewer.app).post(path, json=body).status_code, 401)
                self.assertEqual(self.client(configured=False).post(path, json=body).status_code, 503)
        self.assertEqual(TestClient(viewer.app).get(URL).status_code, 401)
        self.assertEqual(self.client(configured=False).get(URL).status_code, 503)
        self.store.record.assert_not_called()
        self.store.void.assert_not_called()


if __name__ == "__main__":
    unittest.main()
