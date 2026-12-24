"""Price alerts against PostgreSQL: durable, idempotent, bounded, append-only, and without a stored price."""
import os
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal as D
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from tests.test_share_price_chart_v1 import closes
from tests.test_share_price_evidence_v1 import price_set
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.operator_dashboard import PostgresOperatorDashboardQueries
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.personal_price_alerts_v1 import (
    MAX_ALERTS_V1,
    PostgresPriceAlertsV1,
    PriceAlertError,
)
from trade_platform.security import OperatorAuthenticator
from trade_platform.share_prices_v1 import SharePricesUnavailable

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "price-alert-test-token"  # pragma: allowlist secret
SET_AT, LATER = datetime(2026, 12, 16, 23, tzinfo=UTC), datetime(2026, 12, 24, 23, tzinfo=UTC)
FIRST = date(2026, 12, 1)


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PriceAlertsPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = PostgresDatabase(DSN)
        cls.addClassCleanup(cls.db.close)
        cls.symbol = f"PA{uuid4().hex[:8].upper()}"
        cls.share, cls.unpriced = f"PA:{cls.symbol}", f"PA:{cls.symbol}:NONE"
        with cls.db.transaction() as connection, connection.cursor() as cursor:
            for item, symbol in ((cls.share, cls.symbol), (cls.unpriced, f"{cls.symbol}N")):
                cursor.execute(
                    "INSERT INTO runtime_instruments (instrument_id,symbol,venue,asset_class,quote_currency,tick_size,lot_size)"
                    " VALUES (%s,%s,'XNAS','EQUITY','USD',0.01,1)", (item, symbol))
                cursor.execute(
                    "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
                    "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
                    "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
                    "market_session_type,representation_kind,registered_at) VALUES (%s,'EQUITY','COMMON_STOCK','TEST','XNAS',"
                    "%s,'2000-01-01','USD','USD','USD',1,1,0.01,1,2,0,'UTC','US_EQUITY','DIRECT','2000-01-01T00:00:00Z')", (item, symbol))

    def setUp(self):
        self.prices, self.now = price_set(symbol=self.symbol, first=FIRST, last=date(2026, 12, 16), fetched=SET_AT), SET_AT
        self.shelf = SimpleNamespace(read=lambda: self.read())
        self.read = lambda: self.prices
        self.store = PostgresPriceAlertsV1(self.db, clock=lambda: self.now)
        self.store.use_share_prices(self.shelf)
        self.addCleanup(self._clear)

    def _clear(self):
        for alert in self.store.alerts():
            self.store.remove(alert.alert_id, actor="t")

    def _later(self, by_day):
        whole = price_set(symbol=self.symbol, first=FIRST, last=date(2026, 12, 24), fetched=LATER)
        renamed = {("ACME", "XNAS"): whole.shares[self.symbol, "XNAS"]}
        changed = closes(type(whole)(whole.provider, whole.invented, whole.fetched_at, whole.first, whole.last, renamed), by_day).shares["ACME", "XNAS"]
        self.prices = type(whole)(whole.provider, whole.invented, whole.fetched_at, whole.first, whole.last, {(self.symbol, "XNAS"): changed})
        self.now = LATER

    def _events(self):
        with self.db.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM personal_price_alert_events")
            return cursor.fetchone()[0]

    def test_an_alert_is_reached_later_and_stays_until_it_is_removed(self):
        up, down = uuid4(), uuid4()
        self.store.set(up, self.share, D(35), actor="t")
        self.store.set(down, self.share, D("20.5"), actor="t")
        self.assertEqual([(a.alert_id, a.direction, a.state, a.checked_until) for a in self.store.alerts()],
                         [(down, "BELOW", "WAITING", date(2026, 12, 16)), (up, "ABOVE", "WAITING", date(2026, 12, 16))])
        self._later({date(2026, 12, 18): D(36)})
        again = PostgresPriceAlertsV1(self.db, clock=lambda: LATER)
        again.use_share_prices(self.shelf)
        found = {a.alert_id: a for a in again.alerts()}
        self.assertEqual((found[up].state, found[up].reached_day, found[up].reached_close), ("REACHED", date(2026, 12, 18), "36"))
        self.assertEqual((found[down].state, found[down].checked_until), ("WAITING", date(2026, 12, 24)))

        queries = PostgresOperatorDashboardQueries(self.db)
        queries.use_share_prices(self.shelf)

        def mine(view):
            return [item for item in view.attention if item.kind.startswith("PRICE_")]
        self.assertEqual([item.key for item in mine(queries.daily_summary(now=LATER))], [f"PRICE_REACHED:{up}"])
        self.assertIsNone(queries.daily_summary(now=LATER, day=date(2026, 12, 23)).attention)
        self.store.remove(up, actor="t")
        self.assertEqual(mine(queries.daily_summary(now=LATER)), [])

        def unreadable():
            raise SharePricesUnavailable("SHARE_PRICES_NOT_READABLE")
        self.read = unreadable
        self.assertEqual([(item.kind, item.subject) for item in mine(queries.daily_summary(now=LATER))], [("PRICE_ALERTS_NOT_CHECKED", self.symbol)])
        self.assertEqual([a.reason for a in self.store.alerts()], ["SHARE_PRICES_NOT_READABLE"])

    def test_repeating_a_request_writes_nothing(self):
        alert = uuid4()
        self.store.set(alert, self.share, D(35), actor="t")
        before = self._events()
        self.store.set(alert, self.share, D("35.00"), actor="t")
        self.assertEqual(self._events(), before)
        with self.assertRaisesRegex(PriceAlertError, "alert_id_belongs_to_another_alert"):
            self.store.set(alert, self.share, D(36), actor="t")
        self.store.remove(alert, actor="t")
        self.store.remove(alert, actor="t")
        self.store.set(alert, self.share, D(35), actor="t")  # a late repeat does not bring a removed alert back
        self.assertEqual((self._events(), self.store.alerts()), (before + 1, []))

    def test_refusals_write_nothing(self):
        before = self._events()
        for instrument, level, code in (("PA:NOT:REGISTERED", D(35), "instrument_not_in_instrument_master"),
                                        (self.unpriced, D(35), "no_recorded_price_of_this_share"), (self.share, D("30.5"), "level_is_the_last_close")):
            with self.subTest(code), self.assertRaisesRegex(PriceAlertError, code):
                self.store.set(uuid4(), instrument, level, actor="t")
        with self.assertRaisesRegex(PriceAlertError, "price_alert_not_found"):
            self.store.remove(uuid4(), actor="t")
        with self.assertRaisesRegex(PriceAlertError, "share_prices_not_connected"):
            PostgresPriceAlertsV1(self.db).set(uuid4(), self.share, D(35), actor="t")
        self.assertEqual(self._events(), before)

    def test_the_number_of_alerts_is_bounded(self):
        for number in range(MAX_ALERTS_V1):
            self.store.set(uuid4(), self.share, D(40 + number), actor="t")
        with self.assertRaisesRegex(PriceAlertError, "too_many_price_alerts"):
            self.store.set(uuid4(), self.share, D(39), actor="t")

    def test_events_cannot_be_changed_and_hold_no_price(self):
        self.store.set(uuid4(), self.share, D(35), actor="t")
        for statement in ("UPDATE personal_price_alert_events SET level=1", "DELETE FROM personal_price_alert_events"):
            with self.subTest(statement), self.assertRaises(PersistenceError), self.db.transaction() as connection:
                connection.cursor().execute(statement)
        with self.db.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT to_jsonb(e)::text FROM personal_price_alert_events e WHERE instrument_id=%s", (self.share,))
            self.assertFalse(any("30.5" in row[0] for row in cursor.fetchall()))

    def test_the_api_reads_changes_and_refuses(self):
        app = build_app(audit_store=SQLiteAuditStore(), authenticator=OperatorAuthenticator(TOKEN), personal_price_alerts=self.store)
        self.store.use_share_prices(self.shelf)
        client, headers, path = TestClient(app), {"Authorization": f"Bearer {TOKEN}"}, "/personal-price-alerts"
        body = {"alert_id": str(uuid4()), "active": True, "instrument_id": self.share, "level": "35.25"}
        self.assertEqual((client.get(path).status_code, client.post(path, json=body).status_code), (401, 401))
        changed = client.post(path, json=body, headers=headers)
        self.assertEqual((changed.status_code, [(a["level"], a["state"]) for a in changed.json()["alerts"]]), (200, [("35.25", "WAITING")]))
        self.assertEqual(client.get(path, headers=headers).json(), changed.json())
        for bad in ({"level": "0"}, {"level": "-1"}, {"level": "1e3"}, {"level": 35}, {"level": None}, {"active": "yes"}, {"active": False}, {"note": "x"},
                    {"alert_id": "x"}, {"alert_id": str(uuid4()), "level": "30.5"}):
            with self.subTest(bad):
                self.assertEqual(client.post(path, json={**body, **bad}, headers=headers).status_code, 422)
        removed = client.post(path, json={"alert_id": body["alert_id"], "active": False}, headers=headers)
        self.assertEqual((removed.status_code, removed.json()["alerts"]), (200, []))


class PriceAlertsUnavailableTests(unittest.TestCase):
    def test_without_a_database_the_alerts_are_unavailable_never_empty(self):
        client = TestClient(build_app(audit_store=SQLiteAuditStore(), authenticator=OperatorAuthenticator(TOKEN)))
        self.assertEqual(client.get("/personal-price-alerts", headers={"Authorization": f"Bearer {TOKEN}"}).status_code, 503)


if __name__ == "__main__":
    unittest.main()
