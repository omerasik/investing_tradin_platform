import unittest

from fastapi.testclient import TestClient

from tests.test_trade_planner_v1 import LONG
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole

TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/trade-planner/calculate"


class TradePlannerApiTests(unittest.TestCase):
    def client(self, role=OperatorRole.VIEWER):
        self.audit = SQLiteAuditStore()
        app = build_app(PlatformConfig(), self.audit, OperatorAuthenticator(TOKEN, role=role), InMemoryRateLimiter(max_requests=1000))
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    def test_calculates_for_a_reader(self):
        response = self.client().post(URL, json=LONG)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["quantity"], "20.00000000")
        self.assertEqual(response.json()["calculation_version"], "trade-planner-v1")

    def test_requires_authentication(self):
        client = self.client()
        self.assertEqual(client.post(URL, json=LONG, headers={"Authorization": "Bearer wrong"}).status_code, 401)
        self.assertEqual(client.get(URL).status_code, 405)

    def test_json_numbers_and_unknown_fields_are_rejected(self):
        client = self.client()
        for change in ({"entry_price": 100.5}, {"entry_price": 100}, {"targets": [{"price": 110.0, "close_percent": "100"}]},
                       {"risk_pct": "1"}, {"targets": [{"price": "110", "close_percent": "100", "note": "x"}]}):
            with self.subTest(change=change):
                self.assertEqual(client.post(URL, json={**LONG, **change}).status_code, 422)

    def test_refusals_are_named(self):
        client = self.client()
        response = client.post(URL, json={})
        self.assertEqual(response.status_code, 422)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "TRADE_PLAN_REFUSED")
        self.assertIn({"code": "missing_input", "field": "stop_price", "message": "Stop price is missing."}, detail["reasons"])
        response = client.post(URL, json={**LONG, "stop_price": "NaN"})
        self.assertEqual([r["code"] for r in response.json()["detail"]["reasons"]], ["not_a_plain_decimal"])


if __name__ == "__main__":
    unittest.main()
