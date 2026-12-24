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
  Equal-rank facts must agree on value, unit, currency *and* provenance
  (filing, payload hash, timestamps); otherwise CONFLICTING_FACTS. Identical
  duplicates collapse deterministically (smallest fact id represents them and
  every duplicate id stays in the evidence), independent of input order.
* A line item maps to an explicit, versioned, ordered concept list. Aliases
  that disagree on value, unit or currency are a CONFLICT; there is no silent
  substitution, every agreeing alias is recorded, and a mapped concept reported
  under the wrong statement type is refused.
* A concept is an alias only when it means the same. Where a filer reports the parts of an item, or a
  broader item, but not the item itself, an explicit substitute (``SUBSTITUTES``) is calculated from the
  reported parts. It applies only when the item is not reported at all, needs every part, and always
  adds its limitation code to the result; a conflict or an invalid value is never papered over.
* Every input of one ratio must share one fiscal year/period label and one
  currency. Values are used as reported (no scaling, no split adjustment) and
  must be finite and within +/-1e24.

Market inputs
-------------
Valuation ratios are *annual fiscal-year* ratios (never TTM). They need a
``MarketObservationV1`` and the ``ProviderCapabilityV1`` of its source. There is
no caller-asserted "admitted" flag: the engine itself runs
``assess_capability_v1(PERSISTED_EVIDENCE)`` at ``known_at`` and checks that the
observation is bound to the requested instrument, the capability's provider,
endpoint, dataset (schema), currency and adjustment (RAW only by default,
because as-reported share counts and EPS are not split-adjusted), that its
content digest equals the recomputed digest of the observation, that
``observed_at <= effective_at`` and ``ingested_at <= known_at``, and that it is
not older than an explicit staleness policy. The observation must also be backed by
a ``MarketEvidenceRegistryV1`` entry whose stored raw payload bytes hash to
``raw_payload_sha256`` (so a bare, invented digest is refused), and the capability's
coverage must include the observation's asset class and start no later than it. The
registry is the authority boundary: it is to be populated only from the persisted,
immutable evidence store (wiring is a later slice); price-to-payload parsing is
provider-specific and is NOT done here: the payload is therefore not yet bound to the price,
instrument or time, the registry must never be exposed to untrusted callers, and a
provider-specific verifier is required before use beyond offline fixtures. The admitted evidence identity is
part of every dependent ratio's content hash.

Fail closed: every missing / invalid / incompatible input yields an
UNAVAILABLE result with stable reason codes. Nothing is defaulted, no tax rate
is assumed, and market price / enterprise value are never invented.

