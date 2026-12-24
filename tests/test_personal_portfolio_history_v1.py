"""Daily value and time-weighted return against ledgers worked out by hand and an independent calculation."""
import random
import unittest
from datetime import date
from decimal import Decimal as D
from fractions import Fraction
from typing import ClassVar

from trade_platform.nyse_calendar_v1 import nyse_session_days_v1
from trade_platform.personal_portfolio_history_v1 import (
    HistoryProblemV1,
    RecordedInstrumentV1,
    portfolio_history_v1,
    recorded_close_v1,
)
from trade_platform.personal_portfolio_ledger_v1 import LedgerError
from trade_platform.personal_portfolio_ledger_v1 import LedgerTransactionV1 as Tx
from trade_platform.personal_portfolio_ledger_v1 import TransactionType as T

MON, TUE, WED, THU, FRI = (date(2026, 12, day) for day in range(7, 12))
SATURDAY, NEXT_MONDAY = date(2026, 12, 12), date(2026, 12, 14)
WEEK = (MON, TUE, WED, THU, FRI)
NAMES = {"A": "ACME", "B": "BETA"}


class Book:
    """Entries in the order in which they are typed."""

    def __init__(self):
        self.entries = []

    def add(self, kind, day, inst=None, qty=None, price=None, *, amount=None, fee="0", new=None, old=None):
        number = len(self.entries)
        self.entries.append(Tx(f"t{number}", number, kind, day, "USD", inst, None if qty is None else D(qty), None if price is None else D(price),
                               D(fee), None if amount is None else D(amount), new, old))
        return self


def recorded(closes, *, splits=None, dividends=None, currency="USD", days=WEEK):
    return RecordedInstrumentV1("ACME", currency, {day: D(close) for day, close in zip(days, closes, strict=True) if close is not None},
                                {day: D(ratio) for day, ratio in (splits or {}).items()}, {day: D(cash) for day, cash in (dividends or {}).items()})


def run(book, instruments, days=WEEK):
    return portfolio_history_v1("USD", book.entries, days, instruments, symbols=NAMES)


def started(amount="1000", qty="10", price="100", day=MON):
    return Book().add(T.DEPOSIT, day, amount=amount).add(T.BUY, day, "A", qty, price)


class RecordedCloseTests(unittest.TestCase):
    def close(self, book, known, first=MON, last=FRI):
        found = recorded_close_v1("A", book.entries, known, first, last)
        return (found.code, found.day, found.ratio) if isinstance(found, HistoryProblemV1) else found

    def test_the_last_day_or_nothing(self):
        self.assertEqual(self.close(started(), recorded(["100", "101", "102", "103", "104"])), D(104))
        self.assertIsNone(self.close(started(), recorded(["100", "101", "102", "103", None])))  # an older close is not taken for it

    def test_both_sides_have_to_know_a_split(self):
        listed = recorded(["100", "100", "50", "50", "55"], splits={WED: "2"})
        self.assertEqual(self.close(started(), listed), ("SPLIT_NOT_ENTERED", WED, D(2)))
        self.assertEqual(self.close(started().add(T.SPLIT, WED, "A", new=2, old=1), listed), D(55))
        self.assertEqual(self.close(started().add(T.SPLIT, WED, "A", new=3, old=1), listed), ("SPLIT_ENTERED_DIFFERENTLY", WED, D(2)))
        self.assertEqual(self.close(started().add(T.SPLIT, THU, "A", new=2, old=1), listed), ("SPLIT_NOT_ENTERED", WED, D(2)))
        unknown = started().add(T.SPLIT, WED, "A", new=2, old=1)
        self.assertEqual(self.close(unknown, recorded(["100"] * 5)), ("SPLIT_UNKNOWN_TO_THE_SOURCE", WED, D(2)))

    def test_only_splits_of_what_was_held_in_the_recorded_days_count(self):
        listed = recorded(["100", "100", "50", "50", "55"], splits={WED: "2"})
        self.assertEqual(self.close(started(day=WED, price="50"), listed), D(55))  # bought on the day, at the new price
        sold = started().add(T.SELL, TUE, "A", "10", "100").add(T.BUY, THU, "A", "10", "50")
        self.assertEqual(self.close(sold, listed), D(55))
        before = started().add(T.SPLIT, TUE, "A", new=2, old=1)
        self.assertEqual(self.close(before, recorded(["100"] * 5), first=WED), D(100))  # the source does not reach back so far


