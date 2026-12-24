"""Investment rules: only what was known, the right shares after a split, no invented figures, and a fair comparison.

Companies, reports and prices are invented. They prove mechanics only.
"""

from __future__ import annotations

import random
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import costs
from tests.test_fundamentals_ratio_engine_v1 import full_year
from tests.test_session_bars_v1 import END, SPLIT, action, price, weekdays
from trade_platform.investment_backtest_v1 import (
    NONE_DISAPPEARED_V1,
    CompanyPanelV1,
    CompanyV1,
    DecisionV1,
    choosing_luck_v1,
    company_panel_v1,
    decide_investments_v1,
    decision_slots_v1,
    parse_investment_strategy_v1,
    run_investment_v1,
    targets_v1,
)
from trade_platform.multi_market_engine_v1 import CHOSEN_AS_KNOWN_THEN, CHOSEN_LATER, SURVIVORS_V1
from trade_platform.pit_fundamentals import AvailableFilingFact
from trade_platform.rule_strategy_engine_v1 import RuleStrategyEngineError
from trade_platform.rule_strategy_v1 import RuleStrategyRefused
from trade_platform.session_bars_v1 import SessionCalendarV1

D = Decimal
KNOWN = datetime(2031, 1, 1, tzinfo=UTC)
CAPITAL = D(1000)


def rules(**changes: Any) -> dict[str, Any]:
    return {"schema": "investment-strategy-v1", "name": "Test", "note": "", "rank_by": [best("earnings_yield")], "conditions": [], "count": "1",
            "keep": "1", "decide_every": "month", "oldest_report_days": "500", "minimum_companies": "2", **changes}


def best(figure: str, prefer: str = "highest", sessions: str | None = None) -> dict[str, Any]:
    return {"figure": figure, "sessions": sessions, "prefer": prefer}


def only(figure: str, op: str, value: str, sessions: str | None = None) -> dict[str, Any]:
    return {"figure": figure, "sessions": sessions, "op": op, "value": value}


def report(name: str, year: int, known: datetime, *, revision: int = 0, **values: str) -> list[AvailableFilingFact]:
    """Revenue 1000, profit 120, equity 600, free cash 120 and 100 shares, unless changed by the name of the concept."""
    facts = full_year(date(year, 12, 31), known, fid=f"{name}{year}r{revision}", instrument=name, revision=revision)
    return [replace(item, fact=replace(item.fact, as_reported_value=D(values[item.fact.concept]))) if item.fact.concept in values else item
            for item in facts if values.get(item.fact.concept) != "none"]


def company(calendar: SessionCalendarV1, name: str, facts: list[AvailableFilingFact], prices: Any = "10", **changes: Any) -> CompanyV1:
    if isinstance(prices, str):
        prices = [price(calendar, index, prices, prices) for index in range(len(calendar.sessions))]
    item = CompanyV1(name, name, calendar.sessions[0][0], tuple(prices), (), tuple(facts))
    actions = tuple(replace(one, instrument_id=name) for one in changes.pop("actions", ()))
    return replace(item, actions=actions, **changes)


def panel(calendar: SessionCalendarV1, *companies: CompanyV1, chosen: str = CHOSEN_AS_KNOWN_THEN) -> CompanyPanelV1:
    return company_panel_v1(calendar, companies, chosen=chosen, currency="USD", known_at=KNOWN)


def held(where: CompanyPanelV1, **changes: Any) -> list[str]:
    """The companies held after every decision, joined."""
    names = [item.name for item in where.companies]
    decided = decide_investments_v1(where, parse_investment_strategy_v1(rules(**changes)))
    return ["".join(names[market] for market in decided[slot].held) for slot in sorted(decided)]


DAYS = weekdays(110)  # January to the end of May 2024
EARLY = datetime(2024, 1, 10, tzinfo=UTC)