Numeric policy: ``Decimal`` only, quantized to 8 decimal places
(ROUND_HALF_EVEN) before hashing; arithmetic errors make a ratio UNAVAILABLE.
Evidence tier is derived (fundamentals T1; valuation additionally capped by the
admitted capability's ceiling), never asserted by the caller.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)
from enum import StrEnum
from typing import Any

from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.fundamentals import StatementType
from trade_platform.pit_fundamentals import AvailableFilingFact
from trade_platform.provider_capability_v1 import (
    AdjustmentV1,
    ProviderCapabilityError,
    ProviderCapabilityV1,
    PurposeV1,
    assess_capability_v1,
)
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

CALCULATION_VERSION = "sec-fundamentals-ratios-v2"
CONCEPT_MAP_VERSION = "us-gaap-concept-map-v4"
_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_ONE = Decimal(1)
_MAX_ABS = Decimal(10) ** 24
_MAX_PRICE = Decimal(10) ** 12
_MIN_PRICE = Decimal("1E-8")
_MAX_DIGITS = 40
_PRIOR_TOLERANCE_DAYS = 15
_SHA256_HEX = frozenset("0123456789abcdef")
_TIER_ORDER = (EvidenceTierV1.T0_SYNTHETIC, EvidenceTierV1.T1_RETROSPECTIVE)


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
    VALUE_OUT_OF_RANGE = "VALUE_OUT_OF_RANGE"
    SIGN_CONVENTION_VIOLATED = "SIGN_CONVENTION_VIOLATED"
    PERIOD_DURATION_UNSUPPORTED = "PERIOD_DURATION_UNSUPPORTED"
    ANNUAL_PERIOD_REQUIRED = "ANNUAL_PERIOD_REQUIRED"
    PRIOR_PERIOD_MISSING = "PRIOR_PERIOD_MISSING"
    PRIOR_PERIOD_AMBIGUOUS = "PRIOR_PERIOD_AMBIGUOUS"
    PERIOD_INCOMPATIBLE = "PERIOD_INCOMPATIBLE"
    ZERO_DENOMINATOR = "ZERO_DENOMINATOR"
    NON_POSITIVE_DENOMINATOR = "NON_POSITIVE_DENOMINATOR"
    TAX_RATE_INVALID = "TAX_RATE_INVALID"
    ARITHMETIC_INVALID = "ARITHMETIC_INVALID"
    EV_COMPONENT_MISSING = "EV_COMPONENT_MISSING"
    MARKET_INPUT_MISSING = "MARKET_INPUT_MISSING"
    MARKET_EVIDENCE_UNVERIFIED = "MARKET_EVIDENCE_UNVERIFIED"
    MARKET_CAPABILITY_MISSING = "MARKET_CAPABILITY_MISSING"
    MARKET_INPUT_NOT_ADMITTED = "MARKET_INPUT_NOT_ADMITTED"
    MARKET_BINDING_MISMATCH = "MARKET_BINDING_MISMATCH"
    MARKET_INSTRUMENT_MISMATCH = "MARKET_INSTRUMENT_MISMATCH"
    MARKET_DIGEST_INVALID = "MARKET_DIGEST_INVALID"
    MARKET_PRICE_INVALID = "MARKET_PRICE_INVALID"
    MARKET_TIMESTAMP_INVALID = "MARKET_TIMESTAMP_INVALID"
    MARKET_INPUT_FROM_THE_FUTURE = "MARKET_INPUT_FROM_THE_FUTURE"
    MARKET_INPUT_NOT_YET_KNOWN = "MARKET_INPUT_NOT_YET_KNOWN"
    MARKET_INPUT_STALE = "MARKET_INPUT_STALE"
    MARKET_ADJUSTMENT_INCOMPATIBLE = "MARKET_ADJUSTMENT_INCOMPATIBLE"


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
    LONG_TERM_DEBT = "LONG_TERM_DEBT"
    SHORT_TERM_BORROWINGS = "SHORT_TERM_BORROWINGS"
    FINANCE_LEASE_LIABILITY = "FINANCE_LEASE_LIABILITY"
    EQUITY = "EQUITY"
    MINORITY_INTEREST = "MINORITY_INTEREST"
    PREFERRED_EQUITY = "PREFERRED_EQUITY"
    SHARES_OUTSTANDING = "SHARES_OUTSTANDING"
    COST_OF_REVENUE = "COST_OF_REVENUE"
    LONG_TERM_DEBT_NONCURRENT = "LONG_TERM_DEBT_NONCURRENT"
    LONG_TERM_DEBT_CURRENT = "LONG_TERM_DEBT_CURRENT"
    PRODUCTIVE_ASSET_PURCHASES = "PRODUCTIVE_ASSET_PURCHASES"
    WEIGHTED_SHARES_DILUTED = "WEIGHTED_SHARES_DILUTED"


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
    positive: bool = False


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
    LineItemV1.COST_OF_REVENUE: _Spec(True, _M, _IS, (
        (_GAAP, "CostOfRevenue"), (_GAAP, "CostOfGoodsAndServicesSold")), non_negative=True),
    LineItemV1.GROSS_PROFIT: _Spec(True, _M, _IS, ((_GAAP, "GrossProfit"),)),
    LineItemV1.OPERATING_INCOME: _Spec(True, _M, _IS, ((_GAAP, "OperatingIncomeLoss"),)),
    LineItemV1.NET_INCOME: _Spec(True, _M, _IS, ((_GAAP, "NetIncomeLoss"),)),
    LineItemV1.PRETAX_INCOME: _Spec(True, _M, _IS, (
        (_GAAP, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"),)),
    LineItemV1.INCOME_TAX_EXPENSE: _Spec(True, _M, _IS, ((_GAAP, "IncomeTaxExpenseBenefit"),)),
    # InterestExpenseNonoperating is the same cost named after its place in the statement.
    LineItemV1.INTEREST_EXPENSE: _Spec(True, _M, _IS, (
        (_GAAP, "InterestExpense"), (_GAAP, "InterestExpenseNonoperating")), non_negative=True),
    LineItemV1.DEPRECIATION_AMORTIZATION: _Spec(True, _M, _CF, (
        (_GAAP, "DepreciationDepletionAndAmortization"),), non_negative=True),
    LineItemV1.OPERATING_CASH_FLOW: _Spec(True, _M, _CF, (
        (_GAAP, "NetCashProvidedByUsedInOperatingActivities"),)),
    LineItemV1.CAPEX: _Spec(True, _M, _CF, (
        (_GAAP, "PaymentsToAcquirePropertyPlantAndEquipment"),), non_negative=True),
    # Broader than CAPEX: also software and other intangible assets. One filer reports both with different values.
    LineItemV1.PRODUCTIVE_ASSET_PURCHASES: _Spec(True, _M, _CF, (
        (_GAAP, "PaymentsToAcquireProductiveAssets"),), non_negative=True),
    LineItemV1.EPS_DILUTED: _Spec(True, _P, _IS, ((_GAAP, "EarningsPerShareDiluted"),)),
    LineItemV1.WEIGHTED_SHARES_BASIC: _Spec(True, _S, _IS, (
        (_GAAP, "WeightedAverageNumberOfSharesOutstandingBasic"),), positive=True),
    # Shown and offered to the valuation calculator; no ratio uses it.
    LineItemV1.WEIGHTED_SHARES_DILUTED: _Spec(True, _S, _IS, (
        (_GAAP, "WeightedAverageNumberOfDilutedSharesOutstanding"),), positive=True),
    LineItemV1.CURRENT_ASSETS: _Spec(False, _M, _BS, ((_GAAP, "AssetsCurrent"),)),
    LineItemV1.CURRENT_LIABILITIES: _Spec(False, _M, _BS, ((_GAAP, "LiabilitiesCurrent"),)),
    LineItemV1.CASH: _Spec(False, _M, _BS, ((_GAAP, "CashAndCashEquivalentsAtCarryingValue"),)),
    LineItemV1.SHORT_TERM_INVESTMENTS: _Spec(False, _M, _BS, (
        (_GAAP, "ShortTermInvestments"), (_GAAP, "MarketableSecuritiesCurrent"))),
    LineItemV1.RECEIVABLES: _Spec(False, _M, _BS, ((_GAAP, "AccountsReceivableNetCurrent"),)),
    # LongTermDebt includes current maturities; it is NOT total debt.
    LineItemV1.LONG_TERM_DEBT: _Spec(False, _M, _BS, ((_GAAP, "LongTermDebt"),), non_negative=True),
    LineItemV1.LONG_TERM_DEBT_NONCURRENT: _Spec(False, _M, _BS, (
        (_GAAP, "LongTermDebtNoncurrent"),), non_negative=True),
    LineItemV1.LONG_TERM_DEBT_CURRENT: _Spec(False, _M, _BS, ((_GAAP, "LongTermDebtCurrent"),), non_negative=True),
    LineItemV1.SHORT_TERM_BORROWINGS: _Spec(False, _M, _BS, ((_GAAP, "ShortTermBorrowings"),), non_negative=True),
    LineItemV1.FINANCE_LEASE_LIABILITY: _Spec(False, _M, _BS, ((_GAAP, "FinanceLeaseLiability"),), non_negative=True),
    LineItemV1.EQUITY: _Spec(False, _M, _BS, ((_GAAP, "StockholdersEquity"),)),
    LineItemV1.MINORITY_INTEREST: _Spec(False, _M, _BS, ((_GAAP, "MinorityInterest"),)),
    LineItemV1.PREFERRED_EQUITY: _Spec(False, _M, _BS, ((_GAAP, "PreferredStockValue"),)),
    # The count on the cover page has its own later date, which the stored facts cannot hold, so the SEC reader leaves it out.
    # The count on the balance sheet belongs to the end of the period, like every other line.
    LineItemV1.SHARES_OUTSTANDING: _Spec(False, _S, _OT, (
        (_GAAP, "CommonStockSharesOutstanding"),), positive=True),
}


@dataclass(frozen=True, slots=True)
class _Substitute:
    parts: tuple[LineItemV1, ...]
    fn: Callable[[Mapping[LineItemV1, Decimal]], Decimal]
    limitation: str


#: What stands in for an item that a filing does not report. Versioned with CONCEPT_MAP_VERSION.
SUBSTITUTES: Mapping[LineItemV1, _Substitute] = {
    LineItemV1.GROSS_PROFIT: _Substitute(
        (LineItemV1.REVENUE, LineItemV1.COST_OF_REVENUE),
        lambda v: v[LineItemV1.REVENUE] - v[LineItemV1.COST_OF_REVENUE],
        "GROSS_PROFIT_CALCULATED_AS_REVENUE_MINUS_COST_OF_REVENUE"),
    LineItemV1.LONG_TERM_DEBT: _Substitute(
        (LineItemV1.LONG_TERM_DEBT_NONCURRENT, LineItemV1.LONG_TERM_DEBT_CURRENT),
        lambda v: v[LineItemV1.LONG_TERM_DEBT_NONCURRENT] + v[LineItemV1.LONG_TERM_DEBT_CURRENT],
        "LONG_TERM_DEBT_CALCULATED_AS_NONCURRENT_PLUS_CURRENT_PORTION"),
    LineItemV1.CAPEX: _Substitute(
        (LineItemV1.PRODUCTIVE_ASSET_PURCHASES,), lambda v: v[LineItemV1.PRODUCTIVE_ASSET_PURCHASES],
        "CAPEX_INCLUDES_SOFTWARE_AND_OTHER_INTANGIBLE_ASSETS"),
}


# --------------------------------------------------------------------------
# Market input: observation, policy, admission
# --------------------------------------------------------------------------


def _canonical_decimal(value: object) -> str:
    if isinstance(value, Decimal) and value.is_finite():
        return format(_ARITH.normalize(value), "f")
    return str(value)


@dataclass(frozen=True, slots=True)
class MarketObservationV1:
    """One observed price, as ingested. Carries no admission flag.

    ``content_sha256`` must equal :meth:`expected_content_sha256`, binding the
    digest to the verified observation content (including the provider payload
    hash). ``dataset_id`` must equal the capability's ``schema_id``.
    """

    instrument_id: str
    provider_id: str
    endpoint_id: str
    dataset_id: str
    price: Decimal
    currency: str
    adjustment: AdjustmentV1
    observed_at: datetime
    ingested_at: datetime
    raw_payload_sha256: str
    content_sha256: str

    def content_payload(self) -> dict[str, Any]:
        return {
            "kind": "market_observation_v1", "instrument_id": self.instrument_id,
            "provider_id": self.provider_id, "endpoint_id": self.endpoint_id,
            "dataset_id": self.dataset_id, "price": _canonical_decimal(self.price), "currency": self.currency,
            "adjustment": str(getattr(self.adjustment, "value", self.adjustment)),
            "observed_at": self.observed_at.isoformat(), "ingested_at": self.ingested_at.isoformat(),
            "raw_payload_sha256": self.raw_payload_sha256,
        }

    def expected_content_sha256(self) -> str:
        return identity_hash_v1(self.content_payload())


@dataclass(frozen=True, slots=True)
class MarketAdmissionPolicyV1:
    """Explicit staleness / adjustment policy for valuation inputs."""

    max_staleness: timedelta = timedelta(days=7)
    allowed_adjustments: frozenset[AdjustmentV1] = frozenset({AdjustmentV1.RAW})
    version: str = "market-admission-policy-v1"
    #: What the price may be used for. With ``READ_WHEN_SHOWN`` neither the price nor a result may be stored.
    purpose: PurposeV1 = PurposeV1.PERSISTED_EVIDENCE

    def __post_init__(self) -> None:
        if not isinstance(self.max_staleness, timedelta) or not (
            timedelta(0) < self.max_staleness <= timedelta(days=366)
        ):
            raise FundamentalsRatioError("market_policy_max_staleness_out_of_bounds")
        if not self.allowed_adjustments or not all(
            isinstance(a, AdjustmentV1) and a is not AdjustmentV1.UNKNOWN for a in self.allowed_adjustments
        ):
            raise FundamentalsRatioError("market_policy_adjustments_invalid")
        if self.purpose not in (PurposeV1.PERSISTED_EVIDENCE, PurposeV1.READ_WHEN_SHOWN):
            raise FundamentalsRatioError("market_policy_purpose_invalid")

    def identity(self) -> dict[str, Any]:
        return {
            "version": self.version, "max_staleness_seconds": int(self.max_staleness.total_seconds()),
            "allowed_adjustments": sorted(a.value for a in self.allowed_adjustments),
            **({} if self.purpose is PurposeV1.PERSISTED_EVIDENCE else {"purpose": self.purpose.value}),
        }


DEFAULT_MARKET_POLICY = MarketAdmissionPolicyV1()


@dataclass(frozen=True, slots=True)
class MarketEvidenceRegistryV1:
    """Raw provider payload bytes by SHA-256, as held by the immutable evidence store."""

    payloads: Mapping[str, bytes]

    def verifies(self, raw_payload_sha256: str) -> bool:
        payload = self.payloads.get(raw_payload_sha256)
        return (
            isinstance(payload, bytes) and len(payload) > 0
            and hashlib.sha256(payload).hexdigest() == raw_payload_sha256
        )

    @classmethod
    def of(cls, payloads: Iterable[bytes]) -> MarketEvidenceRegistryV1:
        return cls({hashlib.sha256(p).hexdigest(): p for p in payloads})


@dataclass(frozen=True, slots=True)
class MarketEvidenceV1:
    """Admitted market input identity; included in every dependent result hash."""

    observation: MarketObservationV1
    capability_hash: str
    policy_hash: str
    evidence_tier: EvidenceTierV1
    evidence_hash: str

    @property
    def price(self) -> Decimal:
        return self.observation.price

    @property
    def currency(self) -> str:
        return self.observation.currency


@dataclass(frozen=True, slots=True)
class MarketAdmissionV1:
    reasons: tuple[ReasonV1, ...]
    evidence: MarketEvidenceV1 | None


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _SHA256_HEX


def _utc(value: object) -> bool:
    return isinstance(value, datetime) and value.utcoffset() == timedelta(0)


def admit_market_observation_v1(
    observation: MarketObservationV1 | None,
    capability: ProviderCapabilityV1 | None,
    *,
    instrument_id: str,
    asset_class: str | None,
    registry: MarketEvidenceRegistryV1 | None,
    effective_at: datetime,
    known_at: datetime,
    policy: MarketAdmissionPolicyV1 = DEFAULT_MARKET_POLICY,
) -> MarketAdmissionV1:
    """Admit (or refuse, with reasons) a market observation for valuation use."""
    if observation is None:
        return MarketAdmissionV1((ReasonV1.MARKET_INPUT_MISSING,), None)
    reasons: set[ReasonV1] = set()
    if observation.instrument_id != instrument_id:
        reasons.add(ReasonV1.MARKET_INSTRUMENT_MISMATCH)
    price = observation.price
    if (
        not isinstance(price, Decimal) or isinstance(price, bool) or not price.is_finite()
        or price <= _ZERO or price > _MAX_PRICE or price < _MIN_PRICE
        or len(price.as_tuple().digits) > 30 or price.as_tuple().exponent < -12  # type: ignore[operator]
    ):
        reasons.add(ReasonV1.MARKET_PRICE_INVALID)
    if not _is_sha256(observation.raw_payload_sha256) or not _is_sha256(observation.content_sha256):
        reasons.add(ReasonV1.MARKET_DIGEST_INVALID)
    times_ok = _utc(observation.observed_at) and _utc(observation.ingested_at)
    if not times_ok:
        reasons.add(ReasonV1.MARKET_TIMESTAMP_INVALID)
    if not isinstance(observation.adjustment, AdjustmentV1):
        reasons.add(ReasonV1.MARKET_ADJUSTMENT_INCOMPATIBLE)
    if not reasons and observation.content_sha256 != observation.expected_content_sha256():
        reasons.add(ReasonV1.MARKET_DIGEST_INVALID)
    if registry is None or not registry.verifies(observation.raw_payload_sha256):
        reasons.add(ReasonV1.MARKET_EVIDENCE_UNVERIFIED)
    if times_ok:
        if observation.ingested_at < observation.observed_at:
            reasons.add(ReasonV1.MARKET_TIMESTAMP_INVALID)
        if observation.observed_at > effective_at:
            reasons.add(ReasonV1.MARKET_INPUT_FROM_THE_FUTURE)
        elif effective_at - observation.observed_at > policy.max_staleness:
            reasons.add(ReasonV1.MARKET_INPUT_STALE)
        if observation.ingested_at > known_at:
            reasons.add(ReasonV1.MARKET_INPUT_NOT_YET_KNOWN)
    if isinstance(observation.adjustment, AdjustmentV1) and observation.adjustment not in policy.allowed_adjustments:
        reasons.add(ReasonV1.MARKET_ADJUSTMENT_INCOMPATIBLE)
    cap_hash: str | None = None
    tier = EvidenceTierV1.T1_RETROSPECTIVE
    if capability is None:
        reasons.add(ReasonV1.MARKET_CAPABILITY_MISSING)
    else:
        if (
            (observation.provider_id, observation.endpoint_id) != capability.key
            or observation.dataset_id != capability.schema_id
            or observation.currency != capability.semantics.currency
            or observation.adjustment != capability.semantics.adjustment
        ):
            reasons.add(ReasonV1.MARKET_BINDING_MISMATCH)
        if asset_class is None or asset_class not in capability.coverage.asset_classes or (
            times_ok and capability.coverage.history_start is not None
            and observation.observed_at.date() < capability.coverage.history_start
        ):
            reasons.add(ReasonV1.MARKET_BINDING_MISMATCH)
        try:
            verdict = assess_capability_v1(
                capability, policy.purpose, as_of=known_at.astimezone(UTC))
            if not verdict.allowed:
                reasons.add(ReasonV1.MARKET_INPUT_NOT_ADMITTED)
            cap_hash = verdict.capability_hash
        except ProviderCapabilityError:
            reasons.add(ReasonV1.MARKET_INPUT_NOT_ADMITTED)
        if capability.evidence_tier_ceiling == EvidenceTierV1.T0_SYNTHETIC.value:
            tier = EvidenceTierV1.T0_SYNTHETIC
    if reasons or cap_hash is None:
        return MarketAdmissionV1(tuple(sorted(reasons, key=lambda r: r.value)), None)
    policy_hash = identity_hash_v1(policy.identity())
    evidence_hash = identity_hash_v1({
        "kind": "market_evidence_v1", "observation": observation.content_payload(),
        "content_sha256": observation.content_sha256, "capability_hash": cap_hash,
        "policy_hash": policy_hash, "evidence_tier": tier.value,
    })
    return MarketAdmissionV1((), MarketEvidenceV1(observation, cap_hash, policy_hash, tier, evidence_hash))


# --------------------------------------------------------------------------
# Result types
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RatioInputV1:
    line_item: str
    namespace: str
    concept: str
    value: Decimal
    unit: str
    currency: str | None
    #: every fact that agrees (duplicates and agreeing aliases), sorted
    fact_ids: tuple[str, ...]
    filing_record_ids: tuple[str, ...]
    agreeing_concepts: tuple[str, ...]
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
            "value": _canonical_decimal(self.value), "unit": self.unit, "currency": self.currency,
            "fact_ids": list(self.fact_ids), "filing_record_ids": list(self.filing_record_ids),
            "agreeing_concepts": list(self.agreeing_concepts), "filing_id": self.filing_id,
            "form_type": self.form_type,
            "period_start": self.reporting_period_start.isoformat(),
            "period_end": self.reporting_period_end.isoformat(),
            "fiscal_year": self.fiscal_year, "fiscal_period": self.fiscal_period,
            "revision": self.revision, "accepted_at": self.accepted_at.astimezone(UTC).isoformat(),
            "research_available_at": self.research_available_at.astimezone(UTC).isoformat(),
            "ingested_at": self.ingested_at.astimezone(UTC).isoformat(),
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
    market: MarketEvidenceV1 | None
    evidence_tier: EvidenceTierV1
    limitations: tuple[str, ...]
    result_hash: str


@dataclass(frozen=True, slots=True)
class RatioSetV1:
    instrument_id: str
    period_end: date
    duration_class: DurationClassV1
    effective_at: datetime
    known_at: datetime
    #: lowest tier among AVAILABLE results (T1 if none): derived, never caller-asserted
    evidence_tier: EvidenceTierV1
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


def _provenance(af: AvailableFilingFact) -> tuple[object, ...]:
    """Everything that must be identical for two equal-rank facts to be duplicates."""
    f, x = af.filing, af.fact
    return (
        x.as_reported_value, x.unit, x.currency, x.taxonomy_namespace, x.concept, x.statement_type,
        f.filing_id, f.form_type, f.accepted_at, f.reporting_period_start, f.reporting_period_end,
        f.fiscal_year, f.fiscal_period, f.revision, f.research_available_at, f.ingested_at,
        f.availability_policy_version, f.raw_payload_sha256,
    )


class _Unavailable(Exception):
    def __init__(self, reason: ReasonV1) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _validate_fact(spec: _Spec, af: AvailableFilingFact) -> None:
    fact = af.fact
    value = fact.as_reported_value
    if not isinstance(value, Decimal) or not value.is_finite():
        raise _Unavailable(ReasonV1.VALUE_NOT_FINITE)
    if value.copy_abs() > _MAX_ABS or len(value.as_tuple().digits) > _MAX_DIGITS:
        raise _Unavailable(ReasonV1.VALUE_OUT_OF_RANGE)
    if spec.unit is _Unit.SHARES:
        if fact.unit.lower() != "shares" or fact.currency is not None:
            raise _Unavailable(ReasonV1.UNIT_INVALID)
    else:
        if fact.currency is None:
            raise _Unavailable(ReasonV1.CURRENCY_UNKNOWN)
        expected = fact.currency if spec.unit is _Unit.MONETARY else f"{fact.currency}/shares"
        if fact.unit != expected:
            raise _Unavailable(ReasonV1.UNIT_INVALID)
    if spec.positive and value <= _ZERO:
        raise _Unavailable(ReasonV1.SIGN_CONVENTION_VIOLATED)
    if spec.non_negative and value < _ZERO:
        raise _Unavailable(ReasonV1.SIGN_CONVENTION_VIOLATED)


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
    # A name added to the map later was stored untyped (OTHER). It must not void the name that was typed.
    typed = [af for af in pool if af.fact.statement_type is not StatementType.OTHER]
    pool = typed or pool
    if any(af.fact.statement_type is not spec.statement for af in pool):
        raise _Unavailable(ReasonV1.STATEMENT_TYPE_MISMATCH)
    agreeing: list[AvailableFilingFact] = []
    first_group: list[AvailableFilingFact] | None = None
    for key in spec.concepts:  # declared alias order; first present is reported
        group = [af for af in pool if (af.fact.taxonomy_namespace, af.fact.concept) == key]
        if not group:
            continue
        top = max(_rank(af) for af in group)
        winners = [af for af in group if _rank(af) == top]
        if len({_provenance(af) for af in winners}) > 1:
            raise _Unavailable(ReasonV1.CONFLICTING_FACTS)
        for af in winners:
            _validate_fact(spec, af)
        if first_group is None:
            first_group = winners
        else:
            ref, cur = first_group[0].fact, winners[0].fact
            if (ref.as_reported_value, ref.unit, ref.currency) != (
                    cur.as_reported_value, cur.unit, cur.currency):
                raise _Unavailable(ReasonV1.CONFLICTING_FACTS)
        agreeing.extend(winners)
    assert first_group is not None  # nosec B101 - pool non-empty guarantees a group
    chosen = min(first_group, key=lambda af: str(af.fact.fact_id))
    f, x = chosen.filing, chosen.fact
    return RatioInputV1(
        line_item=item.value, namespace=x.taxonomy_namespace, concept=x.concept,
        value=x.as_reported_value, unit=x.unit, currency=x.currency,
        fact_ids=tuple(sorted({str(af.fact.fact_id) for af in agreeing})),
        filing_record_ids=tuple(sorted({str(af.filing.filing_record_id) for af in agreeing})),
        agreeing_concepts=tuple(sorted({af.fact.concept for af in agreeing})),
        filing_id=f.filing_id, form_type=f.form_type,
        reporting_period_start=f.reporting_period_start, reporting_period_end=f.reporting_period_end,
        fiscal_year=f.fiscal_year, fiscal_period=f.fiscal_period, revision=f.revision,
        accepted_at=f.accepted_at, research_available_at=f.research_available_at,
        ingested_at=f.ingested_at, availability_policy_version=f.availability_policy_version,
        raw_payload_sha256=f.raw_payload_sha256,
    )


# --------------------------------------------------------------------------
# Ratio definitions
# --------------------------------------------------------------------------

I = LineItemV1


@dataclass(frozen=True, slots=True)
class _Ctx:
    values: Mapping[LineItemV1, Decimal]
    market: MarketEvidenceV1 | None


def _pos(value: Decimal) -> Decimal:
    if value == _ZERO:
        raise _Unavailable(ReasonV1.ZERO_DENOMINATOR)
    if value < _ZERO:
        raise _Unavailable(ReasonV1.NON_POSITIVE_DENOMINATOR)
    return value


def _market(ctx: _Ctx) -> MarketEvidenceV1:
    if ctx.market is None:
        raise _Unavailable(ReasonV1.MARKET_INPUT_MISSING)
    return ctx.market


def _total_debt(v: Mapping[LineItemV1, Decimal]) -> Decimal:
    return v[I.LONG_TERM_DEBT] + v[I.SHORT_TERM_BORROWINGS] + v[I.FINANCE_LEASE_LIABILITY]


def _nopat(v: Mapping[LineItemV1, Decimal]) -> Decimal:
    rate = v[I.INCOME_TAX_EXPENSE] / _pos(v[I.PRETAX_INCOME])
    if not (_ZERO <= rate <= _ONE):
        raise _Unavailable(ReasonV1.TAX_RATE_INVALID)
    return v[I.OPERATING_INCOME] * (_ONE - rate)


def _invested_capital(v: Mapping[LineItemV1, Decimal]) -> Decimal:
    return _pos(_total_debt(v) + v[I.EQUITY] - v[I.CASH])


def _market_cap(ctx: _Ctx) -> Decimal:
    return _market(ctx).price * ctx.values[I.SHARES_OUTSTANDING]


def _ev_ebitda(ctx: _Ctx) -> Decimal:
    v = ctx.values
    enterprise = (
        _market_cap(ctx) + _total_debt(v) + v[I.MINORITY_INTEREST] + v[I.PREFERRED_EQUITY] - v[I.CASH]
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
    notes: tuple[str, ...] = field(default_factory=tuple)


def _v(ctx: _Ctx, item: LineItemV1) -> Decimal:
    return ctx.values[item]


_DEBT_NOTES = (
    "TOTAL_DEBT_IS_LONG_TERM_DEBT_PLUS_SHORT_TERM_BORROWINGS_PLUS_FINANCE_LEASES",
    "OPERATING_LEASES_EXCLUDED_CONSISTENT_WITH_US_GAAP_OPERATING_EXPENSE",
    "FINANCE_LEASE_OVERLAP_WITH_LONG_TERM_DEBT_NOT_VERIFIED",
    "OTHER_DEBT_TAGS_NOT_COVERED",
    "PREFERRED_AT_CARRYING_VALUE_NOT_LIQUIDATION_VALUE",
    "CASH_EXCLUDES_SHORT_TERM_INVESTMENTS",
)
_VALUATION_NOTES = ("ANNUAL_FISCAL_YEAR_BASIS_NOT_TTM",)
_SHARE_COUNT_NOTES = (*_VALUATION_NOTES, "SHARES_AT_PERIOD_END_NOT_AT_PRICE_DATE", "EVERY_SHARE_CLASS_VALUED_AT_THIS_PRICE")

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
    _Ratio("roe_annual_ending_equity", "net_income / ending stockholders equity; equity > 0 (annual only)",
           OriginV1.CALCULATED, "ratio", (I.NET_INCOME, I.EQUITY),
           lambda c: _v(c, I.NET_INCOME) / _pos(_v(c, I.EQUITY)), annual_only=True,
           notes=("ENDING_BALANCE_NOT_AVERAGE",)),
    _Ratio("roic_annual_ending_capital",
           "operating_income*(1 - income_tax/pretax_income) / (total_debt + equity - cash); "
           "total_debt = long_term_debt + short_term_borrowings + finance_lease_liability (all reported); "
           "pretax > 0, 0 <= tax rate <= 1, invested capital > 0 (annual only)",
           OriginV1.CALCULATED, "ratio",
           (I.OPERATING_INCOME, I.INCOME_TAX_EXPENSE, I.PRETAX_INCOME, I.LONG_TERM_DEBT,
            I.SHORT_TERM_BORROWINGS, I.FINANCE_LEASE_LIABILITY, I.EQUITY, I.CASH),
           lambda c: _nopat(c.values) / _invested_capital(c.values), annual_only=True,
           notes=_DEBT_NOTES + ("ENDING_BALANCE_NOT_AVERAGE",)),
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
    _Ratio("long_term_debt_to_equity",
           "long_term_debt (incl. current maturities) / stockholders equity; equity > 0",
           OriginV1.CALCULATED, "ratio", (I.LONG_TERM_DEBT, I.EQUITY),
           lambda c: _v(c, I.LONG_TERM_DEBT) / _pos(_v(c, I.EQUITY)),
           notes=("DEBT_COVERAGE_INCOMPLETE_LONG_TERM_DEBT_ONLY_NOT_TOTAL_DEBT",)),
    _Ratio("interest_coverage", "operating_income / interest_expense; interest expense > 0",
           OriginV1.CALCULATED, "ratio", (I.OPERATING_INCOME, I.INTEREST_EXPENSE),
           lambda c: _v(c, I.OPERATING_INCOME) / _pos(_v(c, I.INTEREST_EXPENSE))),
    _Ratio("eps_diluted_reported", "diluted EPS as reported by the filer", OriginV1.PUBLISHED,
           "currency_per_share", (I.EPS_DILUTED,), lambda c: _v(c, I.EPS_DILUTED)),
    _Ratio("net_income_per_basic_share_calculated",
           "net_income / weighted average basic shares; shares > 0. Not reported EPS: income available "
           "to common shareholders is not established",
           OriginV1.CALCULATED, "currency_per_share", (I.NET_INCOME, I.WEIGHTED_SHARES_BASIC),
           lambda c: _v(c, I.NET_INCOME) / _pos(_v(c, I.WEIGHTED_SHARES_BASIC)),
           notes=("NOT_REPORTED_EPS", "INCOME_AVAILABLE_TO_COMMON_NOT_ESTABLISHED")),
    _Ratio("pe_annual", "price / reported diluted EPS (fiscal year); EPS > 0; admitted point-in-time price",
           OriginV1.CALCULATED, "ratio", (I.EPS_DILUTED,),
           lambda c: _market(c).price / _pos(_v(c, I.EPS_DILUTED)),
           annual_only=True, needs_market=True, notes=_VALUATION_NOTES),
    _Ratio("ps_annual", "price * shares_outstanding / fiscal-year revenue; revenue > 0",
           OriginV1.CALCULATED, "ratio", (I.SHARES_OUTSTANDING, I.REVENUE),
           lambda c: _market_cap(c) / _pos(_v(c, I.REVENUE)), annual_only=True, needs_market=True,
           notes=_SHARE_COUNT_NOTES),
    _Ratio("pb_annual", "price * shares_outstanding / ending stockholders equity; equity > 0",
           OriginV1.CALCULATED, "ratio", (I.SHARES_OUTSTANDING, I.EQUITY),
           lambda c: _market_cap(c) / _pos(_v(c, I.EQUITY)), annual_only=True, needs_market=True,
           notes=_SHARE_COUNT_NOTES),
    _Ratio("ev_ebitda_annual",
           "(price*shares + total_debt + minority_interest + preferred_equity - cash) / "
           "(fiscal-year operating_income + D&A); total_debt = long_term_debt + short_term_borrowings + "
           "finance_lease_liability; every component must be reported; EV and EBITDA > 0",
           OriginV1.CALCULATED, "ratio",
           (I.SHARES_OUTSTANDING, I.LONG_TERM_DEBT, I.SHORT_TERM_BORROWINGS, I.FINANCE_LEASE_LIABILITY,
            I.MINORITY_INTEREST, I.PREFERRED_EQUITY, I.CASH, I.OPERATING_INCOME,
            I.DEPRECIATION_AMORTIZATION),
           _ev_ebitda, annual_only=True, needs_market=True, notes=_SHARE_COUNT_NOTES + _DEBT_NOTES),
)

_EV_ITEMS = {I.MINORITY_INTEREST, I.PREFERRED_EQUITY, I.SHORT_TERM_BORROWINGS, I.FINANCE_LEASE_LIABILITY}

_BASE_LIMITATIONS = (
    "AVAILABILITY_IS_PLATFORM_DERIVED_NOT_SEC_PUBLISHED",
    "VALUES_AS_REPORTED_NO_SCALE_OR_SPLIT_ADJUSTMENT",
    "RETROSPECTIVE_EVIDENCE_CEILING_T1",
)


_ARITH = Context(
    prec=60, rounding=ROUND_HALF_EVEN, Emin=-999, Emax=999,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


def _quantize(value: Decimal) -> Decimal:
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
    market: MarketEvidenceV1 | None, tier: EvidenceTierV1,
) -> RatioResultV1:
    reason_t = tuple(sorted(set(reasons), key=lambda r: r.value))
    input_t = tuple(sorted(inputs, key=lambda i: (i.line_item, i.reporting_period_end)))
    limit_t = tuple(sorted(set(limitations)))
    digest = identity_hash_v1({
        "ratio_id": ratio.ratio_id, "formula": ratio.formula, "origin": ratio.origin.value,
        "status": status.value, "value": None if value is None else str(value),
        "unit": ratio.unit, "reasons": [r.value for r in reason_t],
        "inputs": [i.identity() for i in input_t],
        "market_evidence_hash": None if market is None else market.evidence_hash,
        "evidence_tier": tier.value, "limitations": list(limit_t),
        "calculation_version": CALCULATION_VERSION,
    })
    return RatioResultV1(
        ratio.ratio_id, ratio.formula, ratio.origin, status, value, ratio.unit,
        reason_t, input_t, market, tier, limit_t, digest,
    )


def _compute_one(
    ratio: _Ratio, visible: tuple[AvailableFilingFact, ...], period_end: date,
    cls: DurationClassV1, admission: MarketAdmissionV1,
) -> RatioResultV1:
    limitations: set[str] = set(_BASE_LIMITATIONS) | set(ratio.notes)
    tier = EvidenceTierV1.T1_RETROSPECTIVE
    market = admission.evidence if ratio.needs_market else None
    if market is not None and market.evidence_tier is EvidenceTierV1.T0_SYNTHETIC:
        tier = EvidenceTierV1.T0_SYNTHETIC
    resolved: dict[LineItemV1, RatioInputV1] = {}
    reasons: list[ReasonV1] = []
    if ratio.annual_only and cls is not DurationClassV1.ANNUAL:
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, [ReasonV1.ANNUAL_PERIOD_REQUIRED],
                      [], limitations, None, tier)
    substituted: list[LineItemV1] = []
    for item in ratio.items:
        try:
            try:
                resolved[item] = _resolve(item, visible, period_end, cls)
            except _Unavailable as exc:
                if exc.reason is not ReasonV1.INPUT_MISSING or item not in SUBSTITUTES:
                    raise
                for part in SUBSTITUTES[item].parts:
                    if part not in resolved:
                        resolved[part] = _resolve(part, visible, period_end, cls)
                substituted.append(item)
                limitations.add(SUBSTITUTES[item].limitation)
        except _Unavailable as exc:
            missing_ev = (
                ratio.ratio_id == "ev_ebitda_annual" and exc.reason is ReasonV1.INPUT_MISSING
                and item in _EV_ITEMS
            )
            reasons.append(ReasonV1.EV_COMPONENT_MISSING if missing_ev else exc.reason)
    inputs = list(resolved.values())
    if ratio.needs_market:
        reasons.extend(admission.reasons)
    if len({(i.fiscal_year, i.fiscal_period) for i in inputs}) > 1:
        reasons.append(ReasonV1.PERIOD_INCOMPATIBLE)
    prior: RatioInputV1 | None = None
    if ratio.growth_of is not None and not reasons:
        try:
            prior = _resolve(ratio.growth_of, visible, _prior_end(visible, period_end, cls), cls)
            current = resolved[ratio.growth_of]
            if (prior.fiscal_year != current.fiscal_year - 1
                    or prior.fiscal_period != current.fiscal_period
                    or prior.currency != current.currency):
                raise _Unavailable(ReasonV1.PERIOD_INCOMPATIBLE)
            inputs.append(prior)
        except _Unavailable as exc:
            reasons.append(exc.reason)
    currencies = {i.currency for i in inputs if i.currency is not None}
    if market is not None:
        currencies.add(market.currency)
    if len(currencies) > 1:
        reasons.append(ReasonV1.CURRENCY_MISMATCH)
    if len({i.filing_id for i in inputs}) > 1:
        limitations.add("INPUTS_FROM_MULTIPLE_FILINGS")
    if any(i.form_type.endswith("/A") or i.revision > 0 for i in inputs):
        limitations.add("AMENDED_OR_REVISED_FILING_USED")
    if market is not None:
        limitations.add("MARKET_INPUT_ADMITTED_VIA_PROVIDER_CAPABILITY_ASSESSMENT")
    if reasons:
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, reasons, inputs, limitations, None, tier)
    values = {item: r.value for item, r in resolved.items()}
    try:
        with localcontext(_ARITH):
            for item in substituted:
                values[item] = SUBSTITUTES[item].fn(values)
            if ratio.growth_of is not None:
                assert prior is not None  # nosec B101 - set above when no reasons
                value = values[ratio.growth_of] / _pos(prior.value) - _ONE
            else:
                value = ratio.fn(_Ctx(values, market))
            value = _quantize(value)
            if not value.is_finite():
                raise _Unavailable(ReasonV1.ARITHMETIC_INVALID)
    except _Unavailable as exc:
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, [exc.reason], inputs, limitations, None, tier)
    except ArithmeticError:  # decimal.InvalidOperation / Overflow / DivisionByZero
        return _build(ratio, RatioStatusV1.UNAVAILABLE, None, [ReasonV1.ARITHMETIC_INVALID],
                      inputs, limitations, None, tier)
    return _build(ratio, RatioStatusV1.AVAILABLE, value, [], inputs, limitations, market, tier)


