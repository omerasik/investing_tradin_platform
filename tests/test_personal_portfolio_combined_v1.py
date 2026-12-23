"""The sum of all portfolios in one currency, checked against totals worked out by hand."""
import unittest
from datetime import date
from decimal import Decimal
from uuid import UUID

from trade_platform.personal_portfolio_combined_v1 import (
    ExchangeRateV1,
    combine_portfolios_v1,
    newest_rate_v1,
)
from trade_platform.personal_portfolio_ledger_v1 import LedgerError
from trade_platform.personal_portfolio_store_v1 import PersonalPortfolioValueV1

DAY = date(2026, 5, 4)


def value(number: int, currency: str, total: str | None, *days: date) -> PersonalPortfolioValueV1:
    return PersonalPortfolioValueV1(UUID(int=number), f"P{number}", currency, None if total is None else Decimal(total), days)


def rate(sequence: int, currency: str, quote: str, amount: str, as_of: date = DAY) -> ExchangeRateV1:
    return ExchangeRateV1(UUID(int=sequence), sequence, currency, quote, Decimal(amount), as_of, "central bank")


class CombinedPortfoliosTests(unittest.TestCase):
    def test_a_rate_is_used_as_typed_and_backwards_for_the_opposite_pair(self) -> None:
        items = [value(1, "TRY", "1000", DAY), value(2, "USD", "250.5", date(2026, 5, 1)), value(3, "EUR", "100")]
        rates = [rate(1, "USD", "TRY", "40.125"), rate(2, "TRY", "EUR", "0.02", date(2026, 5, 6))]
        result = combine_portfolios_v1(items, rates, "TRY")
        # 250.5 * 40.125 = 10051.3125 and 100 / 0.02 = 5000
        self.assertEqual([row.value for row in result.rows], [Decimal(1000), Decimal("10051.3125"), Decimal(5000)])
        self.assertEqual(result.total_value, Decimal("16051.3125"))
        self.assertEqual([row.rate.sequence if row.rate else None for row in result.rows], [None, 1, 2])
        self.assertEqual(result.rows[0].weight, Decimal("0.06230020"))
        self.assertEqual((result.oldest_day, result.newest_day), (date(2026, 5, 1), date(2026, 5, 6)))

    def test_division_is_rounded_to_the_scale_of_the_ledger(self) -> None:
        result = combine_portfolios_v1([value(1, "TRY", "100")], [rate(1, "USD", "TRY", "3")], "USD")
        self.assertEqual(result.total_value, Decimal("33.33333333"))

    def test_a_missing_rate_blocks_the_total_and_keeps_the_other_rows(self) -> None:
        # EUR to TRY could be reached through USD. It is not.
        items = [value(1, "TRY", "10"), value(2, "EUR", "10")]
        result = combine_portfolios_v1(items, [rate(1, "EUR", "USD", "1.1"), rate(2, "USD", "TRY", "40")], "TRY")
        self.assertIsNone(result.total_value)
        self.assertEqual(result.unavailable_reasons, ("MISSING_EXCHANGE_RATE:EUR",))
        self.assertEqual(result.missing_rates, ("EUR",))
        self.assertEqual([row.value for row in result.rows], [Decimal(10), None])
        self.assertTrue(all(row.weight is None for row in result.rows))

    def test_a_portfolio_without_a_price_blocks_the_total(self) -> None:
        result = combine_portfolios_v1([value(1, "TRY", "10"), value(2, "TRY", None)], [], "TRY")
        self.assertIsNone(result.total_value)
        self.assertEqual(result.unavailable_reasons, ("MISSING_USER_VALUATION",))
        self.assertEqual(result.missing_rates, ())

    def test_nothing_is_worth_nothing_in_every_currency(self) -> None:
        result = combine_portfolios_v1([value(1, "TRY", "10"), value(2, "USD", "0")], [], "TRY")
        self.assertEqual(result.total_value, Decimal(10))
        empty = combine_portfolios_v1([value(1, "USD", "0")], [], "TRY")
        self.assertEqual((empty.total_value, empty.rows[0].weight), (Decimal(0), None))

    def test_no_portfolio_is_not_a_total_of_zero(self) -> None:
        result = combine_portfolios_v1([], [], "TRY")
        self.assertIsNone(result.total_value)
        self.assertEqual(result.unavailable_reasons, ("NO_PORTFOLIO",))

    def test_the_newest_day_wins_and_then_the_last_record(self) -> None:
        rates = [rate(5, "USD", "TRY", "39", date(2026, 5, 3)), rate(3, "TRY", "USD", "0.02"), rate(4, "USD", "TRY", "41")]
        found = newest_rate_v1(rates, "USD", "TRY")
        assert found is not None
        self.assertEqual(found.sequence, 4)

    def test_the_target_must_be_a_currency_code(self) -> None:
        with self.assertRaises(LedgerError):
            combine_portfolios_v1([], [], "try")
