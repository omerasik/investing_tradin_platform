"""Append-only records typed by the operator: one row per version, the last one counts.

The trade journal, the idea log and the log of saved strategy tests share this storage. Closing, correcting and removing an item each add a version, and
no version is changed or deleted. A change names the version it was made from, so two open windows cannot overwrite each
other. A repeated request is recognized by its idempotency key and answered with what the first one stored.

A record misleads when its past is rewritten. Every item is therefore read together with what was written first.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from fractions import Fraction
from itertools import groupby
from typing import Any, ClassVar, Final, Generic, Protocol, TypeVar
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .persistence import PersistenceError, PostgresDatabase
from .personal_portfolio_ledger_v1 import USER_PROVIDED_UNVERIFIED

Q8: Final = Decimal("0.00000001")
#: Decimal text with at most 8 decimals: a longer number is refused, never rounded.
NUMBER: Final = r"^\d{1,12}(\.\d{1,8})?$"
_T = TypeVar("_T")


class RevisionError(ValueError):
    """A refused entry. Nothing was stored."""


class RevisionConflict(RevisionError):
    """The item changed since it was read, or the idempotency key belongs to another entry."""


class RevisionNotFound(RevisionError):
    """No such item."""


class Content(Protocol):
    """What the operator typed. Construction refuses an entry that contradicts itself."""

    #: What was decided before the end was known: a later change of these is shown.
    PLAN_FIELDS: ClassVar[tuple[str, ...]]

    @property
    def closed(self) -> bool: ...

    def check(self, today: date) -> None:
        """Refuse what cannot be true on ``today`` (UTC)."""


C = TypeVar("C", bound=Content)


@dataclass(frozen=True, slots=True)
class Revision(Generic[C]):
    item_id: UUID
    revision: int
    status: str
    content: C
    void_reason: str | None
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class Item(Generic[C]):
    """The current state of an item, next to what was written first."""

    current: Revision[C]
    first: Revision[C]

    @property
    def changed_plan_fields(self) -> tuple[str, ...]:
        return tuple(name for name in self.first.content.PLAN_FIELDS
                     if getattr(self.current.content, name) != getattr(self.first.content, name))

    @property
    def entered_after_the_end(self) -> bool:
        return self.first.content.closed


def round8(value: Fraction) -> Decimal:
    return Decimal(round(value * 10**8)).scaleb(-8)  # half to even, exact


def number_text(value: Decimal | Fraction | None) -> str | None:
    if value is None:
        return None
    number = round8(value) if isinstance(value, Fraction) else value.quantize(Q8)
    return format(abs(number) if number.is_zero() else number, "f")


def typed_number(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value).quantize(Q8)


def typed_words(value: str | None) -> str | None:
    return (value or "").strip() or None


def _canonical(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value.quantize(Q8), "f")
    return value.isoformat() if isinstance(value, date) else value


def _stored(value: object) -> object:
    return Jsonb(value) if isinstance(value, dict) else value


class PostgresRevisionLog(Generic[C]):
    """One table of versions. ``word`` names an item in refusals, and ``{word}_id`` is its column.

    ``removed_count`` says whether removed items still count toward ``limit``.
    """

    def __init__(
        self, database: PostgresDatabase, *, table: str, word: str, version: str, columns: Sequence[str], build: Callable[..., C],
        limit: int, full: str, removed_count: bool = True, clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._dsn = database.dsn
        self._clock = clock or (lambda: datetime.now(UTC))
        # Names come from the module that owns the table, never from a request.
        self._table, self._word, self._version, self._columns = table, word, version, tuple(columns)
        self._build, self._limit, self._full = build, limit, full
        # A removal is the last version of an item, so an item has at most one.
        self._count = f"count(DISTINCT {word}_id)" + ("" if removed_count else " - count(*) FILTER (WHERE status = 'VOIDED')")
        self._read = ", ".join((f"{word}_id", "revision", "status", *self._columns, "void_reason", "recorded_at"))

    def today(self) -> date:
        return self._clock().astimezone(UTC).date()

    @contextmanager
    def _session(self) -> Iterator[Any]:
        """One transaction on its own connection: the shared one cannot serve concurrent requests."""
        database = PostgresDatabase(self._dsn)
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                yield cursor
        finally:
            database.close()

    def _revision(self, row: Sequence[Any]) -> Revision[C]:
        end = 3 + len(self._columns)
        content = self._build(**dict(zip(self._columns, row[3:end], strict=True)))
        return Revision(row[0], int(row[1]), str(row[2]), content, row[end], row[end + 1])

    def _append(
        self, cursor: Any, *, item_id: UUID | None, expected_revision: int | None, status: str, content: C | None,
        void_reason: str | None, idempotency_key: str, actor: str,
    ) -> Revision[C]:
        """Add one version. ``content`` is ``None`` for a removal, which keeps what the last version says."""
        key = idempotency_key.strip()
        if not key:
            raise RevisionError("idempotency_key_required")
        # One lock for all writers: the bound on items and the next version number are both exact.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (self._table,))
        # What was asked, not what results from it: a repeated request must match although the item has moved on.
        content_hash = hashlib.sha256(json.dumps({
            "kind": self._version, f"{self._word}_id": str(item_id) if item_id else None, "expected_revision": expected_revision,
            "status": status, "void_reason": void_reason,
            "content": {name: _canonical(getattr(content, name)) for name in self._columns} if content else None,
        }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        cursor.execute(f"SELECT {self._read}, content_hash FROM {self._table} WHERE idempotency_key=%s", (key,))  # nosec B608
        if (replayed := cursor.fetchone()) is not None:
            if str(replayed[-1]) != content_hash:
                raise RevisionConflict("idempotency_key_reused_with_different_content")
            return self._revision(replayed)
        revision = 1
        if item_id is None:
            cursor.execute(f"SELECT {self._count} FROM {self._table}")  # nosec B608
            if int(cursor.fetchone()[0]) >= self._limit:
                raise RevisionError(self._full)
        else:
            last = self._history(cursor, item_id)[-1]
            if last.status == "VOIDED":
                raise RevisionConflict(f"{self._word}_was_removed")
            if last.revision != expected_revision:
                raise RevisionConflict(f"{self._word}_changed_since_it_was_read")
            content = content or last.content
            revision = last.revision + 1
        if content is None:
            raise RevisionError(f"{self._word}_content_required")
        now = self._clock()
        if status != "VOIDED":
            content.check(now.astimezone(UTC).date())
        names = ("revision_id", f"{self._word}_id", "revision", "status", *self._columns, "void_reason", "source",
                 "idempotency_key", "content_hash", "recorded_by", "recorded_at")
        identifier = item_id or uuid4()
        cursor.execute(
            f"INSERT INTO {self._table} ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))})",  # nosec B608
            (uuid4(), identifier, revision, status, *(_stored(getattr(content, name)) for name in self._columns), void_reason,
             USER_PROVIDED_UNVERIFIED, key, content_hash, actor, now))
        return Revision(identifier, revision, status, content, void_reason, now)

    def _history(self, cursor: Any, item_id: UUID) -> list[Revision[C]]:
        cursor.execute(f"SELECT {self._read} FROM {self._table} WHERE {self._word}_id=%s ORDER BY revision", (item_id,))  # nosec B608
        rows = [self._revision(row) for row in cursor.fetchall()]
        if not rows:
            raise RevisionNotFound(f"{self._word}_not_found")
        return rows

    def record(
        self, content: C, *, idempotency_key: str, actor: str, item_id: UUID | None = None, expected_revision: int | None = None,
    ) -> Revision[C]:
        """A new item, or with ``item_id`` the next version of one: a close, a reopening or a correction."""
        with self._session() as cursor:
            return self._append(
                cursor, item_id=item_id, expected_revision=expected_revision, status="CLOSED" if content.closed else "OPEN",
                content=content, void_reason=None, idempotency_key=idempotency_key, actor=actor)

    def void(self, item_id: UUID, *, expected_revision: int, reason: str, idempotency_key: str, actor: str) -> Revision[C]:
        if not reason.strip():
            raise RevisionError("void_reason_required")
        with self._session() as cursor:
            return self._append(
                cursor, item_id=item_id, expected_revision=expected_revision, status="VOIDED", content=None,
                void_reason=reason.strip(), idempotency_key=idempotency_key, actor=actor)

    def history(self, item_id: UUID) -> list[Revision[C]]:
        with self._session() as cursor:
            return self._history(cursor, item_id)

    def items(self) -> list[Item[C]]:
        """Every item that was not removed, in no particular order."""
        with self._session() as cursor:
            # Both rows of an item come from one statement, so they belong to one snapshot.
            cursor.execute(
                f"SELECT {self._read} FROM (SELECT *, max(revision) OVER (PARTITION BY {self._word}_id) AS last"  # nosec B608
                f" FROM {self._table}) numbered WHERE revision IN (1, last) ORDER BY {self._word}_id, revision")
            rows = [self._revision(row) for row in cursor.fetchall()]
        found = []
        for _, group in groupby(rows, key=lambda row: row.item_id):
            versions = list(group)
            if versions[-1].status != "VOIDED":
                found.append(Item(versions[-1], versions[0]))
        return found


def answered(action: Callable[[], _T], *, unavailable: str) -> _T:
    """Run a store call and turn its refusal into the HTTP answer."""
    try:
        return action()
    except RevisionNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RevisionConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except RevisionError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail=unavailable) from error
