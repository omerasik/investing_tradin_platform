"""Point-in-time, research-only long-term investment analysis.

The module produces immutable evidence and review candidates.  It deliberately
has no signal, order, broker, or capital-allocation execution interface.

Company quality is reported as four measured ratios, each with its own availability
and reason. There is deliberately no composite: the 0-100 score of the retired
``transparent-company-quality-v2`` formula used weights and scales with no recorded
basis. Analyses stored under that formula are immutable audit records; ``load_analysis``
still verifies their hashes and marks the score as withdrawn, and the formula version
inside the hashed quality payload is what tells old from new.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from enum import StrEnum
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from .fundamentals_ratio_engine_v1 import DurationClassV1, _duration_class
from .persistence import PostgresDatabase
from .pit_fundamentals import AvailableFilingFact, FundamentalFiling
from .pit_macro import PitMacroObservation


class InvestmentEngineV2Error(ValueError):
    pass


#: First and last day of a filing's reporting period.
ReportingPeriod = tuple[date, date]


class InvestmentEvidenceState(StrEnum):
    MEASURED = "MEASURED"
    UNAVAILABLE = "UNAVAILABLE"


class InvestmentReviewStatus(StrEnum):
    BLOCKED = "BLOCKED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class ThesisResearchStatus(StrEnum):
    RESEARCH_ONLY = "RESEARCH_ONLY"
    RETIRED = "RETIRED"


class RuleOperator(StrEnum):
    BELOW = "BELOW"
    ABOVE = "ABOVE"


class RulePeriodBasis(StrEnum):
    """The reporting-period length a fundamental threshold is stated for.

    These are the platform's two duration classes. A year-to-date figure of six or nine
    months is neither, so no rule is compared with one.
    """

    ANNUAL = "ANNUAL"
    QUARTER = "QUARTER"


FIXTURE_LIMITATIONS = (
    "DETERMINISTIC_ATTRIBUTED_FIXTURE_ONLY",
    "NOT_INVESTMENT_RECOMMENDATION",
    "NO_EXECUTION_AUTHORITY",
)

QUALITY_FORMULA_VERSION = "company-quality-ratios-v3"
RETIRED_SCORED_QUALITY_FORMULA_VERSION = "transparent-company-quality-v2"
QUALITY_SCORE_WITHDRAWN = "COMPANY_QUALITY_SCORE_WITHDRAWN_NO_RECORDED_BASIS"

# Each ratio needs only its own inputs; the last input named is the denominator.
QUALITY_RATIO_INPUTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("operating_margin", ("operating_income", "revenue")),
    ("free_cash_flow_margin", ("operating_cash_flow", "capital_expenditures", "revenue")),
    ("roic", ("operating_income", "tax_rate", "invested_capital")),
    ("debt_to_revenue", ("total_debt", "revenue")),
)

# Records written before this marker existed name no instrument and no schema.
ANALYSIS_SCHEMA_VERSION = "investment-analysis-v3"

# Marks the valuation evidence that names its reason and its cash-flow period, and never
# divides by a share count older than the cash flow (v3 did not check that).
VALUATION_EVIDENCE_SCHEMA_VERSION = "annual-cash-flow-valuation-v4"

# Marks the drift evidence that shows, per rule, the period and source compared.
DRIFT_EVIDENCE_SCHEMA_VERSION = "period-bound-drift-v3"

QUALITY_REQUIRED_METRICS = frozenset(
    {
        "revenue",
        "operating_income",
        "operating_cash_flow",
        "capital_expenditures",
        "total_debt",
        "shares_outstanding",
        "tax_rate",
        "invested_capital",
    }
)

# Many companies pay no dividend and buy back no shares, and then report no such fact.
# Absence is listed as missing, never read as zero, and blocks only a thesis that asks for it.
QUALITY_OPTIONAL_METRICS = frozenset({"dividends_paid", "share_repurchases"})

THESIS_SCHEMA_VERSION = "investment-thesis-v3"
# Theses of this schema were forced to require the optional metrics above. It is kept to
# verify and re-analyse stored theses; ``publish_thesis`` accepts no new one.
RETIRED_THESIS_SCHEMA_VERSION = "investment-thesis-v2"

# The retired policy and candidate schemas hashed values as they were written. They have
# no column of their own, so whoever rebuilds a stored record has to name its schema.
POLICY_SCHEMA_VERSION = "investment-policy-v3"
RETIRED_POLICY_SCHEMA_VERSION = "investment-policy-v2"
CANDIDATE_SCHEMA_VERSION = "investment-rebalance-v3"
RETIRED_CANDIDATE_SCHEMA_VERSION = "investment-rebalance-v2"


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvestmentEngineV2Error(f"{name}_must_be_timezone_aware")


def _canonical(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _digest(payload: object) -> str:
    return hashlib.sha256(_canonical(payload).encode()).hexdigest()


def _instant(value: datetime, *, retired: bool = False) -> str:
    """One text per instant. Retired schemas hashed the offset the caller happened to use."""
    return str(value if retired else value.astimezone(UTC))


def _decimal(value: Decimal, *, retired: bool = False) -> str:
    """One exact text per NUMERIC value, independent of database scale.

    Retired schemas rounded to 28 digits here, so two longer values could hash alike.
    """
    if not value.is_finite():
        raise InvestmentEngineV2Error("non_finite_investment_decimal")
    if value == 0:
        return "0"
    if retired:
        with localcontext() as context:
            context.prec = 28
            return format(value.normalize(), "f")
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _period_payload(period: ReportingPeriod | None) -> dict[str, str] | None:
    return None if period is None else {"start": period[0].isoformat(), "end": period[1].isoformat()}


def _numeric_12(value: Decimal) -> Decimal:
    """Quantize to the scale of a ``NUMERIC(p,12)`` column, before hashing."""
    try:
        with localcontext() as context:
            context.prec = 60
            return value.quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN)
    except InvalidOperation as error:
        raise InvestmentEngineV2Error("investment_decimal_not_storable") from error


@dataclass(frozen=True, slots=True)
class InvalidationRuleV2:
    metric: str
    operator: RuleOperator
    threshold: Decimal
    period_basis: RulePeriodBasis | None = None

    @property
    def is_macro(self) -> bool:
        return self.metric.startswith("macro:")

    def validate(self) -> None:
        if not self.metric.strip() or not self.threshold.is_finite():
            raise InvestmentEngineV2Error("invalid_invalidation_rule")

    def breached(self, value: Decimal) -> bool:
        return value < self.threshold if self.operator is RuleOperator.BELOW else value > self.threshold


@dataclass(frozen=True, slots=True)
class ValuationAssumptionsV2:
    growth_rate: Decimal
    discount_rate: Decimal
    terminal_growth_rate: Decimal
    forecast_years: int
    model_version: str = "finite-dcf-v2"

    def validate(self) -> None:
        if (
            not self.model_version.strip()
            or self.forecast_years < 1
            or self.growth_rate <= Decimal("-1")
            or self.discount_rate <= self.terminal_growth_rate
            or self.discount_rate <= Decimal("-1")
        ):
            raise InvestmentEngineV2Error("invalid_valuation_assumptions")


@dataclass(frozen=True, slots=True)
class InvestmentThesisVersionV2:
    thesis_id: UUID
    instrument_id: UUID
    pit_instrument_id: str
    version: str
    statement: str
    horizon_days: int
    catalysts: tuple[str, ...]
    risks: tuple[str, ...]
    invalidation_rules: tuple[InvalidationRuleV2, ...]
    required_fundamental_metrics: tuple[str, ...]
    required_macro_series: tuple[str, ...]
    valuation: ValuationAssumptionsV2
    created_at: datetime
    knowledge_cutoff: datetime
    implementation_version: str
    status: ThesisResearchStatus = ThesisResearchStatus.RESEARCH_ONLY
    parent_thesis_id: UUID | None = None
    limitations: tuple[str, ...] = FIXTURE_LIMITATIONS
    thesis_schema_version: str = THESIS_SCHEMA_VERSION

    @property
    def retired_schema(self) -> bool:
        return self.thesis_schema_version == RETIRED_THESIS_SCHEMA_VERSION

    def validate(self) -> None:
        for value in (
            self.pit_instrument_id,
            self.version,
            self.statement,
            self.implementation_version,
            self.thesis_schema_version,
        ):
            if not value.strip():
                raise InvestmentEngineV2Error("invalid_thesis_identity")
        _aware(self.created_at, "thesis_created_at")
        _aware(self.knowledge_cutoff, "thesis_knowledge_cutoff")
        if self.thesis_schema_version not in {THESIS_SCHEMA_VERSION, RETIRED_THESIS_SCHEMA_VERSION}:
            raise InvestmentEngineV2Error("unknown_thesis_schema")
        mandatory = QUALITY_REQUIRED_METRICS | (QUALITY_OPTIONAL_METRICS if self.retired_schema else frozenset())
        if (
            self.horizon_days < 1
            or self.knowledge_cutoff > self.created_at
            or not self.catalysts
            or not self.risks
            or not self.invalidation_rules
            or not self.required_fundamental_metrics
            or not mandatory.issubset(self.required_fundamental_metrics)
            or len(set(self.required_fundamental_metrics)) != len(self.required_fundamental_metrics)
            or len(set(self.required_macro_series)) != len(self.required_macro_series)
            or not self.limitations
        ):
            raise InvestmentEngineV2Error("invalid_thesis_contract")
        for rule in self.invalidation_rules:
            rule.validate()
            # Retired theses could not state a basis; a macro release has its own period.
            expects_basis = not self.retired_schema and not rule.is_macro
            if expects_basis != isinstance(rule.period_basis, RulePeriodBasis):
                raise InvestmentEngineV2Error("invalid_invalidation_rule_period_basis")
        self.valuation.validate()

    def contract(self) -> dict[str, object]:
        return {
            "statement": self.statement,
            "horizon_days": self.horizon_days,
            "catalysts": self.catalysts,
            "risks": self.risks,
            "invalidation_rules": tuple(
                {"metric": rule.metric, "operator": rule.operator.value, "threshold": _decimal(rule.threshold, retired=self.retired_schema)}
                | ({} if self.retired_schema else {"period_basis": rule.period_basis})
                for rule in self.invalidation_rules
            ),
            "required_fundamental_metrics": self.required_fundamental_metrics,
            "required_macro_series": self.required_macro_series,
            "valuation": {
                "growth_rate": _decimal(self.valuation.growth_rate, retired=self.retired_schema),
                "discount_rate": _decimal(self.valuation.discount_rate, retired=self.retired_schema),
                "terminal_growth_rate": _decimal(self.valuation.terminal_growth_rate, retired=self.retired_schema),
                "forecast_years": self.valuation.forecast_years,
                "model_version": self.valuation.model_version,
            },
            "implementation_version": self.implementation_version,
            "limitations": self.limitations,
        }

    def content_hash(self) -> str:
        return _digest(
            {
                "thesis_id": self.thesis_id,
                "instrument_id": self.instrument_id,
                "pit_instrument_id": self.pit_instrument_id,
                "version": self.version,
                "parent_thesis_id": self.parent_thesis_id,
                "status": self.status.value,
                "created_at": _instant(self.created_at, retired=self.retired_schema),
                "knowledge_cutoff": _instant(self.knowledge_cutoff, retired=self.retired_schema),
                "schema": self.thesis_schema_version,
                "contract": self.contract(),
            }
        )


@dataclass(frozen=True, slots=True)
class MetricObservationV2:
    name: str
    state: InvestmentEvidenceState
    value: Decimal | None
    unit: str
    source_fact_ids: tuple[UUID, ...]
    reason: str | None = None
    period: ReportingPeriod | None = None

    def validate(self) -> None:
        if not self.name.strip() or not self.unit.strip():
            raise InvestmentEngineV2Error("invalid_investment_metric")
        if (self.state is InvestmentEvidenceState.UNAVAILABLE) != bool(self.reason and self.reason.strip()):
            raise InvestmentEngineV2Error("investment_metric_reason_mismatch")
        if self.state is InvestmentEvidenceState.UNAVAILABLE:
            if self.value is not None or self.source_fact_ids:
                raise InvestmentEngineV2Error("unavailable_investment_metric_has_evidence")
        elif self.value is None or not self.value.is_finite() or not self.source_fact_ids:
            raise InvestmentEngineV2Error("measured_investment_metric_missing_evidence")


@dataclass(frozen=True, slots=True)
class CompanyQualityEvidenceV2:
    """Measured company ratios. MEASURED only when every ratio and required input is."""

    state: InvestmentEvidenceState
    formula_version: str
    metrics: tuple[MetricObservationV2, ...]
    missing_metrics: tuple[str, ...]
    missing_optional_metrics: tuple[str, ...]
    content_hash: str = field(init=False)
    evidence_id: UUID = field(init=False)

    def __post_init__(self) -> None:
        for metric in self.metrics:
            metric.validate()
        complete = not self.missing_metrics and all(
            metric.state is InvestmentEvidenceState.MEASURED for metric in self.metrics
        )
        if (
            self.formula_version != QUALITY_FORMULA_VERSION
            or tuple(metric.name for metric in self.metrics) != tuple(name for name, _ in QUALITY_RATIO_INPUTS)
            or (self.state is InvestmentEvidenceState.MEASURED) != complete
            or not QUALITY_OPTIONAL_METRICS.issuperset(self.missing_optional_metrics)
            or any((item.state is InvestmentEvidenceState.MEASURED) != (item.period is not None) for item in self.metrics)
        ):
            raise InvestmentEngineV2Error("invalid_company_quality_evidence")
        payload = self.payload()
        content_hash = _digest(payload)
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "evidence_id", uuid5(NAMESPACE_URL, f"investment-quality:{content_hash}"))

    def payload(self) -> dict[str, object]:
        return {
            "state": self.state.value,
            "formula_version": self.formula_version,
            "metrics": tuple(
                {
                    "name": item.name,
                    "state": item.state.value,
                    "value": None if item.value is None else _decimal(item.value),
                    "unit": item.unit,
                    "source_fact_ids": tuple(str(value) for value in item.source_fact_ids),
                    "reason": item.reason,
                    "period": _period_payload(item.period),
                }
                for item in self.metrics
            ),
            "missing_metrics": self.missing_metrics,
            "missing_optional_metrics": self.missing_optional_metrics,
        }


@dataclass(frozen=True, slots=True)
class ValuationEvidenceV2:
    state: InvestmentEvidenceState
    intrinsic_value_per_share: Decimal | None
    currency: str | None
    model_version: str
    source_fact_ids: tuple[UUID, ...]
    assumption_manifest: dict[str, str]
    reason: str | None = None
    cash_flow_period: ReportingPeriod | None = None
    content_hash: str = field(init=False)
    evidence_id: UUID = field(init=False)

    def __post_init__(self) -> None:
        if (
            not self.model_version.strip()
            or (self.state is InvestmentEvidenceState.UNAVAILABLE)
            != (self.intrinsic_value_per_share is None)
            or (self.state is InvestmentEvidenceState.UNAVAILABLE) != bool(self.reason and self.reason.strip())
            or (self.state is InvestmentEvidenceState.MEASURED) != (self.cash_flow_period is not None)
            or (self.state is InvestmentEvidenceState.MEASURED and (not self.currency or not self.source_fact_ids))
        ):
            raise InvestmentEngineV2Error("invalid_valuation_evidence")
        content_hash = _digest(self.payload())
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "evidence_id", uuid5(NAMESPACE_URL, f"investment-valuation:{content_hash}"))

    def payload(self) -> dict[str, object]:
        return {
            "state": self.state.value,
            "intrinsic_value_per_share": None if self.intrinsic_value_per_share is None else _decimal(self.intrinsic_value_per_share),
            "currency": self.currency,
            "model_version": self.model_version,
            "source_fact_ids": tuple(str(value) for value in self.source_fact_ids),
            "assumption_manifest": self.assumption_manifest,
            "evidence_schema": VALUATION_EVIDENCE_SCHEMA_VERSION,
            "reason": self.reason,
            "cash_flow_period": _period_payload(self.cash_flow_period),
            "limitation": "MODEL_OUTPUT_NOT_PRICE_TARGET_OR_RECOMMENDATION",
        }


@dataclass(frozen=True, slots=True)
class RuleEvaluationV2:
    """One invalidation rule against one observation, or the reason there is none."""

    rule: InvalidationRuleV2
    value: Decimal | None
    period: ReportingPeriod | None
    source_id: UUID | None
    reason: str | None = None

    def __post_init__(self) -> None:
        available = self.value is not None
        if (
            available != (self.source_id is not None)
            or available == bool(self.reason and self.reason.strip())
            or (available and not self.rule.is_macro) != (self.period is not None)
        ):
            raise InvestmentEngineV2Error("invalid_rule_evaluation")

    @property
    def breached(self) -> bool | None:
        """None when the rule could not be evaluated, which is not the same as unbreached."""
        return None if self.value is None else self.rule.breached(self.value)

    def payload(self) -> dict[str, object]:
        return {
            "metric": self.rule.metric,
            "operator": self.rule.operator.value,
            "threshold": _decimal(self.rule.threshold),
            "period_basis": self.rule.period_basis,
            "value": None if self.value is None else _decimal(self.value),
            "period": _period_payload(self.period),
            "source_id": None if self.source_id is None else str(self.source_id),
            "breached": self.breached,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class ThesisDriftEvidenceV2:
    rules: tuple[RuleEvaluationV2, ...]
    content_hash: str = field(init=False)
    evidence_id: UUID = field(init=False)

    def __post_init__(self) -> None:
        if not self.rules:
            raise InvestmentEngineV2Error("drift_evidence_requires_rules")
        content_hash = _digest(self.payload())
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "evidence_id", uuid5(NAMESPACE_URL, f"investment-drift:{content_hash}"))

    @property
    def state(self) -> InvestmentEvidenceState:
        return InvestmentEvidenceState.UNAVAILABLE if self.missing_inputs else InvestmentEvidenceState.MEASURED

    @property
    def missing_inputs(self) -> tuple[str, ...]:
        return tuple(sorted(item.rule.metric for item in self.rules if item.breached is None))

    @property
    def breached_rules(self) -> tuple[str, ...]:
        return tuple(
            f"{item.rule.metric}:{item.rule.operator.value}:{_decimal(item.rule.threshold)}"
            for item in self.rules
            if item.breached
        )

    def payload(self) -> dict[str, object]:
        return {
            "evidence_schema": DRIFT_EVIDENCE_SCHEMA_VERSION,
            "state": self.state.value,
            "rules": tuple(item.payload() for item in self.rules),
        }


@dataclass(frozen=True, slots=True)
class InvestmentAnalysisPackageV2:
    thesis_id: UUID
    pit_instrument_id: str
    thesis_content_hash: str
    as_of: datetime
    quality: CompanyQualityEvidenceV2
    valuation: ValuationEvidenceV2
    drift: ThesisDriftEvidenceV2
    data_health_status: str
    data_health_assessment_ids: tuple[UUID, ...]
    status: InvestmentReviewStatus
    reasons: tuple[str, ...]
    limitations: tuple[str, ...] = FIXTURE_LIMITATIONS
    analysis_id: UUID = field(init=False)
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        _aware(self.as_of, "analysis_as_of")
        if (
            len(self.thesis_content_hash) != 64
            or not self.pit_instrument_id.strip()
            or self.data_health_status not in {"HEALTHY", "BLOCKED"}
            or not self.data_health_assessment_ids
            or not self.limitations
        ):
            raise InvestmentEngineV2Error("invalid_analysis_binding")
        if self.status is InvestmentReviewStatus.BLOCKED and not self.reasons:
            raise InvestmentEngineV2Error("blocked_analysis_requires_reasons")
        content_hash = _digest(self.payload())
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "analysis_id", uuid5(NAMESPACE_URL, f"investment-analysis:{content_hash}"))

    def payload(self) -> dict[str, object]:
        return {
            "schema_version": ANALYSIS_SCHEMA_VERSION,
            "pit_instrument_id": self.pit_instrument_id,
            "thesis_id": str(self.thesis_id),
            "thesis_content_hash": self.thesis_content_hash,
            "as_of": _instant(self.as_of),
            "quality_id": str(self.quality.evidence_id),
            "quality_hash": self.quality.content_hash,
            "valuation_id": str(self.valuation.evidence_id),
            "valuation_hash": self.valuation.content_hash,
            "drift_id": str(self.drift.evidence_id),
            "drift_hash": self.drift.content_hash,
            "data_health_status": self.data_health_status,
            "data_health_assessment_ids": tuple(str(value) for value in self.data_health_assessment_ids),
            "status": self.status.value,
            "reasons": self.reasons,
            "limitations": self.limitations,
        }


@dataclass(frozen=True, slots=True)
class StoredInvestmentAnalysisV2:
    """A persisted analysis whose hashes were re-verified on read.

    ``quality_score_withdrawn`` marks a record made under the retired scored formula.
    Its score is not a field here, so no caller can use it as a result; it stays only
    inside ``audit_payload``, the exact canonical JSON the record hashes are over.
    """

    analysis_id: UUID
    thesis_id: UUID
    pit_instrument_id: str | None
    as_of: datetime
    content_hash: str
    status: InvestmentReviewStatus
    reasons: tuple[str, ...]
    limitations: tuple[str, ...]
    data_health_status: str
    data_health_assessment_ids: tuple[UUID, ...]
    quality_state: InvestmentEvidenceState
    quality_formula_version: str
    quality_metrics: tuple[MetricObservationV2, ...]
    quality_missing_metrics: tuple[str, ...]
    quality_missing_optional_metrics: tuple[str, ...]
    quality_score_withdrawn: bool
    audit_payload: str


def restore_stored_analysis(
    *, analysis_id: UUID, content_hash: str, payload: object,
) -> StoredInvestmentAnalysisV2:
    """Verify every stored hash and identity, then expose the record without any score."""
    try:
        if not isinstance(payload, dict):
            raise InvestmentEngineV2Error("invalid_stored_analysis_payload")
        parts = {name: payload[name] for name in ("quality", "valuation", "drift")}
        for name, part in parts.items():
            digest = _digest(part)
            if payload[f"{name}_hash"] != digest or payload[f"{name}_id"] != str(
                uuid5(NAMESPACE_URL, f"investment-{name}:{digest}")
            ):
                raise InvestmentEngineV2Error("stored_analysis_hash_mismatch")
        digest = _digest({key: value for key, value in payload.items() if key not in parts})
        if content_hash != digest or analysis_id != uuid5(NAMESPACE_URL, f"investment-analysis:{digest}"):
            raise InvestmentEngineV2Error("stored_analysis_hash_mismatch")

        quality = parts["quality"]
        formula = quality["formula_version"]
        if formula not in {QUALITY_FORMULA_VERSION, RETIRED_SCORED_QUALITY_FORMULA_VERSION}:
            raise InvestmentEngineV2Error("unknown_stored_quality_formula")
        withdrawn = formula == RETIRED_SCORED_QUALITY_FORMULA_VERSION
        if ("score" in quality) != withdrawn or payload.get("schema_version") != (
            None if withdrawn else ANALYSIS_SCHEMA_VERSION
        ):
            raise InvestmentEngineV2Error("stored_quality_schema_mismatch")
        metrics = []
        for item in quality["metrics"]:
            state = InvestmentEvidenceState(item["state"])
            if withdrawn:
                # The retired schema recorded no per-metric reason; say so, do not infer one.
                reason = None if state is InvestmentEvidenceState.MEASURED else "reason_not_recorded_by_retired_formula"
                period = None
            else:
                reason = item["reason"]
                period = None if item["period"] is None else (
                    date.fromisoformat(item["period"]["start"]), date.fromisoformat(item["period"]["end"]),
                )
            metric = MetricObservationV2(
                item["name"], state, None if item["value"] is None else Decimal(item["value"]),
                item["unit"], tuple(UUID(value) for value in item["source_fact_ids"]), reason, period,
            )
            metric.validate()
            metrics.append(metric)
        limitations = tuple(payload["limitations"])
        as_of = datetime.fromisoformat(payload["as_of"])
        _aware(as_of, "analysis_as_of")
        return StoredInvestmentAnalysisV2(
            analysis_id=analysis_id,
            thesis_id=UUID(payload["thesis_id"]),
            pit_instrument_id=None if withdrawn else payload["pit_instrument_id"],
            as_of=as_of,
            content_hash=content_hash,
            status=InvestmentReviewStatus(payload["status"]),
            reasons=tuple(payload["reasons"]),
            limitations=(*limitations, QUALITY_SCORE_WITHDRAWN) if withdrawn else limitations,
            data_health_status=payload["data_health_status"],
            data_health_assessment_ids=tuple(UUID(value) for value in payload["data_health_assessment_ids"]),
            quality_state=InvestmentEvidenceState(quality["state"]),
            quality_formula_version=formula,
            quality_metrics=tuple(metrics),
            quality_missing_metrics=tuple(quality["missing_metrics"]),
            quality_missing_optional_metrics=() if withdrawn else tuple(quality["missing_optional_metrics"]),
            quality_score_withdrawn=withdrawn,
            audit_payload=_canonical(payload),
        )
    except InvestmentEngineV2Error:
        raise
    except (KeyError, TypeError, ValueError, InvalidOperation) as error:
        raise InvestmentEngineV2Error("invalid_stored_analysis_payload") from error


class FundamentalAuthority(Protocol):
    def available_point_in_time(
        self, instrument_id: str, effective_at: datetime, known_at: datetime,
        *, standardized_metric: str | None = None,
    ) -> tuple[AvailableFilingFact, ...]: ...


class MacroAuthority(Protocol):
    def available_as_of(self, series_code: str, as_of: datetime) -> tuple[PitMacroObservation, ...]: ...


def _latest_standardized(
    facts: tuple[AvailableFilingFact, ...],
) -> dict[str, AvailableFilingFact]:
    latest: dict[str, AvailableFilingFact] = {}
    for item in facts:
        metric = item.fact.standardized_metric
        if metric is None or item.fact.standardized_value is None:
            continue
        previous = latest.get(metric)
        if previous is None or (
            item.filing.reporting_period_end,
            item.filing.accepted_at,
            item.filing.revision,
        ) > (
            previous.filing.reporting_period_end,
            previous.filing.accepted_at,
            previous.filing.revision,
        ):
            latest[metric] = item
    return latest


def _research_availability_known(filing: FundamentalFiling) -> bool:
    """Whether a policy dates the filing's visibility. Acceptance time is no substitute."""
    available_at = filing.research_available_at
    return (
        available_at is not None
        and available_at.utcoffset() is not None
        and bool(filing.availability_policy_version.strip())
    )


