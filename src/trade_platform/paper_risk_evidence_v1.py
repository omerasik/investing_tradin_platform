"""Stored evidence the paper account's risk gates need: kill-switch history and proven bar marks.

``RESEARCH_ONLY`` / paper only, and read-only. This is not a second kill-switch
authority: it reads the append-only ``kill_switch_events`` log that
:class:`~trade_platform.risk.PostgresKillSwitchRegistry` writes, and answers what
that log said at a past instant. A ledger replay therefore uses the state of each
decision's own time, never today's.

Kill switches
-------------
``docs/RISK_MANAGEMENT_POLICY.md``: *"kill switches prevent new orders, preserve
logs, notify the operator and require explicit reactivation."* The text makes no
exception for a closing order, and the execution ``RiskEngine`` makes none, so a
new paper order in either direction is refused while a switch applies. An order
decided before the switch is not a new order: its closing leg still executes, its
risk-adding leg does not. A log that cannot be read, or holds a row that cannot be
understood, refuses as :data:`KILL_SWITCH_STATE_UNREADABLE`.

Paper scopes: ``GLOBAL``, ``ACCOUNT:<account id>``, ``INSTRUMENT:<exchange symbol>``
and ``STRATEGY:<study id | trial id | strategy family>``. What cannot be attributed
applies: the paper ledger records no broker, exchange or asset class, an instrument
value that is not an exchange symbol names some other registry's instrument, and an
order whose family is unknown matches every strategy switch.

Marks
-----
A mark is the close of a completed one-minute bar the runner consumed and recorded
(``runner_consumed_live_bars``, re-derived by its own verified reader), usable only
from that bar's complete market-knowledge time. A sequence-ambiguous close, or two
recorded closes that disagree, proves no price: that minute stays missing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Final

from .risk import blocking_kill_switch_scopes, validate_kill_switch_scope
from .strategy_lab_study_v1 import identity_hash_v1

if TYPE_CHECKING:
    from .live_signals_v1 import LiveBarV1

KILL_SWITCH_ACTIVE: Final = "KILL_SWITCH_ACTIVE"
KILL_SWITCH_STATE_UNREADABLE: Final = "KILL_SWITCH_STATE_UNREADABLE"
MARK_MISSING: Final = "OPEN_POSITION_MARK_MISSING_DRAWDOWN_UNPROVEN"
MARK_STALE: Final = "OPEN_POSITION_MARK_STALE_DRAWDOWN_UNPROVEN"
MINUTE_MICROS: Final = 60_000_000
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_EXCHANGE_SYMBOL: Final = re.compile(r"[A-Z0-9]{2,20}")
_SAVEPOINT: Final = "paper_kill_switch_read"


def _micros(value: datetime) -> int:
    if value.tzinfo is None:
        raise ValueError("instant_must_be_timezone_aware")
    return (value.astimezone(UTC) - _EPOCH) // timedelta(microseconds=1)


@dataclass(frozen=True, slots=True)
class PaperKillSwitchEventV1:
    occurred_at_micros: int
    event_id: str
    scope: str
    active: bool

    def payload(self) -> list[Any]:
        return [self.occurred_at_micros, self.event_id, self.scope, self.active]


@dataclass(frozen=True, slots=True)
class KillSwitchHistoryV1:
    """The kill-switch log up to one reading; ``readable=False`` refuses every order."""

    readable: bool
    events: tuple[PaperKillSwitchEventV1, ...] = ()

    def __post_init__(self) -> None:
        # The registry's own order: latest occurred_at wins, then the larger event id.
        object.__setattr__(self, "events", tuple(sorted(
            self.events, key=lambda event: (event.occurred_at_micros, event.event_id))))

    @classmethod
    def from_rows(cls, rows: Iterable[Sequence[Any]]) -> KillSwitchHistoryV1:
        """From ``(event_id, scope, active, occurred_at)`` rows; one bad row makes the state unreadable."""
        events = []
        try:
            for event_id, scope, active, occurred_at in rows:
                validate_kill_switch_scope(str(scope))
                if not isinstance(active, bool):
                    return cls(False)
                events.append(PaperKillSwitchEventV1(_micros(occurred_at), str(event_id), str(scope), active))
        except (AttributeError, TypeError, ValueError):
            return cls(False)
        return cls(True, tuple(events))

    def evidence(self, through_micros: int) -> dict[str, Any]:
        known = [event.payload() for event in self.events if event.occurred_at_micros <= through_micros]
        return {"source": "kill_switch_events", "readable": self.readable, "events": len(known),
                "events_hash": identity_hash_v1({"events": known})}

    def refusal(self, *, since_micros: int, at_micros: int, account_id: str, symbol: str, study_id: str,
                trial_id: str, family: str | None) -> dict[str, Any] | None:
        """Why an order may not add risk at ``at_micros``, or ``None``.

        A switch active at any instant of ``[since, at]`` refuses, so an order decided
        before a switch and filled after its release is still refused. Pass the same
        instant twice for a decision.
        """
        if not self.readable:
            return {"reason": KILL_SWITCH_STATE_UNREADABLE, "scopes": [], "event_ids": []}
        latest: dict[str, PaperKillSwitchEventV1] = {}
        hit: dict[str, PaperKillSwitchEventV1] = {}
        for event in self.events:
            if event.occurred_at_micros > at_micros:
                break
            if event.occurred_at_micros <= since_micros:
                latest[event.scope] = event
            elif event.active:
                hit[event.scope] = event
        for scope, event in latest.items():
            if event.active:
                hit.setdefault(scope, event)
        foreign = {scope for scope in hit if scope.startswith("INSTRUMENT:")
                   and not _EXCHANGE_SYMBOL.fullmatch(scope.partition(":")[2])}
        scopes = sorted(foreign | set(blocking_kill_switch_scopes(
            hit, instrument_id=symbol, account_id=account_id,
            strategies=None if family is None else (study_id, trial_id, family))))
        if not scopes:
            return None
        return {"reason": KILL_SWITCH_ACTIVE, "scopes": list(scopes),
                "event_ids": [hit[scope].event_id for scope in scopes]}


@dataclass(frozen=True, slots=True)
class ProvenBarMarkV1:
    """One completed minute's close and the instant it was known."""

    symbol: str
    bar_open_micros: int
    close_price: Decimal
    known_at_micros: int
    evidence_hash: str

    def __post_init__(self) -> None:
        if (not isinstance(self.close_price, Decimal) or not self.close_price.is_finite() or self.close_price <= 0
                or self.bar_open_micros % MINUTE_MICROS
                or self.known_at_micros < self.bar_open_micros + MINUTE_MICROS):
            raise ValueError("proven_bar_mark_invalid_or_known_before_its_close")

    @classmethod
    def from_live_bar(cls, bar: LiveBarV1) -> ProvenBarMarkV1 | None:
        """``None`` where the close itself is ambiguous."""
        if bar.bar.close_is_sequence_ambiguous:
            return None
        return cls(bar.symbol, bar.bar.bar_open_micros, bar.bar.close_price,
                   bar.bar.complete_market_knowledge_micros, bar.bar.closing_record_hash)