def compute_ratio_set_v1(
    facts: Iterable[AvailableFilingFact],
    *,
    instrument_id: str,
    period_end: date,
    duration_class: DurationClassV1,
    effective_at: datetime,
    known_at: datetime,
    market_observation: MarketObservationV1 | None = None,
    market_capability: ProviderCapabilityV1 | None = None,
    market_asset_class: str | None = None,
    market_registry: MarketEvidenceRegistryV1 | None = None,
    market_policy: MarketAdmissionPolicyV1 = DEFAULT_MARKET_POLICY,
) -> RatioSetV1:
    """Compute every ratio for one instrument / reporting period / as-of pair.

    ``effective_at`` gates ``research_available_at`` (and the market
    observation time); ``known_at`` gates ``ingested_at`` for filings and the
    market observation. Raises ``FundamentalsRatioError`` only for malformed
    requests; economic problems are reported per ratio as UNAVAILABLE.
    """
    _aware(effective_at, "effective_at")
    _aware(known_at, "known_at")
    if known_at < effective_at:
        raise FundamentalsRatioError("known_before_effective")
    if not instrument_id:
        raise FundamentalsRatioError("instrument_id_required")
    pool = tuple(facts)
    if any(af.filing.instrument_id != instrument_id for af in pool):
        raise FundamentalsRatioError("facts_from_other_instrument_refused")
    visible = tuple(
        af for af in pool
        if af.filing.research_available_at <= effective_at and af.filing.ingested_at <= known_at
    )
    admission = admit_market_observation_v1(
        market_observation, market_capability, instrument_id=instrument_id,
        asset_class=market_asset_class, registry=market_registry,
        effective_at=effective_at, known_at=known_at, policy=market_policy)
    results = tuple(_compute_one(r, visible, period_end, duration_class, admission) for r in RATIOS)
    available_tiers = [r.evidence_tier for r in results if r.status is RatioStatusV1.AVAILABLE]
    set_tier = min(available_tiers, key=_TIER_ORDER.index) if available_tiers else EvidenceTierV1.T1_RETROSPECTIVE
    set_hash = identity_hash_v1({
        "instrument_id": instrument_id, "period_end": period_end.isoformat(),
        "duration_class": duration_class.value, "effective_at": effective_at.astimezone(UTC).isoformat(),
        "known_at": known_at.astimezone(UTC).isoformat(), "evidence_tier": set_tier.value,
        "calculation_version": CALCULATION_VERSION, "concept_map_version": CONCEPT_MAP_VERSION,
        "results": [r.result_hash for r in results],
    })
    return RatioSetV1(
        instrument_id, period_end, duration_class, effective_at, known_at, set_tier,
        CALCULATION_VERSION, CONCEPT_MAP_VERSION, results, set_hash,
    )


