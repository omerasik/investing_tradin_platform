"""Saved evaluation rules against PostgreSQL: versions, conflicts, removal and what the table itself refuses."""

from __future__ import annotations

import os
import unittest
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.test_prop_firm_test_v1 import INVENTED, PUBLISHED, RULES
from trade_platform import prop_firm_rulebook_log_v1 as page
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/prop-firm/rulebooks"


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class RulebookLogPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)

    def setUp(self) -> None:
        self.log = page.PostgresRulebookLogV1(self.db)
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(TOKEN), InMemoryRateLimiter(max_requests=500),
                        prop_firm_rulebooks=self.log)
        self.api = TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})
        self.made: list[str] = []
        self.addCleanup(self._remove)

    def _remove(self) -> None:
        for book in self.api.get(URL).json()["rulebooks"]:
            if book["rulebook_id"] in self.made:
                self.void(book["rulebook_id"], book["versions"][0]["revision"])

    def post(self, path: str = "", **changes: Any) -> Any:
        body = {"name": "Mine", "source": PUBLISHED, "rules": RULES, "idempotency_key": uuid4().hex, **changes}
        answer = self.api.post(URL + path, json=body)
        if not path and answer.status_code == 200:
            self.made.append(answer.json()["rulebook_id"])
        return answer

    def void(self, book: str, revision: int) -> Any:
        return self.api.post(f"{URL}/{book}/void", json={"expected_revision": revision, "reason": "test", "idempotency_key": uuid4().hex})

    def listed(self, book: str) -> list[dict[str, Any]] | None:
        found = [item["versions"] for item in self.api.get(URL).json()["rulebooks"] if item["rulebook_id"] == book]
        return found[0] if found else None

    def test_a_new_document_is_a_new_version_and_the_old_one_stays(self) -> None:
        first = self.post().json()
        book = first["rulebook_id"]
        self.assertEqual((first["revision"], first["name"], first["source"]["firm"]), (1, "Mine", "Example Firm"))
        second = self.post(f"/{book}/revisions", expected_revision=1, source={**PUBLISHED, "document_version": "2027-01"},
                           rules={**RULES, "maximum_leverage": "5"}).json()
        versions = self.listed(book)
        assert versions is not None
        self.assertEqual(versions, [second, first])
        self.assertEqual([v["rules"]["maximum_leverage"] for v in versions], ["5", "2"])
        # A window that still shows the first version cannot overwrite the second.
        late = self.post(f"/{book}/revisions", expected_revision=1)
        self.assertEqual((late.status_code, late.json()["detail"]), (409, "rulebook_changed_since_it_was_read"))

    def test_only_the_latest_versions_are_listed(self) -> None:
        book = self.post(source=INVENTED).json()["rulebook_id"]
        with patch.object(page, "VERSIONS_SHOWN", 2):
            for revision in (1, 2):
                self.assertEqual(self.post(f"/{book}/revisions", expected_revision=revision, source=INVENTED).status_code, 200)
            self.assertEqual([v["revision"] for v in self.listed(book) or []], [3, 2])
        self.assertEqual(len(self.listed(book) or []), 3)

    def test_a_removed_rulebook_is_not_listed_and_takes_no_version(self) -> None:
        book = self.post().json()["rulebook_id"]
        self.assertEqual(self.void(book, 1).json(), {"rulebook_id": book, "revision": 2, "status": "VOIDED"})
        self.assertIsNone(self.listed(book))
        with self.db.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT void_reason FROM personal_rulebook_revisions WHERE rulebook_id=%s ORDER BY revision", (book,))
            self.assertEqual([row[0] for row in cursor.fetchall()], [None, "test"])
        self.assertEqual(self.post(f"/{book}/revisions", expected_revision=2).json()["detail"], "rulebook_was_removed")
        self.assertEqual(self.post(f"/{uuid4()}/revisions", expected_revision=1).status_code, 404)

    def test_a_repeated_request_is_stored_once(self) -> None:
        key = uuid4().hex
        first, again = self.post(idempotency_key=key), self.post(idempotency_key=key)
        self.assertEqual(first.json(), again.json())
        self.assertEqual(self.post(idempotency_key=key, name="Other").status_code, 409)
        self.assertEqual(len(self.listed(first.json()["rulebook_id"]) or []), 1)

    def test_the_log_has_a_bound_and_a_removal_makes_room(self) -> None:
        with patch.object(self.log, "_limit", len(self.api.get(URL).json()["rulebooks"]) + 1):
            book = self.post().json()["rulebook_id"]
            self.assertEqual(self.post(f"/{book}/revisions", expected_revision=1).status_code, 200)
            answer = self.post()
            self.assertEqual((answer.status_code, answer.json()["detail"]), (422, "rulebook_log_is_full"))
            self.void(book, 2)
            self.assertEqual(self.post().status_code, 200)

    def test_the_table_refuses_changes_and_rules_without_a_source(self) -> None:
        book = self.post().json()["rulebook_id"]
        for statement in ("UPDATE personal_rulebook_revisions SET rules='{}' WHERE rulebook_id=%s", "DELETE FROM personal_rulebook_revisions WHERE rulebook_id=%s"):
            with self.subTest(statement=statement), self.assertRaises(PersistenceError), self.db.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(statement, (book,))
        insert = ("INSERT INTO personal_rulebook_revisions (revision_id, rulebook_id, revision, status, name, rules_source, rules, source, idempotency_key,"
                  " content_hash, recorded_by, recorded_at) VALUES (%s, %s, 1, 'OPEN', 'x', %s, '{}', 'USER_PROVIDED_UNVERIFIED', %s, %s, 'x', now())")
        document = {"kind": "FIRM_PUBLISHED_DOCUMENT", "document_url": "https://example.com", "document_version": "1", "retrieved_on": "2026-01-01"}
        for source in ({}, {"kind": "OTHER"}, {**document, "document_url": "http://example.com"}, {**document, "document_version": " "},
                       {**document, "retrieved_on": None}, {"kind": "FIRM_PUBLISHED_DOCUMENT"}):
            with self.subTest(source=source), self.assertRaisesRegex(Exception, "."), self.db.transaction() as connection, connection.cursor() as cursor:
                with self.assertRaisesRegex(Exception, "personal_rulebook_source_named"):
                    cursor.execute(insert, (uuid4(), uuid4(), Jsonb(source), uuid4().hex, "0" * 64))
                raise PersistenceError("nothing of this test is kept")


if __name__ == "__main__":
    unittest.main()