def _by_period(
    facts: tuple[AvailableFilingFact, ...],
) -> dict[str, dict[ReportingPeriod, AvailableFilingFact]]:
    """The newest revision of each standardized metric within each reporting period."""
    grouped: dict[ReportingPeriod, list[AvailableFilingFact]] = {}
    for item in facts:
        grouped.setdefault((item.filing.reporting_period_start, item.filing.reporting_period_end), []).append(item)
    history: dict[str, dict[ReportingPeriod, AvailableFilingFact]] = {}
    for period, items in grouped.items():
        for metric, item in _latest_standardized(tuple(items)).items():
            history.setdefault(metric, {})[period] = item
    return history


def _common_period_facts(
    inputs: tuple[str, ...],
    history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
    *,
    annual_only: bool = False,
) -> tuple[ReportingPeriod, tuple[AvailableFilingFact, ...]] | str:
    """The inputs in the latest reporting period that has them all, or why there is none.

    Facts of different periods or currencies are never combined. Two common periods can
    end on one day (a fourth quarter and its year); the longer one is used. When a newer
    period of the same length has some of the inputs but not all, there is no result: an
    older complete period would pass for the latest one.
    """
    missing = [metric for metric in inputs if metric not in history]
    if missing:
        return "missing_input:" + ",".join(missing)
    common = set.intersection(*(set(history[metric]) for metric in inputs))
    if not common:
        return "no_common_reporting_period"
    if annual_only:
        common = {period for period in common if _duration_class(*period) is DurationClassV1.ANNUAL}
        if not common:
            return "cash_flow_period_not_annual"
    period = max(common, key=lambda value: (value[1], -value[0].toordinal()))
    if _newer_period_exists(period, inputs, history):
        return "latest_period_incomplete"
    items = tuple(history[metric][period] for metric in inputs)
    currencies = {item.fact.currency for item in items if item.fact.standardized_metric != "tax_rate"}
    if None in currencies:
        return "input_currency_unstated"
    if len(currencies) != 1:
        return "mixed_input_currencies"
    return period, items


