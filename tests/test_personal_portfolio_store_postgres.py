import os
import threading
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal as D
from uuid import UUID, uuid4

from trade_platform.persistence import PostgresDatabase
from trade_platform.personal_portfolio_ledger_v1 import LedgerError
from trade_platform.personal_portfolio_store_v1 import (
    PortfolioConflict,
    PortfolioNotFound,
)
from trade_platform.personal_portfolio_store_v1 import (
    PostgresPersonalPortfolioStoreV1 as Store,
)
from trade_platform.personal_portfolio_store_v1 import (
    TransactionInput as TI,
)

DSN = os.environ.get("POSTGRES_TEST_DSN")
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PersonalPortfolioStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = PostgresDatabase(DSN)
        cls.tag = uuid4().hex[:8].upper()
        cls.aapl, cls.etf, cls.eur, cls.fut = (f"PP:{cls.tag}:{n}" for n in ("AAPL", "ETF", "EUR", "FUT"))
        cls._instrument(cls.aapl, "COMMON_STOCK", "EQUITY", "USD")
        cls._instrument(cls.etf, "ETF", "EQUITY", "USD")
        cls._instrument(cls.eur, "COMMON_STOCK", "EQUITY", "EUR")
        cls._instrument(cls.fut, "FUTURE", "FUTURE", "USD")

    @classmethod
    def _instrument(cls, iid, itype, aclass, ccy):
        with cls.db.transaction() as c, c.cursor() as cur:
            cur.execute("INSERT INTO runtime_instruments VALUES (%s,%s,'TEST',%s,%s,0.01,1,NULL)",
                        (iid, iid.split(":")[-1] + cls.tag, aclass, ccy))
            cur.execute(
                "INSERT INTO professional_instruments (instrument_id,asset_class,instrument_type,exchange_name,venue,"
                "canonical_symbol,listing_date,base_currency,quote_currency,settlement_currency,contract_multiplier,"
                "contract_size,tick_size,lot_size,price_precision,quantity_precision,trading_timezone,"
                "market_session_type,representation_kind,registered_at) VALUES (%s,%s,%s,'TEST','TEST',%s,'2000-01-01',"
                "%s,%s,%s,1,1,0.01,1,2,0,'UTC','US_EQUITY','DIRECT','2000-01-01T00:00:00Z')",
                (iid, aclass, itype, iid.split(":")[-1] + cls.tag, ccy, ccy, ccy))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        self.store = Store(self.db, clock=lambda: NOW)
        self.pid = UUID(self.store.create_portfolio(name="Test", base_currency="USD", idempotency_key=uuid4().hex, actor="t")["portfolio_id"])

    def rec(self, **kw):
        kw.setdefault("trade_date", date(2026, 12, 1))
        return self.store.record_transaction(self.pid, TI(**kw), idempotency_key=uuid4().hex, actor="t")

    def fund(self, amount="10000"):
        return self.rec(transaction_type="DEPOSIT", amount=amount)

    def buy(self, q, p, fee="0", day=2, inst=None):
        return self.rec(transaction_type="BUY", instrument_id=inst or self.aapl, quantity=q, price=p, fee=fee, trade_date=date(2026, 12, day))

    def test_create_requires_explicit_currency_and_is_idempotent(self):
        with self.assertRaises(LedgerError):
            self.store.create_portfolio(name="x", base_currency="usd", idempotency_key="k1", actor="t")
        key = uuid4().hex
        a = self.store.create_portfolio(name="P", base_currency="EUR", idempotency_key=key, actor="t")
        b = self.store.create_portfolio(name="P", base_currency="EUR", idempotency_key=key, actor="t")
        self.assertEqual(a["portfolio_id"], b["portfolio_id"])
        self.assertTrue(b["replayed"])
        with self.assertRaises(PortfolioConflict):
            self.store.create_portfolio(name="P", base_currency="USD", idempotency_key=key, actor="t")

    def test_purchases_sales_reload_and_reconcile(self):
        self.fund()
        self.buy("10", "150.25", "1.50", 2)
        self.buy("5", "160.10", "1", 3)
        self.rec(transaction_type="SELL", instrument_id=self.aapl, quantity="7", price="170.333", fee="1.25", trade_date=date(2026, 12, 4))
        self.store.record_valuation(self.pid, instrument_id=self.aapl, price="180", as_of=date(2026, 12, 5), note=None, idempotency_key="v1", actor="t")
        view = Store(self.db, clock=lambda: NOW).view(self.pid)  # fresh store == page reload
        snap = view["snapshot"]
        # independent: cost = 1504 + 805.5 = 2305.5; avg = 2305.5/15; sell removes 7/15 of it
        removed = (D("2305.5") / 15 * 7)
        net = D("7") * D("170.333") - D("1.25")
        h = snap["holdings"][0]
        self.assertEqual(h["quantity"], "8.00000000")
        self.assertLessEqual(abs(D(h["cost_basis"]) - (D("2305.5") - removed)), D("1E-7"))
        self.assertLessEqual(abs(D(snap["realized_pnl"]) - (net - removed)), D("1E-7"))
        self.assertEqual(snap["cash"], format((D("10000") - D("2305.5") + net).quantize(D("1E-8")), "f"))
        self.assertEqual(h["price_source"], "USER_PROVIDED_UNVERIFIED")
        self.assertEqual(snap["valuation_status"], "COMPLETE_USER_PROVIDED_UNVERIFIED")
        self.assertEqual(view["evidence_classification"], "USER_RECORDED_NOT_BROKER_VERIFIED")
        self.assertEqual(len(view["transactions"]), 4)
        earned = view["money_weighted_return"]  # one deposit: value / deposit - 1
        self.assertEqual(D(earned["period_return"]), (D(snap["total_value"]) / 10000 - 1).quantize(D("1E-8")))
        self.assertEqual((earned["end"], earned["annual_return"]), ("2026-12-05", None))

    def test_duplicate_submission_is_idempotent_and_conflicts_detected(self):
        self.fund()
        tx = TI(transaction_type="BUY", instrument_id=self.aapl, quantity="1", price="10", trade_date=date(2026, 12, 2))
        a = self.store.record_transaction(self.pid, tx, idempotency_key="dup", actor="t")
        b = self.store.record_transaction(self.pid, tx, idempotency_key="dup", actor="t")
        self.assertEqual(a["transaction_id"], b["transaction_id"])
        self.assertTrue(b["replayed"])
        self.assertEqual(len(self.store.view(self.pid)["transactions"]), 2)
        with self.assertRaises(PortfolioConflict):
            self.store.record_transaction(self.pid, TI(transaction_type="BUY", instrument_id=self.aapl, quantity="2", price="10", trade_date=date(2026, 12, 2)), idempotency_key="dup", actor="t")

    def test_negative_holdings_and_cash_rejected_without_side_effects(self):
        self.fund("100")
        with self.assertRaisesRegex(LedgerError, "sell_exceeds_held_quantity"):
            self.rec(transaction_type="SELL", instrument_id=self.aapl, quantity="1", price="10")
        with self.assertRaisesRegex(LedgerError, "insufficient_cash_for_buy"):
            self.buy("100", "10")
        with self.assertRaisesRegex(LedgerError, "insufficient_cash_for_withdrawal"):
            self.rec(transaction_type="WITHDRAWAL", amount="101")
        self.assertEqual(len(self.store.view(self.pid)["transactions"]), 1)

    def test_backdated_entry_that_breaks_later_rows_is_rejected(self):
        self.fund("1000")
        self.buy("10", "10", day=5)
        self.rec(transaction_type="SELL", instrument_id=self.aapl, quantity="10", price="12", trade_date=date(2026, 12, 6))
        with self.assertRaisesRegex(LedgerError, "insufficient_cash_for_buy"):
            self.rec(transaction_type="WITHDRAWAL", amount="950", trade_date=date(2026, 12, 3))

    def test_instrument_eligibility_and_currency(self):
        self.fund()
        with self.assertRaisesRegex(LedgerError, "instrument_not_in_instrument_master"):
            self.buy("1", "1", inst="NOPE")
        with self.assertRaisesRegex(LedgerError, "not_supported_long_only"):
            self.buy("1", "1", inst=self.fut)
        with self.assertRaisesRegex(LedgerError, "no_fx"):
            self.buy("1", "1", inst=self.eur)
        self.buy("1", "1", inst=self.etf)

    def test_future_dates_and_float_inputs_rejected(self):
        with self.assertRaisesRegex(LedgerError, "future"):
            self.rec(transaction_type="DEPOSIT", amount="1", trade_date=date(2026, 12, 22))
        with self.assertRaisesRegex(LedgerError, "decimal_must_be_string_or_integer"):
            self.rec(transaction_type="DEPOSIT", amount=1.5)

    def test_correction_voids_and_replaces_with_audit_trail(self):
        self.fund()
        t = self.buy("10", "100", "1")["transaction_id"]
        res = self.store.correct_transaction(
            self.pid, UUID(t), reason="wrong price", idempotency_key="c1", actor="t",
            replacement=TI(transaction_type="BUY", instrument_id=self.aapl, quantity="10", price="101", trade_date=date(2026, 12, 2)))
        view = self.store.view(self.pid)
        by = {x["transaction_id"]: x for x in view["transactions"]}
        self.assertEqual(by[t]["status"], "VOIDED")
        self.assertEqual(by[t]["void_reason"], "wrong price")
        new = by[res["replacement_transaction_id"]]
        self.assertEqual(new["corrects_transaction_id"], t)
        self.assertEqual(view["snapshot"]["holdings"][0]["cost_basis"], "1010.00000000")
        again = self.store.correct_transaction(self.pid, UUID(t), reason="wrong price", idempotency_key="c1", actor="t")
        self.assertTrue(again["replayed"])
        with self.assertRaisesRegex(LedgerError, "transaction_already_voided"):
            self.store.correct_transaction(self.pid, UUID(t), reason="again", idempotency_key="c2", actor="t")

    def test_void_that_strands_a_later_sell_is_rejected_atomically(self):
        self.fund()
        b = self.buy("10", "10", day=2)["transaction_id"]
        self.rec(transaction_type="SELL", instrument_id=self.aapl, quantity="10", price="11", trade_date=date(2026, 12, 3))
        with self.assertRaisesRegex(LedgerError, "sell_exceeds_held_quantity"):
            self.store.correct_transaction(self.pid, UUID(b), reason="mistake", idempotency_key="c", actor="t")
        view = self.store.view(self.pid)
        self.assertTrue(all(x["status"] == "ACTIVE" for x in view["transactions"]))

    def test_correction_requires_reason_and_known_transaction(self):
        self.fund()
        with self.assertRaisesRegex(LedgerError, "correction_reason_required"):
            self.store.correct_transaction(self.pid, uuid4(), reason=" ", idempotency_key="c", actor="t")
        with self.assertRaises(PortfolioNotFound):
            self.store.correct_transaction(self.pid, uuid4(), reason="r", idempotency_key="c", actor="t")

    def test_valuation_is_unverified_and_unavailable_until_priced(self):
        self.fund()
        self.buy("2", "10")
        snap = self.store.view(self.pid)["snapshot"]
        self.assertEqual(snap["valuation_status"], "PARTIAL")
        self.assertIsNone(snap["total_value"])
        self.assertIsNone(snap["allocation"])
        with self.assertRaisesRegex(LedgerError, "no_fx"):
            self.store.record_valuation(UUID(self.store.create_portfolio(name="E", base_currency="USD", idempotency_key=uuid4().hex, actor="t")["portfolio_id"]),
                                        instrument_id=self.eur, price="1", as_of=date(2026, 12, 1), note=None, idempotency_key="x", actor="t")

    def test_rows_are_immutable(self):
        self.fund()
        import psycopg
        self.buy("1", "10")
        self.store.record_valuation(self.pid, instrument_id=self.aapl, price="1", as_of=date(2026, 12, 1), note=None, idempotency_key="iv", actor="t")
        self.store.correct_transaction(self.pid, UUID(self.rec(transaction_type="DEPOSIT", amount="1")["transaction_id"]), reason="r", idempotency_key="ic", actor="t")
        for sql in ("UPDATE personal_portfolio_transactions SET fee=1", "DELETE FROM personal_portfolios",
                    "UPDATE personal_portfolio_valuations SET price=1", "DELETE FROM personal_portfolio_transaction_voids"):
            with self.subTest(sql), self.assertRaises(psycopg.Error), self.db.connection.transaction(), self.db.connection.cursor() as cur:
                cur.execute(sql)

    def test_concurrent_oversell_cannot_both_succeed(self):
        self.fund()
        self.buy("10", "1")
        results: list[object] = []

        def worker(i):
            db = PostgresDatabase(DSN)
            try:
                Store(db, clock=lambda: NOW).record_transaction(
                    self.pid, TI(transaction_type="SELL", instrument_id=self.aapl, quantity="10", price="1", trade_date=date(2026, 12, 3)),
                    idempotency_key=f"race-{i}", actor="t")
                results.append("ok")
            except LedgerError as error:
                results.append(str(error))
            finally:
                db.close()
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(results.count("ok"), 1)

    def test_failed_replacement_rolls_back_the_void(self):
        self.fund("100")
        t = self.buy("1", "10")["transaction_id"]
        with self.assertRaisesRegex(LedgerError, "insufficient_cash_for_buy"):
            self.store.correct_transaction(
                self.pid, UUID(t), reason="fix", idempotency_key="rb", actor="t",
                replacement=TI(transaction_type="BUY", instrument_id=self.aapl, quantity="100", price="10", trade_date=date(2026, 12, 2)))
        view = self.store.view(self.pid)
        self.assertTrue(all(x["status"] == "ACTIVE" for x in view["transactions"]))
        self.assertEqual(len(view["transactions"]), 2)  # no void row, no replacement row

    def test_concurrent_same_key_creates_one_transaction(self):
        self.fund()
        results: list[str] = []

        def worker():
            db = PostgresDatabase(DSN)
            try:
                r = Store(db, clock=lambda: NOW).record_transaction(
                    self.pid, TI(transaction_type="BUY", instrument_id=self.aapl, quantity="1", price="10", trade_date=date(2026, 12, 3)),
                    idempotency_key="same-key", actor="t")
                results.append(r["transaction_id"])
            finally:
                db.close()
        threads = [threading.Thread(target=worker) for _ in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(len(self.store.view(self.pid)["transactions"]), 2)

    def test_note_is_part_of_idempotent_content(self):
        self.fund()
        tx = {"transaction_type": "BUY", "instrument_id": self.aapl, "quantity": "1", "price": "10", "trade_date": date(2026, 12, 3)}
        self.store.record_transaction(self.pid, TI(**tx, note="a"), idempotency_key="n", actor="t")
        with self.assertRaises(PortfolioConflict):
            self.store.record_transaction(self.pid, TI(**tx, note="b"), idempotency_key="n", actor="t")

    def test_correction_cannot_cross_portfolios(self):
        self.fund()
        t = self.buy("1", "10")["transaction_id"]
        other = UUID(self.store.create_portfolio(name="O", base_currency="USD", idempotency_key=uuid4().hex, actor="t")["portfolio_id"])
        with self.assertRaises(PortfolioNotFound):
            self.store.correct_transaction(other, UUID(t), reason="x", idempotency_key="x", actor="t")
        self.assertEqual(self.store.view(self.pid)["transactions"][0]["status"], "ACTIVE")

    def test_income_and_split_are_stored_replayed_and_shown(self):
        self.rec(transaction_type="DEPOSIT", amount="1000")
        self.rec(transaction_type="BUY", instrument_id=self.aapl, quantity="10", price="30.01", fee="1", trade_date=date(2026, 12, 2))
        self.rec(transaction_type="DIVIDEND", instrument_id=self.aapl, amount="2.55", trade_date=date(2026, 12, 3))
        self.rec(transaction_type="INTEREST", amount="0.37", trade_date=date(2026, 12, 3))
        self.rec(transaction_type="FEE", amount="4", trade_date=date(2026, 12, 3))
        self.store.record_valuation(self.pid, instrument_id=self.aapl, price="33", as_of=date(2026, 12, 3), note=None,
                                    idempotency_key="old", actor="t")
        split = TI("SPLIT", date(2026, 12, 4), instrument_id=self.aapl, split_new=3, split_old=1)
        self.store.record_transaction(self.pid, split, idempotency_key="split", actor="t")
        self.assertTrue(self.store.record_transaction(self.pid, split, idempotency_key="split", actor="t")["replayed"])
        with self.assertRaises(PortfolioConflict):
            self.store.record_transaction(self.pid, TI("SPLIT", date(2026, 12, 4), instrument_id=self.aapl, split_new=2, split_old=1),
                                          idempotency_key="split", actor="t")
        view = self.store.view(self.pid)
        snapshot = view["snapshot"]
        self.assertEqual((snapshot["cash"], snapshot["dividends_received"], snapshot["interest_received"], snapshot["account_fees"]),
                         ("697.82000000", "2.55000000", "0.37000000", "4.00000000"))
        self.assertEqual((snapshot["holdings"][0]["quantity"], snapshot["total_value"], snapshot["prices_before_split"]),
                         ("30.00000000", None, [self.aapl]))
        self.assertEqual((view["transactions"][0]["split_new"], view["transactions"][0]["split_old"]), (3, 1))
        # Voiding the buy would leave a dividend and a split of nothing: refused.
        buy = next(t for t in view["transactions"] if t["transaction_type"] == "BUY")
        with self.assertRaises(LedgerError):
            self.store.correct_transaction(self.pid, UUID(buy["transaction_id"]), reason="x", idempotency_key="v", actor="t")

    def test_the_content_hash_of_the_first_entry_types_is_unchanged(self):
        """Pinned from the version before splits: a retry of an old request must still be recognised."""
        import hashlib
        import json
        result = self.rec(transaction_type="DEPOSIT", amount="5")
        expected = hashlib.sha256(json.dumps({
            "kind": "personal_portfolio_transaction_v1", "portfolio_id": str(self.pid), "type": "DEPOSIT",
            "trade_date": "2026-12-01", "instrument_id": None, "quantity": None, "price": None, "fee": "0.00000000",
            "amount": "5.00000000", "currency": "USD", "corrects": None, "note": None}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with self.db.transaction() as c, c.cursor() as cur:
            cur.execute("SELECT content_hash FROM personal_portfolio_transactions WHERE transaction_id=%s", (result["transaction_id"],))
            self.assertEqual(cur.fetchone()[0], expected)

    def test_unknown_portfolio(self):
        with self.assertRaises(PortfolioNotFound):
            self.store.view(uuid4())

    def test_eligible_instruments_lists_only_equity_and_etf(self):
        ids = {i["instrument_id"] for i in self.store.eligible_instruments(self.tag.lower())}
        self.assertEqual(ids, {self.aapl, self.etf, self.eur})


@unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
class PersonalPortfolioMigrationTests(unittest.TestCase):
    def test_0070_is_additive_and_reversible(self):
        import subprocess
        import sys
        from pathlib import Path
        from urllib.parse import urlparse

        import psycopg
        root = Path(__file__).resolve().parents[1]
        name = f"pp_mig_{os.getpid()}_{uuid4().hex[:6]}"
        admin = psycopg.connect(DSN, autocommit=True)
        try:
            admin.execute(f'CREATE DATABASE "{name}"')
            parsed = urlparse(DSN)
            dsn = parsed._replace(path=f"/{name}").geturl()
            env = {**os.environ, "POSTGRES_TEST_DSN": dsn, "PYTHONPATH": str(root / "src")}

            def alembic(*args):
                subprocess.run([sys.executable, "-m", "alembic", "-c", str(root / "alembic.ini"), *args],  # nosec B603
                               check=True, env=env, cwd=root, capture_output=True)

            def tables():
                with psycopg.connect(dsn, autocommit=True) as c:
                    return {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE tablename LIKE 'personal_portfolio%'").fetchall()}
            alembic("upgrade", "20261021_0069")
            self.assertEqual(tables(), set())
            alembic("upgrade", "20261022_0070")
            self.assertEqual(len(tables()), 4)
            alembic("downgrade", "20261021_0069")
            self.assertEqual(tables(), set())
            alembic("upgrade", "head")
            self.assertEqual(len(tables()), 4)
            # 0072 keeps the rows it finds, and its downgrade refuses once an entry needs the wider types.
            alembic("downgrade", "20261023_0071")
            row = ("INSERT INTO personal_portfolio_transactions (transaction_id, portfolio_id, transaction_type, trade_date, amount,"
                   " currency, idempotency_key, content_hash, recorded_by, recorded_at) VALUES (gen_random_uuid(),"
                   " '00000000-0000-0000-0000-000000000001', %s, '2026-01-02', 5, 'USD', %s, repeat('a', 64), 't', '2026-01-02T00:00:00Z')")
            with psycopg.connect(dsn, autocommit=True) as c:
                c.execute("INSERT INTO personal_portfolios (portfolio_id, name, base_currency, idempotency_key, content_hash, created_by,"
                          " created_at) VALUES ('00000000-0000-0000-0000-000000000001', 'n', 'USD', 'k', repeat('a', 64), 't',"
                          " '2026-01-02T00:00:00Z')")
                c.execute(row, ("DEPOSIT", "d"))
                with self.assertRaises(psycopg.errors.CheckViolation):
                    c.execute(row, ("INTEREST", "i"))
            alembic("upgrade", "head")
            with psycopg.connect(dsn, autocommit=True) as c:
                c.execute(row, ("INTEREST", "i"))
                with self.assertRaises(psycopg.errors.CheckViolation):
                    c.execute(row, ("DIVIDEND", "x"))  # a dividend needs an instrument
            with self.assertRaises(subprocess.CalledProcessError):
                alembic("downgrade", "20261023_0071")
            with psycopg.connect(dsn, autocommit=True) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM personal_portfolio_transactions").fetchone()[0], 2)
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            admin.close()


if __name__ == "__main__":
    unittest.main()
