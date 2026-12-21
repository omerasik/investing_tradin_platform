"""Alpha Vantage daily-bar and split ingestion primitives (parsing, client, bar timing).

``RESEARCH_ONLY``. No database and no rights decision here: this module turns provider bytes into
verified, correctly timed observations or a stable refusal, and never lets a credential escape.

Credential handling: the key lives in a :class:`SecretValue`; the request URL is only ever shown
through :func:`redact_url`; every provider message, transport error and diagnostic passes through
:func:`redact_text` with the key registered; a *successful* body that contains the key is refused
unstored (``SECRET_ECHOED_IN_RESPONSE``), because stored raw payloads must never carry it.

Timing (two clocks): the provider stamps a bar with a trading date only. Its close instant is the
session close of that date in the venue's timezone, taken from the calendar (an ``EARLY_CLOSE``
exception moves it earlier; a holiday or weekend is not a session). A bar is accepted only when

    close_at <= ingested_at <= as_of       and       evidence retrieved_at <= ingested_at

so the provider's partial bar for the still-open current session, and any bar dated after the
ingestion date, can never become evidence. Weekend/holiday-dated bars and future-dated bars fail
the whole batch closed rather than being dropped, because they signal a provider anomaly.
"""

from __future__ import annotations

import hashlib
import json
import time as _time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from typing import Any, Final
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .provider_redaction_v1 import SecretValue, contains_secret, redact_text, redact_url

BASE_URL: Final = "https://www.alphavantage.co/query"
HOST: Final = "www.alphavantage.co"
PUBLISHED_TIME_ZONE: Final = "US/Eastern"
_ET: Final = ZoneInfo("America/New_York")
MAX_RESPONSE_BYTES: Final = 2_000_000
MAX_MESSAGE_CHARS: Final = 240

R_THROTTLED: Final = "PROVIDER_THROTTLED"
R_REJECTED: Final = "PROVIDER_REJECTED_REQUEST"
R_SHAPE: Final = "PROVIDER_RESPONSE_SHAPE_INVALID"
R_SECRET_ECHO: Final = "SECRET_ECHOED_IN_RESPONSE"
R_FUTURE: Final = "FUTURE_OBSERVATION"
R_NOT_SESSION: Final = "OBSERVATION_ON_NON_SESSION_DAY"
R_AS_OF_ORDER: Final = "AS_OF_ORDER_VIOLATED"
R_EVIDENCE_AFTER_INGEST: Final = "EVIDENCE_RETRIEVED_AFTER_INGESTION"
R_BUDGET: Final = "REQUEST_BUDGET_EXHAUSTED"


