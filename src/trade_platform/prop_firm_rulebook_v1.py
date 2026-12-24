"""Phase 3A-1 -- a versioned prop firm rulebook and a deterministic rule evaluator (offline).

``RESEARCH_ONLY`` / evaluation only. Pure and import-light: no network, no database,
no file access beyond the pinned ``tzdata`` package, no migration and no economic
assumption. A rulebook states one prop firm program's published rules; the evaluator
says whether a declared account timeline breached them. It is never trading authority,
never an order, a size or a recommendation, and it never says an evaluation was
"passed": a firm's own decision is not reproduced here.

Requirement: MASTER_ROADMAP consolidated delivery plan, row 3A ("Encode one prop firm
rulebook separately with version, time zone, daily reset, equity basis, trailing
drawdown and event restrictions"), and issue #349 slice 3A-1.

No defaults, no invented limits
-------------------------------
Every rule field must be stated. ``None`` means the value is missing and yields
``MISSING_OWNER_PROP_<FIELD>``; the rulebook is then ``UNCONFIGURED`` and evaluates
nothing. :data:`NOT_IN_RULEBOOK` is the explicit statement that the firm's document has
no such rule; it is never interchangeable with a missing value. Real values may only
come from the firm's own published document, selected by the owner (issue #349,
D-3A-2): a :attr:`RulebookSourceKindV1.FIRM_PUBLISHED_DOCUMENT` source must name the
document URL, version, retrieval date and the owner's selection. The only other source
is :attr:`RulebookSourceKindV1.FICTIONAL_FIXTURE`, whose firm name must start with
``FICTIONAL`` and whose evaluations carry ``fictional: true``. No real firm's limits are
encoded in this module and none is ever filled in by the server. The owner chose FTMO on
2026-12-24; the page can write that firm's published numbers into its form, where the
reader sees and can change every one (``web/app/lib/ftmo-programs.ts``).

:mod:`trade_platform.account_policy_v1` keeps its ``prop_*`` OR-11 fields unchanged; a
later slice binds an account policy to a rulebook version. Nothing here reinterprets
them.

Time
----
The firm's trading day runs from one daily reset to the next, at
``daily_reset_local_time`` in the IANA ``time_zone``. Zones are loaded from the pinned
``tzdata`` package only (never the host's zone files), and the ``tzdata`` version is part
of each evaluation's identity, so the same inputs give the same reset instants on every
machine. A reset wall time that does not exist (spring-forward gap) or is ambiguous
(fall-back fold) on a day the timeline touches makes the evaluation ``UNRESOLVED``; no
side of the transition is guessed.

The timeline (producer contract)
--------------------------------
The evaluator reads declared :class:`AccountSnapshotV1` rows: balance (realized), equity
(marked), gross exposure and open position count, each in the rulebook currency and on
its money quantum (values are never rounded here; an off-quantum value is refused). The
producer -- a later portfolio ledger, slice 3A-2 -- must emit a snapshot at every fill,
fee and funding event, so balance and the open position count are step functions
between snapshots. Equity is observed only at snapshots, so:

* a breach is evidence: it is reported at the first snapshot that shows it, with the
  previous snapshot's instant as the lower bound (a gap through a limit is reported as a
  breach somewhere in ``(bound, observed]``, never at an invented instant);
* "no breach" is only ``NO_BREACH_OBSERVED`` at the declared snapshots, and only for a
  timeline the producer declares complete; otherwise it is ``UNRESOLVED``;
* an equity reference at a reset instant (equity-based daily references, end-of-day
  trailing on equity) needs a snapshot exactly at that instant, or the rule is
  ``UNRESOLVED`` for that day;
* two snapshots at the same instant make the evaluation ``UNRESOLVED`` (equal-timestamp
  ordering, for example a funding settlement and a fill, is an open owner decision, issue
  #349 D-3A-5); they are never silently reordered or dropped. A breach that a declared
  snapshot shows is still reported, since fail-closed means a shown breach is never
  hidden;
* a snapshot on a local date whose reset wall time is nonexistent or ambiguous has no
  trading day, so the day rules and the trading-day count are ``UNRESOLVED``.

Rules
-----
* daily loss: ``reference - amount`` is the day's floor; the reference is the
  start-of-day balance or the larger of start-of-day balance and equity; the measured
  value is balance or equity;
* maximum drawdown: static (``initial_balance - amount``), trailing intraday (peak of the
  basis at every snapshot) or trailing end-of-day (peak of the basis at each reset), each
  optionally locked so the floor never rises above the initial balance;
* ``limit_comparison`` states whether touching a floor exactly is a breach;
* profit target and minimum trading days are *progress*, reported separately, never a
  pass;
* the largest share of the profit that one day may have (``best_day_share_percent``) came
  later. A rulebook that does not state it keeps the identity it always had, and nobody may
  read that as "no such rule". This evaluator reports it as ``UNRESOLVED``; the simulation
  applies it;
* allowed instruments (a fill in another instrument is a breach), maximum leverage
  (gross exposure over equity at a snapshot), and restriction windows (news events,
  weekends) whose instants are declared input evidence with a source reference. A
  restricted window kind needs ``restriction_windows_complete`` or the rule is
  ``UNRESOLVED``.
"""

from __future__ import annotations

import importlib.metadata
import importlib.resources
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "prop-firm-rulebook-v1"
EVALUATION_SCHEMA_VERSION_V1: Final = "prop-firm-rule-evaluation-v1"
CLAIM_V1: Final = "RULE_EVALUATION_OF_DECLARED_SNAPSHOTS_NOT_A_FIRM_DECISION_OR_TRADING_AUTHORITY"
NOT_IN_RULEBOOK: Final = "NOT_IN_RULEBOOK"
FICTIONAL_PREFIX: Final = "FICTIONAL"

_NAMESPACE: Final = uuid5(NAMESPACE_URL, "trade_platform.prop_firm_rulebook_v1")
_CURRENCY: Final = re.compile(r"^[A-Z]{3,5}$")
_ZONE_KEY: Final = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+)*$")


class PropFirmRulebookError(ValueError):
    """Raised for a malformed rulebook, snapshot or input; the message is a stable code."""


