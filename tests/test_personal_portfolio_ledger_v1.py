"""Ledger engine vs an independent exact-rational reference (no shared code path with the engine)."""
import unittest
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction

from trade_platform.personal_portfolio_ledger_v1 import (
    UNAVAILABLE_METRICS,
    USER_PROVIDED_UNVERIFIED,
    LedgerError,
    ManualValuationV1,
    build_snapshot_v1,
    replay_ledger_v1,
)
from trade_platform.personal_portfolio_ledger_v1 import (
    LedgerTransactionV1 as Tx,
)
from trade_platform.personal_portfolio_ledger_v1 import (
    TransactionType as T,
)

D = Decimal


def q8(x: Fraction) -> Decimal:
    return (D(x.numerator) / D(x.denominator)).quantize(D("1E-8"), rounding=ROUND_HALF_EVEN)


def tx(i, kind, day, inst=None, qty=None, price=None, fee="0", amount=None):
    return Tx(f"t{i}", i, kind, date(2026, 1, day), "USD", inst, None if qty is None else D(qty),
              None if price is None else D(price), D(fee), None if amount is None else D(amount))


SCENARIO = [
    tx(1, T.DEPOSIT, 2, amount="10000"),
    tx(2, T.BUY, 3, "aapl", "10", "150.25", "1.50"),
    tx(3, T.BUY, 4, "aapl", "5", "160.10", "1.00"),
    tx(4, T.BUY, 5, "msft", "3", "400", "2"),
    tx(5, T.SELL, 6, "aapl", "7", "170.333", "1.25"),
    tx(6, T.WITHDRAWAL, 7, amount="500"),
    tx(7, T.SELL, 8, "msft", "3", "390", "2"),
]


def reference(txs):
    """Weighted-average cost in exact fractions; only the final figures are rounded."""
    cash = Fraction(0)
    qty, cost, realized = {}, {}, Fraction(0)
    fees = Fraction(0)
    for t in sorted(txs, key=lambda t: (t.trade_date, t.sequence)):
        if t.transaction_type is T.DEPOSIT:
            cash += Fraction(t.amount)
        elif t.transaction_type is T.WITHDRAWAL:
            cash -= Fraction(t.amount)
        elif t.transaction_type is T.BUY:
            total = Fraction(t.quantity) * Fraction(t.price) + Fraction(t.fee)
            cash -= total
            qty[t.instrument_id] = qty.get(t.instrument_id, 0) + Fraction(t.quantity)
            cost[t.instrument_id] = cost.get(t.instrument_id, 0) + total
            fees += Fraction(t.fee)
        else:
            held, c = qty[t.instrument_id], cost[t.instrument_id]
            net = Fraction(t.quantity) * Fraction(t.price) - Fraction(t.fee)
            removed = c * Fraction(t.quantity) / held
            realized += net - removed
            cash += net
            qty[t.instrument_id] = held - Fraction(t.quantity)
            cost[t.instrument_id] = c - removed
            fees += Fraction(t.fee)
    return cash, qty, cost, realized, fees


