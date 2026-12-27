"""One declared investment rule from the stored answers to the report: nothing later than the declared days, nothing known too early,
the same days and money for every account, and the same figures as a calculation by hand.

Companies, filings and prices are invented, except the trimmed SEC filings of one company. They prove mechanics only.
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from tests.test_investment_backtest_v1 import best, report, rules
from trade_platform.corporate_actions import CorporateAction, CorporateActionType
from trade_platform.fundamentals_ratio_engine_v1 import (
    DurationClassV1,
    LineItemV1,
    resolve_line_items_v1,
)
from trade_platform.investment_backtest_v1 import CompanyV1
from trade_platform.investment_trial_v1 import (
    NOT_SHOWN,
    TrialDataV1,
    account_view_v1,
    parse_investment_trial_v1,
    run_investment_trial_v1,
)
from trade_platform.massive_eod_v1 import SharePricesV1, ShareV1
from trade_platform.nyse_calendar_v1 import (
    NEW_YORK_V1,
    nyse_open_v1,
    nyse_session_days_v1,
    nyse_sessions_v1,
)
from trade_platform.rule_strategy_engine_v1 import RuleRunV1, RuleStrategyEngineError
from trade_platform.sec_fundamentals_refresh_v1 import (
    ReplayFetcherV1,
    ResponseArchiveV1,
    filed_facts_v1,
    parse_company_list_v1,
    read_company_v1,
    run_refresh_v1,
)
from trade_platform.session_bars_v1 import SessionPriceV1, session_bars_v1

D = Decimal
ROOT = Path(__file__).resolve().parents[1]
FIRST, LAST = date(2024, 12, 24), date(2025, 7, 11)
CALENDAR = nyse_sessions_v1(FIRST, LAST)
KNOWN = datetime(2026, 1, 1, tzinfo=UTC)
OLD = datetime(2024, 2, 1, tzinfo=UTC)
REAL = json.loads((ROOT / "tests/fixtures/sec_edgar_gamestop_2024.json").read_bytes())
CIK = "0001326380"


def declaration(**changes: Any) -> dict[str, Any]:
    strategy = rules(rank_by=[best("earnings_yield")], count="1", keep="1", decide_every="quarter", minimum_companies="2",
                     oldest_report_days="600")
    return {"schema": "investment-trial-v1", "why": "", "known_beforehand": [], "strategy": strategy, "company_list_sha256": "0", "fund": "ALL:ARCX",
            "first": str(FIRST), "last": str(LAST), "splits_from": "2023-01-01", "capital": "1000", "wrong_runs": "19", "seed": "1", "level": "0.05",
            "costs": [{"name": "none", "fee_percent": "0", "half_spread_percent": "0", "slippage_percent": "0"},
                      {"name": "assumed", "fee_percent": "1", "half_spread_percent": "0", "slippage_percent": "0"}], **changes}


def flat(value: str, changes: dict[date, str] | None = None) -> tuple[SessionPriceV1, ...]:
    """The same price all day; from every day of ``changes`` on a new one."""
    out, now = [], D(value)
    for opened, _ in CALENDAR.sessions:
        now = D((changes or {}).get(opened.astimezone(NEW_YORK_V1).date(), now))
        out.append(SessionPriceV1(opened, now, now, now, now, D(1000)))
    return tuple(out)


def firm(name: str, facts: list[Any], prices: tuple[SessionPriceV1, ...], *actions: CorporateAction) -> CompanyV1:
    return CompanyV1(name, name, prices[0].opened, prices, actions, tuple(facts))


def data(*companies: CompanyV1, fund: tuple[SessionPriceV1, ...] | None = None) -> TrialDataV1:
    bars = session_bars_v1(CALENDAR, fund or flat("50"), currency="USD")
    return TrialDataV1(CALENDAR, companies, {"AAA": "Shops"}, "ALL", bars, KNOWN, {"prices": "invented"})


def three(**changes: Any) -> TrialDataV1:
    """AAA earns the most for its price, then BBB. AAA rises from 10 to 11 on 2 June, BBB from 10 to 12 on 1 July."""
    return data(firm("AAA", report("AAA", 2023, OLD, NetIncomeLoss="200"), flat("10", changes.get("a", {date(2025, 6, 2): "11"}))),
                firm("BBB", report("BBB", 2023, OLD, NetIncomeLoss="150"), flat("10", changes.get("b", {date(2025, 7, 1): "12"}))),
                firm("CCC", report("CCC", 2023, OLD, NetIncomeLoss="100"), flat("10")))


def accounts(result: dict[str, Any], scenario: int) -> dict[str, Any]:
    found: dict[str, Any] = result["scenarios"][scenario]["accounts"]
    return found


class DeclarationTests(unittest.TestCase):
    def test_the_shipped_declaration_is_complete_and_fixed(self) -> None:
        raw = json.loads((ROOT / "scripts/investment_trial.json").read_bytes())
        trial = parse_investment_trial_v1(raw)
        self.assertEqual(trial.last, date(2026, 12, 23))
        self.assertEqual(raw["company_list_sha256"], parse_company_list_v1((ROOT / "scripts/sec_companies.json").read_bytes()).sha256)
        self.assertNotEqual(trial.identity, parse_investment_trial_v1({**raw, "seed": "2"}).identity)

    def test_unusable_declarations_are_refused(self) -> None:
        good = declaration()
        for change in ({"level": "0.06"}, {"first": str(LAST)}, {"capital": "0"}, {"wrong_runs": "18"}, {"costs": good["costs"][1:]},
                       {"costs": good["costs"][::-1]}, {"extra": "1"}, {"last": "soon"}):
            with self.subTest(change), self.assertRaises(RuleStrategyEngineError):
                parse_investment_trial_v1({**good, **change})


class TrialTests(unittest.TestCase):
    def run_trial(self, found: TrialDataV1, **changes: Any) -> dict[str, Any]:
        return run_investment_trial_v1(parse_investment_trial_v1(declaration(**changes)), found)

    def test_every_account_agrees_with_a_calculation_by_hand(self) -> None:
        result = self.run_trial(three())
        free = {name: D(row["end_value"]) for name, row in accounts(result, 0).items()}
        # AAA all the time: 1000 * 11/10. Equal parts: 1.1 and 1 and 1 of 333.33 on 30 June, made equal at the open of 1 July at the
        # new price 12, so BBB's rise belongs to the third that was held over the night: 366.67 + 400 + 333.33.
        self.assertEqual(free["strategy"], D(1100))
        self.assertAlmostEqual(free["eligible_equal"], D(1100), 6)
        self.assertEqual(free["fund"], D(1000))
        # One percent in and one percent out: 1000/1.01 buys, 0.99 of the value comes back.
        paid = {name: D(row["end_value"]) for name, row in accounts(result, 1).items()}
        self.assertAlmostEqual(paid["fund"], D(1000) / D("1.01") * D("0.99"), 6)
        self.assertAlmostEqual(paid["strategy"], D(1100) / D("1.01") * D("0.99"), 6)
        self.assertAlmostEqual(D(accounts(result, 1)["strategy"]["trading_cost"]), D(1000) / D("1.01") * D("0.01") * D("2.1"), 6)

    def test_the_accounts_share_their_days_and_the_fund_shows_only_months(self) -> None:
        result = self.run_trial(three())
        row = accounts(result, 0)
        self.assertEqual(result["from"], "2024-12-31")
        self.assertEqual({tuple(day for day, _ in row[name]["values"]) for name in ("strategy", "eligible_equal", "all_equal")},
                         {tuple(str(opened.astimezone(NEW_YORK_V1).date()) for opened, _ in CALENDAR.sessions[4:])})
        self.assertEqual([day for day, _ in row["fund"]["values"]],
                         ["2024-12-31", "2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30", "2025-05-30", "2025-06-30", "2025-07-11"])
        self.assertEqual([month for month, _ in row["fund"]["months"]], [month for month, _ in row["strategy"]["months"]])

    def test_contributions_add_up_to_the_net_return(self) -> None:
        result = self.run_trial(three())
        for kind in ("companies", "industries"):
            total = sum(D(part) for _, part in result["contributions"][kind])
            self.assertAlmostEqual(total, D(accounts(result, 1)["strategy"]["net_return"]), 8)
        self.assertEqual(result["contributions"]["industries"][0][0], "Shops")

    def test_later_prices_and_filings_change_no_earlier_decision(self) -> None:
        plain = self.run_trial(three())
        moved = three(a={date(2025, 4, 1): "6", date(2025, 6, 2): "4"}, b={date(2025, 4, 1): "16"})
        better = report("CCC", 2024, datetime(2025, 4, 2, tzinfo=UTC), NetIncomeLoss="900")
        moved = replace(moved, companies=(*moved.companies[:2], replace(moved.companies[2], facts=(*moved.companies[2].facts, *better))))
        changed = self.run_trial(moved)
        self.assertEqual([row["decided_at"][:10] for row in plain["decisions"]], ["2024-12-31", "2025-03-31", "2025-06-30"])
        for before, after in zip(plain["decisions"][:2], changed["decisions"][:2], strict=True):
            self.assertEqual({**before, "parts_before_the_next": 0}, {**after, "parts_before_the_next": 0})
        self.assertEqual(changed["decisions"][2]["held"], ["CCC"])
        self.assertEqual(changed["decisions"][2]["companies"][2]["report"]["accession"], "CCC2024r0")
        self.assertEqual(plain["scenarios"][0]["accounts"]["strategy"]["values"][:60], changed["scenarios"][0]["accounts"]["strategy"]["values"][:60])

    def test_a_correction_counts_from_its_own_day(self) -> None:
        found = three()
        corrected = report("AAA", 2023, datetime(2025, 5, 1, tzinfo=UTC), revision=1, NetIncomeLoss="20")
        found = replace(found, companies=(replace(found.companies[0], facts=(*found.companies[0].facts, *corrected)), *found.companies[1:]))
        self.assertEqual([row["held"] for row in self.run_trial(found)["decisions"]], [["AAA"], ["AAA"], ["BBB"]])

    def test_a_company_without_a_figure_takes_no_part_and_the_record_says_why(self) -> None:
        found = three()
        poor = report("AAA", 2023, OLD, NetIncomeLoss="none")
        result = self.run_trial(replace(found, companies=(replace(found.companies[0], facts=tuple(poor)), *found.companies[1:])))
        row = result["decisions"][0]["companies"][0]
        self.assertEqual((row["company"], row["held"], row["missing"], row["figures"]), ("AAA", False, ["earnings_yield"], {}))
        self.assertEqual(result["decisions"][0]["held"], ["BBB"])
        # BBB and CCC only: AAA's rise is not in the equal parts of the companies that could be chosen, but in those of all.
        ends = {name: D(item["end_value"]) for name, item in accounts(result, 0).items()}
        self.assertAlmostEqual(ends["eligible_equal"], D(1100), 6)
        self.assertGreater(ends["all_equal"], ends["strategy"] - D(200))

    def test_a_split_and_a_dividend_neither_make_nor_lose_money(self) -> None:
        def action(kind: CorporateActionType, day: date, **more: Any) -> CorporateAction:
            at = datetime(day.year, day.month, day.day, 9, 30, tzinfo=NEW_YORK_V1)
            return CorporateAction("AAA", kind, at, at, at + timedelta(days=1), "test", f"{kind}{day}", **more)

        found = three()
        halved = flat("10", {date(2025, 3, 3): "5", date(2025, 5, 1): "4", date(2025, 6, 2): "4.4"})
        changed = replace(found.companies[0], prices=halved, actions=(
            action(CorporateActionType.SPLIT, date(2025, 3, 3), ratio=D(2)),
            action(CorporateActionType.CASH_DIVIDEND, date(2025, 5, 1), amount_per_share=D(1), currency="USD")))
        same = self.run_trial(replace(found, companies=(changed, *found.companies[1:])))
        self.assertAlmostEqual(D(accounts(same, 0)["strategy"]["end_value"]), D(1100), 6)
        # Earnings yield on the day after the split: twice the shares at half the price is the same company.
        self.assertEqual(same["decisions"][1]["companies"][0]["figures"], self.run_trial(found)["decisions"][1]["companies"][0]["figures"])

    def test_the_verdict_needs_luck_beaten_and_every_simple_account_beaten(self) -> None:
        result = self.run_trial(three())
        self.assertEqual(result["verdict"], NOT_SHOWN)
        self.assertIn("CHOICE_NOT_BETTER_THAN_LUCK", result["reasons"])
        rich = self.run_trial(replace(three(), fund=session_bars_v1(CALENDAR, flat("50", {date(2025, 3, 3): "80"}), currency="USD")))
        self.assertIn("NOT_BETTER_THAN_THE_SIMPLE_ACCOUNTS", rich["reasons"])

    def test_the_same_input_gives_the_same_report(self) -> None:
        self.assertEqual(self.run_trial(three())["content_hash"], self.run_trial(three())["content_hash"])

    def test_another_period_than_the_declared_one_is_refused(self) -> None:
        with self.assertRaisesRegex(RuleStrategyEngineError, "calendar_is_not_the_declared_period"):
            self.run_trial(three(), last=str(LAST - timedelta(days=1)))


    def test_a_split_before_the_prices_fits_an_older_number_of_shares(self) -> None:
        at = datetime(2024, 6, 10, 9, 30, tzinfo=NEW_YORK_V1)
        split = CorporateAction("AAA", CorporateActionType.SPLIT, at, at, at + timedelta(days=1), "test", "s", ratio=D(10))
        plain, found = self.run_trial(three()), three()
        known = self.run_trial(replace(found, companies=(replace(found.companies[0], actions=(split,)), *found.companies[1:])))
        before, after = (D(item["decisions"][0]["companies"][0]["figures"]["earnings_yield"]) for item in (plain, known))
        self.assertEqual(before, after * 10)
        self.assertEqual((plain["decisions"][0]["held"], known["decisions"][0]["held"]), (["AAA"], ["BBB"]))

    def test_a_missing_split_is_refused(self) -> None:
        found = three()
        later = report("AAA", 2024, datetime(2025, 2, 3, tzinfo=UTC), NetIncomeLoss="200", CommonStockSharesOutstanding="1000")
        jumped = replace(found, companies=(replace(found.companies[0], facts=(*found.companies[0].facts, *later)), *found.companies[1:]))
        with self.assertRaisesRegex(RuleStrategyEngineError, "number_of_shares_jumps_without_a_split:AAA"):
            self.run_trial(jumped)
        with self.assertRaisesRegex(RuleStrategyEngineError, "splits_do_not_reach_back"):
            self.run_trial(found, splits_from="2024-01-01")

    def test_the_figures_in_the_record_give_no_exact_price_away(self) -> None:
        shown = [value for item in self.run_trial(three(a={date(2025, 1, 2): "10.37"}))["decisions"]
                 for row in item["companies"] for value in row["figures"].values()]
        self.assertTrue(all(len(value.replace(".", "").strip("0")) <= 2 for value in shown), shown)


class AccountTests(unittest.TestCase):
    def test_the_deepest_fall_and_its_recovery(self) -> None:
        sessions = CALENDAR.sessions[:6]
        values = tuple(D(value) for value in ("100", "120", "90", "100", "120", "110"))
        run = RuleRunV1("x", D(100), tuple(closed.astimezone(UTC) for _, closed in sessions), values, (1,) * 6, (), 0, 0, False, D(200),
                        D(252), sessions[0][0].astimezone(UTC))
        view = account_view_v1(run, every_day=True)
        self.assertEqual(view["deepest_fall"], {"part": "0.2500000000", "from": "2024-12-26", "lowest": "2024-12-27", "made_good": "2024-12-31",
                                                "days_until_made_good": 5})
        self.assertEqual(view["months"], [["2024-12", "0.2000000000"], ["2025-01", "-0.0833333333"]])


class FiledFactsTests(unittest.TestCase):
    """The way without a database chooses, dates and numbers the filings as the store does."""

    def test_amendments_keep_their_order_and_their_own_day(self) -> None:
        index, facts = f"https://data.sec.gov/submissions/CIK{CIK}.json", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json"
        listed = parse_company_list_v1(json.dumps({"schema": "sec-company-list-v1", "min_filing_date": "2024-01-01", "companies": [
            {"symbol": "GME", "venue": "XNYS", "cik": CIK, "listing_date": "2002-02-13"}]}).encode())
        answers = {index: copy.deepcopy(REAL["submissions"]), facts: copy.deepcopy(REAL["companyfacts"])}
        with tempfile.TemporaryDirectory() as folder:
            archive = ResponseArchiveV1(Path(folder))
            row = {"responses": {url: archive.put(json.dumps(answer).encode()) for url, answer in answers.items()}}
            fetcher = ReplayFetcherV1({"schema": "sec-fundamentals-refresh-receipt-v1", "companies": [row]}, archive)
            evidence = read_company_v1(listed.companies[0], listed.min_filing_date, fetcher)
            found, left_out = filed_facts_v1(listed.companies[0], evidence, instrument_id="GME", known_at=KNOWN)
            planned = run_refresh_v1(listed, fetcher)["companies"][0]
        filings = {item.filing.filing_id: item.filing for item in found}
        self.assertEqual(len(filings), planned["would_store"])
        self.assertEqual({name for name, _ in left_out}, {item["accession"] for item in planned["not_stored"]})
        for filing in filings.values():
            self.assertGreaterEqual(filing.research_available_at, filing.accepted_at)
            self.assertLess(filing.research_available_at - filing.accepted_at, timedelta(days=5))
            earlier = [other for other in filings.values() if (other.form_type, other.reporting_period_end) == (
                filing.form_type, filing.reporting_period_end) and other.accepted_at < filing.accepted_at]
            self.assertEqual(filing.revision, len(earlier))
        annual = next(item for item in filings.values() if item.form_type == "10-K")
        self.assertTrue(any(line.line_item is LineItemV1.REVENUE and line.resolved is not None for line in resolve_line_items_v1(
            [item for item in found if item.filing.filing_id == annual.filing_id], instrument_id="GME", period_end=annual.reporting_period_end,
            duration_class=DurationClassV1.ANNUAL, effective_at=annual.research_available_at, known_at=KNOWN)))


class ScriptTests(unittest.TestCase):
    def test_only_a_gap_before_the_declared_period_is_accepted(self) -> None:
        spec = importlib.util.spec_from_file_location("investment_trial_script", ROOT / "scripts/investment_trial.py")
        assert spec is not None and spec.loader is not None
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        days = nyse_session_days_v1(date(2024, 12, 24), date(2024, 12, 31))
        prices = tuple(SessionPriceV1(nyse_open_v1(day), D(1), D(1), D(1), D(1), D(1)) for day in days[1:])
        share = SharePricesV1(ShareV1("AAA", "XNAS", None), "F", "USD", days[0], days[-1], prices, (), (), (days[0],), KNOWN)
        self.assertEqual(script.prices_from(share, days[1]), prices)
        self.assertEqual(script.prices_from(share, days[2]), prices[1:])
        for first, missing in ((days[0], (days[0],)), (days[1], (days[0], days[3]))):
            with self.assertRaisesRegex(RuleStrategyEngineError, "sessions_missing_in_the_declared_period"):
                script.prices_from(replace(share, missing=missing), first)

    def test_nothing_is_overwritten_and_missing_answers_are_named(self) -> None:
        spec = importlib.util.spec_from_file_location("investment_trial_script", ROOT / "scripts/investment_trial.py")
        assert spec is not None and spec.loader is not None
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)

        def told(*arguments: str) -> tuple[int, dict[str, Any]]:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = script.main(list(arguments))
            return code, json.loads(out.getvalue())

        self.assertEqual(told("identity")[0], 0)
        self.assertEqual(told("run")[1]["error"], "name_the_prices_the_filings_their_receipt_and_the_report")
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            asked = ["run", "--prices", str(place / "p"), "--filings", str(place / "f"), "--filings-receipt", str(place / "r"), "--report"]
            self.assertEqual(told(*asked, str(place / "new"))[1], {"status": "REFUSED", "error": "no_receipt"})
            (place / "old").write_text("kept")
            self.assertEqual(told(*asked, str(place / "old"))[1]["error"], "report_exists")
            self.assertEqual((place / "old").read_text(), "kept")


if __name__ == "__main__":
    unittest.main()
