"""Phase 2B-1 -- the opportunity card: one instrument, one thesis, its evidence, never a recommendation.

``RESEARCH_ONLY``. Pure and offline: no network, no database, no file access, no
migration and no economic assumption. A card is review material for the operator
(MASTER_ROADMAP consolidated delivery plan, row 2B: "as-of time, thesis, supporting
data, cost/risk, invalidation, confidence and expiry"). It is *not* an order, a size,
a target, a return promise or a ranking, and its authority is always
``NOT_VALIDATED``.

Where :mod:`trade_platform.opportunity_review_v1` lists what still blocks a look at a
frozen *candidate*, a card describes an *instrument thesis* and the evidence for and
against it. It reuses, and never redefines:

* :class:`~trade_platform.evidence_tier_authority_v1.EvidenceTierV1` for each
  observation's timing claim; the card's claim ceiling is the lowest tier it uses;
* :class:`~trade_platform.investment_engine_v2.InvalidationRuleV2` for invalidation,
  bound here to one cited observation;
* the OR-6/OR-11 missing-evidence codes and the forbidden output keys of
  :mod:`~trade_platform.opportunity_review_v1`;
* :class:`~trade_platform.pit_evidence_coverage_v1.PitEvidenceCoveragePage` as the
  optional "supporting data" coverage description;
* :func:`~trade_platform.strategy_lab_study_v1.identity_hash_v1` for the content hash.

Evidence families
-----------------
Every card states every family in :data:`FAMILIES_V1` explicitly, each as
``MEASURED`` (with observations), ``UNAVAILABLE`` (with a reason code) or
``NOT_APPLICABLE``. ``NOT_APPLICABLE`` is fixed per asset class by
:data:`NOT_APPLICABLE_FAMILIES_V1` (fundamentals for a crypto perpetual, derivatives
for a US common stock); it is never interchangeable with ``UNAVAILABLE``, and a
missing family is never filled in. Families are never aggregated into one number.

"Confidence"
------------
The card's ``confidence`` is an *evidence-completeness statement*: which families are
measured, unavailable or not applicable, the tier ceiling, whether contradicting
evidence is open and which invalidation rules are breached. It is never a
probability, a score or any other number, and :func:`assert_card_output_safe_v1`
refuses a numeric ``confidence`` anywhere in the output.

Fail closed
-----------
* An observation known after ``as_of`` is refused, as is one whose effective time is
  after its knowledge time.
* A thesis claim, counterpoint or invalidation rule must cite observations that exist
  on this card.
* ``expires_at`` is required (no default horizon) and must be after ``as_of``; at or
  after it the card is ``EXPIRED``.
* A cost or risk figure without an owner policy reference is refused. The reference is
  recorded, not verified here: the card is pure and cannot read approvals, so any
  persisted read path must verify it before display.
* Strategy-performance metrics are refused below T3: professional validation stays
  bound to T3/T4 (``docs/current-phase.yaml`` ``evidence_tiers.gate_binding``), and a
  card still never validates anything.
* Score/rank-like metric names are refused: no unsupported composite score reaches a
  card.

Import-light on purpose (no numpy/pyarrow/psycopg).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5

from .evidence_tier_authority_v1 import PROFESSIONAL_EVIDENCE_TIERS_V1, EvidenceTierV1
from .investment_engine_v2 import InvalidationRuleV2, InvestmentEngineV2Error
from .opportunity_review_v1 import (
    MISSING_ACCOUNT,
    MISSING_EVIDENCE_CODES_V1,
    MISSING_NET_COST_ASSUMPTIONS,
    assert_no_forbidden_keys_v1,
)
from .pit_evidence_coverage_v1 import PitEvidenceCoveragePage
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "opportunity-card-v1"
CLAIM_V1: Final = "REVIEW_CARD_NOT_A_RECOMMENDATION_RANKING_OR_ORDER"
AUTHORITY_NOT_VALIDATED: Final = "NOT_VALIDATED"
CONFIDENCE_BASIS_V1: Final = "EVIDENCE_COMPLETENESS_NOT_A_PROBABILITY_OR_SCORE"
POLICY_BINDING_V1: Final = "REFERENCE_ONLY_NOT_VERIFIED_BY_THE_CARD"
COVERAGE_NOT_LOADED: Final = "COVERAGE_NOT_LOADED"

_NAMESPACE: Final = uuid5(NAMESPACE_URL, "trade_platform.opportunity_card_v1")


class OpportunityCardError(ValueError):
    """Raised for a malformed or unsafe card; the message is a stable code."""


class AssetClassV1(StrEnum):
    """Closed: one instrument class at a time (roadmap 2B). ETFs are not admitted yet."""

    CRYPTO_PERPETUAL = "CRYPTO_PERPETUAL"
    US_EQUITY = "US_EQUITY"


class EvidenceFamilyV1(StrEnum):
    TECHNICAL = "TECHNICAL"
    DERIVATIVES = "DERIVATIVES"
    FUNDAMENTAL = "FUNDAMENTAL"
    MACRO = "MACRO"


FAMILIES_V1: Final[tuple[EvidenceFamilyV1, ...]] = tuple(EvidenceFamilyV1)


class SectionStateV1(StrEnum):
    MEASURED = "MEASURED"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class CardStatusV1(StrEnum):
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    INVALIDATED = "INVALIDATED"
    EXPIRED = "EXPIRED"


#: Families that do not exist for an asset class. Fixed here, never chosen by a caller.
NOT_APPLICABLE_FAMILIES_V1: Final[Mapping[AssetClassV1, frozenset[EvidenceFamilyV1]]] = {
    AssetClassV1.CRYPTO_PERPETUAL: frozenset({EvidenceFamilyV1.FUNDAMENTAL}),
    AssetClassV1.US_EQUITY: frozenset({EvidenceFamilyV1.DERIVATIVES}),
}

#: Timing-claim order, lowest first. The claim ceiling is the lowest tier used.
TIER_ORDER_V1: Final[tuple[EvidenceTierV1, ...]] = (
    EvidenceTierV1.T0_SYNTHETIC,
    EvidenceTierV1.T1_RETROSPECTIVE,
    EvidenceTierV1.T2_EVENT_TIME,
    EvidenceTierV1.T3_PUBLICATION_TIME,
    EvidenceTierV1.T4_FIRST_PARTY_CAPTURE,
)

#: What a card may say given its ceiling. None of these is a validation.
CLAIM_SCOPE_BY_CEILING_V1: Final[Mapping[EvidenceTierV1, str]] = {
    EvidenceTierV1.T0_SYNTHETIC: "ENGINEERING_FIXTURE_NO_ECONOMIC_CLAIM",
    EvidenceTierV1.T1_RETROSPECTIVE: "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM",
    EvidenceTierV1.T2_EVENT_TIME: "CONDITIONAL_RESEARCH_ONLY_NO_PERFORMANCE_CLAIM",
    EvidenceTierV1.T3_PUBLICATION_TIME: "REVIEW_MATERIAL_NOT_VALIDATED",
    EvidenceTierV1.T4_FIRST_PARTY_CAPTURE: "REVIEW_MATERIAL_NOT_VALIDATED",
}

#: Strategy-performance metric names. Refused on any observation below T3.
PERFORMANCE_METRICS_V1: Final = frozenset({
    "alpha", "cagr", "gross_return", "max_drawdown", "net_return", "profit_factor",
    "sharpe", "sortino", "total_return", "win_rate",
})

#: Metric-name tokens that would carry a rank or composite score onto a card.
_FORBIDDEN_METRIC_TOKENS: Final = frozenset({"rank", "ranking", "score"})
_FORBIDDEN_METRIC_NAMES: Final = frozenset({"expected_return"})
#: Output keys whose value may never be a number (a probability or a score).
_NON_NUMERIC_KEYS: Final = frozenset({"confidence", "probability"})

_ID: Final = re.compile(r"^[a-z0-9][a-z0-9:_.\-]{2,127}$")
_METRIC: Final = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_REASON: Final = re.compile(r"^[A-Z][A-Z0-9_]{2,79}$")
_INSTRUMENT: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.\-/]{0,63}$")
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")


def _utc(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise OpportunityCardError(f"{name}_must_be_timezone_aware")
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OpportunityCardError(f"{name}_must_be_nonblank")
    return value


def _match(pattern: re.Pattern[str], value: object, name: str) -> str:
    if not isinstance(value, str) or not pattern.match(value):
        raise OpportunityCardError(f"{name}_malformed")
    return value


def canonical_decimal_v1(value: Decimal) -> str:
    """One string per numeric value: ``1.50`` and ``1.5`` hash identically; zero is ``0``."""
    if not isinstance(value, Decimal) or not value.is_finite():
        raise OpportunityCardError("observation_value_must_be_a_finite_decimal")
    if value.is_zero():
        return "0"
    return format(value.normalize(), "f")


def assert_card_output_safe_v1(value: object) -> None:
    """Fail closed on rank/score/return/size/order/side/ready keys and on numeric confidence."""
    try:
        assert_no_forbidden_keys_v1(value)
    except ValueError as error:
        raise OpportunityCardError("opportunity_card_forbidden_key") from error
    _assert_no_numeric_confidence(value)


def _assert_no_numeric_confidence(value: object) -> None:
    if isinstance(value, dict):
        for key, inner in value.items():
            if (str(key).lower() in _NON_NUMERIC_KEYS and not isinstance(inner, bool)
                    and isinstance(inner, (int, float, Decimal))):
                raise OpportunityCardError("opportunity_card_numeric_confidence")
            _assert_no_numeric_confidence(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            _assert_no_numeric_confidence(inner)


@dataclass(frozen=True, slots=True)
class ObservationV1:
    """One measured value with its own timing claim and provenance.

    ``knowledge_at`` is the earliest instant the value was available under its tier's
    contract: the publisher's time for T3, recorder arrival for T4, and for T0/T1 the
    platform's own seal/availability time -- never an earlier, inferred market time.
    """

    evidence_id: str
    metric: str
    value: Decimal
    unit: str
    tier: EvidenceTierV1
    knowledge_at: datetime
    effective_at: datetime
    source_ref: str

    def __post_init__(self) -> None:
        _match(_ID, self.evidence_id, "evidence_id")
        metric = _match(_METRIC, self.metric, "metric")
        if metric in _FORBIDDEN_METRIC_NAMES or _FORBIDDEN_METRIC_TOKENS & set(metric.split("_")):
            raise OpportunityCardError("metric_carries_rank_or_score")
        canonical_decimal_v1(self.value)
        _text(self.unit, "unit")
        _text(self.source_ref, "source_ref")
        if not isinstance(self.tier, EvidenceTierV1):
            raise OpportunityCardError("observation_tier_not_in_closed_set")
        knowledge, effective = _utc(self.knowledge_at, "knowledge_at"), _utc(self.effective_at, "effective_at")
        if effective > knowledge:
            raise OpportunityCardError("observation_effective_after_knowledge")
        if metric in PERFORMANCE_METRICS_V1 and self.tier not in PROFESSIONAL_EVIDENCE_TIERS_V1:
            raise OpportunityCardError("performance_metric_below_professional_tier")

    def payload(self) -> dict[str, Any]:
        return {"evidence_id": self.evidence_id, "metric": self.metric,
                "value": canonical_decimal_v1(self.value), "unit": self.unit, "tier": self.tier.value,
                "knowledge_at": _iso(self.knowledge_at), "effective_at": _iso(self.effective_at),
                "source_ref": self.source_ref}


@dataclass(frozen=True, slots=True)
class EvidenceSectionV1:
    """One family's explicit state. ``reason`` is required for UNAVAILABLE only."""

    family: EvidenceFamilyV1
    state: SectionStateV1
    observations: tuple[ObservationV1, ...] = ()
    reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.family, EvidenceFamilyV1) or not isinstance(self.state, SectionStateV1):
            raise OpportunityCardError("section_family_or_state_not_in_closed_set")
        if self.state is SectionStateV1.MEASURED:
            if not self.observations:
                raise OpportunityCardError("measured_section_without_observations")
            if self.reason is not None:
                raise OpportunityCardError("measured_section_with_reason")
        else:
            if self.observations:
                raise OpportunityCardError("unmeasured_section_with_observations")
            if self.state is SectionStateV1.UNAVAILABLE:
                _match(_REASON, self.reason, "unavailable_reason")
            elif self.reason is not None:
                raise OpportunityCardError("not_applicable_reason_is_fixed_by_asset_class")