class HandWorkedTests(unittest.TestCase):
    def test_a_split_and_a_deposit_on_the_same_day(self):
        """10 shares at 100, close 110: 1100. Wednesday 2 for 1 and 550 more, spent on 10 shares at 55. Close 60: 30 * 60 = 1800."""
        book = started().add(T.DEPOSIT, WED, amount="550").add(T.BUY, WED, "A", "10", "55").add(T.SPLIT, WED, "A", new=2, old=1)
        got = run(book, {"A": recorded(["100", "110", "60", "60", "66"], splits={WED: "2"})})
        self.assertIsNone(got.problem)
        self.assertEqual([day.value for day in got.days], [D(1000), D(1100), D(1800), D(1800), D(1980)])
        # 1.1 on Tuesday; 1800 / (1100 + 550) on Wednesday; 1 on Thursday; 1.1 on Friday
        growth = Fraction(11, 10) * Fraction(1800, 1650) * Fraction(11, 10)
        self.assertAlmostEqual(got.period_return, D(growth.numerator) / D(growth.denominator) - 1, places=8)
        self.assertEqual((got.start, got.end, got.from_first_entry, got.deepest_fall, got.annual_return), (MON, FRI, True, D(0), None))

    def test_the_size_of_a_deposit_does_not_change_the_return(self):
        prices = {"A": recorded(["100", "50", "50", "75", "75"])}
        alone = run(started(), prices)
        more = run(started().add(T.DEPOSIT, WED, amount="100000").add(T.BUY, WED, "A", "2000", "50"), prices)
        self.assertEqual(alone.period_return, D("-0.25"))
        self.assertEqual(more.period_return, alone.period_return)
        self.assertEqual((alone.deepest_fall, more.deepest_fall), (D("0.5"), D("0.5")))

    def test_the_first_day_counts_from_what_was_paid(self):
        got = run(started(price="80", amount="810").add(T.FEE, MON, amount="10"), {"A": recorded(["100"] * 5)})
        self.assertEqual(got.days[0].value, D(1000))
        self.assertEqual(got.period_return, (D(1000) / D(810) - 1).quantize(D("1e-8")))

    def test_money_taken_out_leaves_after_the_session(self):
        book = started().add(T.SELL, WED, "A", "5", "120").add(T.WITHDRAWAL, WED, amount="600")
        got = run(book, {"A": recorded(["100", "100", "120", "120", "120"])})
        self.assertEqual([day.value for day in got.days], [D(1000), D(1000), D(600), D(600), D(600)])
        self.assertEqual(got.period_return, D("0.2"))

    def test_everything_sold_and_withdrawn(self):
        book = started().add(T.SELL, WED, "A", "10", "120").add(T.WITHDRAWAL, WED, amount="1200")
        got = run(book, {"A": recorded(["100", "100", "120", "120", "120"])})
        self.assertIsNone(got.problem)
        self.assertEqual((got.days[-1].value, got.period_return), (D(0), D("0.2")))

    def test_a_loss_of_everything(self):
        got = run(started(), {"A": recorded(["100", "50", "0", "0", "0"])})
        self.assertEqual((got.period_return, got.deepest_fall), (D(-1), D(1)))

    def test_a_dividend_after_everything_was_taken_out_has_no_rate(self):
        book = started().add(T.SELL, WED, "A", "10", "100").add(T.WITHDRAWAL, WED, amount="1000").add(T.DIVIDEND, THU, "A", amount="5")
        got = run(book, {"A": recorded(["100", "100", None, None, None])})
        self.assertEqual((got.problem, got.period_return), (HistoryProblemV1("VALUE_WITHOUT_MONEY", None, THU), None))

    def test_one_session_counts_from_what_was_paid(self):
        got = run(started(), {"A": recorded(["110"], days=(MON,))}, (MON,))
        self.assertEqual((got.start, got.end, got.period_return), (MON, MON, D("0.1")))

    def test_interest_and_fees_are_part_of_the_return(self):
        got = run(Book().add(T.DEPOSIT, MON, amount="1000").add(T.INTEREST, WED, amount="30").add(T.FEE, THU, amount="20"), {})
        self.assertEqual(got.period_return, D("0.01"))