@dataclass(frozen=True, slots=True)
class LineItemResolutionV1:
    """One line item of one reporting period, resolved exactly as the ratio engine resolves it."""

    line_item: LineItemV1
    statement: StatementType
    flow: bool
    resolved: RatioInputV1 | None
    reason: ReasonV1 | None


def resolve_line_items_v1(
    facts: Iterable[AvailableFilingFact],
    *,
    instrument_id: str,
    period_end: date,
    duration_class: DurationClassV1,
    effective_at: datetime,
    known_at: datetime,
) -> tuple[LineItemResolutionV1, ...]:
    """Every mapped line item for one period under the engine's own visibility and selection rules.

    This is the engine's ``_resolve`` (restatement ranking, conflict refusal, unit and sign validation)
    exposed read-only so a statement history reconciles with the ratios by construction. It computes no
    value of its own; an unresolvable item carries its stable reason and is never defaulted.
    """
    _aware(effective_at, "effective_at")
    _aware(known_at, "known_at")
    if known_at < effective_at:
        raise FundamentalsRatioError("known_before_effective")
    if not instrument_id:
        raise FundamentalsRatioError("instrument_id_required")
    pool = tuple(facts)
    if any(af.filing.instrument_id != instrument_id for af in pool):
        raise FundamentalsRatioError("facts_from_other_instrument_refused")
    visible = tuple(
        af for af in pool
        if af.filing.research_available_at <= effective_at and af.filing.ingested_at <= known_at
    )
    out: list[LineItemResolutionV1] = []
    for item, spec in CONCEPT_MAP.items():
        try:
            out.append(LineItemResolutionV1(
                item, spec.statement, spec.flow, _resolve(item, visible, period_end, duration_class), None))
        except _Unavailable as exc:
            out.append(LineItemResolutionV1(item, spec.statement, spec.flow, None, exc.reason))
    return tuple(out)
