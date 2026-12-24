"""PostgreSQL authority for personal portfolios (research tracking only; append-only, idempotent, replay-validated).

Every write runs in one database transaction that first locks the portfolio row, so concurrent writers serialise.
A transaction, void or replacement is accepted only if replaying the *entire resulting active ledger* through
:mod:`personal_portfolio_ledger_v1` succeeds, so a backdated entry or a correction can never leave a later row
invalid (negative holding, negative cash, ...). Retrying a write with the same idempotency key and identical
content returns the original row; the same key with different content is a conflict. Rows are immutable at the
database level (migrations ``20261022_0070`` and ``20261024_0072``); a correction is a void row plus an optional linked replacement.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, ClassVar
from uuid import UUID, uuid4

from .persistence import PostgresDatabase
from .personal_portfolio_history_v1 import HistoryProblemV1, recorded_close_v1
from .personal_portfolio_ledger_v1 import (
    RECORDED_CLOSE,
    UNAVAILABLE_METRICS,
    USER_PROVIDED_UNVERIFIED,
    LedgerError,
    LedgerStateV1,
    LedgerTransactionV1,
    ManualValuationV1,
    PortfolioSnapshotV1,
    TransactionType,
    build_snapshot_v1,
    canonical,
    quantize,
    replay_ledger_v1,
    validate_currency,
    validate_transaction,
)
from .personal_portfolio_return_v1 import MoneyWeightedReturnV1, money_weighted_return_v1
from .share_prices_v1 import SharePriceShelfV1, SharePricesUnavailable

SCHEMA_VERSION = "personal-portfolio-v1"
ELIGIBLE_INSTRUMENT_TYPES = ("COMMON_STOCK", "ETF")
MAX_NAME = 120
MAX_NOTE = 500
MAX_KEY = 128
MAX_READ_ROWS = 5_000
MAX_PORTFOLIOS = 200


class PortfolioNotFound(LookupError):
    pass


class PortfolioConflict(LedgerError):
    """Idempotency key reused with different content."""


def _hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _key(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_KEY:
        raise LedgerError("idempotency_key_required")
    return value.strip()


def _text(value: str | None, limit: int, reason: str) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if len(text) > limit:
        raise LedgerError(reason)
    return text or None


def _dec(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise LedgerError("decimal_must_be_string_or_integer")  # floats are refused: binary rounding
    try:
        return Decimal(str(value))
    except ArithmeticError:
        raise LedgerError("decimal_invalid") from None


@dataclass(frozen=True, slots=True)
class TransactionInput:
    transaction_type: str
    trade_date: date
    instrument_id: str | None = None
    quantity: Decimal | str | None = None
    price: Decimal | str | None = None
    fee: Decimal | str | None = None
    amount: Decimal | str | None = None
    note: str | None = None
    split_new: int | None = None
    split_old: int | None = None


@dataclass(frozen=True, slots=True)
class PersonalPortfolioValueV1:
    """One portfolio's own total. ``total_value`` is ``None`` while an open position has no usable price."""

    portfolio_id: UUID
    name: str
    currency: str
    total_value: Decimal | None
    #: The days of the prices behind ``total_value``.
    price_days: tuple[date, ...]


