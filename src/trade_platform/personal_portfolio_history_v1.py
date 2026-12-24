"""What a personal portfolio was worth on every session, and its time-weighted return. Pure, deterministic, ``Decimal``.

``RESEARCH_ONLY``. The entries are what the user typed; the closes come from the recorded share prices. The ledger of
``personal_portfolio_ledger_v1`` stays the only authority on cash and on what is allowed.

* **Value of a day.** Cash plus every holding at its close of that session, as traded. A holding without a close leaves the
  day without a value. Nothing is carried over from the day before.
* **Entries between sessions** (a weekend, a holiday) count from the next session on. Entries after the last recorded
  session are left out and counted.
* **Time-weighted return.** Each session's factor is ``(value + withdrawn) / (value before + paid in)``: money arrives before
  the session and leaves after it. The factors are multiplied, so the size and the time of deposits do not matter. That
  makes the figure comparable with a fund, and different from the return on the money paid in.
* **A day without a value** is bridged only when no money moved on it. Otherwise its part cannot be told apart, and there is
  no return.
* **Start.** The first entry; or the first session with a value when the entries began before the recorded prices.
* **Splits have to agree.** A split that the source knows for a holding and the ledger does not would halve the value on
  paper. It is refused by name, and so is a split that only the ledger knows.
* **Dividends** count when they were entered. The sum that the source lists for the holdings is shown next to the entered one,
  because a forgotten dividend makes the return look worse than it was.
"""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from .personal_portfolio_ledger_v1 import (
    LedgerError,
    LedgerTransactionV1,
    TransactionType,
    quantize,
    replay_ledger_v1,
)
from .personal_portfolio_return_v1 import DAYS_PER_YEAR

HISTORY_VERSION = "personal-portfolio-history-v1"

_ZERO = Decimal(0)
_ONE = Decimal(1)
_ARITH = Context(prec=50, rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True, slots=True)
class RecordedInstrumentV1:
    """What the source knows of one instrument, by session: closes as traded, new shares for one old, cash for one share."""

    symbol: str
    currency: str
    closes: Mapping[date, Decimal]
    splits: Mapping[date, Decimal]
    dividends: Mapping[date, Decimal]


@dataclass(frozen=True, slots=True)
class HistoryProblemV1:
    code: str
    symbol: str | None = None
    day: date | None = None
    ratio: Decimal | None = None


@dataclass(frozen=True, slots=True)
class HistoryDayV1:
    day: date
    value: Decimal | None
    growth: Decimal | None  # of one unit of money since the start, whatever was paid in or out


@dataclass(frozen=True, slots=True)
class PortfolioHistoryV1:
    days: tuple[HistoryDayV1, ...]
    #: The day from which the return counts, and whether it began with the first entry rather than with a value.
    start: date | None
    from_first_entry: bool
    end: date | None
    period_return: Decimal | None
    annual_return: Decimal | None
    deepest_fall: Decimal | None  # largest part lost since an earlier high of ``growth``, as a positive number
    problem: HistoryProblemV1 | None
    entries_after_the_end: int
    dividends_entered: Decimal
    dividends_listed: Decimal
    calculation_version: str = HISTORY_VERSION


def _refused(problem: HistoryProblemV1, *, later: int = 0) -> PortfolioHistoryV1:
    return PortfolioHistoryV1((), None, False, None, None, None, None, problem, later, _ZERO, _ZERO)


