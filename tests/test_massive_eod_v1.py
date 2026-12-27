from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import threading
import unittest
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, build_opener

from trade_platform import massive_eod_v1 as eod
from trade_platform.corporate_actions import CorporateActionType
from trade_platform.massive_eod_v1 import (
    HOST_V1,
    MassiveAccessError,
    MassiveClientV1,
    MassiveError,
    PriceStoreV1,
    ShareV1,
    bar_day_v1,
    fetch_shares_v1,
    last_finished_session_v1,
    read_share_v1,
    stored_shares_v1,
)
from trade_platform.nyse_calendar_v1 import (
    NEW_YORK_V1,
    nyse_open_v1,
    nyse_session_days_v1,
    nyse_sessions_v1,
)
from trade_platform.session_bars_v1 import session_bars_v1

D = Decimal
SHARE = ShareV1("ACME", "XNAS", "0000000042")
FIRST, LAST = date(2026, 11, 23), date(2026, 12, 11)
DAYS = nyse_session_days_v1(FIRST, LAST)
NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
SECRET = "k-very-secret"  # pragma: allowlist secret


def stamp(day: date) -> int:
    """As documented: midnight until 2026-12-06, 21:00 of the evening before from 2026-12-07 on."""
    start = datetime(day.year, day.month, day.day, tzinfo=NEW_YORK_V1)
    if day >= date(2026, 12, 7):
        start = (start - timedelta(days=1)).replace(hour=21)
    return int(start.timestamp()) * 1000


