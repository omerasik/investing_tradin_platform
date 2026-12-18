"""Phase 3B-1 -- a preregistered forward observation protocol and its fail-closed evaluator (offline).

``RESEARCH_ONLY`` / evaluation only. Pure and import-light (standard library plus the
canonical identity hash): no network, no database, no migration, no runner, no order and
no economic assumption. A protocol states, before observation starts, how a paper
observation of one candidate is judged while it runs; the evaluator reads declared
checkpoints and says ``CONTINUE``, ``PAUSE`` or ``INCOMPLETE``. It is never execution
authority, never an activation of forward capture, simulated orders or a broker, and it
never says a candidate "passed": the end-of-window judgement stays with
:mod:`trade_platform.incubation_exit_criteria_v1` and the owner.

Requirement: MASTER_ROADMAP consolidated delivery plan, row 3B ("Compare prospective
costs, returns and coverage to thresholds defined before observation. Pause on material
breaches."), and issue #351 slice 3B-1 (owner-approved 2026-12-16).

Operating mode is identity
--------------------------
Every protocol, checkpoint and evaluation carries one :class:`OperatingModeV1`:

* ``SIMULATED_EXECUTION`` -- a fill model applied to a price stream; model output, never
  market evidence;
* ``HISTORICAL_REPLAY`` -- sealed evidence fed through the unchanged runner; retrospective,
  never forward evidence;
* ``FORWARD_PAPER`` -- decisions on data as it arrives, recorded before outcomes are known.

A checkpoint of another mode than its protocol is refused, never relabelled, and each
evaluation's claim is the mode's own (:data:`CLAIM_BY_MODE_V1`).

Preregistration, no defaults
----------------------------
Every threshold in :class:`ObservationThresholdsV1` is an owner slot. ``None`` is a
missing value and yields ``MISSING_OWNER_FORWARD_<FIELD>``. A value without an owner
authorization is refused at construction, and an authorization of an incomplete set is
refused, so a protocol is either ``DRAFT`` (no values) or ``AUTHORIZED`` (every value plus
``authorized_by`` / ``authorized_on``). Both the declaration and the authorization must be
at or before ``observation_start``: thresholds that could have seen forward evidence are
refused. Values are never rounded here; a decimal off :data:`VALUE_QUANTUM_V1` is refused.

Real thresholds come only from the owner (issue #351, D-3B-5). The only other source is
:attr:`ProtocolSourceKindV1.FICTIONAL_FIXTURE`, whose reference must start with
``FICTIONAL``; its checkpoints and evaluations carry ``fictional: true``.

The checkpoint (producer contract)
----------------------------------
An :class:`ObservationCheckpointV1` is a declared summary at ``as_of`` of evidence that
already exists elsewhere: runner liveness (proven duration, longest unproven gap), the
latest proven market-knowledge instant, the paper equity peak and current value with the
basis of its marks, closed round trips and observed cost per side, unfilled signals and
chain breaks, live/replay parity counts through an assessed instant, the kill switch
state and the fill-model and cost-policy identities. ``None`` means the evidence is
missing. Nothing may be known after ``as_of`` (look-ahead is refused). Checkpoints are a
hash chain (``sequence``, ``previous_checkpoint_hash``), so a dropped or reordered
checkpoint is refused. A later slice builds checkpoints from the issued evidence objects;
this module only judges them.

Evaluation (:func:`evaluate_forward_observation_v1`)
----------------------------------------------------
Each check yields ``WITHIN``, ``BREACH``, ``MISSING_EVIDENCE`` or ``THRESHOLD_MISSING``.
The verdict is ``PAUSE`` if any check is a ``BREACH``; otherwise ``INCOMPLETE`` if the
protocol is ``DRAFT`` or any check lacks evidence or a threshold; otherwise ``CONTINUE``.
A breach that the evidence shows is reported even under a ``DRAFT`` protocol: a shown
breach is never hidden. Some checks need no threshold and cannot be waived: an active
kill switch, any live/replay parity failure and a checkpoint after ``observation_end``.

``PAUSE`` latches: every later checkpoint of the timeline is ``PAUSE`` with
``PAUSED_AWAITING_OWNER`` and the hash of the checkpoint that paused. v1 has no resume;
continuing needs a new owner-authorized protocol.

Activation gates (issue #351 owner ruling, not closed here)
-----------------------------------------------------------
No forward paper run may be activated until three slices close their gates. This module
only makes their absence visible, as ``INCOMPLETE``:

* G1 kill switch integration -- an ``UNKNOWN`` kill switch state is missing evidence;
* G2 mark-to-market drawdown -- equity marked at fill prices only cannot show that the
  drawdown stayed within its limit;
* G3 no hidden execution defaults -- an undeclared fill-model identity is missing evidence,
  and a fill model other than the preregistered one is a breach.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5

from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "forward-observation-protocol-v1"
CHECKPOINT_SCHEMA_VERSION_V1: Final = "forward-observation-checkpoint-v1"
EVALUATION_SCHEMA_VERSION_V1: Final = "forward-observation-evaluation-v1"
FICTIONAL_PREFIX: Final = "FICTIONAL"
#: Every decimal (threshold, equity, cost) must already sit on this quantum; never rounded here.
VALUE_QUANTUM_V1: Final = Decimal("1e-12")
#: Equity of a policy-neutral paper report: a return per unit of notional (paper_economics_v1).
UNIT_RETURN: Final = "UNIT_RETURN"
MISSING_PREFIX: Final = "MISSING_OWNER_FORWARD_"
PAUSED_AWAITING_OWNER: Final = "PAUSED_AWAITING_OWNER"

_NAMESPACE: Final = uuid5(NAMESPACE_URL, "trade_platform.forward_observation_protocol_v1")
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
_CURRENCY: Final = re.compile(r"^[A-Z]{3,5}$")


class ForwardObservationProtocolError(ValueError):
    """Raised for a malformed or inconsistent protocol, checkpoint or timeline; the message is a stable code."""


class OperatingModeV1(StrEnum):
    SIMULATED_EXECUTION = "SIMULATED_EXECUTION"
    HISTORICAL_REPLAY = "HISTORICAL_REPLAY"
    FORWARD_PAPER = "FORWARD_PAPER"


CLAIM_BY_MODE_V1: Final = {
    OperatingModeV1.SIMULATED_EXECUTION: "SIMULATED_EXECUTION_MODEL_OUTPUT_NOT_MARKET_EVIDENCE",
    OperatingModeV1.HISTORICAL_REPLAY: "HISTORICAL_REPLAY_RETROSPECTIVE_NOT_FORWARD_EVIDENCE",
    OperatingModeV1.FORWARD_PAPER: "FORWARD_PAPER_OBSERVATION_NOT_EXECUTION_AUTHORITY",
}


class ProtocolSourceKindV1(StrEnum):
    OWNER_PREREGISTRATION = "OWNER_PREREGISTRATION"
    FICTIONAL_FIXTURE = "FICTIONAL_FIXTURE"


class ProtocolStatusV1(StrEnum):
    DRAFT = "DRAFT"
    AUTHORIZED = "AUTHORIZED"


class EquityMarkBasisV1(StrEnum):
    PROVEN_BAR_MARK = "PROVEN_BAR_MARK"
    FILL_PRICE_ONLY = "FILL_PRICE_ONLY"


class KillSwitchStateV1(StrEnum):
    INACTIVE = "INACTIVE"
    ACTIVE = "ACTIVE"
    UNKNOWN = "UNKNOWN"


class CheckOutcomeV1(StrEnum):
    WITHIN = "WITHIN"
    BREACH = "BREACH"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    THRESHOLD_MISSING = "THRESHOLD_MISSING"


class VerdictV1(StrEnum):
    CONTINUE = "CONTINUE"
    PAUSE = "PAUSE"
    INCOMPLETE = "INCOMPLETE"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _decimal_text(value: Decimal) -> str:
    return "0" if value.is_zero() else format(value.normalize(), "f")


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _micros(value: timedelta) -> int:
    return (value.days * 86_400 + value.seconds) * 1_000_000 + value.microseconds


def _aware(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ForwardObservationProtocolError(f"{name}_must_be_timezone_aware")
    return value.astimezone(UTC)


def _optional_aware(value: object, name: str) -> datetime | None:
    return None if value is None else _aware(value, name)


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ForwardObservationProtocolError(f"{name}_must_be_nonempty_trimmed_text")
    return value


def _sha(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SHA256.match(value):
        raise ForwardObservationProtocolError(f"{name}_must_be_64_lowercase_hex")
    return value


def _quantum_decimal(value: object, name: str, *, minimum: Decimal, inclusive: bool) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ForwardObservationProtocolError(f"{name}_must_be_a_finite_decimal")
    if value < minimum or (not inclusive and value == minimum):
        raise ForwardObservationProtocolError(f"{name}_out_of_range")
    if value != value.quantize(VALUE_QUANTUM_V1):
        raise ForwardObservationProtocolError(f"{name}_off_quantum")
    return value


def _equity(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ForwardObservationProtocolError(f"{name}_must_be_a_finite_decimal")
    if value != value.quantize(VALUE_QUANTUM_V1):
        raise ForwardObservationProtocolError(f"{name}_off_quantum")
    return value


def _count(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ForwardObservationProtocolError(f"{name}_must_be_a_nonnegative_integer")
    return value


def _positive_duration(value: object, name: str) -> timedelta:
    if not isinstance(value, timedelta) or value <= timedelta(0):
        raise ForwardObservationProtocolError(f"{name}_must_be_a_positive_duration")
    return value


def _nonnegative_duration(value: object, name: str) -> timedelta:
    if not isinstance(value, timedelta) or value < timedelta(0):
        raise ForwardObservationProtocolError(f"{name}_must_be_a_nonnegative_duration")
    return value


def _equity_unit(value: object, name: str) -> str:
    if not isinstance(value, str) or not (value == UNIT_RETURN or _CURRENCY.match(value)):
        raise ForwardObservationProtocolError(f"{name}_must_be_unit_return_or_currency_code")
    return value


def _encode(value: object) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value.value if isinstance(value, StrEnum) else value
    if isinstance(value, Decimal):
        return _decimal_text(value)
    if isinstance(value, datetime):
        return _iso(value)
    if isinstance(value, timedelta):
        return _micros(value)
    raise ForwardObservationProtocolError(f"identity_value_type_refused:{type(value).__name__}")


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObservationThresholdsV1:
    """The owner's slots. ``None`` is missing; durations are encoded as integer microseconds."""

    minimum_proven_coverage: Decimal | None = None
    maximum_unproven_gap: timedelta | None = None
    maximum_market_data_age: timedelta | None = None
    equity_unit: str | None = None
    maximum_drawdown: Decimal | None = None
    maximum_cost_per_side_bps: Decimal | None = None
    maximum_unfilled_signals: int | None = None
    maximum_chain_breaks: int | None = None
    parity_settlement_window: timedelta | None = None
    fill_model_hash: str | None = None
    cost_policy_hash: str | None = None

    def __post_init__(self) -> None:
        if self.minimum_proven_coverage is not None:
            coverage = _quantum_decimal(self.minimum_proven_coverage, "minimum_proven_coverage", minimum=Decimal(0), inclusive=False)
            if coverage > 1:
                raise ForwardObservationProtocolError("minimum_proven_coverage_out_of_range")
        for name in ("maximum_unproven_gap", "maximum_market_data_age", "parity_settlement_window"):
            if getattr(self, name) is not None:
                _positive_duration(getattr(self, name), name)
        if self.equity_unit is not None:
            _equity_unit(self.equity_unit, "equity_unit")
        if self.maximum_drawdown is not None:
            _quantum_decimal(self.maximum_drawdown, "maximum_drawdown", minimum=Decimal(0), inclusive=False)
        if self.maximum_cost_per_side_bps is not None:
            _quantum_decimal(self.maximum_cost_per_side_bps, "maximum_cost_per_side_bps", minimum=Decimal(0), inclusive=True)
        for name in ("maximum_unfilled_signals", "maximum_chain_breaks"):
            if getattr(self, name) is not None:
                _count(getattr(self, name), name)
        for name in ("fill_model_hash", "cost_policy_hash"):
            if getattr(self, name) is not None:
                _sha(getattr(self, name), name)

    def missing(self) -> tuple[str, ...]:
        return tuple(f"{MISSING_PREFIX}{item.name.upper()}" for item in fields(self) if getattr(self, item.name) is None)

    def is_empty(self) -> bool:
        return all(getattr(self, item.name) is None for item in fields(self))

    def identity(self) -> dict[str, Any]:
        return {item.name: _encode(getattr(self, item.name)) for item in fields(self)}