def _newer_period_exists(
    period: ReportingPeriod, metrics: tuple[str, ...],
    history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
) -> bool:
    """Whether any of the metrics is known for a later period of the same length class."""
    duration = _duration_class(*period)
    return any(
        other[1] > period[1] and _duration_class(*other) is duration
        for metric in metrics for other in history.get(metric, {})
    )


def _standardized_value(item: AvailableFilingFact) -> Decimal:
    if item.fact.standardized_value is None:
        raise InvestmentEngineV2Error("standardized_value_missing")
    return item.fact.standardized_value


def _quality_ratio(
    name: str, inputs: tuple[str, ...], history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
) -> MetricObservationV2:
    def unavailable(reason: str) -> MetricObservationV2:
        return MetricObservationV2(name, InvestmentEvidenceState.UNAVAILABLE, None, "ratio", (), reason)

    selected = _common_period_facts(inputs, history)
    if isinstance(selected, str):
        return unavailable(selected)
    period, items = selected
    values = {metric: _standardized_value(item) for metric, item in zip(inputs, items, strict=True)}
    denominator = inputs[-1]
    if values[denominator] <= 0:
        return unavailable(f"non_positive_denominator:{denominator}")
    if name == "operating_margin":
        numerator = values["operating_income"]
    elif name == "free_cash_flow_margin":
        numerator = values["operating_cash_flow"] - values["capital_expenditures"]
    elif name == "roic":
        if not Decimal("0") <= values["tax_rate"] <= Decimal("1"):
            return unavailable("tax_rate_outside_unit_interval")
        numerator = values["operating_income"] * (Decimal("1") - values["tax_rate"])
    elif name == "debt_to_revenue":
        numerator = values["total_debt"]
    else:
        raise InvestmentEngineV2Error("unknown_quality_ratio")
    return MetricObservationV2(
        name, InvestmentEvidenceState.MEASURED, numerator / values[denominator], "ratio",
        tuple(sorted((item.fact.fact_id for item in items), key=str)), None, period,
    )


