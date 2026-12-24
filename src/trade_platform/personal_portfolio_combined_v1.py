"""All personal portfolios added up in one currency, with exchange rates the operator typed.

Every portfolio stays in its own currency: its ledger, cost basis and profit are never converted. Only its total value
is, and only here.

* **Rate.** ``rate`` is the price of one unit of ``currency`` in ``quote_currency`` on ``as_of``, with a note that says
  where it was read. It is ``USER_PROVIDED_UNVERIFIED`` like a typed price. The newest day wins; for one day the last
  one recorded wins, which is how a wrong rate is corrected.
* **Direction.** A rate is used as typed or, for the opposite pair, by division. A rate is never derived through a
  third currency.
* **Missing evidence blocks the sum.** A portfolio without a complete value or without a rate leaves the total
  ``None`` with a reason; the other portfolios are still shown. A value of exactly zero needs no rate.
* **No profit in the common currency.** It would need the rate of every day on which money was paid in or out, and
  those are not recorded.
* **Dates are stated, not judged.** The result names the oldest and newest day among the prices and rates it used.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Any, Final
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PersistenceError, PostgresDatabase
from .personal_portfolio_ledger_v1 import (
    USER_PROVIDED_UNVERIFIED,
    LedgerError,
    canonical,
    quantize,
    validate_currency,
)
from .personal_portfolio_store_v1 import (
    PersonalPortfolioValueV1,
    PortfolioConflict,
    PostgresPersonalPortfolioStoreV1,
)
from .security import data_steward_operator
from .share_prices_v1 import SharePriceShelfV1

COMBINED_VERSION: Final = "personal-portfolio-combined-v1"
MAX_SOURCE_NOTE: Final = 120
_ZERO: Final = Decimal(0)
_ARITH: Final = Context(prec=60, rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True, slots=True)
class ExchangeRateV1:
    rate_id: UUID
    sequence: int
    currency: str
    quote_currency: str
    rate: Decimal
    as_of: date
    source_note: str


@dataclass(frozen=True, slots=True)
class CombinedRowV1:
    portfolio: PersonalPortfolioValueV1
    rate: ExchangeRateV1 | None
    #: ``None`` with ``unavailable_reason`` when the value or the rate is missing.
    value: Decimal | None
    unavailable_reason: str | None
    weight: Decimal | None = None


@dataclass(frozen=True, slots=True)
class CombinedPortfoliosV1:
    currency: str
    rows: tuple[CombinedRowV1, ...]
    total_value: Decimal | None
    unavailable_reasons: tuple[str, ...]
    missing_rates: tuple[str, ...]
    oldest_day: date | None
    newest_day: date | None


def newest_rate_v1(rates: Sequence[ExchangeRateV1], currency: str, target: str) -> ExchangeRateV1 | None:
    """The newest recorded rate between the two currencies, in either direction."""
    pair = {currency, target}
    return max((r for r in rates if {r.currency, r.quote_currency} == pair), key=lambda r: (r.as_of, r.sequence), default=None)


def combine_portfolios_v1(
    portfolios: Sequence[PersonalPortfolioValueV1], rates: Sequence[ExchangeRateV1], target: str,
) -> CombinedPortfoliosV1:
    validate_currency(target)
    rows: list[CombinedRowV1] = []
    days: list[date] = []
    missing: set[str] = set()
    with localcontext(_ARITH):
        for item in portfolios:
            if item.total_value is None:
                rows.append(CombinedRowV1(item, None, None, "MISSING_USER_VALUATION"))
                continue
            rate = None
            value: Decimal | None = item.total_value
            if item.currency != target and item.total_value != _ZERO:
                rate = newest_rate_v1(rates, item.currency, target)
                if rate is None:
                    missing.add(item.currency)
                    rows.append(CombinedRowV1(item, None, None, f"MISSING_EXCHANGE_RATE:{item.currency}"))
                    continue
                value = quantize(item.total_value * rate.rate if rate.currency == item.currency else item.total_value / rate.rate)
                days.append(rate.as_of)
            days += item.price_days
            rows.append(CombinedRowV1(item, rate, value, None))
        reasons = tuple(sorted({row.unavailable_reason for row in rows if row.unavailable_reason is not None}))
        total = None if reasons or not rows else quantize(sum((row.value for row in rows if row.value is not None), _ZERO))
        if total is not None and total > _ZERO:
            rows = [CombinedRowV1(row.portfolio, row.rate, row.value, None, quantize((row.value or _ZERO) / total)) for row in rows]
    return CombinedPortfoliosV1(
        target, tuple(rows), total, reasons if rows else ("NO_PORTFOLIO",), tuple(sorted(missing)),
        min(days, default=None), max(days, default=None))


class PostgresCombinedPortfoliosV1:
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        self._dsn = database.dsn
        self._clock = clock or (lambda: datetime.now(UTC))
        self._portfolios = PostgresPersonalPortfolioStoreV1(database)

    def use_share_prices(self, shelf: SharePriceShelfV1) -> None:
        self._portfolios.use_share_prices(shelf)

    @contextmanager
    def _session(self, *, read_only: bool = False) -> Iterator[Any]:
        """One transaction on its own connection: the shared one cannot serve concurrent requests."""
        database = PostgresDatabase(self._dsn)
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                if read_only:  # every portfolio and rate from one snapshot
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                yield cursor
        finally:
            database.close()

    def record_rate(
        self, *, currency: str, quote_currency: str, rate: str, as_of: date, source_note: str, idempotency_key: str, actor: str,
    ) -> dict[str, Any]:
        validate_currency(currency)
        validate_currency(quote_currency)
        if currency == quote_currency:
            raise LedgerError("rate_needs_two_currencies")
        if as_of > self._clock().astimezone(UTC).date():
            raise LedgerError("rate_date_must_not_be_in_the_future")
        value = quantize(Decimal(rate))
        if value <= _ZERO:
            raise LedgerError("rate_must_be_positive")
        note, key = source_note.strip(), idempotency_key.strip()
        if not note:
            raise LedgerError("rate_source_required")
        if not key:
            raise LedgerError("idempotency_key_required")
        content_hash = hashlib.sha256(json.dumps({
            "kind": "personal_exchange_rate_v1", "currency": currency, "quote_currency": quote_currency,
            "rate": canonical(value), "as_of": as_of.isoformat(), "source": USER_PROVIDED_UNVERIFIED, "source_note": note,
        }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with self._session() as cursor:
            rate_id = uuid4()
            cursor.execute(
                "INSERT INTO personal_exchange_rates (rate_id, currency, quote_currency, rate, as_of, source, source_note,"
                " idempotency_key, content_hash, recorded_by, recorded_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                " ON CONFLICT (idempotency_key) DO NOTHING RETURNING rate_id",
                (rate_id, currency, quote_currency, value, as_of, USER_PROVIDED_UNVERIFIED, note, key, content_hash, actor, self._clock()))
            if cursor.fetchone() is not None:
                return {"rate_id": str(rate_id), "replayed": False}
            cursor.execute("SELECT rate_id, content_hash FROM personal_exchange_rates WHERE idempotency_key=%s", (key,))
            existing = cursor.fetchone()
            if str(existing[1]) != content_hash:
                raise PortfolioConflict("idempotency_key_reused_with_different_content")
            return {"rate_id": str(existing[0]), "replayed": True}

    def combined(self, target: str) -> CombinedPortfoliosV1:
        validate_currency(target)
        with self._session(read_only=True) as cursor:
            portfolios = self._portfolios.values_in_transaction(cursor)
            cursor.execute(
                "SELECT DISTINCT ON (currency, quote_currency) rate_id, sequence, currency, quote_currency, rate, as_of, source_note"
                " FROM personal_exchange_rates WHERE %s IN (currency, quote_currency)"
                " ORDER BY currency, quote_currency, as_of DESC, sequence DESC", (target,))
            rates = [ExchangeRateV1(r[0], int(r[1]), str(r[2]), str(r[3]), r[4], r[5], r[6]) for r in cursor.fetchall()]
        return combine_portfolios_v1(portfolios, rates, target)


class RateView(BaseModel):
    rate_id: UUID
    currency: str
    quote_currency: str
    rate: str
    as_of: date
    source: str = USER_PROVIDED_UNVERIFIED
    source_note: str


class CombinedRowView(BaseModel):
    portfolio_id: UUID
    name: str
    currency: str
    own_value: str | None
    rate: RateView | None
    value: str | None
    weight: str | None
    unavailable_reason: str | None


class CombinedPortfoliosView(BaseModel):
    version: str = COMBINED_VERSION
    currency: str
    total_value: str | None
    unavailable_reasons: list[str]
    missing_rates: list[str]
    oldest_day: date | None
    newest_day: date | None
    rows: list[CombinedRowView]
    evidence_classification: str = USER_PROVIDED_UNVERIFIED


class ExchangeRateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str = Field(pattern=r"^[A-Z]{3}$")
    quote_currency: str = Field(pattern=r"^[A-Z]{3}$")
    #: Decimal text with at most 8 decimals: a longer rate is refused, never rounded.
    rate: str = Field(pattern=r"^\d{1,15}(\.\d{1,8})?$")
    as_of: date
    source_note: str = Field(min_length=1, max_length=MAX_SOURCE_NOTE)
    idempotency_key: str = Field(min_length=1, max_length=128)


personal_portfolio_combined_router = APIRouter()
_UNAVAILABLE: Final = "Personal portfolio authority unavailable."


def _store(request: Request) -> PostgresCombinedPortfoliosV1:
    store = request.app.state.personal_portfolio_combined
    if store is None:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE)
    return store


def _view(result: CombinedPortfoliosV1) -> CombinedPortfoliosView:
    return CombinedPortfoliosView(
        currency=result.currency, total_value=canonical(result.total_value), unavailable_reasons=list(result.unavailable_reasons),
        missing_rates=list(result.missing_rates), oldest_day=result.oldest_day, newest_day=result.newest_day,
        rows=[CombinedRowView(
            portfolio_id=row.portfolio.portfolio_id, name=row.portfolio.name, currency=row.portfolio.currency,
            own_value=canonical(row.portfolio.total_value), value=canonical(row.value), weight=canonical(row.weight),
            unavailable_reason=row.unavailable_reason,
            rate=None if row.rate is None else RateView(
                rate_id=row.rate.rate_id, currency=row.rate.currency, quote_currency=row.rate.quote_currency,
                rate=canonical(row.rate.rate) or "", as_of=row.rate.as_of, source_note=row.rate.source_note),
        ) for row in result.rows])


@personal_portfolio_combined_router.get("/personal-portfolios-combined", response_model=CombinedPortfoliosView)
def read_combined_portfolios(
    currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")], _: str = Depends(data_steward_operator),
    store: PostgresCombinedPortfoliosV1 = Depends(_store),
) -> CombinedPortfoliosView:
    try:
        return _view(store.combined(currency))
    except (LedgerError, PersistenceError) as error:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from error


@personal_portfolio_combined_router.post("/personal-exchange-rates", status_code=201)
def record_exchange_rate(
    request: ExchangeRateRequest, subject: str = Depends(data_steward_operator),
    store: PostgresCombinedPortfoliosV1 = Depends(_store),
) -> dict[str, Any]:
    try:
        return store.record_rate(**request.model_dump(), actor=subject)
    except PortfolioConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LedgerError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from error