class RulebookSourceKindV1(StrEnum):
    FIRM_PUBLISHED_DOCUMENT = "FIRM_PUBLISHED_DOCUMENT"
    FICTIONAL_FIXTURE = "FICTIONAL_FIXTURE"


class RulebookStatusV1(StrEnum):
    CONFIGURED = "CONFIGURED"
    UNCONFIGURED = "UNCONFIGURED"


class LimitComparisonV1(StrEnum):
    BREACH_AT_OR_BELOW_FLOOR = "BREACH_AT_OR_BELOW_FLOOR"
    BREACH_BELOW_FLOOR = "BREACH_BELOW_FLOOR"


class MoneyBasisV1(StrEnum):
    BALANCE = "BALANCE"
    EQUITY = "EQUITY"


class DailyReferenceV1(StrEnum):
    START_OF_DAY_BALANCE = "START_OF_DAY_BALANCE"
    START_OF_DAY_MAX_BALANCE_EQUITY = "START_OF_DAY_MAX_BALANCE_EQUITY"


class DrawdownKindV1(StrEnum):
    STATIC = "STATIC"
    TRAILING_INTRADAY = "TRAILING_INTRADAY"
    TRAILING_END_OF_DAY = "TRAILING_END_OF_DAY"


class DrawdownLockV1(StrEnum):
    NO_LOCK = "NO_LOCK"
    LOCK_AT_INITIAL_BALANCE = "LOCK_AT_INITIAL_BALANCE"


class RestrictionEffectV1(StrEnum):
    NO_FILLS_IN_WINDOW = "NO_FILLS_IN_WINDOW"
    NO_OPEN_POSITIONS_IN_WINDOW = "NO_OPEN_POSITIONS_IN_WINDOW"


class WindowKindV1(StrEnum):
    NEWS_EVENT = "NEWS_EVENT"
    WEEKEND = "WEEKEND"


class SnapshotKindV1(StrEnum):
    START = "START"
    FILL = "FILL"
    FEE = "FEE"
    FUNDING = "FUNDING"
    MARK = "MARK"


class RuleOutcomeV1(StrEnum):
    NO_BREACH_OBSERVED = "NO_BREACH_OBSERVED"
    BREACH = "BREACH"
    UNRESOLVED = "UNRESOLVED"
    NOT_IN_RULEBOOK = "NOT_IN_RULEBOOK"


class EvaluationStatusV1(StrEnum):
    NO_BREACH_OBSERVED = "NO_BREACH_OBSERVED"
    BREACH = "BREACH"
    UNRESOLVED = "UNRESOLVED"


