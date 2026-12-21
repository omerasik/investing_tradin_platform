import os
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PostgresDatabase
from trade_platform.personal_portfolio_store_v1 import PostgresPersonalPortfolioStoreV1
from trade_platform.security import OperatorAuthenticator, OperatorRole

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PersonalPortfolioApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = PostgresDatabase(DSN)
        cls.tag = uuid4().hex[:8].upper()
        cls.iid = f"PA:{cls.tag}:AAPL"
        with cls.db.transaction() as c, c.cursor() as cur:
            cur.execute("INSERT INTO runtime_instruments VALUES (%s,%s,'TEST','EQUITY','USD',0.01,1,NULL)",
                        (cls.iid, "PA" + cls.tag))
            cur.execute(
                "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
                "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
                "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
                "market_session_type,representation_kind,registered_at) VALUES (%s,'EQUITY','COMMON_STOCK','TEST','TEST',"
                "%s,'2000-01-01','USD','USD','USD',1,1,0.01,1,2,0,'UTC','US_EQUITY','DIRECT','2000-01-01T00:00:00Z')",
                (cls.iid, "PA" + cls.tag))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def client(self, role=OperatorRole.OPERATOR):
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN, role=role),
                        personal_portfolio=PostgresPersonalPortfolioStoreV1(self.db))
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    def test_end_to_end_workflow(self):
        c = self.client()
        p = c.post("/personal-portfolios", json={"name": "API", "base_currency": "USD", "idempotency_key": uuid4().hex})
        self.assertEqual(p.status_code, 201)
        pid = p.json()["portfolio_id"]
        def post(path, body):
            return c.post(f"/personal-portfolios/{pid}/{path}", json={**body, "idempotency_key": uuid4().hex})
        self.assertEqual(post("transactions", {"transaction_type": "DEPOSIT", "trade_date": "2026-01-02", "amount": "5000"}).status_code, 201)
        buy = post("transactions", {"transaction_type": "BUY", "trade_date": "2026-01-03", "instrument_id": self.iid,
                                    "quantity": "10", "price": "100", "fee": "1"})
        self.assertEqual(buy.status_code, 201)
        self.assertEqual(post("valuations", {"instrument_id": self.iid, "price": "110", "as_of": "2026-01-04"}).status_code, 201)
        view = c.get(f"/personal-portfolios/{pid}").json()
        snap = view["snapshot"]
        self.assertEqual(snap["cash"], "3999.00000000")
        self.assertEqual(snap["total_value"], "5099.00000000")
        self.assertEqual(snap["unrealized_pnl"], "99.00000000")
        self.assertEqual(snap["holdings"][0]["price_source"], "USER_PROVIDED_UNVERIFIED")
        self.assertEqual(snap["concentration"]["calculation_version"], "portfolio-concentration-v1")
        void = c.post(f"/personal-portfolios/{pid}/transactions/{buy.json()['transaction_id']}/void",
                      json={"reason": "typo", "idempotency_key": uuid4().hex})
        self.assertEqual(void.status_code, 201)
        self.assertEqual(c.get(f"/personal-portfolios/{pid}").json()["snapshot"]["holdings"], [])
        self.assertTrue(any(i["instrument_id"] == self.iid for i in c.get("/personal-portfolios/instruments", params={"query": self.tag}).json()["instruments"]))

    def test_validation_and_error_mapping(self):
        c = self.client()
        pid = c.post("/personal-portfolios", json={"name": "V", "base_currency": "USD", "idempotency_key": uuid4().hex}).json()["portfolio_id"]
        url = f"/personal-portfolios/{pid}/transactions"
        base = {"transaction_type": "DEPOSIT", "trade_date": "2026-01-02", "amount": "10", "idempotency_key": "k"}
        self.assertEqual(c.post(url, json={**base, "amount": 10.5}).status_code, 422)  # float refused
        self.assertEqual(c.post(url, json={**base, "amount": "1e3"}).status_code, 422)
        self.assertEqual(c.post(url, json={**base, "transaction_type": "SHORT"}).status_code, 422)
        self.assertEqual(c.post(url, json={**base, "trade_date": "2999-01-01"}).status_code, 422)
        self.assertEqual(c.post(url, json={**base, "transaction_type": "WITHDRAWAL", "amount": "99"}).status_code, 422)
        self.assertEqual(c.post(url, json=base).status_code, 201)
        self.assertEqual(c.post(url, json={**base, "amount": "11"}).status_code, 409)  # same key, different content
        self.assertEqual(c.get(f"/personal-portfolios/{uuid4()}").status_code, 404)
        self.assertEqual(c.post("/personal-portfolios", json={"name": "x", "base_currency": "usd", "idempotency_key": "z"}).status_code, 422)

    def test_authorization(self):
        anon = TestClient(self.client().app)
        self.assertIn(anon.get("/personal-portfolios").status_code, (401, 403))
        # Private financial records: even reads need the data-steward permission; VIEWER/AUDITOR are refused.
        for role in (OperatorRole.VIEWER, OperatorRole.AUDITOR):
            other = self.client(role)
            self.assertEqual(other.get("/personal-portfolios").status_code, 403)
            self.assertEqual(other.get(f"/personal-portfolios/{uuid4()}").status_code, 403)
            self.assertEqual(other.get("/personal-portfolios/instruments").status_code, 403)
        self.assertEqual(self.client(OperatorRole.DATA_STEWARD).get("/personal-portfolios").status_code, 200)
        viewer = self.client(OperatorRole.VIEWER)
        denied = viewer.post("/personal-portfolios", json={"name": "x", "base_currency": "USD", "idempotency_key": "v"})
        self.assertEqual(denied.status_code, 403)

    def test_unwired_authority_fails_closed(self):
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN))
        r = TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}).get("/personal-portfolios")
        self.assertEqual(r.status_code, 503)


if __name__ == "__main__":
    unittest.main()