def _annual_free_cash_flow(
    history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
) -> tuple[ReportingPeriod, tuple[AvailableFilingFact, ...], Decimal] | str:
    """The latest fiscal-year free cash flow, reported or derived, or why there is none.

    A shorter period is neither annualised nor summed with others: cash-flow statements in
    interim filings are commonly year-to-date, so four of them are not four quarters.
    """
    reported = _common_period_facts(("free_cash_flow",), history, annual_only=True)
    derived = _common_period_facts(("operating_cash_flow", "capital_expenditures"), history, annual_only=True)
    chosen = [item[0] for item in (reported, derived) if not isinstance(item, str)]
    if chosen and _newer_period_exists(
        max(chosen, key=lambda value: value[1]),
        ("free_cash_flow", "operating_cash_flow", "capital_expenditures"), history,
    ):
        return "latest_period_incomplete"
    if not isinstance(reported, str) and (isinstance(derived, str) or reported[0][1] >= derived[0][1]):
        return (*reported, _standardized_value(reported[1][0]))
    if not isinstance(derived, str):
        operating_cash, capex = derived[1]
        return (*derived, _standardized_value(operating_cash) - _standardized_value(capex))
    return reported if "free_cash_flow" in history and isinstance(reported, str) else derived


def _macro_rule(rule: InvalidationRuleV2, latest: dict[str, PitMacroObservation]) -> RuleEvaluationV2:
    observation = latest.get(rule.metric.removeprefix("macro:"))
    if observation is None or observation.actual is None:
        return RuleEvaluationV2(rule, None, None, None, "macro_observation_unavailable")
    return RuleEvaluationV2(rule, observation.actual, None, observation.observation_id)