class LedgerEngineTests(unittest.TestCase):
    def test_matches_independent_reference(self):
        state = replay_ledger_v1("USD", SCENARIO)
        cash, qty, cost, realized, fees = reference(SCENARIO)
        self.assertEqual(state.cash, q8(cash))
        self.assertEqual(state.realized_pnl, q8(realized))
        self.assertEqual(state.total_fees, q8(fees))
        self.assertEqual(state.net_contributions, D("9500.00000000"))
        by = {p.instrument_id: p for p in state.positions}
        self.assertEqual(by["aapl"].quantity, q8(qty["aapl"]))
        # per-sell rounding may differ from the exact fraction by at most one quantum per sell
        self.assertLessEqual(abs(by["aapl"].cost_basis - q8(cost["aapl"])), D("1E-8"))
        self.assertEqual(by["msft"].quantity, D(0))
        self.assertEqual(by["msft"].cost_basis, D(0))  # closed position leaves no residue
        self.assertEqual(by["msft"].realized_pnl, D("-30.00000000") - D("4.00000000") + D(0))

    def test_hand_computed_values(self):
        state = replay_ledger_v1("USD", SCENARIO[:2])
        p = state.positions[0]
        self.assertEqual(p.cost_basis, D("1504.00000000"))  # 10*150.25 + 1.50 fee capitalised
        self.assertEqual(p.average_cost, D("150.40000000"))
        self.assertEqual(state.cash, D("8496.00000000"))

    def test_cash_identity(self):
        s = replay_ledger_v1("USD", SCENARIO)
        # cash = contributions - cost of open positions - realised cost removed + realised pnl identity
        open_cost = sum((p.cost_basis for p in s.positions), D(0))
        self.assertLessEqual(abs(s.cash - (s.net_contributions - open_cost + s.realized_pnl)), D("1E-7"))

    def test_rejections(self):
        base = [tx(1, T.DEPOSIT, 2, amount="1000")]
        cases = {
            "sell_exceeds_held_quantity": base + [tx(2, T.SELL, 3, "a", "1", "10")],
            "insufficient_cash_for_buy": base + [tx(2, T.BUY, 3, "a", "100", "10", "1")],
            "insufficient_cash_for_withdrawal": base + [tx(2, T.WITHDRAWAL, 3, amount="1000.00000001")],
            "currency_must_equal_portfolio_base_currency_no_fx": [
                Tx("x", 1, T.DEPOSIT, date(2026, 1, 2), "EUR", amount=D(5))],
            "quantity_must_be_positive": base + [tx(2, T.BUY, 3, "a", "0", "10")],
            "fee_must_not_be_negative": base + [tx(2, T.BUY, 3, "a", "1", "10", "-1")],
            "trade_amount_is_derived_not_accepted": base + [tx(2, T.BUY, 3, "a", "1", "10", amount="10")],
        }
        for reason, txs in cases.items():
            with self.subTest(reason), self.assertRaisesRegex(LedgerError, reason):
                replay_ledger_v1("USD", txs)

    def test_sell_before_buy_by_date_is_rejected(self):
        txs = [tx(1, T.DEPOSIT, 2, amount="1000"), tx(2, T.BUY, 5, "a", "1", "10"), tx(3, T.SELL, 3, "a", "1", "10")]
        with self.assertRaisesRegex(LedgerError, "sell_exceeds_held_quantity"):
            replay_ledger_v1("USD", txs)

    def test_sell_fee_above_gross_rejected(self):
        txs = [tx(1, T.DEPOSIT, 2, amount="1000"), tx(2, T.BUY, 3, "a", "1", "10"), tx(3, T.SELL, 4, "a", "1", "10", "11")]
        with self.assertRaisesRegex(LedgerError, "sell_fee_exceeds_gross_proceeds"):
            replay_ledger_v1("USD", txs)

    def test_quantisation_before_use(self):
        txs = [tx(1, T.DEPOSIT, 2, amount="1000"), tx(2, T.BUY, 3, "a", "1.123456789", "10.000000005")]
        s = replay_ledger_v1("USD", txs)
        self.assertEqual(s.positions[0].quantity, D("1.12345679"))
        self.assertEqual(s.cash, D("1000") - D("1.12345679") * D("10.00000000"))

    def test_deterministic(self):
        self.assertEqual(replay_ledger_v1("USD", SCENARIO), replay_ledger_v1("USD", list(reversed(SCENARIO))))

    def test_duplicate_transaction_id_rejected(self):
        with self.assertRaisesRegex(LedgerError, "transaction_id_duplicate"):
            replay_ledger_v1("USD", [SCENARIO[0], SCENARIO[0]])


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.state = replay_ledger_v1("USD", SCENARIO[:6])  # aapl 8 shares open, msft 3 open

    def v(self, inst, price, day=9, currency="USD"):
        return ManualValuationV1(inst, D(price), currency, date(2026, 1, day))

    def test_complete_valuation_reconciles(self):
        snap = build_snapshot_v1(self.state, [self.v("aapl", "180"), self.v("msft", "410")])
        by = {h.instrument_id: h for h in snap.holdings}
        self.assertEqual(snap.valuation_status, "COMPLETE_USER_PROVIDED_UNVERIFIED")
        self.assertEqual(by["aapl"].market_value, D("1440.00000000"))
        self.assertEqual(by["msft"].market_value, D("1230.00000000"))
        self.assertEqual(snap.holdings_market_value, D("2670.00000000"))
        self.assertEqual(snap.total_value, snap.cash + snap.holdings_market_value)
        self.assertEqual(snap.unrealized_pnl, snap.holdings_market_value - snap.holdings_cost_basis)
        self.assertEqual(snap.total_pnl, snap.realized_pnl + snap.unrealized_pnl)
        self.assertEqual(sum(a.weight for a in snap.allocation), D(1))
        self.assertIsNotNone(snap.concentration)
        self.assertTrue(all(h.price_source == USER_PROVIDED_UNVERIFIED for h in snap.holdings))
        self.assertEqual(snap.verified_market_evidence, "UNAVAILABLE_NO_VERIFIED_MARKET_DATA_SOURCE")

    def test_missing_price_is_unavailable_not_zero(self):
        snap = build_snapshot_v1(self.state, [self.v("aapl", "180")])
        self.assertEqual(snap.valuation_status, "PARTIAL")
        self.assertIsNone(snap.total_value)
        self.assertIsNone(snap.unrealized_pnl)
        self.assertIsNone(snap.allocation)
        self.assertIsNone(snap.concentration)
        self.assertEqual(snap.unvalued_instruments, ("msft",))
        by = {h.instrument_id: h for h in snap.holdings}
        self.assertIsNone(by["msft"].market_value)
        self.assertIsNone(by["msft"].unrealized_pnl)

    def test_latest_valuation_wins(self):
        snap = build_snapshot_v1(self.state, [self.v("aapl", "100", 9), self.v("aapl", "180", 10), self.v("msft", "410")])
        self.assertEqual({h.instrument_id: h.price for h in snap.holdings}["aapl"], D("180"))

    def test_foreign_currency_valuation_rejected(self):
        with self.assertRaisesRegex(LedgerError, "no_fx"):
            build_snapshot_v1(self.state, [self.v("aapl", "180", currency="EUR")])

    def test_unverified_only_source(self):
        bad = ManualValuationV1("aapl", D(1), "USD", date(2026, 1, 9), "VERIFIED")
        with self.assertRaisesRegex(LedgerError, "valuation_source_not_supported"):
            build_snapshot_v1(self.state, [bad])

    def test_history_metrics_always_unavailable(self):
        snap = build_snapshot_v1(self.state, [])
        self.assertEqual(snap.unavailable_metrics, UNAVAILABLE_METRICS)

    def test_cash_only_portfolio(self):
        snap = build_snapshot_v1(replay_ledger_v1("USD", SCENARIO[:1]), [])
        self.assertEqual(snap.valuation_status, "NO_OPEN_POSITIONS")
        self.assertEqual(snap.total_value, D("10000.00000000"))
        self.assertEqual(snap.allocation[0].asset_id, "cash")

    def test_empty_portfolio(self):
        snap = build_snapshot_v1(replay_ledger_v1("USD", []), [])
        self.assertIsNone(snap.allocation)
        self.assertEqual(snap.allocation_unavailable_reason, "NO_VALUE_TO_ALLOCATE")


if __name__ == "__main__":
    unittest.main()
