"""Price levels the operator wants to be told about, checked against the recorded daily closes.

An alert says "tell me when this share closes at 150". It waits for a close at or above the level when the newest close was
below it, and for a close at or below it otherwise. Only the level is stored, with the day of the newest close at that time
(``basis_day``); the prices stay in their licensed store and are read again for every check, which starts after that day.

Nothing is sent, scheduled or marked as fired. The same records always give the same answer, so a restart neither repeats nor
loses an alert: it stays reached, with the first day that reached it, until the operator removes it. A split converts the
level like the prices. What could not be checked is said, never read as "not reached". An alert is a reminder and drives no
signal and no order.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Annotated, Any, Final, Literal, Self
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .daily_summary_v1 import AttentionView
from .nyse_calendar_v1 import nyse_sessions_v1
from .persistence import PersistenceError, PostgresDatabase
from .security import data_steward_operator, protected_operator
from .share_price_chart_v1 import SharePriceChartView, share_price_chart_v1
from .share_prices_v1 import (
    SharePriceSetV1,
    SharePriceShelfV1,
    SharePricesUnavailable,
)

PRICE_ALERTS_VERSION_V1: Final = "personal-price-alerts-v1"
MAX_ALERTS_V1: Final = 50
_LOCK: Final = "personal_price_alert_events"
_STEP: Final = Decimal("1E-8")
Direction = Literal["ABOVE", "BELOW"]


class PriceAlertError(ValueError):
    """A refused change. Nothing was written."""


@dataclass(frozen=True, slots=True)
class PriceAlertV1:
    alert_id: UUID
    instrument_id: str
    symbol: str
    venue: str
    direction: Direction
    level: Decimal
    currency: str
    basis_day: date
    recorded_at: datetime


class PriceAlertView(BaseModel):
    alert_id: UUID
    instrument_id: str
    symbol: str
    direction: Direction
    #: As typed, and after the splits since then.
    level: str
    level_now: str | None = None
    currency: str
    set_at: datetime
    state: Literal["WAITING", "REACHED", "NOT_CHECKED"]
    #: Why it could not be checked.
    reason: str | None = None
    #: The first close that reached the level, and when that session ended.
    reached_day: date | None = None
    reached_close: str | None = None
    reached_at: datetime | None = None
    last_close: str | None = None
    #: The day of the newest close that was looked at.
    checked_until: date | None = None
    #: Trading days since the alert was set that have no recorded price; the level may have been reached on one of them.
    days_without_price: int = 0


def _text(value: Decimal) -> str:
    text = format(value.quantize(_STEP, rounding=ROUND_HALF_EVEN), "f")
    return text.rstrip("0").rstrip(".")


def _chart(prices: SharePriceSetV1, instrument_id: str, symbol: str, venue: str, as_of: datetime) -> SharePriceChartView:
    return share_price_chart_v1(prices, instrument_id=instrument_id, symbol=symbol, venue=venue, as_of=as_of)


def check_price_alert_v1(alert: PriceAlertV1, prices: SharePriceSetV1 | str, *, as_of: datetime) -> PriceAlertView:
    """``prices`` is the reason in words of the store when it could not be read."""
    view = PriceAlertView(
        alert_id=alert.alert_id, instrument_id=alert.instrument_id, symbol=alert.symbol, direction=alert.direction, level=_text(alert.level),
        currency=alert.currency, set_at=alert.recorded_at, state="NOT_CHECKED")
    if isinstance(prices, str):
        return view.model_copy(update={"reason": prices})
    chart = _chart(prices, alert.instrument_id, alert.symbol, alert.venue, as_of)
    if chart.state != "AVAILABLE":
        return view.model_copy(update={"reason": chart.reason})
    if chart.currency != alert.currency:
        return view.model_copy(update={"reason": "CURRENCY_OF_THE_PRICES_CHANGED"})
    if chart.bars[0].day > alert.basis_day:
        return view.model_copy(update={"reason": "PRICE_RECORD_STARTS_AFTER_THE_ALERT"})
    with localcontext(prec=50):
        level = alert.level
        for split in chart.splits:
            if split.day > alert.basis_day:
                level /= Decimal(split.ratio)
        level = level.quantize(_STEP, rounding=ROUND_HALF_EVEN)
    newest = chart.bars[-1]
    found: dict[str, Any] = {
        "state": "WAITING", "level_now": _text(level), "last_close": newest.close, "checked_until": newest.day,
        "days_without_price": sum(day > alert.basis_day for day in chart.missing)}
    for bar in chart.bars:
        close = Decimal(bar.close)
        if bar.day > alert.basis_day and (close >= level if alert.direction == "ABOVE" else close <= level):
            closed = next(end for opened, end in nyse_sessions_v1(alert.basis_day, newest.day).sessions if opened.date() == bar.day)
            found |= {"state": "REACHED", "reached_day": bar.day, "reached_close": bar.close, "reached_at": closed.astimezone(UTC)}
            break
    return view.model_copy(update=found)


def read_open_price_alerts_v1(cursor: Any) -> list[PriceAlertV1]:
    """Alerts that were set and not removed, the newest first."""
    cursor.execute(
        "SELECT a.alert_id,a.instrument_id,p.canonical_symbol,p.venue,a.direction,a.level,a.currency,a.basis_day,a.recorded_at"
        " FROM personal_price_alert_events a JOIN professional_instruments p ON p.instrument_id=a.instrument_id"
        " WHERE a.action='SET' AND NOT EXISTS (SELECT 1 FROM personal_price_alert_events r WHERE r.alert_id=a.alert_id AND r.action='REMOVED')"
        " ORDER BY a.sequence DESC")
    return [PriceAlertV1(*row) for row in cursor.fetchall()]


def read_prices_v1(shelf: SharePriceShelfV1 | None) -> SharePriceSetV1 | str:
    if shelf is None:
        return "SHARE_PRICES_NOT_CONNECTED"
    try:
        return shelf.read()
    except SharePricesUnavailable as error:
        return error.code


def price_attention_v1(alerts: Iterable[PriceAlertV1], prices: SharePriceSetV1 | str, *, now: datetime) -> list[AttentionView]:
    """Reached alerts as entries of the daily summary, and one entry for all that could not be checked."""
    views = [check_price_alert_v1(alert, prices, as_of=now) for alert in alerts]
    entries = [
        AttentionView(
            key=f"PRICE_REACHED:{view.alert_id}", kind="PRICE_REACHED", subject=f"{view.symbol} {view.direction} {view.level_now} {view.currency} {view.reached_close}",
            severity="WARNING", since=view.reached_at, count=1, evidence_table="personal_price_alert_events", evidence_id=str(view.alert_id))
        for view in views if view.reached_at is not None]
    unchecked = [view for view in views if view.state == "NOT_CHECKED"]
    if unchecked:
        entries.append(AttentionView(
            key="PRICE_ALERTS_NOT_CHECKED", kind="PRICE_ALERTS_NOT_CHECKED", subject=" ".join(sorted({view.symbol for view in unchecked})), severity="WARNING",
            since=min(view.set_at for view in unchecked), count=len(unchecked), evidence_table="personal_price_alert_events", evidence_id=str(unchecked[0].alert_id)))
    return entries


class PostgresPriceAlertsV1:
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        self._dsn = database.dsn
        self._clock = clock or (lambda: datetime.now(UTC))
        self._shelf: SharePriceShelfV1 | None = None

    def use_share_prices(self, shelf: SharePriceShelfV1) -> None:
        self._shelf = shelf

    @contextmanager
    def _session(self) -> Iterator[Any]:
        """One transaction on its own connection: the shared one cannot serve concurrent requests."""
        database = PostgresDatabase(self._dsn)
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                yield cursor
        finally:
            database.close()

    def alerts(self) -> list[PriceAlertView]:
        with self._session() as cursor:
            found = read_open_price_alerts_v1(cursor)
        prices, now = read_prices_v1(self._shelf) if found else "", self._clock()
        return [check_price_alert_v1(alert, prices, as_of=now) for alert in found]

    def set(self, alert_id: UUID, instrument_id: str, level: Decimal, *, actor: str) -> None:
        """Set one alert. The id comes from the caller, so that a repeated request writes nothing."""
        prices, now = read_prices_v1(self._shelf), self._clock()
        with self._session() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (_LOCK,))
            cursor.execute("SELECT instrument_id,level FROM personal_price_alert_events WHERE alert_id=%s AND action='SET'", (alert_id,))
            if (known := cursor.fetchone()) is not None:
                if (str(known[0]), known[1]) != (instrument_id, level):
                    raise PriceAlertError("alert_id_belongs_to_another_alert")
                return
            cursor.execute("SELECT canonical_symbol,venue FROM professional_instruments WHERE instrument_id=%s", (instrument_id,))
            if (row := cursor.fetchone()) is None:
                raise PriceAlertError("instrument_not_in_instrument_master")
            if isinstance(prices, str):
                raise PriceAlertError(prices.lower())
            chart = _chart(prices, instrument_id, str(row[0]), str(row[1]), now)
            if chart.state != "AVAILABLE":
                raise PriceAlertError(str(chart.reason).lower())
            newest = chart.bars[-1]
            if Decimal(newest.close) == level:
                raise PriceAlertError("level_is_the_last_close")
            if len(read_open_price_alerts_v1(cursor)) >= MAX_ALERTS_V1:
                raise PriceAlertError("too_many_price_alerts")
            cursor.execute(
                "INSERT INTO personal_price_alert_events (event_id,alert_id,action,instrument_id,direction,level,currency,basis_day,recorded_by,recorded_at)"
                " VALUES (%s,%s,'SET',%s,%s,%s,%s,%s,%s,%s)",
                (uuid4(), alert_id, instrument_id, "ABOVE" if level > Decimal(newest.close) else "BELOW", level, chart.currency, newest.day, actor, now))

    def remove(self, alert_id: UUID, *, actor: str) -> None:
        with self._session() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (_LOCK,))
            cursor.execute("SELECT action,instrument_id FROM personal_price_alert_events WHERE alert_id=%s", (alert_id,))
            events = {str(row[0]): str(row[1]) for row in cursor.fetchall()}
            if not events:
                raise PriceAlertError("price_alert_not_found")
            if "REMOVED" not in events:
                cursor.execute(
                    "INSERT INTO personal_price_alert_events (event_id,alert_id,action,instrument_id,recorded_by,recorded_at) VALUES (%s,%s,'REMOVED',%s,%s,%s)",
                    (uuid4(), alert_id, events["SET"], actor, self._clock()))


class PriceAlertsView(BaseModel):
    version: str = PRICE_ALERTS_VERSION_V1
    maximum: int = MAX_ALERTS_V1
    alerts: list[PriceAlertView]


class PriceAlertRequest(BaseModel):
    """The wanted result: the alert is active with this level, or it is not active."""

    model_config = ConfigDict(extra="forbid")

    alert_id: UUID
    active: Annotated[bool, Field(strict=True)]
    instrument_id: Annotated[str, StringConstraints(min_length=1, max_length=240)] | None = None
    level: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,11}(\.[0-9]{1,8})?$")] | None = None

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if self.active != (self.instrument_id is not None) or self.active != (self.level is not None):
            raise ValueError("an active alert needs an instrument and a level, a removed one neither")
        if self.level is not None and Decimal(self.level) == 0:
            raise ValueError("the level must be above zero")
        return self


personal_price_alerts_router = APIRouter()


def _store(request: Request) -> PostgresPriceAlertsV1:
    store = request.app.state.personal_price_alerts
    if store is None:
        raise HTTPException(status_code=503, detail="Price alerts unavailable.")
    return store


def _answer(store: PostgresPriceAlertsV1, change: Callable[[], None] | None = None) -> PriceAlertsView:
    try:
        if change is not None:
            change()
        return PriceAlertsView(alerts=store.alerts())
    except PriceAlertError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail="Price alerts unavailable.") from error


@personal_price_alerts_router.get("/personal-price-alerts", response_model=PriceAlertsView)
def read_price_alerts(_: None = Depends(protected_operator), store: PostgresPriceAlertsV1 = Depends(_store)) -> PriceAlertsView:
    return _answer(store)


@personal_price_alerts_router.post("/personal-price-alerts", response_model=PriceAlertsView)
def change_price_alert(
    request: PriceAlertRequest, subject: str = Depends(data_steward_operator), store: PostgresPriceAlertsV1 = Depends(_store),
) -> PriceAlertsView:
    if request.instrument_id is None or request.level is None:
        return _answer(store, lambda: store.remove(request.alert_id, actor=subject))
    instrument_id, level = request.instrument_id, Decimal(request.level)
    return _answer(store, lambda: store.set(request.alert_id, instrument_id, level, actor=subject))


__all__ = ["MAX_ALERTS_V1", "PRICE_ALERTS_VERSION_V1", "PostgresPriceAlertsV1", "PriceAlertError", "PriceAlertV1", "PriceAlertView",
           "check_price_alert_v1", "personal_price_alerts_router", "price_attention_v1", "read_open_price_alerts_v1", "read_prices_v1"]
