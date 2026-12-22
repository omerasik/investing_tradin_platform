"""Personal watch list against PostgreSQL: durable, idempotent, bounded and append-only."""

import os
import threading
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.personal_watchlist_v1 import (
    MAX_WATCHED,
    PostgresPersonalWatchlistV1,
    WatchlistError,
)
from trade_platform.security import OperatorAuthenticator

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "watchlist-test-token"  # pragma: allowlist secret


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PersonalWatchlistPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)
        tag = uuid4().hex[:8].upper()
        cls.ids = [f"WL:{tag}:{number:02d}" for number in range(MAX_WATCHED + 2)]
        with cls.db.transaction() as connection, connection.cursor() as cursor:
            for item in cls.ids:
                cursor.execute(
                    "INSERT INTO runtime_instruments (instrument_id,symbol,venue,asset_class,quote_currency,tick_size,lot_size)"
                    " VALUES (%s,%s,'TEST','EQUITY','USD',0.01,1)", (item, item.replace(":", "")))
                cursor.execute(
                    "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
                    "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
                    "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
                    "market_session_type,representation_kind,registered_at) VALUES (%s,'EQUITY','COMMON_STOCK','TEST','TEST',"
                    "%s,'2000-01-01','USD','USD','USD',1,1,0.01,1,2,0,'UTC','US_EQUITY','DIRECT','2000-01-01T00:00:00Z')",
                    (item, item.replace(":", "")))

    def setUp(self):
        self.store = PostgresPersonalWatchlistV1(self.db)
        self._clear()
        self.addCleanup(self._clear)

    def _clear(self):
        if current := self.store.instrument_ids():
            self.store.set_watched(current, watched=False, actor="t")

    def _events(self):
        with self.db.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM personal_watchlist_events")
            return cursor.fetchone()[0]

    def test_the_list_survives_a_new_store_and_shows_the_latest_star_first(self):
        a, b = self.ids[:2]
        self.store.set_watched([a], watched=True, actor="t")
        self.store.set_watched([b], watched=True, actor="t")
        self.assertEqual(PostgresPersonalWatchlistV1(self.db).instrument_ids(), [b, a])
        self.store.set_watched([b], watched=False, actor="t")
        self.assertEqual(self.store.instrument_ids(), [a])
        self.assertEqual(self.store.set_watched([b], watched=True, actor="t"), [b, a])

    def test_repeating_a_request_writes_nothing(self):
        self.store.set_watched(self.ids[:2] + self.ids[:1], watched=True, actor="t")
        before = self._events()
        self.assertEqual(len(self.store.set_watched(self.ids[:2], watched=True, actor="t")), 2)
        self.store.set_watched([self.ids[5]], watched=False, actor="t")
        self.assertEqual(self._events(), before)

    def test_an_unknown_instrument_refuses_the_whole_change(self):
        with self.assertRaisesRegex(WatchlistError, "instrument_not_in_instrument_master"):
            self.store.set_watched([self.ids[0], "WL:NOT:REGISTERED"], watched=True, actor="t")
        self.assertEqual(self.store.instrument_ids(), [])

    def test_concurrent_writers_never_pass_the_bound(self):
        self.store.set_watched(self.ids[:MAX_WATCHED - 1], watched=True, actor="t")
        refused = []

        def add(item):
            try:
                PostgresPersonalWatchlistV1(self.db).set_watched([item], watched=True, actor="t")
            except WatchlistError as error:
                refused.append(str(error))
        threads = [threading.Thread(target=add, args=(item,)) for item in self.ids[MAX_WATCHED - 1:]]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(refused, ["watchlist_is_full"] * 2)
        self.assertEqual(len(self.store.instrument_ids()), MAX_WATCHED)

    def test_events_cannot_be_changed_or_deleted(self):
        self.store.set_watched([self.ids[0]], watched=True, actor="t")
        for statement in ("UPDATE personal_watchlist_events SET action='REMOVED'", "DELETE FROM personal_watchlist_events"):
            with self.subTest(statement), self.assertRaisesRegex(PersistenceError, ""), self.db.transaction() as connection:
                connection.cursor().execute(statement)
        self.assertEqual(self.store.instrument_ids(), [self.ids[0]])

    def test_the_api_reads_changes_and_refuses(self):
        app = build_app(audit_store=SQLiteAuditStore(), authenticator=OperatorAuthenticator(TOKEN), personal_watchlist=self.store)
        client = TestClient(app)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        body = {"instrument_ids": [self.ids[0]], "watched": True}
        self.assertEqual(client.get("/personal-watchlist").status_code, 401)
        self.assertEqual(client.post("/personal-watchlist", json=body).status_code, 401)
        changed = client.post("/personal-watchlist", json=body, headers=headers)
        self.assertEqual((changed.status_code, changed.json()), (200, {"instrument_ids": [self.ids[0]], "maximum": MAX_WATCHED}))
        self.assertEqual(client.get("/personal-watchlist", headers=headers).json()["instrument_ids"], [self.ids[0]])
        for bad in ({**body, "watched": "yes"}, {**body, "instrument_ids": []}, {**body, "note": "x"},
                    {**body, "instrument_ids": ["WL:NOT:REGISTERED"]}):
            self.assertEqual(client.post("/personal-watchlist", json=bad, headers=headers).status_code, 422)


class PersonalWatchlistUnavailableTests(unittest.TestCase):
    def test_without_a_database_the_list_is_unavailable_never_empty(self):
        client = TestClient(build_app(audit_store=SQLiteAuditStore(), authenticator=OperatorAuthenticator(TOKEN)))
        response = client.get("/personal-watchlist", headers={"Authorization": f"Bearer {TOKEN}"})
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