class DividendTests(unittest.TestCase):
    prices: ClassVar = {"A": recorded(["100", "100", "99", "99", "99"], dividends={WED: "1"})}

    def test_an_entered_dividend_counts_when_it_was_paid(self):
        got = run(started().add(T.DIVIDEND, FRI, "A", amount="10"), self.prices)
        self.assertEqual((got.period_return, got.dividends_entered, got.dividends_listed), (D(0), D(10), D(10)))

    def test_a_forgotten_one_is_visible(self):
        got = run(started(), self.prices)
        self.assertEqual((got.period_return, got.dividends_entered, got.dividends_listed), (D("-0.01"), D(0), D(10)))

    def test_a_purchase_on_the_day_has_no_right_to_it_and_a_sale_keeps_it(self):
        bought = run(Book().add(T.DEPOSIT, MON, amount="1000").add(T.BUY, WED, "A", "10", "99"), self.prices)
        self.assertEqual(bought.dividends_listed, D(0))
        sold = run(started().add(T.SELL, WED, "A", "10", "99"), self.prices)
        self.assertEqual(sold.dividends_listed, D(10))

    def test_one_entered_on_the_first_day(self):
        self.assertEqual(run(started().add(T.DIVIDEND, MON, "A", amount="4"), self.prices).dividends_entered, D(4))

    def test_one_in_another_currency_is_not_added(self):
        foreign = recorded(["1"] * 5, dividends={WED: "7"}, currency="CAD")
        got = run(started(amount="1010").add(T.BUY, TUE, "B", "10", "1").add(T.SELL, THU, "B", "10", "1"), {**self.prices, "B": foreign})
        self.assertEqual((got.problem, got.dividends_listed, [day.value is None for day in got.days]), (None, D(10), [False, True, True, False, False]))

    def test_a_split_on_the_same_day_counts_first(self):
        got = run(started().add(T.SPLIT, WED, "A", new=2, old=1),
                  {"A": recorded(["100", "100", "49", "49", "49"], splits={WED: "2"}, dividends={WED: "1"})})
        self.assertEqual(got.dividends_listed, D(20))


class CalendarTests(unittest.TestCase):
    days = (*WEEK, NEXT_MONDAY)
    prices: ClassVar = {"A": recorded(["100", "100", "100", "100", "100", "110"], days=days)}

    def test_a_weekend_entry_counts_from_the_next_session(self):
        got = run(started().add(T.DEPOSIT, SATURDAY, amount="1000"), self.prices, self.days)
        self.assertEqual([day.value for day in got.days][-2:], [D(1000), D(2100)])
        self.assertEqual(got.period_return, D("0.05"))

    def test_entries_after_the_last_price_are_left_out_and_counted(self):
        got = run(started().add(T.SELL, SATURDAY, "A", "10", "1"), self.prices | {}, WEEK)
        self.assertEqual((got.entries_after_the_end, got.days[-1].value, got.period_return), (1, D(1000), D(0)))
        later = run(started(day=SATURDAY), self.prices, WEEK)
        self.assertEqual((later.problem, later.entries_after_the_end), (HistoryProblemV1("ENTRIES_AFTER_THE_LAST_SESSION"), 2))

    def test_entries_before_the_prices_start_with_the_first_value(self):
        book = started(day=date(2026, 10, 1), price="50").add(T.DIVIDEND, date(2026, 11, 2), "A", amount="7")
        got = run(book, {"A": recorded(["100", "110", "110", "110", "120"], dividends={MON: "3"})})
        self.assertEqual((got.start, got.from_first_entry, got.period_return), (MON, False, (D(1707) / D(1507) - 1).quantize(D("1e-8"))))
        self.assertEqual((got.dividends_entered, got.dividends_listed), (D(0), D(0)))

    def test_a_split_before_the_prices_needs_no_listing(self):
        book = started(day=date(2026, 10, 1)).add(T.SPLIT, date(2026, 11, 2), "A", new=2, old=1)
        got = run(book, {"A": recorded(["50"] * 5)})
        self.assertEqual((got.problem, got.days[0].value), (None, D(1000)))

    def test_a_yearly_rate_needs_a_year(self):
        days = nyse_session_days_v1(date(2024, 12, 9), date(2026, 12, 9))
        closes = ["100"] * (len(days) - 1) + ["121"]
        got = run(started(day=days[0]), {"A": recorded(closes, days=days)}, days)
        self.assertEqual((got.period_return, got.annual_return), (D("0.21"), D("0.1")))
        lost = run(started(day=days[0]), {"A": recorded(["100"] * (len(days) - 1) + ["0"], days=days)}, days)
        self.assertEqual((lost.period_return, lost.annual_return), (D(-1), D(-1)))
        short = nyse_session_days_v1(date(2025, 12, 10), date(2026, 12, 9))
        self.assertIsNone(run(started(day=short[0]), {"A": recorded(["100"] * len(short), days=short)}, short).annual_return)


