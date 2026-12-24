"""The performance of a portfolio through the API: ledger in PostgreSQL, prices in a store with invented answers."""
import json
import os
import statistics
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.config import PlatformConfig
from trade_platform.massive_eod_v1 import PriceStoreV1, ShareV1, fetch_shares_v1
from trade_platform.nyse_calendar_v1 import NEW_YORK_V1, nyse_session_days_v1
from trade_platform.persistence import PostgresDatabase
from trade_platform.personal_portfolio_store_v1 import PostgresPersonalPortfolioStoreV1
from trade_platform.security import OperatorAuthenticator, OperatorRole

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret
FIRST, LAST = date(2026, 11, 23), date(2026, 12, 4)
DAYS = nyse_session_days_v1(FIRST, LAST)
NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PerformanceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = PostgresDatabase(DSN)
        cls.symbol = "PF" + uuid4().hex[:8].upper()
        cls.iid = f"US:XNAS:{cls.symbol}"
        with cls.db.transaction() as c, c.cursor() as cur:
            cur.execute(
                "INSERT INTO runtime_instruments (instrument_id,symbol,venue,asset_class,quote_currency,tick_size,lot_size,delisted_at)"
                " VALUES (%s,%s,'XNAS','EQUITY','USD',0.01,1,NULL)", (cls.iid, cls.symbol))
            cur.execute(
                "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
                "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
                "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
                "market_session_type,representation_kind,registered_at) VALUES (%s,'EQUITY','COMMON_STOCK','NASDAQ','XNAS',"
                "%s,'2000-01-01','USD','USD','USD',1,1,0.01,1,2,0,'America/New_York','US_EQUITY','DIRECT','2000-01-01T00:00:00Z')",
                (cls.iid, cls.symbol))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "prices"

    def fill(self, first=FIRST, close=lambda index: 100, currency="usd"):
        days = nyse_session_days_v1(first, LAST)

        def get(url):
            parts, fund = urlsplit(url), "FUND" in url
            symbol = "FUND" if fund else self.symbol
            if parts.path.startswith("/v3/"):
                return json.dumps({"status": "OK", "results": {
                    "ticker": symbol, "market": "stocks", "primary_exchange": "ARCX" if fund else "XNAS", "type": "ETF" if fund else "CS",
                    "cik": None if fund else "0000000042", "composite_figi": "BBG" + symbol[:4], "currency_name": currency,
                    "list_date": "1999-01-04", "name": symbol}}).encode()
            if parts.path.startswith("/v2/"):
                rows = [{"o": 100, "h": 121, "l": 100, "c": 110 if fund else 121 if day == LAST else close(index), "v": 10,
                         "t": int(datetime(day.year, day.month, day.day, tzinfo=NEW_YORK_V1).timestamp()) * 1000} for index, day in enumerate(days)]
                return json.dumps({"ticker": symbol, "adjusted": False, "status": "OK", "results": rows}).encode()
            return b'{"status": "OK", "results": []}'
        store = PriceStoreV1(self.root)
        store.begin(terms_accepted_on=date(2026, 12, 13), today=NOW.date(), invented=True)
        fetch_shares_v1((ShareV1(self.symbol, "XNAS", "0000000042"), ShareV1("FUND", "ARCX", None)), first, LAST, get, store, clock=lambda: NOW)

    def client(self, root, role=OperatorRole.OPERATOR):
        app = build_app(config=PlatformConfig(), authenticator=OperatorAuthenticator(TOKEN, role=role),
                        personal_portfolio=PostgresPersonalPortfolioStoreV1(self.db), share_price_root=root)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})

    def portfolio(self, client, *entries):
        made = client.post("/personal-portfolios", json={"name": "Perf", "base_currency": "USD", "idempotency_key": uuid4().hex}).json()["portfolio_id"]
        for entry in entries:
            answer = client.post(f"/personal-portfolios/{made}/transactions", json={**entry, "idempotency_key": uuid4().hex})
            self.assertEqual(answer.status_code, 201, answer.text)
        return f"/personal-portfolios/{made}/performance"

    def bought(self, day=FIRST):
        return ({"transaction_type": "DEPOSIT", "trade_date": str(day), "amount": "1000"},
                {"transaction_type": "BUY", "trade_date": str(day), "instrument_id": self.iid, "quantity": "5", "price": "100", "fee": "0"})

    def test_value_return_and_fund(self):
        self.fill()
        client = self.client(self.root)
        body = client.get(self.portfolio(client, *self.bought())).json()
        self.assertEqual((body["schema_version"], body["currency"], body["unavailable_reason"]), ("personal-portfolio-performance-v1", "USD", None))
        got = body["performance"]
        self.assertEqual(got["source"], {"provider": "MASSIVE", "invented": True, "fetched_at": NOW.isoformat(), "first": str(FIRST), "last": str(LAST)})
        self.assertEqual([row["day"] for row in got["days"]], [str(day) for day in DAYS])
        self.assertEqual(got["days"][-1], {"day": str(LAST), "value": "1105.00000000", "growth": "1.10500000"})
        self.assertEqual((got["start"], got["end"], got["from_first_entry"], got["period_return"], got["annual_return"], got["deepest_fall"]),
                         (str(FIRST), str(LAST), True, "0.10500000", None, "0.00000000"))
        self.assertEqual(got["funds"], [{"symbol": "FUND", "period_return": "0.10000000"}])
        self.assertEqual((got["problem"], got["entries_after_the_end"], got["dividends_entered"], got["dividends_listed"]), (None, 0, "0.00000000", "0.00000000"))

        self.assertEqual((body["risk"]["problem"], body["risk"]["sessions"], body["risk"]["sessions_needed"]),
                         ({"code": "TOO_FEW_SESSIONS", "symbol": self.symbol}, len(DAYS) - 1, 60))

    def test_the_portfolio_is_worth_its_newest_recorded_close(self):
        self.fill()
        client = self.client(self.root)
        url = self.portfolio(client, *self.bought()).removesuffix("/performance")
        body = client.get(url).json()
        held, snapshot = body["snapshot"]["holdings"][0], body["snapshot"]
        self.assertEqual((held["price"], held["price_as_of"], held["price_source"]), ("121.00000000", str(LAST), "RECORDED_CLOSE"))
        self.assertEqual((snapshot["total_value"], snapshot["total_pnl"], snapshot["valuation_status"]),
                         ("1105.00000000", "105.00000000", "COMPLETE_WITH_RECORDED_CLOSES"))
        self.assertEqual((body["recorded_prices"], body["manual_valuations"]),
                         ({"provider": "MASSIVE", "invented": True, "last": str(LAST), "problems": []}, []))
        with self.db.transaction() as c, c.cursor() as cur:
            cur.execute("SELECT count(*) FROM personal_portfolio_valuations WHERE portfolio_id=%s", (url.rsplit("/", 1)[1],))
            self.assertEqual(cur.fetchone(), (0,))  # read, never stored

        def typed(price, as_of):
            answer = client.post(f"{url}/valuations", json={"instrument_id": self.iid, "price": price, "as_of": str(as_of), "idempotency_key": uuid4().hex})
            self.assertEqual(answer.status_code, 201, answer.text)
            row = client.get(url).json()["snapshot"]["holdings"][0]
            return row["price"], row["price_source"]
        self.assertEqual(typed("90", DAYS[-2]), ("121.00000000", "RECORDED_CLOSE"))  # an older typed price does not hide it
        self.assertEqual(typed("91", LAST), ("91.00000000", "USER_PROVIDED_UNVERIFIED"))  # of the same day the typed one counts
        # Without a source everything is as before.
        self.assertIsNone(self.client(None).get(url).json()["recorded_prices"])

    def test_a_split_that_only_one_side_knows_keeps_the_recorded_price_out(self):
        self.fill()
        client = self.client(self.root)
        split = {"transaction_type": "SPLIT", "trade_date": str(DAYS[2]), "instrument_id": self.iid, "split_new": 2, "split_old": 1}
        body = client.get(self.portfolio(client, *self.bought(), split).removesuffix("/performance")).json()
        self.assertEqual((body["snapshot"]["total_value"], body["snapshot"]["unvalued_instruments"]), (None, [self.iid]))
        self.assertEqual(body["recorded_prices"]["problems"], [
            {"code": "SPLIT_UNKNOWN_TO_THE_SOURCE", "symbol": self.symbol, "day": str(DAYS[2]), "ratio": "2.00000000"}])

    def test_what_drives_the_ups_and_downs(self):
        self.fill(first=date(2025, 6, 2), close=lambda index: 100 + index % 2 * 10)
        client = self.client(self.root)
        body = client.get(self.portfolio(client, *self.bought())).json()
        risk = body["risk"]
        # 5 at 121 and 500 in cash: 605 of 1105. The window is the last 365 days, not the whole record.
        self.assertEqual([(row["symbol"], row["weight"], row["part"]) for row in risk["rows"]],
                         [(self.symbol, "0.54751131", "1.00000000"), (None, "0.45248869", "0.00000000")])
        self.assertEqual((risk["problem"], risk["first"], risk["last"], risk["left_out"], risk["closest"]), (None, "2025-12-04", str(LAST), 0, None))
        self.assertEqual(risk["sessions"], len(nyse_session_days_v1(date(2025, 12, 4), LAST)) - 1)
        self.assertEqual(risk["worst_return"], str(round(Decimal("-0.0909090909") * 605 / 1105, 8)))
        closes = [100 + index % 2 * 10 for index, day in enumerate(nyse_session_days_v1(date(2025, 6, 2), LAST)) if day >= date(2025, 12, 4)][:-1] + [121]
        daily = statistics.pstdev((after / before - 1) * 605 / 1105 for before, after in pairwise(closes))
        self.assertAlmostEqual(float(risk["volatility"]), daily * len(nyse_session_days_v1(date(2025, 12, 5), LAST)) ** 0.5, places=7)
        split = {"transaction_type": "SPLIT", "trade_date": str(DAYS[2]), "instrument_id": self.iid, "split_new": 2, "split_old": 1}
        both = client.get(self.portfolio(client, *self.bought(), split)).json()
        refused = both["risk"]
        self.assertEqual(both["performance"]["holdings"], [])
        self.assertEqual(body["performance"]["holdings"], [{"symbol": self.symbol, "quantity": "5.00000000", "cost": "500.00000000", "close": "121.00000000",
                                                            "value": "605.00000000", "gain": "105.00000000"}])
        self.assertEqual((refused["problem"], refused["rows"]), ({"code": "SPLIT_UNKNOWN_TO_THE_SOURCE", "symbol": self.symbol}, []))
        later = {"transaction_type": "SELL", "trade_date": "2026-12-07", "instrument_id": self.iid, "quantity": "5", "price": "1", "fee": "0"}
        unchanged = client.get(self.portfolio(client, *self.bought(), later)).json()
        self.assertEqual((unchanged["risk"], unchanged["performance"]["holdings"]), (risk, body["performance"]["holdings"]))
        sold = {**later, "trade_date": str(LAST)}
        self.assertEqual(client.get(self.portfolio(client, *self.bought(), sold)).json()["risk"]["problem"], {"code": "NOTHING_HELD", "symbol": None})

    def test_a_share_in_another_currency_has_no_price_here(self):
        self.fill(currency="cad")
        client = self.client(self.root)
        body = client.get(self.portfolio(client, *self.bought())).json()
        self.assertEqual((body["performance"]["problem"]["code"], body["risk"]["problem"]), ("NO_PRICE", {"code": "NO_PRICE", "symbol": self.symbol}))
        self.assertEqual([(row["quantity"], row["close"], row["value"], row["gain"]) for row in body["performance"]["holdings"]], [("5.00000000", None, None, None)])

    def test_a_voided_entry_does_not_count(self):
        self.fill()
        client = self.client(self.root)
        path = self.portfolio(client, *self.bought())
        entries = client.get(path.removesuffix("/performance")).json()["transactions"]
        buy = next(row["transaction_id"] for row in entries if row["transaction_type"] == "BUY")
        client.post(path.replace("/performance", f"/transactions/{buy}/void"), json={"reason": "typo", "idempotency_key": uuid4().hex})
        self.assertEqual(client.get(path).json()["performance"]["days"][-1]["value"], "1000.00000000")

    def test_reasons(self):
        client = self.client(None)
        path = self.portfolio(client, *self.bought())
        body = client.get(path).json()
        self.assertEqual((body["unavailable_reason"], body["performance"], body["risk"]), ("SHARE_PRICES_NOT_CONNECTED", None, None))
        self.assertEqual(self.client(self.root).get(path).json()["unavailable_reason"], "SHARE_PRICES_NOT_READABLE")
        self.fill()
        filled = self.client(self.root)
        self.assertEqual(filled.get(self.portfolio(filled)).json()["performance"]["problem"], {"code": "NO_ENTRIES", "symbol": None, "day": None, "ratio": None})
        split = {"transaction_type": "SPLIT", "trade_date": str(DAYS[2]), "instrument_id": self.iid, "split_new": 2, "split_old": 1}
        refused = filled.get(self.portfolio(filled, *self.bought(), split)).json()["performance"]
        self.assertEqual(refused["problem"], {"code": "SPLIT_UNKNOWN_TO_THE_SOURCE", "symbol": self.symbol, "day": str(DAYS[2]), "ratio": "2.00000000"})
        self.assertEqual((refused["days"], refused["funds"], refused["period_return"]), ([], [], None))
        self.assertEqual(filled.get(f"/personal-portfolios/{uuid4()}/performance").status_code, 404)

    def test_only_who_may_read_portfolios(self):
        path = f"/personal-portfolios/{uuid4()}/performance"
        self.assertEqual(self.client(None, OperatorRole.VIEWER).get(path).status_code, 403)


if __name__ == "__main__":
    unittest.main()
