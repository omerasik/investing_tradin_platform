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

    def test_a_rebalance_plan_reads_the_portfolio_and_changes_nothing(self):
        c = self.client()
        pid = c.post("/personal-portfolios", json={"name": "Plan", "base_currency": "USD", "idempotency_key": uuid4().hex}).json()["portfolio_id"]
        for path, body in (("transactions", {"transaction_type": "DEPOSIT", "trade_date": "2026-01-02", "amount": "1000"}),
                           ("transactions", {"transaction_type": "BUY", "trade_date": "2026-01-03", "instrument_id": self.iid, "quantity": "6", "price": "100", "fee": "0"})):
            self.assertEqual(c.post(f"/personal-portfolios/{pid}/{path}", json={**body, "idempotency_key": uuid4().hex}).status_code, 201)
        url, body = f"/personal-portfolios/{pid}/rebalance-plan", {
            "targets": [{"instrument_id": self.iid, "percent": "80", "whole_units": False}],
            "cash_percent": "20", "contribution": "500", "cost_percent": "0", "allow_selling": False}
        refused = c.post(url, json=body)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual([r["code"] for r in refused.json()["detail"]["reasons"]], ["missing_price"])
        self.assertIn("PA" + self.tag, refused.json()["detail"]["reasons"][0]["message"])
        c.post(f"/personal-portfolios/{pid}/valuations", json={"instrument_id": self.iid, "price": "150", "as_of": "2026-01-04", "idempotency_key": uuid4().hex})
        before = c.get(f"/personal-portfolios/{pid}").json()
        # 900 held, 400 cash and 500 added make 1,800; 80% is 1,440, so 540 more: 3.6 units at 150.
        plan = c.post(url, json=body).json()
        self.assertEqual((plan["total_after"], plan["total_bought"], plan["total_sold"]), ("1800.00000000", "540.00000000", "0.00000000"))
        self.assertEqual((plan["rows"][0]["trade_quantity"], plan["rows"][0]["percent_after"], plan["reaches_targets"]), ("3.60000000", "80", True))
        self.assertEqual((plan["cash"]["after"], plan["newest_price_day"]), ("360.00000000", "2026-01-04"))
        self.assertEqual(c.get(f"/personal-portfolios/{pid}").json(), before)

        # A fall of 50% takes 450 of 1,300. It reads and changes nothing either.
        stress, fall = f"/personal-portfolios/{pid}/stress-test", {"changes": [{"instrument_id": self.iid, "percent": "-50"}]}
        result = c.post(stress, json=fall).json()
        self.assertEqual((result["value_before"], result["value_after"], result["change_percent"]), ("1300.00000000", "850.00000000", "-34.6154"))
        self.assertEqual((result["rows"][0]["symbol"], result["recovery_percent"]), ("PA" + self.tag, "52.9412"))
        for bad in ({"changes": []}, {"changes": fall["changes"] * 2}, {"changes": [{"instrument_id": self.iid, "percent": -50}]}, fall | {"extra": 1}):
            self.assertEqual(c.post(stress, json=bad).status_code, 422)
        self.assertEqual(c.post(f"/personal-portfolios/{uuid4()}/stress-test", json=fall).status_code, 404)
        self.assertEqual(self.client(OperatorRole.VIEWER).post(stress, json=fall).status_code, 403)
        self.assertEqual(c.get(f"/personal-portfolios/{pid}").json(), before)

        for change in ({"targets": body["targets"] * 2}, {"targets": []}, {"targets": [{"instrument_id": "NOPE", "percent": "80", "whole_units": False}]},
                       {"targets": [{"instrument_id": self.iid, "percent": "80"}]}, {"cash_percent": "19"}, {"cost_percent": None}, {"cost_percent": 1},
                       {"cash_percent": 20}, {"contribution": 500.0}, {"allow_selling": None}, {"whole_units": True}, {"extra": 1}):
            with self.subTest(change):
                self.assertEqual(c.post(url, json=body | change).status_code, 422)
        self.assertEqual(c.post(url, json={k: v for k, v in body.items() if k != "allow_selling"}).status_code, 422)
        self.assertEqual(c.post(f"/personal-portfolios/{uuid4()}/rebalance-plan", json=body).status_code, 404)
        self.assertEqual(self.client(OperatorRole.VIEWER).post(url, json=body).status_code, 403)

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