class IngestionRefusalError(Exception):
    """Base error: ``code`` is stable and ``detail`` is already redacted."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}:{detail}" if detail else code)
        self.code = code
        self.detail = detail


class ProviderThrottledError(IngestionRefusalError):
    pass


def _clean(text: object, secrets: tuple[SecretValue, ...]) -> str:
    return redact_text(text, secrets)[:MAX_MESSAGE_CHARS]


# ----------------------------------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class DailyBarV1:
    trading_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def payload(self) -> dict[str, str]:
        """Provider values verbatim as text (no arithmetic), keyed for the historical store."""
        return {
            "interval": "1d", "trading_date": self.trading_date.isoformat(), "open": str(self.open),
            "high": str(self.high), "low": str(self.low), "close": str(self.close), "volume": str(self.volume),
        }


@dataclass(frozen=True, slots=True)
class DailySeriesV1:
    symbol: str
    last_refreshed: str
    time_zone: str
    bars: tuple[DailyBarV1, ...]
    body_sha256: str


@dataclass(frozen=True, slots=True)
class SplitEventV1:
    effective_date: date
    factor: Decimal


@dataclass(frozen=True, slots=True)
class SplitSeriesV1:
    symbol: str
    events: tuple[SplitEventV1, ...]
    body_sha256: str


def _decimal(value: object) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise IngestionRefusalError(R_SHAPE, "non_numeric_value") from None
    if not parsed.is_finite():
        raise IngestionRefusalError(R_SHAPE, "non_finite_value")
    return parsed


def _load(body: bytes, secrets: tuple[SecretValue, ...]) -> dict[str, Any]:
    if len(body) > MAX_RESPONSE_BYTES:
        raise IngestionRefusalError(R_SHAPE, "response_too_large")
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise IngestionRefusalError(R_SHAPE, "undecodable_json") from None
    if not isinstance(data, dict):
        raise IngestionRefusalError(R_SHAPE, "not_an_object")
    # Provider notices carry free text, and that text may echo the key: classify them first.
    for field in ("Information", "Note", "Error Message"):
        if field in data:
            message = _clean(data[field], secrets)
            lowered = str(data[field]).lower()
            if any(w in lowered for w in ("rate limit", "requests per", "per day", "per minute", "premium", "call frequency")):
                raise ProviderThrottledError(R_THROTTLED, message)
            raise IngestionRefusalError(R_REJECTED, message)
    if contains_secret(body, secrets):
        raise IngestionRefusalError(R_SECRET_ECHO)
    return data


def parse_daily_response_v1(body: bytes, *, symbol: str, secrets: tuple[SecretValue, ...] = ()) -> DailySeriesV1:
    data = _load(body, secrets)
    meta, series = data.get("Meta Data"), data.get("Time Series (Daily)")
    if not isinstance(meta, dict) or not isinstance(series, dict) or not series:
        raise IngestionRefusalError(R_SHAPE, "daily_series_missing")
    if meta.get("2. Symbol") != symbol:
        raise IngestionRefusalError(R_SHAPE, "symbol_mismatch")
    zone = str(meta.get("5. Time Zone", ""))
    if zone != PUBLISHED_TIME_ZONE:
        raise IngestionRefusalError(R_SHAPE, "time_zone_not_published_us_eastern")
    bars: list[DailyBarV1] = []
    for day, raw in series.items():
        try:
            trading_date = date.fromisoformat(day)
            bar = DailyBarV1(trading_date, _decimal(raw["1. open"]), _decimal(raw["2. high"]), _decimal(raw["3. low"]),
                             _decimal(raw["4. close"]), _decimal(raw["5. volume"]))
        except (KeyError, TypeError, ValueError):
            raise IngestionRefusalError(R_SHAPE, "bar_malformed") from None
        if min(bar.open, bar.high, bar.low, bar.close) <= 0 or bar.volume < 0:
            raise IngestionRefusalError(R_SHAPE, "bar_non_positive")
        if bar.high < max(bar.open, bar.close) or bar.low > min(bar.open, bar.close):
            raise IngestionRefusalError(R_SHAPE, "bar_impossible_ohlc")
        bars.append(bar)
    bars.sort(key=lambda b: b.trading_date)
    return DailySeriesV1(symbol, str(meta.get("3. Last Refreshed", "")), zone, tuple(bars), hashlib.sha256(body).hexdigest())


def parse_splits_response_v1(body: bytes, *, symbol: str, secrets: tuple[SecretValue, ...] = ()) -> SplitSeriesV1:
    data = _load(body, secrets)
    rows = data.get("data")
    if data.get("symbol") != symbol or not isinstance(rows, list):
        raise IngestionRefusalError(R_SHAPE, "splits_missing_or_symbol_mismatch")
    events: list[SplitEventV1] = []
    for row in rows:
        try:
            event = SplitEventV1(date.fromisoformat(row["effective_date"]), _decimal(row["split_factor"]))
        except (KeyError, TypeError, ValueError):
            raise IngestionRefusalError(R_SHAPE, "split_malformed") from None
        if event.factor <= 0:
            raise IngestionRefusalError(R_SHAPE, "split_factor_non_positive")
        events.append(event)
    events.sort(key=lambda e: e.effective_date)
    return SplitSeriesV1(symbol, tuple(events), hashlib.sha256(body).hexdigest())


# ----------------------------------------------------------------------------------------------
# Bar timing and the as-of chain
# ----------------------------------------------------------------------------------------------
SessionClose = Callable[[date], datetime | None]


@dataclass(frozen=True, slots=True)
class FixtureSessionCalendarV1:
    """Weekday calendar with explicit holiday and early-close evidence (offline / fixture use)."""

    regular_close: time = time(16, 0)
    holidays: frozenset[date] = frozenset()
    early_closes: Mapping[date, time] | None = None

    def close_at(self, session_date: date) -> datetime | None:
        if session_date.weekday() >= 5 or session_date in self.holidays:
            return None
        local = (self.early_closes or {}).get(session_date, self.regular_close)
        return datetime.combine(session_date, local, _ET).astimezone(UTC)


@dataclass(frozen=True, slots=True)
class TimedBarV1:
    bar: DailyBarV1
    close_at: datetime
    early_close: bool


@dataclass(frozen=True, slots=True)
class TimedBatchV1:
    accepted: tuple[TimedBarV1, ...]
    #: Bars of the still-open current session, withheld (never an error: the provider includes them).
    withheld_incomplete: tuple[date, ...]


def time_bars_v1(
    series: DailySeriesV1, *, session_close: SessionClose, ingested_at: datetime,
    regular_close: time = time(16, 0),
) -> TimedBatchV1:
    """Stamp each bar with its true session close and enforce ``close_at <= ingested_at``."""
    if ingested_at.tzinfo is None or ingested_at.utcoffset() is None:
        raise ValueError("ingested_at_must_be_timezone_aware")
    ingest_date = ingested_at.astimezone(_ET).date()
    accepted: list[TimedBarV1] = []
    withheld: list[date] = []
    for bar in series.bars:
        if bar.trading_date > ingest_date:
            raise IngestionRefusalError(R_FUTURE, bar.trading_date.isoformat())
        close_at = session_close(bar.trading_date)
        if close_at is None:
            raise IngestionRefusalError(R_NOT_SESSION, bar.trading_date.isoformat())
        if close_at > ingested_at:
            withheld.append(bar.trading_date)
            continue
        regular = datetime.combine(bar.trading_date, regular_close, _ET).astimezone(UTC)
        accepted.append(TimedBarV1(bar, close_at, close_at < regular))
    if not accepted:
        raise IngestionRefusalError(R_SHAPE, "no_completed_bar")
    return TimedBatchV1(tuple(accepted), tuple(withheld))


def verify_as_of_chain_v1(
    *, close_at: datetime, ingested_at: datetime, as_of: datetime, evidence_retrieved_at: datetime,
    normalized_at: datetime | None = None, sealed_at: datetime | None = None,
) -> None:
    """Exact ordering of every clock that decides whether a stored bar was knowable at ``as_of``.

    ``evidence_retrieved_at <= ingested_at``: the rights/semantics document must pre-date the write it
    authorises. ``close_at <= ingested_at <= normalized_at <= sealed_at <= as_of``.
    """
    stamps = [t for t in (close_at, ingested_at, normalized_at, sealed_at, as_of, evidence_retrieved_at) if t is not None]
    if any(t.tzinfo is None or t.utcoffset() is None for t in stamps):
        raise ValueError("timestamps_must_be_timezone_aware")
    if evidence_retrieved_at > ingested_at:
        raise IngestionRefusalError(R_EVIDENCE_AFTER_INGEST)
    chain = [t for t in (close_at, ingested_at, normalized_at, sealed_at, as_of) if t is not None]
    if any(a > b for a, b in pairwise(chain)):
        raise IngestionRefusalError(R_AS_OF_ORDER)


# ----------------------------------------------------------------------------------------------
# Client
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class FetchedResponseV1:
    function: str
    symbol: str
    body: bytes
    sha256: str
    retrieved_at: datetime
    request_url_redacted: str


class AlphaVantageClientV1:
    """Minimal, budgeted, key-safe client. No retries: a throttle is reported, never hammered."""

    def __init__(
        self, api_key: SecretValue, *, max_requests: int = 2, min_interval_seconds: float = 15.0, timeout_seconds: float = 20.0,
        opener: Callable[..., Any] = urlopen, sleep: Callable[[float], None] = _time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if max_requests < 1 or min_interval_seconds < 0:
            raise ValueError("client_limits_invalid")
        self._key, self._max, self._interval = api_key, max_requests, min_interval_seconds
        self._timeout, self._opener, self._sleep, self._clock = timeout_seconds, opener, sleep, clock
        self._used = 0
        self._last: float | None = None

    @property
    def secrets(self) -> tuple[SecretValue, ...]:
        return (self._key,)

    @property
    def requests_used(self) -> int:
        return self._used

    def fetch(self, function: str, symbol: str, **params: str) -> FetchedResponseV1:
        if function not in {"TIME_SERIES_DAILY", "SPLITS"}:
            raise IngestionRefusalError(R_REJECTED, "function_not_allowed")
        if self._used >= self._max:
            raise IngestionRefusalError(R_BUDGET)
        if self._last is not None:
            wait = self._interval - (_time.monotonic() - self._last)
            if wait > 0:
                self._sleep(wait)
        query = {"function": function, "symbol": symbol, **params, "apikey": self._key.reveal()}
        url = f"{BASE_URL}?{urlencode(query)}"
        safe_url = redact_url(url, self.secrets)
        self._used += 1
        self._last = _time.monotonic()
        try:
            with self._opener(Request(url, headers={"User-Agent": "trade-platform-research"}), timeout=self._timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as error:
            raise IngestionRefusalError(R_REJECTED, f"http_{error.code} {safe_url}") from None
        except (URLError, OSError, TimeoutError) as error:
            raise IngestionRefusalError(R_REJECTED, _clean(f"transport_error {type(error).__name__} {safe_url}", self.secrets)) from None
        return FetchedResponseV1(function, symbol, body, hashlib.sha256(body).hexdigest(), self._clock(), safe_url)


__all__ = [
    "AlphaVantageClientV1", "DailyBarV1", "DailySeriesV1", "FetchedResponseV1", "FixtureSessionCalendarV1",
    "IngestionRefusalError", "ProviderThrottledError", "SplitEventV1", "SplitSeriesV1", "TimedBarV1",
    "TimedBatchV1", "parse_daily_response_v1", "parse_splits_response_v1", "time_bars_v1", "verify_as_of_chain_v1",
]