class PostgresPersonalPortfolioStoreV1:
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        self._db = database
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._share_prices: SharePriceShelfV1 | None = None

    def use_share_prices(self, shelf: SharePriceShelfV1) -> None:
        """Value holdings at the newest recorded close wherever no newer price was typed. Read each time, never stored."""
        self._share_prices = shelf

    # ------------------------------------------------------------------ helpers
    @contextmanager
    def _session(self, *, read_only: bool = False) -> Iterator[Any]:
        """One transaction on a connection private to this call.

        The API serves requests on a thread pool and the process-wide ``PostgresDatabase`` holds a single psycopg
        connection, so interleaved transactions from concurrent requests would fail. A short-lived connection per
        operation isolates each call (row locks, not a Python lock, serialise writers on one portfolio).
        """
        database = PostgresDatabase(self._db.dsn)
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                if read_only:  # one consistent snapshot across every query of a read (writers commit atomically)
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                yield cursor
        finally:
            database.close()

    def _today(self) -> date:
        return self._clock().astimezone(timezone.utc).date()

    def _lock(self, cursor: Any, portfolio_id: UUID) -> tuple[str, str]:
        cursor.execute(
            "SELECT name, base_currency FROM personal_portfolios WHERE portfolio_id=%s FOR UPDATE", (portfolio_id,))
        row = cursor.fetchone()
        if row is None:
            raise PortfolioNotFound("portfolio_not_found")
        return str(row[0]), str(row[1])

    def _active_transactions(self, cursor: Any, portfolio_id: UUID) -> list[LedgerTransactionV1]:
        cursor.execute(
            "SELECT t.transaction_id, t.sequence, t.transaction_type, t.trade_date, t.currency, t.instrument_id,"
            " t.quantity, t.price, t.fee, t.amount, t.split_new, t.split_old FROM personal_portfolio_transactions t"
            " LEFT JOIN personal_portfolio_transaction_voids v ON v.transaction_id=t.transaction_id"
            " WHERE t.portfolio_id=%s AND v.void_id IS NULL ORDER BY t.trade_date, t.sequence LIMIT %s",
            (portfolio_id, MAX_READ_ROWS + 1))
        rows = cursor.fetchall()
        if len(rows) > MAX_READ_ROWS:
            raise LedgerError("transaction_volume_exceeds_bound")
        return [LedgerTransactionV1(str(r[0]), int(r[1]), TransactionType(r[2]), r[3], str(r[4]), r[5], r[6], r[7],
                                    r[8], r[9], r[10], r[11]) for r in rows]

    def _instrument(self, cursor: Any, instrument_id: str, base_currency: str) -> tuple[str, str]:
        cursor.execute(
            "SELECT canonical_symbol, instrument_type, quote_currency FROM professional_instruments"
            " WHERE instrument_id=%s", (instrument_id,))
        row = cursor.fetchone()
        if row is None:
            raise LedgerError("instrument_not_in_instrument_master")
        if str(row[1]) not in ELIGIBLE_INSTRUMENT_TYPES:
            raise LedgerError("instrument_type_not_supported_long_only_equity_or_etf")
        if str(row[2]) != base_currency:
            raise LedgerError("instrument_currency_differs_from_base_currency_no_fx")
        return str(row[0]), str(row[1])

    def _build(self, cursor: Any, portfolio_id: UUID, transaction_id: UUID, tx: TransactionInput, base_currency: str,
               key: str, actor: str, corrects: UUID | None, now: datetime) -> tuple[LedgerTransactionV1, str, tuple]:
        try:
            ttype = TransactionType(tx.transaction_type)
        except ValueError:
            raise LedgerError("transaction_type_unsupported") from None
        if tx.trade_date > self._today():
            raise LedgerError("trade_date_must_not_be_in_the_future")
        fee = _dec(tx.fee)
        candidate = validate_transaction(
            LedgerTransactionV1(str(transaction_id), 0, ttype, tx.trade_date, base_currency, tx.instrument_id,
                                _dec(tx.quantity), _dec(tx.price), fee if fee is not None else Decimal(0), _dec(tx.amount),
                                tx.split_new, tx.split_old),
            base_currency)
        if candidate.instrument_id is not None:
            self._instrument(cursor, candidate.instrument_id, base_currency)
        note = _text(tx.note, MAX_NOTE, "note_too_long")
        content: dict[str, Any] = {
            "kind": "personal_portfolio_transaction_v1", "portfolio_id": str(portfolio_id),
            "type": ttype.value, "trade_date": tx.trade_date.isoformat(), "instrument_id": candidate.instrument_id,
            "quantity": canonical(candidate.quantity) if candidate.quantity is not None else None,
            "price": canonical(candidate.price) if candidate.price is not None else None,
            "fee": canonical(candidate.fee), "amount": canonical(candidate.amount) if candidate.amount is not None else None,
            "currency": base_currency, "corrects": str(corrects) if corrects else None, "note": note,
        }
        if ttype is TransactionType.SPLIT:  # only here: the hash of every other entry stays what it always was
            content |= {"split_new": candidate.split_new, "split_old": candidate.split_old}
        content_hash = _hash(content)
        return candidate, content_hash, (
            transaction_id, portfolio_id, ttype.value, tx.trade_date, candidate.instrument_id, candidate.quantity,
            candidate.price, candidate.fee, candidate.amount, base_currency, note, corrects, key, content_hash, actor, now,
            candidate.split_new, candidate.split_old)

    _INSERT_TX = (
        "INSERT INTO personal_portfolio_transactions (transaction_id, portfolio_id, transaction_type, trade_date,"
        " instrument_id, quantity, price, fee, amount, currency, note, corrects_transaction_id, idempotency_key,"
        " content_hash, recorded_by, recorded_at, split_new, split_old)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        " RETURNING sequence")

    _EXISTING_BY_KEY: ClassVar[dict[str, str]] = {
        "personal_portfolio_transactions":
            "SELECT transaction_id, content_hash FROM personal_portfolio_transactions WHERE portfolio_id=%s AND idempotency_key=%s",
        "personal_portfolio_transaction_voids":
            "SELECT void_id, transaction_id FROM personal_portfolio_transaction_voids WHERE portfolio_id=%s AND idempotency_key=%s",
        "personal_portfolio_valuations":
            "SELECT valuation_id, content_hash FROM personal_portfolio_valuations WHERE portfolio_id=%s AND idempotency_key=%s",
    }

    def _existing_by_key(self, cursor: Any, table: str, portfolio_id: UUID, key: str) -> Any:
        """(id, content_hash) -- for voids the second column is the voided transaction id -- or ``None``."""
        cursor.execute(self._EXISTING_BY_KEY[table], (portfolio_id, key))
        return cursor.fetchone()

    # ------------------------------------------------------------------ writes
    def create_portfolio(self, *, name: str, base_currency: str, idempotency_key: str, actor: str) -> dict[str, Any]:
        clean = _text(name, MAX_NAME, "name_too_long")
        if not clean:
            raise LedgerError("name_required")
        validate_currency(base_currency)
        key = _key(idempotency_key)
        content_hash = _hash({"kind": "personal_portfolio_v1", "name": clean, "base_currency": base_currency})
        with self._session() as cursor:
            cursor.execute("SELECT portfolio_id, content_hash FROM personal_portfolios WHERE idempotency_key=%s", (key,))
            existing = cursor.fetchone()
            if existing is not None:
                if str(existing[1]) != content_hash:
                    raise PortfolioConflict("idempotency_key_reused_with_different_content")
                return {**self._portfolio_row(cursor, UUID(str(existing[0]))), "replayed": True}
            portfolio_id = uuid4()
            cursor.execute(
                "INSERT INTO personal_portfolios (portfolio_id, name, base_currency, idempotency_key, content_hash,"
                " created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (portfolio_id, clean, base_currency, key, content_hash, actor, self._clock()))
            return {**self._portfolio_row(cursor, portfolio_id), "replayed": False}

    def record_transaction(self, portfolio_id: UUID, tx: TransactionInput, *, idempotency_key: str, actor: str) -> dict[str, Any]:
        key = _key(idempotency_key)
        with self._session() as cursor:
            _, base = self._lock(cursor, portfolio_id)
            tid = uuid4()
            candidate, content_hash, values = self._build(cursor, portfolio_id, tid, tx, base, key, actor, None, self._clock())
            existing = self._existing_by_key(cursor, "personal_portfolio_transactions", portfolio_id, key)
            if existing is not None:
                if str(existing[1]) != content_hash:
                    raise PortfolioConflict("idempotency_key_reused_with_different_content")
                return {"transaction_id": str(existing[0]), "replayed": True}
            before = self._active_transactions(cursor, portfolio_id)
            cursor.execute(self._INSERT_TX, values)
            sequence = int(cursor.fetchone()[0])
            replay_ledger_v1(base, [*before, replace(candidate, sequence=sequence)])  # raises (and rolls the insert back) if the ledger becomes invalid
            return {"transaction_id": str(tid), "sequence": sequence, "replayed": False}

    def correct_transaction(
        self, portfolio_id: UUID, transaction_id: UUID, *, reason: str, idempotency_key: str, actor: str,
        replacement: TransactionInput | None = None,
    ) -> dict[str, Any]:
        """Void a transaction (with a mandatory reason) and optionally record its linked replacement atomically."""
        key = _key(idempotency_key)
        why = _text(reason, MAX_NOTE, "reason_too_long")
        if not why:
            raise LedgerError("correction_reason_required")
        with self._session() as cursor:
            _, base = self._lock(cursor, portfolio_id)
            existing = self._existing_by_key(cursor, "personal_portfolio_transaction_voids", portfolio_id, key)
            if existing is not None:
                cursor.execute("SELECT transaction_id FROM personal_portfolio_transaction_voids WHERE void_id=%s", (existing[0],))
                if str(cursor.fetchone()[0]) != str(transaction_id):
                    raise PortfolioConflict("idempotency_key_reused_with_different_content")
                return {"void_id": str(existing[0]), "replayed": True}
            cursor.execute("SELECT 1 FROM personal_portfolio_transactions WHERE transaction_id=%s AND portfolio_id=%s",
                           (transaction_id, portfolio_id))
            if cursor.fetchone() is None:
                raise PortfolioNotFound("transaction_not_found")
            cursor.execute("SELECT 1 FROM personal_portfolio_transaction_voids WHERE transaction_id=%s", (transaction_id,))
            if cursor.fetchone() is not None:
                raise LedgerError("transaction_already_voided")
            now = self._clock()
            before = [t for t in self._active_transactions(cursor, portfolio_id) if t.transaction_id != str(transaction_id)]
            void_id = uuid4()
            cursor.execute(
                "INSERT INTO personal_portfolio_transaction_voids (void_id, portfolio_id, transaction_id, reason,"
                " idempotency_key, voided_by, voided_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (void_id, portfolio_id, transaction_id, why, key, actor, now))
            result: dict[str, Any] = {"void_id": str(void_id), "replayed": False, "replacement_transaction_id": None}
            if replacement is not None:
                new_id = uuid4()
                candidate, _, values = self._build(cursor, portfolio_id, new_id, replacement, base, f"{key}:replacement", actor,
                                           transaction_id, now)
                cursor.execute(self._INSERT_TX, values)
                sequence = int(cursor.fetchone()[0])
                before.append(replace(candidate, sequence=sequence))
                result["replacement_transaction_id"] = str(new_id)
            replay_ledger_v1(base, before)
            return result

    def record_valuation(
        self, portfolio_id: UUID, *, instrument_id: str, price: Decimal | str, as_of: date, note: str | None,
        idempotency_key: str, actor: str,
    ) -> dict[str, Any]:
        """Store a user-typed price. It is always ``USER_PROVIDED_UNVERIFIED``; there is no way to mark it verified."""
        key = _key(idempotency_key)
        if as_of > self._today():
            raise LedgerError("valuation_date_must_not_be_in_the_future")
        value = quantize(_dec(price))  # type: ignore[arg-type]
        if value <= 0:
            raise LedgerError("price_must_be_positive")
        with self._session() as cursor:
            _, base = self._lock(cursor, portfolio_id)
            self._instrument(cursor, instrument_id, base)
            content_hash = _hash({"kind": "personal_portfolio_valuation_v1", "portfolio_id": str(portfolio_id),
                                  "instrument_id": instrument_id, "price": canonical(value), "currency": base,
                                  "as_of": as_of.isoformat(), "source": USER_PROVIDED_UNVERIFIED})
            existing = self._existing_by_key(cursor, "personal_portfolio_valuations", portfolio_id, key)
            if existing is not None:
                if str(existing[1]) != content_hash:
                    raise PortfolioConflict("idempotency_key_reused_with_different_content")
                return {"valuation_id": str(existing[0]), "replayed": True}
            vid = uuid4()
            cursor.execute(
                "INSERT INTO personal_portfolio_valuations (valuation_id, portfolio_id, instrument_id, price, currency,"
                " as_of, source, note, idempotency_key, content_hash, recorded_by, recorded_at)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (vid, portfolio_id, instrument_id, value, base, as_of, USER_PROVIDED_UNVERIFIED,
                 _text(note, MAX_NOTE, "note_too_long"), key, content_hash, actor, self._clock()))
            return {"valuation_id": str(vid), "replayed": False}

    # ------------------------------------------------------------------ reads
    def _portfolio_row(self, cursor: Any, portfolio_id: UUID) -> dict[str, Any]:
        cursor.execute("SELECT portfolio_id, name, base_currency, created_by, created_at FROM personal_portfolios"
                       " WHERE portfolio_id=%s", (portfolio_id,))
        r = cursor.fetchone()
        if r is None:
            raise PortfolioNotFound("portfolio_not_found")
        return {"portfolio_id": str(r[0]), "name": r[1], "base_currency": str(r[2]), "created_by": r[3],
                "created_at": r[4].isoformat()}

    def list_portfolios(self) -> list[dict[str, Any]]:
        with self._session(read_only=True) as cursor:
            cursor.execute("SELECT portfolio_id FROM personal_portfolios ORDER BY created_at, portfolio_id LIMIT %s", (MAX_PORTFOLIOS,))
            return [self._portfolio_row(cursor, UUID(str(r[0]))) for r in cursor.fetchall()]

    def eligible_instruments(self, query: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        like = f"%{(query or '').strip().lower()}%"
        with self._session(read_only=True) as cursor:
            cursor.execute(
                "SELECT instrument_id, canonical_symbol, instrument_type, exchange_name, quote_currency"
                " FROM professional_instruments p WHERE instrument_type = ANY(%s) AND NOT EXISTS (SELECT 1 FROM"
                " professional_instrument_lifecycle_events e WHERE e.instrument_id=p.instrument_id AND e.status='DELISTED')"
                " AND (lower(canonical_symbol) LIKE %s OR lower(instrument_id) LIKE %s)"
                " ORDER BY canonical_symbol, instrument_id LIMIT %s",
                (list(ELIGIBLE_INSTRUMENT_TYPES), like, like, max(1, min(limit, 200))))
            return [{"instrument_id": r[0], "symbol": r[1], "instrument_type": r[2], "exchange": r[3],
                     "currency": str(r[4])} for r in cursor.fetchall()]

    @staticmethod
    def _latest_valuations(cursor: Any, portfolio_id: UUID) -> list[ManualValuationV1]:
        cursor.execute(
            "SELECT DISTINCT ON (instrument_id) instrument_id, price, currency, as_of, source, recorded_at"
            " FROM personal_portfolio_valuations WHERE portfolio_id=%s"
            " ORDER BY instrument_id, as_of DESC, recorded_at DESC", (portfolio_id,))
        return [ManualValuationV1(r[0], r[1], str(r[2]), r[3], r[4]) for r in cursor.fetchall()]

    def _valuations(self, cursor: Any, portfolio_id: UUID, active: Sequence[LedgerTransactionV1], state: LedgerStateV1,
                    ) -> tuple[list[ManualValuationV1], list[ManualValuationV1], dict[str, Any] | None]:
        """The prices to value with, the typed ones among them, and what the recorded source says. The newer day wins; on the same day the typed one."""
        typed = self._latest_valuations(cursor, portfolio_id)
        try:
            prices = self._share_prices.read() if self._share_prices is not None else None
        except SharePricesUnavailable:
            prices = None
        if prices is None:
            return typed, typed, None
        days = {v.instrument_id: v.as_of for v in typed}
        held = sorted(p.instrument_id for p in state.positions if p.quantity > 0)
        cursor.execute("SELECT instrument_id, canonical_symbol, venue FROM professional_instruments WHERE instrument_id=ANY(%s)", (held,))
        recorded, problems = [], []
        for instrument_id, symbol, venue in cursor.fetchall():
            known = prices.instrument(str(symbol), str(venue))
            if known is None or known.currency != state.base_currency:
                continue
            close = recorded_close_v1(instrument_id, active, known, prices.first, prices.last)
            if isinstance(close, HistoryProblemV1):
                problems.append({"code": close.code, "symbol": close.symbol, "day": close.day.isoformat() if close.day else None, "ratio": canonical(close.ratio)})
            elif close is not None and (instrument_id not in days or days[instrument_id] < prices.last):
                recorded.append(ManualValuationV1(instrument_id, close, known.currency, prices.last, RECORDED_CLOSE))
        source = {"provider": prices.provider, "invented": prices.invented, "last": prices.last.isoformat(), "problems": problems}
        used = {v.instrument_id for v in recorded}
        return [*(v for v in typed if v.instrument_id not in used), *recorded], typed, source

    def values_in_transaction(self, cursor: Any) -> list[PersonalPortfolioValueV1]:
        """Every portfolio's own total, from the same ledger replay as :meth:`view`. The caller owns the transaction."""
        cursor.execute("SELECT portfolio_id, name, base_currency FROM personal_portfolios"
                       " ORDER BY created_at, portfolio_id LIMIT %s", (MAX_PORTFOLIOS + 1,))
        rows = cursor.fetchall()
        if len(rows) > MAX_PORTFOLIOS:
            raise LedgerError("portfolio_count_exceeds_bound")
        values = []
        for portfolio_id, name, currency in rows:
            active = self._active_transactions(cursor, portfolio_id)
            state = replay_ledger_v1(str(currency), active)
            snapshot = build_snapshot_v1(state, self._valuations(cursor, portfolio_id, active, state)[0])
            values.append(PersonalPortfolioValueV1(
                portfolio_id, str(name), str(currency), snapshot.total_value,
                tuple(sorted({h.price_as_of for h in snapshot.holdings if h.price_as_of is not None}))))
        return values

    def _current(self, cursor: Any, portfolio_id: UUID) -> tuple[
        dict[str, Any], list[LedgerTransactionV1], LedgerStateV1, list[ManualValuationV1], dict[str, str], PortfolioSnapshotV1, dict[str, Any] | None,
    ]:
        portfolio = self._portfolio_row(cursor, portfolio_id)
        active = self._active_transactions(cursor, portfolio_id)
        state = replay_ledger_v1(portfolio["base_currency"], active)
        valuations, typed, recorded = self._valuations(cursor, portfolio_id, active, state)
        cursor.execute("SELECT instrument_id, canonical_symbol FROM professional_instruments WHERE instrument_id IN"
                       " (SELECT instrument_id FROM personal_portfolio_transactions WHERE portfolio_id=%s"
                       "  AND instrument_id IS NOT NULL)", (portfolio_id,))
        symbols = {str(r[0]): str(r[1]) for r in cursor.fetchall()}
        return portfolio, active, state, typed, symbols, build_snapshot_v1(state, valuations, labels=symbols), recorded

    def snapshot_with(self, portfolio_id: UUID, instrument_ids: Sequence[str]) -> tuple[PortfolioSnapshotV1, dict[str, str]]:
        """The current snapshot and the symbols of its instruments and of ``instrument_ids``, each checked as for a purchase."""
        with self._session(read_only=True) as cursor:
            portfolio, _, _, _, symbols, snapshot, _ = self._current(cursor, portfolio_id)
            for instrument_id in instrument_ids:
                symbols[instrument_id] = self._instrument(cursor, instrument_id, portfolio["base_currency"])[0]
            return snapshot, symbols

    def history_inputs(self, portfolio_id: UUID) -> tuple[str, list[LedgerTransactionV1], dict[str, tuple[str, str]]]:
        """Currency, active entries, and symbol and exchange of every instrument in them."""
        with self._session(read_only=True) as cursor:
            portfolio = self._portfolio_row(cursor, portfolio_id)
            active = self._active_transactions(cursor, portfolio_id)
            cursor.execute("SELECT instrument_id, canonical_symbol, venue FROM professional_instruments WHERE instrument_id=ANY(%s)",
                           (sorted({tx.instrument_id for tx in active if tx.instrument_id}),))
            return portfolio["base_currency"], active, {str(r[0]): (str(r[1]), str(r[2])) for r in cursor.fetchall()}

    def view(self, portfolio_id: UUID) -> dict[str, Any]:
        """Portfolio, derived snapshot, full transaction history (with void status) and valuation inputs."""
        with self._session(read_only=True) as cursor:
            portfolio, active, state, valuations, symbols, snapshot, recorded = self._current(cursor, portfolio_id)
            cursor.execute(
                "SELECT t.transaction_id, t.sequence, t.transaction_type, t.trade_date, t.instrument_id, t.quantity,"
                " t.price, t.fee, t.amount, t.currency, t.note, t.corrects_transaction_id, t.recorded_by, t.recorded_at,"
                " v.reason, v.voided_at, v.voided_by, t.split_new, t.split_old FROM personal_portfolio_transactions t"
                " LEFT JOIN personal_portfolio_transaction_voids v ON v.transaction_id=t.transaction_id"
                " WHERE t.portfolio_id=%s ORDER BY t.trade_date DESC, t.sequence DESC LIMIT %s",
                (portfolio_id, MAX_READ_ROWS))
            cash_after = dict(state.cash_after)
            history = []
            for r in cursor.fetchall():
                tid = str(r[0])
                history.append({
                    "transaction_id": tid, "sequence": int(r[1]), "transaction_type": r[2],
                    "trade_date": r[3].isoformat(), "instrument_id": r[4], "symbol": symbols.get(r[4]) if r[4] else None,
                    "quantity": canonical(r[5]) if r[5] is not None else None,
                    "price": canonical(r[6]) if r[6] is not None else None, "fee": canonical(r[7]),
                    "amount": canonical(r[8]) if r[8] is not None else None, "currency": str(r[9]), "note": r[10],
                    "corrects_transaction_id": str(r[11]) if r[11] else None, "recorded_by": r[12],
                    "recorded_at": r[13].isoformat(), "status": "VOIDED" if r[14] is not None else "ACTIVE",
                    "split_new": r[17], "split_old": r[18], "void_reason": r[14], "voided_at": r[15].isoformat() if r[15] else None, "voided_by": r[16],
                    "cash_after": canonical(cash_after[tid]) if tid in cash_after else None,
                })
            return {
                "schema_version": SCHEMA_VERSION, "portfolio": portfolio, "snapshot": _snapshot_json(snapshot, symbols),
                "money_weighted_return": _return_json(money_weighted_return_v1(active, snapshot)),
                "transactions": history, "manual_valuations": [
                    {"instrument_id": v.instrument_id, "symbol": symbols.get(v.instrument_id), "price": canonical(v.price),
                     "currency": v.currency, "as_of": v.as_of.isoformat(), "source": v.source} for v in valuations],
                "recorded_prices": recorded,
                "evidence_classification": "USER_RECORDED_NOT_BROKER_VERIFIED",
            }


def _return_json(r: MoneyWeightedReturnV1) -> dict[str, Any]:
    return {
        "period_return": canonical(r.period_return), "annual_return": canonical(r.annual_return),
        "unavailable_reason": r.unavailable_reason, "annual_unavailable_reason": r.annual_unavailable_reason,
        "start": r.start.isoformat() if r.start else None, "end": r.end.isoformat() if r.end else None, "days": r.days,
        "calculation_version": r.calculation_version,
    }


def _snapshot_json(s: PortfolioSnapshotV1, symbols: dict[str, str]) -> dict[str, Any]:
    def dec(value: Decimal | None) -> str | None:
        return None if value is None else canonical(value)

    raw = asdict(s)
    out: dict[str, Any] = {k: v for k, v in raw.items()
                           if k not in {"holdings", "allocation", "concentration", "unavailable_metrics"}}
    for key, value in list(out.items()):
        if isinstance(value, Decimal):
            out[key] = dec(value)
    out["unvalued_instruments"] = list(s.unvalued_instruments)
    out["prices_before_split"] = list(s.prices_before_split)
    out["holdings"] = [{
        "instrument_id": h.instrument_id, "symbol": symbols.get(h.instrument_id, h.instrument_id),
        "quantity": dec(h.quantity), "average_cost": dec(h.average_cost), "cost_basis": dec(h.cost_basis),
        "realized_pnl": dec(h.realized_pnl), "price": dec(h.price),
        "price_as_of": h.price_as_of.isoformat() if h.price_as_of else None, "price_source": h.price_source,
        "market_value": dec(h.market_value), "unrealized_pnl": dec(h.unrealized_pnl),
        "unrealized_pnl_pct": dec(h.unrealized_pnl_pct), "weight": dec(h.weight),
    } for h in s.holdings]
    out["allocation"] = None if s.allocation is None else [
        {"asset_id": a.asset_id, "label": a.label, "weight": dec(a.weight), "value": dec(a.value)} for a in s.allocation]
    out["concentration"] = None if s.concentration is None else {
        "herfindahl": dec(s.concentration.herfindahl), "effective_holdings": dec(s.concentration.effective_holdings),
        "top1_weight": dec(s.concentration.top1_weight), "top1_asset": s.concentration.top1_asset,
        "top3_weight": dec(s.concentration.top3_weight), "top5_weight": dec(s.concentration.top5_weight),
        "calculation_version": s.concentration.calculation_version, "input_hash": s.concentration.input_hash,
        "result_hash": s.concentration.result_hash}
    out["unavailable_metrics"] = [{"metric": m, "reason": r} for m, r in UNAVAILABLE_METRICS]
    return out
