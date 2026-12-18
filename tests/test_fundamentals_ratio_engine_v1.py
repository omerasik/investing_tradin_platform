"""Tests for the offline SEC fundamentals ratio engine (fictional controlled fixtures)."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.fundamentals import StatementType
from trade_platform.fundamentals_ratio_engine_v1 import (
    CALCULATION_VERSION,
    DurationClassV1,
    FundamentalsRatioError,
    MarketSnapshotV1,
    RatioStatusV1,
    ReasonV1,
    compute_ratio_set_v1,
)
from trade_platform.pit_fundamentals import AvailableFilingFact, FilingFact, FundamentalFiling

IS, BS, CF, OT = (
    StatementType.INCOME_STATEMENT, StatementType.BALANCE_SHEET,
    StatementType.CASH_FLOW, StatementType.OTHER,
)
D = Decimal
INSTR = "FICT.TEST"
END25, END24 = date(2025, 12, 31), date(2024, 12, 31)
AVAIL25 = datetime(2026, 2, 20, 14, 30, tzinfo=UTC)
AVAIL24 = datetime(2025, 2, 20, 14, 30, tzinfo=UTC)
LATE = datetime(2030, 1, 1, tzinfo=UTC)
_counter = [0]


def _uuid() -> UUID:
    _counter[0] += 1
    return UUID(int=_counter[0])


def filing(end: date, avail: datetime, *, fid="F25", form="10-K", revision=0, start=None,
           fy=None, fp="FY", ingest_delay=timedelta(hours=1), instrument=INSTR) -> FundamentalFiling:
    start = start or date(end.year, 1, 1)
    return FundamentalFiling(
        source_id=UUID(int=999), instrument_id=instrument, filing_id=fid, form_type=form, filing_at=avail - timedelta(hours=1),
        accepted_at=avail - timedelta(minutes=30), reporting_period_start=start,
        reporting_period_end=end, fiscal_year=fy or end.year, fiscal_period=fp, revision=revision,
        ingested_at=avail + ingest_delay, provenance_uri="fixture://synthetic", raw_payload_sha256="a" * 64,
        research_available_at=avail, availability_policy_version="fixture-policy-v1",
        filing_record_id=_uuid(),
    )


def fact(f: FundamentalFiling, concept: str, value, st: StatementType, *, ns="us-gaap",
         unit="USD", currency="USD", dims=None) -> AvailableFilingFact:
    return AvailableFilingFact(f, FilingFact(
        filing_record_id=f.filing_record_id, taxonomy_namespace=ns, concept=concept, statement_type=st,
        as_reported_value=D(str(value)), unit=unit, currency=currency, dimensions=dims or {},
        fact_id=_uuid()))


def full_year(end: date, avail: datetime, scale=1, **kw) -> list[AvailableFilingFact]:
    f = filing(end, avail, **kw)
    k = D(scale)
    return [
        fact(f, "Revenues", 1000 * k, IS), fact(f, "GrossProfit", 400 * k, IS),
        fact(f, "OperatingIncomeLoss", 200 * k, IS), fact(f, "NetIncomeLoss", 120 * k, IS),
        fact(f, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
             160 * k, IS),
        fact(f, "IncomeTaxExpenseBenefit", 40 * k, IS), fact(f, "InterestExpense", 20 * k, IS),
        fact(f, "DepreciationDepletionAndAmortization", 50 * k, CF),
        fact(f, "NetCashProvidedByUsedInOperatingActivities", 180 * k, CF),
        fact(f, "PaymentsToAcquirePropertyPlantAndEquipment", 60 * k, CF),
        fact(f, "EarningsPerShareDiluted", "1.20", IS, unit="USD/shares"),
        fact(f, "WeightedAverageNumberOfSharesOutstandingBasic", 100, IS, unit="shares", currency=None),
        fact(f, "AssetsCurrent", 500 * k, BS), fact(f, "LiabilitiesCurrent", 250 * k, BS),
        fact(f, "CashAndCashEquivalentsAtCarryingValue", 100 * k, BS),
        fact(f, "ShortTermInvestments", 50 * k, BS), fact(f, "AccountsReceivableNetCurrent", 75 * k, BS),
        fact(f, "LongTermDebt", 300 * k, BS), fact(f, "StockholdersEquity", 600 * k, BS),
        fact(f, "MinorityInterest", 0, BS), fact(f, "PreferredStockValue", 0, BS),
        fact(f, "EntityCommonStockSharesOutstanding", 100, OT, ns="dei", unit="shares", currency=None),
    ]


def market(price="20", observed=None, admitted=True, currency="USD") -> MarketSnapshotV1:
    return MarketSnapshotV1(D(price), currency, observed or AVAIL25 + timedelta(days=1), "b" * 64, admitted)


def run(facts, *, effective=LATE, known=LATE, cls=DurationClassV1.ANNUAL, end=END25, mkt=None):
    return compute_ratio_set_v1(
        facts, instrument_id=INSTR, period_end=end, duration_class=cls,
        effective_at=effective, known_at=known, market=mkt)


class RatioEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END25, AVAIL25) + full_year(END24, AVAIL24, scale="0.8", fid="F24", fy=2024)

    def test_normal_ratios_exact(self) -> None:
        r = run(self.facts, mkt=market())
        expect = {
            "gross_margin": "0.4", "operating_margin": "0.2", "net_margin": "0.12", "roe": "0.2",
            "current_ratio": "2", "quick_ratio": "0.9", "debt_to_equity": "0.5",
            "interest_coverage": "10", "free_cash_flow": "120", "operating_cash_flow": "180",
            "eps_diluted_reported": "1.2", "eps_basic_calculated": "1.2",
            "revenue_growth_yoy": "0.25", "net_income_growth_yoy": "0.25",
            # NOPAT = 200 * (1 - 40/160) = 150 ; IC = 300 + 600 - 100 = 800
            "roic": "0.1875",
            "pe_ratio": "16.66666667", "ps_ratio": "2", "pb_ratio": "3.33333333",
            # EV = 2000 + 300 + 0 + 0 - 100 = 2200 ; EBITDA = 250
            "ev_ebitda": "8.8",
        }
        for ratio_id, value in expect.items():
            res = r.get(ratio_id)
            self.assertEqual(res.status, RatioStatusV1.AVAILABLE, (ratio_id, res.reasons))
            self.assertEqual(res.value, D(value).quantize(D("1E-8")), ratio_id)
        self.assertEqual(r.calculation_version, CALCULATION_VERSION)

    def test_reproducible_hash_and_input_provenance(self) -> None:
        a, b = run(self.facts, mkt=market()), run(list(reversed(self.facts)), mkt=market())
        self.assertEqual(a.set_hash, b.set_hash)
        res = a.get("roe")
        self.assertEqual({i.line_item for i in res.inputs}, {"NET_INCOME", "EQUITY"})
        for i in res.inputs:
            self.assertEqual(i.reporting_period_end, END25)
            self.assertEqual(i.research_available_at, AVAIL25)
            self.assertTrue(i.fact_ids and i.availability_policy_version and i.raw_payload_sha256)
        self.assertIn("AVAILABILITY_IS_PLATFORM_DERIVED_NOT_SEC_PUBLISHED", res.limitations)
        changed = run(self.facts + [], mkt=market(price="21"))
        self.assertNotEqual(a.set_hash, changed.set_hash)

    def test_published_vs_calculated_origin(self) -> None:
        r = run(self.facts)
        self.assertEqual(r.get("eps_diluted_reported").origin.value, "PUBLISHED")
        self.assertEqual(r.get("eps_basic_calculated").origin.value, "CALCULATED")

    def test_missing_input_is_unavailable(self) -> None:
        facts = [a for a in self.facts if a.fact.concept != "GrossProfit"]
        res = run(facts).get("gross_margin")
        self.assertEqual(res.status, RatioStatusV1.UNAVAILABLE)
        self.assertEqual(res.reasons, (ReasonV1.INPUT_MISSING,))
        self.assertIsNone(res.value)
        self.assertEqual(run(facts).get("net_margin").status, RatioStatusV1.AVAILABLE)

    def _with(self, concept: str, value) -> list[AvailableFilingFact]:
        out = []
        for a in self.facts:
            if a.fact.concept == concept and a.filing.filing_id == "F25":
                a = AvailableFilingFact(a.filing, replace(a.fact, as_reported_value=D(str(value))))
            out.append(a)
        return out

    def test_zero_and_negative_denominators(self) -> None:
        zero = run(self._with("Revenues", 0))
        self.assertEqual(zero.get("gross_margin").reasons, (ReasonV1.ZERO_DENOMINATOR,))
        neg_eq = run(self._with("StockholdersEquity", -5))
        for rid in ("roe", "debt_to_equity"):
            self.assertEqual(neg_eq.get(rid).reasons, (ReasonV1.NON_POSITIVE_DENOMINATOR,), rid)
        self.assertEqual(run(self._with("InterestExpense", 0)).get("interest_coverage").reasons,
                         (ReasonV1.ZERO_DENOMINATOR,))
        self.assertEqual(run(self._with("LiabilitiesCurrent", 0)).get("current_ratio").reasons,
                         (ReasonV1.ZERO_DENOMINATOR,))

    def test_invalid_tax_rate_and_pretax(self) -> None:
        self.assertEqual(run(self._with("IncomeTaxExpenseBenefit", 400)).get("roic").reasons,
                         (ReasonV1.TAX_RATE_INVALID,))
        key = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
        self.assertEqual(run(self._with(key, -1)).get("roic").reasons,
                         (ReasonV1.NON_POSITIVE_DENOMINATOR,))

    def test_negative_prior_base_growth_unavailable(self) -> None:
        facts = [a for a in self.facts if a.filing.filing_id != "F24"] + full_year(
            END24, AVAIL24, scale="-1", fid="F24", fy=2024)
        facts = [
            AvailableFilingFact(a.filing, replace(a.fact, as_reported_value=abs(a.fact.as_reported_value)))
            if a.fact.concept == "Revenues" and a.filing.filing_id == "F24" else a for a in facts]
        self.assertEqual(run(facts).get("revenue_growth_yoy").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(run(facts).get("net_income_growth_yoy").reasons, (ReasonV1.NON_POSITIVE_DENOMINATOR,))

    def test_capex_sign_convention_enforced(self) -> None:
        res = run(self._with("PaymentsToAcquirePropertyPlantAndEquipment", -60)).get("free_cash_flow")
        self.assertEqual(res.reasons, (ReasonV1.SIGN_CONVENTION_VIOLATED,))

    def test_pit_selection_hides_unavailable_and_unknown_filings(self) -> None:
        before = AVAIL25 - timedelta(seconds=1)
        self.assertEqual(run(self.facts, effective=before, known=before).get("gross_margin").reasons,
                         (ReasonV1.INPUT_MISSING,))
        # publicly available but not yet ingested by the platform at known_at
        late_ingest = full_year(END25, AVAIL25, ingest_delay=timedelta(days=400))
        r = run(late_ingest, effective=AVAIL25 + timedelta(days=1), known=AVAIL25 + timedelta(days=2))
        self.assertEqual(r.get("gross_margin").status, RatioStatusV1.UNAVAILABLE)
        ok = run(late_ingest, effective=AVAIL25 + timedelta(days=1), known=AVAIL25 + timedelta(days=500))
        self.assertEqual(ok.get("gross_margin").status, RatioStatusV1.AVAILABLE)
        with self.assertRaises(FundamentalsRatioError):
            run(self.facts, effective=LATE, known=AVAIL25)

    def test_restatement_supersedes_only_after_it_is_available(self) -> None:
        restated_at = AVAIL25 + timedelta(days=90)
        amend = filing(END25, restated_at, fid="F25A", form="10-K/A", revision=1)
        facts = self.facts + [fact(amend, "Revenues", 900, IS)]
        before = run(facts, effective=restated_at - timedelta(seconds=1), known=LATE)
        after = run(facts, effective=restated_at, known=LATE)
        self.assertEqual(before.get("net_margin").value, D("0.12").quantize(D("1E-8")))
        self.assertEqual(after.get("net_margin").value, (D(120) / D(900)).quantize(D("1E-8")))
        self.assertIn("AMENDED_OR_REVISED_FILING_USED", after.get("net_margin").limitations)
        self.assertIn("INPUTS_FROM_MULTIPLE_FILINGS", after.get("net_margin").limitations)
        self.assertEqual(after.get("net_margin").inputs[1].filing_id in {"F25", "F25A"}, True)

    def test_conflicting_equal_rank_facts_unavailable(self) -> None:
        f = filing(END25, AVAIL25, fid="F25")
        dup_same = self.facts + [fact(f, "Revenues", 1000, IS)]
        self.assertEqual(run(dup_same).get("net_margin").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(len(run(dup_same).get("net_margin").inputs[1].fact_ids), 2)
        conflict = self.facts + [fact(f, "Revenues", 1001, IS)]
        self.assertEqual(run(conflict).get("net_margin").reasons, (ReasonV1.CONFLICTING_FACTS,))

    def test_alias_disagreement_is_conflict_not_substitution(self) -> None:
        f = filing(END25, AVAIL25)
        facts = self.facts + [fact(f, "SalesRevenueNet", 999, IS)]
        self.assertEqual(run(facts).get("net_margin").reasons, (ReasonV1.CONFLICTING_FACTS,))
        only_alias = [a for a in self.facts if a.fact.concept != "Revenues"] + [fact(f, "SalesRevenueNet", 1000, IS)]
        res = run(only_alias).get("net_margin")
        self.assertEqual(res.status, RatioStatusV1.AVAILABLE)
        self.assertEqual({i.concept for i in res.inputs}, {"NetIncomeLoss", "SalesRevenueNet"})

    def test_wrong_statement_type_unit_currency_and_dimensions(self) -> None:
        bad_stmt = [AvailableFilingFact(a.filing, replace(a.fact, statement_type=BS))
                    if a.fact.concept == "GrossProfit" else a for a in self.facts]
        self.assertEqual(run(bad_stmt).get("gross_margin").reasons, (ReasonV1.STATEMENT_TYPE_MISMATCH,))
        bad_unit = [AvailableFilingFact(a.filing, replace(a.fact, unit="EUR"))
                    if a.fact.concept == "GrossProfit" else a for a in self.facts]
        self.assertEqual(run(bad_unit).get("gross_margin").reasons, (ReasonV1.UNIT_INVALID,))
        no_cur = [AvailableFilingFact(a.filing, replace(a.fact, currency=None))
                  if a.fact.concept == "GrossProfit" else a for a in self.facts]
        self.assertEqual(run(no_cur).get("gross_margin").reasons, (ReasonV1.CURRENCY_UNKNOWN,))
        eur = [AvailableFilingFact(a.filing, replace(a.fact, unit="EUR", currency="EUR"))
               if a.fact.concept == "GrossProfit" else a for a in self.facts]
        self.assertEqual(run(eur).get("gross_margin").reasons, (ReasonV1.CURRENCY_MISMATCH,))
        segment = [AvailableFilingFact(a.filing, replace(a.fact, dimensions={"segment": "x"}))
                   if a.fact.concept == "Revenues" else a for a in self.facts]
        self.assertEqual(run(segment).get("net_margin").reasons, (ReasonV1.INPUT_MISSING,))

    def test_incompatible_periods(self) -> None:
        ytd = full_year(date(2025, 6, 30), AVAIL25, fid="Q2", form="10-Q", start=date(2025, 1, 1), fp="Q2")
        r = run(ytd, cls=DurationClassV1.QUARTER, end=date(2025, 6, 30))
        self.assertEqual(r.get("net_margin").reasons, (ReasonV1.INPUT_MISSING,))
        self.assertEqual(r.get("current_ratio").status, RatioStatusV1.AVAILABLE)  # instants need no duration
        q = full_year(date(2025, 3, 31), AVAIL25, fid="Q1", form="10-Q", start=date(2025, 1, 1), fp="Q1")
        rq = run(q, cls=DurationClassV1.QUARTER, end=date(2025, 3, 31))
        self.assertEqual(rq.get("net_margin").status, RatioStatusV1.AVAILABLE)
        self.assertEqual(rq.get("roe").reasons, (ReasonV1.ANNUAL_PERIOD_REQUIRED,))
        annual_as_quarter = run(self.facts, cls=DurationClassV1.QUARTER)
        self.assertEqual(annual_as_quarter.get("net_margin").reasons, (ReasonV1.INPUT_MISSING,))

    def test_growth_prior_period_rules(self) -> None:
        only_current = [a for a in self.facts if a.filing.filing_id == "F25"]
        self.assertEqual(run(only_current).get("revenue_growth_yoy").reasons, (ReasonV1.PRIOR_PERIOD_MISSING,))
        wrong_fy = full_year(END24, AVAIL24, fid="F24", fy=2022)
        res = run([a for a in self.facts if a.filing.filing_id == "F25"] + wrong_fy).get("revenue_growth_yoy")
        self.assertEqual(res.reasons, (ReasonV1.PERIOD_INCOMPATIBLE,))
        other_end = full_year(date(2024, 12, 20), AVAIL24, fid="F24b", fy=2024)
        amb = run(self.facts + other_end).get("revenue_growth_yoy")
        self.assertEqual(amb.reasons, (ReasonV1.PRIOR_PERIOD_AMBIGUOUS,))

    def test_prior_restatement_visible_only_when_known(self) -> None:
        restated = AVAIL25 + timedelta(days=30)
        amend = filing(END24, restated, fid="F24A", form="10-K/A", revision=1, fy=2024)
        facts = self.facts + [fact(amend, "Revenues", 500, IS)]
        early = run(facts, effective=restated - timedelta(seconds=1)).get("revenue_growth_yoy").value
        late = run(facts, effective=restated).get("revenue_growth_yoy").value
        self.assertEqual(early, D("0.25").quantize(D("1E-8")))
        self.assertEqual(late, D("1").quantize(D("1E-8")))

    def test_valuation_requires_admitted_pit_market_input(self) -> None:
        none = run(self.facts)
        for rid in ("pe_ratio", "ps_ratio", "pb_ratio", "ev_ebitda"):
            self.assertIn(ReasonV1.MARKET_INPUT_MISSING, none.get(rid).reasons, rid)
        not_adm = run(self.facts, mkt=market(admitted=False))
        self.assertIn(ReasonV1.MARKET_INPUT_NOT_ADMITTED, not_adm.get("pe_ratio").reasons)
        future = run(self.facts, effective=AVAIL25 + timedelta(days=1), mkt=market(observed=AVAIL25 + timedelta(days=5)))
        self.assertIn(ReasonV1.MARKET_INPUT_FROM_THE_FUTURE, future.get("pe_ratio").reasons)
        eur = run(self.facts, mkt=market(currency="EUR"))
        self.assertIn(ReasonV1.CURRENCY_MISMATCH, eur.get("ps_ratio").reasons)
        zero = run(self.facts, mkt=market(price="0"))
        self.assertEqual(zero.get("pe_ratio").status, RatioStatusV1.UNAVAILABLE)

    def test_ev_requires_every_component_and_positive_ebitda(self) -> None:
        facts = [a for a in self.facts if a.fact.concept != "MinorityInterest"]
        res = run(facts, mkt=market()).get("ev_ebitda")
        self.assertEqual(res.reasons, (ReasonV1.EV_COMPONENT_MISSING,))
        self.assertEqual(run(facts, mkt=market()).get("ps_ratio").status, RatioStatusV1.AVAILABLE)
        neg = run(self._with("OperatingIncomeLoss", -100), mkt=market()).get("ev_ebitda")
        self.assertEqual(neg.reasons, (ReasonV1.NON_POSITIVE_DENOMINATOR,))
        neg_eps = run(self._with("EarningsPerShareDiluted", "-1"), mkt=market()).get("pe_ratio")
        self.assertEqual(neg_eps.reasons, (ReasonV1.NON_POSITIVE_DENOMINATOR,))

    def test_request_validation(self) -> None:
        with self.assertRaises(FundamentalsRatioError):
            compute_ratio_set_v1(
                self.facts, instrument_id="OTHER", period_end=END25, duration_class=DurationClassV1.ANNUAL,
                effective_at=LATE, known_at=LATE)
        with self.assertRaises(FundamentalsRatioError):
            compute_ratio_set_v1(
                self.facts, instrument_id=INSTR, period_end=END25, duration_class=DurationClassV1.ANNUAL,
                effective_at=datetime(2030, 1, 1), known_at=LATE)
        with self.assertRaises(FundamentalsRatioError):
            compute_ratio_set_v1(
                self.facts, instrument_id=INSTR, period_end=END25, duration_class=DurationClassV1.ANNUAL,
                effective_at=LATE, known_at=LATE, evidence_ceiling=EvidenceTierV1.T3_PUBLICATION_TIME)

    def test_decimal_only_quantized(self) -> None:
        r = run(self.facts, mkt=market())
        for res in r.results:
            if res.value is not None:
                self.assertIsInstance(res.value, Decimal)
                self.assertEqual(res.value, res.value.quantize(D("1E-8")))


if __name__ == "__main__":
    unittest.main()
