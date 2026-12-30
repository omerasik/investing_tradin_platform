"""The settings, the list and the due dates of a person's own terminal. No request leaves the computer."""

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest import mock
from uuid import uuid4

from trade_platform.massive_eod_v1 import MassiveError, PriceStoreV1, ShareV1
from trade_platform.own_terminal_v1 import (
    DEFAULT_FUNDS_V1,
    FundV1,
    OwnListV1,
    OwnTerminalError,
    add_v1,
    company_list_v1,
    filings_due_v1,
    load_list_v1,
    load_settings_v1,
    new_settings_v1,
    prices_due_v1,
    register_funds_v1,
    save_list_v1,
    save_settings_v1,
    shares_v1,
    spare_research_v1,
    with_password_v1,
    with_sources_v1,
)
from trade_platform.persistence import PostgresDatabase

ROOT = Path(__file__).resolve().parents[1]
CHOSEN = "chosen by hand"  # pragma: allowlist secret
DELIVERED = (ROOT / "scripts" / "sec_companies.json").read_bytes()
TODAY = date(2026, 12, 14)
NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)  # a Monday; the last finished session is Friday the 11th


def overview(**change: Any) -> bytes:
    return json.dumps({"status": "OK", "results": {
        "ticker": "ACME", "market": "stocks", "primary_exchange": "XNAS", "type": "CS", "cik": "0000000042", "currency_name": "usd",
        "list_date": "1999-01-04", **change}}).encode()


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class SettingsTests(Folder):
    def test_secrets_are_random_private_and_never_shown(self) -> None:
        path, first = self.folder / "new" / "settings.json", new_settings_v1(CHOSEN)
        self.assertIsNone(load_settings_v1(path))
        save_settings_v1(path, first)
        self.assertEqual(load_settings_v1(path), first)
        self.assertEqual(len({first.database_password, first.operator_token, first.session_secret, new_settings_v1(CHOSEN).operator_token}), 4)
        self.assertEqual(first.password, CHOSEN)
        for bad in ("", "too short", " with a space at the start", "with a\nline"):
            with self.subTest(bad), self.assertRaisesRegex(OwnTerminalError, "password"):
                new_settings_v1(bad)
        self.assertNotIn(first.password, repr(first))
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_a_damaged_file_is_refused_and_not_replaced(self) -> None:
        path = self.folder / "settings.json"
        save_settings_v1(path, new_settings_v1(CHOSEN))
        whole = json.loads(path.read_text())
        for bad in ("{", "[]", "{}", json.dumps({**whole, "schema": "other"}), json.dumps({**whole, "database_password": ""}),
                    json.dumps({**whole, "more": "x"}), json.dumps({**whole, "massive_key": 5})):
            path.write_text(bad)
            with self.subTest(bad[:30]), self.assertRaises(OwnTerminalError):
                load_settings_v1(path)
            self.assertEqual(path.read_text(), bad)

    def test_the_price_key_needs_the_day_of_acceptance(self) -> None:
        empty = new_settings_v1(CHOSEN)
        self.assertEqual(with_sources_v1(empty, today=TODAY), empty)
        for accepted, code in (("", "missing"), ("yes", "missing"), ("2026-12-15", "future")):
            with self.subTest(accepted), self.assertRaisesRegex(OwnTerminalError, code):
                with_sources_v1(empty, massive_key="abc", accepted_on=accepted, today=TODAY)
        found = with_sources_v1(empty, sec_contact=" me@example.com ", massive_key=" abc ", accepted_on="2026-12-14", today=TODAY)
        self.assertEqual((found.sec_contact, found.massive_key, found.massive_terms_accepted_on), ("me@example.com", "abc", "2026-12-14"))
        self.assertEqual(with_sources_v1(found, today=TODAY), found)  # Enter keeps what is there
        for contact, key in (("nobody", ""), ("me@example.com\nX-Other: 1", ""), ("", "a b"), ("", "a\nb"), ("", "schlüssel")):
            with self.subTest(contact + key), self.assertRaises(OwnTerminalError):
                with_sources_v1(empty, sec_contact=contact, massive_key=key, accepted_on="2026-12-14", today=TODAY)


