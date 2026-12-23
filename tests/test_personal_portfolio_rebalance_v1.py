"""Rebalancing: hand-computed plans, the refusals, and invariants over many generated portfolios."""
import random
import unittest
from datetime import date
from decimal import Decimal

from trade_platform.personal_portfolio_ledger_v1 import (
    LedgerTransactionV1,
    ManualValuationV1,
    PortfolioSnapshotV1,
    TransactionType,
    build_snapshot_v1,
    replay_ledger_v1,
)
from trade_platform.personal_portfolio_rebalance_v1 import (
    RebalancePlanV1,
    RebalanceRefused,
    rebalance_plan_v1,
)

DAY = date(2026, 1, 5)
D = Decimal


def snapshot(cash: str, holdings: dict[str, tuple[str, str | None]]) -> PortfolioSnapshotV1:
    """``holdings`` maps an instrument to (quantity, current price); each was bought at a price of 1."""
    paid = D(cash) + sum((D(q) for q, _ in holdings.values()), D(0))
    entries = [("d", TransactionType.DEPOSIT, None, None, None, paid)] if paid else []
    entries += [(i, TransactionType.BUY, i, D(q), D(1), None) for i, (q, _) in holdings.items()]
    ledger = [LedgerTransactionV1(
        transaction_id=key, sequence=n, transaction_type=kind, trade_date=DAY, instrument_id=instrument, quantity=quantity,
        price=price, fee=D(0), amount=amount, currency="USD") for n, (key, kind, instrument, quantity, price, amount) in enumerate(entries, 1)]
    prices = [ManualValuationV1(i, D(p), "USD", DAY) for i, (_, p) in holdings.items() if p is not None]
    return build_snapshot_v1(replay_ledger_v1("USD", ledger), prices)


def plan(current: PortfolioSnapshotV1, targets: dict[str, str | None], cash: str | None, contribution: str | None = None,
         *, sell: bool = True, whole: bool = False) -> RebalancePlanV1:
    return rebalance_plan_v1(current, {"a": "AAA", "b": "BBB", "c": "CCC"}, targets=targets, cash_percent=cash,
                             contribution=contribution, allow_selling=sell, whole_units=whole)


