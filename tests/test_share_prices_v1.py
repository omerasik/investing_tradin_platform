"""The recorded prices as the terminal reads them, from a store filled with invented answers."""
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from trade_platform import share_prices_v1
from trade_platform.massive_eod_v1 import (
    MassiveAccessError,
    PriceStoreV1,
    ShareV1,
    fetch_shares_v1,
)
from trade_platform.nyse_calendar_v1 import NEW_YORK_V1, nyse_session_days_v1
from trade_platform.share_prices_v1 import SharePriceShelfV1, SharePricesUnavailable

FIRST, LAST = date(2026, 11, 23), date(2026, 12, 4)
DAYS = nyse_session_days_v1(FIRST, LAST)
NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
ACME, FUND = ShareV1("ACME", "XNAS", "0000000042"), ShareV1("FUND", "ARCX", None)
SPLIT_DAY, PAID_DAY = date(2026, 12, 1), date(2026, 12, 2)


def answers(closes, *, missing=(), events=True):
    """A stand-in for the provider. ``closes`` holds the closes of each symbol; every open is one below its close."""
    def get(url):
        parts = urlsplit(url)
        symbol = next(name for name in closes if name in url)
        if parts.path.startswith("/v3/"):
            kind, cik, venue = ("CS", "0000000042", "XNAS") if symbol == "ACME" else ("ETF", None, "ARCX")
            body = {"ticker": symbol, "market": "stocks", "primary_exchange": venue, "type": kind, "cik": cik,
                    "composite_figi": f"BBG{symbol}", "currency_name": "usd", "list_date": "1999-01-04", "name": symbol}
            return json.dumps({"status": "OK", "results": body}).encode()
        if parts.path.startswith("/v2/"):
            rows = [{"o": c - 1, "h": c, "l": c - 1, "c": c, "v": 10, "t": int(datetime(d.year, d.month, d.day, tzinfo=NEW_YORK_V1).timestamp()) * 1000}
                    for d, c in zip(DAYS, closes[symbol], strict=True) if (symbol, d) not in missing]
            return json.dumps({"ticker": symbol, "adjusted": False, "status": "OK", "results": rows}).encode()
        rows = []
        if events and symbol == "ACME" and parts.path.endswith("splits"):
            rows = [{"ticker": "ACME", "execution_date": str(SPLIT_DAY), "split_to": 2, "split_from": 1, "id": "s"}]
        if events and parts.path.endswith("dividends"):
            rows = [{"ticker": symbol, "ex_dividend_date": str(PAID_DAY), "cash_amount": cash, "currency": "USD", "declaration_date": "2026-11-02", "id": f"d{cash}"}
                    for cash in (1, 2)]
        return json.dumps({"status": "OK", "results": rows}).encode()
    return get


CLOSES = {"ACME": [100] * 5 + [50] * (len(DAYS) - 5), "FUND": [200] * 6 + [198] * (len(DAYS) - 6)}


class ShelfTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "prices"
        self.store = PriceStoreV1(self.root)

    def fill(self, get=None, *, now=NOW, begin=True, invented=False):
        if begin:
            self.store.begin(terms_accepted_on=date(2026, 12, 13), today=NOW.date(), invented=invented)
        return fetch_shares_v1((ACME, FUND), FIRST, LAST, get or answers(CLOSES), self.store, clock=lambda: now)

    def unavailable(self, shelf, code):
        with self.assertRaises(SharePricesUnavailable) as caught:
            shelf.read()
        self.assertEqual(caught.exception.code, code)

    def test_what_the_terminal_gets(self):
        self.fill()
        found = SharePriceShelfV1(self.root).read()
        self.assertEqual((found.provider, found.invented, found.fetched_at, found.first, found.last), ("MASSIVE", False, NOW, FIRST, LAST))
        self.assertEqual(found.sessions, DAYS)
        acme = found.instrument("ACME", "XNAS")
        self.assertEqual((acme.currency, acme.closes), ("USD", {day: D(close) for day, close in zip(DAYS, CLOSES["ACME"], strict=True)}))
        self.assertEqual((acme.splits, acme.dividends), ({SPLIT_DAY: D(2)}, {PAID_DAY: D(3)}))
        self.assertIsNone(found.instrument("ACME", "XNYS"))
        self.assertIsNone(found.instrument("OTHER", "XNAS"))

    def test_two_splits_on_one_day(self):
        plain = answers(CLOSES)

        def twice(url):
            body = json.loads(plain(url))
            if "splits" in url and body["results"]:
                body["results"].append({**body["results"][0], "split_to": 3, "id": "t"})
            return json.dumps(body).encode()
        self.fill(twice)
        self.assertEqual(SharePriceShelfV1(self.root).read().instrument("ACME", "XNAS").splits, {SPLIT_DAY: D(6)})

    def test_an_invented_store_says_so(self):
        self.fill(invented=True)
        self.assertTrue(SharePriceShelfV1(self.root).read().invented)
        path = self.root / "LICENCE.json"
        record = json.loads(path.read_text())
        del record["invented"]
        path.write_text(json.dumps(record))
        self.assertTrue(SharePriceShelfV1(self.root).read().invented)

    def test_a_fund_with_its_dividends(self):
        self.fill()
        found = SharePriceShelfV1(self.root).read()
        # 3 paid on a day that closed 2 lower: 200 becomes 198 + 3 paid back into the fund.
        whole = found.fund_returns(FIRST, LAST, whole_first_day=False)
        self.assertEqual(list(whole), ["FUND"])
        self.assertGreater(whole["FUND"], D("0.0045"))
        self.assertLess(whole["FUND"], D("0.0055"))
        opened = found.fund_returns(FIRST, LAST, whole_first_day=True)["FUND"]
        self.assertAlmostEqual((1 + opened) / (1 + whole["FUND"]), D(200) / D(199), places=20)
        self.assertEqual(found.fund_returns(FIRST, DAYS[1], whole_first_day=False), {"FUND": D(0)})

    def test_a_fund_without_a_price_on_a_needed_day(self):
        self.fill(answers(CLOSES, missing={("FUND", LAST)}))
        found = SharePriceShelfV1(self.root).read()
        self.assertEqual(found.fund_returns(FIRST, LAST, whole_first_day=True), {"FUND": None})

        again = answers(CLOSES, missing={("FUND", DAYS[3])})
        fetch_shares_v1((ACME, FUND), FIRST, LAST, again, self.store, clock=lambda: NOW + timedelta(days=1))
        found = SharePriceShelfV1(self.root).read()
        self.assertEqual(found.fund_returns(FIRST, DAYS[3], whole_first_day=True), {"FUND": None})
        self.assertEqual(found.fund_returns(DAYS[3], LAST, whole_first_day=True), {"FUND": None})
        self.assertIsNotNone(found.fund_returns(FIRST, LAST, whole_first_day=True)["FUND"])

    def test_what_one_unit_became(self):
        self.fill()
        found = SharePriceShelfV1(self.root).read()
        # The price halves with the 2 for 1 split; 3 paid on a share that opened at 49.
        grown = found.growth("ACME", "XNAS", FIRST)
        self.assertEqual(tuple(grown), DAYS)
        self.assertEqual(grown[SPLIT_DAY] / grown[FIRST], D(1))
        self.assertAlmostEqual(grown[PAID_DAY] / grown[SPLIT_DAY], 1 + D(3) / 49, places=20)
        later = found.growth("ACME", "XNAS", PAID_DAY)  # what was paid that morning is in its first price already
        self.assertEqual((min(later), later[LAST] / later[PAID_DAY]), (PAID_DAY, D(1)))
        self.assertEqual(found.growth("ACME", "XNAS", FIRST - timedelta(days=300)), grown)
        self.assertEqual((found.growth("ACME", "XNYS", FIRST), found.growth("ACME", "XNAS", LAST + timedelta(days=1))), ({}, {}))

    def test_a_split_nobody_recorded_gives_no_growth(self):
        self.fill(answers(CLOSES, events=False))
        self.assertEqual(SharePriceShelfV1(self.root).read().growth("ACME", "XNAS", FIRST), {})

    def test_nothing_connected_and_nothing_there(self):
        self.unavailable(SharePriceShelfV1(None), "SHARE_PRICES_NOT_CONNECTED")
        self.unavailable(SharePriceShelfV1(self.root), "SHARE_PRICES_NOT_READABLE")

    def test_the_prices_are_read_once_and_a_newer_run_replaces_them(self):
        self.fill()
        shelf = SharePriceShelfV1(self.root)
        with mock.patch.object(share_prices_v1, "stored_shares_v1", wraps=share_prices_v1.stored_shares_v1) as reading:
            self.assertIs(shelf.read(), shelf.read())
            self.assertEqual(reading.call_count, 1)
            self.fill(answers({**CLOSES, "FUND": [300] * len(DAYS)}), now=NOW + timedelta(days=1), begin=False)
            self.assertEqual(shelf.read().instrument("FUND", "ARCX").closes[LAST], D(300))
            self.assertEqual(reading.call_count, 2)

    def test_a_run_without_any_share_does_not_hide_the_one_before(self):
        self.fill()

        def refused(url):
            raise MassiveAccessError("key_refused")
        self.fill(refused, now=NOW + timedelta(days=1), begin=False)
        self.assertEqual(SharePriceShelfV1(self.root).read().fetched_at, NOW)

    def test_an_ended_licence_gives_nothing(self):
        self.fill()
        shelf = SharePriceShelfV1(self.root)
        shelf.read()
        self.store.purge(ended_on=NOW.date(), now=NOW)
        self.unavailable(shelf, "SHARE_PRICES_NOT_READABLE")

    def test_an_altered_answer(self):
        self.fill()
        for path in self.store.stored_files():
            path.write_bytes(b"x")
        self.unavailable(SharePriceShelfV1(self.root), "SHARE_PRICES_NOT_READABLE")


if __name__ == "__main__":
    unittest.main()
