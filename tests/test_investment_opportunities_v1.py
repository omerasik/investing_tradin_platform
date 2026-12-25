"""The order of the companies. Every company, figure and price is invented."""
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from itertools import pairwise
from statistics import stdev

from trade_platform.investment_opportunities_v1 import (
    expires_on_v1,
    investment_opportunities_v1,
)
from trade_platform.nyse_calendar_v1 import nyse_session_days_v1
from trade_platform.share_price_chart_v1 import (
    SharePriceBarView,
    SharePriceChartView,
    SharePriceRangeView,
)

NOW = datetime(2026, 12, 24, 23, tzinfo=UTC)
LAST = date(2026, 12, 24)
METRICS = ("pe_annual", "roe_annual_ending_equity", "revenue_growth_yoy", "long_term_debt_to_equity", "free_cash_flow")
KEYS = ("price", "profit", "growth", "debt", "cash", "trend", "swings")


def row(symbol, *values, end="2025-12-31", state="AVAILABLE", demo=False, reasons=None):
    """Five values in the order of METRICS; None is a figure nobody has."""
    values = values or (None,) * 5
    cells = {metric: {"state": "UNAVAILABLE" if value is None else "AVAILABLE", "value": value,
                      "reasons": [] if value is not None else [(reasons or {}).get(metric, "LINE_ITEM_MISSING")]}
             for metric, value in zip(METRICS, values, strict=True)}
    return {"instrument_id": f"US:XNAS:{symbol}", "symbol": symbol, "asset_class": "EQUITY", "synthetic_demo": demo, "state": state,
            "period": {"period_end": end} if state == "AVAILABLE" else None, "metrics": cells}


def chart(symbol, *, wave="0", change="0.1", last=LAST, first=date(2025, 11, 3), missing=()):
    days = [day for day in nyse_session_days_v1(first, last) if day not in missing]
    bars = [SharePriceBarView(day=day, open="1", high="9", low="1", volume="1", close=format(100 + D(wave) * (index % 2), "f"))
            for index, day in enumerate(days)]
    start = last - timedelta(days=365)
    ranges = [SharePriceRangeView(name="1Y", start=next(day for day in days if day >= start), change=change)] if first <= start else []
    return SharePriceChartView(state="AVAILABLE", instrument_id=f"US:XNAS:{symbol}", symbol=symbol, currency="USD", provider="MASSIVE",
                               invented=True, bars=bars, ranges=ranges, missing=list(missing))


FIVE = [row("A", "10", "0.30", "0.20", "0.1", "5"), row("B", "15", "0.25", "0.15", "0.2", "5"), row("C", "20", "0.20", "0.10", "0.3", "5"),
        row("D", "25", "0.15", "0.05", "0.4", "5"), row("E", "30", "0.10", "0.00", "0.5", "-5")]


def view(rows, *charts, as_of=NOW):
    return investment_opportunities_v1(rows, {item.instrument_id: item for item in charts}, as_of=as_of)


def by_symbol(found):
    return {card.symbol: card for card in found.companies}


def verdicts(card):
    return {figure.key: figure.verdict for figure in card.figures}


