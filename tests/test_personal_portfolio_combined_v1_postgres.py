"""Stored exchange rates and the combined total, through the API on a real database.

The database is shared: other tests keep their own portfolios in it. The tests therefore look at their own rows and use
currency codes of their own.
"""
import os
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PostgresDatabase
from trade_platform.personal_portfolio_combined_v1 import PostgresCombinedPortfoliosV1
from trade_platform.personal_portfolio_store_v1 import PostgresPersonalPortfolioStoreV1
from trade_platform.security import OperatorAuthenticator, OperatorRole

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class CombinedPortfoliosPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = PostgresDatabase(DSN)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def client(self, role: OperatorRole = OperatorRole.OPERATOR, *, configured: bool = True) -> TestClient:
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN, role=role),
                        personal_portfolio=PostgresPersonalPortfolioStoreV1(self.db),
                        personal_portfolio_combined=PostgresCombinedPortfoliosV1(self.db) if configured else None)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    @staticmethod
    def code() -> str:
        """A currency code that no other test uses."""
        number = uuid4().int
        return "X" + "".join(chr(65 + number // 26**place % 26) for place in range(2))

    def body(self, **change: object) -> dict[str, object]:
        return {"currency": "USD", "quote_currency": "TRY", "rate": "40.5", "as_of": "2026-01-05",
                "source_note": "Central bank", "idempotency_key": uuid4().hex} | change

    def test_a_portfolio_is_converted_with_the_newest_rate_and_a_correction_wins(self) -> None:
        client, own, target = self.client(), self.code(), self.code()
        while target == own:
            target = self.code()
        made = client.post("/personal-portfolios", json={"name": "FX", "base_currency": own, "idempotency_key": uuid4().hex}).json()
        client.post(f"/personal-portfolios/{made['portfolio_id']}/transactions", json={
            "transaction_type": "DEPOSIT", "trade_date": "2026-01-02", "amount": "200", "idempotency_key": uuid4().hex})

        def row() -> dict[str, object]:
            answer = client.get("/personal-portfolios-combined", params={"currency": target})
            self.assertEqual(answer.status_code, 200)
            return next(item for item in answer.json()["rows"] if item["portfolio_id"] == made["portfolio_id"])

        self.assertEqual((row()["value"], row()["unavailable_reason"]), (None, f"MISSING_EXCHANGE_RATE:{own}"))
        for change in ({"rate": "3", "as_of": "2026-01-05"}, {"rate": "9", "as_of": "2026-01-04"}):
            self.assertEqual(client.post("/personal-exchange-rates", json=self.body(currency=own, quote_currency=target, **change)).status_code, 201)
        self.assertEqual(row()["value"], "600.00000000")
        client.post("/personal-exchange-rates", json=self.body(currency=own, quote_currency=target, rate="2.5"))
        found = row()
        self.assertEqual((found["value"], found["own_value"]), ("500.00000000", "200.00000000"))
        self.assertEqual({key: found["rate"][key] for key in ("rate", "as_of", "source", "source_note")}, {
            "rate": "2.50000000", "as_of": "2026-01-05", "source": "USER_PROVIDED_UNVERIFIED", "source_note": "Central bank"})
        # The portfolio itself is untouched.
        self.assertEqual(client.get(f"/personal-portfolios/{made['portfolio_id']}").json()["snapshot"]["total_value"], "200.00000000")

    def test_repeating_a_request_stores_one_rate(self) -> None:
        client, body = self.client(), self.body()
        first, again = (client.post("/personal-exchange-rates", json=body).json() for _ in range(2))
        self.assertEqual((first["replayed"], again["replayed"]), (False, True))
        self.assertEqual(first["rate_id"], again["rate_id"])
        self.assertEqual(client.post("/personal-exchange-rates", json=body | {"rate": "41"}).status_code, 409)

    def test_a_bad_rate_is_refused(self) -> None:
        client = self.client()
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
        for change in ({"rate": "0"}, {"rate": "-1"}, {"rate": "1e3"}, {"rate": 40.5}, {"rate": "0.123456789"}, {"rate": "NaN"},
                       {"quote_currency": "USD"}, {"currency": "usd"}, {"as_of": tomorrow}, {"source_note": " "}, {"extra": 1}):
            with self.subTest(change):
                self.assertEqual(client.post("/personal-exchange-rates", json=self.body(**change)).status_code, 422)

    def test_access_is_the_same_as_for_the_portfolios(self) -> None:
        viewer = self.client(OperatorRole.VIEWER)
        self.assertEqual(viewer.get("/personal-portfolios-combined?currency=USD").status_code, 403)
        self.assertEqual(viewer.post("/personal-exchange-rates", json=self.body()).status_code, 403)
        missing = self.client(configured=False)
        self.assertEqual(missing.get("/personal-portfolios-combined?currency=USD").status_code, 503)
        self.assertEqual(missing.post("/personal-exchange-rates", json=self.body()).status_code, 503)

    def test_a_stored_rate_cannot_be_changed_and_the_table_checks_itself(self) -> None:
        rate_id = self.client().post("/personal-exchange-rates", json=self.body()).json()["rate_id"]
        with psycopg.connect(DSN) as connection:
            stored = connection.execute("SELECT rate FROM personal_exchange_rates WHERE rate_id=%s", (rate_id,)).fetchone()
            self.assertEqual(stored, (Decimal("40.50000000"),))
            for statement in ("UPDATE personal_exchange_rates SET rate=1 WHERE rate_id=%s", "DELETE FROM personal_exchange_rates WHERE rate_id=%s"):
                with self.assertRaises(psycopg.Error), connection.transaction():
                    connection.execute(statement, (rate_id,))
