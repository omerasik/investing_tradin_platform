"""The recorded share prices as the terminal reads them. ``RESEARCH_ONLY``; reads files and never the network.

``TRADE_PLATFORM_SHARE_PRICE_STORE`` names the directory that ``scripts/share_prices.py`` fills. The prices stay in that one
place: nothing is copied into the database, so that deleting them there at the end of the licence deletes all of them.

Every read goes through ``stored_shares_v1``, which reads the kept answers again and compares them with their receipt. The
result is kept in memory until a newer receipt or a changed licence record appears.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, localcontext
from pathlib import Path
from threading import Lock
from typing import Final

from .massive_eod_v1 import (
    PROVIDER_V1,
    MassiveError,
    PriceStoreV1,
    SharePricesV1,
    stored_shares_v1,
)
from .nyse_calendar_v1 import (
    NEW_YORK_V1,
    nyse_open_v1,
    nyse_session_days_v1,
    nyse_sessions_v1,
)
from .personal_portfolio_history_v1 import RecordedInstrumentV1
from .rule_strategy_engine_v1 import BarSeriesV1, RuleStrategyEngineError
from .session_bars_v1 import session_bars_v1

STORE_VARIABLE_V1: Final = "TRADE_PLATFORM_SHARE_PRICE_STORE"


class SharePricesUnavailable(LookupError):
    """``code`` says why nothing can be read."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class SharePriceSetV1:
    provider: str
    invented: bool
    fetched_at: datetime
    first: date
    last: date
    shares: Mapping[tuple[str, str], SharePricesV1] = field(repr=False)  # by symbol and exchange

    @property
    def sessions(self) -> tuple[date, ...]:
        return nyse_session_days_v1(self.first, self.last)

    def instrument(self, symbol: str, venue: str) -> RecordedInstrumentV1 | None:
        """Closes, splits and dividends of one share by session, or None when the source does not have it."""
        found = self.shares.get((symbol, venue))
        if found is None:
            return None
        dividends: dict[date, Decimal] = {}
        splits: dict[date, Decimal] = {}
        for item in found.splits:
            splits[item.day] = splits.get(item.day, Decimal(1)) * item.ratio
        for paid in found.dividends:
            dividends[paid.day] = dividends.get(paid.day, Decimal(0)) + paid.amount
        return RecordedInstrumentV1(symbol, found.currency, {price.opened.date(): price.close for price in found.prices}, splits, dividends)

    def growth(self, symbol: str, venue: str, start: date) -> dict[date, Decimal]:
        """What one unit of money in a share became by each close from ``start`` on, dividends reinvested, at any level.

        Empty when the source does not have the share or when its record does not add up, as with an unrecorded split."""
        bars = self._bars(symbol, venue, start)
        return {} if bars is None else dict(zip((opened.astimezone(NEW_YORK_V1).date() for opened in bars.open_at), bars.close, strict=True))

    def _bars(self, symbol: str, venue: str, start: date) -> BarSeriesV1 | None:
        found = self.shares.get((symbol, venue))
        if found is None:
            return None
        opened = nyse_open_v1(start)
        try:
            return session_bars_v1(
                nyse_sessions_v1(start, found.last), [item for item in found.prices if item.opened >= opened],
                [item for item in found.actions(symbol) if item.effective_at > opened], currency=found.currency)
        except RuleStrategyEngineError:
            return None

    def fund_returns(self, start: date, end: date, *, whole_first_day: bool) -> dict[str, Decimal | None]:
        """What each recorded fund returned with its dividends, from the open or the close of ``start`` to the close of ``end``.

        None where a price is missing on one of the two days, or where the fund's record does not add up."""
        returns: dict[str, Decimal | None] = {}
        for (symbol, venue), prices in sorted(self.shares.items()):
            if prices.share.cik10 is not None:
                continue
            returns[symbol] = None
            bars = self._bars(symbol, venue, start)
            if bars is not None:
                at = {opened.astimezone(NEW_YORK_V1).date(): index for index, opened in enumerate(bars.open_at)}
                if start in at and end in at:
                    with localcontext(prec=50):
                        returns[symbol] = bars.close[at[end]] / (bars.open if whole_first_day else bars.close)[at[start]] - 1
        return returns


class SharePriceShelfV1:
    """Hands out the newest recorded prices. Safe to use from several requests at once."""

    def __init__(self, root: Path | None) -> None:
        self._store = None if root is None else PriceStoreV1(root)
        self._lock = Lock()
        self._kept: tuple[object, SharePriceSetV1] | None = None

    def read(self) -> SharePriceSetV1:
        if self._store is None:
            raise SharePricesUnavailable("SHARE_PRICES_NOT_CONNECTED")
        with self._lock:
            try:
                licence = self._store.licence()
                self._store.check_licence()
                receipt = self._store.newest_receipt(with_prices=True)
                state = (licence, receipt)
                if self._kept is None or self._kept[0] != state:
                    shares = stored_shares_v1(self._store, receipt)
                    self._kept = (state, SharePriceSetV1(
                        PROVIDER_V1, licence.get("invented") is not False, datetime.fromisoformat(receipt["started_at"]),
                        date.fromisoformat(receipt["first"]), date.fromisoformat(receipt["last"]),
                        {(item.share.symbol, item.share.venue): item for item in shares}))
                return self._kept[1]
            except (MassiveError, OSError, ValueError, KeyError, TypeError) as error:
                self._kept = None
                raise SharePricesUnavailable("SHARE_PRICES_NOT_READABLE") from error


__all__ = ["STORE_VARIABLE_V1", "SharePriceSetV1", "SharePriceShelfV1", "SharePricesUnavailable"]
