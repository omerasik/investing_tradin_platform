"""The operator's idea log: what they expected, why, until when, and what happened.

An idea names an instrument, a direction, a price and a day to start from, and a day on which it expires. It must say
what it is based on, what speaks against it and what would prove it wrong. Everything is typed by the operator
(``USER_PROVIDED_UNVERIFIED``) and kept as append-only versions (``personal_revision_log_v1``). An idea is not a signal,
an approval or an order, and no strategy result is read from it.

Results, in exact fractions, rounded once to 8 decimals:

* move = end price / start price - 1, reversed for an idea that expected a fall. An idea was right when its move is
  above zero. Dividends, fees and taxes are not included.
* The result against a benchmark compares the instrument's change with the benchmark's change over the same days, again
  reversed for an expected fall. It exists only for an idea with both benchmark values.
* An outcome is measured no later than the day the idea expires. Waiting longer until the price is right would turn
  every idea into a good one.
* Changes in percent carry no currency, so ideas in different currencies are counted together.
* The range of the share that was right is the 95 % Wilson score interval, with the limits named in the trade journal.
  Ideas that run at the same time tend to move together, so the true uncertainty is larger.

A list of ideas flatters its author when the failures are missing. Ideas past their last day without an outcome are
counted and shown, and so are ideas written down after their start or changed later.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from typing import Any, ClassVar, Final, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PostgresDatabase
from .personal_portfolio_ledger_v1 import USER_PROVIDED_UNVERIFIED
from .personal_revision_log_v1 import (
    NUMBER,
    Item,
    PostgresRevisionLog,
    Revision,
    RevisionError,
    answered,
    number_text,
    typed_number,
    typed_words,
)
from .personal_trade_journal_v1 import win_rate_range
from .security import data_steward_operator, protected_operator

IDEA_LOG_VERSION: Final = "personal-idea-log-v1"
#: Every statistic reads all ideas; the bound keeps that one request small.
MAX_IDEAS: Final = 5_000
MAX_PAGE: Final = 100

Direction = Literal["UP", "DOWN"]
EndReason = Literal["EXPIRED", "INVALIDATED", "STOPPED_EARLY"]
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class IdeaContent:
    """What the operator typed. Construction refuses an entry that contradicts itself."""

    PLAN_FIELDS: ClassVar[tuple[str, ...]] = (
        "direction", "start_date", "start_price", "expires_on", "thesis", "evidence", "risks", "invalidation",
        "benchmark_name", "benchmark_start")

    instrument_name: str
    currency: str
    direction: Direction
    start_date: date
    start_price: Decimal
    expires_on: date
    thesis: str
    evidence: str
    risks: str
    invalidation: str
    benchmark_name: str | None = None
    benchmark_start: Decimal | None = None
    end_date: date | None = None
    end_price: Decimal | None = None
    end_reason: EndReason | None = None
    benchmark_end: Decimal | None = None
    acted: bool | None = None
    lesson: str | None = None

    def __post_init__(self) -> None:
        for name in ("instrument_name", "thesis", "evidence", "risks", "invalidation"):
            if not getattr(self, name).strip():
                raise RevisionError(f"{name}_required")
        if self.start_price <= 0:
            raise RevisionError("start_price_must_be_positive")
        if self.expires_on <= self.start_date:
            raise RevisionError("idea_must_expire_after_it_starts")
        if (self.benchmark_name is None) != (self.benchmark_start is None):
            raise RevisionError("benchmark_needs_a_name_and_a_start_value")
        if self.benchmark_start is not None and self.benchmark_start <= 0:
            raise RevisionError("benchmark_start_must_be_positive")
        ending = (self.end_date, self.end_price, self.end_reason)
        if any(value is None for value in ending):
            if any(value is not None for value in ending):
                raise RevisionError("outcome_needs_a_date_a_price_and_a_reason")
            if self.acted is not None or self.lesson is not None or self.benchmark_end is not None:
                raise RevisionError("review_needs_an_outcome")
        elif self.end_date is not None and not self.start_date <= self.end_date <= self.expires_on:
            raise RevisionError("outcome_must_lie_between_start_and_expiry")
        if self.benchmark_end is not None and self.benchmark_start is None:
            raise RevisionError("benchmark_needs_a_name_and_a_start_value")
        if min(self.end_price or Decimal(0), self.benchmark_end or Decimal(0)) < 0:
            raise RevisionError("prices_must_not_be_negative")

    @property
    def closed(self) -> bool:
        return self.end_date is not None

    def check(self, today: date) -> None:
        if max(self.start_date, self.end_date or self.start_date) > today:
            raise RevisionError("idea_date_must_not_be_in_the_future")
        if self.end_reason == "EXPIRED" and today < self.expires_on:
            raise RevisionError("idea_has_not_expired_yet")


IdeaRevision = Revision[IdeaContent]
Idea = Item[IdeaContent]


def idea_move(content: IdeaContent) -> Fraction | None:
    """The change in the expected direction; ``None`` without an outcome."""
    if content.end_price is None:
        return None
    move = Fraction(content.end_price) / Fraction(content.start_price) - 1
    return move if content.direction == "UP" else -move


def idea_against_benchmark(content: IdeaContent) -> Fraction | None:
    """How much further the instrument went in the expected direction than the benchmark did."""
    if content.end_price is None or content.benchmark_start is None or content.benchmark_end is None:
        return None
    lead = (Fraction(content.end_price) / Fraction(content.start_price)
            - Fraction(content.benchmark_end) / Fraction(content.benchmark_start))
    return lead if content.direction == "UP" else -lead


def is_overdue(content: IdeaContent, today: date) -> bool:
    return not content.closed and content.expires_on < today


def days_written_late(idea: Idea) -> int:
    """Days between the start and the first version. One day is left out: the day changes at different times."""
    days = (idea.first.recorded_at.date() - idea.first.content.start_date).days
    return days if days > 1 else 0


class IdeaGroupView(BaseModel):
    #: ``null`` for all ideas together, or for those without an answer.
    name: str | None
    ideas: int
    right: int
    wrong: int
    share_right: str
    average_move: str
    #: Average result against the benchmark, and over how many ideas: only those with both values have one.
    average_against_benchmark: str | None
    with_benchmark: int


class IdeaStatisticsView(IdeaGroupView):
    share_right_low: str
    share_right_high: str
    average_right: str | None
    average_wrong: str | None
    better_than_benchmark: int
    first_end: date
    last_end: date
    changed_later: int
    written_late: int
    by_acted: list[IdeaGroupView]
    by_end: list[IdeaGroupView]


def _mean(values: Sequence[Fraction]) -> Fraction | None:
    return sum(values, Fraction(0)) / len(values) if values else None


def _group(name: str | None, contents: Sequence[IdeaContent]) -> dict[str, Any]:
    moves = [move for c in contents if (move := idea_move(c)) is not None]
    leads = [lead for c in contents if (lead := idea_against_benchmark(c)) is not None]
    right = sum(move > 0 for move in moves)
    return {
        "name": name, "ideas": len(moves), "right": right, "wrong": sum(move < 0 for move in moves),
        "share_right": number_text(Fraction(right, len(moves))), "average_move": number_text(_mean(moves)),
        "average_against_benchmark": number_text(_mean(leads)), "with_benchmark": len(leads),
    }


def _groups(contents: Iterable[IdeaContent], name_of: Callable[[IdeaContent], str | None]) -> list[IdeaGroupView]:
    found: dict[str | None, list[IdeaContent]] = {}
    for content in contents:
        found.setdefault(name_of(content), []).append(content)
    return [IdeaGroupView(**_group(name, items)) for name, items in sorted(found.items(), key=lambda i: (i[0] is None, i[0] or ""))]


def idea_statistics_v1(ideas: Iterable[Idea]) -> IdeaStatisticsView | None:
    """Figures of all ideas with an outcome; ``None`` when there is none."""
    closed = [idea for idea in ideas if idea.current.status == "CLOSED"]
    contents = [idea.current.content for idea in closed]
    if not contents:
        return None
    moves = [move for c in contents if (move := idea_move(c)) is not None]
    right, wrong = [m for m in moves if m > 0], [m for m in moves if m < 0]
    low_high = win_rate_range(len(right), len(moves))
    assert low_high is not None  # nosec B101
    ends = [c.end_date for c in contents if c.end_date is not None]
    return IdeaStatisticsView(
        **_group(None, contents), share_right_low=str(low_high[0]), share_right_high=str(low_high[1]),
        average_right=number_text(_mean(right)), average_wrong=number_text(_mean(wrong)),
        better_than_benchmark=sum((idea_against_benchmark(c) or 0) > 0 for c in contents), first_end=min(ends), last_end=max(ends),
        changed_later=sum(bool(idea.changed_plan_fields) for idea in closed),
        written_late=sum(idea.entered_after_the_end or days_written_late(idea) > 0 for idea in closed),
        by_acted=_groups(contents, lambda c: {True: "ACTED", False: "NOT_ACTED", None: None}[c.acted]),
        by_end=_groups(contents, lambda c: c.end_reason))


_CONTENT_COLUMNS: Final = (
    "instrument_name", "currency", "direction", "start_date", "start_price", "expires_on", "thesis", "evidence", "risks", "invalidation",
    "benchmark_name", "benchmark_start", "end_date", "end_price", "end_reason", "benchmark_end", "acted", "lesson")


class PostgresPersonalIdeaLogV1(PostgresRevisionLog[IdeaContent]):
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        super().__init__(
            database, table="personal_idea_revisions", word="idea", version=IDEA_LOG_VERSION, columns=_CONTENT_COLUMNS,
            build=IdeaContent, limit=MAX_IDEAS, full="idea_log_is_full", clock=clock)

    def ideas(self) -> list[Idea]:
        """Every idea that was not removed: open ones by the day they expire, then the latest outcome first."""
        found = sorted(self.items(), key=lambda idea: idea.first.recorded_at)
        still_open = sorted((i for i in found if not i.current.content.closed), key=lambda i: i.current.content.expires_on)
        ended = sorted((i for i in found if i.current.content.closed), key=lambda i: i.current.content.end_date or date.min, reverse=True)
        return still_open + ended


class IdeaView(BaseModel):
    idea_id: UUID
    revision: int
    status: str
    instrument_name: str
    currency: str
    direction: str
    start_date: date
    start_price: str
    expires_on: date
    thesis: str
    evidence: str
    risks: str
    invalidation: str
    benchmark_name: str | None
    benchmark_start: str | None
    end_date: date | None
    end_price: str | None
    end_reason: str | None
    benchmark_end: str | None
    acted: bool | None
    lesson: str | None
    void_reason: str | None
    recorded_at: datetime
    move: str | None
    against_benchmark: str | None


class ListedIdeaView(IdeaView):
    overdue: bool
    changed_plan_fields: list[str]
    entered_after_the_end: bool
    days_written_late: int


class IdeaLogView(BaseModel):
    version: str = IDEA_LOG_VERSION
    evidence_classification: str = USER_PROVIDED_UNVERIFIED
    total: int
    open: int
    overdue: int
    offset: int
    limit: int
    ideas: list[ListedIdeaView]
    statistics: IdeaStatisticsView | None


class IdeaHistoryView(BaseModel):
    version: str = IDEA_LOG_VERSION
    revisions: list[IdeaView]


def _idea_fields(row: IdeaRevision) -> dict[str, Any]:
    content = row.content
    return {
        "idea_id": row.item_id, "revision": row.revision, "status": row.status, "void_reason": row.void_reason, "recorded_at": row.recorded_at,
        **{name: number_text(value) if isinstance(value := getattr(content, name), Decimal) else value for name in _CONTENT_COLUMNS},
        "move": number_text(idea_move(content)), "against_benchmark": number_text(idea_against_benchmark(content)),
    }


class IdeaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument_name: str = Field(min_length=1, max_length=60)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    direction: Direction
    start_date: date
    start_price: str = Field(pattern=NUMBER)
    expires_on: date
    thesis: str = Field(min_length=1, max_length=1000)
    evidence: str = Field(min_length=1, max_length=1000)
    risks: str = Field(min_length=1, max_length=1000)
    invalidation: str = Field(min_length=1, max_length=1000)
    benchmark_name: str | None = Field(default=None, max_length=60)
    benchmark_start: str | None = Field(default=None, pattern=NUMBER)
    end_date: date | None = None
    end_price: str | None = Field(default=None, pattern=NUMBER)
    end_reason: EndReason | None = None
    benchmark_end: str | None = Field(default=None, pattern=NUMBER)
    acted: bool | None = None
    lesson: str | None = Field(default=None, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=128)

    def content(self) -> IdeaContent:
        return IdeaContent(
            instrument_name=self.instrument_name.strip(), currency=self.currency, direction=self.direction, start_date=self.start_date,
            start_price=typed_number(self.start_price) or Decimal(0), expires_on=self.expires_on, thesis=self.thesis.strip(),
            evidence=self.evidence.strip(), risks=self.risks.strip(), invalidation=self.invalidation.strip(),
            benchmark_name=typed_words(self.benchmark_name), benchmark_start=typed_number(self.benchmark_start), end_date=self.end_date,
            end_price=typed_number(self.end_price), end_reason=self.end_reason, benchmark_end=typed_number(self.benchmark_end),
            acted=self.acted, lesson=typed_words(self.lesson))


class IdeaChangeRequest(IdeaRequest):
    expected_revision: int = Field(ge=1)


class IdeaVoidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=1, max_length=128)


personal_idea_log_router = APIRouter()


def _store(request: Request) -> PostgresPersonalIdeaLogV1:
    store = request.app.state.personal_idea_log
    if store is None:
        raise HTTPException(status_code=503, detail="Idea log unavailable.")
    return store


def _call(action: Callable[[], _T]) -> _T:
    return answered(action, unavailable="Idea log unavailable.")


@personal_idea_log_router.get("/personal-ideas", response_model=IdeaLogView)
def read_ideas(
    limit: int = Query(default=50, ge=1, le=MAX_PAGE), offset: int = Query(default=0, ge=0, le=MAX_IDEAS),
    _: None = Depends(protected_operator), store: PostgresPersonalIdeaLogV1 = Depends(_store),
) -> IdeaLogView:
    ideas, today = _call(store.ideas), store.today()
    return IdeaLogView(
        total=len(ideas), open=sum(not idea.current.content.closed for idea in ideas),
        overdue=sum(is_overdue(idea.current.content, today) for idea in ideas), offset=offset, limit=limit,
        ideas=[ListedIdeaView(
            **_idea_fields(idea.current), overdue=is_overdue(idea.current.content, today), changed_plan_fields=list(idea.changed_plan_fields),
            entered_after_the_end=idea.entered_after_the_end, days_written_late=days_written_late(idea)) for idea in ideas[offset:offset + limit]],
        statistics=idea_statistics_v1(ideas))


@personal_idea_log_router.get("/personal-ideas/{idea_id}", response_model=IdeaHistoryView)
def read_idea_history(
    idea_id: UUID, _: None = Depends(protected_operator), store: PostgresPersonalIdeaLogV1 = Depends(_store),
) -> IdeaHistoryView:
    return IdeaHistoryView(revisions=[IdeaView(**_idea_fields(row)) for row in _call(lambda: store.history(idea_id))])


@personal_idea_log_router.post("/personal-ideas", response_model=IdeaView)
def record_idea(
    request: IdeaRequest, subject: str = Depends(data_steward_operator), store: PostgresPersonalIdeaLogV1 = Depends(_store),
) -> IdeaView:
    return IdeaView(**_idea_fields(_call(
        lambda: store.record(request.content(), idempotency_key=request.idempotency_key, actor=subject))))


@personal_idea_log_router.post("/personal-ideas/{idea_id}/revisions", response_model=IdeaView)
def change_idea(
    idea_id: UUID, request: IdeaChangeRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalIdeaLogV1 = Depends(_store),
) -> IdeaView:
    return IdeaView(**_idea_fields(_call(lambda: store.record(
        request.content(), idempotency_key=request.idempotency_key, actor=subject, item_id=idea_id,
        expected_revision=request.expected_revision))))


@personal_idea_log_router.post("/personal-ideas/{idea_id}/void", response_model=IdeaView)
def void_idea(
    idea_id: UUID, request: IdeaVoidRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalIdeaLogV1 = Depends(_store),
) -> IdeaView:
    return IdeaView(**_idea_fields(_call(lambda: store.void(
        idea_id, expected_revision=request.expected_revision, reason=request.reason, idempotency_key=request.idempotency_key, actor=subject))))