@dataclass(frozen=True, slots=True)
class ThesisClaimV1:
    """A statement and the observations it rests on (a claim) or that contradict the thesis."""

    text: str
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _text(self.text, "claim_text")
        if not self.evidence_ids:
            raise OpportunityCardError("claim_must_cite_evidence")
        for evidence_id in self.evidence_ids:
            _match(_ID, evidence_id, "claim_evidence_id")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise OpportunityCardError("claim_evidence_ids_duplicated")

    def payload(self) -> dict[str, Any]:
        return {"text": self.text, "evidence_ids": sorted(self.evidence_ids)}


@dataclass(frozen=True, slots=True)
class ThesisV1:
    """The operator's thesis. ``horizon_days`` is owner-supplied; nothing here has a default.

    ``investment_thesis_hash`` optionally links an
    :class:`~trade_platform.investment_engine_v2.InvestmentThesisVersionV2` content hash.
    """

    thesis_version: str
    statement: str
    horizon_days: int
    claims: tuple[ThesisClaimV1, ...]
    counterpoints: tuple[ThesisClaimV1, ...] = ()
    investment_thesis_hash: str | None = None

    def __post_init__(self) -> None:
        _match(_ID, self.thesis_version, "thesis_version")
        _text(self.statement, "thesis_statement")
        if isinstance(self.horizon_days, bool) or not isinstance(self.horizon_days, int) or self.horizon_days <= 0:
            raise OpportunityCardError("horizon_days_must_be_a_positive_integer")
        if not self.claims:
            raise OpportunityCardError("thesis_without_claims")
        if self.investment_thesis_hash is not None:
            _match(_SHA256, self.investment_thesis_hash, "investment_thesis_hash")

    def payload(self) -> dict[str, Any]:
        return {"thesis_version": self.thesis_version, "statement": self.statement,
                "horizon_days": self.horizon_days,
                "claims": [claim.payload() for claim in self.claims],
                "counterpoints": [claim.payload() for claim in self.counterpoints],
                "investment_thesis_hash": self.investment_thesis_hash}