@dataclass(frozen=True, slots=True)
class ForwardObservationProtocolV1:
    """One candidate's preregistered observation protocol; ``DRAFT`` or fully ``AUTHORIZED``."""

    protocol_reference: str
    source_kind: ProtocolSourceKindV1
    operating_mode: OperatingModeV1
    study_id: str
    trial_id: str
    symbol: str
    observation_start: datetime
    observation_end: datetime
    declared_at: datetime
    thresholds: ObservationThresholdsV1
    authorized_by: str | None = None
    authorized_on: datetime | None = None
    status: ProtocolStatusV1 = field(init=False)
    content_hash: str = field(init=False)
    protocol_id: UUID = field(init=False)

    def __post_init__(self) -> None:
        _text(self.protocol_reference, "protocol_reference")
        if not isinstance(self.source_kind, ProtocolSourceKindV1):
            raise ForwardObservationProtocolError("source_kind_invalid")
        if not isinstance(self.operating_mode, OperatingModeV1):
            raise ForwardObservationProtocolError("operating_mode_invalid")
        for name in ("study_id", "trial_id", "symbol"):
            _text(getattr(self, name), name)
        if not isinstance(self.thresholds, ObservationThresholdsV1):
            raise ForwardObservationProtocolError("thresholds_invalid")
        fictional_reference = self.protocol_reference.startswith(FICTIONAL_PREFIX)
        if (self.source_kind is ProtocolSourceKindV1.FICTIONAL_FIXTURE) != fictional_reference:
            raise ForwardObservationProtocolError("fictional_reference_must_match_fictional_source")
        start = _aware(self.observation_start, "observation_start")
        end = _aware(self.observation_end, "observation_end")
        declared = _aware(self.declared_at, "declared_at")
        if end <= start:
            raise ForwardObservationProtocolError("observation_end_must_follow_start")
        if declared > start:
            raise ForwardObservationProtocolError("protocol_declared_after_observation_start")
        if (self.authorized_by is None) != (self.authorized_on is None):
            raise ForwardObservationProtocolError("authorization_requires_by_and_on")
        if self.authorized_by is None:
            if not self.thresholds.is_empty():
                raise ForwardObservationProtocolError("threshold_without_owner_authorization")
            status = ProtocolStatusV1.DRAFT
        else:
            _text(self.authorized_by, "authorized_by")
            authorized = _aware(self.authorized_on, "authorized_on")
            missing = self.thresholds.missing()
            if missing:
                raise ForwardObservationProtocolError(f"authorization_with_missing_threshold:{missing[0]}")
            if authorized < declared:
                raise ForwardObservationProtocolError("authorized_before_declaration")
            if authorized > start:
                raise ForwardObservationProtocolError("authorized_after_observation_start")
            status = ProtocolStatusV1.AUTHORIZED
        object.__setattr__(self, "status", status)
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "protocol_id", uuid5(_NAMESPACE, f"protocol:{digest}"))

    @property
    def fictional(self) -> bool:
        return self.source_kind is ProtocolSourceKindV1.FICTIONAL_FIXTURE

    def missing(self) -> tuple[str, ...]:
        return self.thresholds.missing()

    def identity(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION_V1,
            "protocol_reference": self.protocol_reference,
            "source_kind": self.source_kind.value,
            "fictional": self.fictional,
            "operating_mode": self.operating_mode.value,
            "study_id": self.study_id,
            "trial_id": self.trial_id,
            "symbol": self.symbol,
            "observation_start": _iso(self.observation_start),
            "observation_end": _iso(self.observation_end),
            "declared_at": _iso(self.declared_at),
            "thresholds": self.thresholds.identity(),
            "authorized_by": self.authorized_by,
            "authorized_on": None if self.authorized_on is None else _iso(self.authorized_on),
            "status": self.status.value,
        }


