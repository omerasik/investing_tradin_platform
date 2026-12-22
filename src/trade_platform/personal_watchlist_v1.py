"""The operator's personal watch list, kept in PostgreSQL so that it survives a new browser.

One list of bookmarked instruments. Every change is an append-only event and the last event of an instrument decides
whether it is on the list. A request states the wanted result ("watched" or not), so repeating it changes nothing and
writes nothing. Writers are serialised by one advisory lock, which keeps the bound of :data:`MAX_WATCHED` exact.

A bookmark is not the research watch list of owner decision OR-9 (:mod:`research_watchlist_v1`): it carries no
evidence and drives no alert, signal or order.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Final
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PersistenceError, PostgresDatabase
from .security import data_steward_operator, protected_operator

#: The screener reads at most this many instruments by id in one request.
MAX_WATCHED: Final = 25
_LOCK: Final = "personal_watchlist_events"


class WatchlistError(ValueError):
    """A refused change. The list is unchanged."""


class PostgresPersonalWatchlistV1:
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

    @staticmethod
    def _watched(cursor: Any) -> list[str]:
        """Ids on the list, the most recently added first."""
        cursor.execute(
            "SELECT instrument_id FROM (SELECT DISTINCT ON (instrument_id) instrument_id, action, sequence"
            " FROM personal_watchlist_events ORDER BY instrument_id, sequence DESC) latest"
            " WHERE action='ADDED' ORDER BY sequence DESC")
        return [str(row[0]) for row in cursor.fetchall()]

    def instrument_ids(self) -> list[str]:
        with self._session() as cursor:
            return self._watched(cursor)

    def set_watched(self, instrument_ids: Sequence[str], *, watched: bool, actor: str) -> list[str]:
        """Put every named instrument on the list, or take it off; all or nothing. Returns the resulting list."""
        wanted = list(dict.fromkeys(instrument_ids))
        with self._session() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (_LOCK,))
            current = set(self._watched(cursor))
            changed = [item for item in wanted if (item in current) != watched]
            if watched:
                cursor.execute(
                    "SELECT instrument_id FROM professional_instruments WHERE instrument_id = ANY(%s)", (changed,))
                if len(cursor.fetchall()) != len(changed):
                    raise WatchlistError("instrument_not_in_instrument_master")
                if len(current) + len(changed) > MAX_WATCHED:
                    raise WatchlistError("watchlist_is_full")
            now = self._clock()
            for item in changed:
                cursor.execute(
                    "INSERT INTO personal_watchlist_events (event_id, instrument_id, action, recorded_by, recorded_at)"
                    " VALUES (%s,%s,%s,%s,%s)", (uuid4(), item, "ADDED" if watched else "REMOVED", actor, now))
            return self._watched(cursor)


class WatchlistView(BaseModel):
    instrument_ids: list[str]
    maximum: int = MAX_WATCHED


class WatchlistChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    instrument_ids: list[str] = Field(min_length=1, max_length=MAX_WATCHED)
    watched: bool


personal_watchlist_router = APIRouter()


def _store(request: Request) -> PostgresPersonalWatchlistV1:
    store = request.app.state.personal_watchlist
    if store is None:
        raise HTTPException(status_code=503, detail="Personal watch list unavailable.")
    return store


def _call(action: Callable[[], list[str]]) -> WatchlistView:
    try:
        return WatchlistView(instrument_ids=action())
    except WatchlistError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail="Personal watch list unavailable.") from error


@personal_watchlist_router.get("/personal-watchlist", response_model=WatchlistView)
def read_watchlist(
    _: None = Depends(protected_operator), store: PostgresPersonalWatchlistV1 = Depends(_store),
) -> WatchlistView:
    return _call(store.instrument_ids)


@personal_watchlist_router.post("/personal-watchlist", response_model=WatchlistView)
def change_watchlist(
    request: WatchlistChangeRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalWatchlistV1 = Depends(_store),
) -> WatchlistView:
    return _call(lambda: store.set_watched(request.instrument_ids, watched=request.watched, actor=subject))