class MissingPriceTests(unittest.TestCase):
    def test_a_quiet_day_without_a_price_is_bridged_and_stays_empty(self):
        got = run(started(), {"A": recorded(["100", None, "90", "95", "110"])})
        self.assertEqual((got.days[1].value, got.days[1].growth), (None, None))
        self.assertEqual((got.problem, got.period_return, got.deepest_fall), (None, D("0.1"), D("0.1")))

    def test_money_that_moved_on_such_a_day_ends_the_return(self):
        for kind in (T.DEPOSIT, T.WITHDRAWAL):
            with self.subTest(kind):
                book = started(amount="1100").add(kind, WED, amount="100")
                got = run(book, {"A": recorded(["100", "100", None, "100", "100"])})
                self.assertEqual(got.problem, HistoryProblemV1("NO_PRICE_WHEN_MONEY_MOVED", "ACME", WED))
                self.assertEqual((got.period_return, got.annual_return, got.deepest_fall), (None, None, None))
                self.assertEqual([day.growth is None for day in got.days], [False, False, True, True, True])
                self.assertIsNotNone(got.days[-1].value)

    def test_the_first_day_without_a_price(self):
        got = run(started(), {"A": recorded([None, "100", "100", "100", "100"])})
        self.assertEqual(got.problem, HistoryProblemV1("NO_PRICE_WHEN_MONEY_MOVED", "ACME", MON))

    def test_an_unknown_instrument_and_another_currency(self):
        for known in ({}, {"A": recorded(["100"] * 5, currency="CAD")}):
            with self.subTest(known=bool(known)):
                got = run(started(), known)
                self.assertEqual((got.problem, got.days), (HistoryProblemV1("NO_PRICE", "ACME", MON), ()))

    def test_a_missing_last_day_ends_the_period_earlier(self):
        got = run(started(), {"A": recorded(["100", "100", "100", "120", None])})
        self.assertEqual((got.end, got.period_return), (THU, D("0.2")))

    def test_nothing_to_measure(self):
        self.assertEqual(run(Book(), {}).problem, HistoryProblemV1("NO_ENTRIES"))
        self.assertEqual(run(started(), {}, ()).problem, HistoryProblemV1("NO_SESSIONS"))
        old = started(day=date(2026, 10, 1))
        got = run(old, {"A": recorded([None, None, None, None, "100"])})
        self.assertEqual((got.problem, got.period_return), (HistoryProblemV1("NO_TIME_HAS_PASSED", None, FRI), None))