def _fundamental_rule(
    rule: InvalidationRuleV2, history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
) -> RuleEvaluationV2:
    """Compare a threshold only with the latest fact of the period length it is stated for.

    A rule of a retired thesis states none. It is evaluated only when every known fact of
    the metric has the same recognised period length; otherwise its meaning is unknown.
    """
    def unavailable(reason: str) -> RuleEvaluationV2:
        return RuleEvaluationV2(rule, None, None, None, reason)

    by_period = history.get(rule.metric.removeprefix("fundamental:"))
    if not by_period:
        return unavailable("no_fact_for_metric")
    durations = {period: _duration_class(*period) for period in by_period}
    if rule.period_basis is None:
        known = set(durations.values())
        if len(known) != 1 or None in known:
            return unavailable("rule_period_basis_ambiguous")
        periods = list(by_period)
    else:
        wanted = DurationClassV1[rule.period_basis.name]
        periods = [period for period, duration in durations.items() if duration is wanted]
        if not periods:
            return unavailable(f"no_fact_on_period_basis:{rule.period_basis.value}")
    period = max(periods, key=lambda value: (value[1], -value[0].toordinal()))
    item = by_period[period]
    return RuleEvaluationV2(rule, _standardized_value(item), period, item.fact.fact_id)


class InvestmentResearchOrchestratorV2:
    def __init__(self, fundamentals: FundamentalAuthority, macro: MacroAuthority) -> None:
        self._fundamentals = fundamentals
        self._macro = macro

    def analyze(
        self,
        thesis: InvestmentThesisVersionV2,
        *,
        as_of: datetime,
        data_health_status: str,
        data_health_assessment_ids: tuple[UUID, ...],
    ) -> InvestmentAnalysisPackageV2:
        thesis.validate()
        _aware(as_of, "analysis_as_of")
        if data_health_status not in {"HEALTHY", "BLOCKED"} or not data_health_assessment_ids:
            raise InvestmentEngineV2Error("data_health_evidence_required")
        if as_of < thesis.knowledge_cutoff:
            raise InvestmentEngineV2Error("analysis_precedes_thesis_knowledge_cutoff")
        # Both clocks stand at as_of: public for research by then, and ingested here by then.
        supplied = self._fundamentals.available_point_in_time(thesis.pit_instrument_id, as_of, as_of)
        facts = tuple(item for item in supplied if _research_availability_known(item.filing))
        undated = sorted({item.filing.filing_id for item in supplied if not _research_availability_known(item.filing)})
        if any(
            max(item.filing.research_available_at, item.filing.accepted_at, item.filing.ingested_at) > as_of
            for item in facts
        ):
            raise InvestmentEngineV2Error("future_fundamental_evidence_rejected")
        latest = _latest_standardized(facts)
        history = _by_period(facts)
        required = set(thesis.required_fundamental_metrics)
        if thesis.retired_schema:
            # The schema, not the author, put these in every thesis.
            required -= QUALITY_OPTIONAL_METRICS
        quality = self._quality(
            history,
            tuple(sorted(required - latest.keys())),
            tuple(sorted(QUALITY_OPTIONAL_METRICS - latest.keys())),
        )
        valuation = self._valuation(thesis, history, latest)
        macro_latest: dict[str, PitMacroObservation] = {}
        for series in thesis.required_macro_series:
            observations = self._macro.available_as_of(series, as_of)
            if any(item.release_at > as_of or item.ingested_at > as_of for item in observations):
                raise InvestmentEngineV2Error("future_macro_evidence_rejected")
            if observations:
                macro_latest[series] = observations[-1]
        drift = self._drift(thesis, history, macro_latest)
        reasons = [f"filing_research_availability_unknown:{filing_id}" for filing_id in undated]
        if quality.state is InvestmentEvidenceState.UNAVAILABLE:
            reasons.append("company_quality_unavailable")
        if valuation.state is InvestmentEvidenceState.UNAVAILABLE:
            reasons.append("valuation_unavailable")
        if drift.state is InvestmentEvidenceState.UNAVAILABLE:
            reasons.append("thesis_drift_unavailable")
        reasons.extend(
            f"required_macro_series_unavailable:{series}"
            for series in thesis.required_macro_series
            if series not in macro_latest
        )
        if drift.breached_rules:
            reasons.append("thesis_invalidation_breached")
        if data_health_status == "BLOCKED":
            reasons.append("data_health_blocked")
        status = InvestmentReviewStatus.BLOCKED if reasons else InvestmentReviewStatus.REVIEW_REQUIRED
        return InvestmentAnalysisPackageV2(
            thesis.thesis_id,
            thesis.pit_instrument_id,
            thesis.content_hash(),
            as_of,
            quality,
            valuation,
            drift,
            data_health_status,
            data_health_assessment_ids,
            status,
            tuple(reasons),
        )

    @staticmethod
    def _quality(
        history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
        missing: tuple[str, ...],
        missing_optional: tuple[str, ...],
    ) -> CompanyQualityEvidenceV2:
        metrics = tuple(_quality_ratio(name, inputs, history) for name, inputs in QUALITY_RATIO_INPUTS)
        measured = not missing and all(item.state is InvestmentEvidenceState.MEASURED for item in metrics)
        return CompanyQualityEvidenceV2(
            InvestmentEvidenceState.MEASURED if measured else InvestmentEvidenceState.UNAVAILABLE,
            QUALITY_FORMULA_VERSION,
            metrics,
            missing,
            missing_optional,
        )

    @staticmethod
    def _valuation(
        thesis: InvestmentThesisVersionV2,
        history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
        latest: dict[str, AvailableFilingFact],
    ) -> ValuationEvidenceV2:
        assumptions = {
            "growth_rate": _decimal(thesis.valuation.growth_rate),
            "discount_rate": _decimal(thesis.valuation.discount_rate),
            "terminal_growth_rate": _decimal(thesis.valuation.terminal_growth_rate),
            "forecast_years": str(thesis.valuation.forecast_years),
        }

        def unavailable(reason: str) -> ValuationEvidenceV2:
            return ValuationEvidenceV2(
                InvestmentEvidenceState.UNAVAILABLE, None, None, thesis.valuation.model_version,
                (), assumptions, reason,
            )

        annual = _annual_free_cash_flow(history)
        if isinstance(annual, str):
            return unavailable(annual)
        period, cash_flow_facts, current_fcf = annual
        if current_fcf <= 0:
            return unavailable("non_positive_free_cash_flow")
        shares = latest.get("shares_outstanding")
        if shares is None:
            return unavailable("missing_input:shares_outstanding")
        shares_value = _standardized_value(shares)
        if shares_value <= 0:
            return unavailable("non_positive_shares_outstanding")
        # A split or an issue between the two dates would make the value per share wrong.
        if shares.filing.reporting_period_end < period[1]:
            return unavailable("shares_outstanding_older_than_cash_flow")
        cash_flow = current_fcf
        present_value = Decimal("0")
        for year in range(1, thesis.valuation.forecast_years + 1):
            cash_flow *= Decimal("1") + thesis.valuation.growth_rate
            present_value += cash_flow / ((Decimal("1") + thesis.valuation.discount_rate) ** year)
        terminal = cash_flow * (Decimal("1") + thesis.valuation.terminal_growth_rate) / (thesis.valuation.discount_rate - thesis.valuation.terminal_growth_rate)
        present_value += terminal / ((Decimal("1") + thesis.valuation.discount_rate) ** thesis.valuation.forecast_years)
        return ValuationEvidenceV2(
            InvestmentEvidenceState.MEASURED,
            present_value / shares_value,
            # The value is in the cash flow's currency. A share count has none to lend it.
            cash_flow_facts[0].fact.currency,
            thesis.valuation.model_version,
            tuple(sorted((*(item.fact.fact_id for item in cash_flow_facts), shares.fact.fact_id), key=str)),
            assumptions,
            None,
            period,
        )

    @staticmethod
    def _drift(
        thesis: InvestmentThesisVersionV2,
        history: dict[str, dict[ReportingPeriod, AvailableFilingFact]],
        macro_latest: dict[str, PitMacroObservation],
    ) -> ThesisDriftEvidenceV2:
        return ThesisDriftEvidenceV2(tuple(
            _macro_rule(rule, macro_latest) if rule.is_macro else _fundamental_rule(rule, history)
            for rule in thesis.invalidation_rules
        ))