# ---------------------------------------------------------------------------
# Checkpoint
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObservationCheckpointV1:
    """A declared, hash-chained evidence summary at ``as_of``; ``None`` means the evidence is missing."""

    protocol_content_hash: str
    operating_mode: OperatingModeV1
    fictional: bool
    study_id: str
    trial_id: str
    symbol: str
    sequence: int
    previous_checkpoint_hash: str | None
    as_of: datetime
    latest_evidence_at: datetime
    kill_switch_state: KillSwitchStateV1
    proven_duration: timedelta | None = None
    longest_unproven_gap: timedelta | None = None
    latest_market_knowledge_at: datetime | None = None
    equity_unit: str | None = None
    equity_mark_basis: EquityMarkBasisV1 | None = None
    peak_equity: Decimal | None = None
    current_equity: Decimal | None = None
    closed_round_trips: int | None = None
    observed_cost_per_side_bps: Decimal | None = None
    unfilled_signals: int | None = None
    chain_breaks: int | None = None
    parity_assessed_through: datetime | None = None
    parity_pass: int | None = None
    parity_fail: int | None = None
    parity_incomplete: int | None = None
    fill_model_hash: str | None = None
    cost_policy_hash: str | None = None
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        _sha(self.protocol_content_hash, "protocol_content_hash")
        if not isinstance(self.operating_mode, OperatingModeV1):
            raise ForwardObservationProtocolError("operating_mode_invalid")
        if not isinstance(self.fictional, bool):
            raise ForwardObservationProtocolError("fictional_must_be_boolean")
        for name in ("study_id", "trial_id", "symbol"):
            _text(getattr(self, name), name)
        _count(self.sequence, "sequence")
        if (self.sequence == 0) != (self.previous_checkpoint_hash is None):
            raise ForwardObservationProtocolError("previous_checkpoint_hash_iff_sequence_after_zero")
        if self.previous_checkpoint_hash is not None:
            _sha(self.previous_checkpoint_hash, "previous_checkpoint_hash")
        as_of = _aware(self.as_of, "as_of")
        if _aware(self.latest_evidence_at, "latest_evidence_at") > as_of:
            raise ForwardObservationProtocolError("evidence_known_after_as_of")
        if not isinstance(self.kill_switch_state, KillSwitchStateV1):
            raise ForwardObservationProtocolError("kill_switch_state_invalid")
        if self.proven_duration is not None:
            _nonnegative_duration(self.proven_duration, "proven_duration")
        if self.longest_unproven_gap is not None:
            _nonnegative_duration(self.longest_unproven_gap, "longest_unproven_gap")
        for name in ("latest_market_knowledge_at", "parity_assessed_through"):
            instant = _optional_aware(getattr(self, name), name)
            if instant is not None and instant > as_of:
                raise ForwardObservationProtocolError(f"{name}_after_as_of")
        equity = (self.equity_unit, self.equity_mark_basis, self.peak_equity, self.current_equity)
        if any(item is None for item in equity) and any(item is not None for item in equity):
            raise ForwardObservationProtocolError("equity_evidence_must_be_complete_or_absent")
        if self.equity_unit is not None:
            _equity_unit(self.equity_unit, "equity_unit")
            if not isinstance(self.equity_mark_basis, EquityMarkBasisV1):
                raise ForwardObservationProtocolError("equity_mark_basis_invalid")
            peak, current = _equity(self.peak_equity, "peak_equity"), _equity(self.current_equity, "current_equity")
            if current > peak:
                raise ForwardObservationProtocolError("current_equity_above_peak")
        if self.closed_round_trips is not None:
            _count(self.closed_round_trips, "closed_round_trips")
        if self.observed_cost_per_side_bps is not None:
            if self.closed_round_trips is None or self.closed_round_trips == 0:
                raise ForwardObservationProtocolError("observed_cost_without_closed_round_trip")
            _quantum_decimal(self.observed_cost_per_side_bps, "observed_cost_per_side_bps", minimum=Decimal(0), inclusive=True)
        for name in ("unfilled_signals", "chain_breaks"):
            if getattr(self, name) is not None:
                _count(getattr(self, name), name)
        parity = (self.parity_assessed_through, self.parity_pass, self.parity_fail, self.parity_incomplete)
        if any(item is None for item in parity) and any(item is not None for item in parity):
            raise ForwardObservationProtocolError("parity_evidence_must_be_complete_or_absent")
        for name in ("parity_pass", "parity_fail", "parity_incomplete"):
            if getattr(self, name) is not None:
                _count(getattr(self, name), name)
        for name in ("fill_model_hash", "cost_policy_hash"):
            if getattr(self, name) is not None:
                _sha(getattr(self, name), name)
        object.__setattr__(self, "content_hash", identity_hash_v1(self.identity()))

    def identity(self) -> dict[str, Any]:
        payload = {item.name: _encode(getattr(self, item.name)) for item in fields(self) if item.name != "content_hash"}
        return {"schema_version": CHECKPOINT_SCHEMA_VERSION_V1, **payload}


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CheckResultV1:
    check: str
    outcome: CheckOutcomeV1
    reason: str
    observed: str | None = None
    limit: str | None = None

    def identity(self) -> dict[str, Any]:
        return {"check": self.check, "outcome": self.outcome.value, "reason": self.reason,
                "observed": self.observed, "limit": self.limit}


