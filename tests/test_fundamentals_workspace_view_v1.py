"""Fundamentals workspace view: reconciliation with the ratio engine, PIT restatement, explicit unavailability."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from decimal import Decimal

from tests.test_fundamentals_ratio_engine_v1 import (
    AVAIL24,
    AVAIL25,
    END24,
    END25,
    INSTR,
    cap,  # noqa: F401  (engine fixtures are reused, not redefined)
    fact,
    filing,
    full_year,
)
from trade_platform.fundamentals import StatementType
from trade_platform.fundamentals_ratio_engine_v1 import (
    RATIOS,
    DurationClassV1,
    compute_ratio_set_v1,
)
from trade_platform.fundamentals_workspace_view_v1 import (
    RATIO_GROUPS,
    FilingEvidenceRowV1,
    build_fundamentals_workspace_v1,
)

AS_OF = AVAIL25 + timedelta(days=30)


def rows(facts):
    seen = {}
    for af in facts:
        seen.setdefault(af.filing.filing_record_id, [af.filing, 0])[1] += 1
    return [FilingEvidenceRowV1(f, n, "fixture-provider", "terms-v1", "auth://fixture") for f, n in seen.values()]


def build(facts, as_of=AS_OF, instrument=INSTR):
    return build_fundamentals_workspace_v1(
        instrument_id=instrument, symbol="FICT", asset_class="EQUITY", synthetic_demo=False,
        as_of=as_of, filings=rows(facts), facts=facts)


class FundamentalsWorkspaceViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END24, AVAIL24, scale=1, fid="F24") + full_year(END25, AVAIL25, scale=2, fid="F25")

    def test_groups_cover_every_engine_ratio_exactly_once(self) -> None:
        grouped = [r for ids in RATIO_GROUPS.values() for r in ids]
        self.assertEqual(sorted(grouped), sorted(r.ratio_id for r in RATIOS))

    def test_ratios_and_line_items_reconcile_with_the_engine(self) -> None:
        view = build(self.facts)
        period = next(p for p in view["periods"]["annual"] if p["period_end"] == END25.isoformat())
        engine = compute_ratio_set_v1(
            self.facts, instrument_id=INSTR, period_end=END25, duration_class=DurationClassV1.ANNUAL,
            effective_at=AS_OF, known_at=AS_OF)
        self.assertEqual(period["set_hash"], engine.set_hash)
        for shown, result in zip(period["ratios"], engine.results, strict=True):
            self.assertEqual(shown["ratio_id"], result.ratio_id)
            self.assertEqual(shown["state"], result.status.value)
            self.assertEqual(shown["result_hash"], result.result_hash)
            self.assertEqual(shown["value"], None if result.value is None else format(result.value, "f"))
        diluted = next(i for i in period["line_items"] if i["line_item"] == "WEIGHTED_SHARES_DILUTED")
        self.assertEqual((diluted["state"], Decimal(diluted["value"]), diluted["unit"]), ("AVAILABLE", Decimal(125), "shares"))
        revenue = next(i for i in period["line_items"] if i["line_item"] == "REVENUE")
        growth = next(r for r in period["ratios"] if r["ratio_id"] == "revenue_growth_yoy")
        self.assertEqual((revenue["state"], revenue["value"]), ("AVAILABLE", "2000"))
        self.assertEqual(growth["value"], "1.00000000")  # 2000 / 1000 - 1, engine arithmetic

    def test_valuation_is_explicitly_unavailable_without_verified_market_evidence(self) -> None:
        view = build(self.facts)
        period = view["periods"]["annual"][0]
        for ratio_id in RATIO_GROUPS["valuation"]:
            ratio = next(r for r in period["ratios"] if r["ratio_id"] == ratio_id)
            self.assertEqual(ratio["state"], "UNAVAILABLE")
            self.assertIn("MARKET_INPUT_MISSING", ratio["reasons"])
            self.assertIsNone(ratio["value"])
        self.assertEqual(view["market"]["state"], "UNAVAILABLE")

    def test_quarterly_period_is_listed_and_annual_only_ratios_are_refused(self) -> None:
        q_filing = filing(date(2025, 3, 31), AVAIL25 - timedelta(days=200), fid="Q1", form="10-Q",
                          start=date(2025, 1, 1), fp="Q1")
        quarter = [fact(q_filing, "Revenues", 300, StatementType.INCOME_STATEMENT)]
        view = build(self.facts + quarter)
        self.assertEqual([p["duration_class"] for p in view["periods"]["quarterly"]], ["QUARTER"])
        roe = next(r for r in view["periods"]["quarterly"][0]["ratios"] if r["ratio_id"] == "roe_annual_ending_equity")
        self.assertIn("ANNUAL_PERIOD_REQUIRED", roe["reasons"])

    def test_restatement_supersedes_only_from_its_own_availability(self) -> None:
        amended = filing(END25, AVAIL25 + timedelta(days=90), fid="F25A", form="10-K/A", revision=1)
        restated = [fact(amended, "Revenues", 2500, StatementType.INCOME_STATEMENT)]
        facts = self.facts + restated
        before = build(facts, as_of=AVAIL25 + timedelta(days=60))
        after = build(facts, as_of=AVAIL25 + timedelta(days=120))

        def revenue(view):
            period = next(p for p in view["periods"]["annual"] if p["period_end"] == END25.isoformat())
            return next(i for i in period["line_items"] if i["line_item"] == "REVENUE")

        self.assertEqual((revenue(before)["value"], revenue(before)["revision"]), ("2000", 0))
        self.assertEqual((revenue(after)["value"], revenue(after)["revision"]), ("2500", 1))
        self.assertTrue(next(p for p in after["periods"]["annual"] if p["period_end"] == END25.isoformat())["restated"])

    def test_filing_ingested_after_as_of_contributes_nothing(self) -> None:
        late = filing(END25, AVAIL25, fid="LATE", ingest_delay=timedelta(days=400))
        facts = [fact(late, "Revenues", 5, StatementType.INCOME_STATEMENT)]
        view = build(facts)  # the filing row is listed by the caller, but the engine's own clocks hide its facts
        revenue = next(i for i in view["periods"]["annual"][0]["line_items"] if i["line_item"] == "REVENUE")
        self.assertEqual((revenue["state"], revenue["reason"], revenue.get("value")), ("UNAVAILABLE", "INPUT_MISSING", None))

    def test_no_filings_is_an_explicit_unavailable_view(self) -> None:
        view = build_fundamentals_workspace_v1(
            instrument_id=INSTR, symbol="F", asset_class="EQUITY", synthetic_demo=False, as_of=AS_OF,
            filings=[], facts=[])
        self.assertEqual((view["state"], view["reason"]), ("UNAVAILABLE", "NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF"))
        self.assertEqual(view["periods"], {"annual": [], "quarterly": []})
        self.assertEqual(view["evidence_classification"], "NO_ADMITTED_FILINGS")

    def test_fixture_provenance_is_classified_not_real(self) -> None:
        view = build(self.facts)
        self.assertEqual(view["evidence_classification"], "FIXTURE_OR_UNVERIFIED")
        self.assertTrue(all(f["source_class"] == "NOT_DECLARED_REAL_SOURCE" for f in view["filings"]))

    def test_missing_input_yields_reason_not_zero(self) -> None:
        only_revenue = [a for a in full_year(END25, AVAIL25) if a.fact.concept == "Revenues"]
        view = build(only_revenue)
        period = view["periods"]["annual"][0]
        margin = next(r for r in period["ratios"] if r["ratio_id"] == "gross_margin")
        self.assertEqual((margin["state"], margin["value"]), ("UNAVAILABLE", None))
        self.assertIn("INPUT_MISSING", margin["reasons"])
        cash = next(i for i in period["line_items"] if i["line_item"] == "CASH")
        self.assertEqual((cash["state"], cash["reason"]), ("UNAVAILABLE", "INPUT_MISSING"))

    def test_view_is_deterministic_and_input_order_independent(self) -> None:
        a = build(self.facts)
        b = build(list(reversed(self.facts)))
        self.assertEqual(a["content_hash"], b["content_hash"])

    def test_naive_as_of_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            build(self.facts, as_of=AS_OF.replace(tzinfo=None))


if __name__ == "__main__":
    unittest.main()