class KnowledgeTests(unittest.TestCase):
    def test_decisions_are_made_at_the_end_of_a_month(self) -> None:
        where = panel(DAYS, company(DAYS, "A", []), company(DAYS, "B", []))
        days = [where.panel.slots[slot].date().isoformat() for slot in decision_slots_v1(where.panel, 1)]
        self.assertEqual(days, ["2024-01-31", "2024-02-29", "2024-03-29", "2024-04-30"])
        self.assertEqual([where.panel.slots[slot].month for slot in decision_slots_v1(where.panel, 3)], [3])
        self.assertEqual(decision_slots_v1(where.panel, 12), [])
        self.assertEqual(len(decision_slots_v1(where.panel, 1, start=30, stop=70)), 2)
        self.assertEqual(decision_slots_v1(where.panel, 1, stop=23), [])  # nothing could be bought after the last session
        self.assertEqual(decision_slots_v1(where.panel, 1, stop=24), [22])

    def test_a_report_counts_from_the_day_it_was_known(self) -> None:
        a = report("A", 2023, EARLY)
        b = report("B", 2023, datetime(2024, 3, 15, tzinfo=UTC), NetIncomeLoss="500")  # the same year, filed two months later
        where = panel(DAYS, company(DAYS, "A", a), company(DAYS, "B", b), company(DAYS, "C", report("C", 2023, EARLY, NetIncomeLoss="1")))
        self.assertEqual(held(where), ["A", "A", "B", "B"])
        # Known one second after the close of the decision is too late.
        close = DAYS.sessions[22][1]
        for known, first in ((close, "B"), (close + timedelta(seconds=1), "A")):
            b = report("B", 2023, known, NetIncomeLoss="500")
            where = panel(DAYS, company(DAYS, "A", a), company(DAYS, "B", b), company(DAYS, "C", report("C", 2023, EARLY, NetIncomeLoss="1")))
            self.assertEqual(held(where)[0], first)

    def test_a_correction_changes_nothing_before_it(self) -> None:
        wrong = report("A", 2023, EARLY, NetIncomeLoss="500")
        right = report("A", 2023, datetime(2024, 3, 15, tzinfo=UTC), revision=1, NetIncomeLoss="-50")
        where = panel(DAYS, company(DAYS, "A", wrong + right), company(DAYS, "B", report("B", 2023, EARLY)))
        for figure in ("earnings_yield", "net_margin"):
            self.assertEqual(held(where, rank_by=[best(figure)]), ["A", "A", "B", "B"])

    def test_what_the_platform_had_not_learned_is_not_used(self) -> None:
        late = [replace(item, filing=replace(item.filing, ingested_at=KNOWN + timedelta(days=1))) for item in report("A", 2023, EARLY)]
        where = panel(DAYS, company(DAYS, "A", late), company(DAYS, "B", report("B", 2023, EARLY)))
        self.assertEqual(held(where), [""] * 4)  # one company with figures is fewer than two
        older = report("A", 2022, EARLY, NetIncomeLoss="900")
        where = panel(DAYS, company(DAYS, "A", older + late), company(DAYS, "B", report("B", 2023, EARLY)))
        self.assertEqual(held(where, oldest_report_days="900"), ["A"] * 4)

    def test_only_annual_reports_count(self) -> None:
        other = [replace(item, filing=replace(item.filing, form_type="8-K")) for item in report("A", 2023, EARLY)]
        where = panel(DAYS, company(DAYS, "A", report("A", 2022, EARLY, NetIncomeLoss="900") + other), company(DAYS, "B", report("B", 2023, EARLY)))
        self.assertEqual(held(where, oldest_report_days="900"), ["A"] * 4)

    def test_an_old_report_is_not_used(self) -> None:
        facts = [report(name, 2023, EARLY) for name in "AB"]
        where = panel(DAYS, *(company(DAYS, name, item) for name, item in zip("AB", facts, strict=True)))
        self.assertEqual(held(where, oldest_report_days="60"), ["A", "A", "", ""])  # 31 December to 29 February are 60 days

    def test_the_newest_report_replaces_the_one_before(self) -> None:
        old = report("A", 2022, EARLY, NetIncomeLoss="900")
        where = panel(DAYS, company(DAYS, "A", old + report("A", 2023, datetime(2024, 2, 10, tzinfo=UTC), NetIncomeLoss="1")),
                      company(DAYS, "B", report("B", 2023, EARLY)))
        self.assertEqual(held(where), ["A", "B", "B", "B"])

    def test_nothing_later_changes_a_decision(self) -> None:
        rng = random.Random(5)
        long, companies = weekdays(300), []
        for name in "ABCDEF":
            last, prices = 20.0, []
            for index in range(300):
                last *= 1 + rng.gauss(0, 0.03)
                prices.append(price(long, index, f"{last:.2f}", f"{last * (1 + rng.gauss(0, 0.01)):.2f}"))
            facts = [item for year in (2022, 2023) for item in report(
                name, year, datetime(year + 1, 1, 5, tzinfo=UTC) + timedelta(days=rng.randrange(120)), NetIncomeLoss=str(rng.randrange(-50, 300)))]
            companies.append(company(long, name, facts, prices))
        strategy = parse_investment_strategy_v1(rules(count="2", keep="3", rank_by=[best("earnings_yield"), best("price_change", "lowest", "20")]))
        full, cut = decide_investments_v1(panel(long, *companies), strategy), SessionCalendarV1(long.sessions[:180])
        self.assertGreater(len({item.held for item in full.values()}), 5)
        for changed in (
            [replace(item, prices=item.prices[:180], facts=tuple(f for f in item.facts if f.filing.research_available_at <= cut.sessions[-1][1]))
             for item in companies],
            [replace(item, prices=item.prices[:180]) for item in companies],  # filings from the future are there but must not be read
        ):
            decided = decide_investments_v1(panel(cut, *changed), strategy)
            self.assertEqual(decided, {slot: item for slot, item in full.items() if slot < 179})
            self.assertGreater(len(decided), 6)


