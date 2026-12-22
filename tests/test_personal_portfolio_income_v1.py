"""Dividends, interest, account fees and splits against a ledger worked out by hand."""
import random
import unittest
from datetime import date
from decimal import Decimal as D

from trade_platform.personal_portfolio_ledger_v1 import (
    LedgerError,
    ManualValuationV1,
    build_snapshot_v1,
    replay_ledger_v1,
)
from trade_platform.personal_portfolio_ledger_v1 import LedgerTransactionV1 as Tx
from trade_platform.personal_portfolio_ledger_v1 import TransactionType as T


def tx(i, kind, day, inst=None, qty=None, price=None, fee="0", amount=None, split=(None, None)):
    return Tx(f"t{i}", i, kind, date(2026, 1, day), "USD", inst, None if qty is None else D(qty),
              None if price is None else D(price), D(fee), None if amount is None else D(amount), *split)


# Cash:     1000 - 10*30.01 - 1 = 698.90; + 2.55 = 701.45; + 0.37 = 701.82; - 4 = 697.82
#           split 3 for 1: 10 -> 30 shares, cost 301.10 unchanged
#           sell 6 at 12 less 0.50 = 71.50 -> 769.32; cost removed 301.10 * 6/30 = 60.22; realised 11.28
LEDGER = [
    tx(1, T.DEPOSIT, 2, amount="1000"),
    tx(2, T.BUY, 3, "a", "10", "30.01", "1"),
    tx(3, T.DIVIDEND, 4, "a", amount="2.55"),
    tx(4, T.INTEREST, 5, amount="0.37"),
    tx(5, T.FEE, 6, amount="4"),
    tx(6, T.SPLIT, 7, "a", split=(3, 1)),
    tx(7, T.SELL, 8, "a", "6", "12", "0.50"),
]


class IncomeLedgerTests(unittest.TestCase):
    def test_the_hand_computed_ledger_reconciles_to_the_last_decimal(self):
        state = replay_ledger_v1("USD", LEDGER)
        self.assertEqual([str(cash) for _, cash in state.cash_after], [
            "1000.00000000", "698.90000000", "701.45000000", "701.82000000", "697.82000000", "697.82000000", "769.32000000"])
        self.assertEqual((state.dividends_received, state.interest_received, state.account_fees), (D("2.55"), D("0.37"), D("4")))
        self.assertEqual((state.total_fees, state.realized_pnl, state.net_contributions), (D("5.5"), D("11.28"), D("1000")))
        self.assertEqual((state.positions[0].quantity, state.positions[0].cost_basis), (D("24"), D("240.88")))
        snapshot = build_snapshot_v1(state, [ManualValuationV1("a", D("11"), "USD", date(2026, 1, 9))])
        self.assertEqual(snapshot.total_value, D("1033.32"))  # 769.32 + 24 * 11
        self.assertEqual(snapshot.unrealized_pnl, D("23.12"))
        self.assertEqual(snapshot.total_pnl, D("33.32"))  # 11.28 + 23.12 + 2.55 + 0.37 - 4
        self.assertEqual(snapshot.total_value, snapshot.net_contributions + snapshot.total_pnl)

    def test_value_always_equals_contributions_plus_profit(self):
        rng = random.Random(7)
        cents = lambda low, high: str(D(rng.randint(low, high)) / 100)
        checked = 0
        for _ in range(60):
            entries = [tx(1, T.DEPOSIT, 1, amount="100000"), tx(2, T.BUY, 2, "a", "50", cents(100, 9000), cents(0, 300))]
            for i in range(3, 25):
                kind = rng.choice([T.BUY, T.SELL, T.DIVIDEND, T.INTEREST, T.FEE, T.SPLIT])
                day = 2 + i
                if kind in (T.BUY, T.SELL):
                    entries.append(tx(i, kind, day, "a", "0.37", cents(100, 9000), "0.13"))
                elif kind is T.SPLIT:
                    entries.append(tx(i, kind, day, "a", split=rng.choice([(2, 1), (3, 2), (1, 3), (21, 20)])))
                else:
                    entries.append(tx(i, kind, day, "a" if kind is T.DIVIDEND else None, amount=cents(1, 5000)))
            try:
                state = replay_ledger_v1("USD", entries)
            except LedgerError as error:
                self.assertIn("sell_exceeds_held_quantity", str(error))
                continue
            snapshot = build_snapshot_v1(state, [ManualValuationV1("a", D("41.07"), "USD", date(2026, 1, 31))])
            self.assertEqual(snapshot.total_value, snapshot.net_contributions + snapshot.total_pnl)
            checked += 1
        self.assertGreater(checked, 40)

    def test_a_split_comes_before_the_trades_of_its_day(self):
        entries = [*LEDGER[:2], tx(3, T.SELL, 7, "a", "20", "11"), tx(4, T.SPLIT, 7, "a", split=(3, 1))]
        self.assertEqual(replay_ledger_v1("USD", entries).positions[0].quantity, D("10"))

    def test_a_price_from_before_the_split_values_nothing(self):
        state = replay_ledger_v1("USD", LEDGER)
        old = build_snapshot_v1(state, [ManualValuationV1("a", D("33"), "USD", date(2026, 1, 6))])
        self.assertEqual((old.total_value, old.unvalued_instruments, old.prices_before_split), (None, ("a",), ("a",)))
        same_day = build_snapshot_v1(state, [ManualValuationV1("a", D("11"), "USD", date(2026, 1, 7))])
        self.assertEqual((same_day.unvalued_instruments, same_day.prices_before_split), ((), ()))

    def test_a_dividend_may_be_paid_after_the_position_was_sold(self):
        entries = [*LEDGER[:2], tx(3, T.SELL, 4, "a", "10", "31"), tx(4, T.DIVIDEND, 9, "a", amount="1")]
        self.assertEqual(replay_ledger_v1("USD", entries).dividends_received, D("1"))

    def test_rejections(self):
        base = LEDGER[:2]
        cases = {
            "dividend_of_an_instrument_never_held": tx(9, T.DIVIDEND, 9, "b", amount="1"),
            "dividend_takes_only": tx(9, T.DIVIDEND, 9, "a", amount="1", fee="0.1"),
            "instrument_required": tx(9, T.DIVIDEND, 9, amount="1"),
            "insufficient_cash_for_fee": tx(9, T.FEE, 9, amount="698.90000001"),
            "amount_must_be_positive": tx(9, T.INTEREST, 9, amount="0"),
            "cash_transaction_must_not_carry": tx(9, T.INTEREST, 9, "a", amount="1"),
            "split_without_a_holding": tx(9, T.SPLIT, 9, "b", split=(2, 1)),
            "split_ratio_changes_nothing": tx(9, T.SPLIT, 9, "a", split=(2, 2)),
            "split_ratio_must_be": tx(9, T.SPLIT, 9, "a", split=(2, 0)),
            "split_takes_only": tx(9, T.SPLIT, 9, "a", split=(2, 1), amount="5"),
            "split_ratio_only_on_a_split": tx(9, T.BUY, 9, "a", "1", "1", split=(2, 1)),
        }
        for reason, entry in cases.items():
            with self.subTest(reason), self.assertRaisesRegex(LedgerError, reason):
                replay_ledger_v1("USD", [*base, entry])


if __name__ == "__main__":
    unittest.main()