class ProgressStateV1(StrEnum):
    REACHED = "REACHED"
    NOT_REACHED = "NOT_REACHED"
    UNRESOLVED = "UNRESOLVED"
    NOT_IN_RULEBOOK = "NOT_IN_RULEBOOK"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def canonical_decimal_v1(value: Decimal) -> str:
    """One string per value: ``1.50`` and ``1.5`` hash identically; zero is ``0``."""
    if not isinstance(value, Decimal) or not value.is_finite():
        raise PropFirmRulebookError("value_must_be_a_finite_decimal")
    return "0" if value.is_zero() else format(value.normalize(), "f")


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _aware(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise PropFirmRulebookError(f"{name}_must_be_timezone_aware")
    return value.astimezone(UTC)


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise PropFirmRulebookError(f"{name}_must_be_nonempty_trimmed_text")
    return value


def _positive(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise PropFirmRulebookError(f"{name}_must_be_a_positive_decimal")
    return value


def tzdata_version_v1() -> str:
    """The pinned ``tzdata`` package version that every reset instant is computed with."""
    try:
        return importlib.metadata.version("tzdata")
    except importlib.metadata.PackageNotFoundError as error:
        raise PropFirmRulebookError("tzdata_package_unavailable") from error


def load_zone_v1(key: str) -> ZoneInfo:
    """Load ``key`` from the pinned ``tzdata`` package, never from the host's zone files."""
    if not isinstance(key, str) or not _ZONE_KEY.match(key) or ".." in key:
        raise PropFirmRulebookError("time_zone_must_be_an_iana_key")
    try:
        resource = importlib.resources.files("tzdata.zoneinfo").joinpath(*key.split("/"))
        if not resource.is_file():
            raise PropFirmRulebookError("time_zone_unknown_in_tzdata")
        with resource.open("rb") as handle:
            return ZoneInfo.from_file(handle, key=key)
    except ModuleNotFoundError as error:
        raise PropFirmRulebookError("tzdata_package_unavailable") from error


def local_wall_time_to_utc_v1(day: date, wall: time, zone: ZoneInfo) -> datetime | None:
    """The UTC instant of a local wall time, or ``None`` if it is nonexistent or ambiguous."""
    naive = datetime.combine(day, wall)
    early, late = naive.replace(tzinfo=zone, fold=0), naive.replace(tzinfo=zone, fold=1)
    if early.utcoffset() != late.utcoffset():
        return None  # ambiguous (fold) or nonexistent (gap): both differ between folds
    instant = early.astimezone(UTC)
    if instant.astimezone(zone).replace(tzinfo=None) != naive:
        return None
    return instant


# ---------------------------------------------------------------------------
# Rulebook
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RulebookSourceV1:
    """Where the rule values come from. Real values need the owner's selection (D-3A-2)."""

    kind: RulebookSourceKindV1
    document_url: str | None = None
    document_version: str | None = None
    retrieved_on: date | None = None
    selected_by: str | None = None
    selected_on: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, RulebookSourceKindV1):
            raise PropFirmRulebookError("source_kind_unknown")
        published = (self.document_url, self.document_version, self.retrieved_on, self.selected_by, self.selected_on)
        if self.kind is RulebookSourceKindV1.FICTIONAL_FIXTURE:
            if any(item is not None for item in published):
                raise PropFirmRulebookError("fictional_source_must_not_cite_a_document")
            return
        if not isinstance(self.document_url, str) or not self.document_url.startswith("https://"):
            raise PropFirmRulebookError("published_source_needs_an_https_document_url")
        _text(self.document_version, "published_source_document_version")
        _text(self.selected_by, "published_source_selected_by")
        if not isinstance(self.retrieved_on, date) or not isinstance(self.selected_on, date):
            raise PropFirmRulebookError("published_source_needs_retrieved_on_and_selected_on_dates")

    def payload(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "document_url": self.document_url,
            "document_version": self.document_version,
            "retrieved_on": None if self.retrieved_on is None else self.retrieved_on.isoformat(),
            "selected_by": self.selected_by,
            "selected_on": None if self.selected_on is None else self.selected_on.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class DailyLossRuleV1:
    amount: Decimal
    reference: DailyReferenceV1
    measured_on: MoneyBasisV1

    def __post_init__(self) -> None:
        _positive(self.amount, "daily_loss_amount")
        if not isinstance(self.reference, DailyReferenceV1) or not isinstance(self.measured_on, MoneyBasisV1):
            raise PropFirmRulebookError("daily_loss_rule_enum_unknown")

    def payload(self) -> dict[str, Any]:
        return {"amount": canonical_decimal_v1(self.amount), "reference": self.reference.value,
                "measured_on": self.measured_on.value}


@dataclass(frozen=True, slots=True)
class DrawdownRuleV1:
    kind: DrawdownKindV1
    amount: Decimal
    peak_basis: MoneyBasisV1
    measured_on: MoneyBasisV1
    lock: DrawdownLockV1

    def __post_init__(self) -> None:
        _positive(self.amount, "drawdown_amount")
        if not (isinstance(self.kind, DrawdownKindV1) and isinstance(self.peak_basis, MoneyBasisV1)
                and isinstance(self.measured_on, MoneyBasisV1) and isinstance(self.lock, DrawdownLockV1)):
            raise PropFirmRulebookError("drawdown_rule_enum_unknown")
        if self.kind is DrawdownKindV1.STATIC and self.lock is not DrawdownLockV1.NO_LOCK:
            raise PropFirmRulebookError("static_drawdown_cannot_lock")

    def payload(self) -> dict[str, Any]:
        return {"kind": self.kind.value, "amount": canonical_decimal_v1(self.amount),
                "peak_basis": self.peak_basis.value, "measured_on": self.measured_on.value, "lock": self.lock.value}


@dataclass(frozen=True, slots=True)
class ProfitTargetRuleV1:
    amount: Decimal
    measured_on: MoneyBasisV1

    def __post_init__(self) -> None:
        _positive(self.amount, "profit_target_amount")
        if not isinstance(self.measured_on, MoneyBasisV1):
            raise PropFirmRulebookError("profit_target_enum_unknown")

    def payload(self) -> dict[str, Any]:
        return {"amount": canonical_decimal_v1(self.amount), "measured_on": self.measured_on.value}


#: Field name -> accepted type(s) for a stated value. ``NOT_IN_RULEBOOK`` is only allowed
#: where listed in :data:`OPTIONAL_RULES_V1`.
_RULE_TYPES: Final[Mapping[str, tuple[type, ...]]] = {
    "currency": (str,),
    "initial_balance": (Decimal,),
    "money_quantum": (Decimal,),
    "time_zone": (str,),
    "daily_reset_local_time": (time,),
    "limit_comparison": (LimitComparisonV1,),
    "daily_loss": (DailyLossRuleV1,),
    "maximum_drawdown": (DrawdownRuleV1,),
    "profit_target": (ProfitTargetRuleV1,),
    "minimum_trading_days": (int,),
    "allowed_instruments": (tuple,),
    "maximum_leverage": (Decimal,),
    "news_event_restriction": (RestrictionEffectV1,),
    "weekend_restriction": (RestrictionEffectV1,),
}
OPTIONAL_RULES_V1: Final = frozenset({
    "daily_loss", "maximum_drawdown", "profit_target", "minimum_trading_days", "allowed_instruments",
    "maximum_leverage", "news_event_restriction", "weekend_restriction",
})
RULE_FIELDS_V1: Final[tuple[str, ...]] = tuple(_RULE_TYPES)
#: Added after rulebooks were saved: percent of the total profit. In the identity only if it is stated.
BEST_DAY_V1: Final = "best_day_share_percent"


def _missing_code(name: str) -> str:
    return f"MISSING_OWNER_PROP_{name.upper()}"


@dataclass(frozen=True, slots=True)
class PropFirmRulebookV1:
    """One firm program's rules, content-addressed. ``None`` = missing, never a default."""

    firm: str
    program: str
    rulebook_version: str
    source: RulebookSourceV1
    rules: Mapping[str, Any]
    rulebook_id: UUID = field(init=False)
    content_hash: str = field(init=False)
    status: RulebookStatusV1 = field(init=False)
    missing: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        _text(self.firm, "firm")
        _text(self.program, "program")
        _text(self.rulebook_version, "rulebook_version")
        if not isinstance(self.source, RulebookSourceV1):
            raise PropFirmRulebookError("source_type")
        fictional = self.source.kind is RulebookSourceKindV1.FICTIONAL_FIXTURE
        if fictional != self.firm.startswith(FICTIONAL_PREFIX):
            raise PropFirmRulebookError("fictional_source_and_firm_name_prefix_must_agree")
        unknown = set(self.rules) - set(RULE_FIELDS_V1) - {BEST_DAY_V1}
        if unknown:
            raise PropFirmRulebookError("unknown_rule_field:" + ",".join(sorted(unknown)))
        missing: list[str] = []
        for name in RULE_FIELDS_V1:
            value = self.rules.get(name)
            if value is None:
                missing.append(_missing_code(name))
            elif value == NOT_IN_RULEBOOK:
                if name not in OPTIONAL_RULES_V1:
                    raise PropFirmRulebookError(f"{name}_cannot_be_not_in_rulebook")
            elif not isinstance(value, _RULE_TYPES[name]) or isinstance(value, bool):
                raise PropFirmRulebookError(f"{name}_type")
        best_day = self.rules.get(BEST_DAY_V1)
        if best_day is not None and best_day != NOT_IN_RULEBOOK:
            if not isinstance(best_day, Decimal):
                raise PropFirmRulebookError(f"{BEST_DAY_V1}_type")
            _positive(best_day, BEST_DAY_V1)
            if best_day > 100:
                raise PropFirmRulebookError(f"{BEST_DAY_V1}_above_100")
        self._check_values()
        object.__setattr__(self, "rules", dict(self.rules))
        object.__setattr__(self, "missing", tuple(missing))
        object.__setattr__(self, "status", RulebookStatusV1.UNCONFIGURED if missing else RulebookStatusV1.CONFIGURED)
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "rulebook_id", uuid5(_NAMESPACE, digest))

    def _check_values(self) -> None:
        rules = self.rules
        if isinstance(rules.get("currency"), str) and not _CURRENCY.match(rules["currency"]):
            raise PropFirmRulebookError("currency_must_be_an_upper_case_code")
        for name in ("initial_balance", "money_quantum", "maximum_leverage"):
            if isinstance(rules.get(name), Decimal):
                _positive(rules[name], name)
        quantum = rules.get("money_quantum")
        if isinstance(quantum, Decimal) and quantum != Decimal(1).scaleb(quantum.adjusted()):
            raise PropFirmRulebookError("money_quantum_must_be_a_power_of_ten")
        if isinstance(rules.get("time_zone"), str):
            load_zone_v1(rules["time_zone"])
        wall = rules.get("daily_reset_local_time")
        if isinstance(wall, time) and (wall.tzinfo is not None or wall.microsecond or wall.second):
            raise PropFirmRulebookError("daily_reset_local_time_must_be_naive_whole_minutes")
        days = rules.get("minimum_trading_days")
        if isinstance(days, int) and not isinstance(days, bool) and days < 1:
            raise PropFirmRulebookError("minimum_trading_days_must_be_positive")
        instruments = rules.get("allowed_instruments")
        if isinstance(instruments, tuple):
            if not instruments or len(set(instruments)) != len(instruments):
                raise PropFirmRulebookError("allowed_instruments_must_be_nonempty_and_distinct")
            for item in instruments:
                _text(item, "allowed_instrument")
        if isinstance(quantum, Decimal):
            for name in ("initial_balance",):
                if isinstance(rules.get(name), Decimal):
                    _on_quantum(rules[name], quantum, name)
            for name in ("daily_loss", "maximum_drawdown", "profit_target"):
                rule = rules.get(name)
                if isinstance(rule, (DailyLossRuleV1, DrawdownRuleV1, ProfitTargetRuleV1)):
                    _on_quantum(rule.amount, quantum, f"{name}_amount")

    def _rule_payload(self, name: str) -> object:
        value = self.rules.get(name)
        if value is None or value == NOT_IN_RULEBOOK:
            return value
        if isinstance(value, (DailyLossRuleV1, DrawdownRuleV1, ProfitTargetRuleV1)):
            return value.payload()
        if isinstance(value, Decimal):
            return canonical_decimal_v1(value)
        if isinstance(value, time):
            return value.strftime("%H:%M")
        if isinstance(value, StrEnum):
            return value.value
        if isinstance(value, tuple):
            return sorted(value)
        return value

    def identity(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION_V1,
            "firm": self.firm,
            "program": self.program,
            "rulebook_version": self.rulebook_version,
            "source": self.source.payload(),
            "rules": {name: self._rule_payload(name) for name in RULE_FIELDS_V1}
            | ({} if self.rules.get(BEST_DAY_V1) is None else {BEST_DAY_V1: self._rule_payload(BEST_DAY_V1)}),
        }

    def payload(self) -> dict[str, Any]:
        return {**self.identity(), "rulebook_id": str(self.rulebook_id), "content_hash": self.content_hash,
                "status": self.status.value, "missing": list(self.missing),
                "fictional": self.source.kind is RulebookSourceKindV1.FICTIONAL_FIXTURE}


def _on_quantum(value: Decimal, quantum: Decimal, name: str) -> None:
    if value != value.quantize(quantum):
        raise PropFirmRulebookError(f"{name}_not_on_money_quantum")


# ---------------------------------------------------------------------------
# Evaluation input
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AccountSnapshotV1:
    """One declared account state. Balance and open positions change only at snapshots."""

    at: datetime
    kind: SnapshotKindV1
    balance: Decimal
    equity: Decimal
    gross_exposure: Decimal
    open_positions: int
    instrument: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", _aware(self.at, "snapshot_at"))
        if not isinstance(self.kind, SnapshotKindV1):
            raise PropFirmRulebookError("snapshot_kind_unknown")
        for name in ("balance", "equity", "gross_exposure"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite():
                raise PropFirmRulebookError(f"snapshot_{name}_must_be_a_finite_decimal")
        if self.gross_exposure < 0:
            raise PropFirmRulebookError("snapshot_gross_exposure_negative")
        if not isinstance(self.open_positions, int) or isinstance(self.open_positions, bool) or self.open_positions < 0:
            raise PropFirmRulebookError("snapshot_open_positions_must_be_a_nonnegative_int")
        if (self.kind is SnapshotKindV1.FILL) != (self.instrument is not None):
            raise PropFirmRulebookError("snapshot_instrument_only_and_always_on_a_fill")
        if self.instrument is not None:
            _text(self.instrument, "snapshot_instrument")

    def value(self, basis: MoneyBasisV1) -> Decimal:
        return self.balance if basis is MoneyBasisV1.BALANCE else self.equity

    def payload(self) -> dict[str, Any]:
        return {"at": _iso(self.at), "kind": self.kind.value, "balance": canonical_decimal_v1(self.balance),
                "equity": canonical_decimal_v1(self.equity),
                "gross_exposure": canonical_decimal_v1(self.gross_exposure),
                "open_positions": self.open_positions, "instrument": self.instrument}


@dataclass(frozen=True, slots=True)
class RestrictionWindowV1:
    """A declared restricted interval ``[start, end)`` with its calendar evidence reference."""

    kind: WindowKindV1
    start: datetime
    end: datetime
    source_ref: str

    def __post_init__(self) -> None:
        if not isinstance(self.kind, WindowKindV1):
            raise PropFirmRulebookError("window_kind_unknown")
        object.__setattr__(self, "start", _aware(self.start, "window_start"))
        object.__setattr__(self, "end", _aware(self.end, "window_end"))
        if self.end <= self.start:
            raise PropFirmRulebookError("window_end_must_follow_start")
        _text(self.source_ref, "window_source_ref")

    def payload(self) -> dict[str, Any]:
        return {"kind": self.kind.value, "start": _iso(self.start), "end": _iso(self.end),
                "source_ref": self.source_ref}


@dataclass(frozen=True, slots=True)
class AccountTimelineV1:
    """The producer's declared timeline. ``complete`` is its claim that every event is present."""

    account_ref: str
    currency: str
    snapshots: tuple[AccountSnapshotV1, ...]
    complete: bool
    windows: tuple[RestrictionWindowV1, ...] = ()
    restriction_windows_complete: frozenset[WindowKindV1] = frozenset()

    def __post_init__(self) -> None:
        _text(self.account_ref, "account_ref")
        if not isinstance(self.currency, str) or not _CURRENCY.match(self.currency):
            raise PropFirmRulebookError("timeline_currency_must_be_an_upper_case_code")
        if not isinstance(self.complete, bool):
            raise PropFirmRulebookError("timeline_complete_must_be_bool")
        object.__setattr__(self, "snapshots", tuple(self.snapshots))
        object.__setattr__(self, "windows", tuple(self.windows))
        object.__setattr__(self, "restriction_windows_complete", frozenset(self.restriction_windows_complete))
        if not self.snapshots or any(not isinstance(item, AccountSnapshotV1) for item in self.snapshots):
            raise PropFirmRulebookError("timeline_needs_snapshots")
        if self.snapshots[0].kind is not SnapshotKindV1.START:
            raise PropFirmRulebookError("timeline_must_begin_with_its_start_snapshot")
        if any(item.kind is SnapshotKindV1.START for item in self.snapshots[1:]):
            raise PropFirmRulebookError("timeline_has_one_start_snapshot")
        if any(later.at < earlier.at for earlier, later in pairwise(self.snapshots)):
            raise PropFirmRulebookError("timeline_snapshots_must_be_in_time_order")
        if any(not isinstance(item, RestrictionWindowV1) for item in self.windows):
            raise PropFirmRulebookError("timeline_window_type")
        if any(not isinstance(item, WindowKindV1) for item in self.restriction_windows_complete):
            raise PropFirmRulebookError("timeline_window_kind_unknown")

    def payload(self) -> dict[str, Any]:
        return {"account_ref": self.account_ref, "currency": self.currency, "complete": self.complete,
                "snapshots": [item.payload() for item in self.snapshots],
                "windows": [item.payload() for item in sorted(self.windows, key=lambda w: (w.start, w.end, w.kind))],
                "restriction_windows_complete": sorted(item.value for item in self.restriction_windows_complete)}


# ---------------------------------------------------------------------------
# Evaluation output
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RuleResultV1:
    rule: str
    outcome: RuleOutcomeV1
    reasons: tuple[str, ...] = ()
    breach_observed_at: datetime | None = None
    breach_after: datetime | None = None
    observed: Decimal | None = None
    limit: Decimal | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "rule": self.rule, "outcome": self.outcome.value, "reasons": list(self.reasons),
            "breach_observed_at": None if self.breach_observed_at is None else _iso(self.breach_observed_at),
            "breach_after": None if self.breach_after is None else _iso(self.breach_after),
            "observed": None if self.observed is None else canonical_decimal_v1(self.observed),
            "limit": None if self.limit is None else canonical_decimal_v1(self.limit),
        }


@dataclass(frozen=True, slots=True)
class ProgressResultV1:
    item: str
    state: ProgressStateV1
    reasons: tuple[str, ...] = ()
    observed: str | None = None
    reached_at: datetime | None = None

    def payload(self) -> dict[str, Any]:
        return {"item": self.item, "state": self.state.value, "reasons": list(self.reasons),
                "observed": self.observed,
                "reached_at": None if self.reached_at is None else _iso(self.reached_at)}


@dataclass(frozen=True, slots=True)
class RuleEvaluationV1:
    rulebook: PropFirmRulebookV1
    timeline: AccountTimelineV1
    as_of: datetime
    status: EvaluationStatusV1
    reasons: tuple[str, ...]
    rules: tuple[RuleResultV1, ...]
    progress: tuple[ProgressResultV1, ...]
    tzdata_version: str
    evaluation_id: UUID = field(init=False)
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "evaluation_id", uuid5(_NAMESPACE, "evaluation:" + digest))

    def identity(self) -> dict[str, Any]:
        return {
            "schema_version": EVALUATION_SCHEMA_VERSION_V1,
            "claim": CLAIM_V1,
            "rulebook_content_hash": self.rulebook.content_hash,
            "timeline": self.timeline.payload(),
            "as_of": _iso(self.as_of),
            "tzdata_version": self.tzdata_version,
            "status": self.status.value,
            "reasons": list(self.reasons),
            "rules": [item.payload() for item in self.rules],
            "progress": [item.payload() for item in self.progress],
            "fictional": self.rulebook.source.kind is RulebookSourceKindV1.FICTIONAL_FIXTURE,
        }

    def payload(self) -> dict[str, Any]:
        return {**self.identity(), "evaluation_id": str(self.evaluation_id), "content_hash": self.content_hash,
                "rulebook": self.rulebook.payload()}

    def rule(self, name: str) -> RuleResultV1:
        return next(item for item in self.rules if item.rule == name)

    def progress_item(self, name: str) -> ProgressResultV1:
        return next(item for item in self.progress if item.item == name)


