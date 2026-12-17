"""Phase 3B-1 -- a preregistered forward observation protocol and a deterministic evaluator (offline).

``RESEARCH_ONLY`` / evaluation only. Pure and import-light: no network, no database, no file
access, no migration, no economic assumption. A protocol is recorded *before* observation
starts; the evaluator compares one declared :class:`ObservationRecordV1` with it. The result
is never trading authority, never an order, a size, a recommendation or an activation, and it
never says anything was "passed", "approved" or "activated". End-of-window judgement stays
with ``incubation_exit_criteria_v1``.

Requirement: MASTER_ROADMAP consolidated delivery plan, row 3B ("compare prospective costs,
returns and coverage to thresholds defined before observation ... pause on material
breaches"), and issue #351 slice 3B-1.

Operating modes
---------------
:class:`ObservationModeV1` labels what the evidence *is*. Every mode is a non-executing
observation label. No mode means orders, paper activation or live trading, and the
:attr:`ObservationEvaluationV1.activation` field is always
:data:`NOT_ACTIVATABLE_IN_THIS_MODULE`. A historical replay result is never forward evidence
and a simulated-model result is never market evidence: a record whose mode differs from the
protocol's mode PAUSEs the evaluation.

No defaults, no invented thresholds
-----------------------------------
Every protocol field must be stated. ``None`` means missing and yields
``MISSING_OWNER_<FIELD>``; the protocol is then ``UNCONFIGURED`` and evaluates nothing.
Thresholds are ``Decimal`` values on the declared ``threshold_quantum``; a value that is not
exactly on the quantum is refused (``<field>_off_quantum``), never rounded. The strategy,
dataset and risk-policy references are identity hashes (64 lowercase hex) and must be
stated. The protocol must be preregistered at or before the window start.

Evaluation states (fail closed)
-------------------------------
Precedence: ``UNCONFIGURED`` > ``PAUSE`` > ``INCOMPLETE`` > ``NO_PAUSE_CONDITION_OBSERVED``.
The last state only says that, for the declared record, no pause or incompleteness trigger
fired; it is not readiness, acceptance or authority. ``None`` in a record is a missing input
(``MISSING_INPUT_<FIELD>``, INCOMPLETE). PAUSE triggers: kill switch asserted, identity or
mode mismatch, look-ahead (an event received after ``as_of``, or before its bar closed),
duplicate event or bar, event off the declared grid or outside the window, stale or late
data, a gap run beyond the owner's limit, coverage below the owner's minimum, drawdown or
daily loss above the owner's limit. INCOMPLETE triggers: any missing input, any observed gap
(never bridged), missing mandatory gate evidence.

Mandatory gate records
----------------------
Issue #351 (owner ruling 2026-12-16) requires three gates to be closed before any forward
paper activation. This module only requires each to be *explicitly evidenced* in the record
by a hash; it activates nothing and does not judge the evidence:

* ``G1_KILL_SWITCH_ENFORCEMENT``: the forward runner consults the persisted kill switch;
* ``G2_MARK_TO_MARKET_DRAWDOWN_AND_DAILY_LOSS``: per-bar proven-mark evaluation;
* ``G3_NO_HIDDEN_EXECUTION_DEFAULTS``: no defaulted economic parameter, deterministic
  identities, prices and quantities quantized before hashing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5

from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "forward-observation-protocol-v1"
EVALUATION_SCHEMA_VERSION_V1: Final = "forward-observation-evaluation-v1"
CLAIM_V1: Final = "RESEARCH_OBSERVATION_EVALUATION_NOT_ACTIVATION_OR_TRADING_AUTHORITY"
NOT_ACTIVATABLE_IN_THIS_MODULE: Final = "NOT_ACTIVATABLE_IN_THIS_MODULE"
MAXIMUM_EXPECTED_BARS_V1: Final = 100_000

_NAMESPACE: Final = uuid5(NAMESPACE_URL, "trade_platform.forward_observation_protocol_v1")
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")


class ForwardObservationProtocolError(ValueError):
    """Raised for a malformed protocol or record; the message is a stable code."""


class ObservationModeV1(StrEnum):
    """What the evidence is. Every member is a non-executing observation label."""

    HISTORICAL_REPLAY_OBSERVATION = "HISTORICAL_REPLAY_OBSERVATION"
    SIMULATED_MODEL_OBSERVATION = "SIMULATED_MODEL_OBSERVATION"
    FORWARD_SIGNAL_OBSERVATION = "FORWARD_SIGNAL_OBSERVATION"


class ProtocolStatusV1(StrEnum):
    CONFIGURED = "CONFIGURED"
    UNCONFIGURED = "UNCONFIGURED"


class EvaluationStateV1(StrEnum):
    UNCONFIGURED = "UNCONFIGURED"
    PAUSE = "PAUSE"
    INCOMPLETE = "INCOMPLETE"
    NO_PAUSE_CONDITION_OBSERVED = "NO_PAUSE_CONDITION_OBSERVED"


class MandatoryGateV1(StrEnum):
    G1_KILL_SWITCH_ENFORCEMENT = "G1_KILL_SWITCH_ENFORCEMENT"
    G2_MARK_TO_MARKET_DRAWDOWN_AND_DAILY_LOSS = "G2_MARK_TO_MARKET_DRAWDOWN_AND_DAILY_LOSS"
    G3_NO_HIDDEN_EXECUTION_DEFAULTS = "G3_NO_HIDDEN_EXECUTION_DEFAULTS"


REQUIRED_GATES_V1: Final[tuple[MandatoryGateV1, ...]] = tuple(MandatoryGateV1)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def canonical_decimal_v1(value: Decimal) -> str:
    """One string per value: ``1.50`` and ``1.5`` hash identically; zero is ``0``."""
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ForwardObservationProtocolError("value_must_be_a_finite_decimal")
    return "0" if value.is_zero() else format(value.normalize(), "f")


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _aware(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ForwardObservationProtocolError(f"{name}_must_be_timezone_aware")
    return value.astimezone(UTC)


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ForwardObservationProtocolError(f"{name}_must_be_nonempty_trimmed_text")
    return value


def _hash_ref(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SHA256.match(value):
        raise ForwardObservationProtocolError(f"{name}_must_be_64_lowercase_hex")
    return value


def _positive_int(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ForwardObservationProtocolError(f"{name}_must_be_a_positive_integer")
    return value


def _on_quantum(value: object, quantum: Decimal, name: str, *, allow_zero: bool) -> Decimal:
    """Refuse (never round) a value that is not exactly on ``quantum``."""
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ForwardObservationProtocolError(f"{name}_must_be_a_finite_decimal")
    if value < 0 or (value == 0 and not allow_zero):
        raise ForwardObservationProtocolError(f"{name}_out_of_range")
    try:
        exact = value.quantize(quantum) == value
    except InvalidOperation as error:
        raise ForwardObservationProtocolError(f"{name}_off_quantum") from error
    if not exact:
        raise ForwardObservationProtocolError(f"{name}_off_quantum")
    return value


def _missing_code(name: str) -> str:
    return f"MISSING_OWNER_{name.upper()}"


def _input_code(name: str) -> str:
    return f"MISSING_INPUT_{name.upper()}"


#: Protocol fields the owner must state. ``None`` is missing, never a default.
PROTOCOL_FIELDS_V1: Final[tuple[str, ...]] = (
    "mode",
    "strategy_ref",
    "dataset_ref",
    "risk_policy_ref",
    "preregistered_at",
    "window_start",
    "window_end",
    "bar_interval_seconds",
    "threshold_quantum",
    "minimum_coverage_ratio",
    "maximum_gap_run_bars",
    "maximum_data_age_seconds",
    "maximum_drawdown",
    "maximum_daily_loss",
)


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ForwardObservationProtocolV1:
    """One preregistered protocol, content-addressed. ``None`` = missing, never a default."""

    name: str
    protocol_version: str
    mode: ObservationModeV1 | None = None
    strategy_ref: str | None = None
    dataset_ref: str | None = None
    risk_policy_ref: str | None = None
    preregistered_at: datetime | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    bar_interval_seconds: int | None = None
    threshold_quantum: Decimal | None = None
    minimum_coverage_ratio: Decimal | None = None
    maximum_gap_run_bars: int | None = None
    maximum_data_age_seconds: int | None = None
    maximum_drawdown: Decimal | None = None
    maximum_daily_loss: Decimal | None = None
    protocol_id: UUID = field(init=False)
    content_hash: str = field(init=False)
    status: ProtocolStatusV1 = field(init=False)
    missing: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        _text(self.name, "name")
        _text(self.protocol_version, "protocol_version")
        missing = tuple(_missing_code(n) for n in PROTOCOL_FIELDS_V1 if getattr(self, n) is None)
        if self.mode is not None and not isinstance(self.mode, ObservationModeV1):
            raise ForwardObservationProtocolError("mode_unknown")
        for ref in ("strategy_ref", "dataset_ref", "risk_policy_ref"):
            if getattr(self, ref) is not None:
                _hash_ref(getattr(self, ref), ref)
        times = {n: _aware(getattr(self, n), n) for n in ("preregistered_at", "window_start", "window_end")
                 if getattr(self, n) is not None}
        for n, v in times.items():
            object.__setattr__(self, n, v)
        start, end, pre = times.get("window_start"), times.get("window_end"), times.get("preregistered_at")
        if start is not None and end is not None and end <= start:
            raise ForwardObservationProtocolError("window_end_must_follow_window_start")
        if pre is not None and start is not None and pre > start:
            raise ForwardObservationProtocolError("protocol_must_be_preregistered_before_window_start")
        if self.bar_interval_seconds is not None:
            _positive_int(self.bar_interval_seconds, "bar_interval_seconds")
            if start is not None and end is not None:
                span = int((end - start).total_seconds())
                if span % self.bar_interval_seconds != 0:
                    raise ForwardObservationProtocolError("window_must_be_a_whole_number_of_bars")
                if span // self.bar_interval_seconds > MAXIMUM_EXPECTED_BARS_V1:
                    raise ForwardObservationProtocolError("expected_bar_count_above_maximum")
        if self.maximum_gap_run_bars is not None:
            _positive_int(self.maximum_gap_run_bars, "maximum_gap_run_bars")
        if self.maximum_data_age_seconds is not None:
            _positive_int(self.maximum_data_age_seconds, "maximum_data_age_seconds")
        quantum = self.threshold_quantum
        if quantum is not None:
            if not isinstance(quantum, Decimal) or not quantum.is_finite() or quantum <= 0:
                raise ForwardObservationProtocolError("threshold_quantum_must_be_a_positive_decimal")
            if self.minimum_coverage_ratio is not None:
                ratio = _on_quantum(self.minimum_coverage_ratio, quantum, "minimum_coverage_ratio", allow_zero=False)
                if ratio > 1:
                    raise ForwardObservationProtocolError("minimum_coverage_ratio_out_of_range")
            if self.maximum_drawdown is not None:
                _on_quantum(self.maximum_drawdown, quantum, "maximum_drawdown", allow_zero=False)
            if self.maximum_daily_loss is not None:
                _on_quantum(self.maximum_daily_loss, quantum, "maximum_daily_loss", allow_zero=False)
        elif any(getattr(self, n) is not None for n in ("minimum_coverage_ratio", "maximum_drawdown",
                                                         "maximum_daily_loss")):
            raise ForwardObservationProtocolError("threshold_stated_without_a_quantum")
        object.__setattr__(self, "missing", missing)
        object.__setattr__(
            self, "status", ProtocolStatusV1.UNCONFIGURED if missing else ProtocolStatusV1.CONFIGURED
        )
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "protocol_id", uuid5(_NAMESPACE, digest))

    def identity(self) -> dict[str, Any]:
        def dec(v: Decimal | None) -> str | None:
            return None if v is None else canonical_decimal_v1(v)

        def when(v: datetime | None) -> str | None:
            return None if v is None else _iso(v)

        return {
            "schema_version": SCHEMA_VERSION_V1,
            "name": self.name,
            "protocol_version": self.protocol_version,
            "mode": None if self.mode is None else self.mode.value,
            "strategy_ref": self.strategy_ref,
            "dataset_ref": self.dataset_ref,
            "risk_policy_ref": self.risk_policy_ref,
            "preregistered_at": when(self.preregistered_at),
            "window_start": when(self.window_start),
            "window_end": when(self.window_end),
            "bar_interval_seconds": self.bar_interval_seconds,
            "threshold_quantum": dec(self.threshold_quantum),
            "minimum_coverage_ratio": dec(self.minimum_coverage_ratio),
            "maximum_gap_run_bars": self.maximum_gap_run_bars,
            "maximum_data_age_seconds": self.maximum_data_age_seconds,
            "maximum_drawdown": dec(self.maximum_drawdown),
            "maximum_daily_loss": dec(self.maximum_daily_loss),
            "required_gates": [g.value for g in REQUIRED_GATES_V1],
            "activation": NOT_ACTIVATABLE_IN_THIS_MODULE,
        }


# ---------------------------------------------------------------------------
# Observation record
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObservedEventV1:
    """One observed bar/event: its bar open instant and the instant it was received."""

    event_id: str
    bar_open_time: datetime
    received_at: datetime

    def __post_init__(self) -> None:
        _text(self.event_id, "event_id")
        object.__setattr__(self, "bar_open_time", _aware(self.bar_open_time, "bar_open_time"))
        object.__setattr__(self, "received_at", _aware(self.received_at, "received_at"))


@dataclass(frozen=True, slots=True)
class GateEvidenceV1:
    """An explicit evidence record for one mandatory gate. Stated, not judged, here."""

    gate: MandatoryGateV1
    evidence_hash: str
    closed_by: str

    def __post_init__(self) -> None:
        if not isinstance(self.gate, MandatoryGateV1):
            raise ForwardObservationProtocolError("gate_unknown")
        _hash_ref(self.evidence_hash, "evidence_hash")
        _text(self.closed_by, "closed_by")


@dataclass(frozen=True, slots=True)
class ObservationRecordV1:
    """A declared observation. ``None`` = missing input (INCOMPLETE), never a default."""

    mode: ObservationModeV1 | None = None
    strategy_ref: str | None = None
    dataset_ref: str | None = None
    risk_policy_ref: str | None = None
    as_of: datetime | None = None
    events: tuple[ObservedEventV1, ...] | None = None
    kill_switch_asserted: bool | None = None
    observed_maximum_drawdown: Decimal | None = None
    observed_maximum_daily_loss: Decimal | None = None
    gate_evidence: tuple[GateEvidenceV1, ...] | None = None

    def __post_init__(self) -> None:
        if self.mode is not None and not isinstance(self.mode, ObservationModeV1):
            raise ForwardObservationProtocolError("mode_unknown")
        for ref in ("strategy_ref", "dataset_ref", "risk_policy_ref"):
            if getattr(self, ref) is not None:
                _hash_ref(getattr(self, ref), ref)
        if self.as_of is not None:
            object.__setattr__(self, "as_of", _aware(self.as_of, "as_of"))
        if self.events is not None:
            object.__setattr__(self, "events", tuple(self.events))
            if not all(isinstance(e, ObservedEventV1) for e in self.events):
                raise ForwardObservationProtocolError("events_type")
        if self.kill_switch_asserted is not None and not isinstance(self.kill_switch_asserted, bool):
            raise ForwardObservationProtocolError("kill_switch_asserted_type")
        for n in ("observed_maximum_drawdown", "observed_maximum_daily_loss"):
            v = getattr(self, n)
            if v is not None and (not isinstance(v, Decimal) or not v.is_finite() or v < 0):
                raise ForwardObservationProtocolError(f"{n}_must_be_a_nonnegative_decimal")
        if self.gate_evidence is not None:
            object.__setattr__(self, "gate_evidence", tuple(self.gate_evidence))
            if not all(isinstance(g, GateEvidenceV1) for g in self.gate_evidence):
                raise ForwardObservationProtocolError("gate_evidence_type")
            gates = [g.gate for g in self.gate_evidence]
            if len(set(gates)) != len(gates):
                raise ForwardObservationProtocolError("gate_evidence_duplicate_gate")

    def identity(self) -> dict[str, Any]:
        events = sorted(
            ({"event_id": e.event_id, "bar_open_time": _iso(e.bar_open_time), "received_at": _iso(e.received_at)}
             for e in (self.events or ())),
            key=lambda item: (item["bar_open_time"], item["event_id"], item["received_at"]),
        )
        gates = sorted(
            ({"gate": g.gate.value, "evidence_hash": g.evidence_hash, "closed_by": g.closed_by}
             for g in (self.gate_evidence or ())),
            key=lambda item: item["gate"],
        )
        return {
            "mode": None if self.mode is None else self.mode.value,
            "strategy_ref": self.strategy_ref,
            "dataset_ref": self.dataset_ref,
            "risk_policy_ref": self.risk_policy_ref,
            "as_of": None if self.as_of is None else _iso(self.as_of),
            "events": None if self.events is None else events,
            "kill_switch_asserted": self.kill_switch_asserted,
            "observed_maximum_drawdown": (None if self.observed_maximum_drawdown is None
                                          else canonical_decimal_v1(self.observed_maximum_drawdown)),
            "observed_maximum_daily_loss": (None if self.observed_maximum_daily_loss is None
                                            else canonical_decimal_v1(self.observed_maximum_daily_loss)),
            "gate_evidence": None if self.gate_evidence is None else gates,
        }


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObservationEvaluationV1:
    """The deterministic result. Never a pass, approval or activation."""

    state: EvaluationStateV1
    protocol_content_hash: str
    record_content_hash: str | None
    pause_reasons: tuple[str, ...]
    incomplete_reasons: tuple[str, ...]
    missing_owner_fields: tuple[str, ...]
    expected_bar_count: int | None
    due_bar_count: int | None
    observed_due_bar_count: int | None
    window_complete: bool | None
    gap_runs: tuple[tuple[str, int], ...]
    evaluation_hash: str = field(init=False)
    evaluation_id: UUID = field(init=False)
    claim: str = field(init=False, default=CLAIM_V1)
    activation: str = field(init=False, default=NOT_ACTIVATABLE_IN_THIS_MODULE)

    def __post_init__(self) -> None:
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "evaluation_hash", digest)
        object.__setattr__(self, "evaluation_id", uuid5(_NAMESPACE, digest))

    def identity(self) -> dict[str, Any]:
        return {
            "schema_version": EVALUATION_SCHEMA_VERSION_V1,
            "state": self.state.value,
            "protocol_content_hash": self.protocol_content_hash,
            "record_content_hash": self.record_content_hash,
            "pause_reasons": list(self.pause_reasons),
            "incomplete_reasons": list(self.incomplete_reasons),
            "missing_owner_fields": list(self.missing_owner_fields),
            "expected_bar_count": self.expected_bar_count,
            "due_bar_count": self.due_bar_count,
            "observed_due_bar_count": self.observed_due_bar_count,
            "window_complete": self.window_complete,
            "gap_runs": [[start, length] for start, length in self.gap_runs],
            "claim": CLAIM_V1,
            "activation": NOT_ACTIVATABLE_IN_THIS_MODULE,
        }


def evaluate_observation_v1(
    protocol: ForwardObservationProtocolV1, record: ObservationRecordV1
) -> ObservationEvaluationV1:
    """Compare one declared record with a protocol. Pure and deterministic; fails closed."""
    if not isinstance(protocol, ForwardObservationProtocolV1) or not isinstance(record, ObservationRecordV1):
        raise ForwardObservationProtocolError("evaluate_arguments_type")
    if protocol.status is ProtocolStatusV1.UNCONFIGURED:
        return ObservationEvaluationV1(
            state=EvaluationStateV1.UNCONFIGURED, protocol_content_hash=protocol.content_hash,
            record_content_hash=None, pause_reasons=(), incomplete_reasons=(),
            missing_owner_fields=protocol.missing, expected_bar_count=None, due_bar_count=None,
            observed_due_bar_count=None, window_complete=None, gap_runs=(),
        )
    pause: set[str] = set()
    incomplete: set[str] = set()

    for name in ("mode", "strategy_ref", "dataset_ref", "risk_policy_ref"):
        got = getattr(record, name)
        if got is None:
            incomplete.add(_input_code(name))
        elif got != getattr(protocol, name):
            pause.add(f"{name.upper()}_MISMATCH")
    if record.kill_switch_asserted is None:
        incomplete.add(_input_code("kill_switch_asserted"))
    elif record.kill_switch_asserted:
        pause.add("KILL_SWITCH_ASSERTED")

    quantum = _req_dec(protocol.threshold_quantum)  # a CONFIGURED protocol states every field
    for observed, limit, name, code in (
        (record.observed_maximum_drawdown, protocol.maximum_drawdown, "observed_maximum_drawdown",
         "DRAWDOWN_ABOVE_LIMIT"),
        (record.observed_maximum_daily_loss, protocol.maximum_daily_loss, "observed_maximum_daily_loss",
         "DAILY_LOSS_ABOVE_LIMIT"),
    ):
        if observed is None:
            incomplete.add(_input_code(name))
            continue
        _on_quantum(observed, quantum, name, allow_zero=True)
        if observed > _req_dec(limit):
            pause.add(code)

    if record.gate_evidence is None:
        incomplete.add(_input_code("gate_evidence"))
    else:
        present = {g.gate for g in record.gate_evidence}
        for gate in REQUIRED_GATES_V1:
            if gate not in present:
                incomplete.add(f"MISSING_GATE_EVIDENCE_{gate.value.split('_', 1)[0]}")

    expected = due = observed_due = None
    window_complete: bool | None = None
    gap_runs: tuple[tuple[str, int], ...] = ()
    if record.as_of is None:
        incomplete.add(_input_code("as_of"))
    if record.events is None:
        incomplete.add(_input_code("events"))
    if record.as_of is not None and record.as_of < _req(protocol.preregistered_at):
        pause.add("AS_OF_BEFORE_PREREGISTRATION")
    if record.as_of is not None and record.events is not None:
        expected, due, observed_due, window_complete, gap_runs = _evaluate_events(
            protocol, record.as_of, record.events, pause, incomplete
        )
    state = (EvaluationStateV1.PAUSE if pause else EvaluationStateV1.INCOMPLETE if incomplete
             else EvaluationStateV1.NO_PAUSE_CONDITION_OBSERVED)
    return ObservationEvaluationV1(
        state=state, protocol_content_hash=protocol.content_hash,
        record_content_hash=identity_hash_v1(record.identity()),
        pause_reasons=tuple(sorted(pause)), incomplete_reasons=tuple(sorted(incomplete)),
        missing_owner_fields=(), expected_bar_count=expected, due_bar_count=due,
        observed_due_bar_count=observed_due, window_complete=window_complete, gap_runs=gap_runs,
    )


def _req(value: datetime | None) -> datetime:
    if value is None:  # unreachable for a CONFIGURED protocol; fail closed regardless
        raise ForwardObservationProtocolError("protocol_field_missing")
    return value


def _evaluate_events(
    protocol: ForwardObservationProtocolV1, as_of: datetime, events: Sequence[ObservedEventV1],
    pause: set[str], incomplete: set[str],
) -> tuple[int, int, int, bool, tuple[tuple[str, int], ...]]:
    start, end = _req(protocol.window_start), _req(protocol.window_end)
    interval = timedelta(seconds=int(_req_int(protocol.bar_interval_seconds)))
    max_age = timedelta(seconds=_req_int(protocol.maximum_data_age_seconds))
    max_gap = _req_int(protocol.maximum_gap_run_bars)
    expected = int((end - start) / interval)
    grid = [start + interval * k for k in range(expected)]
    grid_set = set(grid)
    due_bars = [b for b in grid if b + interval <= as_of]
    seen_ids: set[str] = set()
    seen_bars: set[datetime] = set()
    for event in events:
        if event.event_id in seen_ids or event.bar_open_time in seen_bars:
            pause.add("DUPLICATE_EVENT")
        seen_ids.add(event.event_id)
        seen_bars.add(event.bar_open_time)
        if event.bar_open_time not in grid_set:
            pause.add("EVENT_OFF_GRID_OR_OUTSIDE_WINDOW")
            continue
        close = event.bar_open_time + interval
        if event.received_at > as_of or event.received_at < close:
            pause.add("LOOKAHEAD_VIOLATION")
        elif event.received_at - close > max_age:
            pause.add("LATE_EVENT")
    on_grid = [e for e in events if e.bar_open_time in grid_set]
    if due_bars and not on_grid:
        incomplete.add(_input_code("events"))
    reference = min(as_of, end)
    if on_grid and reference - max(e.received_at for e in on_grid) > max_age and as_of < end:
        pause.add("STALE_DATA")
    observed_due_set = {e.bar_open_time for e in on_grid} & set(due_bars)
    runs: list[tuple[str, int]] = []
    run_start: datetime | None = None
    run_len = 0
    for bar in due_bars:
        if bar not in observed_due_set:
            run_start = run_start or bar
            run_len += 1
        elif run_start is not None:
            runs.append((_iso(run_start), run_len))
            run_start, run_len = None, 0
    if run_start is not None:
        runs.append((_iso(run_start), run_len))
    if runs and on_grid:
        incomplete.add("GAP_OBSERVED")
    if any(length > max_gap for _, length in runs):
        pause.add("GAP_RUN_ABOVE_LIMIT")
    if due_bars:
        ratio = Decimal(len(observed_due_set)) / Decimal(len(due_bars))
        if ratio < _req_dec(protocol.minimum_coverage_ratio):
            pause.add("COVERAGE_BELOW_MINIMUM")
    return expected, len(due_bars), len(observed_due_set), as_of >= end, tuple(runs)


def _req_int(value: int | None) -> int:
    if value is None:
        raise ForwardObservationProtocolError("protocol_field_missing")
    return value


def _req_dec(value: Decimal | None) -> Decimal:
    if value is None:
        raise ForwardObservationProtocolError("protocol_field_missing")
    return value
