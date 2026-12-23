"""Trade journal figures: hand-computed results, refusals and an independent check of the statistics."""

import random
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID, uuid4

from trade_platform.personal_trade_journal_v1 import (
    JournalError,
    JournalTrade,
    TradeContent,
    TradeRevision,
    journal_statistics_v1,
    net_result,
    r_multiple,
    win_rate_range,
)

NOW = datetime(2026, 3, 1, tzinfo=UTC)
LONG = TradeContent("ABC", "USD", "LONG", Decimal("10"), date(2026, 1, 5), Decimal("100"), Decimal("95"), "Breakout", "Above the range")


def closed(exit_price: str, fees: str = "0", *, base: TradeContent = LONG, day: int = 10, **change: object) -> TradeContent:
    return replace(base, exit_date=date(2026, 1, day), exit_price=Decimal(exit_price), fees=Decimal(fees), **change)


def trade(content: TradeContent, first: TradeContent | None = None, status: str | None = None) -> JournalTrade:
    identifier: UUID = uuid4()
    first = first or replace(content, exit_date=None, exit_price=None, fees=None, followed_plan=None, lesson=None)
    return JournalTrade(
        TradeRevision(identifier, 2, status or ("CLOSED" if content.closed else "OPEN"), content, None, NOW),
        TradeRevision(identifier, 1, "CLOSED" if first.closed else "OPEN", first, None, NOW))