class RebalanceTests(unittest.TestCase):
    #: 6,000 in a, 3,000 in b and 1,000 in cash.
    CURRENT = staticmethod(lambda: snapshot("1000", {"a": ("60", "100"), "b": ("60", "50")}))

    def codes(self, *args: object, **kwargs: object) -> list[tuple[str, str | None]]:
        with self.assertRaises(RebalanceRefused) as caught:
            plan(*args, **kwargs)  # type: ignore[arg-type]
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_selling_reaches_every_target(self) -> None:
        # 10,000 in total at 50/40/10: a is 1,000 too high, b 1,000 too low, cash is right.
        result = plan(self.CURRENT(), {"a": "50", "b": "40"}, "10")
        a, b = result.rows
        self.assertEqual((a.trade_amount, a.trade_quantity, a.percent_after), (D("-1000"), D("-10"), D("50")))
        self.assertEqual((b.trade_amount, b.trade_quantity, b.percent_after), (D("1000"), D("20"), D("40")))
        self.assertEqual((a.current_percent, b.current_percent, result.cash_percent_before), (D("60"), D("30"), D("10")))
        self.assertEqual((result.cash_after, result.total_bought, result.total_sold), (D("1000"), D("1000"), D("1000")))
        self.assertTrue(result.reaches_targets)
        self.assertEqual((result.oldest_price_day, result.newest_price_day), (DAY, DAY))

    def test_buying_only_splits_the_money_by_the_gaps(self) -> None:
        # 12,000 after adding 2,000. Targets 30/50/10 and 10 for cash are 3,600, 6,000, 1,200 and 1,200. a is over its
        # target and stays. The gaps are 3,000 and 1,200; 3,000 less 1,200 cash leaves 1,800, which is 3/7 of 4,200.
        result = plan(self.CURRENT(), {"a": "30", "b": "50", "c": "10"}, "10", "2000", sell=False)
        a, b, c = result.rows
        self.assertEqual((a.trade_amount, a.trade_quantity), (D(0), D(0)))
        self.assertEqual((b.trade_amount, b.trade_quantity), (D("1285.71428571"), D("25.71428571")))
        self.assertEqual((c.symbol, c.trade_amount, c.trade_quantity, c.price), ("CCC", D("514.28571428"), None, None))
        self.assertEqual(result.cash_after, D("1200.00000001"))
        self.assertFalse(result.reaches_targets)

    def test_buying_only_reaches_the_targets_when_enough_is_added(self) -> None:
        # 6,000 is 50% of 12,000: 2,000 more for b completes it.
        result = plan(self.CURRENT(), {"a": "50", "b": "41.66666666"}, "8.33333334", "2000", sell=False)
        self.assertTrue(result.reaches_targets)
        self.assertEqual(result.rows[1].trade_amount, D("1999.9999992"))
        self.assertEqual(result.cash_after, D("1000.0000008"))

    def test_cash_below_its_target_buys_nothing(self) -> None:
        result = plan(self.CURRENT(), {"a": "30", "b": "50"}, "20", sell=False)
        self.assertEqual([row.trade_amount for row in result.rows], [D(0), D(0)])
        self.assertEqual(result.cash_after, D("1000"))
        self.assertFalse(result.reaches_targets)

    def test_whole_units_buy_down_and_sell_up(self) -> None:
        # a should fall by 1,050 (10.5 units) and b rise by 1,030 (20.6 units).
        result = plan(self.CURRENT(), {"a": "49.5", "b": "40.3"}, "10.2", whole=True)
        self.assertEqual([(r.trade_quantity, r.trade_amount) for r in result.rows], [(D("-11"), D("-1100")), (D("20"), D("1000"))])
        self.assertEqual(result.cash_after, D("1100"))

    def test_a_target_of_zero_sells_exactly_the_holding(self) -> None:
        for whole in (False, True):
            result = plan(snapshot("0", {"a": ("0.33333333", "3.33333333"), "b": ("1", "7")}), {"a": "0", "b": "0"}, "100", whole=whole)
            self.assertEqual([r.trade_quantity for r in result.rows], [D("-0.33333333"), D("-1")])
            self.assertEqual([r.value_after for r in result.rows], [D(0), D(0)])

    def test_the_first_money_of_an_empty_portfolio(self) -> None:
        result = plan(snapshot("0", {}), {"a": "60", "b": "30"}, "10", "500", sell=False)
        self.assertEqual([r.trade_amount for r in result.rows], [D("300"), D("150")])
        self.assertEqual((result.cash_after, result.cash_percent_before), (D("50"), D(0)))
        self.assertIsNone(result.oldest_price_day)
        self.assertEqual(self.codes(snapshot("0", {}), {}, "100"), [("nothing_to_divide", None)])

    def test_missing_evidence_blocks_the_plan(self) -> None:
        self.assertEqual(self.codes(snapshot("5", {"a": ("1", None), "b": ("1", "2")}), {"a": "50", "b": "50"}, "0"), [("missing_price", None)])
        self.assertEqual(self.codes(self.CURRENT(), {"a": "50"}, None), [("missing_input", "targets.b"), ("missing_input", "cash_percent")])
        self.assertEqual(self.codes(self.CURRENT(), {"a": "50", "b": "40"}, "9.99"), [("targets_not_100", "targets")])
        self.assertEqual(self.codes(self.CURRENT(), {"a": "-10", "b": "100"}, "10"), [("must_not_be_negative", "targets.a")])
        self.assertEqual(self.codes(self.CURRENT(), {"a": "5e1", "b": "40"}, "10", "-1"),
                         [("not_a_plain_decimal", "targets.a"), ("must_not_be_negative", "contribution")])

    def test_no_plan_spends_more_than_there_is(self) -> None:
        random_ = random.Random(20260105)
        for _ in range(400):
            count = random_.randint(1, 5)
            names = [f"i{n}" for n in range(count)]
            current = snapshot(str(D(random_.randint(0, 10**9)).scaleb(-4)), {
                name: (str(D(random_.randint(1, 10**10)).scaleb(-8)), str(D(random_.randint(1, 10**9)).scaleb(-random_.randint(0, 8)))) for name in names})
            cuts = sorted(random_.randint(0, 10**6) for _ in names)
            parts = [D(high - low).scaleb(-4) for low, high in zip([0, *cuts], [*cuts, 10**6], strict=True)]
            sell, whole = random_.random() < 0.5, random_.random() < 0.5
            added = D(random_.randint(0, 10**9)).scaleb(-4)
            result = rebalance_plan_v1(current, {}, targets={n: str(p) for n, p in zip(names, parts, strict=False)}, cash_percent=str(parts[-1]),
                                       contribution=str(added), allow_selling=sell, whole_units=whole)
            self.assertEqual(result.cash_after + sum(r.value_after for r in result.rows), result.total_after)
            self.assertGreaterEqual(result.cash_after, 0)
            for row, held in zip(result.rows, current.holdings, strict=True):
                self.assertGreaterEqual(row.value_after, 0)
                self.assertGreaterEqual(held.quantity + (row.trade_quantity or 0), 0)
                self.assertGreaterEqual((row.trade_quantity or 0) * row.trade_amount, 0)
                if not sell:
                    self.assertGreaterEqual(row.trade_amount, 0)
                if whole and row.trade_quantity != -held.quantity:
                    self.assertEqual((row.trade_quantity or 0) % 1, 0)
                if sell and not whole:
                    self.assertLessEqual(abs(row.value_after - result.total_after * row.target_percent / 100), D("1E-7"))


if __name__ == "__main__":
    unittest.main()
