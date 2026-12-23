"""The operator's saved screens: named screener conditions, kept in PostgreSQL.

A saved screen holds what was asked (search text, type, conditions, sort and columns), never what was found: opening it
reads the figures of that moment. The as-of day and the comparison are not part of it.

Every change is an append-only event and the last event of a name decides what is saved. Upper and lower case make no
difference in a name. Saving under a used name is refused unless the request says that it replaces, and repeating a
request writes nothing. Writers are serialised by one advisory lock, which keeps :data:`MAX_SAVED` exact.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Final, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PersistenceError, PostgresDatabase
from .research_screener_v1 import MAX_FILTERS, metric_catalogue_v1, parse_filters_v1, parse_sort_v1
from .security import data_steward_operator, protected_operator

MAX_SAVED: Final = 30
_LOCK: Final = "personal_saved_screen_events"
_COLUMNS: Final = frozenset({"key"} | {metric["group"] for metric in metric_catalogue_v1()})
#: ``metric:operator:value`` with a plain decimal, as the screener page writes it.
_FILTER: Final = re.compile(r"[a-z_]{1,48}:[a-z]{2,3}:-?[0-9]{1,15}(\.[0-9]{1,12})?")


class SavedScreenError(ValueError):
    """A refused change. The saved screens are unchanged."""


class SavedScreenNameInUse(SavedScreenError):
    """Another screen has this name and the request did not say that it replaces."""


class ScreenV1(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query: str = Field(default="", max_length=160)
    asset_class: Literal["", "EQUITY", "ETF"] = ""
    filters: list[str] = Field(default_factory=list, max_length=MAX_FILTERS)
    sort: str = Field(default="symbol:asc", max_length=80)
    columns: str = Field(default="key", max_length=40)


class SavedScreenView(BaseModel):
    name: str
    screen: ScreenV1
    saved_at: datetime


class SavedScreensView(BaseModel):
    screens: list[SavedScreenView]
    maximum: int = MAX_SAVED


def checked_screen_v1(screen: ScreenV1) -> ScreenV1:
    """The same screen in its one stored form. Refuses what the screener would refuse, and a screen without a choice."""
    if any(_FILTER.fullmatch(text) is None for text in screen.filters):
        raise SavedScreenError("screener_filter_must_be_metric_operator_value")
    try:
        filters = list(dict.fromkeys(item.text for item in parse_filters_v1(screen.filters)))
        sort = parse_sort_v1(screen.sort)
    except ValueError as error:
        raise SavedScreenError(str(error)) from error
    if screen.columns not in _COLUMNS:
        raise SavedScreenError("screener_columns_unknown")
    checked = ScreenV1(query=screen.query.strip(), asset_class=screen.asset_class, filters=filters,
                       sort=f"{sort.key}:{sort.direction}", columns=screen.columns)
    if checked == ScreenV1():
        raise SavedScreenError("screen_is_empty")
    return checked


def _name(text: str) -> tuple[str, str]:
    """The shown name and the key that makes it unique."""
    name = " ".join(text.split())
    if not name or len(name) > 60 or not name.isprintable():
        raise SavedScreenError("screen_name_invalid")
    return name, name.casefold()


class PostgresPersonalSavedScreensV1:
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
    def _saved(cursor: Any) -> dict[str, SavedScreenView]:
        """What is saved now, by name key, in the order of the names."""
        cursor.execute(
            "SELECT name_key, name, screen, recorded_at FROM (SELECT DISTINCT ON (name_key) name_key, name, action, screen,"
            " recorded_at FROM personal_saved_screen_events ORDER BY name_key, sequence DESC) latest WHERE action='SAVED'")
        rows = sorted(cursor.fetchall(), key=lambda row: str(row[0]))
        return {str(row[0]): SavedScreenView(name=row[1], screen=ScreenV1(**row[2]), saved_at=row[3]) for row in rows}

    def screens(self) -> list[SavedScreenView]:
        with self._session() as cursor:
            return list(self._saved(cursor).values())

    def save(self, name: str, screen: ScreenV1, *, replace: bool, actor: str) -> list[SavedScreenView]:
        shown, key = _name(name)
        checked = checked_screen_v1(screen)
        with self._session() as cursor:
            saved = self._lock(cursor)
            old = saved.get(key)
            if old is not None and (old.name, old.screen) == (shown, checked):
                return list(saved.values())
            if old is not None and not replace:
                raise SavedScreenNameInUse("screen_name_in_use")
            if old is None and len(saved) >= MAX_SAVED:
                raise SavedScreenError("saved_screens_are_full")
            self._write(cursor, key, shown, "SAVED", checked, actor)
            return list(self._saved(cursor).values())

    def remove(self, name: str, *, actor: str) -> list[SavedScreenView]:
        _, key = _name(name)
        with self._session() as cursor:
            saved = self._lock(cursor)
            if key in saved:
                self._write(cursor, key, saved[key].name, "REMOVED", None, actor)
            return [screen for item, screen in saved.items() if item != key]

    def _lock(self, cursor: Any) -> dict[str, SavedScreenView]:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (_LOCK,))
        return self._saved(cursor)

    def _write(self, cursor: Any, key: str, name: str, action: str, screen: ScreenV1 | None, actor: str) -> None:
        cursor.execute(
            "INSERT INTO personal_saved_screen_events (event_id, name_key, name, action, screen, recorded_by, recorded_at)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (uuid4(), key, name, action, None if screen is None else Jsonb(screen.model_dump()), actor, self._clock()))


class SaveScreenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(max_length=200)
    screen: ScreenV1
    replace: bool


class RemoveScreenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(max_length=200)


personal_saved_screens_router = APIRouter()


def _store(request: Request) -> PostgresPersonalSavedScreensV1:
    store = request.app.state.personal_saved_screens
    if store is None:
        raise HTTPException(status_code=503, detail="Saved screens unavailable.")
    return store


def _call(action: Callable[[], list[SavedScreenView]]) -> SavedScreensView:
    try:
        return SavedScreensView(screens=action())
    except SavedScreenNameInUse as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SavedScreenError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail="Saved screens unavailable.") from error


@personal_saved_screens_router.get("/personal-saved-screens", response_model=SavedScreensView)
def read_saved_screens(
    _: None = Depends(protected_operator), store: PostgresPersonalSavedScreensV1 = Depends(_store),
) -> SavedScreensView:
    return _call(store.screens)


@personal_saved_screens_router.post("/personal-saved-screens", response_model=SavedScreensView)
def save_screen(
    request: SaveScreenRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalSavedScreensV1 = Depends(_store),
) -> SavedScreensView:
    return _call(lambda: store.save(request.name, request.screen, replace=request.replace, actor=subject))


@personal_saved_screens_router.post("/personal-saved-screens/remove", response_model=SavedScreensView)
def remove_screen(
    request: RemoveScreenRequest, subject: str = Depends(data_steward_operator),
    store: PostgresPersonalSavedScreensV1 = Depends(_store),
) -> SavedScreensView:
    return _call(lambda: store.remove(request.name, actor=subject))