@dataclass(frozen=True, slots=True)
class ObservationEvaluationV1:
    """One checkpoint's verdict under one protocol. ``CONTINUE`` means keep observing, never "passed"."""

    protocol: ForwardObservationProtocolV1
    checkpoint: ObservationCheckpointV1
    checks: tuple[CheckResultV1, ...]
    verdict: VerdictV1
    reasons: tuple[str, ...]
    paused_by_checkpoint_hash: str | None
    content_hash: str = field(init=False)
    evaluation_id: UUID = field(init=False)

    def __post_init__(self) -> None:
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "evaluation_id", uuid5(_NAMESPACE, f"evaluation:{digest}"))

    @property
    def claim(self) -> str:
        return CLAIM_BY_MODE_V1[self.protocol.operating_mode]

    def identity(self) -> dict[str, Any]:
        return {
            "schema_version": EVALUATION_SCHEMA_VERSION_V1,
            "protocol_content_hash": self.protocol.content_hash,
            "protocol_status": self.protocol.status.value,
            "checkpoint_content_hash": self.checkpoint.content_hash,
            "operating_mode": self.protocol.operating_mode.value,
            "claim": self.claim,
            "fictional": self.protocol.fictional,
            "as_of": _iso(self.checkpoint.as_of),
            "checks": [check.identity() for check in self.checks],
            "verdict": self.verdict.value,
            "reasons": list(self.reasons),
            "paused_by_checkpoint_hash": self.paused_by_checkpoint_hash,
        }


