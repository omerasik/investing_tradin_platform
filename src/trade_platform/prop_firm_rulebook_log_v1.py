"""The rules of trading evaluations that the operator saved, with every version.

``RESEARCH_ONLY``. Stored rules are what the operator read in a firm's document, or invented rules marked as such. They
approve no firm, no account and no order, and ``prop_firm_test_v1`` still receives and checks every rule itself.

* Only complete rules are stored: the same reader that a calculation uses (``parse_rulebook_v1``) refuses the rest by name.
* A firm changes its rules. The new ones are a new version with their own document version and reading date; what was read
  before stays readable, because an account that began earlier may still be under it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from itertools import groupby
from typing import Any, ClassVar, Final
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PostgresDatabase
from .personal_portfolio_ledger_v1 import USER_PROVIDED_UNVERIFIED
from .personal_revision_log_v1 import (
    PostgresRevisionLog,
    Revision,
    RevisionError,
    answered,
)
from .prop_firm_rulebook_v1 import PropFirmRulebookV1, RulebookSourceKindV1
from .prop_firm_test_v1 import (
    PropFirmTestRefused,
    parse_rulebook_v1,
    prop_firm_refusal_v1,
)

RULEBOOK_LOG_VERSION: Final = "prop-firm-rulebook-log-v1"
#: Every read loads all rulebooks that were not removed; the bounds keep that one request small.
MAX_RULEBOOKS: Final = 100
VERSIONS_SHOWN: Final = 10
MAX_CHARACTERS: Final = 20_000


@dataclass(frozen=True, slots=True)
class RulebookContent:
    PLAN_FIELDS: ClassVar[tuple[str, ...]] = ()

    name: str
    rules_source: dict[str, Any]
    rules: dict[str, Any]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise RevisionError("name_required")

    @property
    def closed(self) -> bool:
        return False

    def check(self, today: date) -> None:
        """The reader of the rules has checked the reading date."""


RulebookRevision = Revision[RulebookContent]


def rulebook_content_v1(name: str, book: PropFirmRulebookV1) -> RulebookContent:
    """The rules in the form that :func:`parse_rulebook_v1` reads, so that a saved version can be tried again."""
    identity = book.identity()
    source: dict[str, Any] = {"kind": identity["source"]["kind"]}
    if book.source.kind is RulebookSourceKindV1.FIRM_PUBLISHED_DOCUMENT:
        source |= {"firm": book.firm, "program": book.program,
                   **{key: identity["source"][key] for key in ("document_url", "document_version", "retrieved_on")}}
    text = json.dumps([name, source, identity["rules"]], ensure_ascii=False)
    # PostgreSQL stores neither a NUL character nor half of a surrogate pair.
    if len(text) > MAX_CHARACTERS or "\\u0000" in text or any("\ud800" <= letter <= "\udfff" for letter in text):
        raise RevisionError("rules_cannot_be_stored")
    return RulebookContent(name.strip(), source, identity["rules"])


class PostgresRulebookLogV1(PostgresRevisionLog[RulebookContent]):
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        super().__init__(
            database, table="personal_rulebook_revisions", word="rulebook", version=RULEBOOK_LOG_VERSION,
            columns=("name", "rules_source", "rules"), build=RulebookContent, limit=MAX_RULEBOOKS, full="rulebook_log_is_full",
            removed_count=False, clock=clock)

    def books(self) -> list[list[RulebookRevision]]:
        """The latest versions of every rulebook that was not removed, the newest version first."""
        with self._session() as cursor:
            cursor.execute(
                f"SELECT {self._read} FROM (SELECT *, max(revision) OVER book AS last, bool_or(status = 'VOIDED') OVER book AS removed"  # nosec B608
                f" FROM {self._table} WINDOW book AS (PARTITION BY rulebook_id)) numbered"
                " WHERE NOT removed AND revision > last - %s ORDER BY rulebook_id, revision DESC", (VERSIONS_SHOWN,))
            rows = [self._revision(row) for row in cursor.fetchall()]
        return [list(versions) for _, versions in groupby(rows, key=lambda row: row.item_id)]


class RulebookVersionView(BaseModel):
    rulebook_id: UUID
    revision: int
    name: str
    source: dict[str, Any]
    rules: dict[str, Any]
    recorded_at: datetime


class RulebookView(BaseModel):
    rulebook_id: UUID
    #: The newest first, at most :data:`VERSIONS_SHOWN`.
    versions: list[RulebookVersionView]


class RulebookLogView(BaseModel):
    version: str = RULEBOOK_LOG_VERSION
    evidence_classification: str = USER_PROVIDED_UNVERIFIED
    rulebooks: list[RulebookView]


class RulebookRemovedView(BaseModel):
    rulebook_id: UUID
    revision: int
    status: str


class SaveRulebookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    source: dict[str, Any]
    rules: dict[str, Any]
    idempotency_key: str = Field(min_length=1, max_length=128)


class ChangeRulebookRequest(SaveRulebookRequest):
    expected_revision: int = Field(ge=1)


class RemoveRulebookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=1, max_length=128)


def _view(row: RulebookRevision) -> RulebookVersionView:
    return RulebookVersionView(rulebook_id=row.item_id, revision=row.revision, name=row.content.name, source=row.content.rules_source,
                               rules=row.content.rules, recorded_at=row.recorded_at)


def rulebook_log_router_v1(*, operator: Callable[..., Any], writer: Callable[..., Any]) -> APIRouter:
    """The protected routes. Reading needs ``operator``, writing ``writer``; both are the app's own guards."""
    router = APIRouter()

    def store(request: Request) -> PostgresRulebookLogV1:
        log = request.app.state.prop_firm_rulebooks
        if log is None:
            raise HTTPException(status_code=503, detail="Saved rules unavailable.")
        return log

    def call(action: Callable[[], Any]) -> Any:
        return answered(action, unavailable="Saved rules unavailable.")

    def read(request: SaveRulebookRequest, reader: str) -> RulebookContent:
        try:
            book = parse_rulebook_v1(request.rules, request.source, reader=reader, today=datetime.now(UTC).date())
        except PropFirmTestRefused as refused:
            raise prop_firm_refusal_v1(refused.reasons) from refused
        return call(lambda: rulebook_content_v1(request.name, book))

    @router.get("/prop-firm/rulebooks", response_model=RulebookLogView)
    def read_log(_: None = Depends(operator), log: PostgresRulebookLogV1 = Depends(store)) -> RulebookLogView:
        books = sorted(call(log.books), key=lambda versions: versions[0].recorded_at, reverse=True)
        return RulebookLogView(rulebooks=[RulebookView(rulebook_id=book[0].item_id, versions=[_view(row) for row in book]) for book in books])

    @router.post("/prop-firm/rulebooks", response_model=RulebookVersionView)
    def save(request: SaveRulebookRequest, subject: str = Depends(writer), log: PostgresRulebookLogV1 = Depends(store)) -> RulebookVersionView:
        content = read(request, subject)
        return _view(call(lambda: log.record(content, idempotency_key=request.idempotency_key, actor=subject)))

    @router.post("/prop-firm/rulebooks/{rulebook_id}/revisions", response_model=RulebookVersionView)
    def change(rulebook_id: UUID, request: ChangeRulebookRequest, subject: str = Depends(writer),
               log: PostgresRulebookLogV1 = Depends(store)) -> RulebookVersionView:
        content = read(request, subject)
        return _view(call(lambda: log.record(content, idempotency_key=request.idempotency_key, actor=subject, item_id=rulebook_id,
                                             expected_revision=request.expected_revision)))

    @router.post("/prop-firm/rulebooks/{rulebook_id}/void", response_model=RulebookRemovedView)
    def remove(rulebook_id: UUID, request: RemoveRulebookRequest, subject: str = Depends(writer),
               log: PostgresRulebookLogV1 = Depends(store)) -> RulebookRemovedView:
        row = call(lambda: log.void(rulebook_id, expected_revision=request.expected_revision, reason=request.reason,
                                    idempotency_key=request.idempotency_key, actor=subject))
        return RulebookRemovedView(rulebook_id=row.item_id, revision=row.revision, status=row.status)

    return router


__all__ = [
    "MAX_CHARACTERS",
    "MAX_RULEBOOKS",
    "RULEBOOK_LOG_VERSION",
    "VERSIONS_SHOWN",
    "PostgresRulebookLogV1",
    "RulebookContent",
    "rulebook_content_v1",
    "rulebook_log_router_v1",
]