class FigureTests(unittest.TestCase):
    def values(self, where: CompanyPanelV1, figure: str, op: str, limit: str) -> list[str]:
        return held(where, rank_by=[best("gross_margin")], conditions=[only(figure, op, limit)], count="2", keep="2")

    def test_figures_per_market_value(self) -> None:
        # 100 shares at 10 are worth 1,000: profit 120, equity 600, revenue 1,000, free cash 180 - 60.
        where = panel(DAYS, *(company(DAYS, name, report(name, 2023, EARLY)) for name in "AB"))
        for figure, value in (("earnings_yield", "0.12"), ("book_to_price", "0.6"), ("sales_to_price", "1"), ("free_cash_flow_yield", "0.12"),
                              ("gross_margin", "0.4"), ("return_on_equity", "0.2"), ("debt_to_equity", "0.5")):
            with self.subTest(figure):
                self.assertEqual(self.values(where, figure, ">", str(D(value) - D("0.00001"))), ["AB"] * 4)
                self.assertEqual(self.values(where, figure, "<", str(D(value) + D("0.00001"))), ["AB"] * 4)
                self.assertEqual(self.values(where, figure, ">", value), [""] * 4)
                self.assertEqual(self.values(where, figure, "<", value), [""] * 4)

    def test_a_split_does_not_make_a_company_cheap(self) -> None:
        split = action(DAYS, 45, SPLIT, "4")  # in March, after the report
        prices = [price(DAYS, index, "10" if index < 45 else "2.5", "10" if index < 45 else "2.5") for index in range(110)]
        b = company(DAYS, "B", report("B", 2023, EARLY, NetIncomeLoss="130"))
        where = panel(DAYS, company(DAYS, "A", report("A", 2023, EARLY), prices, actions=[split]), b)
        self.assertEqual(held(where), ["B"] * 4)
        for op, limit in ((">", "0.1199"), ("<", "0.1201")):  # before and after the split; B has 0.13
            self.assertEqual([names[0] for names in self.values(where, "earnings_yield", op, limit)], ["A"] * 4)
        # A report filed after the split already counts the new shares.
        after = report("A", 2023, datetime(2024, 3, 25, tzinfo=UTC), EntityCommonStockSharesOutstanding="400")
        where = panel(DAYS, company(DAYS, "A", after, prices, actions=[split]), b)
        self.assertEqual(self.values(where, "earnings_yield", ">", "0.1199"), ["", "", "AB", "AB"])
        self.assertEqual(self.values(where, "earnings_yield", "<", "0.1201"), ["", "", "A", "A"])

    def test_a_loss_is_last_and_a_missing_figure_is_not_a_zero(self) -> None:
        where = panel(DAYS, company(DAYS, "A", report("A", 2023, EARLY, NetIncomeLoss="-10")), company(DAYS, "B", report("B", 2023, EARLY, NetIncomeLoss="-5")),
                      company(DAYS, "C", report("C", 2023, EARLY, NetIncomeLoss="none")))
        self.assertEqual(held(where, count="3", keep="3"), ["BA"] * 4)
        self.assertEqual(run_investment_v1(where, parse_investment_strategy_v1(rules()), costs(), capital=CAPITAL).with_figures, D("0.6667"))

    def test_another_currency_is_not_compared_with_the_price(self) -> None:
        euro = [replace(item, fact=replace(item.fact, currency="EUR", unit=item.fact.unit.replace("USD", "EUR"))) if item.fact.currency else item
                for item in report("A", 2023, EARLY)]
        where = panel(DAYS, company(DAYS, "A", euro), *(company(DAYS, name, report(name, 2023, EARLY)) for name in "BC"))
        for figure in ("earnings_yield", "free_cash_flow_yield"):
            self.assertEqual(self.values(where, figure, ">", "0"), ["BC"] * 4)
        self.assertEqual(held(where, rank_by=[best("net_margin")], count="3", keep="3"), ["ABC"] * 4)

    def test_ranks_are_added_and_equal_figures_share_one(self) -> None:
        # Profit and equity: A is first and last, B second twice, C last and first, D in the middle of nothing.
        made = {"A": ("400", "100"), "B": ("300", "500"), "C": ("100", "600"), "D": ("100", "100")}
        where = panel(DAYS, *(company(DAYS, name, report(name, 2023, EARLY, NetIncomeLoss=p, StockholdersEquity=e)) for name, (p, e) in made.items()))
        both = [best("earnings_yield"), best("book_to_price")]
        self.assertEqual(held(where, rank_by=both, count="4", keep="4")[0], "BACD")
        self.assertEqual(held(where, rank_by=[best("earnings_yield", "lowest")], count="4", keep="4")[0], "CDBA")
        self.assertEqual(held(where, rank_by=[best("earnings_yield")], count="4", keep="4")[0], "ABCD")
        # Lowest profit: A and B share places 1 and 2, C has place 3. Highest equity: C, A, B. A has 1.5 + 2, C has 3 + 1.
        made = {"A": ("100", "200"), "B": ("100", "100"), "C": ("200", "300")}
        where = panel(DAYS, *(company(DAYS, name, report(name, 2023, EARLY, NetIncomeLoss=p, StockholdersEquity=e)) for name, (p, e) in made.items()))
        self.assertEqual(held(where, rank_by=[best("earnings_yield", "lowest"), best("book_to_price")], count="3", keep="3")[0], "ACB")

    def test_figures_of_the_price(self) -> None:
        up = [price(DAYS, index, str(100 + index), str(100 + index)) for index in range(110)]
        where = panel(DAYS, company(DAYS, "A", [], "10"), company(DAYS, "B", [], up))
        self.assertEqual(held(where, rank_by=[best("price_change", "highest", "20")]), ["B"] * 4)
        self.assertEqual(held(where, rank_by=[best("price_change", "highest", "30")]), ["", "B", "B", "B"])
        self.assertEqual(held(where, rank_by=[best("price_swings", "lowest", "20")]), ["A"] * 4)

    def test_a_company_is_kept_while_it_ranks_well_enough(self) -> None:
        march = datetime(2024, 3, 15, tzinfo=UTC)
        a, b, c = (report("A", 2023, EARLY, NetIncomeLoss="300"), report("B", 2023, EARLY, NetIncomeLoss="200"),
                   report("C", 2022, EARLY, NetIncomeLoss="100") + report("C", 2023, march, NetIncomeLoss="400"))
        where = panel(DAYS, *(company(DAYS, name, facts) for name, facts in (("A", a), ("B", b), ("C", c))))
        self.assertEqual(held(where), ["A", "A", "C", "C"])
        self.assertEqual(held(where, keep="2"), ["A"] * 4)