class OpportunityTests(unittest.TestCase):
    def test_the_order_is_what_speaks_for_minus_what_speaks_against(self):
        found = view(FIVE)
        self.assertEqual([(card.symbol, card.place, card.speaks_for, card.speaks_against, card.unknown) for card in found.companies],
                         [("A", 1, 5, 0, 2), ("B", 1, 5, 0, 2), ("C", 3, 1, 0, 2), ("D", 4, 1, 4, 2), ("E", 5, 0, 5, 2)])
        self.assertEqual({item.key: item.middle for item in found.questions},
                         {"price": "20.00000000", "profit": "0.20000000", "growth": "0.10000000", "debt": "0.30000000", "cash": "0",
                          "trend": None, "swings": None})
        self.assertEqual(verdicts(by_symbol(found)["C"]),
                         {"price": "SAME", "profit": "SAME", "growth": "SAME", "debt": "SAME", "cash": "FOR", "trend": "UNKNOWN", "swings": "UNKNOWN"})
        self.assertEqual(tuple(verdicts(found.companies[0])), KEYS)

    def test_equal_companies_share_a_place_and_the_answer_does_not_depend_on_the_input_order(self):
        self.assertEqual(view(FIVE[::-1]).model_dump(), view(FIVE).model_dump())

    def test_more_answers_come_first_among_equals(self):
        less = row("AA", "10", "0.30", None, "0.3", "5")  # the middle of debt is 0.3: three for and none against
        more = row("Z", "10", "0.30", "0.10", "0.3", "5")
        rows = [*FIVE, less, more]
        cards = by_symbol(view(rows, *(chart(item["symbol"]) for item in rows)))
        self.assertEqual((cards["AA"].speaks_for, cards["Z"].speaks_for, cards["AA"].unknown, cards["Z"].unknown), (3, 3, 1, 0))
        self.assertLess(cards["Z"].place, cards["AA"].place)

    def test_a_loss_and_negative_equity_speak_against_and_a_missing_figure_says_nothing(self):
        bad = {"pe_annual": "NON_POSITIVE_DENOMINATOR", "long_term_debt_to_equity": "NON_POSITIVE_DENOMINATOR", "roe_annual_ending_equity": "NON_POSITIVE_DENOMINATOR"}
        card = by_symbol(view([*FIVE, row("X", None, None, None, None, "5", reasons=bad)]))["X"]
        figures = {figure.key: (figure.verdict, figure.reason) for figure in card.figures}
        self.assertEqual((figures["price"], figures["debt"]), (("AGAINST", "MADE_A_LOSS"), ("AGAINST", "EQUITY_BELOW_ZERO")))
        self.assertEqual((figures["profit"], figures["growth"]), (("UNKNOWN", "NON_POSITIVE_DENOMINATOR"), ("UNKNOWN", "LINE_ITEM_MISSING")))
        self.assertEqual((card.status, card.place), ("TOO_LITTLE_KNOWN", None))

    def test_four_answers_are_too_few_for_a_place(self):
        cards = by_symbol(view([*FIVE, row("FEW", "1", "9", "9", None, "5")]))
        self.assertEqual((cards["FEW"].speaks_for, cards["FEW"].status, cards["FEW"].place), (4, "TOO_LITTLE_KNOWN", None))

    def test_four_companies_have_no_middle(self):
        found = view(FIVE[:4])
        self.assertEqual({item.key: item.middle for item in found.questions}["price"], None)
        self.assertEqual({card.status for card in found.companies}, {"TOO_LITTLE_KNOWN"})
        self.assertEqual(found.companies[0].figures[0].reason, "TOO_FEW_COMPANIES_TO_COMPARE")

    def test_a_card_expires_when_the_next_annual_report_is_due(self):
        self.assertEqual(expires_on_v1(date(2025, 12, 31)), date(2027, 3, 31))
        self.assertEqual(expires_on_v1(date(2024, 2, 29)), date(2025, 5, 29))
        old = row("OLD", "1", "9", "9", "0", "5", end="2024-12-31")
        day = datetime(2026, 3, 31, 12, tzinfo=UTC)
        self.assertEqual(by_symbol(view([*FIVE, old], as_of=day))["OLD"].status, "RANKED")
        found = view([*FIVE, old], as_of=day + timedelta(days=1))
        self.assertEqual((found.companies[-1].symbol, found.companies[-1].status, found.companies[-1].place), ("OLD", "EXPIRED", None))
        self.assertEqual({item.key: item.companies for item in found.questions}["price"], 5)  # not part of the middle

    def test_prices_answer_two_questions(self):
        charts = [chart(symbol, wave=str(index), change=f"0.{index}") for index, symbol in enumerate("ABCDE", start=1)]
        found = view(FIVE, *charts)
        cards = by_symbol(found)
        self.assertEqual((verdicts(cards["A"])["trend"], verdicts(cards["A"])["swings"]), ("AGAINST", "FOR"))
        self.assertEqual((verdicts(cards["E"])["trend"], verdicts(cards["E"])["swings"]), ("FOR", "AGAINST"))
        card = cards["E"]
        self.assertEqual((card.close_day, card.currency, card.deepest_fall), (LAST, "USD", "-0.04761905"))  # from 105 to 100
        closes = [float(bar.close) for bar in charts[4].bars if bar.day >= charts[4].ranges[0].start]
        expected = stdev(b / a - 1 for a, b in pairwise(closes)) * 252 ** 0.5
        self.assertAlmostEqual(float(next(f.value for f in card.figures if f.key == "swings")), expected, places=7)
        self.assertEqual((found.price_provider, found.prices_invented), ("MASSIVE", True))

    def test_a_change_over_a_missing_day_is_no_daily_change(self):
        day = date(2026, 6, 2)
        whole, gap = chart("A", wave="3"), chart("A", wave="3", missing=(day,))
        after = [bar.model_copy(update={"close": "200"}) if bar.day > day else bar for bar in gap.bars]
        jumped = gap.model_copy(update={"bars": after})
        value = lambda item: next(f.value for f in by_symbol(view(FIVE, item))["A"].figures if f.key == "swings")
        self.assertLess(D(value(jumped)), D(value(whole)))  # the jump over the gap is left out

    def test_old_or_short_prices_answer_nothing(self):
        old = chart("A", last=date(2026, 12, 16), first=date(2025, 11, 3))
        short = chart("B", first=date(2026, 6, 1))
        cards = by_symbol(view(FIVE, old, short))
        reason = lambda symbol: {f.key: f.reason for f in cards[symbol].figures}["trend"]
        self.assertEqual((reason("A"), reason("B"), reason("C")), ("PRICE_TOO_OLD", "LESS_THAN_A_YEAR_OF_PRICES", "NO_RECORDED_PRICE_OF_THIS_SHARE"))

    def test_demonstration_companies_stay_out_and_companies_without_a_report_are_named(self):
        found = view([*FIVE, row("DEMO_X", "1", "1", "1", "1", "1", demo=True), row("NONE", state="NO_ADMITTED_FILINGS")])
        self.assertEqual((len(found.companies), found.without_report), (5, ["NONE"]))
        nothing = view([row("NONE", state="NO_ADMITTED_FILINGS")])
        self.assertEqual((nothing.state, nothing.reason, nothing.without_report), ("UNAVAILABLE", "NO_COMPANY_WITH_AN_ANNUAL_REPORT", ["NONE"]))


if __name__ == "__main__":
    unittest.main()