class ListTests(Folder):
    def add(self, own: OwnListV1, symbol: str = "ACME", **change: Any) -> OwnListV1:
        return add_v1(own, symbol, lambda url: overview(**change), TODAY)

    def test_a_company_and_a_fund_are_told_apart(self) -> None:
        own = self.add(self.add(OwnListV1()), "QQQ", ticker="QQQ", type="ETF", cik=None, list_date="1999-03-10")
        self.assertEqual(own.funds, (*DEFAULT_FUNDS_V1, FundV1("QQQ", "XNAS", date(1999, 3, 10))))
        path = self.folder / "list.json"
        self.assertEqual(load_list_v1(path), OwnListV1())
        save_list_v1(path, own)
        self.assertEqual(load_list_v1(path), own)
        shares = shares_v1(company_list_v1(DELIVERED, own), own)
        self.assertEqual(shares[-3:], (ShareV1("ACME", "XNAS", "0000000042"), ShareV1("SPY", "ARCX", None), ShareV1("QQQ", "XNAS", None)))
        self.assertEqual(self.add(own), own)  # twice is once

    def test_a_delivered_company_counts_once(self) -> None:
        cik = json.loads(DELIVERED)["companies"][0]["cik"]
        own = self.add(OwnListV1(), cik=cik)
        self.assertEqual(shares_v1(company_list_v1(DELIVERED, own), own), shares_v1(DELIVERED, OwnListV1()))

    def test_other_securities_are_refused(self) -> None:
        for change in ({"ticker": "OTHER"}, {"market": "otc"}, {"currency_name": "cad"}, {"type": "WARRANT"}, {"primary_exchange": "XASE"},
                       {"cik": None}, {"list_date": None}, {"type": "ETF", "primary_exchange": "OTCM"}):
            with self.subTest(change), self.assertRaises(OwnTerminalError):
                self.add(OwnListV1(), **change)
        with self.assertRaisesRegex(MassiveError, "symbol_invalid"):
            self.add(OwnListV1(), "../x")
        path = self.folder / "list.json"
        path.write_text("{}")
        with self.assertRaises(OwnTerminalError):
            load_list_v1(path)


class DueTests(Folder):
    def test_prices_are_due_once_after_each_session(self) -> None:
        store, share = PriceStoreV1(self.folder / "prices"), ShareV1("ACME", "XNAS", "0000000042")
        with self.assertRaisesRegex(MassiveError, "licence_record_missing"):
            prices_due_v1(store, [share], NOW)
        store.begin(terms_accepted_on=TODAY, today=TODAY)
        self.assertTrue(prices_due_v1(store, [share], NOW))

        def run(last: str, status: str = "OK", at: datetime = NOW, **more: Any) -> None:
            store.save_receipt({"schema": "massive-eod-receipt-v1", "first": "2026-11-23", "last": last, "started_at": at.isoformat(),
                                "finished_at": at.isoformat(), "counts": {"OK": 1}, "shares": [
                                    {"symbol": "ACME", "venue": "XNAS", "status": status, "responses": {}}], **more})

        run("2026-12-11")
        self.assertFalse(prices_due_v1(store, [share], NOW))
        self.assertTrue(prices_due_v1(store, [share, ShareV1("SPY", "ARCX", None)], NOW))
        self.assertTrue(prices_due_v1(store, [share], NOW + timedelta(days=1)))
        run("2026-12-11", "FAILED", NOW + timedelta(minutes=1))
        self.assertFalse(prices_due_v1(store, [share], NOW + timedelta(hours=6)))
        self.assertTrue(prices_due_v1(store, [share], NOW + timedelta(hours=6, minutes=1)))

    def test_filings_are_due_once_a_day_and_for_a_new_list(self) -> None:
        path = self.folder / "receipt.json"
        self.assertTrue(filings_due_v1(path, "a", NOW))

        def ran(status: str, **counts: int) -> None:
            path.write_text(json.dumps({"company_list_sha256": "a", "finished_at": NOW.isoformat(), "status": status, "company_counts": counts}))

        ran("INCOMPLETE", FAILED=2)
        self.assertTrue(filings_due_v1(path, "a", NOW))
        ran("INCOMPLETE", OK=1, FAILED=1)
        self.assertFalse(filings_due_v1(path, "a", NOW + timedelta(hours=5)))
        self.assertTrue(filings_due_v1(path, "a", NOW + timedelta(hours=6)))
        ran("OK", OK=2)
        self.assertFalse(filings_due_v1(path, "a", NOW + timedelta(hours=19)))
        self.assertTrue(filings_due_v1(path, "a", NOW + timedelta(hours=20)))
        self.assertTrue(filings_due_v1(path, "b", NOW))