class RunTests(unittest.TestCase):
    def test_money_by_hand(self) -> None:
        doubled = [price(DAYS, index, "10", "10") if index < 40 else price(DAYS, index, "15", "15") for index in range(110)]
        where = panel(DAYS, company(DAYS, "A", report("A", 2023, EARLY, NetIncomeLoss="400"), doubled), company(DAYS, "B", report("B", 2023, EARLY)))
        found = run_investment_v1(where, parse_investment_strategy_v1(rules(count="2", keep="2", conditions=[only("earnings_yield", ">", "0.2")])), costs(),
                                  capital=CAPITAL)
        # One of two places is free and stays in cash; half of the money rises by a half.
        self.assertEqual((found.run.account.equity[-1], found.everyone.account.equity[-1]), (D(1250), D(1250)))
        self.assertEqual(found.run.account.trades[0].opened_at, DAYS.sessions[23][0])
        self.assertEqual((found.disappeared, found.with_figures), (0, D(1)))
        self.assertIn(NONE_DISAPPEARED_V1, found.limitations)

    def test_a_delisted_company_is_held_to_the_end(self) -> None:
        gone = [price(DAYS, index, "10", "10") for index in range(50)]
        a = company(DAYS, "A", report("A", 2023, EARLY, NetIncomeLoss="400"), gone, actions=[action(DAYS, 50, END, "1")])
        where = panel(DAYS, a, *(company(DAYS, name, report(name, 2023, EARLY)) for name in "BC"), chosen=CHOSEN_LATER)
        self.assertEqual(held(where), ["A", "A", "B", "B"])
        found = run_investment_v1(where, parse_investment_strategy_v1(rules()), costs(), capital=CAPITAL)
        self.assertEqual((found.run.account.equity[49], found.run.account.equity[50], found.run.account.equity[-1]), (D(1000), D(100), D(100)))
        self.assertAlmostEqual(found.everyone.account.equity[-1], D(700), 9)
        self.assertEqual([len(item.listed) for item in found.decisions.values()], [3, 3, 2, 2])
        self.assertEqual(found.disappeared, 1)
        self.assertNotIn(NONE_DISAPPEARED_V1, found.limitations)
        self.assertIn(SURVIVORS_V1, found.limitations)
        early = run_investment_v1(where, parse_investment_strategy_v1(rules()), costs(), capital=CAPITAL, stop=48)
        self.assertEqual(early.disappeared, 0)  # it ended after this window

    def test_the_payment_is_not_a_price_to_decide_on(self) -> None:
        # The last price is on 28 February, so the payment falls on the day of a decision.
        gone = [price(DAYS, index, "10", "10") for index in range(43)]
        a = company(DAYS, "A", report("A", 2023, EARLY, NetIncomeLoss="400"), gone, actions=[action(DAYS, 43, END, "1")])
        where = panel(DAYS, a, *(company(DAYS, name, report(name, 2023, EARLY)) for name in "BC"))
        self.assertEqual(held(where), ["A", "B", "B", "B"])

    def test_luck(self) -> None:
        rng = random.Random(1)
        long, good, blind = weekdays(520), [], []
        for number, name in enumerate("ABCDEFGHIJ"):
            last, prices = 50.0, []
            for index in range(520):
                last *= 1 + rng.gauss(0.0004 * (number - 4.5), 0.01)
                prices.append(price(long, index, f"{last:.2f}", f"{last:.2f}"))
            for out, profit in ((good, 10 + 20 * number), (blind, 10 + 20 * (number * 3 % 10))):
                facts = [item for year in (2023, 2024) for item in report(name, year, datetime(year + 1, 1, 10, tzinfo=UTC), NetIncomeLoss=str(profit))]
                out.append(company(long, name, facts, prices))
        strategy = parse_investment_strategy_v1(rules(rank_by=[best("net_margin")], count="3", keep="4"))
        chances = [choosing_luck_v1(panel(long, *item), strategy, costs("0.1"), capital=CAPITAL, runs=39, seed=3).chance for item in (good, blind)]
        self.assertLessEqual(chances[0], D("0.05"))
        self.assertGreater(chances[1], D("0.1"))
        with self.assertRaisesRegex(RuleStrategyEngineError, "number_of_runs"):
            choosing_luck_v1(panel(long, *good), strategy, costs(), capital=CAPITAL, runs=18, seed=3)

    def test_figures_are_only_exchanged_among_companies_that_have_them(self) -> None:
        decided = {5: DecisionV1(listed=(0, 1, 2, 3), measured=(0, 2, 3), held=(0, 3))}
        self.assertEqual(targets_v1(decided, 2), {5: {0: D("0.5"), 3: D("0.5")}})
        self.assertEqual(targets_v1(decided, 2, [1, 2, 3, 0]), {5: {2: D("0.5"), 0: D("0.5")}})  # 0 gets 1, which has none, so 2

    def test_refusals(self) -> None:
        a, b = company(DAYS, "A", report("A", 2023, EARLY)), company(DAYS, "B", report("B", 2023, EARLY))
        for companies, code in (((a, replace(b, facts=a.facts)), "records_of_another_company:B"),
                                ((a, replace(b, actions=(action(DAYS, 5, SPLIT, "2"),))), "records_of_another_company:B"), ((a, a), "market_named_twice"),
                                ((a, replace(b, prices=b.prices[:60])), "prices_stop_without_a_reason:B")):
            with self.assertRaisesRegex(RuleStrategyEngineError, code):
                panel(DAYS, *companies)
        with self.assertRaisesRegex(RuleStrategyEngineError, "known_before_the_last_session"):
            company_panel_v1(DAYS, (a, b), chosen=CHOSEN_LATER, currency="USD", known_at=DAYS.sessions[-1][0])
        where = panel(DAYS, a, b)
        with self.assertRaisesRegex(RuleStrategyEngineError, "window_without_a_decision"):
            run_investment_v1(where, parse_investment_strategy_v1(rules(decide_every="year")), costs(), capital=CAPITAL)
        with self.assertRaisesRegex(RuleStrategyEngineError, "window_outside"):
            run_investment_v1(where, parse_investment_strategy_v1(rules()), costs(), capital=CAPITAL, stop=900)


