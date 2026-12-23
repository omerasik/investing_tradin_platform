"""Saved screens: the stored form, refusals, and against PostgreSQL durable, bounded, idempotent and append-only."""

import os
import threading
import unittest

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.personal_saved_screens_v1 import (
    MAX_SAVED,
    PostgresPersonalSavedScreensV1,
    SavedScreenError,
    SavedScreenNameInUse,
    ScreenV1,
    checked_screen_v1,
)
from trade_platform.security import OperatorAuthenticator

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "saved-screens-test-token"  # pragma: allowlist secret
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
CHEAP = ScreenV1(filters=["pe_annual:lte:15"], sort="pe_annual:asc")


class CheckedScreenTests(unittest.TestCase):
    def test_one_stored_form(self):
        checked = checked_screen_v1(ScreenV1(query="  ab ", filters=["roe_annual_ending_equity:gte:0.10", "roe_annual_ending_equity:gte:0.10"],
                                             sort="pe_annual", columns="valuation"))
        self.assertEqual(checked, ScreenV1(query="ab", filters=["roe_annual_ending_equity:gte:0.10"], sort="pe_annual:desc", columns="valuation"))

    def test_refuses_what_the_screener_cannot_open(self):
        for screen, code in (
            (ScreenV1(), "screen_is_empty"),
            (ScreenV1(query="  "), "screen_is_empty"),
            (ScreenV1(filters=["nothing:gte:1"]), "screener_filter_unknown_metric"),
            (ScreenV1(filters=["pe_annual:about:1"]), "screener_filter_must_be_metric_operator_value"),
            (ScreenV1(filters=["pe_annual:ne:1"]), "screener_filter_unknown_operator"),
            (ScreenV1(filters=["pe_annual:gte:1e9"]), "screener_filter_must_be_metric_operator_value"),
            (ScreenV1(sort="nothing:asc"), "screener_sort_unknown_key"),
            (ScreenV1(columns="nothing"), "screener_columns_unknown"),
        ):
            with self.subTest(code), self.assertRaisesRegex(SavedScreenError, code):
                checked_screen_v1(screen)


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PersonalSavedScreensPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        self.store = PostgresPersonalSavedScreensV1(self.db)
        self._clear()
        self.addCleanup(self._clear)

    def _clear(self):
        for item in self.store.screens():
            self.store.remove(item.name, actor="t")

    def _events(self):
        with self.db.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM personal_saved_screen_events")
            return cursor.fetchone()[0]

    def _names(self):
        return [item.name for item in self.store.screens()]

    def test_a_screen_survives_a_new_store_and_names_are_in_order(self):
        self.store.save("Low debt", ScreenV1(filters=["long_term_debt_to_equity:lte:0.5"]), replace=False, actor="t")
        self.store.save("  Cheap   stocks ", CHEAP, replace=False, actor="t")
        saved = PostgresPersonalSavedScreensV1(self.db).screens()
        self.assertEqual([(item.name, item.screen) for item in saved],
                         [("Cheap stocks", CHEAP), ("Low debt", ScreenV1(filters=["long_term_debt_to_equity:lte:0.5"]))])

    def test_a_used_name_is_replaced_only_when_asked(self):
        self.store.save("Cheap", CHEAP, replace=False, actor="t")
        other = ScreenV1(asset_class="ETF")
        with self.assertRaises(SavedScreenNameInUse):
            self.store.save("CHEAP", other, replace=False, actor="t")
        self.assertEqual(self.store.screens()[0].screen, CHEAP)
        self.store.save("CHEAP", other, replace=True, actor="t")
        self.assertEqual([(item.name, item.screen) for item in self.store.screens()], [("CHEAP", other)])

    def test_repeating_a_request_writes_nothing(self):
        self.store.save("Cheap", CHEAP, replace=False, actor="t")
        before = self._events()
        self.store.save("Cheap", CHEAP, replace=False, actor="t")
        self.store.remove("Not saved", actor="t")
        self.assertEqual(self._events(), before)
        self.assertEqual(self.store.remove("cheap", actor="t"), [])
        self.store.remove("cheap", actor="t")
        self.assertEqual(self._events(), before + 1)
        self.store.save("Cheap", CHEAP, replace=False, actor="t")
        self.assertEqual(self._names(), ["Cheap"])

    def test_names_that_say_nothing_are_refused(self):
        for name in ("", "   ", "x" * 61, "a\u0000b", "a\u202eb"):
            with self.subTest(repr(name)), self.assertRaisesRegex(SavedScreenError, "screen_name_invalid"):
                self.store.save(name, CHEAP, replace=False, actor="t")

    def test_concurrent_writers_never_pass_the_bound(self):
        for number in range(MAX_SAVED - 1):
            self.store.save(f"Screen {number}", CHEAP, replace=False, actor="t")
        refused = []

        def add(name):
            try:
                PostgresPersonalSavedScreensV1(self.db).save(name, CHEAP, replace=False, actor="t")
            except SavedScreenError as error:
                refused.append(str(error))
        threads = [threading.Thread(target=add, args=(f"Last {number}",)) for number in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(refused, ["saved_screens_are_full"] * 2)
        self.assertEqual(len(self._names()), MAX_SAVED)
        self.store.save("Screen 0", ScreenV1(query="a"), replace=True, actor="t")  # replacing needs no free place

    def test_events_cannot_be_changed_or_deleted(self):
        self.store.save("Cheap", CHEAP, replace=False, actor="t")
        for statement in ("UPDATE personal_saved_screen_events SET name='x'", "DELETE FROM personal_saved_screen_events"):
            with self.subTest(statement), self.assertRaisesRegex(PersistenceError, ""), self.db.transaction() as connection:
                connection.cursor().execute(statement)
        self.assertEqual(self._names(), ["Cheap"])

    def test_the_api_reads_saves_replaces_and_removes(self):
        client = TestClient(build_app(audit_store=SQLiteAuditStore(), authenticator=OperatorAuthenticator(TOKEN), personal_saved_screens=self.store))
        url = "/personal-saved-screens"
        body = {"name": "Cheap", "screen": {"filters": ["pe_annual:lte:15"]}, "replace": False}
        self.assertEqual(client.get(url).status_code, 401)
        self.assertEqual(client.post(url, json=body).status_code, 401)
        self.assertEqual(client.post(f"{url}/remove", json={"name": "Cheap"}).status_code, 401)
        saved = client.post(url, json=body, headers=HEADERS)
        self.assertEqual((saved.status_code, saved.json()["screens"][0]["screen"]), (200, {
            "query": "", "asset_class": "", "filters": ["pe_annual:lte:15"], "sort": "symbol:asc", "columns": "key"}))
        self.assertEqual(client.get(url, headers=HEADERS).json(), saved.json())
        changed = {**body, "screen": {"query": "a"}}
        refused = client.post(url, json=changed, headers=HEADERS)
        self.assertEqual((refused.status_code, refused.json()["detail"]), (409, "screen_name_in_use"))
        self.assertEqual(client.post(url, json={**changed, "replace": True}, headers=HEADERS).status_code, 200)
        for bad in ({**body, "replace": "yes"}, {**body, "screen": {}}, {**body, "screen": {"as_of": "2026-01-01"}}, {**body, "name": " "}):
            self.assertEqual(client.post(url, json=bad, headers=HEADERS).status_code, 422)
        self.assertEqual(client.post(f"{url}/remove", json={"name": "Cheap"}, headers=HEADERS).json()["screens"], [])


class SavedScreensUnavailableTests(unittest.TestCase):
    def test_without_a_database_they_are_unavailable_never_empty(self):
        client = TestClient(build_app(audit_store=SQLiteAuditStore(), authenticator=OperatorAuthenticator(TOKEN)))
        self.assertEqual(client.get("/personal-saved-screens", headers=HEADERS).status_code, 503)


if __name__ == "__main__":
    unittest.main()
