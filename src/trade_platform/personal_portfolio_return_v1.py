"""Money-weighted return of a personal portfolio (research tracking only; pure, deterministic, ``Decimal``).

The one constant rate at which the money paid in, less withdrawals, would have grown to the value on the end date.
Only deposits and withdrawals are flows. Dividends, interest and fees stay inside the portfolio and act through its
value.

* **End date.** With open positions, the date of their prices. Every price must carry the same date, and no active
  entry may be later: otherwise cash and prices describe different days. Without open positions, the last entry.
* **Equation.** With ``B`` the invested balance, ``B(k) = B(k-1) * y ** days + flow(k)`` and ``B(end) = value``; ``y``
  is the growth per day. Flows of one day are netted.
* **Uniqueness is proven, not assumed.** If no balance ``B(k)`` before the end is negative at a solution, every larger
  ``y`` gives a larger final balance and every smaller ``y`` a smaller one, so that solution is the only one. A
  solution without this property is refused, even where another proof might exist.
* **No annual rate below one year.** ``period_return`` covers the whole period. ``annual_return`` exists from 365 days
  on, as ``(1 + period_return) ** (365 / days) - 1``.

The prices are typed by the user, so the result is as unverified as they are.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from .personal_portfolio_ledger_v1 import (
    LedgerError,
    LedgerTransactionV1,
    PortfolioSnapshotV1,
    TransactionType,
    quantize,
)

RETURN_VERSION = "personal-portfolio-money-weighted-return-v1"
DAYS_PER_YEAR = 365

_ZERO = Decimal(0)
_ONE = Decimal(1)
_ARITH = Context(prec=50, rounding=ROUND_HALF_EVEN)
_TOLERANCE = Decimal("1E-24")  # width of the daily-growth bracket; far below the 8 decimals reported
_SMALLEST = Decimal("1E-8")  # the ledger's smallest amount: a balance this close to zero counts as zero
_MAX_DOUBLINGS = 200


@dataclass(frozen=True, slots=True)
class MoneyWeightedReturnV1:
    period_return: Decimal | None
    annual_return: Decimal | None
    unavailable_reason: str | None
    annual_unavailable_reason: str | None
    start: date | None
    end: date | None
    days: int | None
    calculation_version: str = RETURN_VERSION


def _refused(reason: str, start: date | None = None, end: date | None = None) -> MoneyWeightedReturnV1:
    return MoneyWeightedReturnV1(None, None, reason, reason, start, end, (end - start).days if start and end else None)


def solve_growth(flows: Sequence[tuple[int, Decimal]], end_day: int, value: Decimal) -> Decimal | None:
    """Growth factor over ``end_day`` days, or ``None`` when no solution is proven to be the only one.

    ``flows`` are ``(day, amount)`` pairs in day order, one per day, the first on day 0 and none after ``end_day``.
    """
    with localcontext(_ARITH):
        before = [(day, amount) for day, amount in flows if day < end_day and amount != _ZERO]
        target = value - sum((amount for day, amount in flows if day == end_day), _ZERO)
        if not before or before[0][1] <= _ZERO or target <= _ZERO:
            return None

        def run(growth: Decimal) -> tuple[Decimal, Decimal]:
            """Final balance less the target, and the lowest balance on the way."""
            balance, last, lowest = _ZERO, before[0][0], before[0][1]
            for day, amount in before:
                balance = balance * growth ** (day - last) + amount
                last, lowest = day, min(lowest, balance)
            return balance * growth ** (end_day - last) - target, lowest

        gap, lowest = run(_ONE)
        root = _ONE
        if gap != _ZERO:
            step, near, far = _ONE / end_day, _ONE, _ONE
            for _ in range(_MAX_DOUBLINGS):
                far = _ONE + step if gap < _ZERO else _ONE / (_ONE + step)
                if (run(far)[0] > _ZERO) != (gap > _ZERO):
                    break
                near, step = far, step * 2
            else:
                return None
            while abs(far - near) > _TOLERANCE * min(far, near):
                middle = (far + near) / 2
                if (run(middle)[0] > _ZERO) == (gap > _ZERO):
                    near = middle
                else:
                    far = middle
            root = (far + near) / 2
            lowest = run(root)[1]
        return root ** end_day if lowest >= -_SMALLEST else None


def money_weighted_return_v1(
    transactions: Sequence[LedgerTransactionV1], snapshot: PortfolioSnapshotV1,
) -> MoneyWeightedReturnV1:
    """Return on the money paid in. ``transactions`` is the active set that ``snapshot`` was built from."""
    by_day: dict[date, Decimal] = {}
    for tx in transactions:
        if tx.transaction_type in (TransactionType.DEPOSIT, TransactionType.WITHDRAWAL) and tx.amount is not None:
            sign = 1 if tx.transaction_type is TransactionType.DEPOSIT else -1
            by_day[tx.trade_date] = by_day.get(tx.trade_date, _ZERO) + sign * quantize(tx.amount)
    flows = sorted((day, amount) for day, amount in by_day.items() if amount != _ZERO)
    if not flows:
        return _refused("NO_MONEY_PAID_IN")
    start, end = flows[0][0], max(tx.trade_date for tx in transactions)
    if snapshot.total_value is None:
        return _refused("MISSING_USER_VALUATION:" + ",".join(snapshot.unvalued_instruments), start)
    priced = {h.price_as_of for h in snapshot.holdings if h.price_as_of is not None}
    if len(priced) > 1:
        return _refused("PRICES_OF_DIFFERENT_DAYS", start)
    if priced:
        price_day = priced.pop()
        if price_day < end:
            return _refused("PRICES_OLDER_THAN_LAST_ENTRY", start, price_day if price_day >= start else None)
        end = price_day
    days = (end - start).days
    if days == 0:
        return _refused("NO_TIME_HAS_PASSED", start, end)
    growth = solve_growth([((day - start).days, amount) for day, amount in flows], days, snapshot.total_value)
    if growth is None:
        return _refused("NO_UNIQUE_RATE", start, end)
    try:
        with localcontext(_ARITH):
            period = quantize(growth - 1)
            annual = quantize(growth ** (Decimal(DAYS_PER_YEAR) / days) - 1) if days >= DAYS_PER_YEAR else None
    except LedgerError:
        return _refused("RATE_OUT_OF_RANGE", start, end)
    return MoneyWeightedReturnV1(period, annual, None, None if annual is not None else "PERIOD_SHORTER_THAN_ONE_YEAR",
                                 start, end, days)