class SplitTests(unittest.TestCase):
    def problem(self, book, splits):
        got = run(book, {"A": recorded(["100"] * 5, splits=splits)})
        self.assertEqual((got.days, got.period_return), ((), None))
        return got.problem

    def test_the_ledger_and_the_source_have_to_agree(self):
        entered = started().add(T.SPLIT, WED, "A", new=3, old=2)
        self.assertEqual(self.problem(started(), {WED: "2"}), HistoryProblemV1("SPLIT_NOT_ENTERED", "ACME", WED, D(2)))
        self.assertEqual(self.problem(entered, {}), HistoryProblemV1("SPLIT_UNKNOWN_TO_THE_SOURCE", "ACME", WED, D("1.5")))
        self.assertEqual(self.problem(entered, {WED: "2"}), HistoryProblemV1("SPLIT_ENTERED_DIFFERENTLY", "ACME", WED, D(2)))
        self.assertEqual(self.problem(entered, {THU: "1.5"}).code, "SPLIT_UNKNOWN_TO_THE_SOURCE")

    def test_a_split_of_something_not_held_is_nobody_s_business(self):
        flat = started().add(T.SELL, TUE, "A", "10", "100")
        for book in (Book().add(T.DEPOSIT, MON, amount="1").add(T.DEPOSIT, THU, amount="1"), flat, started(day=WED)):
            self.assertIsNone(run(book, {"A": recorded(["100"] * 5, splits={WED: "2"})}).problem)

    def test_two_splits_on_one_day_are_multiplied(self):
        book = started().add(T.SPLIT, WED, "A", new=2, old=1).add(T.SPLIT, WED, "A", new=3, old=1)
        prices = ["100", "100", "20", "20", "20"]
        self.assertEqual(run(book, {"A": recorded(prices, splits={WED: "6"})}).period_return, D("0.2"))
        self.assertEqual(self.problem(book, {WED: "3"}), HistoryProblemV1("SPLIT_ENTERED_DIFFERENTLY", "ACME", WED, D(3)))

    def test_a_split_on_the_first_recorded_day_of_an_older_holding(self):
        self.assertEqual(self.problem(started(day=date(2026, 10, 1)), {MON: "2"}), HistoryProblemV1("SPLIT_NOT_ENTERED", "ACME", MON, D(2)))

    def test_a_split_on_a_closed_day(self):
        days = (*WEEK, NEXT_MONDAY)
        book = started().add(T.SPLIT, SATURDAY, "A", new=2, old=1)
        got = run(book, {"A": recorded(["100"] * 6, splits={NEXT_MONDAY: "2"}, days=days)}, days)
        self.assertEqual(got.problem, HistoryProblemV1("SPLIT_UNKNOWN_TO_THE_SOURCE", "ACME", SATURDAY, D(2)))


class IndependentTests(unittest.TestCase):
    def test_random_ledgers(self):
        """Quantities, cash and growth again, in fractions and straight from the entries."""
        rng = random.Random(20261224)
        days = nyse_session_days_v1(date(2026, 11, 2), date(2026, 12, 11))
        for _ in range(60):
            closes = {key: [D(rng.randint(500, 20000)) / 100 for _ in days] for key in "AB"}
            book = Book().add(T.DEPOSIT, days[0], amount="50000")
            for index in range(1, len(days)):
                kind = rng.choice(["buy", "sell", "in", "out", "none"])
                key = rng.choice("AB")
                price = D(rng.randint(500, 20000)) / 100
                if kind == "in":
                    book.add(T.DEPOSIT, days[index], amount=str(rng.randint(1, 9000)))
                elif kind == "out":
                    book.add(T.WITHDRAWAL, days[index], amount=str(rng.randint(1, 300)))
                elif kind == "buy":
                    book.add(T.BUY, days[index], key, "3", str(price), fee="1")
                elif kind == "sell" and sum((t.quantity if t.transaction_type is T.BUY else -t.quantity) for t in book.entries if t.instrument_id == key) >= 2:
                    book.add(T.SELL, days[index], key, "2", str(price), fee="1")
            got = run(book, {key: recorded(closes[key], days=days) for key in "AB"}, days)
            growth, before = Fraction(1), Fraction(0)
            for index, day in enumerate(days):
                def total(kind, key=None, day=day, entries=tuple(book.entries)):
                    return sum((Fraction(t.amount) if key is None else Fraction(t.quantity) for t in entries
                                if t.transaction_type is kind and t.trade_date <= day and (key is None or t.instrument_id == key)), Fraction(0))
                trades = [t for t in book.entries if t.trade_date <= day and t.quantity is not None]
                cash = total(T.DEPOSIT) - total(T.WITHDRAWAL) + sum(
                    ((-1 if t.transaction_type is T.BUY else 1) * Fraction(t.quantity) * Fraction(t.price) - Fraction(t.fee) for t in trades), Fraction(0))
                value = cash + sum((total(T.BUY, key) - total(T.SELL, key)) * Fraction(closes[key][index]) for key in "AB")
                flows = {kind: sum((Fraction(t.amount) for t in book.entries if t.transaction_type is kind and t.trade_date == day), Fraction(0)) for kind in (T.DEPOSIT, T.WITHDRAWAL)}
                growth *= (value + flows[T.WITHDRAWAL]) / (before + flows[T.DEPOSIT])
                before = value
                self.assertEqual(Fraction(got.days[index].value), value)
            self.assertAlmostEqual(float(got.period_return), float(growth - 1), places=7)

    def test_the_ledger_stays_the_authority(self):
        with self.assertRaisesRegex(LedgerError, "insufficient_cash"):
            run(started(amount="999"), {})


if __name__ == "__main__":
    unittest.main()