class ScriptTests(Folder):
    def setUp(self) -> None:
        super().setUp()
        spec = importlib.util.spec_from_file_location("my_terminal", ROOT / "scripts" / "my_terminal.py")
        assert spec is not None and spec.loader is not None
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)

    def test_only_a_database_of_this_computer(self) -> None:
        for dsn in ("", "postgresql://u@db.example.com/x", "postgresql://u@127.0.0.1.example.com/x"):
            with self.subTest(dsn), mock.patch.dict("os.environ", {"SOME_DSN": dsn}), mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                self.script.main(["--database", "SOME_DSN"])

    def test_a_second_start_touches_nothing(self) -> None:
        with mock.patch.object(self.script, "answers", return_value=True), mock.patch("sys.stderr"), \
                mock.patch.object(self.script, "own_settings") as asked, mock.patch.object(self.script, "start_database") as started, \
                mock.patch.object(self.script, "compose") as composed, self.assertRaises(SystemExit):
            self.script.main([])
        for untouched in (asked, started, composed):
            untouched.assert_not_called()

    def test_the_restore_drill_uses_a_scratch_database_and_always_deletes_it(self) -> None:
        settings = object()
        with mock.patch.object(self.script, "BACKUPS", self.folder), mock.patch.object(self.script, "say") as said:
            with mock.patch.object(self.script, "compose") as composed, mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                self.script.restore_drill(settings)  # no copy yet
            composed.assert_not_called()
            (self.folder / "20200101T000000Z.dump").write_bytes(b"old")
            (self.folder / "20200102T000000Z.dump").write_bytes(b"new")
            done: list[tuple[str, ...]] = []

            def compose(_settings, *args, failure):
                done.append(args)
                return "20260101_0001\n" if "SELECT version_num FROM alembic_version" in args else "7\n"

            with mock.patch.object(self.script, "compose", compose):
                self.assertEqual(self.script.restore_drill(settings), 0)
            self.assertIn("20200102T000000Z.dump", done[0][1])
            self.assertIn("Schema 20260101_0001, 7 tables", said.call_args.args[0])
            for args in done:  # every database command names the scratch database, never the real one
                if set(args) & {"dropdb", "createdb"}:
                    self.assertEqual(args[-1], "restore_drill")
                if set(args) & {"pg_restore", "psql"}:
                    self.assertEqual(args[args.index("-d") + 1], "restore_drill")

            done.clear()

            def broken(_settings, *args, failure):
                done.append(args)
                if "pg_restore" in args:
                    self.script.stop(failure)
                return ""

            with mock.patch.object(self.script, "compose", broken), mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                self.script.restore_drill(settings)
            self.assertEqual([args[3] for args in done[-2:]], ["dropdb", "rm"])

    def test_the_first_start_asks_and_later_ones_do_not(self) -> None:
        path = self.folder / "settings.json"
        with mock.patch.object(self.script, "SETTINGS", path), mock.patch.object(self.script, "say"), \
                mock.patch("builtins.input", side_effect=["me@example.com", "", "me@example.com", "2020-01-02"]) as asked, \
                mock.patch.object(self.script.getpass, "getpass", side_effect=["short", "short", CHOSEN, "other", CHOSEN, CHOSEN, "abc", "abc"]):
            first = self.script.own_settings(False)  # the day was left out once, so it asks again
            self.assertEqual((first.password, first.massive_key), (CHOSEN, "abc"))
            self.assertEqual((first.sec_contact, first.massive_terms_accepted_on, asked.call_count), ("me@example.com", "2020-01-02", 4))
            self.assertEqual(self.script.own_settings(False), first)
        with mock.patch.object(self.script, "SETTINGS", path), mock.patch.object(self.script, "say"), \
                mock.patch.object(self.script.getpass, "getpass", return_value="another one"):
            self.assertEqual(self.script.own_settings(False, True), with_password_v1(first, "another one"))

    def test_the_research_is_saved_at_a_start_without_the_prices(self) -> None:
        search, tracking, backups = self.folder / "auto-search", self.folder / "forward-tracking", self.folder / "backups"
        (search / "prices").mkdir(parents=True)
        tracking.mkdir()
        registry = self.folder / "research-registry.sqlite"
        with mock.patch.multiple(self.script, SEARCH=search, TRACKING=tracking, BACKUPS=backups, KEEP_BACKUPS=1, HOME=self.folder), \
                mock.patch.dict("os.environ", {"TRADE_PLATFORM_RESEARCH_REGISTRY": str(registry)}), mock.patch.object(self.script, "say") as said:
            self.script.back_up_research()
            self.assertEqual(list(backups.iterdir()), [])  # nothing was searched yet
            (search / "prices" / "x.zip").write_bytes(b"price")
            (tracking / "BTCUSDT-1d.zip").write_bytes(b"price")
            (tracking / "report.json").write_text("{}")
            with closing(sqlite3.connect(search / "search-1.sqlite")) as db, db:
                db.execute("CREATE TABLE round (settings INTEGER)")
                db.execute("INSERT INTO round VALUES (96)")
            (backups / "20200101T000000Z-research.zip").write_bytes(b"old")
            self.script.back_up_research()
            [saved] = backups.iterdir()
            with zipfile.ZipFile(saved) as archive:
                self.assertEqual(archive.namelist(), ["auto-search/search-1.sqlite", "forward-tracking/report.json"])
                archive.extractall(self.folder / "again")
            with closing(sqlite3.connect(self.folder / "again" / "auto-search" / "search-1.sqlite")) as db:
                self.assertEqual(db.execute("SELECT settings FROM round").fetchall(), [(96,)])
            # The same start keeps the files, one by one and checked, in the vault of evidence; a search file of no known kind is named.
            from trade_platform.research_evidence_v1 import bundles_v1
            left_out = [{one["path"]: one["reason"] for one in bundle["left_out"]} for bundle in bundles_v1(self.folder / "evidence")]
            self.assertIn({"auto-search/prices/": "provider_data", "auto-search/search-1.sqlite": "unknown_kind",
                           "forward-tracking/BTCUSDT-1d.zip": "provider_data", "forward-tracking/report.json": "unknown_kind"}, left_out)
            self.assertTrue(any("Evidence kept: 0 files" in call.args[0] for call in said.call_args_list))
            (search / "search-2.sqlite").write_bytes(b"no database" * 100)
            saved = saved.rename(backups / "20200102T000000Z-research.zip")
            said.reset_mock()
            self.script.back_up_research()  # says so, saves the others, keeps the older copy and does not stop the terminal
            self.assertIn("search-2.sqlite", said.call_args.args[0])
            self.assertTrue(any("Evidence kept" in call.args[0] for call in said.call_args_list))  # the vault was not skipped
            newest, older = sorted(backups.iterdir(), reverse=True)
            self.assertEqual(older, saved)
            with zipfile.ZipFile(newest) as archive:
                self.assertEqual(archive.namelist(), ["auto-search/search-1.sqlite", "forward-tracking/report.json"])
            (search / "search-2.sqlite").write_bytes(b"")  # SQLite calls an empty file sound
            (tracking / "half.json").write_text('{"a":')
            (tracking / "gone.json").symlink_to(self.folder / "nowhere")
            self.script.back_up_research()
            for name in ("search-2.sqlite", "half.json", "gone.json"):
                self.assertIn(name, said.call_args.args[0])

    def test_a_copy_that_holds_a_lost_file_is_never_deleted(self) -> None:
        def archive(day: int, *names: str) -> Path:
            path = self.folder / f"202001{day:02d}T000000Z-research.zip"
            with zipfile.ZipFile(path, "w") as out:
                for name in names:
                    out.writestr(name, "x")
            return path

        whole = [archive(1, "a", "b"), archive(2, "a", "b"), archive(3, "a", "b")]
        self.assertEqual(spare_research_v1(whole, 1), (whole[:2], []))
        lost = [*whole, archive(4, "a"), archive(5, "a"), archive(6, "a")]
        self.assertEqual(spare_research_v1(lost, 1), (lost[3:5], ["b"]))

    def test_the_site_is_built_again_only_for_other_sources(self) -> None:
        web = self.folder / "web"
        (web / "app").mkdir(parents=True)
        (web / "app" / "page.tsx").write_text("a")
        (web / "package.json").write_text("{}")
        with mock.patch.object(self.script, "WEB", web):
            before = self.script.web_fingerprint()
            for ignored in ("dashboard.config.json", "next-env.d.ts"):
                (web / ignored).write_text("x")
            self.assertEqual(self.script.web_fingerprint(), before)
            (web / "app" / "page.tsx").write_text("b")
            self.assertNotEqual(self.script.web_fingerprint(), before)

    def test_the_database_is_reachable_from_this_computer_only(self) -> None:
        text = (ROOT / "compose.mine.yml").read_text(encoding="utf-8")
        self.assertIn('"127.0.0.1:${MY_TERMINAL_DB_PORT:-5443}:5432"', text)
        self.assertIn("${MY_TERMINAL_DB_PASSWORD:?", text)


@unittest.skipUnless(os.environ.get("POSTGRES_TEST_DSN"), "requires PostgreSQL")
class FundTests(unittest.TestCase):
    def test_a_fund_is_entered_once(self) -> None:
        database = PostgresDatabase(os.environ["POSTGRES_TEST_DSN"])
        self.addCleanup(database.close)
        fund = FundV1(f"Z{uuid4().hex[:7]}".upper(), "ARCX", date(1993, 1, 22))
        now = datetime(2020, 1, 1, tzinfo=UTC)
        self.assertEqual(register_funds_v1(database, [fund], now), [fund.symbol])
        self.assertEqual(register_funds_v1(database, [fund], now), [])
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT instrument_id, instrument_type, quote_currency, listing_date, tick_size FROM professional_instruments"
                           " WHERE canonical_symbol=%s", (fund.symbol,))
            self.assertEqual(cursor.fetchall(), [(f"US:ARCX:{fund.symbol}", "ETF", "USD", date(1993, 1, 22), Decimal("0.01"))])


if __name__ == "__main__":
    unittest.main()