class ResultTests(unittest.TestCase):
    def test_a_long_and_a_short_trade_by_hand(self) -> None:
        won = closed("112.5", "3")
        self.assertEqual(net_result(won), 122)  # 12.5 * 10 - 3
        self.assertEqual(r_multiple(won), Fraction(122, 50))
        short = replace(LONG, direction="SHORT", stop_price=Decimal("104"))
        lost = closed("104.5", "2", base=short)
        self.assertEqual(net_result(lost), -47)
        self.assertEqual(r_multiple(lost), Fraction(-47, 40))

    def test_an_open_trade_and_a_trade_without_a_stop_have_no_r(self) -> None:
        self.assertIsNone(net_result(LONG))
        self.assertIsNone(r_multiple(LONG))
        self.assertIsNone(r_multiple(closed("110", stop_price=None)))

    def test_contradicting_entries_are_refused_by_name(self) -> None:
        for change, code in (
            ({"instrument_name": "  "}, "instrument_name_required"), ({"reason": " "}, "reason_required"),
            ({"quantity": Decimal(0)}, "quantity_must_be_positive"), ({"entry_price": Decimal(0)}, "entry_price_must_be_positive"),
            ({"stop_price": Decimal(0)}, "stop_price_must_be_positive"),
            ({"stop_price": Decimal(100)}, "stop_of_a_long_trade_must_be_below_the_entry"),
            ({"direction": "SHORT"}, "stop_of_a_short_trade_must_be_above_the_entry"),
            ({"exit_price": Decimal(1)}, "closing_needs_exit_date_exit_price_and_fees"),
            ({"exit_date": date(2026, 1, 6), "exit_price": Decimal(1)}, "closing_needs_exit_date_exit_price_and_fees"),
            ({"lesson": "x"}, "review_needs_a_closed_trade"), ({"followed_plan": False}, "review_needs_a_closed_trade"),
            ({"exit_date": date(2026, 1, 4), "exit_price": Decimal(1), "fees": Decimal(0)}, "exit_date_before_entry_date"),
            ({"exit_date": date(2026, 1, 6), "exit_price": Decimal(1), "fees": Decimal(-1)}, "exit_price_and_fees_must_not_be_negative"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(JournalError, f"^{code}$"):
                replace(LONG, **change)


class StatisticsTests(unittest.TestCase):
    def test_figures_by_hand(self) -> None:
        # Results in order of exit: +100, -60, -40, 0, +200. R (risk 50): 2, -1.2, none, 0, 4.
        block, = journal_statistics_v1([
            trade(closed("110", day=6, followed_plan=True)), trade(closed("95", "10", day=7, followed_plan=False)),
            trade(closed("96", day=8, stop_price=None, setup=None)), trade(closed("100", day=9)), trade(closed("120", day=10, followed_plan=True)),
            trade(LONG), trade(closed("500"), status="VOIDED"),
        ])
        self.assertEqual((block.trades, block.winners, block.losers, block.trades_with_stop), (5, 2, 2, 4))
        self.assertEqual((block.net_result, block.average_result), ("200.00000000", "40.00000000"))
        self.assertEqual((block.win_rate, block.average_r), ("0.40000000", "1.20000000"))
        self.assertEqual((block.average_win, block.average_loss, block.largest_loss), ("150.00000000", "-50.00000000", "-60.00000000"))
        self.assertEqual((block.profit_factor, block.drawdown, block.fees), ("3.00000000", "100.00000000", "10.00000000"))
        self.assertEqual((block.first_exit, block.last_exit), (date(2026, 1, 6), date(2026, 1, 10)))
        self.assertEqual([(g.name, g.trades, g.net_result) for g in block.by_setup], [("Breakout", 4, "240.00000000"), (None, 1, "-40.00000000")])
        self.assertEqual([(g.name, g.trades) for g in block.by_plan], [("FOLLOWED", 2), ("NOT_FOLLOWED", 1), (None, 2)])

    def test_currencies_are_never_added_up(self) -> None:
        blocks = journal_statistics_v1([trade(closed("110")), trade(closed("90", currency="EUR"))])
        self.assertEqual([(b.currency, b.net_result) for b in blocks], [("EUR", "-100.00000000"), ("USD", "100.00000000")])

    def test_what_cannot_be_calculated_is_absent(self) -> None:
        self.assertEqual(journal_statistics_v1([trade(LONG)]), [])
        block, = journal_statistics_v1([trade(closed("110", stop_price=None))])
        self.assertIsNone(block.profit_factor)
        self.assertIsNone(block.average_loss)
        self.assertIsNone(block.largest_loss)
        self.assertIsNone(block.average_r)

    def test_trades_that_end_on_one_day_are_one_step_of_the_drawdown(self) -> None:
        for order in (("80", "130"), ("130", "80")):
            block, = journal_statistics_v1([trade(closed(price, day=6)) for price in order])
            self.assertEqual(block.drawdown, "0.00000000")

    def test_a_plan_changed_later_and_a_trade_entered_late_are_counted(self) -> None:
        done = closed("110")
        moved = trade(done, first=replace(LONG, stop_price=Decimal("90"), reason="Another reason"))
        self.assertEqual(moved.changed_plan_fields, ("stop_price", "reason"))
        block, = journal_statistics_v1([moved, trade(done, first=done), trade(done)])
        self.assertEqual((block.plan_changed, block.entered_after_the_end), (1, 1))

    def test_win_rate_range(self) -> None:
        self.assertIsNone(win_rate_range(0, 0))
        # Wilson (1927) without continuity correction, 81 of 263: Newcombe (1998), table I.
        low, high = win_rate_range(81, 263)
        self.assertEqual((round(low, 4), round(high, 4)), (Decimal("0.2553"), Decimal("0.3662")))
        # 0 of 20, same source: 0 to 0.1611.
        low, high = win_rate_range(0, 20)
        self.assertEqual((low, round(high, 4)), (Decimal(0), Decimal("0.1611")))
        self.assertEqual(win_rate_range(20, 20)[1], Decimal(1))

    def test_random_journals_against_a_plain_recalculation(self) -> None:
        source = random.Random(7)
        for _ in range(200):
            contents = []
            for _ in range(source.randint(1, 25)):
                long = source.random() < 0.5
                entry = Decimal(source.randint(50, 20_000)).scaleb(-2)
                gap = (entry * Decimal(source.randint(1, 90)) / 100).quantize(Decimal("0.0001"))
                stop = None if source.random() < 0.2 else (entry - gap if long else entry + gap)
                day = date(2026, 1, 1) + timedelta(days=source.randint(0, 12))
                contents.append(TradeContent(
                    "X", "USD", "LONG" if long else "SHORT", Decimal(source.randint(1, 10**6)).scaleb(-3), date(2026, 1, 1), entry, stop,
                    source.choice(["a", "b", None]), "r", day, Decimal(source.randint(0, 30_000)).scaleb(-2),
                    Decimal(source.randint(0, 900)).scaleb(-2)))
            results = [(c.exit_date, ((c.exit_price - c.entry_price) if c.direction == "LONG" else (c.entry_price - c.exit_price)) * c.quantity - c.fees)
                       for c in contents]
            block, = journal_statistics_v1([trade(c) for c in contents])
            total = sum(r for _, r in results)
            self.assertEqual(Decimal(block.net_result), total)
            self.assertEqual(sum(Decimal(g.net_result) for g in block.by_setup), total)
            self.assertEqual(sum(g.trades for g in block.by_plan), len(contents))
            running, points = Decimal(0), [Decimal(0)]
            for day in sorted({d for d, _ in results}):
                running += sum(r for d, r in results if d == day)
                points.append(running)
            worst = max(high - low for i, high in enumerate(points) for low in points[i:])
            self.assertEqual(Decimal(block.drawdown), worst)
            self.assertLessEqual(Decimal(block.win_rate_low), Decimal(block.win_rate))
            self.assertGreaterEqual(Decimal(block.win_rate_high), Decimal(block.win_rate))


if __name__ == "__main__":
    unittest.main()