class Provider:
    """Answers in the form of the documentation; a test changes what it needs."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.overview: dict[str, Any] = {
            "ticker": "ACME", "market": "stocks", "primary_exchange": "XNAS", "type": "CS", "cik": "0000000042",
            "composite_figi": "BBG000000001", "currency_name": "usd", "list_date": "1999-01-04", "name": "Acme"}
        self.overview_then: dict[str, Any] = {}
        self.bars: dict[str, Any] = {"ticker": "ACME", "adjusted": False, "status": "OK", "results": [
            {"o": 100.5, "h": 102, "l": 99.25, "c": 101, "v": 1000.5, "vw": 100.7, "n": 9, "t": stamp(day)} for day in DAYS]}
        self.splits: dict[str, Any] = {"status": "OK", "results": []}
        self.dividends: dict[str, Any] = {"status": "OK", "results": []}

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        parts = urlsplit(url)
        if parts.path.startswith("/v3/reference/tickers/"):
            then = parse_qs(parts.query)["date"] == [str(FIRST)]
            return json.dumps({"status": "OK", "results": {**self.overview, **(self.overview_then if then else {})}}).encode()
        if parts.path.startswith("/v2/aggs/"):
            return json.dumps(self.bars).encode()
        return json.dumps(self.splits if parts.path.endswith("splits") else self.dividends).encode()


def split(day: str, new: float, old: float, name: str = "s1") -> dict[str, Any]:
    return {"ticker": "ACME", "execution_date": day, "split_to": new, "split_from": old, "id": name, "adjustment_type": "forward_split"}


def dividend(day: str, amount: float, declared: str | None, name: str = "d1") -> dict[str, Any]:
    return {"ticker": "ACME", "ex_dividend_date": day, "cash_amount": amount, "currency": "USD", "declaration_date": declared, "id": name}


class ReadingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = Provider()

    def read(self, share: ShareV1 = SHARE) -> eod.SharePricesV1:
        return read_share_v1(share, FIRST, LAST, self.provider, NOW)

    def refused(self, code: str, share: ShareV1 = SHARE) -> None:
        with self.assertRaisesRegex(MassiveError, code):
            self.read(share)

    def test_the_addresses_are_the_documented_ones(self) -> None:
        self.read()
        asked = [(urlsplit(url).netloc, urlsplit(url).path, parse_qs(urlsplit(url).query)) for url in self.provider.asked]
        self.assertEqual({host for host, _, _ in asked}, {"api.massive.com"})
        self.assertEqual([(path, query) for _, path, query in asked], [
            ("/v3/reference/tickers/ACME", {"date": ["2026-12-11"]}), ("/v3/reference/tickers/ACME", {"date": ["2026-11-23"]}),
            ("/v2/aggs/ticker/ACME/range/1/day/2026-11-23/2026-12-11", {"adjusted": ["false"], "sort": ["asc"], "limit": ["50000"]}),
            ("/stocks/v1/splits", {"ticker": ["ACME"], "execution_date.gte": ["2026-11-23"], "execution_date.lte": ["2026-12-11"],
                                   "sort": ["execution_date.asc"], "limit": ["5000"]}),
            ("/stocks/v1/dividends", {"ticker": ["ACME"], "ex_dividend_date.gte": ["2026-11-23"], "ex_dividend_date.lte": ["2026-12-11"],
                                      "sort": ["ex_dividend_date.asc"], "limit": ["5000"]})])

    def test_every_bar_lands_on_its_own_day(self) -> None:
        found = self.read()
        self.assertEqual([item.opened for item in found.prices], [nyse_open_v1(day) for day in DAYS])
        self.assertEqual(found.missing, ())
        first = found.prices[0]
        self.assertEqual((first.open, first.high, first.low, first.close, first.volume), (D("100.5"), D(102), D("99.25"), D(101), D("1000.5")))
        self.assertEqual((found.figi, found.currency), ("BBG000000001", "USD"))

    def test_the_day_of_a_bar(self) -> None:
        for text, day in (
            ("2020-01-02T00:00-05:00", date(2020, 1, 2)),  # the example of the documentation: 1577941200000
            ("2026-07-01T00:00-04:00", date(2026, 7, 1)), ("2026-12-06T21:00-05:00", date(2026, 12, 7)),
            ("2027-06-30T21:00-04:00", date(2027, 7, 1)), ("2026-12-31T21:00-05:00", date(2027, 1, 1)),
        ):
            self.assertEqual(bar_day_v1(D(int(datetime.fromisoformat(text).timestamp()) * 1000)), day)
        self.assertEqual(bar_day_v1(D(1577941200000)), date(2020, 1, 2))
        for text in ("2026-07-01T00:00+00:00", "2026-12-07T09:00-05:00", "2026-12-07T09:30-05:00", "2026-12-07T00:01-05:00", "2026-12-07T21:00:01-05:00"):
            with self.subTest(text), self.assertRaisesRegex(MassiveError, "bar_time"):
                bar_day_v1(D(int(datetime.fromisoformat(text).timestamp()) * 1000))
        with self.assertRaisesRegex(MassiveError, "bar_time"):
            bar_day_v1(D(1577941200001))

    def test_a_missing_session_is_named_and_not_filled(self) -> None:
        del self.provider.bars["results"][4]
        found = self.read()
        self.assertEqual((found.missing, len(found.prices)), ((DAYS[4],), len(DAYS) - 1))
        self.assertNotIn(date(2026, 11, 26), DAYS)  # Thanksgiving is no missing session

    def test_unusable_bars(self) -> None:
        good = self.provider.bars
        rows = good["results"]
        for change, code in (
            ({"adjusted": True}, "bars_are_adjusted"), ({"adjusted": None}, "bars_are_adjusted"), ({"ticker": "ACMEW"}, "another_security"),
            ({"next_url": "https://api.massive.com/next"}, "bars_incomplete"), ({"status": "ERROR"}, "status_unexpected"),
            ({"results": []}, "no_prices"), ({"results": {}}, "unreadable"), ({"results": [1]}, "unreadable"),
            ({"results": [rows[1], rows[0]]}, "out_of_order"), ({"results": [rows[0], rows[0]]}, "out_of_order"),
            ({"results": [{**rows[0], "t": stamp(date(2026, 11, 26))}]}, "without_a_session:2026-11-26"),
            ({"results": [{**rows[0], "t": stamp(date(2026, 11, 20))}]}, "without_a_session"),
            ({"results": [{**rows[0], "h": 100}]}, "contradicts_itself"), ({"results": [{**rows[0], "l": 100.75}]}, "contradicts_itself"),
            ({"results": [{**rows[0], "o": 0}]}, "bars_o_invalid"), ({"results": [{**rows[0], "c": "101"}]}, "bars_c_invalid"),
            ({"results": [{**rows[0], "v": None}]}, "bars_v_invalid"), ({"results": [{**rows[0], "h": float("nan")}]}, "bars_unreadable"),
            ({"results": [{**rows[0], "otc": True}]}, "outside_an_exchange"),
        ):
            with self.subTest(code=code, change=str(change)[:60]):
                self.provider.bars = {**good, **change}
                self.refused(code)

    def test_a_delayed_answer_of_a_finished_day_is_complete(self) -> None:
        self.provider.bars["status"] = "DELAYED"
        self.assertEqual(len(self.read().prices), len(DAYS))

    def test_the_security_behind_the_symbol(self) -> None:
        good = self.provider.overview
        for change, code in (
            ({"cik": "0000000043"}, "another_company"), ({"cik": None}, "another_company"), ({"primary_exchange": "XNYS"}, "another_exchange"),
            ({"type": "ETF"}, "another_kind"), ({"ticker": "ACMEW"}, "another_security"), ({"market": "otc"}, "another_security"),
            ({"composite_figi": None}, "composite_figi_missing"), ({"list_date": "soon"}, "list_date_invalid"),
        ):
            with self.subTest(code=code, change=change):
                self.provider.overview = {**good, **change}
                self.refused(code)
        self.provider.overview = good
        self.provider.overview_then = {"composite_figi": "BBG000000009"}
        self.refused("another_security_before")

    def test_a_fund_is_checked_by_its_kind(self) -> None:
        fund = ShareV1("ACME", "XNAS", None)
        self.refused("another_kind", fund)
        self.provider.overview = {**self.provider.overview, "type": "ETF", "cik": None}
        self.assertEqual(len(self.read(fund).prices), len(DAYS))
        self.refused("another_kind")

    def test_a_share_listed_later_starts_on_its_first_day(self) -> None:
        self.provider.overview["list_date"] = "2026-12-01"
        self.provider.overview_then = {"composite_figi": "BBG000000009"}
        self.provider.bars["results"] = [row for day, row in zip(DAYS, self.provider.bars["results"], strict=True) if day >= date(2026, 12, 1)]
        found = self.read()
        self.assertEqual((found.first, found.missing, len(self.provider.asked)), (date(2026, 12, 1), (), 4))
        self.provider.overview["list_date"] = "2026-12-14"
        self.refused("no_session")
        self.provider.overview["list_date"] = None  # not every security has one
        self.provider.overview_then = {}
        self.assertEqual(self.read().first, FIRST)

    def test_splits_and_dividends(self) -> None:
        self.provider.splits["results"] = [split("2026-12-08", 3, 2)]
        self.provider.dividends["results"] = [dividend("2026-12-02", 0.255, None, "d2"), dividend("2026-11-24", 1, "2026-11-10")]
        found = self.read()
        self.assertEqual([(item.day, item.ratio) for item in found.splits], [(date(2026, 12, 8), D("1.5"))])
        self.assertEqual([(item.day, item.amount, item.declared) for item in found.dividends],
                         [(date(2026, 11, 24), D(1), date(2026, 11, 10)), (date(2026, 12, 2), D("0.255"), None)])
        first, second, third = found.actions("ID")
        self.assertEqual((first.announced_at, first.effective_at), (datetime(2026, 11, 11, tzinfo=NEW_YORK_V1), nyse_open_v1(date(2026, 11, 24))))
        self.assertEqual(second.announced_at, second.effective_at)  # nobody says when it was declared
        self.assertEqual((third.action_type, third.announced_at, third.ingested_at), (CorporateActionType.SPLIT, nyse_open_v1(date(2026, 12, 8)), NOW))
        for item in (first, second, third):
            item.validate()

    def test_a_dividend_declared_on_its_own_day_is_not_known_before(self) -> None:
        self.provider.dividends["results"] = [dividend("2026-12-02", 1, "2026-12-02")]
        known, = self.read().actions("ID")
        self.assertEqual(known.announced_at, nyse_open_v1(date(2026, 12, 2)))

    def test_unusable_events(self) -> None:
        for rows, code in (
            ([split("2026-11-26", 2, 1)], "splits_without_a_session"), ([split("2026-12-08", 2, 0)], "split_from_invalid"),
            ([split("2026-12-08", 2, 1), split("2026-12-09", 2, 1)], "splits_named_twice"), ([{**split("2026-12-08", 2, 1), "ticker": "X"}], "another_security"),
            ([split("tomorrow", 2, 1)], "execution_date_invalid"),
        ):
            with self.subTest(code):
                self.provider.splits["results"] = rows
                self.refused(code)
        self.provider.splits["results"] = []
        for row, code in ((dividend("2026-12-08", 0, None), "cash_amount_invalid"), ({**dividend("2026-12-08", 1, None), "currency": ""}, "currency_missing"),
                          ({**dividend("2026-12-08", 1, None), "currency": "CAD"}, "another_currency")):
            with self.subTest(code):
                self.provider.dividends["results"] = [row]
                self.refused(code)

    def test_the_series_of_a_holder(self) -> None:
        """One share at 100; on day 2 a dividend of 5 bought at 100, on day 4 two shares for one at half the price."""
        self.provider.splits["results"] = [split(str(DAYS[4]), 2, 1)]
        self.provider.dividends["results"] = [dividend(str(DAYS[2]), 5, None)]
        self.provider.bars["results"] = [
            {"o": at, "h": at, "l": at, "c": at, "v": 10, "t": stamp(day)} for index, day in enumerate(DAYS) for at in [100 if index < 4 else 50]]
        found = self.read()
        bars = session_bars_v1(nyse_sessions_v1(FIRST, LAST), found.prices, found.actions("ID"), currency="USD")
        self.assertEqual(bars.close, (D(100),) * 2 + (D(105),) * (len(DAYS) - 2))

    def test_symbols_and_exchanges(self) -> None:
        self.assertEqual(ShareV1("BRK.B", "XNYS", "0001067983").symbol, "BRK.B")
        for arguments in (("acme", "XNAS", None), ("", "XNAS", None), ("AC ME", "XNAS", None), ("A/../B", "XNAS", None), ("ACME.", "XNAS", None),
                          ("ÄCME", "XNAS", None), ("ACME", "XLON", None), ("ACME", "XNAS", "42")):
            with self.subTest(arguments), self.assertRaises(MassiveError):
                ShareV1(*arguments)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "prices"
        self.store = PriceStoreV1(self.root)
        self.provider = Provider()

    def begin(self) -> None:
        self.store.begin(terms_accepted_on=date(2026, 12, 13), today=NOW.date())

    def fetch(self, *shares: ShareV1, fetch: Callable[[str], bytes] | None = None, now: datetime = NOW) -> dict[str, Any]:
        return fetch_shares_v1(shares or (SHARE,), FIRST, LAST, fetch or self.provider, self.store, clock=lambda: now)

    def test_nothing_is_fetched_without_a_licence_record(self) -> None:
        with self.assertRaisesRegex(MassiveError, "licence_record_missing"):
            self.fetch()
        self.assertEqual(self.provider.asked, [])
        with self.assertRaisesRegex(MassiveError, "future"):
            self.store.begin(terms_accepted_on=date(2026, 12, 15), today=NOW.date())
        self.begin()
        licence = self.store.licence()
        self.assertEqual((licence["terms_accepted_on"], licence["terms_version"], licence["ended_on"]), ("2026-12-13", "2026-11-03", None))
        with self.assertRaisesRegex(MassiveError, "not_empty"):
            self.begin()

    def test_the_stored_answers_give_the_same_again(self) -> None:
        self.begin()
        del self.provider.bars["results"][3]
        self.provider.splits["results"] = [split("2026-12-08", 3, 1)]
        receipt = self.fetch()
        row, = receipt["shares"]
        self.assertEqual((receipt["status"], row["sessions"], row["missing_sessions"], row["splits"]), ("OK", len(DAYS) - 1, [str(DAYS[3])], 1))
        self.assertEqual(self.store.newest_receipt(), receipt)
        again, = stored_shares_v1(self.store, receipt)
        self.assertEqual(again, read_share_v1(SHARE, FIRST, LAST, self.provider, NOW))
        self.assertEqual(len(self.provider.asked), 10)  # five for the run and five just now, none for the stored answers
        row["evidence_sha256"] = "0" * 64
        with self.assertRaisesRegex(MassiveError, "read_differently:ACME"):
            stored_shares_v1(self.store, receipt)

    def test_the_identity_covers_everything_that_was_read(self) -> None:
        def identity(change: Callable[[Provider], object] = lambda _: None, now: datetime = NOW) -> str:
            provider = Provider()
            provider.splits["results"] = [split("2026-12-08", 3, 1)]
            provider.dividends["results"] = [dividend("2026-12-02", 1, "2026-12-01")]
            change(provider)
            return read_share_v1(SHARE, FIRST, LAST, provider, now).evidence_sha256()

        self.assertEqual(identity(), identity(now=NOW + timedelta(days=1)))
        changes: list[Callable[[Provider], object]] = [
            *(lambda p, name=name: p.bars["results"][0].update({name: 100}) for name in "oc"),
            lambda p: p.bars["results"][0].update(h=103), lambda p: p.bars["results"][0].update(l=99), lambda p: p.bars["results"][0].update(v=1),
            lambda p: p.bars["results"].pop(), lambda p: p.splits["results"][0].update(split_to=4), lambda p: p.splits["results"][0].update(id="x"),
            lambda p: p.dividends["results"][0].update(cash_amount=2), lambda p: p.dividends["results"][0].update(declaration_date=None),
            lambda p: p.dividends["results"][0].update(ex_dividend_date="2026-12-03"),
            lambda p: p.dividends["results"][0].update(id="y"),
            lambda p: p.overview.update(composite_figi="BBG000000002")]
        self.assertEqual(len({identity(), *(identity(change) for change in changes)}), len(changes) + 1)

    def test_one_unusable_share_does_not_stop_the_others(self) -> None:
        self.begin()
        receipt = self.fetch(ShareV1("OTHER", "XNAS", "0000000001"), SHARE)
        self.assertEqual([row["status"] for row in receipt["shares"]], ["FAILED", "OK"])
        self.assertEqual((receipt["status"], receipt["shares"][0]["reason"]), ("INCOMPLETE", "description_of_another_security"))
        self.assertEqual(len(receipt["shares"][0]["responses"]), 1)  # the answer that was refused can be looked at
        self.assertEqual([item.share for item in stored_shares_v1(self.store, receipt)], [SHARE])

    def test_a_refused_account_stops_the_run(self) -> None:
        self.begin()
        calls = []

        def refuse(url: str) -> bytes:
            calls.append(url)
            raise MassiveAccessError("massive_refused:401")

        receipt = self.fetch(SHARE, ShareV1("OTHER", "XNAS", None), fetch=refuse)
        self.assertEqual(([row["status"] for row in receipt["shares"]], len(calls)), (["FAILED", "NOT_ATTEMPTED"], 1))

    def test_an_interrupted_run_goes_on_and_keeps_the_earlier_prices(self) -> None:
        self.begin()
        whole = self.fetch()
        self.assertFalse(whole["cut_short"])
        asked: list[str] = []

        def lost(url: str) -> bytes:
            asked.append(url)
            if len(asked) > 1:
                raise MassiveAccessError("massive_not_reachable")
            return self.provider(url)

        cut = self.fetch(ShareV1("OTHER", "XNAS", None), SHARE, fetch=lost, now=NOW + timedelta(hours=1))
        self.assertEqual((cut["cut_short"], cut["counts"]), (True, {"FAILED": 2}))
        # A run that brought some of the shares does not hide the whole one before it.
        self.store.save_receipt({**cut, "started_at": (NOW + timedelta(hours=2)).isoformat(), "counts": {"OK": 1, "FAILED": 1}})
        self.assertEqual(self.store.newest_receipt(with_prices=True), whole)

        def killed(url: str) -> bytes:
            if "OTHER" in url:
                raise KeyboardInterrupt
            return self.provider(url)

        self.provider.asked.clear()
        with self.assertRaises(KeyboardInterrupt):
            self.fetch(SHARE, ShareV1("OTHER", "XNAS", None), fetch=killed, now=NOW + timedelta(hours=3))
        self.assertEqual(len(self.provider.asked), 5)
        self.provider.asked.clear()
        self.assertEqual(self.fetch(now=NOW + timedelta(hours=4))["shares"][0]["evidence_sha256"], whole["shares"][0]["evidence_sha256"])
        self.assertEqual(self.provider.asked, [])  # everything was there already
        self.fetch(now=NOW + timedelta(hours=5))
        self.assertEqual(len(self.provider.asked), 5)  # a finished run is not continued

    def test_one_more_share_does_not_ask_for_the_others_again(self) -> None:
        self.begin()
        first = self.fetch()
        self.provider.asked.clear()
        again = fetch_shares_v1((SHARE,), FIRST, LAST, self.provider, self.store, clock=lambda: NOW + timedelta(hours=1), reuse=True)
        self.assertEqual((again["shares"], self.provider.asked), (first["shares"], []))
        del self.provider.bars["results"][0]
        fetch_shares_v1((SHARE,), FIRST + timedelta(days=1), LAST, self.provider, self.store, clock=lambda: NOW + timedelta(hours=2), reuse=True)
        self.assertEqual(len(self.provider.asked), 5)  # another period is asked for
        self.store.stored_files()[0].unlink()
        self.provider.asked.clear()
        fetch_shares_v1((SHARE,), FIRST + timedelta(days=1), LAST, self.provider, self.store, clock=lambda: NOW + timedelta(hours=3), reuse=True)
        self.assertLessEqual(len(self.provider.asked), 1)  # a lost answer is asked for again

    def test_the_period_and_the_list(self) -> None:
        self.begin()
        for shares, last in (((), LAST), ((SHARE, SHARE), LAST), ((SHARE,), date(2026, 12, 14)), ((SHARE,), FIRST - timedelta(days=1))):
            with self.assertRaises(MassiveError):
                fetch_shares_v1(shares, FIRST, last, self.provider, self.store, clock=lambda: NOW)
        self.assertEqual(self.provider.asked, [])
        for now, day in (("2026-12-15T04:59+00:00", 11), ("2026-12-15T05:00+00:00", 14), ("2026-12-13T12:00+00:00", 11)):  # midnight in New York
            self.assertEqual(last_finished_session_v1(datetime.fromisoformat(now)), date(2026, 12, day))

    def test_an_altered_answer_is_refused(self) -> None:
        self.begin()
        receipt = self.fetch()
        path = self.store.stored_files()[0]
        path.write_bytes(self.store.stored_files()[1].read_bytes())
        with self.assertRaisesRegex(MassiveError, "altered"):
            stored_shares_v1(self.store, receipt)

    def test_the_purge_leaves_no_price_behind(self) -> None:
        self.begin()
        receipt = self.fetch()
        files = self.store.stored_files()
        self.assertEqual(len(files), 3)  # equal answers are kept once
        (files[0].parent / f"{files[0].name}.ab.partial").write_bytes(b"half an answer")
        with self.assertRaisesRegex(MassiveError, "future"):
            self.store.purge(ended_on=date(2026, 12, 15), now=NOW)
        done = self.store.purge(ended_on=date(2026, 12, 14), now=NOW)
        self.assertEqual((done["left"], self.store.stored_files()), (0, []))
        self.assertEqual(set(done["deleted"]), {path.name.split(".")[0] for path in files})
        kept = "".join(path.read_text() for path in self.root.rglob("*") if path.is_file())
        self.assertIn(receipt["shares"][0]["evidence_sha256"], kept)
        for price in ("100.5", "99.25", "1000.5"):
            self.assertNotIn(price, kept)
        for refused in (self.fetch, lambda: stored_shares_v1(self.store, receipt)):
            with self.assertRaisesRegex(MassiveError, "licence_has_ended"):
                refused()

    def test_an_interrupted_purge_can_be_finished(self) -> None:
        self.begin()
        self.fetch()
        with mock.patch.object(Path, "unlink", side_effect=OSError("disk")), self.assertRaises(OSError):
            self.store.purge(ended_on=NOW.date(), now=NOW)
        with self.assertRaisesRegex(MassiveError, "licence_has_ended"):
            self.fetch()
        self.assertEqual(self.store.purge(ended_on=NOW.date(), now=NOW)["left"], 0)

    def test_the_purge_never_touches_foreign_files(self) -> None:
        with self.assertRaisesRegex(MassiveError, "licence_record_missing"):
            self.store.purge(ended_on=NOW.date(), now=NOW)
        self.begin()
        self.fetch()
        stored = self.store.stored_files()
        foreign = self.root / "responses" / "no" / "notes.txt"  # where an answer would lie
        foreign.parent.mkdir()
        foreign.write_text("mine")
        with self.assertRaisesRegex(MassiveError, "unknown_file:notes.txt"):
            self.store.purge(ended_on=NOW.date(), now=NOW)
        self.assertTrue(foreign.exists() and all(path.exists() for path in stored))
        foreign.unlink()
        outside = self.root.parent / "outside"
        outside.mkdir()
        (self.root / "responses" / "link").symlink_to(outside)
        with self.assertRaisesRegex(MassiveError, "holds_a_link"):
            self.store.purge(ended_on=NOW.date(), now=NOW)


class ClientTests(unittest.TestCase):
    URL = f"{HOST_V1}/v2/x"

    def client(self, *answers: bytes | Exception) -> tuple[MassiveClientV1, list[Request], list[float]]:
        requests: list[Request] = []
        waits: list[float] = []
        clock = [0.0]
        left = list(answers)

        def send(request: Request, timeout: float) -> io.BytesIO:
            requests.append(request)
            answer = left.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(answer)

        def sleep(seconds: float) -> None:
            waits.append(seconds)
            clock[0] += seconds

        return MassiveClientV1(SECRET, send=send, sleep=sleep, clock=lambda: clock[0]), requests, waits

    @staticmethod
    def error(code: int) -> HTTPError:
        return HTTPError(ClientTests.URL, code, SECRET, {}, None)  # type: ignore[arg-type]

    def test_the_key_is_only_in_the_header(self) -> None:
        client, requests, _ = self.client(b"{}")
        self.assertEqual(client.fetch(self.URL), b"{}")
        self.assertEqual(requests[0].get_header("Authorization"), f"Bearer {SECRET}")
        self.assertNotIn(SECRET, requests[0].full_url)
        for url in ("https://api.massive.com.example.org/x", "http://api.massive.com/x", "https://example.org/"):
            with self.assertRaisesRegex(MassiveError, "outside"):
                client.fetch(url)
        self.assertEqual(len(requests), 1)
        for key in ("", "  ", "a\nb"):
            with self.assertRaisesRegex(MassiveAccessError, "key_missing"):
                MassiveClientV1(key)

    def test_five_requests_a_minute(self) -> None:
        client, _, waits = self.client(*[b"{}"] * 6)
        for _ in range(6):
            client.fetch(self.URL)
        self.assertEqual((len(waits), sum(waits) >= 60), (5, True))

    def test_refusals_and_retries(self) -> None:
        client, requests, waits = self.client(self.error(503), self.error(429), b"{}")
        self.assertEqual((client.fetch(self.URL), len(requests), waits), (b"{}", 3, [60, 60]))
        for answers, kind, code, asked in (
            ([self.error(401)], MassiveAccessError, "refused:401", 1), ([self.error(403)], MassiveAccessError, "refused:403", 1),
            ([self.error(429)] * 4, MassiveAccessError, "refused:429", 4), ([self.error(404)], MassiveError, "failed:404", 1),
            ([self.error(500)] * 4, MassiveError, "failed:500", 4), ([URLError("x")], MassiveAccessError, "not_reachable", 1),
        ):
            with self.subTest(code):
                client, requests, _ = self.client(*answers)
                with self.assertRaisesRegex(kind, code) as caught:
                    client.fetch(self.URL)
                self.assertEqual((type(caught.exception), len(requests)), (kind, asked))
                self.assertNotIn(SECRET, str(caught.exception))
        with mock.patch.object(eod, "_MAX_BYTES", 3):
            client, _, _ = self.client(b"1234")
            with self.assertRaisesRegex(MassiveError, "too_large"):
                client.fetch(self.URL)

    def test_a_redirect_never_receives_the_key(self) -> None:
        seen: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *_: Any) -> None: ...

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = build_opener(eod._NoRedirect())
        with self.assertRaises(HTTPError) as caught:
            opener.open(Request(f"http://127.0.0.1:{server.server_port}/first", headers={"Authorization": "Bearer x"}), timeout=5)
        caught.exception.close()
        self.assertEqual((caught.exception.code, seen), (302, ["/first"]))
        self.assertIn("_NoRedirect", {type(item).__name__ for item in MassiveClientV1(SECRET)._send.__self__.handlers})  # type: ignore[attr-defined]


class EarlierSplitTests(unittest.TestCase):
    """A number of shares in an older report needs the splits from before the first price."""

    def test_they_are_asked_for_kept_apart_and_read_again(self) -> None:
        provider, since = Provider(), FIRST - timedelta(days=30)
        early = next(day for day in (since + timedelta(days=n) for n in range(30)) if eod.nyse_session_days_v1(day, day))
        provider.splits["results"] = [split(str(early), 10, 1), split(str(DAYS[1]), 2, 1, "s2")]
        plain = Provider()
        old = read_share_v1(SHARE, FIRST, LAST, plain, NOW)
        found = read_share_v1(SHARE, FIRST, LAST, provider, NOW, since)
        self.assertEqual(([item.day for item in found.earlier_splits], [item.day for item in found.splits]), ([early], [DAYS[1]]))
        self.assertEqual([item.ratio for item in found.actions("A")], [10, 2])
        self.assertNotEqual(old.evidence_sha256(), read_share_v1(SHARE, FIRST, LAST, plain, NOW, since).evidence_sha256())
        [asked] = [url for url in provider.asked if "splits" in url]
        self.assertIn(f"execution_date.gte={since}", asked)
        with self.assertRaisesRegex(MassiveError, "splits_must_start_before_the_prices"):
            read_share_v1(SHARE, FIRST, LAST, provider, NOW, LAST)
        with tempfile.TemporaryDirectory() as folder:
            store = eod.PriceStoreV1(Path(folder) / "store")
            store.begin(terms_accepted_on=NOW.date(), today=NOW.date(), invented=True)
            receipt = eod.fetch_shares_v1([SHARE], FIRST, LAST, provider, store, clock=lambda: NOW, splits_from=since)
            self.assertEqual((receipt["status"], receipt["splits_from"]), ("OK", str(since)))
            self.assertEqual(eod.stored_shares_v1(store, receipt)[0].earlier_splits, found.earlier_splits)


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("share_prices", Path(__file__).parents[1] / "scripts" / "share_prices.py")
        assert spec is not None and spec.loader is not None
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_step(self, step: str, *more: str) -> tuple[int, dict[str, Any]]:
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            code = self.script.main([step, "--store", str(self.folder / "store"), *more])
        return code, json.loads(shown.getvalue())

    def test_the_whole_way(self) -> None:
        companies = self.folder / "companies.json"
        companies.write_text(json.dumps({"schema": "sec-company-list-v1", "min_filing_date": "2020-01-01", "companies": [
            {"symbol": "ACME", "venue": "XNAS", "cik": "0000000042", "listing_date": "1999-01-04"}]}))
        fetch = ("--companies", str(companies), "--first", str(FIRST))
        self.assertEqual(self.run_step("fetch", *fetch), (2, {"status": "REFUSED", "error": "licence_record_missing"}))
        self.assertEqual(self.run_step("begin")[1]["error"], "terms_accepted_on_missing")
        self.assertEqual(self.run_step("begin", "--terms-accepted-on", "2020-01-02")[0], 0)
        with mock.patch.dict("os.environ", {}, clear=False) as environment:
            environment.pop("MASSIVE_API_KEY", None)
            self.assertEqual(self.run_step("fetch", *fetch)[1]["error"], "massive_key_missing")
        provider = Provider()
        with mock.patch.object(self.script, "last_finished_session_v1", return_value=LAST), \
                mock.patch.object(eod, "last_finished_session_v1", return_value=LAST), \
                mock.patch.object(self.script, "MassiveClientV1", return_value=mock.Mock(fetch=provider)):
            code, receipt = self.run_step("fetch", *fetch, "--fund", "SPY:ARCX")
        self.assertEqual((code, receipt["counts"]), (1, {"OK": 1, "FAILED": 1}))  # the fixture knows no SPY
        early = DAYS[-2]
        with mock.patch.object(eod, "last_finished_session_v1", return_value=LAST), \
                mock.patch.object(self.script, "fetch_shares_v1", return_value={"status": "OK"}) as fetched, \
                mock.patch.object(self.script, "MassiveClientV1"):
            self.assertEqual(self.run_step("fetch", *fetch, "--last", str(early), "--splits-from", "2020-01-02")[0], 0)
        self.assertEqual((fetched.call_args.args[1:3], fetched.call_args.kwargs), ((FIRST, early), {"splits_from": date(2020, 1, 2)}))
        self.assertEqual(self.run_step("check"), (1, {"status": "INCOMPLETE", "read_again": ["ACME"]}))
        self.assertEqual(self.run_step("purge"), (0, {"status": "PLAN", "files_to_delete": 3}))
        self.assertEqual(self.run_step("purge", "--confirm")[1]["error"], "ended_on_missing")
        code, done = self.run_step("purge", "--confirm", "--ended-on", "2020-02-01")
        self.assertEqual((code, len(done["deleted"]), done["left"]), (0, 3, 0))


if __name__ == "__main__":
    unittest.main()