class DeclarationTests(unittest.TestCase):
    def test_refusals(self) -> None:
        for changes, code in (
            ({"schema": "x"}, "schema_unknown"), ({"more": 1}, "fields_do_not_match"), ({"rank_by": []}, "out_of_range"),
            ({"rank_by": [best("luck")]}, "choice_unknown"), ({"rank_by": [best("net_margin", "best")]}, "choice_unknown"),
            ({"rank_by": [best("net_margin", sessions="5")]}, "fields_do_not_match"), ({"rank_by": [best("price_change")]}, "missing_input"),
            ({"rank_by": [best("price_swings", sessions="1")]}, "out_of_range"), ({"rank_by": [best("net_margin"), best("net_margin", "lowest")]}, "named_twice"),
            ({"conditions": [only("net_margin", ">=", "0")]}, "choice_unknown"), ({"conditions": [only("net_margin", ">", "")]}, "missing_input"),
            ({"conditions": [only("net_margin", ">", "0")] * 6}, "out_of_range"), ({"count": "3", "keep": "2"}, "out_of_range"),
            ({"decide_every": "day"}, "choice_unknown"), ({"oldest_report_days": ""}, "missing_input"), ({"minimum_companies": "1"}, "out_of_range"),
            ({"rank_by": ["net_margin"]}, "missing_input"), ({"note": "x" * 2001}, "text_too_long"), ({"conditions": None}, "out_of_range"),
        ):
            with self.subTest(changes), self.assertRaises(RuleStrategyRefused) as refused:
                parse_investment_strategy_v1(rules(**changes))
            self.assertIn(code, [reason.code for reason in refused.exception.reasons])

    def test_identity(self) -> None:
        both, two = [best("net_margin"), best("price_change", "lowest", "20")], [only("net_margin", ">", "0.10"), only("gross_margin", ">", "0")]
        one = parse_investment_strategy_v1(rules(rank_by=both, conditions=two))
        same = parse_investment_strategy_v1(rules(rank_by=both[::-1], conditions=[two[1], only("net_margin", ">", "0.1")], name="Other", note="x"))
        self.assertEqual((one.content_hash, one.document), (same.content_hash, same.document))
        self.assertEqual(parse_investment_strategy_v1({**one.document, "name": "", "note": ""}).content_hash, one.content_hash)
        for change in ({"count": "2", "keep": "2"}, {"keep": "2"}, {"decide_every": "year"}, {"oldest_report_days": "400"}, {"minimum_companies": "3"},
                       {"conditions": two[:1]}, {"rank_by": both[:1]}, {"rank_by": [best("net_margin"), best("price_change", "lowest", "21")]}):
            self.assertNotEqual(parse_investment_strategy_v1(rules(**{"rank_by": both, "conditions": two, **change})).content_hash, one.content_hash)


if __name__ == "__main__":
    unittest.main()