# ---------------------------------------------------------------------------
# Evaluator
# ---------------------------------------------------------------------------

DAY_RULES_V1: Final[tuple[str, ...]] = ("daily_loss", "maximum_drawdown")
RESTRICTION_RULES_V1: Final[tuple[str, ...]] = (
    "allowed_instruments", "maximum_leverage", "news_event_restriction", "weekend_restriction")
PROGRESS_ITEMS_V1: Final[tuple[str, ...]] = ("profit_target", "minimum_trading_days")

EQUAL_TIMESTAMPS: Final = "EQUAL_TIMESTAMP_ORDERING_UNRESOLVED"
RESET_UNRESOLVED: Final = "DAILY_RESET_WALL_TIME_NONEXISTENT_OR_AMBIGUOUS"
TIMELINE_INCOMPLETE: Final = "TIMELINE_NOT_DECLARED_COMPLETE"
RESET_EQUITY_UNOBSERVED: Final = "EQUITY_AT_DAILY_RESET_NOT_OBSERVED"
WINDOWS_INCOMPLETE: Final = "RESTRICTION_WINDOWS_NOT_DECLARED_COMPLETE"
BEST_DAY_NOT_EVALUATED: Final = "BEST_DAY_SHARE_NOT_EVALUATED"
EQUITY_NON_POSITIVE: Final = "EQUITY_NOT_POSITIVE_WITH_OPEN_EXPOSURE"
ACCOUNT_BREACHED_BEFORE_TARGET: Final = "RULE_BREACHED_BEFORE_OR_AT_TARGET"