def _check(name: str, outcome: CheckOutcomeV1, reason: str, observed: object = None, limit: object = None) -> CheckResultV1:
    return CheckResultV1(name, outcome, reason, None if observed is None else str(_encode(observed)),
                         None if limit is None else str(_encode(limit)))


_W, _B, _M, _T = (CheckOutcomeV1.WITHIN, CheckOutcomeV1.BREACH, CheckOutcomeV1.MISSING_EVIDENCE,
                  CheckOutcomeV1.THRESHOLD_MISSING)


def _bounded_count(name: str, observed: int | None, limit: int | None, breach: str) -> CheckResultV1:
    if limit is None:
        return _check(name, _T, f"{MISSING_PREFIX}MAXIMUM_{name.upper()}")
    if observed is None:
        return _check(name, _M, f"{name.upper()}_EVIDENCE_MISSING", limit=limit)
    if observed > limit:
        return _check(name, _B, breach, observed, limit)
    return _check(name, _W, "WITHIN_LIMIT", observed, limit)


def _checks(protocol: ForwardObservationProtocolV1, point: ObservationCheckpointV1) -> tuple[CheckResultV1, ...]:
    limits = protocol.thresholds
    results: list[CheckResultV1] = []

    # Non-waivable: no threshold is needed and none can relax them.
    if point.as_of > protocol.observation_end:
        results.append(_check("observation_window", _B, "OBSERVATION_WINDOW_ENDED", point.as_of, protocol.observation_end))
    else:
        results.append(_check("observation_window", _W, "WITHIN_OBSERVATION_WINDOW", point.as_of, protocol.observation_end))
    kill_reason = {KillSwitchStateV1.ACTIVE: (_B, "KILL_SWITCH_ACTIVE"),
                   KillSwitchStateV1.UNKNOWN: (_M, "KILL_SWITCH_STATE_UNKNOWN"),
                   KillSwitchStateV1.INACTIVE: (_W, "KILL_SWITCH_INACTIVE")}[point.kill_switch_state]
    results.append(_check("kill_switch", *kill_reason))
    if point.parity_fail is None:
        results.append(_check("parity_failures", _M, "PARITY_EVIDENCE_MISSING"))
    elif point.parity_fail > 0:
        results.append(_check("parity_failures", _B, "LIVE_REPLAY_PARITY_FAILED", point.parity_fail, 0))
    else:
        results.append(_check("parity_failures", _W, "NO_PARITY_FAILURE", 0, 0))

    # Parity must keep up with decisions: every signal settled before as_of - window has an outcome.
    window = limits.parity_settlement_window
    if window is None:
        results.append(_check("parity_settlement", _T, f"{MISSING_PREFIX}PARITY_SETTLEMENT_WINDOW"))
    elif point.parity_assessed_through is None or point.parity_incomplete is None:
        results.append(_check("parity_settlement", _M, "PARITY_EVIDENCE_MISSING", limit=window))
    elif point.parity_assessed_through < point.as_of - window:
        results.append(_check("parity_settlement", _M, "PARITY_EVIDENCE_LAGGING", point.as_of - point.parity_assessed_through, window))
    elif point.parity_incomplete > 0:
        results.append(_check("parity_settlement", _M, "PARITY_INCOMPLETE_FOR_SETTLED_SIGNALS", point.parity_incomplete, 0))
    else:
        results.append(_check("parity_settlement", _W, "PARITY_SETTLED", point.as_of - point.parity_assessed_through, window))

    # Coverage: proven processing time over the elapsed observation time, compared exactly.
    elapsed = min(point.as_of, protocol.observation_end) - protocol.observation_start
    if limits.minimum_proven_coverage is None:
        results.append(_check("proven_coverage", _T, f"{MISSING_PREFIX}MINIMUM_PROVEN_COVERAGE"))
    elif point.proven_duration is None:
        results.append(_check("proven_coverage", _M, "RUNNER_LIVENESS_EVIDENCE_MISSING", limit=limits.minimum_proven_coverage))
    elif elapsed <= timedelta(0):
        results.append(_check("proven_coverage", _M, "NO_ELAPSED_OBSERVATION", limit=limits.minimum_proven_coverage))
    elif Decimal(_micros(point.proven_duration)) < limits.minimum_proven_coverage * Decimal(_micros(elapsed)):
        results.append(_check("proven_coverage", _B, "PROVEN_COVERAGE_BELOW_MINIMUM",
                              f"{_micros(point.proven_duration)}/{_micros(elapsed)}", limits.minimum_proven_coverage))
    else:
        results.append(_check("proven_coverage", _W, "WITHIN_LIMIT",
                              f"{_micros(point.proven_duration)}/{_micros(elapsed)}", limits.minimum_proven_coverage))

    if limits.maximum_unproven_gap is None:
        results.append(_check("unproven_gap", _T, f"{MISSING_PREFIX}MAXIMUM_UNPROVEN_GAP"))
    elif point.longest_unproven_gap is None:
        results.append(_check("unproven_gap", _M, "RUNNER_LIVENESS_EVIDENCE_MISSING", limit=limits.maximum_unproven_gap))
    elif point.longest_unproven_gap > limits.maximum_unproven_gap:
        results.append(_check("unproven_gap", _B, "UNPROVEN_GAP_ABOVE_MAXIMUM", point.longest_unproven_gap, limits.maximum_unproven_gap))
    else:
        results.append(_check("unproven_gap", _W, "WITHIN_LIMIT", point.longest_unproven_gap, limits.maximum_unproven_gap))

    if limits.maximum_market_data_age is None:
        results.append(_check("market_data_age", _T, f"{MISSING_PREFIX}MAXIMUM_MARKET_DATA_AGE"))
    elif point.latest_market_knowledge_at is None:
        results.append(_check("market_data_age", _M, "MARKET_KNOWLEDGE_EVIDENCE_MISSING", limit=limits.maximum_market_data_age))
    else:
        age = point.as_of - point.latest_market_knowledge_at
        outcome, reason = (_B, "MARKET_DATA_STALE") if age > limits.maximum_market_data_age else (_W, "WITHIN_LIMIT")
        results.append(_check("market_data_age", outcome, reason, age, limits.maximum_market_data_age))

    # Drawdown (gate G2): a shown breach is reported on any mark basis; "within" needs proven marks.
    if limits.maximum_drawdown is None or limits.equity_unit is None:
        missing = "MAXIMUM_DRAWDOWN" if limits.maximum_drawdown is None else "EQUITY_UNIT"
        results.append(_check("drawdown", _T, f"{MISSING_PREFIX}{missing}"))
    elif point.peak_equity is None or point.current_equity is None:
        results.append(_check("drawdown", _M, "EQUITY_EVIDENCE_MISSING", limit=limits.maximum_drawdown))
    else:
        if point.equity_unit != limits.equity_unit:
            raise ForwardObservationProtocolError("equity_unit_mismatch")
        drawdown = point.peak_equity - point.current_equity
        if drawdown > limits.maximum_drawdown:
            results.append(_check("drawdown", _B, "DRAWDOWN_ABOVE_MAXIMUM", drawdown, limits.maximum_drawdown))
        elif point.equity_mark_basis is EquityMarkBasisV1.FILL_PRICE_ONLY:
            results.append(_check("drawdown", _M, "DRAWDOWN_NOT_MARKED_TO_MARKET", drawdown, limits.maximum_drawdown))
        else:
            results.append(_check("drawdown", _W, "WITHIN_LIMIT", drawdown, limits.maximum_drawdown))

    # Costs: only under the preregistered cost policy; no round trip yet means nothing to compare.
    if limits.maximum_cost_per_side_bps is None or limits.cost_policy_hash is None:
        missing = "MAXIMUM_COST_PER_SIDE_BPS" if limits.maximum_cost_per_side_bps is None else "COST_POLICY_HASH"
        results.append(_check("cost_per_side", _T, f"{MISSING_PREFIX}{missing}"))
    elif point.cost_policy_hash is None:
        results.append(_check("cost_per_side", _M, "COST_POLICY_UNDECLARED", limit=limits.maximum_cost_per_side_bps))
    elif point.cost_policy_hash != limits.cost_policy_hash:
        results.append(_check("cost_per_side", _B, "COST_POLICY_CHANGED", point.cost_policy_hash, limits.cost_policy_hash))
    elif point.closed_round_trips is None:
        results.append(_check("cost_per_side", _M, "ROUND_TRIP_EVIDENCE_MISSING", limit=limits.maximum_cost_per_side_bps))
    elif point.closed_round_trips == 0:
        results.append(_check("cost_per_side", _W, "NO_CLOSED_ROUND_TRIP_YET", 0, limits.maximum_cost_per_side_bps))
    elif point.observed_cost_per_side_bps is None:
        results.append(_check("cost_per_side", _M, "COST_NOT_OBSERVED", limit=limits.maximum_cost_per_side_bps))
    elif point.observed_cost_per_side_bps > limits.maximum_cost_per_side_bps:
        results.append(_check("cost_per_side", _B, "COST_ABOVE_PREREGISTERED_MAXIMUM",
                              point.observed_cost_per_side_bps, limits.maximum_cost_per_side_bps))
    else:
        results.append(_check("cost_per_side", _W, "WITHIN_LIMIT", point.observed_cost_per_side_bps, limits.maximum_cost_per_side_bps))

    # Fill model (gate G3): the exact preregistered identity, never an undeclared or changed one.
    if limits.fill_model_hash is None:
        results.append(_check("fill_model", _T, f"{MISSING_PREFIX}FILL_MODEL_HASH"))
    elif point.fill_model_hash is None:
        results.append(_check("fill_model", _M, "FILL_MODEL_UNDECLARED"))
    elif point.fill_model_hash != limits.fill_model_hash:
        results.append(_check("fill_model", _B, "FILL_MODEL_CHANGED", point.fill_model_hash, limits.fill_model_hash))
    else:
        results.append(_check("fill_model", _W, "PREREGISTERED_FILL_MODEL", point.fill_model_hash, limits.fill_model_hash))

    results.append(_bounded_count("unfilled_signals", point.unfilled_signals, limits.maximum_unfilled_signals,
                                  "UNFILLED_SIGNALS_ABOVE_MAXIMUM"))
    results.append(_bounded_count("chain_breaks", point.chain_breaks, limits.maximum_chain_breaks, "CHAIN_BREAKS_ABOVE_MAXIMUM"))
    return tuple(results)