@dataclass(frozen=True, slots=True)
class InvestmentPortfolioPolicyV2:
    policy_id: UUID
    version: str
    account_id: str
    base_currency: str
    maximum_investment_value: Decimal
    maximum_single_weight: Decimal
    minimum_cash_weight: Decimal
    maximum_rebalance_turnover: Decimal
    approved_by: str
    approved_at: datetime
    limitations: tuple[str, ...] = FIXTURE_LIMITATIONS
    capital_domain: str = "LONG_TERM_INVESTMENT"
    policy_schema_version: str = POLICY_SCHEMA_VERSION
    policy_version_id: UUID = field(init=False)
    content_hash: str = field(init=False)

    @property
    def retired_schema(self) -> bool:
        return self.policy_schema_version == RETIRED_POLICY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _aware(self.approved_at, "policy_approved_at")
        if self.policy_schema_version not in {POLICY_SCHEMA_VERSION, RETIRED_POLICY_SCHEMA_VERSION}:
            raise InvestmentEngineV2Error("unknown_policy_schema")
        if not self.retired_schema:
            for name in (
                "maximum_investment_value", "maximum_single_weight",
                "minimum_cash_weight", "maximum_rebalance_turnover",
            ):
                object.__setattr__(self, name, _numeric_12(getattr(self, name)))
        if (
            not all(value.strip() for value in (self.version, self.account_id, self.approved_by))
            or len(self.base_currency) != 3
            or self.maximum_investment_value <= 0
            or not Decimal("0") < self.maximum_single_weight <= Decimal("1")
            or not Decimal("0") <= self.minimum_cash_weight < Decimal("1")
            or not Decimal("0") <= self.maximum_rebalance_turnover <= Decimal("2")
            or self.capital_domain != "LONG_TERM_INVESTMENT"
            or not self.limitations
        ):
            raise InvestmentEngineV2Error("invalid_investment_policy")
        payload = self.payload()
        content_hash = _digest(payload)
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "policy_version_id", uuid5(NAMESPACE_URL, f"investment-policy:{content_hash}"))

    def payload(self) -> dict[str, object]:
        schema = {} if self.retired_schema else {"schema_version": self.policy_schema_version}
        return schema | {
            "policy_id": str(self.policy_id), "version": self.version,
            "account_id": self.account_id, "base_currency": self.base_currency,
            "maximum_investment_value": _decimal(self.maximum_investment_value, retired=self.retired_schema),
            "maximum_single_weight": _decimal(self.maximum_single_weight, retired=self.retired_schema),
            "minimum_cash_weight": _decimal(self.minimum_cash_weight, retired=self.retired_schema),
            "maximum_rebalance_turnover": _decimal(self.maximum_rebalance_turnover, retired=self.retired_schema),
            "approved_by": self.approved_by, "approved_at": _instant(self.approved_at, retired=self.retired_schema),
            "limitations": self.limitations, "capital_domain": self.capital_domain,
        }


