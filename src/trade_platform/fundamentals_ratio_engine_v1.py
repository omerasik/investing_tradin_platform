"""SEC fundamentals ratio engine v1 -- pure, offline, deterministic.

Computes research ratios from already-ingested point-in-time filing facts
(``pit_fundamentals.AvailableFilingFact``). It performs no I/O, acquires no
data and activates no provider: SEC acquisition stays gated on its own access
policy, usage rights, request budget and owner authorization.

Time model (three distinct clocks, never conflated)
---------------------------------------------------
* **Fiscal period** -- ``fiscal_year`` / ``fiscal_period`` labels of a filing.
* **Reporting date** -- ``reporting_period_start`` / ``reporting_period_end``.
  A ratio is requested for one reporting ``period_end`` and duration class.
* **Knowledge** -- a filing is visible only when
  ``research_available_at <= effective_at`` (never ``accepted_at`` alone) and
  ``ingested_at <= known_at`` (the honest platform-learned time).

Selection rules
---------------
* Only consolidated facts (no XBRL dimensions) of the requested instrument and
  reporting ``period_end``. Flow items additionally need the requested duration
  class (QUARTER 80-100 days, ANNUAL 350-380 days) and a matching form family
  (10-Q / 10-K). Year-to-date spans are never differenced into quarters.
* Restatements/amendments: within one concept the highest
  ``(revision, research_available_at, ingested_at)`` visible fact wins, so a
  restatement supersedes only for as-of dates at or after it became available.
  Equal-rank facts with different values are a CONFLICT and make the ratio
  unavailable. Equal-rank, equal-value duplicates are collapsed (all fact ids
  kept as evidence).
* A line item maps to an explicit, versioned, ordered concept list. Aliases
  that disagree are a CONFLICT; there is no silent substitution, and a mapped
  concept reported under the wrong statement type is refused.
* Monetary facts need a currency equal to the unit; all monetary inputs of one
  ratio must share one currency. Values are used as reported (no scaling, no
  split adjustment).

Fail closed: every missing / invalid / incompatible input yields an
UNAVAILABLE result with stable reason codes. Nothing is defaulted, no tax rate
is assumed, and market price / enterprise value are never invented: valuation
ratios need a caller-supplied, admitted, point-in-time ``MarketSnapshotV1``.

Numeric policy: ``Decimal`` only, quantized to 8 decimal places
(ROUND_HALF_EVEN) before hashing. Evidence ceiling: T1_RETROSPECTIVE at most.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from enum import StrEnum

from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.fundamentals import StatementType
from trade_platform.pit_fundamentals import AvailableFilingFact
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "sec-fundamentals-ratios-v1"
CONCEPT_MAP_VERSION = "us-gaap-concept-map-v1"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_PRIOR_TOLERANCE_DAYS = 15
_SHA256_LEN = 64


class FundamentalsRatioError(ValueError):
    """Raised for malformed requests (never for merely unavailable ratios)."""


class DurationClassV1(StrEnum):
    QUARTER = "QUARTER"
    ANNUAL = "ANNUAL"


class RatioStatusV1(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class OriginV1(StrEnum):
    PUBLISHED = "PUBLISHED"  # value passed through as reported by the filer
    CALCULATED = "CALCULATED"  # platform-derived from published inputs


class ReasonV1(StrEnum):
    INPUT_MISSING = "INPUT_MISSING"
    CONFLICTING_FACTS = "CONFLICTING_FACTS"
    UNIT_INVALID = "UNIT_INVALID"
    CURRENCY_UNKNOWN = "CURRENCY_UNKNOWN"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    STATEMENT_TYPE_MISMATCH = "STATEMENT_TYPE_MISMATCH"
    VALUE_NOT_FINITE = "VALUE_NOT_FINITE"
    SIGN_CONVENTION_VIOLATED = "SIGN_CONVENTION_VIOLATED"
    PERIOD_DURATION_UNSUPPORTED = "PERIOD_DURATION_UNSUPPORTED"
    ANNUAL_PERIOD_REQUIRED = "ANNUAL_PERIOD_REQUIRED"
    PRIOR_PERIOD_MISSING = "PRIOR_PERIOD_MISSING"
    PRIOR_PERIOD_AMBIGUOUS = "PRIOR_PERIOD_AMBIGUOUS"
    PERIOD_INCOMPATIBLE = "PERIOD_INCOMPATIBLE"
    ZERO_DENOMINATOR = "ZERO_DENOMINATOR"
    NON_POSITIVE_DENOMINATOR = "NON_POSITIVE_DENOMINATOR"
    TAX_RATE_INVALID = "TAX_RATE_INVALID"
    MARKET_INPUT_MISSING = "MARKET_INPUT_MISSING"
    MARKET_INPUT_NOT_ADMITTED = "MARKET_INPUT_NOT_ADMITTED"
    MARKET_INPUT_FROM_THE_FUTURE = "MARKET_INPUT_FROM_THE_FUTURE"
    EV_COMPONENT_MISSING = "EV_COMPONENT_MISSING"


class LineItemV1(StrEnum):
    REVENUE = "REVENUE"
    GROSS_PROFIT = "GROSS_PROFIT"
    OPERATING_INCOME = "OPERATING_INCOME"
    NET_INCOME = "NET_INCOME"
    PRETAX_INCOME = "PRETAX_INCOME"
    INCOME_TAX_EXPENSE = "INCOME_TAX_EXPENSE"
    INTEREST_EXPENSE = "INTEREST_EXPENSE"
    DEPRECIATION_AMORTIZATION = "DEPRECIATION_AMORTIZATION"
    OPERATING_CASH_FLOW = "OPERATING_CASH_FLOW"
    CAPEX = "CAPEX"
    EPS_DILUTED = "EPS_DILUTED"
    WEIGHTED_SHARES_BASIC = "WEIGHTED_SHARES_BASIC"
    CURRENT_ASSETS = "CURRENT_ASSETS"
    CURRENT_LIABILITIES = "CURRENT_LIABILITIES"
    CASH = "CASH"
    SHORT_TERM_INVESTMENTS = "SHORT_TERM_INVESTMENTS"
    RECEIVABLES = "RECEIVABLES"
    TOTAL_DEBT = "TOTAL_DEBT"
    EQUITY = "EQUITY"
    MINORITY_INTEREST = "MINORITY_INTEREST"
    PREFERRED_EQUITY = "PREFERRED_EQUITY"
    SHARES_OUTSTANDING = "SHARES_OUTSTANDING"


class _Unit(StrEnum):
    MONETARY = "MONETARY"
    SHARES = "SHARES"
    PER_SHARE = "PER_SHARE"


@dataclass(frozen=True, slots=True)
class _Spec:
    flow: bool
    unit: _Unit
    statement: StatementType
    concepts: tuple[tuple[str, str], ...]
    non_negative: bool = False


_IS, _BS, _CF, _OT = (
    StatementType.INCOME_STATEMENT, StatementType.BALANCE_SHEET,
    StatementType.CASH_FLOW, StatementType.OTHER,
)
_M, _S, _P = _Unit.MONETARY, _Unit.SHARES, _Unit.PER_SHARE
_GAAP = "us-gaap"

#: Versioned concept map (CONCEPT_MAP_VERSION). Changing it requires a new version.
CONCEPT_MAP: Mapping[LineItemV1, _Spec] = {
    LineItemV1.REVENUE: _Spec(True, _M, _IS, (
        (_GAAP, "Revenues"),
        (_GAAP, "RevenueFromContractWithCustomerExcludingAssessedTax"),
        (_GAAP, "SalesRevenueNet"))),
    LineItemV1.GROSS_PROFIT: _Spec(True, _M, _IS, ((_GAAP, "GrossProfit"),)),
    LineItemV1.OPERATING_INCOME: _Spec(True, _M, _IS, ((_GAAP, "OperatingIncomeLoss"),)),
    LineItemV1.NET_INCOME: _Spec(True, _M, _IS, ((_GAAP, "NetIncomeLoss"),)),
    LineItemV1.PRETAX_INCOME: _Spec(True, _M, _IS, (
        (_GAAP, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"),)),
    LineItemV1.INCOME_TAX_EXPENSE: _Spec(True, _M, _IS, ((_GAAP, "IncomeTaxExpenseBenefit"),)),
    LineItemV1.INTEREST_EXPENSE: _Spec(True, _M, _IS, ((_GAAP, "InterestExpense"),), non_negative=True),
    LineItemV1.DEPRECIATION_AMORTIZATION: _Spec(True, _M, _CF, (
        (_GAAP, "DepreciationDepletionAndAmortization"),), non_negative=True),
    LineItemV1.OPERATING_CASH_FLOW: _Spec(True, _M, _CF, (
        (_GAAP, "NetCashProvidedByUsedInOperatingActivities"),)),
    LineItemV1.CAPEX: _Spec(True, _M, _CF, (
        (_GAAP, "PaymentsToAcquirePropertyPlantAndEquipment"),), non_negative=True),
    LineItemV1.EPS_DILUTED: _Spec(True, _P, _IS, ((_GAAP, "EarningsPerShareDiluted"),)),
    LineItemV1.WEIGHTED_SHARES_BASIC: _Spec(True, _S, _IS, (
        (_GAAP, "WeightedAverageNumberOfSharesOutstandingBasic"),), non_negative=True),
    LineItemV1.CURRENT_ASSETS: _Spec(False, _M, _BS, ((_GAAP, "AssetsCurrent"),)),
    LineItemV1.CURRENT_LIABILITIES: _Spec(False, _M, _BS, ((_GAAP, "LiabilitiesCurrent"),)),
    LineItemV1.CASH: _Spec(False, _M, _BS, ((_GAAP, "CashAndCashEquivalentsAtCarryingValue"),)),
    LineItemV1.SHORT_TERM_INVESTMENTS: _Spec(False, _M, _BS, ((_GAAP, "ShortTermInvestments"),)),
    LineItemV1.RECEIVABLES: _Spec(False, _M, _BS, ((_GAAP, "AccountsReceivableNetCurrent"),)),
    # LongTermDebt includes current maturities; short-term borrowings and leases are NOT included.
    LineItemV1.TOTAL_DEBT: _Spec(False, _M, _BS, ((_GAAP, "LongTermDebt"),), non_negative=True),
    LineItemV1.EQUITY: _Spec(False, _M, _BS, ((_GAAP, "StockholdersEquity"),)),
    LineItemV1.MINORITY_INTEREST: _Spec(False, _M, _BS, ((_GAAP, "MinorityInterest"),)),
    LineItemV1.PREFERRED_EQUITY: _Spec(False, _M, _BS, ((_GAAP, "PreferredStockValue"),)),
    LineItemV1.SHARES_OUTSTANDING: _Spec(False, _S, _OT, (
        ("dei", "EntityCommonStockSharesOutstanding"),), non_negative=True),
}


@dataclass(frozen=True, slots=True)
class MarketSnapshotV1:
    """Caller-supplied market input. Never fabricated by this module.

    ``admitted`` must be set only by a process that has established access
    policy, usage rights and provenance for the price; ``evidence_sha256``
    identifies the stored observation.
    """

    price_per_share: Decimal
    currency: str
    observed_at: datetime
    evidence_sha256: str
    admitted: bool


@dataclass(frozen=True, slots=True)
class RatioInputV1:
    line_item: str
    namespace: str
    concept: str
    value: Decimal
    unit: str
    currency: str | None
    fact_ids: tuple[str, ...]
    filing_id: str
    form_type: str
    reporting_period_start: date
    reporting_period_end: date
    fiscal_year: int
    fiscal_period: str
    revision: int
    accepted_at: datetime
    research_available_at: datetime
    ingested_at: datetime
    availability_policy_version: str
    raw_payload_sha256: str

    def identity(self) -> dict[str, object]:
        return {
            "line_item": self.line_item, "namespace": self.namespace, "concept": self.concept,
            "value": str(self.value), "unit": self.unit, "currency": self.currency,
            "fact_ids": list(self.fact_ids), "filing_id": self.filing_id,
            "form_type": self.form_type,
            "period_start": self.reporting_period_start.isoformat(),
            "period_end": self.reporting_period_end.isoformat(),
            "fiscal_year": self.fiscal_year, "fiscal_period": self.fiscal_period,
            "revision": self.revision, "accepted_at": self.accepted_at.isoformat(),
            "research_available_at": self.research_available_at.isoformat(),
            "ingested_at": self.ingested_at.isoformat(),
            "availability_policy_version": self.availability_policy_version,
            "raw_payload_sha256": self.raw_payload_sha256,
        }


@dataclass(frozen=True, slots=True)
class RatioResultV1:
    ratio_id: str
    formula: str
    origin: OriginV1
    status: RatioStatusV1
    value: Decimal | None
    unit: str
    reasons: tuple[ReasonV1, ...]
    inputs: tuple[RatioInputV1, ...]
    limitations: tuple[str, ...]
    result_hash: str


@dataclass(frozen=True, slots=True)
class RatioSetV1:
    instrument_id: str
    period_end: date
    duration_class: DurationClassV1
    effective_at: datetime
    known_at: datetime
    evidence_ceiling: EvidenceTierV1
    calculation_version: str
    concept_map_version: str
    results: tuple[RatioResultV1, ...]
    set_hash: str

    def get(self, ratio_id: str) -> RatioResultV1:
        for result in self.results:
            if result.ratio_id == ratio_id:
                return result
        raise KeyError(ratio_id)


# --------------------------------------------------------------------------
# Resolution of one line item
# --------------------------------------------------------------------------


def _duration_class(start: date, end: date) -> DurationClassV1 | None:
    days = (end - start).days + 1
    if 80 <= days <= 100:
        return DurationClassV1.QUARTER
    if 350 <= days <= 380:
        return DurationClassV1.ANNUAL
    return None


def _form_family(form_type: str) -> str:
    return form_type.removesuffix("/A")


_FORM_FOR_CLASS = {DurationClassV1.ANNUAL: "10-K", DurationClassV1.QUARTER: "10-Q"}


def _rank(af: AvailableFilingFact) -> tuple[int, datetime, datetime]:
    f = af.filing
    return (f.revision, f.research_available_at, f.ingested_at)


class _Unavailable(Exception):
    def __init__(self, reason: ReasonV1) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _validate_unit(spec: _Unit, af: AvailableFilingFact) -> None:
    fact = af.fact
    value = fact.as_reported_value
    if not value.is_finite():
        raise _Unavailable(ReasonV1.VALUE_NOT_FINITE)
    if spec is _Unit.SHARES:
        if fact.unit.lower() != "shares":
            raise _Unavailable(ReasonV1.UNIT_INVALID)
        return
    if fact.currency is None:
        raise _Unavailable(ReasonV1.CURRENCY_UNKNOWN)
    expected = fact.currency if spec is _Unit.MONETARY else f"{fact.currency}/shares"
    if fact.unit != expected:
        raise _Unavailable(ReasonV1.UNIT_INVALID)


def _resolve(
    item: LineItemV1,
    visible: tuple[AvailableFilingFact, ...],
    period_end: date,
    duration_class: DurationClassV1,
) -> RatioInputV1:
    spec = CONCEPT_MAP[item]
    wanted = set(spec.concepts)
    pool = []
    for af in visible:
        if (af.fact.taxonomy_namespace, af.fact.concept) not in wanted or af.fact.dimensions:
            continue
        f = af.filing
        if f.reporting_period_end != period_end:
            continue
        if spec.flow and (
            _duration_class(f.reporting_period_start, f.reporting_period_end) is not duration_class
            or _form_family(f.form_type) != _FORM_FOR_CLASS[duration_class]
        ):
            continue
        pool.append(af)
    if not pool:
        raise _Unavailable(ReasonV1.INPUT_MISSING)
    if any(af.fact.statement_type is not spec.statement for af in pool):
        raise _Unavailable(ReasonV1.STATEMENT_TYPE_MISMATCH)
    winners: dict[tuple[str, str], list[AvailableFilingFact]] = {}
    for key in spec.concepts:
        group = [af for af in pool if (af.fact.taxonomy_namespace, af.fact.concept) == key]
        if group:
            top = max(_rank(af) for af in group)
            winners[key] = [af for af in group if _rank(af) == top]
    chosen: AvailableFilingFact | None = None
    chosen_ids: list[str] = []
    for key in spec.concepts:  # declared alias order; first present is reported
        top_group = winners.get(key)
        if not top_group:
            continue
        for af in top_group:
            _validate_unit(spec.unit, af)
        values = {af.fact.as_reported_value for af in top_group}
        if len(values) > 1 or (chosen is not None and chosen.fact.as_reported_value not in values):
            raise _Unavailable(ReasonV1.CONFLICTING_FACTS)
        if chosen is None:
            chosen = top_group[0]
            chosen_ids = sorted(str(af.fact.fact_id) for af in top_group)
    assert chosen is not None  # nosec B101 - pool non-empty guarantees a winner
    value = chosen.fact.as_reported_value
    if spec.non_negative and value < _ZERO:
        raise _Unavailable(ReasonV1.SIGN_CONVENTION_VIOLATED)
    f, x = chosen.filing, chosen.fact
    return RatioInputV1(
        line_item=item.value, namespace=x.taxonomy_namespace, concept=x.concept, value=value,
        unit=x.unit, currency=x.currency, fact_ids=tuple(chosen_ids), filing_id=f.filing_id,
        form_type=f.form_type, reporting_period_start=f.reporting_period_start,
        reporting_period_end=f.reporting_period_end, fiscal_year=f.fiscal_year,
        fiscal_period=f.fiscal_period, revision=f.revision, accepted_at=f.accepted_at,
        research_available_at=f.research_available_at, ingested_at=f.ingested_at,
        availability_policy_version=f.availability_policy_version,
        raw_payload_sha256=f.raw_payload_sha256,
    )


# --------------------------------------------------------------------------
# Ratio definitions
# --------------------------------------------------------------------------

I = LineItemV1


@dataclass(frozen=True, slots=True)
class _Ctx:
    values: Mapping[LineItemV1, Decimal]
    market: MarketSnapshotV1 | None


def _pos(value: Decimal) -> Decimal:
    if value == _ZERO:
        raise _Unavailable(ReasonV1.ZERO_DENOMINATOR)
    if value < _ZERO:
        raise _Unavailable(ReasonV1.NON_POSITIVE_DENOMINATOR)
    return value


def _market(ctx: _Ctx) -> MarketSnapshotV1:
    if ctx.market is None:
        raise _Unavailable(ReasonV1.MARKET_INPUT_MISSING)
    return ctx.market


def _nopat(v: Mapping[LineItemV1, Decimal]) -> Decimal:
    rate = v[I.INCOME_TAX_EXPENSE] / _pos(v[I.PRETAX_INCOME])
    if not (_ZERO <= rate <= Decimal(1)):
        raise _Unavailable(ReasonV1.TAX_RATE_INVALID)
    return v[I.OPERATING_INCOME] * (Decimal(1) - rate)


def _invested_capital(v: Mapping[LineItemV1, Decimal]) -> Decimal:
    return _pos(v[I.TOTAL_DEBT] + v[I.EQUITY] - v[I.CASH])


def _market_cap(ctx: _Ctx) -> Decimal:
    return _market(ctx).price_per_share * ctx.values[I.SHARES_OUTSTANDING]


def _ev_ebitda(ctx: _Ctx) -> Decimal:
    v = ctx.values
    enterprise = (
        _market_cap(ctx) + v[I.TOTAL_DEBT] + v[I.MINORITY_INTEREST]
        + v[I.PREFERRED_EQUITY] - v[I.CASH]
    )
    return _pos(enterprise) / _pos(v[I.OPERATING_INCOME] + v[I.DEPRECIATION_AMORTIZATION])


@dataclass(frozen=True, slots=True)
class _Ratio:
    ratio_id: str
    formula: str
    origin: OriginV1
    unit: str
    items: tuple[LineItemV1, ...]
    fn: Callable[[_Ctx], Decimal]
    annual_only: bool = False
    needs_market: bool = False
    growth_of: LineItemV1 | None = None


def _v(ctx: _Ctx, item: LineItemV1) -> Decimal:
    return ctx.values[item]


RATIOS: tuple[_Ratio, ...] = (
    _Ratio("revenue_growth_yoy", "revenue_t / revenue_(t-1y) - 1; prior revenue must be > 0",
           OriginV1.CALCULATED, "ratio", (I.REVENUE,), lambda c: _ZERO, growth_of=I.REVENUE),
    _Ratio("net_income_growth_yoy", "net_income_t / net_income_(t-1y) - 1; prior net income must be > 0",
           OriginV1.CALCULATED, "ratio", (I.NET_INCOME,), lambda c: _ZERO, growth_of=I.NET_INCOME),
    _Ratio("gross_margin", "gross_profit / revenue; revenue > 0", OriginV1.CALCULATED, "ratio",
           (I.GROSS_PROFIT, I.REVENUE), lambda c: _v(c, I.GROSS_PROFIT) / _pos(_v(c, I.REVENUE))),
    _Ratio("operating_margin", "operating_income / revenue; revenue > 0", OriginV1.CALCULATED, "ratio",
           (I.OPERATING_INCOME, I.REVENUE), lambda c: _v(c, I.OPERATING_INCOME) / _pos(_v(c, I.REVENUE))),
    _Ratio("net_margin", "net_income / revenue; revenue > 0", OriginV1.CALCULATED, "ratio",
           (I.NET_INCOME, I.REVENUE), lambda c: _v(c, I.NET_INCOME) / _pos(_v(c, I.REVENUE))),
    _Ratio("roe", "net_income / ending stockholders equity; equity > 0 (annual only, ending balance)",
           OriginV1.CALCULATED, "ratio", (I.NET_INCOME, I.EQUITY),
           lambda c: _v(c, I.NET_INCOME) / _pos(_v(c, I.EQUITY)), annual_only=True),
    _Ratio("roic",
           "operating_income*(1 - income_tax/pretax_income) / (total_debt + equity - cash); "
           "pretax > 0, 0 <= tax rate <= 1, invested capital > 0 (annual only, ending balances)",
           OriginV1.CALCULATED, "ratio",
           (I.OPERATING_INCOME, I.INCOME_TAX_EXPENSE, I.PRETAX_INCOME, I.TOTAL_DEBT, I.EQUITY, I.CASH),
           lambda c: _nopat(c.values) / _invested_capital(c.values), annual_only=True),
    _Ratio("operating_cash_flow", "net cash provided by operating activities, as reported",
           OriginV1.PUBLISHED, "currency", (I.OPERATING_CASH_FLOW,), lambda c: _v(c, I.OPERATING_CASH_FLOW)),
    _Ratio("free_cash_flow", "operating_cash_flow - capex; capex reported as non-negative outflow",
           OriginV1.CALCULATED, "currency", (I.OPERATING_CASH_FLOW, I.CAPEX),
           lambda c: _v(c, I.OPERATING_CASH_FLOW) - _v(c, I.CAPEX)),
    _Ratio("current_ratio", "current_assets / current_liabilities; liabilities > 0", OriginV1.CALCULATED,
           "ratio", (I.CURRENT_ASSETS, I.CURRENT_LIABILITIES),
           lambda c: _v(c, I.CURRENT_ASSETS) / _pos(_v(c, I.CURRENT_LIABILITIES))),
    _Ratio("quick_ratio",
           "(cash + short_term_investments + receivables) / current_liabilities; liabilities > 0",
           OriginV1.CALCULATED, "ratio",
           (I.CASH, I.SHORT_TERM_INVESTMENTS, I.RECEIVABLES, I.CURRENT_LIABILITIES),
           lambda c: (_v(c, I.CASH) + _v(c, I.SHORT_TERM_INVESTMENTS) + _v(c, I.RECEIVABLES))
           / _pos(_v(c, I.CURRENT_LIABILITIES))),
    _Ratio("debt_to_equity", "total_debt / stockholders equity; equity > 0 (LongTermDebt incl. current "
           "maturities; excludes short-term borrowings and leases)", OriginV1.CALCULATED, "ratio",
           (I.TOTAL_DEBT, I.EQUITY), lambda c: _v(c, I.TOTAL_DEBT) / _pos(_v(c, I.EQUITY))),
    _Ratio("interest_coverage", "operating_income / interest_expense; interest expense > 0",
           OriginV1.CALCULATED, "ratio", (I.OPERATING_INCOME, I.INTEREST_EXPENSE),
           lambda c: _v(c, I.OPERATING_INCOME) / _pos(_v(c, I.INTEREST_EXPENSE))),
    _Ratio("eps_diluted_reported", "diluted EPS as reported by the filer", OriginV1.PUBLISHED,
           "currency_per_share", (I.EPS_DILUTED,), lambda c: _v(c, I.EPS_DILUTED)),
    _Ratio("eps_basic_calculated", "net_income / weighted average basic shares; shares > 0",
           OriginV1.CALCULATED, "currency_per_share", (I.NET_INCOME, I.WEIGHTED_SHARES_BASIC),
           lambda c: _v(c, I.NET_INCOME) / _pos(_v(c, I.WEIGHTED_SHARES_BASIC))),
    _Ratio("pe_ratio", "price / reported diluted EPS; EPS > 0; admitted point-in-time price required "
           "(annual only)", OriginV1.CALCULATED, "ratio", (I.EPS_DILUTED,),
           lambda c: _market(c).price_per_share / _pos(_v(c, I.EPS_DILUTED)),
           annual_only=True, needs_market=True),
    _Ratio("ps_ratio", "price * shares_outstanding / revenue; revenue > 0 (annual only)",
           OriginV1.CALCULATED, "ratio", (I.SHARES_OUTSTANDING, I.REVENUE),
           lambda c: _market_cap(c) / _pos(_v(c, I.REVENUE)), annual_only=True, needs_market=True),
    _Ratio("pb_ratio", "price * shares_outstanding / stockholders equity; equity > 0 (annual only)",
           OriginV1.CALCULATED, "ratio", (I.SHARES_OUTSTANDING, I.EQUITY),
           lambda c: _market_cap(c) / _pos(_v(c, I.EQUITY)), annual_only=True, needs_market=True),
    _Ratio("ev_ebitda",
           "(price*shares + total_debt + minority_interest + preferred_equity - cash) / "
           "(operating_income + D&A); EBITDA > 0; every EV component must be reported (annual only)",
           OriginV1.CALCULATED, "ratio",
           (I.SHARES_OUTSTANDING, I.TOTAL_DEBT, I.MINORITY_INTEREST, I.PREFERRED_EQUITY, I.CASH,
            I.OPERATING_INCOME, I.DEPRECIATION_AMORTIZATION),
           _ev_ebitda, annual_only=True, needs_market=True),
)

_EV_ITEMS = {I.MINORITY_INTEREST, I.PREFERRED_EQUITY}

_BASE_LIMITATIONS = (
    "AVAILABILITY_IS_PLATFORM_DERIVED_NOT_SEC_PUBLISHED",
    "VALUES_AS_REPORTED_NO_SCALE_OR_SPLIT_ADJUSTMENT",
    "RETROSPECTIVE_EVIDENCE_CEILING_T1",
)


def _quantize(value: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 60
        return value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise FundamentalsRatioError(f"{name}_must_be_timezone_aware")


def _prior_end(visible: Iterable[AvailableFilingFact], period_end: date, cls: DurationClassV1) -> date:
    try:
        target = period_end.replace(year=period_end.year - 1)
    except ValueError:  # Feb 29
        target = period_end.replace(year=period_end.year - 1, day=28)
    tolerance = timedelta(days=_PRIOR_TOLERANCE_DAYS)
    ends = {
        af.filing.reporting_period_end for af in visible
        if abs(af.filing.reporting_period_end - target) <= tolerance
        and _duration_class(af.filing.reporting_period_start, af.filing.reporting_period_end) is cls
    }
    if not ends:
        raise _Unavailable(ReasonV1.PRIOR_PERIOD_MISSING)
    if len(ends) > 1:
        raise _Unavailable(ReasonV1.PRIOR_PERIOD_AMBIGUOUS)
    return next(iter(ends))


def _build(
    ratio: _Ratio, status: RatioStatusV1, value: Decimal | None,
    reasons: Iterable[ReasonV1], inputs: Iterable[RatioInputV1], limitations: Iterable[str],
) -> RatioResultV1:
    reason_t = tuple(sorted(set(reasons), key=lambda r: r.value))
    input_t = tuple(sorted(inputs, key=lambda i: (i.line_item, i.reporting_period_end)))
    limit_t = tuple(sorted(set(limitations)))
    digest = identity_hash_v1({
        "ratio_id": ratio.ratio_id, "formula": ratio.formula, "origin": ratio.origin.value,
        "status": status.value, "value": None if value is None else str(value),
        "unit": ratio.unit, "reasons": [r.value for r in reason_t],
        "inputs": [i.identity() for i in input_t], "limitations": list(limit_t),
        "calculation_version": CALCULATION_VERSION,
    })
    return RatioResultV1(
        ratio.ratio_id, ratio.formula, ratio.origin, status, value, ratio.unit,
        reason_t, input_t, limit_t, digest,
    )


def _compute_one(
    ratio: _Ratio, visible: tuple[AvailableFilingFact, ...], period_end: date,
    cls: DurationClassV1, effective_at: datetime, market: MarketSnapshotV1 | None,
) -> RatioResultV1:
    limitations: set[str] = set(_BASE_LIMITATIONS)
    resolved: dict[LineItemV1, RatioInputV1] = {}
    reasons: list[ReasonV1] = []
    if ratio.annual_only and cls is not DurationClassV1.ANNUAL:
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, [ReasonV1.ANNUAL_PERIOD_REQUIRED], [], limitations)
    for item in ratio.items:
        try:
            resolved[item] = _resolve(item, visible, period_end, cls)
        except _Unavailable as exc:
            missing_ev = exc.reason is ReasonV1.INPUT_MISSING and item in _EV_ITEMS
            reasons.append(ReasonV1.EV_COMPONENT_MISSING if missing_ev else exc.reason)
    inputs = list(resolved.values())
    if ratio.needs_market:
        if market is None:
            reasons.append(ReasonV1.MARKET_INPUT_MISSING)
        else:
            if not market.admitted or len(market.evidence_sha256) != _SHA256_LEN:
                reasons.append(ReasonV1.MARKET_INPUT_NOT_ADMITTED)
            if market.observed_at > effective_at:
                reasons.append(ReasonV1.MARKET_INPUT_FROM_THE_FUTURE)
            if market.price_per_share <= _ZERO:
                reasons.append(ReasonV1.NON_POSITIVE_DENOMINATOR)
            limitations.add("MARKET_INPUT_SUPPLIED_BY_CALLER_NOT_VERIFIED_BY_ENGINE")
    prior: RatioInputV1 | None = None
    if ratio.growth_of is not None and not reasons:
        try:
            prior = _resolve(
                ratio.growth_of, visible, _prior_end(visible, period_end, cls), cls)
            current = resolved[ratio.growth_of]
            if (prior.fiscal_year != current.fiscal_year - 1
                    or prior.fiscal_period != current.fiscal_period
                    or prior.currency != current.currency):
                raise _Unavailable(ReasonV1.PERIOD_INCOMPATIBLE)
            inputs.append(prior)
        except _Unavailable as exc:
            reasons.append(exc.reason)
    currencies = {i.currency for i in inputs if i.currency is not None}
    if market is not None and ratio.needs_market:
        currencies.add(market.currency)
    if len(currencies) > 1:
        reasons.append(ReasonV1.CURRENCY_MISMATCH)
    if len({i.filing_id for i in inputs}) > 1:
        limitations.add("INPUTS_FROM_MULTIPLE_FILINGS")
    if any(i.form_type.endswith("/A") or i.revision > 0 for i in inputs):
        limitations.add("AMENDED_OR_REVISED_FILING_USED")
    if reasons:
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, reasons, inputs, limitations)
    values = {item: r.value for item, r in resolved.items()}
    try:
        with localcontext() as ctx:
            ctx.prec = 60
            if ratio.growth_of is not None:
                assert prior is not None  # nosec B101 - set above when no reasons
                value = values[ratio.growth_of] / _pos(prior.value) - Decimal(1)
            else:
                value = ratio.fn(_Ctx(values, market))
    except _Unavailable as exc:
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, [exc.reason], inputs, limitations)
    return _build(ratio, RatioStatusV1.AVAILABLE, _quantize(value), [], inputs, limitations)


def compute_ratio_set_v1(
    facts: Iterable[AvailableFilingFact],
    *,
    instrument_id: str,
    period_end: date,
    duration_class: DurationClassV1,
    effective_at: datetime,
    known_at: datetime,
    evidence_ceiling: EvidenceTierV1 = EvidenceTierV1.T1_RETROSPECTIVE,
    market: MarketSnapshotV1 | None = None,
) -> RatioSetV1:
    """Compute every ratio for one instrument / reporting period / as-of pair.

    ``effective_at`` gates ``research_available_at``; ``known_at`` gates
    ``ingested_at``. Raises ``FundamentalsRatioError`` only for malformed
    requests; economic problems are reported per ratio as UNAVAILABLE.
    """
    _aware(effective_at, "effective_at")
    _aware(known_at, "known_at")
    if known_at < effective_at:
        raise FundamentalsRatioError("known_before_effective")
    if evidence_ceiling not in (EvidenceTierV1.T0_SYNTHETIC, EvidenceTierV1.T1_RETROSPECTIVE):
        raise FundamentalsRatioError("evidence_ceiling_above_t1_refused")
    if not instrument_id:
        raise FundamentalsRatioError("instrument_id_required")
    if market is not None:
        _aware(market.observed_at, "market_observed_at")
    pool = tuple(facts)
    if any(af.filing.instrument_id != instrument_id for af in pool):
        raise FundamentalsRatioError("facts_from_other_instrument_refused")
    visible = tuple(
        af for af in pool
        if af.filing.research_available_at <= effective_at and af.filing.ingested_at <= known_at
    )
    results = tuple(
        _compute_one(r, visible, period_end, duration_class, effective_at, market) for r in RATIOS
    )
    set_hash = identity_hash_v1({
        "instrument_id": instrument_id, "period_end": period_end.isoformat(),
        "duration_class": duration_class.value, "effective_at": effective_at.isoformat(),
        "known_at": known_at.isoformat(), "evidence_ceiling": evidence_ceiling.value,
        "calculation_version": CALCULATION_VERSION, "concept_map_version": CONCEPT_MAP_VERSION,
        "results": [r.result_hash for r in results],
    })
    return RatioSetV1(
        instrument_id, period_end, duration_class, effective_at, known_at, evidence_ceiling,
        CALCULATION_VERSION, CONCEPT_MAP_VERSION, results, set_hash,
    )