@dataclass(frozen=True, slots=True)
class CardInvalidationRuleV1:
    """An :class:`InvalidationRuleV2` bound to one cited observation of the same metric.

    The cited observation fixes what is compared, so the rule states no period basis. One
    that does is rejected: a card observation has no reporting period to check it against.
    """

    rule_id: str
    evidence_id: str
    rule: InvalidationRuleV2

    def __post_init__(self) -> None:
        _match(_ID, self.rule_id, "rule_id")
        _match(_ID, self.evidence_id, "rule_evidence_id")
        if not isinstance(self.rule, InvalidationRuleV2):
            raise OpportunityCardError("invalidation_rule_type")
        if self.rule.period_basis is not None:
            raise OpportunityCardError("invalidation_rule_period_basis_unverifiable")
        try:
            self.rule.validate()
        except InvestmentEngineV2Error as error:
            raise OpportunityCardError("invalidation_rule_invalid") from error


@dataclass(frozen=True, slots=True)
class CostRiskInputV1:
    """Cost (OR-6) and risk (OR-11) references. A figure needs its policy reference."""

    fee_policy_ref: str | None = None
    account_policy_ref: str | None = None
    cost_figures: tuple[tuple[str, Decimal, str], ...] = ()
    risk_figures: tuple[tuple[str, Decimal, str], ...] = ()

    def __post_init__(self) -> None:
        for ref, name in ((self.fee_policy_ref, "fee_policy_ref"), (self.account_policy_ref, "account_policy_ref")):
            if ref is not None:
                _match(_ID, ref, name)
        if self.cost_figures and self.fee_policy_ref is None:
            raise OpportunityCardError("cost_figure_without_fee_policy_or_6")
        if self.risk_figures and self.account_policy_ref is None:
            raise OpportunityCardError("risk_figure_without_account_policy_or_11")
        for figures in (self.cost_figures, self.risk_figures):
            names = [_match(_METRIC, name, "figure_name") for name, _, _ in figures]
            if len(set(names)) != len(names):
                raise OpportunityCardError("figure_names_duplicated")
            for _, value, unit in figures:
                canonical_decimal_v1(value)
                _text(unit, "figure_unit")

    def payload(self) -> dict[str, Any]:
        gates = []
        if self.fee_policy_ref is None:
            gates.append({"missing": MISSING_NET_COST_ASSUMPTIONS,
                          "owner_gate": MISSING_EVIDENCE_CODES_V1[MISSING_NET_COST_ASSUMPTIONS]})
        if self.account_policy_ref is None:
            gates.append({"missing": MISSING_ACCOUNT, "owner_gate": MISSING_EVIDENCE_CODES_V1[MISSING_ACCOUNT]})

        def figures(items: tuple[tuple[str, Decimal, str], ...]) -> list[dict[str, str]]:
            return [{"name": name, "value": canonical_decimal_v1(value), "unit": unit}
                    for name, value, unit in sorted(items, key=lambda item: item[0])]

        return {"fee_policy_ref": self.fee_policy_ref, "account_policy_ref": self.account_policy_ref,
                "policy_binding": POLICY_BINDING_V1, "open_owner_gates": gates,
                "cost_figures": figures(self.cost_figures), "risk_figures": figures(self.risk_figures)}


