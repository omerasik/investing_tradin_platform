"""The recorded daily prices of one share or fund as a chart. ``RESEARCH_ONLY``; pure, read when a page is shown and never stored.

Only sessions that were over at ``as_of`` are given, and nothing at all when the store did not have them by then: the chart
follows the same rule as the price ratios of the same page (``share_price_evidence_v1``).

A split changes the number of shares, not what they are worth. Prices before a split are divided by its ratio and volumes
multiplied, so that the split is no fall on the chart. Only splits that were in force at ``as_of`` count. Dividends are left
out and the answer says so. A session without a price is named and never filled.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any, Final, Literal

from pydantic import BaseModel

from .nyse_calendar_v1 import NEW_YORK_V1, nyse_open_v1, nyse_sessions_v1
from .share_prices_v1 import SharePriceSetV1

SHARE_PRICE_CHART_VERSION_V1: Final = "share-price-chart-v1"
R_NOT_RECORDED: Final = "NO_RECORDED_PRICE_OF_THIS_SHARE"
R_NOT_KNOWN_YET: Final = "NO_PRICE_KNOWN_AT_THIS_DATE"
#: Calendar days back from the newest session. A record that is shorter than a range does not offer it.
RANGES_V1: Final[tuple[tuple[str, int], ...]] = (("3M", 91), ("6M", 182), ("1Y", 365))
_STEP: Final = Decimal("1E-8")


class SharePriceBarView(BaseModel):
    day: date
    open: str
    high: str
    low: str
    close: str
    volume: str


class SharePriceRangeView(BaseModel):
    """What the close did from ``start`` to the newest one, as a fraction; dividends are not in it."""

    name: str
    start: date
    change: str


class SharePriceSplitView(BaseModel):
    day: date
    ratio: str


class SharePriceChartView(BaseModel):
    version: str = SHARE_PRICE_CHART_VERSION_V1
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    reason: str | None = None
    instrument_id: str
    symbol: str
    currency: str | None = None
    provider: str | None = None
    invented: bool | None = None
    bars: list[SharePriceBarView] = []
    ranges: list[SharePriceRangeView] = []
    splits: list[SharePriceSplitView] = []
    missing: list[date] = []


def unavailable_chart_v1(instrument_id: str, symbol: str, reason: str) -> SharePriceChartView:
    return SharePriceChartView(state="UNAVAILABLE", reason=reason, instrument_id=instrument_id, symbol=symbol)


def _text(value: Decimal) -> str:
    """The value in at most eight decimals, without zeros at the end."""
    text = format(value.quantize(_STEP, rounding=ROUND_HALF_EVEN) + 0, "f")  # + 0: never "-0"
    return text.rstrip("0").rstrip(".")


def share_price_chart_v1(prices: SharePriceSetV1, *, instrument_id: str, symbol: str, venue: str, as_of: datetime) -> SharePriceChartView:
    found = prices.shares.get((symbol, venue))
    if found is None or not found.prices:
        return unavailable_chart_v1(instrument_id, symbol, R_NOT_RECORDED)
    closed_at = dict(nyse_sessions_v1(found.first, found.last).sessions)
    over = [bar for bar in found.prices if closed_at[bar.opened] <= as_of]
    if prices.fetched_at > as_of or not over:
        return unavailable_chart_v1(instrument_id, symbol, R_NOT_KNOWN_YET)
    splits = [split for split in found.splits if nyse_open_v1(split.day) <= as_of]
    rows: list[tuple[date, Decimal]] = []
    bars: list[SharePriceBarView] = []
    with localcontext(prec=50):
        for bar in over:
            day, ratio = bar.opened.astimezone(NEW_YORK_V1).date(), Decimal(1)
            for split in splits:
                if split.day > day:
                    ratio *= split.ratio
            rows.append((day, bar.close / ratio))
            bars.append(SharePriceBarView(
                day=day, open=_text(bar.open / ratio), high=_text(bar.high / ratio), low=_text(bar.low / ratio), close=_text(bar.close / ratio),
                volume=_text(bar.volume * ratio)))
        (first, _), (last, newest) = rows[0], rows[-1]
        starts = [(name, last - timedelta(days=days)) for name, days in RANGES_V1 if last - timedelta(days=days) >= first]
        ranges = []
        for name, asked in [*starts, ("ALL", first)]:
            start, close = next(row for row in rows if row[0] >= asked)
            ranges.append(SharePriceRangeView(name=name, start=start, change=_text(newest / close - 1)))
    priced = {day for day, _ in rows}
    sessions = [opened.astimezone(NEW_YORK_V1).date() for opened, closed in closed_at.items() if closed <= as_of.astimezone(UTC)]
    details: dict[str, Any] = {"currency": found.currency, "provider": prices.provider, "invented": prices.invented}
    return SharePriceChartView(
        state="AVAILABLE", instrument_id=instrument_id, symbol=symbol, bars=bars, ranges=ranges,
        splits=[SharePriceSplitView(day=split.day, ratio=_text(split.ratio)) for split in splits if split.day > first],
        missing=[day for day in sessions if day > first and day not in priced], **details)


__all__ = ["RANGES_V1", "R_NOT_KNOWN_YET", "R_NOT_RECORDED", "SHARE_PRICE_CHART_VERSION_V1", "SharePriceChartView",
           "share_price_chart_v1", "unavailable_chart_v1"]