def _bind(protocol: ForwardObservationProtocolV1, point: ObservationCheckpointV1) -> None:
    if not isinstance(point, ObservationCheckpointV1):
        raise ForwardObservationProtocolError("checkpoint_invalid")
    if point.protocol_content_hash != protocol.content_hash:
        raise ForwardObservationProtocolError("checkpoint_names_another_protocol")
    if point.operating_mode is not protocol.operating_mode:
        raise ForwardObservationProtocolError("operating_mode_mismatch")
    if point.fictional != protocol.fictional:
        raise ForwardObservationProtocolError("fictional_flag_mismatch")
    if (point.study_id, point.trial_id, point.symbol) != (protocol.study_id, protocol.trial_id, protocol.symbol):
        raise ForwardObservationProtocolError("checkpoint_subject_mismatch")
    if point.as_of < protocol.observation_start:
        raise ForwardObservationProtocolError("checkpoint_before_observation_start")
    elapsed = min(point.as_of, protocol.observation_end) - protocol.observation_start
    for name in ("proven_duration", "longest_unproven_gap"):
        value = getattr(point, name)
        if value is not None and value > elapsed:
            raise ForwardObservationProtocolError(f"{name}_exceeds_elapsed_observation")


def evaluate_forward_observation_v1(
    protocol: ForwardObservationProtocolV1, checkpoints: Sequence[ObservationCheckpointV1]
) -> tuple[ObservationEvaluationV1, ...]:
    """Evaluate a hash-chained checkpoint timeline in order; ``PAUSE`` latches for the rest of it."""
    if not isinstance(protocol, ForwardObservationProtocolV1):
        raise ForwardObservationProtocolError("protocol_invalid")
    if not checkpoints:
        raise ForwardObservationProtocolError("checkpoint_timeline_empty")
    evaluations: list[ObservationEvaluationV1] = []
    previous: ObservationCheckpointV1 | None = None
    paused_by: str | None = None
    for index, point in enumerate(checkpoints):
        _bind(protocol, point)
        if point.sequence != index:
            raise ForwardObservationProtocolError("checkpoint_sequence_not_contiguous")
        if previous is not None:
            if point.previous_checkpoint_hash != previous.content_hash:
                raise ForwardObservationProtocolError("checkpoint_chain_broken")
            if point.as_of <= previous.as_of:
                raise ForwardObservationProtocolError("checkpoint_as_of_not_increasing")
        checks = _checks(protocol, point)
        reasons = sorted({check.reason for check in checks if check.outcome is not CheckOutcomeV1.WITHIN})
        breached = any(check.outcome is CheckOutcomeV1.BREACH for check in checks)
        if paused_by is None and breached:
            paused_by = point.content_hash
        if paused_by is not None:
            verdict = VerdictV1.PAUSE
            if paused_by != point.content_hash:
                reasons.append(PAUSED_AWAITING_OWNER)
        elif protocol.status is ProtocolStatusV1.DRAFT or reasons:
            verdict = VerdictV1.INCOMPLETE
        else:
            verdict = VerdictV1.CONTINUE
        all_reasons = tuple(sorted(set(reasons) | set(protocol.missing())))
        evaluations.append(ObservationEvaluationV1(protocol, point, checks, verdict, all_reasons, paused_by))
        previous = point
    return tuple(evaluations)