def supporting_data_from_coverage_v1(page: PitEvidenceCoveragePage, instrument_id: str) -> dict[str, Any]:
    """Project one instrument's entry of a coverage page; a coverage description, not readiness."""
    if not isinstance(page, PitEvidenceCoveragePage):
        raise OpportunityCardError("coverage_page_type")
    entries = [item for item in page.instruments if item.instrument_id == instrument_id]
    families = [] if not entries else [
        {"family": family.family, "status": family.status, "staleness_assessment": family.staleness_assessment,
         "latest_knowledge_time": None if family.latest_knowledge_time is None
         else _iso(_utc(family.latest_knowledge_time, "coverage_latest_knowledge_time")),
         "row_count": family.row_count, "evidence_class": family.evidence_class}
        for family in sorted(entries[0].families, key=lambda family: family.family)]
    return {"coverage_content_hash": page.content_hash, "coverage_as_of": _iso(_utc(page.as_of, "coverage_as_of")),
            "coverage_claim": page.claim, "instrument_listed": bool(entries), "families": families}


@dataclass(frozen=True)
class OpportunityCardV1:
    """An immutable, content-addressed review card. Construct with :func:`build_opportunity_card_v1`."""

    instrument_id: str
    asset_class: AssetClassV1
    as_of: datetime
    expires_at: datetime
    thesis: ThesisV1
    sections: tuple[EvidenceSectionV1, ...]
    invalidation_rules: tuple[CardInvalidationRuleV1, ...]
    cost_risk: CostRiskInputV1
    supporting_data: Mapping[str, Any] | None = None
    tier_ceiling: EvidenceTierV1 = field(init=False)
    breached_rules: tuple[str, ...] = field(init=False)
    status: CardStatusV1 = field(init=False)
    content_hash: str = field(init=False)
    card_id: UUID = field(init=False)

    def __post_init__(self) -> None:
        _match(_INSTRUMENT, self.instrument_id, "instrument_id")
        if not isinstance(self.asset_class, AssetClassV1):
            raise OpportunityCardError("asset_class_not_in_closed_set")
        as_of, expires_at = _utc(self.as_of, "as_of"), _utc(self.expires_at, "expires_at")
        if expires_at <= as_of:
            raise OpportunityCardError("expires_at_must_be_after_as_of")
        if not isinstance(self.thesis, ThesisV1) or not isinstance(self.cost_risk, CostRiskInputV1):
            raise OpportunityCardError("thesis_or_cost_risk_type")
        observations = self._check_sections(as_of)
        if not observations:  # direct empty-evidence refusal, before any citation, rule or ceiling step
            raise OpportunityCardError("card_without_measured_evidence")
        self._check_citations(observations)
        breached = self._evaluate_rules(observations)
        if self.supporting_data is not None:
            self._check_supporting_data(as_of)
        # Defensive: min() over no tiers must never surface as a raw ValueError.
        ceiling = min((item.tier for item in observations.values()), key=TIER_ORDER_V1.index, default=None)
        if ceiling is None:
            raise OpportunityCardError("card_without_measured_evidence")
        object.__setattr__(self, "tier_ceiling", ceiling)
        object.__setattr__(self, "breached_rules", breached)
        object.__setattr__(self, "status", CardStatusV1.INVALIDATED if breached else CardStatusV1.REVIEW_REQUIRED)
        payload = self._identity_payload()
        assert_card_output_safe_v1(payload)
        content_hash = identity_hash_v1(payload)
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(self, "card_id", uuid5(_NAMESPACE, content_hash))

    def _check_sections(self, as_of: datetime) -> dict[str, ObservationV1]:
        if any(not isinstance(section, EvidenceSectionV1) for section in self.sections):
            raise OpportunityCardError("section_type")
        families = [section.family for section in self.sections]
        if sorted(families) != sorted(FAMILIES_V1):
            raise OpportunityCardError("every_family_must_be_stated_exactly_once")
        not_applicable = NOT_APPLICABLE_FAMILIES_V1[self.asset_class]
        observations: dict[str, ObservationV1] = {}
        for section in self.sections:
            if (section.state is SectionStateV1.NOT_APPLICABLE) != (section.family in not_applicable):
                raise OpportunityCardError("not_applicable_must_match_asset_class")
            for item in section.observations:
                if item.evidence_id in observations:
                    raise OpportunityCardError("evidence_id_duplicated")
                if _utc(item.knowledge_at, "knowledge_at") > as_of:
                    raise OpportunityCardError("evidence_knowledge_after_as_of")
                observations[item.evidence_id] = item
        return observations

    def _check_citations(self, observations: Mapping[str, ObservationV1]) -> None:
        cited = [evidence_id for claim in (*self.thesis.claims, *self.thesis.counterpoints)
                 for evidence_id in claim.evidence_ids]
        if any(not isinstance(rule, CardInvalidationRuleV1) for rule in self.invalidation_rules):
            raise OpportunityCardError("invalidation_rule_type")
        cited += [rule.evidence_id for rule in self.invalidation_rules]
        if any(evidence_id not in observations for evidence_id in cited):
            raise OpportunityCardError("cited_evidence_not_on_card")

    def _evaluate_rules(self, observations: Mapping[str, ObservationV1]) -> tuple[str, ...]:
        rule_ids = [rule.rule_id for rule in self.invalidation_rules]
        if len(set(rule_ids)) != len(rule_ids):
            raise OpportunityCardError("rule_ids_duplicated")
        breached = []
        for item in self.invalidation_rules:
            observation = observations[item.evidence_id]
            if item.rule.metric != observation.metric:
                raise OpportunityCardError("rule_metric_differs_from_cited_observation")
            if item.rule.breached(observation.value):
                breached.append(item.rule_id)
        return tuple(sorted(breached))

    def _check_supporting_data(self, as_of: datetime) -> None:
        data = self.supporting_data
        if not isinstance(data, Mapping) or not isinstance(data.get("coverage_as_of"), str):
            raise OpportunityCardError("supporting_data_must_come_from_coverage")
        if datetime.fromisoformat(str(data["coverage_as_of"])) > as_of:
            raise OpportunityCardError("coverage_after_as_of")
        for family in data.get("families", []):
            known = family.get("latest_knowledge_time")
            if known is not None and datetime.fromisoformat(str(known)) > as_of:
                raise OpportunityCardError("coverage_knowledge_after_as_of")

    def _section_payload(self, section: EvidenceSectionV1, as_of: datetime) -> dict[str, Any]:
        items = sorted(section.observations, key=lambda item: item.evidence_id)
        latest = max((_utc(item.knowledge_at, "knowledge_at") for item in items), default=None)
        reason = section.reason
        if section.state is SectionStateV1.NOT_APPLICABLE:
            reason = f"NOT_APPLICABLE_FOR_{self.asset_class.value}"
        return {"family": section.family.value, "state": section.state.value, "reason": reason,
                "tiers": sorted({item.tier.value for item in items}, key=lambda tier: TIER_ORDER_V1.index(
                    EvidenceTierV1(tier))),
                "latest_knowledge_at": None if latest is None else _iso(latest),
                "freshness_age_seconds": None if latest is None else int((as_of - latest).total_seconds()),
                "observations": [item.payload() for item in items]}

    def _identity_payload(self) -> dict[str, Any]:
        as_of = _utc(self.as_of, "as_of")
        by_state: dict[SectionStateV1, list[str]] = {state: [] for state in SectionStateV1}
        for section in self.sections:
            by_state[section.state].append(section.family.value)
        rules = sorted(self.invalidation_rules, key=lambda item: item.rule_id)
        return {
            "schema_version": SCHEMA_VERSION_V1, "claim": CLAIM_V1, "authority": AUTHORITY_NOT_VALIDATED,
            "instrument_id": self.instrument_id, "asset_class": self.asset_class.value,
            "as_of": _iso(as_of), "expires_at": _iso(self.expires_at),
            "thesis": self.thesis.payload(),
            "sections": [self._section_payload(section, as_of)
                         for section in sorted(self.sections, key=lambda item: FAMILIES_V1.index(item.family))],
            "invalidation": [{"rule_id": item.rule_id, "evidence_id": item.evidence_id,
                              "metric": item.rule.metric, "operator": item.rule.operator.value,
                              "threshold": canonical_decimal_v1(item.rule.threshold),
                              "breached": item.rule_id in self.breached_rules} for item in rules],
            "cost_risk": self.cost_risk.payload(),
            "supporting_data": dict(self.supporting_data) if self.supporting_data is not None else None,
            "supporting_data_reason": None if self.supporting_data is not None else COVERAGE_NOT_LOADED,
            "tier_ceiling": self.tier_ceiling.value,
            "claim_scope": CLAIM_SCOPE_BY_CEILING_V1[self.tier_ceiling],
            "confidence": {
                "basis": CONFIDENCE_BASIS_V1,
                "tier_ceiling": self.tier_ceiling.value,
                "measured_families": sorted(by_state[SectionStateV1.MEASURED]),
                "unavailable_families": sorted(by_state[SectionStateV1.UNAVAILABLE]),
                "not_applicable_families": sorted(by_state[SectionStateV1.NOT_APPLICABLE]),
                "open_contradictions": bool(self.thesis.counterpoints),
                "breached_invalidation_rules": list(self.breached_rules),
            },
            "status": self.status.value,
        }

    def payload(self) -> dict[str, Any]:
        """JSON-primitive card with its identity; safe to serialize and display."""
        body = self._identity_payload()
        body["content_hash"] = self.content_hash
        body["card_id"] = str(self.card_id)
        return body

    def status_at(self, at: datetime) -> CardStatusV1:
        """Status at a later instant: EXPIRED at or after ``expires_at``; never before ``as_of``."""
        moment = _utc(at, "status_at")
        if moment < _utc(self.as_of, "as_of"):
            raise OpportunityCardError("status_requested_before_as_of")
        if moment >= _utc(self.expires_at, "expires_at"):
            return CardStatusV1.EXPIRED
        return self.status


def build_opportunity_card_v1(
    *,
    instrument_id: str,
    asset_class: AssetClassV1,
    as_of: datetime,
    expires_at: datetime,
    thesis: ThesisV1,
    sections: Sequence[EvidenceSectionV1],
    invalidation_rules: Sequence[CardInvalidationRuleV1] = (),
    cost_risk: CostRiskInputV1 | None = None,
    coverage: PitEvidenceCoveragePage | None = None,
) -> OpportunityCardV1:
    """Validate and seal one card. ``cost_risk`` absent means both owner gates stay open."""
    return OpportunityCardV1(
        instrument_id=instrument_id, asset_class=asset_class, as_of=as_of, expires_at=expires_at,
        thesis=thesis, sections=tuple(sections), invalidation_rules=tuple(invalidation_rules),
        cost_risk=cost_risk if cost_risk is not None else CostRiskInputV1(),
        supporting_data=None if coverage is None else supporting_data_from_coverage_v1(coverage, instrument_id),
    )