def unique_marks_v1(marks: Iterable[ProvenBarMarkV1]) -> tuple[ProvenBarMarkV1, ...]:
    """One mark per symbol and minute; sessions that recorded different closes prove none."""
    chosen: dict[tuple[str, int], ProvenBarMarkV1] = {}
    conflicting: set[tuple[str, int]] = set()
    for mark in marks:
        key = (mark.symbol, mark.bar_open_micros)
        other = chosen.get(key)
        if other is not None and other.close_price != mark.close_price:
            conflicting.add(key)
        if other is None or (mark.known_at_micros, mark.evidence_hash) < (other.known_at_micros, other.evidence_hash):
            chosen[key] = mark
    return tuple(sorted((mark for key, mark in chosen.items() if key not in conflicting),
                        key=lambda mark: (mark.known_at_micros, mark.symbol, mark.bar_open_micros)))


def marks_from_live_bars_v1(bars: Iterable[LiveBarV1]) -> tuple[ProvenBarMarkV1, ...]:
    return unique_marks_v1(mark for bar in bars if (mark := ProvenBarMarkV1.from_live_bar(bar)) is not None)


@dataclass(frozen=True, slots=True)
class PaperRiskEvidenceV1:
    marks: tuple[ProvenBarMarkV1, ...]
    kill_switches: KillSwitchHistoryV1


def read_kill_switch_history_v1(cursor: Any, *, as_of: datetime) -> KillSwitchHistoryV1:
    """The recorded events known at ``as_of``. A failed read is an unreadable state, not an empty log."""
    try:
        cursor.execute(f"SAVEPOINT {_SAVEPOINT}", ())  # a failed read must not abort the caller's transaction
        cursor.execute("SELECT event_id, scope, active, occurred_at FROM kill_switch_events "
                       "WHERE occurred_at <= %s ORDER BY occurred_at, event_id", (as_of,))
        rows = cursor.fetchall()
        cursor.execute(f"RELEASE SAVEPOINT {_SAVEPOINT}", ())
    except Exception:  # noqa: BLE001 - whatever failed, the switch state is unknown
        cursor.execute(f"ROLLBACK TO SAVEPOINT {_SAVEPOINT}", ())
        return KillSwitchHistoryV1(False)
    return KillSwitchHistoryV1.from_rows(rows)


def read_paper_risk_evidence_v1(cursor: Any, fills: Iterable[Mapping[str, Any]], *,
                                recorded_by: datetime) -> PaperRiskEvidenceV1:
    """Everything recorded by ``recorded_by``; each item is still used only from its own knowledge time.

    Raises :class:`~trade_platform.runner_liveness_v1.RunnerLivenessError` when stored bars do not re-derive.
    """
    from .live_bar_evidence_v1 import PostgresLiveBarStoreV1
    from .paper_evidence_production_v1 import _CursorDatabase

    store = PostgresLiveBarStoreV1(_CursorDatabase(cursor))
    held = sorted({(str(fill["study_id"]), str(fill["trial_id"]), str(fill["symbol"]))
                   for fill in fills if str(fill["status"]) == "FILLED"})
    bars: list[LiveBarV1] = []
    for study_id, trial_id, symbol in held:
        # None: a legacy session without bar payloads. Its minutes stay missing, which refuses new risk.
        bars.extend(store.for_candidate(study_id=study_id, trial_id=trial_id, symbol=symbol, as_of=recorded_by) or ())
    return PaperRiskEvidenceV1(marks_from_live_bars_v1(bars), read_kill_switch_history_v1(cursor, as_of=recorded_by))


__all__ = [
    "KILL_SWITCH_ACTIVE",
    "KILL_SWITCH_STATE_UNREADABLE",
    "MARK_MISSING",
    "MARK_STALE",
    "KillSwitchHistoryV1",
    "PaperKillSwitchEventV1",
    "PaperRiskEvidenceV1",
    "ProvenBarMarkV1",
    "marks_from_live_bars_v1",
    "read_kill_switch_history_v1",
    "read_paper_risk_evidence_v1",
    "unique_marks_v1",
]