@dataclass(frozen=True, slots=True)
class RebalanceCandidateV2:
    policy_version_id: UUID
    account_id: str
    as_of: datetime
    holdings_snapshot_hash: str
    analysis_evidence_ids: tuple[UUID, ...]
    current_weights: tuple[tuple[str, Decimal], ...]
    candidate_weights: tuple[tuple[str, Decimal], ...]
    turnover: Decimal
    status: InvestmentReviewStatus
    reasons: tuple[str, ...]
    limitations: tuple[str, ...] = FIXTURE_LIMITATIONS
    execution_authority: bool = False
    candidate_schema_version: str = CANDIDATE_SCHEMA_VERSION
    candidate_id: UUID = field(init=False)
    content_hash: str = field(init=False)

    @property
    def retired_schema(self) -> bool:
        return self.candidate_schema_version == RETIRED_CANDIDATE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _aware(self.as_of, "rebalance_as_of")
        if self.candidate_schema_version not in {CANDIDATE_SCHEMA_VERSION, RETIRED_CANDIDATE_SCHEMA_VERSION}:
            raise InvestmentEngineV2Error("unknown_rebalance_schema")
        if not self.retired_schema:
            object.__setattr__(self, "turnover", _numeric_12(self.turnover))
        if (
            not self.account_id.strip()
            or len(self.holdings_snapshot_hash) != 64
            or not self.analysis_evidence_ids
            or self.turnover < 0
            or self.execution_authority
            or not self.limitations
            or (self.status is InvestmentReviewStatus.BLOCKED and not self.reasons)
        ):
            raise InvestmentEngineV2Error("invalid_rebalance_candidate")
        content_hash = _digest(self.payload())
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "candidate_id", uuid5(NAMESPACE_URL, f"investment-rebalance:{content_hash}"))

    def payload(self) -> dict[str, object]:
        schema = {} if self.retired_schema else {"schema_version": self.candidate_schema_version}
        return schema | {
            "policy_version_id": str(self.policy_version_id), "account_id": self.account_id,
            "as_of": _instant(self.as_of, retired=self.retired_schema), "holdings_snapshot_hash": self.holdings_snapshot_hash,
            "analysis_evidence_ids": tuple(str(value) for value in self.analysis_evidence_ids),
            "current_weights": tuple((name, _decimal(value, retired=self.retired_schema)) for name, value in self.current_weights),
            "candidate_weights": tuple((name, _decimal(value, retired=self.retired_schema)) for name, value in self.candidate_weights),
            "turnover": _decimal(self.turnover, retired=self.retired_schema), "status": self.status.value,
            "reasons": self.reasons, "limitations": self.limitations,
            "execution_authority": self.execution_authority,
        }


def build_rebalance_candidate(
    policy: InvestmentPortfolioPolicyV2,
    *,
    as_of: datetime,
    holdings_snapshot_hash: str,
    current_weights: dict[str, Decimal],
    candidate_weights: dict[str, Decimal],
    analyses: tuple[InvestmentAnalysisPackageV2, ...],
    portfolio_value: Decimal,
    portfolio_currency: str,
) -> RebalanceCandidateV2:
    """Check candidate weights against the policy and the evidence for each instrument.

    ``portfolio_value`` is the total value, cash included, of the hashed holdings snapshot.
    The policy has no maximum analysis age, and none is assumed: each analysis age and the
    absence of that limit are recorded in the candidate's limitations, which are hashed
    and persisted, for the reviewer to judge.
    """
    _aware(as_of, "rebalance_as_of")
    if not portfolio_value.is_finite() or portfolio_value <= 0:
        raise InvestmentEngineV2Error("invalid_portfolio_value")
    if portfolio_currency != policy.base_currency:
        raise InvestmentEngineV2Error("portfolio_currency_differs_from_policy")
    if any(item.as_of > as_of for item in analyses):
        raise InvestmentEngineV2Error("analysis_postdates_rebalance")
    weights = (*current_weights.values(), *candidate_weights.values())
    if not all(value.is_finite() for value in weights):
        raise InvestmentEngineV2Error("invalid_investment_weight")
    if any(value < 0 for value in weights):
        raise InvestmentEngineV2Error("negative_investment_weight")
    reasons: list[str] = []
    allocated = sum(candidate_weights.values(), Decimal("0"))
    investment_value = portfolio_value * allocated
    if investment_value > policy.maximum_investment_value:
        reasons.append("maximum_investment_value_breached")
    analysed = {item.pit_instrument_id for item in analyses}
    reasons.extend(
        f"analysis_missing:{name}"
        for name, weight in sorted(candidate_weights.items())
        if weight > 0 and name not in analysed
    )
    maximum_allocated = Decimal("1") - policy.minimum_cash_weight
    if allocated > maximum_allocated:
        reasons.append("minimum_cash_weight_breached")
    if any(value > policy.maximum_single_weight for value in candidate_weights.values()):
        reasons.append("maximum_single_weight_breached")
    if any(item.status is InvestmentReviewStatus.BLOCKED for item in analyses):
        reasons.append("analysis_evidence_blocked")
    names = set(current_weights) | set(candidate_weights)
    turnover = sum(
        (abs(candidate_weights.get(name, Decimal("0")) - current_weights.get(name, Decimal("0"))) for name in names),
        Decimal("0"),
    )
    if turnover > policy.maximum_rebalance_turnover:
        reasons.append("maximum_rebalance_turnover_breached")
    status = InvestmentReviewStatus.BLOCKED if reasons else InvestmentReviewStatus.REVIEW_REQUIRED
    return RebalanceCandidateV2(
        policy.policy_version_id,
        policy.account_id,
        as_of,
        holdings_snapshot_hash,
        tuple(item.analysis_id for item in analyses),
        tuple(sorted(current_weights.items())),
        tuple(sorted(candidate_weights.items())),
        turnover,
        status,
        tuple(reasons),
        (
            *FIXTURE_LIMITATIONS,
            f"INVESTMENT_VALUE_EVALUATED:{_decimal(investment_value)}:{portfolio_currency}",
            "POLICY_HAS_NO_MAXIMUM_ANALYSIS_AGE",
            *(
                f"ANALYSIS_AGE:{item.pit_instrument_id}:{item.analysis_id}:{as_of - item.as_of}"
                for item in analyses
            ),
        ),
    )