class _DayClock:
    """Trading-day boundaries in the firm zone; nonexistent/ambiguous resets are recorded."""

    def __init__(self, zone: ZoneInfo, wall: time) -> None:
        self._zone, self._wall = zone, wall
        self.unresolved_days: set[date] = set()

    def reset_on(self, day: date) -> datetime | None:
        instant = local_wall_time_to_utc_v1(day, self._wall, self._zone)
        if instant is None:
            self.unresolved_days.add(day)
        return instant

    def day_start(self, at: datetime) -> datetime | None:
        """The latest daily reset at or before ``at`` (``None`` if that reset is unresolved)."""
        local_day = at.astimezone(self._zone).date()
        for day in (local_day, local_day - timedelta(days=1)):
            reset = self.reset_on(day)
            if reset is None:
                return None
            if reset <= at:
                return reset
        raise PropFirmRulebookError("daily_reset_search_exhausted")  # pragma: no cover - unreachable


def _breached(value: Decimal, floor: Decimal, comparison: LimitComparisonV1) -> bool:
    return value <= floor if comparison is LimitComparisonV1.BREACH_AT_OR_BELOW_FLOOR else value < floor


class _Tracker:
    """First breach and unresolved reasons for one rule."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.breach: RuleResultV1 | None = None
        self.reasons: set[str] = set()

    def record(self, at: datetime, after: datetime | None, observed: Decimal | None, limit: Decimal | None,
               reason: str) -> None:
        if self.breach is None:
            self.breach = RuleResultV1(self.name, RuleOutcomeV1.BREACH, (reason,), at, after, observed, limit)

    def result(self, complete: bool) -> RuleResultV1:
        if self.breach is not None:
            return self.breach
        reasons = set(self.reasons)
        if not complete:
            reasons.add(TIMELINE_INCOMPLETE)
        if reasons:
            return RuleResultV1(self.name, RuleOutcomeV1.UNRESOLVED, tuple(sorted(reasons)))
        return RuleResultV1(self.name, RuleOutcomeV1.NO_BREACH_OBSERVED)


def evaluate_prop_rules_v1(
    rulebook: PropFirmRulebookV1, timeline: AccountTimelineV1, *, as_of: datetime
) -> RuleEvaluationV1:
    """Evaluate ``timeline`` against ``rulebook`` with only snapshots known at ``as_of``."""
    if not isinstance(rulebook, PropFirmRulebookV1) or not isinstance(timeline, AccountTimelineV1):
        raise PropFirmRulebookError("rulebook_or_timeline_type")
    as_of = _aware(as_of, "as_of")
    if timeline.snapshots[-1].at > as_of:
        raise PropFirmRulebookError("snapshot_after_as_of_look_ahead")
    if any(window.start > as_of for window in timeline.windows):
        raise PropFirmRulebookError("restriction_window_after_as_of_look_ahead")
    version = tzdata_version_v1()

    if rulebook.status is RulebookStatusV1.UNCONFIGURED:
        missing = tuple(rulebook.missing)
        return RuleEvaluationV1(
            rulebook, timeline, as_of, EvaluationStatusV1.UNRESOLVED, missing,
            tuple(RuleResultV1(name, RuleOutcomeV1.UNRESOLVED, missing) for name in DAY_RULES_V1 + RESTRICTION_RULES_V1),
            tuple(ProgressResultV1(name, ProgressStateV1.UNRESOLVED, missing) for name in PROGRESS_ITEMS_V1),
            version)

    rules = rulebook.rules
    if timeline.currency != rules["currency"]:
        raise PropFirmRulebookError("timeline_currency_differs_from_rulebook")
    quantum: Decimal = rules["money_quantum"]
    for snapshot in timeline.snapshots:
        for name in ("balance", "equity", "gross_exposure"):
            _on_quantum(getattr(snapshot, name), quantum, f"snapshot_{name}")
    start = timeline.snapshots[0]
    if start.balance != rules["initial_balance"] or start.equity != rules["initial_balance"]:
        raise PropFirmRulebookError("start_snapshot_must_equal_the_initial_balance")
    if start.open_positions or start.gross_exposure:
        raise PropFirmRulebookError("start_snapshot_must_be_flat")

    evaluation_reasons: set[str] = set()
    snapshots = timeline.snapshots
    if any(later.at == earlier.at for earlier, later in pairwise(snapshots)):
        evaluation_reasons.add(EQUAL_TIMESTAMPS)
    if not timeline.complete:
        evaluation_reasons.add(TIMELINE_INCOMPLETE)

    clock = _DayClock(load_zone_v1(rules["time_zone"]), rules["daily_reset_local_time"])
    comparison: LimitComparisonV1 = rules["limit_comparison"]
    initial: Decimal = rules["initial_balance"]
    trackers = {name: _Tracker(name) for name in DAY_RULES_V1 + RESTRICTION_RULES_V1}

    _evaluate_day_rules(rules, snapshots, clock, comparison, initial, trackers)
    _evaluate_restrictions(rules, timeline, trackers)
    if clock.unresolved_days:
        evaluation_reasons.add(RESET_UNRESOLVED)

    results: list[RuleResultV1] = []
    for name in DAY_RULES_V1 + RESTRICTION_RULES_V1:
        if rules[name] == NOT_IN_RULEBOOK:
            results.append(RuleResultV1(name, RuleOutcomeV1.NOT_IN_RULEBOOK))
            continue
        tracker = trackers[name]
        if EQUAL_TIMESTAMPS in evaluation_reasons:
            tracker.reasons.add(EQUAL_TIMESTAMPS)
        if name in DAY_RULES_V1 and clock.unresolved_days:
            tracker.reasons.add(RESET_UNRESOLVED)
        results.append(tracker.result(timeline.complete))

    progress = _progress(rules, snapshots, clock, initial, results, evaluation_reasons)
    if any(item.outcome is RuleOutcomeV1.BREACH for item in results):
        status = EvaluationStatusV1.BREACH
    elif any(item.outcome is RuleOutcomeV1.UNRESOLVED for item in results) or evaluation_reasons:
        status = EvaluationStatusV1.UNRESOLVED
    else:
        status = EvaluationStatusV1.NO_BREACH_OBSERVED
    return RuleEvaluationV1(rulebook, timeline, as_of, status, tuple(sorted(evaluation_reasons)), tuple(results),
                            progress, version)


def _value_at_reset(snapshots: Sequence[AccountSnapshotV1], index: int, reset: datetime,
                    basis: MoneyBasisV1) -> Decimal | None:
    """Basis value at ``reset``; ``snapshots[index]`` is the first snapshot at or after it.

    Balance is a step function, so the latest snapshot at or before the reset gives it.
    Equity is only known from a snapshot exactly at the reset instant.
    """
    current = snapshots[index]
    if current.at == reset:
        return current.value(basis)
    if basis is MoneyBasisV1.EQUITY:
        return None
    return snapshots[index - 1].value(basis)


def _evaluate_day_rules(rules: Mapping[str, Any], snapshots: Sequence[AccountSnapshotV1], clock: _DayClock,
                        comparison: LimitComparisonV1, initial: Decimal, trackers: dict[str, _Tracker]) -> None:
    daily = rules["daily_loss"]
    drawdown = rules["maximum_drawdown"]
    day: datetime | None = None
    daily_reference: Decimal | None = None
    peak: Decimal | None = None
    if isinstance(drawdown, DrawdownRuleV1):
        peak = snapshots[0].value(drawdown.peak_basis)
    for index, snapshot in enumerate(snapshots):
        after = snapshots[index - 1].at if index else None
        start = clock.day_start(snapshot.at)
        if start is not None and start != day:
            day = start
            account_started_this_day = snapshots[0].at >= start
            if isinstance(daily, DailyLossRuleV1):
                if account_started_this_day:
                    daily_reference = snapshots[0].balance  # equity equals balance at START
                else:
                    balance = _value_at_reset(snapshots, index, start, MoneyBasisV1.BALANCE)
                    equity = _value_at_reset(snapshots, index, start, MoneyBasisV1.EQUITY)
                    if daily.reference is DailyReferenceV1.START_OF_DAY_BALANCE:
                        daily_reference = balance
                    elif equity is None or balance is None:
                        daily_reference = None
                        trackers["daily_loss"].reasons.add(RESET_EQUITY_UNOBSERVED)
                    else:
                        daily_reference = max(balance, equity)
            if (isinstance(drawdown, DrawdownRuleV1) and drawdown.kind is DrawdownKindV1.TRAILING_END_OF_DAY
                    and not account_started_this_day):
                closing = _value_at_reset(snapshots, index, start, drawdown.peak_basis)
                if closing is None:
                    trackers["maximum_drawdown"].reasons.add(RESET_EQUITY_UNOBSERVED)
                elif peak is not None:
                    peak = max(peak, closing)
        elif start is None:
            day = None
            daily_reference = None

        if isinstance(daily, DailyLossRuleV1) and daily_reference is not None and start is not None:
            floor = daily_reference - daily.amount
            measured = snapshot.value(daily.measured_on)
            if _breached(measured, floor, comparison):
                trackers["daily_loss"].record(snapshot.at, after, measured, floor, "DAILY_LOSS_FLOOR_BREACHED")

        if isinstance(drawdown, DrawdownRuleV1) and peak is not None:
            if drawdown.kind is DrawdownKindV1.TRAILING_INTRADAY:
                peak = max(peak, snapshot.value(drawdown.peak_basis))
            if drawdown.kind is DrawdownKindV1.STATIC:
                floor = initial - drawdown.amount
            else:
                floor = peak - drawdown.amount
                if drawdown.lock is DrawdownLockV1.LOCK_AT_INITIAL_BALANCE:
                    floor = min(floor, initial)
            measured = snapshot.value(drawdown.measured_on)
            if _breached(measured, floor, comparison):
                trackers["maximum_drawdown"].record(snapshot.at, after, measured, floor,
                                                    "MAXIMUM_DRAWDOWN_FLOOR_BREACHED")


def _positions_during(snapshots: Sequence[AccountSnapshotV1], start: datetime, end: datetime) -> list[
        AccountSnapshotV1]:
    """Snapshots whose state holds at some instant of ``[start, end)``: the one in force at
    ``start`` plus every snapshot inside the window."""
    in_force = [item for item in snapshots if item.at <= start]
    inside = [item for item in snapshots if start < item.at < end]
    return ([in_force[-1]] if in_force else []) + inside


def _evaluate_restrictions(rules: Mapping[str, Any], timeline: AccountTimelineV1,
                           trackers: dict[str, _Tracker]) -> None:
    snapshots = timeline.snapshots
    allowed = rules["allowed_instruments"]
    if isinstance(allowed, tuple):
        for index, snapshot in enumerate(snapshots):
            if snapshot.kind is SnapshotKindV1.FILL and snapshot.instrument not in allowed:
                trackers["allowed_instruments"].record(snapshot.at, snapshots[index - 1].at, None, None,
                                                       "FILL_IN_INSTRUMENT_NOT_ALLOWED")
    leverage = rules["maximum_leverage"]
    if isinstance(leverage, Decimal):
        for index, snapshot in enumerate(snapshots):
            if not snapshot.gross_exposure:
                continue
            after = snapshots[index - 1].at if index else None
            if snapshot.equity <= 0:
                trackers["maximum_leverage"].record(snapshot.at, after, None, leverage, EQUITY_NON_POSITIVE)
            elif snapshot.gross_exposure > leverage * snapshot.equity:
                trackers["maximum_leverage"].record(snapshot.at, after, snapshot.gross_exposure / snapshot.equity,
                                                    leverage, "GROSS_LEVERAGE_ABOVE_MAXIMUM")
    for name, kind in (("news_event_restriction", WindowKindV1.NEWS_EVENT),
                       ("weekend_restriction", WindowKindV1.WEEKEND)):
        effect = rules[name]
        if not isinstance(effect, RestrictionEffectV1):
            continue
        tracker = trackers[name]
        if kind not in timeline.restriction_windows_complete:
            tracker.reasons.add(WINDOWS_INCOMPLETE)
        windows = sorted((w for w in timeline.windows if w.kind is kind), key=lambda w: (w.start, w.end))
        for window in windows:
            if effect is RestrictionEffectV1.NO_FILLS_IN_WINDOW:
                for index, snapshot in enumerate(snapshots):
                    if snapshot.kind is SnapshotKindV1.FILL and window.start <= snapshot.at < window.end:
                        tracker.record(snapshot.at, snapshots[index - 1].at, None, None, "FILL_IN_RESTRICTED_WINDOW")
            else:
                for snapshot in _positions_during(snapshots, window.start, window.end):
                    if snapshot.open_positions:
                        at = max(snapshot.at, window.start)
                        tracker.record(at, None, Decimal(snapshot.open_positions), None,
                                       "OPEN_POSITION_IN_RESTRICTED_WINDOW")
                        break


def _progress(rules: Mapping[str, Any], snapshots: Sequence[AccountSnapshotV1], clock: _DayClock,
              initial: Decimal, results: Sequence[RuleResultV1],
              evaluation_reasons: set[str]) -> tuple[ProgressResultV1, ...]:
    blocking = sorted(evaluation_reasons)
    first_breach = min((item.breach_observed_at for item in results if item.breach_observed_at is not None),
                       default=None)
    items: list[ProgressResultV1] = []

    target = rules["profit_target"]
    if target == NOT_IN_RULEBOOK:
        items.append(ProgressResultV1("profit_target", ProgressStateV1.NOT_IN_RULEBOOK))
    else:
        reached = next((item for item in snapshots if item.value(target.measured_on) - initial >= target.amount),
                       None)
        if reached is not None:
            reasons: tuple[str, ...] = ()
            if first_breach is not None and first_breach <= reached.at:
                reasons = (ACCOUNT_BREACHED_BEFORE_TARGET,)
            items.append(ProgressResultV1("profit_target", ProgressStateV1.REACHED, reasons,
                                          canonical_decimal_v1(reached.value(target.measured_on) - initial),
                                          reached.at))
        elif blocking:
            items.append(ProgressResultV1("profit_target", ProgressStateV1.UNRESOLVED, tuple(blocking)))
        else:
            items.append(ProgressResultV1("profit_target", ProgressStateV1.NOT_REACHED, (),
                                          canonical_decimal_v1(snapshots[-1].value(target.measured_on) - initial)))

    required = rules["minimum_trading_days"]
    if required == NOT_IN_RULEBOOK:
        items.append(ProgressResultV1("minimum_trading_days", ProgressStateV1.NOT_IN_RULEBOOK))
    else:
        days: set[datetime] = set()
        unresolved_fill = False
        for snapshot in snapshots:
            if snapshot.kind is SnapshotKindV1.FILL:
                start = clock.day_start(snapshot.at)
                if start is None:
                    unresolved_fill = True
                else:
                    days.add(start)
        observed = str(len(days))
        if len(days) >= required:
            items.append(ProgressResultV1("minimum_trading_days", ProgressStateV1.REACHED, (), observed))
        elif unresolved_fill or blocking:
            day_reasons = set(blocking) | ({RESET_UNRESOLVED} if unresolved_fill else set())
            items.append(ProgressResultV1("minimum_trading_days", ProgressStateV1.UNRESOLVED,
                                          tuple(sorted(day_reasons)), observed))
        else:
            items.append(ProgressResultV1("minimum_trading_days", ProgressStateV1.NOT_REACHED, (), observed))

    if rules.get(BEST_DAY_V1) not in (None, NOT_IN_RULEBOOK):
        items.append(ProgressResultV1(BEST_DAY_V1, ProgressStateV1.UNRESOLVED, (BEST_DAY_NOT_EVALUATED,)))
    return tuple(items)


__all__ = [
    "BEST_DAY_V1",
    "CLAIM_V1",
    "EVALUATION_SCHEMA_VERSION_V1",
    "FICTIONAL_PREFIX",
    "NOT_IN_RULEBOOK",
    "OPTIONAL_RULES_V1",
    "RULE_FIELDS_V1",
    "SCHEMA_VERSION_V1",
    "AccountSnapshotV1",
    "AccountTimelineV1",
    "DailyLossRuleV1",
    "DailyReferenceV1",
    "DrawdownKindV1",
    "DrawdownLockV1",
    "DrawdownRuleV1",
    "EvaluationStatusV1",
    "LimitComparisonV1",
    "MoneyBasisV1",
    "ProfitTargetRuleV1",
    "ProgressResultV1",
    "ProgressStateV1",
    "PropFirmRulebookError",
    "PropFirmRulebookV1",
    "RestrictionEffectV1",
    "RestrictionWindowV1",
    "RuleEvaluationV1",
    "RuleOutcomeV1",
    "RuleResultV1",
    "RulebookSourceKindV1",
    "RulebookSourceV1",
    "RulebookStatusV1",
    "SnapshotKindV1",
    "WindowKindV1",
    "canonical_decimal_v1",
    "evaluate_prop_rules_v1",
    "load_zone_v1",
    "local_wall_time_to_utc_v1",
    "tzdata_version_v1",
]
