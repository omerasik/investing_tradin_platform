"""Dated funding payments of a perpetual contract, laid onto price bars.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no download. The caller brings records of a published funding history.

A record says: at this instant a position paid ``rate`` of its value at ``price``, and the payment closed a period of
``interval_seconds``. A positive rate is paid by long positions to short ones, a negative rate the other way round. The
price is part of the record because bars cannot supply it: a day of prices does not say what the contract was worth at
08:00. Nothing is filled in. Every record must follow the one before it by exactly its own interval, so a missing payment
is refused, while a venue that changes its interval is fine.

What a bar can and cannot say
-----------------------------
A position owes a payment if it was open at that instant. Bars leave this unknown in two cases: the position was opened or
closed at the very instant of the payment, or a stop or a target ended it somewhere inside the bar. In both cases a
payment that costs money is charged, and one that would earn money is left out. The error therefore has a known side.

A rate is known only after its period. It is a cost here. ``rule_strategy_engine_v1.with_funding_v1`` gives past rates to rules.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from hashlib import sha256
from typing import Any, Final

FUNDING_VERSION_V1: Final = "funding-series-v1"
_PRECISION: Final = 50
_ZERO: Final = Decimal(0)


class FundingSeriesError(ValueError):
    """The funding records contradict each other or do not cover what they are used for."""


@dataclass(frozen=True, slots=True)
class FundingSeriesV1:
    """Unbroken payments in time order. Build it with :func:`funding_series_v1`."""

    at: tuple[datetime, ...]
    rate: tuple[Decimal, ...]  # part of the position value; positive: long positions pay
    price: tuple[Decimal, ...]
    interval_seconds: tuple[int, ...]

    @property
    def content_hash(self) -> str:
        digest = sha256(f"{FUNDING_VERSION_V1}\n".encode())
        for at, rate, price, interval in zip(self.at, self.rate, self.price, self.interval_seconds, strict=True):
            digest.update(f"{at.isoformat()}|{rate.normalize():f}|{price.normalize():f}|{interval}\n".encode())
        return digest.hexdigest()


def funding_series_v1(rows: Iterable[Sequence[Any]]) -> FundingSeriesV1:
    """Rows of ``(at, rate, price, interval_seconds)``. The rate is a fraction: 0.0001 is one hundredth of a percent."""
    items = [tuple(row) for row in rows]
    if not items:
        raise FundingSeriesError("no_funding_records")
    for index, row in enumerate(items):
        if len(row) != 4:
            raise FundingSeriesError("funding_record_incomplete")
        at, rate, price, interval = row
        if not isinstance(at, datetime) or at.tzinfo is None:
            raise FundingSeriesError("funding_time_must_be_timezone_aware")
        if any(not isinstance(value, Decimal) or not value.is_finite() for value in (rate, price)):
            raise FundingSeriesError("funding_values_must_be_finite_decimals")
        if abs(rate) >= 1 or price <= 0:
            raise FundingSeriesError("funding_value_out_of_range")
        if isinstance(interval, bool) or not isinstance(interval, int) or interval <= 0:
            raise FundingSeriesError("funding_interval_must_be_a_positive_int")
        if index and at - items[index - 1][0] != timedelta(seconds=interval):
            raise FundingSeriesError("funding_record_missing_or_out_of_order")
    times, rates, prices, intervals = zip(*items, strict=True)
    return FundingSeriesV1(tuple(at.astimezone(UTC) for at in times), rates, prices, intervals)


@dataclass(frozen=True, slots=True)
class FundingByBarV1:
    """What one unit held long pays, per bar; a negative amount is received. A short unit pays the opposite.

    ``inside`` leaves out the instants of the open and the close. ``long_worst`` and ``short_worst`` are the payments of
    ``inside`` that cost the named side money, as amounts of zero or more. ``at_close`` equals ``at_open`` of the next bar
    where that bar follows directly.
    """

    at_open: tuple[Decimal, ...]
    inside: tuple[Decimal, ...]
    long_worst: tuple[Decimal, ...]
    short_worst: tuple[Decimal, ...]
    at_close: tuple[Decimal, ...]


def require_funding_v1(funding: FundingSeriesV1, opened: datetime, closed: datetime) -> None:
    """Refuse records that may lack a payment between two instants, both included.

    After the last record its own interval is assumed to go on. Bring one record more where the venue may have changed it.
    """
    if funding.at[0] - timedelta(seconds=funding.interval_seconds[0]) >= opened:
        raise FundingSeriesError("funding_starts_after_the_window")
    if funding.at[-1] + timedelta(seconds=funding.interval_seconds[-1]) <= closed:
        raise FundingSeriesError("funding_ends_before_the_window")


def funding_by_bar_v1(funding: FundingSeriesV1, open_at: Sequence[datetime], close_at: Sequence[datetime]) -> FundingByBarV1:
    """Payments between the bars, in a hole of the data, belong to no bar."""
    at_open, inside, long_worst, short_worst, at_close = ([_ZERO] * len(open_at) for _ in range(5))
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        for at, rate, price in zip(funding.at, funding.rate, funding.price, strict=True):
            amount = rate * price
            i = bisect_right(open_at, at) - 1
            if i >= 0 and open_at[i] == at:
                at_open[i] = amount
            elif i >= 0 and at < close_at[i]:
                inside[i] += amount
                long_worst[i] += max(_ZERO, amount)
                short_worst[i] += max(_ZERO, -amount)
            j = bisect_left(close_at, at)
            if j < len(close_at) and close_at[j] == at:
                at_close[j] = amount
    return FundingByBarV1(*(tuple(line) for line in (at_open, inside, long_worst, short_worst, at_close)))


__all__ = [
    "FUNDING_VERSION_V1",
    "FundingByBarV1",
    "FundingSeriesError",
    "FundingSeriesV1",
    "funding_by_bar_v1",
    "funding_series_v1",
    "require_funding_v1",
]
