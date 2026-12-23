"""Tests for the offline SEC fundamentals ratio engine (fictional controlled fixtures)."""

from __future__ import annotations

import hashlib
import random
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
    MarketAdmissionPolicyV1,
    MarketEvidenceRegistryV1,
    MarketObservationV1,
    RatioStatusV1,
    ReasonV1,
    compute_ratio_set_v1,
)
from trade_platform.pit_fundamentals import AvailableFilingFact, FilingFact, FundamentalFiling
from trade_platform.provider_capability_v1 import (
    AdjustmentV1,
    BillingV1,
    CoverageV1,
    EvidenceRefV1,
    ProviderCapabilityV1,
    QuotaV1,
    RightStateV1,
    RightsV1,
    SemanticsOriginV1,
    SemanticsV1,
    TimestampConventionV1,
    TriStateV1,
)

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
        fact(f, "WeightedAverageNumberOfDilutedSharesOutstanding", 125, IS, unit="shares", currency=None),
        fact(f, "AssetsCurrent", 500 * k, BS), fact(f, "LiabilitiesCurrent", 250 * k, BS),
        fact(f, "CashAndCashEquivalentsAtCarryingValue", 100 * k, BS),
        fact(f, "ShortTermInvestments", 50 * k, BS), fact(f, "AccountsReceivableNetCurrent", 75 * k, BS),
        fact(f, "LongTermDebt", 300 * k, BS), fact(f, "StockholdersEquity", 600 * k, BS),
        fact(f, "ShortTermBorrowings", 20 * k, BS), fact(f, "FinanceLeaseLiability", 10 * k, BS),
        fact(f, "MinorityInterest", 0, BS), fact(f, "PreferredStockValue", 0, BS),
        fact(f, "EntityCommonStockSharesOutstanding", 100, OT, ns="dei", unit="shares", currency=None),
    ]


EFF_M = AVAIL25 + timedelta(days=2)
KNOWN_M = AVAIL25 + timedelta(days=3)
EVIDENCE = EvidenceRefV1("https://example.invalid/terms", AVAIL25 - timedelta(days=30), "c" * 64)


def cap(**over) -> ProviderCapabilityV1:
    base = ProviderCapabilityV1(
        provider_id="fictional-provider", endpoint_id="daily-bars", schema_id="ohlcv-1d",
        coverage=CoverageV1(("equity",), date(2010, 1, 1), 900), plan_required="free",
        billing=BillingV1.FREE, quota=QuotaV1("request", per_minute=5, per_day=25),
        rights=RightsV1(RightStateV1.ALLOWED, RightStateV1.ALLOWED, RightStateV1.DENIED,
                        RightStateV1.ALLOWED, TriStateV1.NO),
        semantics=SemanticsV1(AdjustmentV1.RAW, TimestampConventionV1.BAR_CLOSE, "USD", "XNAS",
                              SemanticsOriginV1.PUBLISHED),
        evidence=EVIDENCE, evidence_tier_ceiling="T1_RETROSPECTIVE")
    return replace(base, **over)


PAYLOADS = (b"payload-default", b"payload-a", b"payload-b")
REGISTRY = MarketEvidenceRegistryV1.of(PAYLOADS)


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def market(price="20", observed=None, ingested=None, instrument=INSTR, currency="USD",
           adjustment=AdjustmentV1.RAW, raw=None, provider="fictional-provider",
           endpoint="daily-bars", dataset="ohlcv-1d", content=None) -> MarketObservationV1:
    observed = observed or AVAIL25 + timedelta(days=1)
    o = MarketObservationV1(
        instrument, provider, endpoint, dataset, D(price), currency, adjustment, observed,
        ingested or observed + timedelta(hours=1), raw or sha(b"payload-default"), "0" * 64)
    return replace(o, content_sha256=content or o.expected_content_sha256())


def run(facts, *, effective=None, known=None, cls=DurationClassV1.ANNUAL, end=END25, mkt=None,
        capability=None, policy=None, registry=REGISTRY, asset_class="equity"):
    effective = effective or (EFF_M if mkt is not None else LATE)
    known = known or (KNOWN_M if mkt is not None else LATE)
    extra = {} if policy is None else {"market_policy": policy}
    return compute_ratio_set_v1(
        facts, instrument_id=INSTR, period_end=end, duration_class=cls,
        effective_at=effective, known_at=known, market_observation=mkt,
        market_capability=capability if capability is not None else (cap() if mkt is not None else None),
        market_asset_class=asset_class, market_registry=registry, **extra)


class RatioEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END25, AVAIL25) + full_year(END24, AVAIL24, scale="0.8", fid="F24", fy=2024)

    def test_normal_ratios_exact(self) -> None:
        r = run(self.facts, mkt=market())
        expect = {
            "gross_margin": "0.4", "operating_margin": "0.2", "net_margin": "0.12", "roe_annual_ending_equity": "0.2",
            "current_ratio": "2", "quick_ratio": "0.9", "long_term_debt_to_equity": "0.5",
            "interest_coverage": "10", "free_cash_flow": "120", "operating_cash_flow": "180",
            "eps_diluted_reported": "1.2", "net_income_per_basic_share_calculated": "1.2",
            "revenue_growth_yoy": "0.25", "net_income_growth_yoy": "0.25",
            # NOPAT = 200 * (1 - 40/160) = 150 ; IC = (300+20+10) + 600 - 100 = 830
            "roic_annual_ending_capital": "0.18072289156626506",
            "pe_annual": "16.66666667", "ps_annual": "2", "pb_annual": "3.33333333",
            # EV = 2000 + 330 + 0 + 0 - 100 = 2230 ; EBITDA = 250
            "ev_ebitda_annual": "8.92",
        }
        for ratio_id, value in expect.items():
            res = r.get(ratio_id)
            self.assertEqual(res.status, RatioStatusV1.AVAILABLE, (ratio_id, res.reasons))
            self.assertEqual(res.value, D(value).quantize(D("1E-8")), ratio_id)
        self.assertEqual(r.calculation_version, CALCULATION_VERSION)

    def test_reproducible_hash_and_input_provenance(self) -> None:
        a, b = run(self.facts, mkt=market()), run(list(reversed(self.facts)), mkt=market())
        self.assertEqual(a.set_hash, b.set_hash)
        res = a.get("roe_annual_ending_equity")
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
        self.assertEqual(r.get("net_income_per_basic_share_calculated").origin.value, "CALCULATED")

    def test_missing_input_is_unavailable(self) -> None:
        facts = [a for a in self.facts if a.fact.concept != "GrossProfit"]
        res = run(facts).get("gross_margin")
        self.assertEqual(res.status, RatioStatusV1.UNAVAILABLE)
        self.assertEqual(res.reasons, (ReasonV1.INPUT_MISSING,))
        self.assertIsNone(res.value)
        self.assertEqual(run(facts).get("net_margin").status, RatioStatusV1.AVAILABLE)

    def _replaced(self, gone: str, *added: tuple[str, object, StatementType]) -> list[AvailableFilingFact]:
        """The FY25 filing without ``gone`` and with ``added`` facts of the same filing."""
        f = next(a.filing for a in self.facts if a.filing.filing_id == "F25")
        return [a for a in self.facts if a.fact.concept != gone] + [fact(f, c, v, st) for c, v, st in added]

    def test_same_meaning_names_are_aliases(self) -> None:
        interest = run(self._replaced("InterestExpense", ("InterestExpenseNonoperating", 20, IS)))
        self.assertEqual(interest.get("interest_coverage").value, D("10.00000000"))
        quick = run(self._replaced("ShortTermInvestments", ("MarketableSecuritiesCurrent", 50, BS)))
        self.assertEqual(quick.get("quick_ratio").value, D("0.90000000"))
        both = run(self._replaced("none", ("InterestExpenseNonoperating", 21, IS)))
        self.assertEqual(both.get("interest_coverage").reasons, (ReasonV1.CONFLICTING_FACTS,))

    def test_name_stored_before_it_was_mapped_does_not_void_the_mapped_one(self) -> None:
        for value in (20, 21):  # untyped, so it can neither agree nor conflict
            old = run(self._replaced("none", ("InterestExpenseNonoperating", value, OT))).get("interest_coverage")
            self.assertEqual((old.value, len(old.inputs)), (D("10.00000000"), 2))
        alone = run(self._replaced("InterestExpense", ("InterestExpenseNonoperating", 20, OT)))
        self.assertEqual(alone.get("interest_coverage").reasons, (ReasonV1.STATEMENT_TYPE_MISMATCH,))
        wrong = run(self._replaced("none", ("InterestExpenseNonoperating", 20, BS)))
        self.assertEqual(wrong.get("interest_coverage").reasons, (ReasonV1.STATEMENT_TYPE_MISMATCH,))

    def test_substitutes_are_calculated_from_reported_parts_and_disclosed(self) -> None:
        cases = (
            ("GrossProfit", (("CostOfRevenue", 700, IS),), "gross_margin", "0.30000000",
             "GROSS_PROFIT_CALCULATED_AS_REVENUE_MINUS_COST_OF_REVENUE"),
            ("LongTermDebt", (("LongTermDebtNoncurrent", 250, BS), ("LongTermDebtCurrent", 80, BS)),
             "long_term_debt_to_equity", "0.55000000", "LONG_TERM_DEBT_CALCULATED_AS_NONCURRENT_PLUS_CURRENT_PORTION"),
            ("PaymentsToAcquirePropertyPlantAndEquipment", (("PaymentsToAcquireProductiveAssets", 70, CF),),
             "free_cash_flow", "110.00000000", "CAPEX_INCLUDES_SOFTWARE_AND_OTHER_INTANGIBLE_ASSETS"),
        )
        for gone, added, ratio, value, code in cases:
            with self.subTest(ratio):
                result = run(self._replaced(gone, *added)).get(ratio)
                self.assertEqual((result.value, code in result.limitations), (D(value), True))
                self.assertLessEqual({c for c, _, _ in added}, {i.concept for i in result.inputs})
                # what the filer reports itself always wins, whatever the parts say
                reported = run(self._replaced("none", *added)).get(ratio)
                self.assertEqual(reported.value, run(self.facts).get(ratio).value)
                self.assertNotIn(code, reported.limitations)

    def test_substitute_needs_every_part_and_never_hides_a_conflict(self) -> None:
        half = run(self._replaced("LongTermDebt", ("LongTermDebtNoncurrent", 250, BS))).get("long_term_debt_to_equity")
        self.assertEqual((half.value, half.reasons), (None, (ReasonV1.INPUT_MISSING,)))
        self.assertNotIn("LONG_TERM_DEBT_CALCULATED_AS_NONCURRENT_PLUS_CURRENT_PORTION", half.limitations)
        split = run(self._replaced("GrossProfit", ("CostOfRevenue", 700, IS), ("CostOfGoodsAndServicesSold", 600, IS)))
        self.assertEqual(split.get("gross_margin").reasons, (ReasonV1.CONFLICTING_FACTS,))
        disputed = run(self._replaced("none", ("GrossProfit", 401, IS), ("CostOfRevenue", 600, IS)))
        self.assertEqual(disputed.get("gross_margin").reasons, (ReasonV1.CONFLICTING_FACTS,))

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
        for rid in ("roe_annual_ending_equity", "long_term_debt_to_equity"):
            self.assertEqual(neg_eq.get(rid).reasons, (ReasonV1.NON_POSITIVE_DENOMINATOR,), rid)
        self.assertEqual(run(self._with("InterestExpense", 0)).get("interest_coverage").reasons,
                         (ReasonV1.ZERO_DENOMINATOR,))
        self.assertEqual(run(self._with("LiabilitiesCurrent", 0)).get("current_ratio").reasons,
                         (ReasonV1.ZERO_DENOMINATOR,))

    def test_invalid_tax_rate_and_pretax(self) -> None:
        self.assertEqual(run(self._with("IncomeTaxExpenseBenefit", 400)).get("roic_annual_ending_capital").reasons,
                         (ReasonV1.TAX_RATE_INVALID,))
        key = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
        self.assertEqual(run(self._with(key, -1)).get("roic_annual_ending_capital").reasons,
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
        self.assertEqual(rq.get("roe_annual_ending_equity").reasons, (ReasonV1.ANNUAL_PERIOD_REQUIRED,))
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

    def test_ev_requires_every_component_and_positive_ebitda(self) -> None:
        facts = [a for a in self.facts if a.fact.concept != "MinorityInterest"]
        res = run(facts, mkt=market()).get("ev_ebitda_annual")
        self.assertEqual(res.reasons, (ReasonV1.EV_COMPONENT_MISSING,))
        self.assertEqual(run(facts, mkt=market()).get("ps_annual").status, RatioStatusV1.AVAILABLE)
        neg = run(self._with("OperatingIncomeLoss", -100), mkt=market()).get("ev_ebitda_annual")
        self.assertEqual(neg.reasons, (ReasonV1.NON_POSITIVE_DENOMINATOR,))
        neg_eps = run(self._with("EarningsPerShareDiluted", "-1"), mkt=market()).get("pe_annual")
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

    def test_decimal_only_quantized(self) -> None:
        r = run(self.facts, mkt=market())
        for res in r.results:
            if res.value is not None:
                self.assertIsInstance(res.value, Decimal)
                self.assertEqual(res.value, res.value.quantize(D("1E-8")))


VAL = ("pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual")


class MarketAdmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END25, AVAIL25)

    def _blocked(self, reason: ReasonV1, **kw) -> None:
        r = run(self.facts, **kw)
        for rid in VAL:
            res = r.get(rid)
            self.assertEqual(res.status, RatioStatusV1.UNAVAILABLE, rid)
            self.assertIn(reason, res.reasons, (rid, res.reasons))
            self.assertIsNone(res.market)

    def test_no_market_input_or_capability(self) -> None:
        self._blocked(ReasonV1.MARKET_INPUT_MISSING)
        r = compute_ratio_set_v1(
            self.facts, instrument_id=INSTR, period_end=END25, duration_class=DurationClassV1.ANNUAL,
            effective_at=EFF_M, known_at=KNOWN_M, market_observation=market(), market_capability=None,
            market_asset_class="equity", market_registry=REGISTRY)
        self.assertIn(ReasonV1.MARKET_CAPABILITY_MISSING, r.get("pe_annual").reasons)

    def test_cross_instrument_snapshot_cannot_produce_valuation(self) -> None:
        self._blocked(ReasonV1.MARKET_INSTRUMENT_MISMATCH, mkt=market(instrument="OTHER.TEST"))

    def test_future_ingested_observation_cannot_bypass_knowledge_boundary(self) -> None:
        late = market(ingested=KNOWN_M + timedelta(hours=1))
        self._blocked(ReasonV1.MARKET_INPUT_NOT_YET_KNOWN, mkt=late)
        # observed before effective_at but only learned after known_at, even with a far-future effective_at
        self._blocked(ReasonV1.MARKET_INPUT_NOT_YET_KNOWN, mkt=late, effective=EFF_M, known=EFF_M)

    def test_observation_after_effective_time_refused(self) -> None:
        self._blocked(ReasonV1.MARKET_INPUT_FROM_THE_FUTURE,
                      mkt=market(observed=EFF_M + timedelta(seconds=1), ingested=EFF_M + timedelta(seconds=2)))

    def test_stale_observation_per_explicit_policy(self) -> None:
        old = market(observed=AVAIL25 - timedelta(days=30), ingested=AVAIL25 - timedelta(days=30, hours=-1))
        self._blocked(ReasonV1.MARKET_INPUT_STALE, mkt=old)
        lenient = MarketAdmissionPolicyV1(max_staleness=timedelta(days=60))
        ok = run(self.facts, mkt=old, policy=lenient)
        self.assertEqual(ok.get("pe_annual").status, RatioStatusV1.AVAILABLE)
        self.assertNotEqual(ok.get("pe_annual").market.policy_hash,
                            run(self.facts, mkt=market()).get("pe_annual").market.policy_hash)

    def test_malformed_prices_and_digests_refused(self) -> None:
        for bad in (D("NaN"), D("Infinity"), D("-1"), D("0"), D(10) ** 13):
            o = replace(market(), price=bad)
            o = replace(o, content_sha256="0" * 64)
            self._blocked(ReasonV1.MARKET_PRICE_INVALID, mkt=o)
        self._blocked(ReasonV1.MARKET_PRICE_INVALID, mkt=replace(market(), price=20.5))  # float
        self._blocked(ReasonV1.MARKET_DIGEST_INVALID, mkt=replace(market(), raw_payload_sha256="B" * 64))
        self._blocked(ReasonV1.MARKET_DIGEST_INVALID, mkt=replace(market(), content_sha256="xyz"))
        self._blocked(ReasonV1.MARKET_DIGEST_INVALID, mkt=replace(market(), content_sha256="1" * 64))

    def test_digest_binds_content(self) -> None:
        tampered = replace(market(), price=D("21"))  # digest still from price 20
        self._blocked(ReasonV1.MARKET_DIGEST_INVALID, mkt=tampered)

    def test_naive_or_non_utc_timestamps_refused(self) -> None:
        o = replace(market(), observed_at=datetime(2026, 2, 21, 12, 0))
        self._blocked(ReasonV1.MARKET_TIMESTAMP_INVALID, mkt=o)

    def test_adjustment_methodology_must_be_compatible(self) -> None:
        adj = market(adjustment=AdjustmentV1.SPLIT_ADJUSTED)
        cap_adj = cap(semantics=SemanticsV1(AdjustmentV1.SPLIT_ADJUSTED, TimestampConventionV1.BAR_CLOSE,
                                            "USD", "XNAS", SemanticsOriginV1.PUBLISHED))
        self._blocked(ReasonV1.MARKET_ADJUSTMENT_INCOMPATIBLE, mkt=adj, capability=cap_adj)
        allowed = MarketAdmissionPolicyV1(
            allowed_adjustments=frozenset({AdjustmentV1.RAW, AdjustmentV1.SPLIT_ADJUSTED}))
        ok = run(self.facts, mkt=adj, capability=cap_adj, policy=allowed)
        self.assertEqual(ok.get("pe_annual").status, RatioStatusV1.AVAILABLE)

    def test_binding_to_provider_dataset_currency_adjustment(self) -> None:
        for kw in ({"provider": "other-provider"}, {"endpoint": "other"}, {"dataset": "other-schema"}):
            self._blocked(ReasonV1.MARKET_BINDING_MISMATCH, mkt=market(**kw))
        self._blocked(ReasonV1.MARKET_BINDING_MISMATCH, mkt=market(currency="EUR"))

    def test_capability_must_be_admissible(self) -> None:
        for bad in (cap(billing=BillingV1.UNKNOWN), cap(quota=None),
                    cap(rights=RightsV1(RightStateV1.DENIED, RightStateV1.ALLOWED, RightStateV1.DENIED,
                                        RightStateV1.ALLOWED, TriStateV1.NO)),
                    cap(rights=RightsV1(RightStateV1.ALLOWED, RightStateV1.ALLOWED, RightStateV1.DENIED,
                                        RightStateV1.ALLOWED, TriStateV1.YES)),
                    cap(evidence=EvidenceRefV1("https://example.invalid/t", AVAIL25 - timedelta(days=900), "c" * 64))):
            self._blocked(ReasonV1.MARKET_INPUT_NOT_ADMITTED, mkt=market(), capability=bad)

    def test_market_evidence_changes_result_hash_even_if_ratio_identical(self) -> None:
        a = run(self.facts, mkt=market(raw=sha(b"payload-a")))
        b = run(self.facts, mkt=market(raw=sha(b"payload-b")))
        for rid in VAL:
            self.assertEqual(a.get(rid).value, b.get(rid).value, rid)
            self.assertNotEqual(a.get(rid).result_hash, b.get(rid).result_hash, rid)
            self.assertEqual(a.get(rid).market.observation.content_sha256,
                             a.get(rid).market.observation.expected_content_sha256())
        self.assertNotEqual(a.set_hash, b.set_hash)
        # non-market ratios are unaffected
        self.assertEqual(a.get("gross_margin").result_hash, b.get("gross_margin").result_hash)
        # capability evidence also changes the hash
        other_cap = cap(evidence=EvidenceRefV1("https://example.invalid/other", AVAIL25 - timedelta(days=30), "d" * 64))
        c = run(self.facts, mkt=market(raw=sha(b"payload-a")), capability=other_cap)
        self.assertNotEqual(a.get("pe_annual").result_hash, c.get("pe_annual").result_hash)

    def test_evidence_tier_is_derived_from_capability_ceiling(self) -> None:
        t1 = run(self.facts, mkt=market())
        self.assertEqual(t1.get("pe_annual").evidence_tier, EvidenceTierV1.T1_RETROSPECTIVE)
        t0 = run(self.facts, mkt=market(), capability=cap(evidence_tier_ceiling="T0_SYNTHETIC"))
        self.assertEqual(t0.get("pe_annual").evidence_tier, EvidenceTierV1.T0_SYNTHETIC)
        self.assertEqual(t0.get("gross_margin").evidence_tier, EvidenceTierV1.T1_RETROSPECTIVE)
        self.assertEqual(t0.evidence_tier, EvidenceTierV1.T0_SYNTHETIC)

    def test_valuation_names_are_annual_not_ttm(self) -> None:
        r = run(self.facts, mkt=market())
        for rid in VAL:
            self.assertIn("ANNUAL_FISCAL_YEAR_BASIS_NOT_TTM", r.get(rid).limitations)
        self.assertEqual(run(self.facts, mkt=market(), cls=DurationClassV1.QUARTER).get("pe_annual").reasons,
                         (ReasonV1.ANNUAL_PERIOD_REQUIRED,))


class MarketAuthorityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END25, AVAIL25)

    def _pe(self, **kw):
        return run(self.facts, **kw).get("pe_annual")

    def test_fabricated_raw_payload_hash_is_refused(self) -> None:
        fake = market(raw="f" * 64)  # valid-looking digest, no stored payload
        self.assertIn(ReasonV1.MARKET_EVIDENCE_UNVERIFIED, self._pe(mkt=fake).reasons)
        self.assertIn(ReasonV1.MARKET_EVIDENCE_UNVERIFIED, self._pe(mkt=market(), registry=None).reasons)
        self.assertEqual(self._pe(mkt=market()).status, RatioStatusV1.AVAILABLE)

    def test_registry_payload_must_hash_to_its_key(self) -> None:
        bad = MarketEvidenceRegistryV1({sha(b"payload-default"): b"tampered"})
        self.assertIn(ReasonV1.MARKET_EVIDENCE_UNVERIFIED, self._pe(mkt=market(), registry=bad).reasons)
        empty = MarketEvidenceRegistryV1({sha(b"payload-default"): b""})
        self.assertIn(ReasonV1.MARKET_EVIDENCE_UNVERIFIED, self._pe(mkt=market(), registry=empty).reasons)

    def test_capability_coverage_binds_asset_class_and_history(self) -> None:
        from trade_platform.provider_capability_v1 import CoverageV1
        crypto = cap(coverage=CoverageV1(("crypto_spot",), None, 0))
        self.assertIn(ReasonV1.MARKET_BINDING_MISMATCH, self._pe(mkt=market(), capability=crypto).reasons)
        self.assertIn(ReasonV1.MARKET_BINDING_MISMATCH, self._pe(mkt=market(), asset_class=None).reasons)
        self.assertIn(ReasonV1.MARKET_BINDING_MISMATCH, self._pe(mkt=market(), asset_class="crypto_spot").reasons)
        late_start = cap(coverage=CoverageV1(("equity",), date(2030, 1, 1), 0))
        self.assertIn(ReasonV1.MARKET_BINDING_MISMATCH, self._pe(mkt=market(), capability=late_start).reasons)

    def test_ambient_decimal_traps_off_cannot_yield_nan(self) -> None:
        import decimal
        facts = [AvailableFilingFact(a.filing, replace(a.fact, as_reported_value=D("1E-60")))
                 if a.fact.concept == "Revenues" else a for a in self.facts]
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().traps[decimal.InvalidOperation] = False
            decimal.getcontext().traps[decimal.DivisionByZero] = False
            res = run(facts, mkt=market()).get("ps_annual")
        finally:
            decimal.setcontext(saved)
        self.assertEqual((res.status, res.reasons), (RatioStatusV1.UNAVAILABLE, (ReasonV1.ARITHMETIC_INVALID,)))
        self.assertIsNone(res.value)

    def test_hash_is_timezone_and_price_representation_invariant(self) -> None:
        from datetime import timezone
        plus5 = timezone(timedelta(hours=5))
        a = run(self.facts, mkt=market(), effective=EFF_M, known=KNOWN_M)
        b = run(self.facts, mkt=market(), effective=EFF_M.astimezone(plus5), known=KNOWN_M.astimezone(plus5))
        self.assertEqual(a.set_hash, b.set_hash)
        ten_a = run(self.facts, mkt=market(price="10"))
        ten_b = run(self.facts, mkt=market(price="1E+1"))
        self.assertEqual(ten_a.get("pe_annual").result_hash, ten_b.get("pe_annual").result_hash)

    def test_hash_independent_of_ambient_precision_and_price_bounds(self) -> None:
        import decimal
        digits = "123.1234567890123456789012345678"  # 30 digits
        hashes = set()
        for prec in (10, 28, 60):
            saved = decimal.getcontext().copy()
            try:
                decimal.getcontext().prec = prec
                o = market(price=digits)
                hashes.add(run(self.facts, mkt=o).get("pe_annual").result_hash)
                self.assertEqual(o.content_sha256, o.expected_content_sha256())
            finally:
                decimal.setcontext(saved)
        self.assertEqual(len(hashes), 1)
        for bad in ("1E-99999999", "1E-9", "123.12345678901234567890123456789012"):
            o = replace(market(), price=D(bad))
            self.assertIn(ReasonV1.MARKET_PRICE_INVALID, self._pe(mkt=replace(o, content_sha256=o.expected_content_sha256())).reasons, bad)

    def test_policy_bounds_validated(self) -> None:
        for kw in ({"max_staleness": timedelta(days=-1)}, {"max_staleness": timedelta(0)},
                   {"max_staleness": timedelta(days=36500)}, {"allowed_adjustments": frozenset()},
                   {"allowed_adjustments": frozenset({AdjustmentV1.UNKNOWN})}):
            with self.assertRaises(FundamentalsRatioError):
                MarketAdmissionPolicyV1(**kw)

    def test_staleness_and_effective_boundaries_are_inclusive(self) -> None:
        exact = market(observed=EFF_M, ingested=EFF_M)
        self.assertEqual(self._pe(mkt=exact).status, RatioStatusV1.AVAILABLE)
        policy = MarketAdmissionPolicyV1(max_staleness=timedelta(days=1))
        edge = market(observed=EFF_M - timedelta(days=1), ingested=EFF_M - timedelta(days=1))
        self.assertEqual(self._pe(mkt=edge, policy=policy).status, RatioStatusV1.AVAILABLE)
        over = market(observed=EFF_M - timedelta(days=1, seconds=1), ingested=EFF_M - timedelta(days=1))
        self.assertIn(ReasonV1.MARKET_INPUT_STALE, self._pe(mkt=over, policy=policy).reasons)

    def test_shares_with_currency_rejected_as_unit_invalid(self) -> None:
        facts = [AvailableFilingFact(a.filing, replace(a.fact, currency="EUR"))
                 if a.fact.concept == "EntityCommonStockSharesOutstanding" else a for a in self.facts]
        self.assertEqual(run(facts, mkt=market()).get("ps_annual").reasons, (ReasonV1.UNIT_INVALID,))


class EvidenceIntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END25, AVAIL25)

    def _replace(self, concept: str, **fields) -> list[AvailableFilingFact]:
        return [AvailableFilingFact(a.filing, replace(a.fact, **fields)) if a.fact.concept == concept else a
                for a in self.facts]

    def test_equal_rank_same_value_conflicting_currency_or_unit_is_conflict(self) -> None:
        f = self.facts[0].filing
        for kw in ({"unit": "EUR", "currency": "EUR"}, {"unit": "USD", "currency": None}):
            dup = AvailableFilingFact(f, replace(self.facts[0].fact, fact_id=_uuid(), **kw))
            res = run(self.facts + [dup]).get("net_margin")
            self.assertEqual(res.status, RatioStatusV1.UNAVAILABLE, kw)
            self.assertEqual(res.reasons, (ReasonV1.CONFLICTING_FACTS,), kw)

    def test_equal_rank_same_value_conflicting_provenance_is_conflict(self) -> None:
        other = replace(self.facts[0].filing, raw_payload_sha256="f" * 64, filing_record_id=_uuid())
        dup = AvailableFilingFact(other, replace(self.facts[0].fact, filing_record_id=other.filing_record_id,
                                                 fact_id=_uuid()))
        self.assertEqual(run(self.facts + [dup]).get("net_margin").reasons, (ReasonV1.CONFLICTING_FACTS,))

    def test_alias_unit_or_currency_disagreement_is_conflict(self) -> None:
        f = self.facts[0].filing
        alias = fact(f, "SalesRevenueNet", 1000, IS, unit="EUR", currency="EUR")
        self.assertEqual(run(self.facts + [alias]).get("net_margin").reasons, (ReasonV1.CONFLICTING_FACTS,))

    def test_permutations_give_identical_canonical_results(self) -> None:
        f = self.facts[0].filing
        base = self.facts + [fact(f, "Revenues", 1000, IS), fact(f, "SalesRevenueNet", 1000, IS)]
        reference = run(base, mkt=market())
        rng = random.Random(7)
        for _ in range(15):
            shuffled = list(base)
            rng.shuffle(shuffled)
            r = run(shuffled, mkt=market())
            self.assertEqual(r.set_hash, reference.set_hash)
            self.assertEqual([x.result_hash for x in r.results], [x.result_hash for x in reference.results])

    def test_duplicates_and_aliases_fully_recorded(self) -> None:
        f = self.facts[0].filing
        extra = [fact(f, "Revenues", 1000, IS), fact(f, "SalesRevenueNet", 1000, IS)]
        res = run(self.facts + extra).get("net_margin")
        rev = next(i for i in res.inputs if i.line_item == "REVENUE")
        self.assertEqual(len(rev.fact_ids), 3)
        self.assertEqual(rev.agreeing_concepts, ("Revenues", "SalesRevenueNet"))
        self.assertTrue(rev.filing_record_ids)

    def test_non_finite_and_out_of_range_values_fail_closed(self) -> None:
        for value, reason in ((D("NaN"), ReasonV1.VALUE_NOT_FINITE), (D("Infinity"), ReasonV1.VALUE_NOT_FINITE),
                              (D("1E30"), ReasonV1.VALUE_OUT_OF_RANGE)):
            res = run(self._replace("Revenues", as_reported_value=value)).get("net_margin")
            self.assertEqual(res.reasons, (reason,), value)
            self.assertIsNone(res.value)

    def test_decimal_overflow_is_unavailable_not_a_crash(self) -> None:
        facts = self._replace("NetIncomeLoss", as_reported_value=D("9E23"))
        facts = [AvailableFilingFact(a.filing, replace(a.fact, as_reported_value=D("1E-30")))
                 if a.fact.concept == "StockholdersEquity" else a for a in facts]
        res = run(facts).get("roe_annual_ending_equity")
        self.assertEqual((res.status, res.reasons), (RatioStatusV1.UNAVAILABLE, (ReasonV1.ARITHMETIC_INVALID,)))

    def test_zero_or_negative_share_counts_refused(self) -> None:
        for concept in ("EntityCommonStockSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"):
            for value in (0, -5):
                facts = self._replace(concept, as_reported_value=D(value))
                r = run(facts, mkt=market())
                target = ("ps_annual" if concept.startswith("Entity") else "net_income_per_basic_share_calculated")
                self.assertEqual(r.get(target).reasons, (ReasonV1.SIGN_CONVENTION_VIOLATED,), (concept, value))

    def test_fiscal_period_must_match_across_inputs(self) -> None:
        other = filing(END25, AVAIL25, fid="F25x", fy=2024, fp="FY")
        facts = [a for a in self.facts if a.fact.concept != "GrossProfit"] + [fact(other, "GrossProfit", 400, IS)]
        self.assertEqual(run(facts).get("gross_margin").reasons, (ReasonV1.PERIOD_INCOMPATIBLE,))

    def test_missing_and_invalid_inputs_fail_closed_for_every_ratio(self) -> None:
        empty = run([])
        for res in empty.results:
            self.assertEqual(res.status, RatioStatusV1.UNAVAILABLE, res.ratio_id)
            self.assertIsNone(res.value)
        self.assertEqual(empty.evidence_tier, EvidenceTierV1.T1_RETROSPECTIVE)

    def test_debt_naming_and_completeness(self) -> None:
        r = run(self.facts, mkt=market())
        ids = {x.ratio_id for x in r.results}
        self.assertNotIn("debt_to_equity", ids)
        self.assertIn("DEBT_COVERAGE_INCOMPLETE_LONG_TERM_DEBT_ONLY_NOT_TOTAL_DEBT",
                      r.get("long_term_debt_to_equity").limitations)
        no_stb = [a for a in self.facts if a.fact.concept != "ShortTermBorrowings"]
        for rid in ("roic_annual_ending_capital",):
            self.assertEqual(run(no_stb).get(rid).reasons, (ReasonV1.INPUT_MISSING,))
        self.assertEqual(run(no_stb, mkt=market()).get("ev_ebitda_annual").reasons, (ReasonV1.EV_COMPONENT_MISSING,))
        for rid in ("roic_annual_ending_capital", "ev_ebitda_annual"):
            self.assertIn("OPERATING_LEASES_EXCLUDED_CONSISTENT_WITH_US_GAAP_OPERATING_EXPENSE",
                          r.get(rid).limitations)

    def test_calculated_basic_eps_is_not_presented_as_reported(self) -> None:
        r = run(self.facts)
        self.assertNotIn("eps_basic_calculated", {x.ratio_id for x in r.results})
        calc = r.get("net_income_per_basic_share_calculated")
        self.assertEqual(calc.origin.value, "CALCULATED")
        self.assertIn("NOT_REPORTED_EPS", calc.limitations)
        self.assertEqual(r.get("eps_diluted_reported").origin.value, "PUBLISHED")


if __name__ == "__main__":
    unittest.main()