class PostgresInvestmentEngineV2Store:
    def __init__(self, database: PostgresDatabase) -> None:
        self._database = database

    def publish_thesis(self, thesis: InvestmentThesisVersionV2) -> UUID:
        thesis.validate()
        content_hash = thesis.content_hash()
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM instruments WHERE instrument_id=%s", (thesis.instrument_id,))
                if cursor.fetchone() is None:
                    raise InvestmentEngineV2Error("investment_instrument_unavailable")
                cursor.execute("SELECT 1 FROM professional_instruments WHERE instrument_id=%s", (thesis.pit_instrument_id,))
                if cursor.fetchone() is None:
                    raise InvestmentEngineV2Error("pit_instrument_unavailable")
                if thesis.parent_thesis_id is not None:
                    cursor.execute("SELECT instrument_id FROM investment_theses WHERE thesis_id=%s", (thesis.parent_thesis_id,))
                    parent = cursor.fetchone()
                    if parent is None or UUID(str(parent[0])) != thesis.instrument_id:
                        raise InvestmentEngineV2Error("invalid_parent_thesis")
                cursor.execute(
                    "INSERT INTO investment_theses (thesis_id,instrument_id,version,status,created_at,thesis_schema_version,pit_instrument_id,parent_thesis_id,knowledge_cutoff,contract,content_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) ON CONFLICT (thesis_id) DO NOTHING RETURNING content_hash",
                    (thesis.thesis_id, thesis.instrument_id, thesis.version, thesis.status.value, thesis.created_at,
                     thesis.thesis_schema_version, thesis.pit_instrument_id, thesis.parent_thesis_id,
                     thesis.knowledge_cutoff, _canonical(thesis.contract()), content_hash),
                )
                inserted = cursor.fetchone()
                if inserted is not None and thesis.retired_schema:
                    raise InvestmentEngineV2Error("retired_thesis_schema_accepts_no_new_thesis")
                # Only listed series are read, so a rule on another one could never be evaluated.
                # Checked for new theses alone: a stored one must still be readable.
                if inserted is not None and any(
                    rule.is_macro and rule.metric.removeprefix("macro:") not in thesis.required_macro_series
                    for rule in thesis.invalidation_rules
                ):
                    raise InvestmentEngineV2Error("macro_rule_series_not_required")
                if inserted is None:
                    cursor.execute("SELECT content_hash FROM investment_theses WHERE thesis_id=%s", (thesis.thesis_id,))
                    existing = cursor.fetchone()
                    if existing is None or str(existing[0]) != content_hash:
                        raise InvestmentEngineV2Error("thesis_replay_conflict")
            return thesis.thesis_id
        except InvestmentEngineV2Error:
            raise
        except Exception as error:
            raise InvestmentEngineV2Error("thesis_publication_failed") from error

    def publish_analysis(self, analysis: InvestmentAnalysisPackageV2) -> UUID:
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT content_hash FROM investment_theses WHERE thesis_id=%s", (analysis.thesis_id,))
                thesis = cursor.fetchone()
                if thesis is None or str(thesis[0]) != analysis.thesis_content_hash:
                    raise InvestmentEngineV2Error("analysis_thesis_binding_mismatch")
                payload = analysis.payload()
                payload["quality"] = analysis.quality.payload()
                payload["valuation"] = analysis.valuation.payload()
                payload["drift"] = analysis.drift.payload()
                cursor.execute(
                    "INSERT INTO investment_evidence (investment_evidence_id,thesis_id,occurred_at,payload,evidence_type,knowledge_cutoff,content_hash) VALUES (%s,%s,%s,%s::jsonb,'ANALYSIS_PACKAGE_V2',%s,%s) ON CONFLICT (investment_evidence_id) DO NOTHING RETURNING content_hash",
                    (analysis.analysis_id, analysis.thesis_id, analysis.as_of, _canonical(payload), analysis.as_of, analysis.content_hash),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute("SELECT content_hash FROM investment_evidence WHERE investment_evidence_id=%s", (analysis.analysis_id,))
                    existing = cursor.fetchone()
                    if existing is None or str(existing[0]) != analysis.content_hash:
                        raise InvestmentEngineV2Error("analysis_replay_conflict")
                for assessment_id in analysis.data_health_assessment_ids:
                    cursor.execute(
                        "INSERT INTO investment_evidence_data_health_assessments VALUES (%s,%s) ON CONFLICT DO NOTHING",
                        (analysis.analysis_id, assessment_id),
                    )
                cursor.execute(
                    "SELECT assessment_id FROM investment_evidence_data_health_assessments WHERE investment_evidence_id=%s",
                    (analysis.analysis_id,),
                )
                persisted_assessments = {UUID(str(row[0])) for row in cursor.fetchall()}
                if persisted_assessments != set(analysis.data_health_assessment_ids):
                    raise InvestmentEngineV2Error("analysis_data_health_binding_mismatch")
            return analysis.analysis_id
        except InvestmentEngineV2Error:
            raise
        except Exception as error:
            raise InvestmentEngineV2Error("analysis_publication_failed") from error

    def load_analysis(self, analysis_id: UUID) -> StoredInvestmentAnalysisV2:
        """Read one analysis, failing closed unless its hashes and bindings still verify."""
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT thesis_id,occurred_at,knowledge_cutoff,content_hash,payload FROM investment_evidence "
                    "WHERE investment_evidence_id=%s AND evidence_type='ANALYSIS_PACKAGE_V2'",
                    (analysis_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise InvestmentEngineV2Error("investment_analysis_not_found")
                cursor.execute(
                    "SELECT assessment_id FROM investment_evidence_data_health_assessments WHERE investment_evidence_id=%s",
                    (analysis_id,),
                )
                assessments = {UUID(str(item[0])) for item in cursor.fetchall()}
            stored = restore_stored_analysis(
                analysis_id=analysis_id, content_hash=str(row[3]), payload=row[4],
            )
            if (
                UUID(str(row[0])) != stored.thesis_id
                or row[1] != stored.as_of
                or row[2] != stored.as_of
                or assessments != set(stored.data_health_assessment_ids)
            ):
                raise InvestmentEngineV2Error("stored_analysis_binding_mismatch")
            return stored
        except InvestmentEngineV2Error:
            raise
        except Exception as error:
            raise InvestmentEngineV2Error("analysis_load_failed") from error

    def publish_policy(self, policy: InvestmentPortfolioPolicyV2) -> UUID:
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT account_type FROM accounts WHERE account_id=%s", (policy.account_id,))
                account = cursor.fetchone()
                if account is None or str(account[0]) != "INVESTMENT":
                    raise InvestmentEngineV2Error("investment_policy_requires_investment_account")
                cursor.execute(
                    "INSERT INTO investment_policy_versions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) ON CONFLICT (policy_version_id) DO NOTHING RETURNING content_hash",
                    (policy.policy_version_id, policy.policy_id, policy.version, policy.account_id,
                     policy.capital_domain, policy.base_currency, policy.maximum_investment_value,
                     policy.maximum_single_weight, policy.minimum_cash_weight,
                     policy.maximum_rebalance_turnover, policy.approved_by, policy.approved_at,
                     _canonical(policy.limitations), policy.content_hash),
                )
                inserted = cursor.fetchone()
                if inserted is not None and policy.retired_schema:
                    raise InvestmentEngineV2Error("retired_policy_schema_accepts_no_new_policy")
                if inserted is None:
                    cursor.execute("SELECT content_hash FROM investment_policy_versions WHERE policy_version_id=%s", (policy.policy_version_id,))
                    existing = cursor.fetchone()
                    if existing is None or str(existing[0]) != policy.content_hash:
                        raise InvestmentEngineV2Error("investment_policy_replay_conflict")
            return policy.policy_version_id
        except InvestmentEngineV2Error:
            raise
        except Exception as error:
            raise InvestmentEngineV2Error("investment_policy_publication_failed") from error

    def publish_rebalance_candidate(self, candidate: RebalanceCandidateV2) -> UUID:
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT account_id FROM investment_policy_versions WHERE policy_version_id=%s", (candidate.policy_version_id,))
                policy = cursor.fetchone()
                if policy is None or str(policy[0]) != candidate.account_id:
                    raise InvestmentEngineV2Error("rebalance_policy_binding_mismatch")
                for evidence_id in candidate.analysis_evidence_ids:
                    cursor.execute("SELECT 1 FROM investment_evidence WHERE investment_evidence_id=%s AND evidence_type='ANALYSIS_PACKAGE_V2'", (evidence_id,))
                    if cursor.fetchone() is None:
                        raise InvestmentEngineV2Error("rebalance_analysis_evidence_unavailable")
                cursor.execute(
                    "INSERT INTO investment_rebalance_candidates VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb,%s::jsonb,FALSE,%s) ON CONFLICT (candidate_id) DO NOTHING RETURNING content_hash",
                    (candidate.candidate_id, candidate.policy_version_id, candidate.account_id,
                     candidate.as_of, candidate.holdings_snapshot_hash,
                     _canonical(tuple(str(value) for value in candidate.analysis_evidence_ids)),
                     _canonical(dict(candidate.current_weights)), _canonical(dict(candidate.candidate_weights)),
                     candidate.turnover, candidate.status.value, _canonical(candidate.reasons),
                     _canonical(candidate.limitations), candidate.content_hash),
                )
                inserted = cursor.fetchone()
                if inserted is not None and candidate.retired_schema:
                    raise InvestmentEngineV2Error("retired_rebalance_schema_accepts_no_new_candidate")
                if inserted is None:
                    cursor.execute("SELECT content_hash FROM investment_rebalance_candidates WHERE candidate_id=%s", (candidate.candidate_id,))
                    existing = cursor.fetchone()
                    if existing is None or str(existing[0]) != candidate.content_hash:
                        raise InvestmentEngineV2Error("rebalance_candidate_replay_conflict")
            return candidate.candidate_id
        except InvestmentEngineV2Error:
            raise
        except Exception as error:
            raise InvestmentEngineV2Error("rebalance_candidate_publication_failed") from error
