"""Every recorded share and fund on one board: its newest close and what it did since. ``RESEARCH_ONLY``; pure and never stored.

Each row comes from ``share_price_chart_v1``, so the board and the chart of a company cannot differ: splits are converted,
dividends are left out and only finished sessions count. The change of a day exists only between two neighbouring sessions.
A row keeps the day of its own newest close; ``newest`` says which day the newest close of the board is from.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Final, Literal

from pydantic import BaseModel

from .share_price_chart_v1 import share_price_chart_v1
from .share_prices_v1 import SharePriceSetV1

SHARE_PRICE_BOARD_VERSION_V1: Final = "share-price-board-v1"
R_NOTHING_RECORDED: Final = "NO_RECORDED_SHARE_PRICES"
#: Sessions of the small line in a row.
TREND_SESSIONS_V1: Final = 30


class SharePriceRowView(BaseModel):
    instrument_id: str
    symbol: str
    currency: str
    day: date
    close: str
    #: Fractions; None where the record has no price to compare with.
    day_change: str | None
    change_3m: str | None
    change_1y: str | None
    #: The last sessions, oldest first; None is a session without a price.
    trend: list[str | None]


class SharePriceBoardView(BaseModel):
    version: str = SHARE_PRICE_BOARD_VERSION_V1
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    reason: str | None = None
    provider: str | None = None
    invented: bool | None = None
    newest: date | None = None
    rows: list[SharePriceRowView] = []


def share_price_board_v1(prices: SharePriceSetV1, instruments: Sequence[tuple[str, str, str]], *, as_of: datetime) -> SharePriceBoardView:
    """``instruments`` are (id, symbol, exchange); those without a recorded close at ``as_of`` get no row."""
    rows: list[SharePriceRowView] = []
    for instrument_id, symbol, venue in sorted(instruments, key=lambda item: (item[1], item[0])):
        chart = share_price_chart_v1(prices, instrument_id=instrument_id, symbol=symbol, venue=venue, as_of=as_of)
        if chart.state != "AVAILABLE" or chart.currency is None:
            continue
        closes = {bar.day: bar.close for bar in chart.bars}
        newest = chart.bars[-1]
        sessions = sorted(day for day in {*closes, *chart.missing} if day <= newest.day)
        before = closes.get(sessions[-2]) if len(sessions) > 1 else None
        with localcontext(prec=50):
            change = None if before is None else (Decimal(newest.close) / Decimal(before) - 1).quantize(Decimal("1E-8"), rounding=ROUND_HALF_EVEN) + 0
        since = {item.name: item.change for item in chart.ranges}
        rows.append(SharePriceRowView(
            instrument_id=instrument_id, symbol=symbol, currency=chart.currency, day=newest.day, close=newest.close,
            day_change=None if change is None else format(change, "f"), change_3m=since.get("3M"), change_1y=since.get("1Y"),
            trend=[closes.get(day) for day in sessions[-TREND_SESSIONS_V1:]]))
    if not rows:
        return SharePriceBoardView(state="UNAVAILABLE", reason=R_NOTHING_RECORDED)
    return SharePriceBoardView(state="AVAILABLE", provider=prices.provider, invented=prices.invented, newest=max(row.day for row in rows), rows=rows)


__all__ = ["R_NOTHING_RECORDED", "SHARE_PRICE_BOARD_VERSION_V1", "TREND_SESSIONS_V1", "SharePriceBoardView", "share_price_board_v1"]