def portfolio_history_v1(currency: str, transactions: Sequence[LedgerTransactionV1], sessions: Sequence[date],
                         instruments: Mapping[str, RecordedInstrumentV1], *, symbols: Mapping[str, str]) -> PortfolioHistoryV1:
    """``sessions`` are the days the source covers. ``symbols`` names instruments that it does not know."""
    ordered = sorted(transactions, key=lambda t: (t.trade_date, t.transaction_type is not TransactionType.SPLIT, t.sequence))
    if not ordered:
        return _refused(HistoryProblemV1("NO_ENTRIES"))
    if not sessions:
        return _refused(HistoryProblemV1("NO_SESSIONS"))
    state = replay_ledger_v1(currency, ordered)
    cash_after = dict(state.cash_after)
    by_session: dict[int, list[LedgerTransactionV1]] = {}
    for tx in ordered:
        by_session.setdefault(bisect_left(sessions, tx.trade_date), []).append(tx)
    later = len(by_session.pop(len(sessions), []))
    if not by_session:
        return _refused(HistoryProblemV1("ENTRIES_AFTER_THE_LAST_SESSION"), later=later)
    from_first_entry = ordered[0].trade_date >= sessions[0]

    held: dict[str, Decimal] = {}
    cash = entered = listed = _ZERO
    rows: list[tuple[date, Decimal | None, Decimal, Decimal, str | None]] = []
    with localcontext(_ARITH):
        for index in range(min(by_session), len(sessions)):
            day, paid_in, taken_out = sessions[index], _ZERO, _ZERO
            entries = by_session.get(index, [])
            covered = index > 0 or from_first_entry
            for same_day in (False, True):
                today = [tx for tx in entries if (tx.trade_date == day) is same_day]
                if same_day or covered:
                    problem = _splits_differ(day, today, held if same_day else {}, instruments, symbols)
                    if problem is not None:
                        return _refused(problem, later=later)
                if same_day:
                    entitled = {key: quantity * known.splits.get(day, _ONE) for key, quantity in held.items()
                                if (known := instruments.get(key)) is not None and known.currency == currency}
                for tx in today:
                    if tx.transaction_type is TransactionType.DEPOSIT:
                        paid_in += quantize(tx.amount or _ZERO)
                    elif tx.transaction_type is TransactionType.WITHDRAWAL:
                        taken_out += quantize(tx.amount or _ZERO)
                    elif tx.transaction_type is TransactionType.DIVIDEND and covered:
                        entered += quantize(tx.amount or _ZERO)
                    _hold(held, tx)
                    cash = cash_after[tx.transaction_id]
            if covered:
                listed += sum((quantize(quantity * instruments[key].dividends.get(day, _ZERO)) for key, quantity in entitled.items()), _ZERO)
            value, missing = cash, None
            for instrument_id, quantity in held.items():
                known = instruments.get(instrument_id)
                if quantity == _ZERO:
                    continue
                close = known.closes.get(day) if known is not None and known.currency == currency else None
                if close is None:
                    missing = missing or symbols.get(instrument_id, instrument_id)
                    continue
                value = quantize(value + quantize(quantity * close))
            rows.append((day, None if missing else value, paid_in, taken_out, missing))
        if not later and held != {p.instrument_id: p.quantity for p in state.positions}:
            raise LedgerError("history_differs_from_the_ledger")
        return _measured(rows, from_first_entry, later, entered, listed)


def recorded_close_v1(instrument_id: str, transactions: Sequence[LedgerTransactionV1], known: RecordedInstrumentV1,
                      first: date, last: date) -> Decimal | HistoryProblemV1 | None:
    """The close of ``last`` for what the ledger holds of one instrument; None when that day has no price.

    A split between ``first`` and ``last`` that only one side knows is returned as the problem: the quantity and the close
    would not belong together."""
    mine = sorted((t for t in transactions if t.instrument_id == instrument_id),
                  key=lambda t: (t.trade_date, t.transaction_type is not TransactionType.SPLIT, t.sequence))
    entered = {t.trade_date for t in mine if t.transaction_type is TransactionType.SPLIT}
    held: dict[str, Decimal] = {}
    with localcontext(_ARITH):
        for day in sorted({day for day in entered | set(known.splits) if first <= day <= last}):
            held.clear()
            for tx in mine:
                if tx.trade_date < day:
                    _hold(held, tx)
            problem = _splits_differ(day, [tx for tx in mine if tx.trade_date == day], held, {instrument_id: known}, {instrument_id: known.symbol})
            if problem is not None:
                return problem
    return known.closes.get(last)


def _hold(held: dict[str, Decimal], tx: LedgerTransactionV1) -> None:
    """The quantity after ``tx``, in the steps of the ledger. The ledger has already accepted every entry."""
    if tx.instrument_id is None or tx.transaction_type is TransactionType.DIVIDEND:
        return
    quantity = held.get(tx.instrument_id, _ZERO)
    if tx.transaction_type is TransactionType.SPLIT:
        held[tx.instrument_id] = quantize(quantity * (tx.split_new or 0) / (tx.split_old or 1))
    else:
        change = quantize(tx.quantity or _ZERO)
        held[tx.instrument_id] = quantize(quantity + (change if tx.transaction_type is TransactionType.BUY else -change))


