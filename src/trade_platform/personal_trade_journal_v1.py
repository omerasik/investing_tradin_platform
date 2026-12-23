"""The operator's trade journal: trades made elsewhere, why, and what they brought.

Every trade is typed by the operator (``USER_PROVIDED_UNVERIFIED``). Nothing here places an order, and no result is
mixed with backtests or paper trading. A trade is a chain of append-only revisions: closing it, correcting it and
removing it each add one, and the last one counts. A change names the revision it was made from, so two open windows
cannot overwrite each other.

One trade has one entry price and one exit price. Somebody who bought or sold in parts types the average price of the
parts. ``quantity`` is the number of units the price refers to: for a contract, contracts times its multiplier.

Results, in exact fractions, rounded once to 8 decimals:

* result = (exit - entry) * quantity, reversed for a short, minus the fees typed for the whole trade.
* R = result / (|entry - stop| * quantity). It exists only for a trade with a stop.
* Statistics cover closed trades and are never added up across currencies.
* The range of the win rate is the 95 % Wilson score interval. It assumes independent trades with one common chance of
  winning, which real trades meet only roughly; it shows how little a small number of trades can tell.
* The drawdown follows the running total of closed results, one step per exit day: the order within a day is unknown.
* A figure that cannot be calculated is absent, never zero.

A journal misleads when its past is rewritten. A trade whose stop, setup or reason differs from what was written first,
and one that was entered only after it had ended, are therefore marked and counted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import groupby
from typing import Any, Final, Literal, TypeVar
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PersistenceError, PostgresDatabase
from .personal_portfolio_ledger_v1 import USER_PROVIDED_UNVERIFIED
from .security import data_steward_operator, protected_operator

JOURNAL_VERSION: Final = "personal-trade-journal-v1"
#: Every statistic reads all trades; the bound keeps that one request small.
MAX_TRADES: Final = 5_000
MAX_PAGE: Final = 100
_Q8: Final = Decimal("0.00000001")
_LOCK: Final = "personal_trade_journal_revisions"
#: 97.5 % quantile of the standard normal distribution, for a two-sided 95 % interval.
_Z95: Final = Decimal("1.959963984540054")
_PLAN_FIELDS: Final = ("stop_price", "setup", "reason")

Direction = Literal["LONG", "SHORT"]
_T = TypeVar("_T")


class JournalError(ValueError):
    """A refused entry. Nothing was stored."""


class JournalConflict(JournalError):
    """The trade changed since it was read, or the idempotency key belongs to another entry."""


class JournalNotFound(JournalError):
    """No such trade."""


@dataclass(frozen=True, slots=True)
class TradeContent:
    """What the operator typed. Construction refuses an entry that contradicts itself."""

    instrument_name: str
    currency: str
    direction: Direction
    quantity: Decimal
    entry_date: date
    entry_price: Decimal
    stop_price: Decimal | None
    setup: str | None
    reason: str
    exit_date: date | None = None
    exit_price: Decimal | None = None
    fees: Decimal | None = None
    followed_plan: bool | None = None
    lesson: str | None = None

    def __post_init__(self) -> None:
        if not self.instrument_name.strip():
            raise JournalError("instrument_name_required")
        if not self.reason.strip():
            raise JournalError("reason_required")
        if self.quantity <= 0:
            raise JournalError("quantity_must_be_positive")
        if self.entry_price <= 0:
            raise JournalError("entry_price_must_be_positive")
        if self.stop_price is not None:
            if self.stop_price <= 0:
                raise JournalError("stop_price_must_be_positive")
            if self.direction == "LONG" and self.stop_price >= self.entry_price:
                raise JournalError("stop_of_a_long_trade_must_be_below_the_entry")
            if self.direction == "SHORT" and self.stop_price <= self.entry_price:
                raise JournalError("stop_of_a_short_trade_must_be_above_the_entry")
        closing = (self.exit_date, self.exit_price, self.fees)
        if any(value is None for value in closing):
            if any(value is not None for value in closing):
                raise JournalError("closing_needs_exit_date_exit_price_and_fees")
            if self.followed_plan is not None or self.lesson is not None:
                raise JournalError("review_needs_a_closed_trade")
        elif self.exit_date is not None and self.exit_date < self.entry_date:
            raise JournalError("exit_date_before_entry_date")
        if (self.exit_price is not None and self.exit_price < 0) or (self.fees is not None and self.fees < 0):
            raise JournalError("exit_price_and_fees_must_not_be_negative")

    @property
    def closed(self) -> bool:
        return self.exit_date is not None


@dataclass(frozen=True, slots=True)
class TradeRevision:
    trade_id: UUID
    revision: int
    status: str
    content: TradeContent
    void_reason: str | None
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class JournalTrade:
    """The current state of a trade, next to what was written first."""

    current: TradeRevision
    first: TradeRevision

    @property
    def changed_plan_fields(self) -> tuple[str, ...]:
        return tuple(
            name for name in _PLAN_FIELDS if getattr(self.current.content, name) != getattr(self.first.content, name))

    @property
    def entered_after_the_end(self) -> bool:
        return self.first.content.closed


def _round(value: Fraction) -> Decimal:
    return Decimal(round(value * 10**8)).scaleb(-8)  # half to even, exact


def _text(value: Decimal | Fraction | None) -> str | None:
    if value is None:
        return None
    number = _round(value) if isinstance(value, Fraction) else value.quantize(_Q8)
    return format(abs(number) if number.is_zero() else number, "f")


def net_result(content: TradeContent) -> Fraction | None:
    """Profit or loss after the typed fees; ``None`` while the trade is open."""
    if content.exit_price is None or content.fees is None:
        return None
    move = Fraction(content.exit_price) - Fraction(content.entry_price)
    return (move if content.direction == "LONG" else -move) * Fraction(content.quantity) - Fraction(content.fees)


def planned_risk(content: TradeContent) -> Fraction | None:
    """The loss at the stop before fees; ``None`` without a stop."""
    if content.stop_price is None:
        return None
    return abs(Fraction(content.entry_price) - Fraction(content.stop_price)) * Fraction(content.quantity)


def r_multiple(content: TradeContent) -> Fraction | None:
    result, risk = net_result(content), planned_risk(content)
    return None if result is None or risk is None else result / risk


def win_rate_range(wins: int, trades: int) -> tuple[Decimal, Decimal] | None:
    """95 % Wilson score interval of the share of winning trades."""
    if trades < 1 or not 0 <= wins <= trades:
        return None
    with localcontext() as context:
        context.prec = 40
        n, rate, z2 = Decimal(trades), Decimal(wins) / Decimal(trades), _Z95 * _Z95
        centre = rate + z2 / (2 * n)
        spread = _Z95 * (rate * (1 - rate) / n + z2 / (4 * n * n)).sqrt()
        scale = 1 + z2 / n
        low = Decimal(0) if wins == 0 else (centre - spread) / scale
        high = Decimal(1) if wins == trades else (centre + spread) / scale
        return low.quantize(_Q8), high.quantize(_Q8)


def _mean(values: Sequence[Fraction]) -> Fraction | None:
    return sum(values, Fraction(0)) / len(values) if values else None


def _drawdown(closed: Iterable[TradeContent]) -> Fraction:
    """Largest fall of the running total from its highest point so far, starting at zero."""
    total = peak = worst = Fraction(0)
    dated = sorted(((c.exit_date, net_result(c)) for c in closed), key=lambda pair: pair[0] or date.min)
    for _, day in groupby(dated, key=lambda pair: pair[0]):
        total += sum((result or Fraction(0) for _, result in day), Fraction(0))
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


class GroupView(BaseModel):
    """Figures of one set of closed trades in one currency."""

    #: ``null`` for trades without a setup, or without an answer about the plan.
    name: str | None
    trades: int
    winners: int
    losers: int
    net_result: str
    average_result: str
    win_rate: str
    #: Average R, and over how many trades: only those with a stop have one.
    average_r: str | None
    trades_with_stop: int


class StatisticsView(GroupView):
    currency: str
    win_rate_low: str
    win_rate_high: str
    average_win: str | None
    average_loss: str | None
    #: Money won divided by money lost; ``null`` when no trade lost.
    profit_factor: str | None
    largest_loss: str | None
    drawdown: str
    fees: str
    first_exit: date
    last_exit: date
    plan_changed: int
    entered_after_the_end: int
    by_setup: list[GroupView]
    by_plan: list[GroupView]


def _group(name: str | None, contents: Sequence[TradeContent]) -> dict[str, Any]:
    results = [result for c in contents if (result := net_result(c)) is not None]
    multiples = [multiple for c in contents if (multiple := r_multiple(c)) is not None]
    winners = sum(result > 0 for result in results)
    return {
        "name": name, "trades": len(results), "winners": winners, "losers": sum(result < 0 for result in results),
        "net_result": _text(sum(results, Fraction(0))), "average_result": _text(_mean(results)),
        "win_rate": _text(Fraction(winners, len(results))), "average_r": _text(_mean(multiples)), "trades_with_stop": len(multiples),
    }


def journal_statistics_v1(trades: Iterable[JournalTrade]) -> list[StatisticsView]:
    """One block of figures for each currency with a closed trade."""
    closed: dict[str, list[JournalTrade]] = {}
    for trade in trades:
        if trade.current.status == "CLOSED":
            closed.setdefault(trade.current.content.currency, []).append(trade)
    blocks = []
    for currency, group in sorted(closed.items()):
        contents = [trade.current.content for trade in group]
        results = [result for c in contents if (result := net_result(c)) is not None]
        wins, losses = [r for r in results if r > 0], [r for r in results if r < 0]
        low_high = win_rate_range(len(wins), len(results))
        assert low_high is not None  # nosec B101
        exits = [c.exit_date for c in contents if c.exit_date is not None]
        setups: dict[str | None, list[TradeContent]] = {}
        plans: dict[str | None, list[TradeContent]] = {}
        for content in contents:
            setups.setdefault(content.setup, []).append(content)
            plans.setdefault({True: "FOLLOWED", False: "NOT_FOLLOWED", None: None}[content.followed_plan], []).append(content)
        blocks.append(StatisticsView(
            **_group(None, contents), currency=currency, win_rate_low=str(low_high[0]), win_rate_high=str(low_high[1]),
            average_win=_text(_mean(wins)), average_loss=_text(_mean(losses)),
            profit_factor=_text(sum(wins, Fraction(0)) / -sum(losses, Fraction(0))) if losses else None,
            largest_loss=_text(min(losses)) if losses else None, drawdown=_text(_drawdown(contents)) or "0",
            fees=_text(sum((Fraction(c.fees or 0) for c in contents), Fraction(0))) or "0", first_exit=min(exits), last_exit=max(exits),
            plan_changed=sum(bool(trade.changed_plan_fields) for trade in group),
            entered_after_the_end=sum(trade.entered_after_the_end for trade in group),
            by_setup=[GroupView(**_group(name, items)) for name, items in sorted(setups.items(), key=lambda i: (i[0] is None, i[0] or ""))],
            by_plan=[GroupView(**_group(name, items)) for name, items in sorted(plans.items(), key=lambda i: (i[0] is None, i[0] or ""))],
        ))
    return blocks


_CONTENT_COLUMNS: Final = (
    "instrument_name", "currency", "direction", "quantity", "entry_date", "entry_price", "stop_price", "setup", "reason",
    "exit_date", "exit_price", "fees", "followed_plan", "lesson")
_READ_COLUMNS: Final = ", ".join(("trade_id", "revision", "status", *_CONTENT_COLUMNS, "void_reason", "recorded_at"))


def _revision(row: Sequence[Any]) -> TradeRevision:
    content = TradeContent(**dict(zip(_CONTENT_COLUMNS, row[3:17], strict=True)))
    return TradeRevision(row[0], int(row[1]), str(row[2]), content, row[17], row[18])


def _canonical(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value.quantize(_Q8), "f")
    return value.isoformat() if isinstance(value, date) else value


class PostgresPersonalTradeJournalV1:
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        self._dsn = database.dsn
        self._clock = clock or (lambda: datetime.now(UTC))

    @contextmanager
    def _session(self) -> Iterator[Any]:
        """One transaction on its own connection: the shared one cannot serve concurrent requests."""
        database = PostgresDatabase(self._dsn)
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                yield cursor
        finally:
            database.close()

    def _append(
        self, cursor: Any, *, trade_id: UUID | None, expected_revision: int | None, status: str, content: TradeContent | None,
        void_reason: str | None, idempotency_key: str, actor: str,
    ) -> TradeRevision:
        """Add one revision. ``content`` is ``None`` for a removal, which keeps what the last revision says."""
        key = idempotency_key.strip()
        if not key:
            raise JournalError("idempotency_key_required")
        # One lock for all writers: the bound on trades and the next revision number are both exact.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (_LOCK,))
        # What was asked, not what results from it: a repeated request must match although the trade has moved on.
        content_hash = hashlib.sha256(json.dumps({
            "kind": JOURNAL_VERSION, "trade_id": str(trade_id) if trade_id else None, "expected_revision": expected_revision,
            "status": status, "void_reason": void_reason,
            "content": {name: _canonical(getattr(content, name)) for name in _CONTENT_COLUMNS} if content else None,
        }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        cursor.execute(
            f"SELECT {_READ_COLUMNS}, content_hash FROM personal_trade_journal_revisions WHERE idempotency_key=%s", (key,))  # nosec B608
        if (replayed := cursor.fetchone()) is not None:
            if str(replayed[19]) != content_hash:
                raise JournalConflict("idempotency_key_reused_with_different_content")
            return _revision(replayed)
        revision = 1
        if trade_id is None:
            cursor.execute("SELECT count(DISTINCT trade_id) FROM personal_trade_journal_revisions")
            if int(cursor.fetchone()[0]) >= MAX_TRADES:
                raise JournalError("journal_is_full")
        else:
            history = self._history(cursor, trade_id)
            last = history[-1]
            if last.status == "VOIDED":
                raise JournalConflict("trade_was_removed")
            if last.revision != expected_revision:
                raise JournalConflict("trade_changed_since_it_was_read")
            content = content or last.content
            revision = last.revision + 1
        if content is None:
            raise JournalError("trade_content_required")
        now = self._clock()
        if max(content.entry_date, content.exit_date or content.entry_date) > now.astimezone(UTC).date():
            raise JournalError("trade_date_must_not_be_in_the_future")
        names = ("revision_id", "trade_id", "revision", "status", *_CONTENT_COLUMNS, "void_reason", "source",
                 "idempotency_key", "content_hash", "recorded_by", "recorded_at")
        identifier = trade_id or uuid4()
        cursor.execute(
            f"INSERT INTO personal_trade_journal_revisions ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))})",  # nosec B608
            (uuid4(), identifier, revision, status, *(getattr(content, name) for name in _CONTENT_COLUMNS), void_reason,
             USER_PROVIDED_UNVERIFIED, key, content_hash, actor, now))
        return TradeRevision(identifier, revision, status, content, void_reason, now)

    @staticmethod
    def _history(cursor: Any, trade_id: UUID) -> list[TradeRevision]:
        cursor.execute(
            f"SELECT {_READ_COLUMNS} FROM personal_trade_journal_revisions WHERE trade_id=%s ORDER BY revision", (trade_id,))  # nosec B608
        rows = [_revision(row) for row in cursor.fetchall()]
        if not rows:
            raise JournalNotFound("trade_not_found")
        return rows

    def record(
        self, content: TradeContent, *, idempotency_key: str, actor: str, trade_id: UUID | None = None, expected_revision: int | None = None,
    ) -> TradeRevision:
        """A new trade, or with ``trade_id`` the next revision of one: a close, a reopening or a correction."""
        with self._session() as cursor:
            return self._append(
                cursor, trade_id=trade_id, expected_revision=expected_revision, status="CLOSED" if content.closed else "OPEN",
                content=content, void_reason=None, idempotency_key=idempotency_key, actor=actor)

    def void(self, trade_id: UUID, *, expected_revision: int, reason: str, idempotency_key: str, actor: str) -> TradeRevision:
        if not reason.strip():
            raise JournalError("void_reason_required")
        with self._session() as cursor:
            return self._append(
                cursor, trade_id=trade_id, expected_revision=expected_revision, status="VOIDED", content=None,
                void_reason=reason.strip(), idempotency_key=idempotency_key, actor=actor)

    def history(self, trade_id: UUID) -> list[TradeRevision]:
        with self._session() as cursor:
            return self._history(cursor, trade_id)

    def trades(self) -> list[JournalTrade]:
        """Every trade that was not removed: open ones first, then the latest exit first."""
        with self._session() as cursor:
            # Both rows of a trade come from one statement, so they belong to one snapshot.
            cursor.execute(
                f"SELECT {_READ_COLUMNS} FROM (SELECT *, max(revision) OVER (PARTITION BY trade_id) AS last"  # nosec B608
                " FROM personal_trade_journal_revisions) numbered WHERE revision IN (1, last) ORDER BY trade_id, revision")
            rows = [_revision(row) for row in cursor.fetchall()]
        found = []
        for _, group in groupby(rows, key=lambda row: row.trade_id):
            versions = list(group)
            if versions[-1].status != "VOIDED":
                found.append(JournalTrade(versions[-1], versions[0]))

        def newest(trade: JournalTrade) -> tuple[bool, date, date, datetime]:
            content = trade.current.content
            return (not content.closed, content.exit_date or content.entry_date, content.entry_date, trade.first.recorded_at)
        return sorted(found, key=newest, reverse=True)


class TradeView(BaseModel):
    trade_id: UUID
    revision: int
    status: str
    instrument_name: str
    currency: str
    direction: str
    quantity: str
    entry_date: date
    entry_price: str
    stop_price: str | None
    setup: str | None
    reason: str
    exit_date: date | None
    exit_price: str | None
    fees: str | None
    followed_plan: bool | None
    lesson: str | None
    void_reason: str | None
    recorded_at: datetime
    planned_risk: str | None
    net_result: str | None
    r_multiple: str | None


class ListedTradeView(TradeView):
    changed_plan_fields: list[str]
    entered_after_the_end: bool


class JournalView(BaseModel):
    version: str = JOURNAL_VERSION
    evidence_classification: str = USER_PROVIDED_UNVERIFIED
    total: int
    open: int
    offset: int
    limit: int
    trades: list[ListedTradeView]
    statistics: list[StatisticsView]


class HistoryView(BaseModel):
    version: str = JOURNAL_VERSION
    revisions: list[TradeView]


def _trade_fields(row: TradeRevision) -> dict[str, Any]:
    content = row.content
    return {
        "trade_id": row.trade_id, "revision": row.revision, "status": row.status, "void_reason": row.void_reason, "recorded_at": row.recorded_at,
        **{name: _text(value) if isinstance(value := getattr(content, name), Decimal) else value for name in _CONTENT_COLUMNS},
        "planned_risk": _text(planned_risk(content)), "net_result": _text(net_result(content)), "r_multiple": _text(r_multiple(content)),
    }


#: Decimal text with at most 8 decimals: a longer number is refused, never rounded.
_NUMBER: Final = r"^\d{1,12}(\.\d{1,8})?$"


class TradeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument_name: str = Field(min_length=1, max_length=60)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    direction: Direction
    quantity: str = Field(pattern=_NUMBER)
    entry_date: date
    entry_price: str = Field(pattern=_NUMBER)
    stop_price: str | None = Field(pattern=_NUMBER)
    setup: str | None = Field(max_length=60)
    reason: str = Field(min_length=1, max_length=1000)
    exit_date: date | None = None
    exit_price: str | None = Field(default=None, pattern=_NUMBER)
    fees: str | None = Field(default=None, pattern=_NUMBER)
    followed_plan: bool | None = None
    lesson: str | None = Field(default=None, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=128)

    def content(self) -> TradeContent:
        def number(value: str | None) -> Decimal | None:
            return None if value is None else Decimal(value).quantize(_Q8)

        def words(value: str | None) -> str | None:
            return (value or "").strip() or None
        return TradeContent(
            self.instrument_name.strip(), self.currency, self.direction, Decimal(self.quantity).quantize(_Q8), self.entry_date,
            Decimal(self.entry_price).quantize(_Q8), number(self.stop_price), words(self.setup), self.reason.strip(), self.exit_date,
            number(self.exit_price), number(self.fees), self.followed_plan, words(self.lesson))


class TradeChangeRequest(TradeRequest):
    expected_revision: int = Field(ge=1)


class TradeVoidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=1, max_length=128)


personal_trade_journal_router = APIRouter()


def _store(request: Request) -> PostgresPersonalTradeJournalV1:
    store = request.app.state.personal_trade_journal
    if store is None:
        raise HTTPException(status_code=503, detail="Trade journal unavailable.")
    return store


def _call(action: Callable[[], _T]) -> _T:
    try:
        return action()
    except JournalNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except JournalConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except JournalError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail="Trade journal unavailable.") from error


@personal_trade_journal_router.get("/personal-trade-journal", response_model=JournalView)
def read_journal(
    limit: int = Query(default=50, ge=1, le=MAX_PAGE), offset: int = Query(default=0, ge=0, le=MAX_TRADES),
    _: None = Depends(protected_operator), store: PostgresPersonalTradeJournalV1 = Depends(_store),
) -> JournalView:
    trades = _call(store.trades)
    return JournalView(
        total=len(trades), open=sum(trade.current.status == "OPEN" for trade in trades), offset=offset, limit=limit,
        trades=[ListedTradeView(
            **_trade_fields(trade.current), changed_plan_fields=list(trade.changed_plan_fields),
            entered_after_the_end=trade.entered_after_the_end) for trade in trades[offset:offset + limit]],
        statistics=journal_statistics_v1(trades))


@personal_trade_journal_router.get("/personal-trade-journal/{trade_id}", response_model=HistoryView)
def read_trade_history(
    trade_id: UUID, _: None = Depends(protected_operator), store: PostgresPersonalTradeJournalV1 = Depends(_store),
) -> HistoryView:
    return HistoryView(revisions=[TradeView(**_trade_fields(row)) for row in _call(lambda: store.history(trade_id))])


@personal_trade_journal_router.post("/personal-trade-journal", response_model=TradeView)
def record_trade(
    request: TradeRequest, subject: str = Depends(data_steward_operator), store: PostgresPersonalTradeJournalV1 = Depends(_store),
) -> TradeView:
    return TradeView(**_trade_fields(_call(
        lambda: store.record(request.content(), idempotency_key=request.idempotency_key, actor=subject))))


@personal_trade_journal_router.post("/personal-trade-journal/{trade_id}/revisions", response_model=TradeView)
def change_trade(
    trade_id: UUID, request: TradeChangeRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalTradeJournalV1 = Depends(_store),
) -> TradeView:
    return TradeView(**_trade_fields(_call(lambda: store.record(
        request.content(), idempotency_key=request.idempotency_key, actor=subject, trade_id=trade_id,
        expected_revision=request.expected_revision))))


@personal_trade_journal_router.post("/personal-trade-journal/{trade_id}/void", response_model=TradeView)
def void_trade(
    trade_id: UUID, request: TradeVoidRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalTradeJournalV1 = Depends(_store),
) -> TradeView:
    return TradeView(**_trade_fields(_call(lambda: store.void(
        trade_id, expected_revision=request.expected_revision, reason=request.reason, idempotency_key=request.idempotency_key, actor=subject))))