def _splits_differ(day: date, today: Sequence[LedgerTransactionV1], held: Mapping[str, Decimal],
                   instruments: Mapping[str, RecordedInstrumentV1], symbols: Mapping[str, str]) -> HistoryProblemV1 | None:
    """The first split of ``day`` that the ledger and the source do not both know. ``held`` is what was held before it."""
    entered: dict[str, Decimal] = {}
    for tx in today:
        if tx.transaction_type is TransactionType.SPLIT and tx.instrument_id and tx.instrument_id in instruments:
            ratio = Decimal(tx.split_new or 0) / Decimal(tx.split_old or 1)
            if tx.trade_date != day:
                return HistoryProblemV1("SPLIT_UNKNOWN_TO_THE_SOURCE", symbols.get(tx.instrument_id, tx.instrument_id), tx.trade_date, quantize(ratio))
            entered[tx.instrument_id] = entered.get(tx.instrument_id, _ONE) * ratio
    for instrument_id in sorted(set(entered) | {key for key, quantity in held.items() if quantity > _ZERO and key in instruments}):
        listed = instruments[instrument_id].splits.get(day)
        mine = entered.get(instrument_id)
        if listed is None and mine is None:
            continue
        name = symbols.get(instrument_id, instrument_id)
        if listed is None:
            return HistoryProblemV1("SPLIT_UNKNOWN_TO_THE_SOURCE", name, day, quantize(mine or _ONE))
        if mine is None:
            return HistoryProblemV1("SPLIT_NOT_ENTERED", name, day, quantize(listed))
        if quantize(mine) != quantize(listed):
            return HistoryProblemV1("SPLIT_ENTERED_DIFFERENTLY", name, day, quantize(listed))
    return None


def _measured(rows: Sequence[tuple[date, Decimal | None, Decimal, Decimal, str | None]], from_first_entry: bool, later: int,
              entered: Decimal, listed: Decimal) -> PortfolioHistoryV1:
    """The chain of growth over ``rows``. A day whose part cannot be told apart ends the chain, never the list of values."""
    if all(value is None for _, value, _, _, _ in rows):
        day, _, _, _, symbol = rows[0]
        return _refused(HistoryProblemV1("NO_PRICE", symbol, day), later=later)
    before = _ZERO if from_first_entry else None
    growth = highest = _ONE
    fall = _ZERO
    start = rows[0][0] if from_first_entry else None
    end: date | None = None
    problem: HistoryProblemV1 | None = None
    days = []
    for day, value, paid_in, taken_out, symbol in rows:
        shown = None
        if problem is not None:
            pass
        elif value is None:
            if before is not None and (paid_in or taken_out):
                problem = HistoryProblemV1("NO_PRICE_WHEN_MONEY_MOVED", symbol, day)
        elif before is None:
            before, start, end, shown = value, day, day, growth
        else:
            put, got = before + paid_in, value + taken_out
            if put > _ZERO:
                growth = growth * got / put
            elif got != _ZERO:
                problem = HistoryProblemV1("VALUE_WITHOUT_MONEY", None, day)
            if problem is None:
                highest = max(highest, growth)
                fall = max(fall, 1 - growth / highest)
                before, end, shown = value, day, growth
        days.append(HistoryDayV1(day, value, None if shown is None else quantize(shown)))
    if problem is None and (start is None or end is None or (end == start and not from_first_entry)):
        problem = HistoryProblemV1("NO_TIME_HAS_PASSED", None, end)
    if problem is not None or start is None or end is None:
        return PortfolioHistoryV1(tuple(days), start, from_first_entry, end, None, None, None, problem, later, entered, listed)
    length = (end - start).days
    annual = None if length < DAYS_PER_YEAR else quantize(growth ** (Decimal(DAYS_PER_YEAR) / length) - 1) if growth > _ZERO else -_ONE
    return PortfolioHistoryV1(tuple(days), start, from_first_entry, end, quantize(growth - 1), annual, quantize(fall), None, later, entered, listed)


__all__ = ["HISTORY_VERSION", "HistoryDayV1", "HistoryProblemV1", "PortfolioHistoryV1", "RecordedInstrumentV1", "portfolio_history_v1"]
