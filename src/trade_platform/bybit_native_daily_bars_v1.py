"""Phase 2A-2 -- native Bybit V5 daily (UTC) kline source contract and its offline research path.

``RESEARCH_ONLY``. No network code: this module never calls a provider. It defines

* the **source contract** ``bybit-v5-rest-native-daily-kline-v1``: what one public REST
  response of ``GET /v5/market/kline`` (``category=linear``, ``interval=D``) must look like
  to be accepted, and what it may claim;
* a strict **parser** that turns one response body into complete, closed UTC-day bars or
  fails closed;
* the **frame path**: complete scopes are written as content-addressed Parquet frames
  (:data:`research_data_plane_v1.T1_NATIVE_DAILY_OHLCV_FRAME`) and read back through
  DuckDB, with PostgreSQL reserved for catalogue metadata and research results;
* the **acquisition scope**: the exact bounded request list that a separate owner
  authorization would cover. Building it authorizes nothing.

Provider-published semantics (kept apart from anything calculated here)
----------------------------------------------------------------------
Bybit documents for ``/v5/market/kline``: intervals ``1 3 5 15 30 60 120 240 360 720 D W M``;
``limit`` 1..1000 (default 200); the list is sorted in reverse by ``startTime``; each row is
``[startTime(ms), openPrice, highPrice, lowPrice, closePrice, volume, turnover]`` as strings;
``closePrice`` is the last traded price while the candle is not closed. Source:
https://bybit-exchange.github.io/docs/v5/market/kline (retrieved 2026-12-14).

What is *not* published and so is checked, never assumed: that a ``D`` candle starts at
00:00 UTC (a row not aligned to a UTC midnight is refused), and whether ``end`` is inclusive
(requests end at the last millisecond of the last day, and completeness is verified).
``volume`` and ``turnover`` are kept verbatim as ``provider_volume`` / ``provider_turnover``;
no unit is inferred.

Evidence and claims
-------------------
Retrospective REST data has no defensible knowledge time: every bar is
``T1_RETROSPECTIVE``, ``market_knowledge_at`` is NULL, and the claim ceiling is descriptive
only. These bars are not aggregated verified 1-minute data and are never labelled so; an
archive-derived daily path is a separate, T2-capable contract.

Fail-closed rules
-----------------
A page is refused on: a non-zero ``retCode``; a category or symbol other than requested; a
row that is not exactly seven non-empty strings; a non-integer or unaligned ``startTime``;
a duplicate day; a day outside the requested window; a bar not closed by the retrieval
instant; a bar closing at or after the untouched holdout boundary; any non-finite,
non-positive price or negative volume/turnover; ``low``/``high`` that do not bound ``open``
and ``close``; a body over the byte bound. A frame is refused unless every UTC day of the
scope is present exactly once.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .market_data_source_admission_v1 import UNIVERSE_SYMBOLS_V1
from .research_data_plane_v1 import (
    T1_NATIVE_DAILY_OHLCV_FRAME,
    FrameManifestV1,
    ResearchFrameStoreV1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

SOURCE_CONTRACT_V1: Final = "bybit-v5-rest-native-daily-kline-v1"
SCOPE_SCHEMA_VERSION_V1: Final = "bybit-native-daily-acquisition-scope-v1"
EVIDENCE_TIER_V1: Final = "T1_RETROSPECTIVE"
CLAIM_CEILING_V1: Final = "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM"
PUBLISHED_SEMANTICS_SOURCE_V1: Final = "https://bybit-exchange.github.io/docs/v5/market/kline"

HOST_V1: Final = "api.bybit.com"
PATH_V1: Final = "/v5/market/kline"
CATEGORY_V1: Final = "linear"
INTERVAL_V1: Final = "D"
PAGE_LIMIT_V1: Final = 1000
ROW_FIELDS_V1: Final = 7
DAY_MILLIS: Final = 86_400_000
#: Upper bound on one response body. A full 1000-row page of seven short strings is far
#: below this; a larger body is refused rather than parsed.
MAX_RESPONSE_BYTES_V1: Final = 262_144

#: The last UTC day whose bar closes strictly before the untouched holdout boundary.
LAST_ADMISSIBLE_DAY_V1: Final = UNTOUCHED_HOLDOUT_BOUNDARY_V1.date() - timedelta(days=2)
#: Proposed scope window: 55 warmup days before the development span, then the span.
PROPOSED_START_DAY_V1: Final = date(2025, 6, 26)
PROPOSED_END_DAY_V1: Final = date(2026, 8, 18)
#: Symbol priority: BTC first, then ETH and SOL.
SYMBOL_PRIORITY_V1: Final = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
EXCLUDED_FROM_SCOPE_V1: Final = (
    "/v5/market/mark-price-kline", "/v5/market/index-price-kline", "/v5/market/funding/history",
    "interval 1..720 (minute execution slices)", "any private or account endpoint",
)


class NativeDailyBarError(ValueError):
    """Any contract, integrity, completeness or holdout violation. Always fail closed."""


@dataclass(frozen=True, slots=True)
class DailyBarV1:
    symbol: str
    utc_day: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    provider_volume: Decimal
    provider_turnover: Decimal

    @property
    def bar_open_at(self) -> datetime:
        return datetime.combine(self.utc_day, datetime.min.time(), tzinfo=UTC)

    @property
    def bar_close_at(self) -> datetime:
        return self.bar_open_at + timedelta(days=1)


@dataclass(frozen=True, slots=True)
class DailyKlinePageV1:
    symbol: str
    retrieved_at: datetime
    raw_page_sha256: str
    raw_page_bytes: int
    bars: tuple[DailyBarV1, ...]


def _day_open_millis(day: date) -> int:
    return int(datetime.combine(day, datetime.min.time(), tzinfo=UTC).timestamp() * 1000)


def _check_window(symbol: str, start_day: date, end_day: date) -> None:
    if symbol not in UNIVERSE_SYMBOLS_V1:
        raise NativeDailyBarError("symbol_outside_closed_universe")
    if end_day < start_day:
        raise NativeDailyBarError("window_end_before_start")
    if end_day > LAST_ADMISSIBLE_DAY_V1:
        raise NativeDailyBarError("window_reaches_untouched_holdout")


def _price(text: str, name: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise NativeDailyBarError(f"unparseable_{name}") from error
    if not value.is_finite() or value <= 0:
        raise NativeDailyBarError(f"non_positive_or_non_finite_{name}")
    return value


def _amount(text: str, name: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise NativeDailyBarError(f"unparseable_{name}") from error
    if not value.is_finite() or value < 0:
        raise NativeDailyBarError(f"negative_or_non_finite_{name}")
    return value


def parse_daily_kline_page_v1(
    body: bytes, *, symbol: str, start_day: date, end_day: date, retrieved_at: datetime,
) -> DailyKlinePageV1:
    """Parse one ``/v5/market/kline`` ``interval=D`` response body strictly."""
    _check_window(symbol, start_day, end_day)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise NativeDailyBarError("retrieved_at_requires_timezone")
    if len(body) > MAX_RESPONSE_BYTES_V1:
        raise NativeDailyBarError("response_exceeds_byte_bound")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise NativeDailyBarError("response_not_json") from error
    if not isinstance(payload, Mapping) or payload.get("retCode") != 0:
        raise NativeDailyBarError("provider_error_or_unexpected_shape")
    result = payload.get("result")
    if not isinstance(result, Mapping) or not isinstance(result.get("list"), list):
        raise NativeDailyBarError("unexpected_result_shape")
    if result.get("category") != CATEGORY_V1 or result.get("symbol") != symbol:
        raise NativeDailyBarError("category_or_symbol_mismatch")
    first, last = _day_open_millis(start_day), _day_open_millis(end_day)
    seen: set[date] = set()
    bars: list[DailyBarV1] = []
    for row in result["list"]:
        if (not isinstance(row, list) or len(row) != ROW_FIELDS_V1
                or not all(isinstance(cell, str) and cell.strip() for cell in row)):
            raise NativeDailyBarError("unexpected_kline_row_shape")
        if not row[0].isdigit():
            raise NativeDailyBarError("unparseable_start_time")
        start_ms = int(row[0])
        if start_ms % DAY_MILLIS:
            raise NativeDailyBarError("start_time_not_aligned_to_utc_midnight")
        if not first <= start_ms <= last:
            raise NativeDailyBarError("bar_outside_requested_window")
        day = datetime.fromtimestamp(start_ms / 1000, tz=UTC).date()
        if day in seen:
            raise NativeDailyBarError("duplicate_utc_day")
        seen.add(day)
        open_, high, low, close = (_price(row[i], name) for i, name in
                                   ((1, "open"), (2, "high"), (3, "low"), (4, "close")))
        if not (low <= min(open_, close) and max(open_, close) <= high):
            raise NativeDailyBarError("ohlc_bounds_inconsistent")
        bar = DailyBarV1(symbol, day, open_, high, low, close,
                         _amount(row[5], "volume"), _amount(row[6], "turnover"))
        if bar.bar_close_at > retrieved_at:
            raise NativeDailyBarError("bar_not_closed_at_retrieval")
        if bar.bar_close_at >= UNTOUCHED_HOLDOUT_BOUNDARY_V1:
            raise NativeDailyBarError("bar_reaches_untouched_holdout")  # pragma: no cover - window guard
        bars.append(bar)
    bars.sort(key=lambda item: item.utc_day)
    return DailyKlinePageV1(symbol, retrieved_at.astimezone(UTC), hashlib.sha256(body).hexdigest(),
                            len(body), tuple(bars))


def missing_days_v1(pages: Iterable[DailyKlinePageV1], *, start_day: date, end_day: date) -> list[date]:
    present = {bar.utc_day for page in pages for bar in page.bars}
    return [start_day + timedelta(days=offset) for offset in range((end_day - start_day).days + 1)
            if start_day + timedelta(days=offset) not in present]


def write_daily_bar_frame_v1(
    store: ResearchFrameStoreV1, pages: Sequence[DailyKlinePageV1], *, symbol: str, start_day: date,
    end_day: date, scope_sha256: str,
) -> FrameManifestV1:
    """Write one complete symbol scope as a content-addressed T1 frame, or refuse."""
    _check_window(symbol, start_day, end_day)
    if not pages or any(page.symbol != symbol for page in pages):
        raise NativeDailyBarError("pages_missing_or_for_another_symbol")
    rows: dict[date, tuple[object, ...]] = {}
    for page in pages:
        for bar in page.bars:
            if not start_day <= bar.utc_day <= end_day:
                raise NativeDailyBarError("bar_outside_frame_scope")
            if bar.utc_day in rows:
                raise NativeDailyBarError("duplicate_utc_day_across_pages")
            rows[bar.utc_day] = (
                symbol, bar.utc_day.isoformat(), bar.bar_open_at, bar.bar_close_at, None, page.retrieved_at,
                bar.open, bar.high, bar.low, bar.close, bar.provider_volume, bar.provider_turnover,
                SOURCE_CONTRACT_V1, page.raw_page_sha256,
            )
    if missing_days_v1(pages, start_day=start_day, end_day=end_day):
        raise NativeDailyBarError("scope_incomplete_missing_utc_days")
    lineage = {
        "source_contract": SOURCE_CONTRACT_V1,
        "evidence_tier": EVIDENCE_TIER_V1,
        "claim_ceiling": CLAIM_CEILING_V1,
        "symbol": symbol,
        "start_day": start_day.isoformat(),
        "end_day": end_day.isoformat(),
        "acquisition_scope_sha256": scope_sha256,
        "raw_pages": [{"sha256": sha, "bytes": size}
                      for sha, size in sorted({(page.raw_page_sha256, page.raw_page_bytes) for page in pages})],
        "published_semantics": PUBLISHED_SEMANTICS_SOURCE_V1,
    }
    return store.write_frame(T1_NATIVE_DAILY_OHLCV_FRAME, (rows[day] for day in sorted(rows)), lineage=lineage)


def query_daily_bars_v1(
    store: ResearchFrameStoreV1, manifest: FrameManifestV1, *, start_day: date, end_day: date,
) -> list[tuple[str, str, Decimal, Decimal, Decimal, Decimal]]:
    """``(symbol, utc_day, open, high, low, close)`` through DuckDB, after full verification.

    DuckDB only filters and orders; it performs no arithmetic on the decimals.
    """
    import duckdb

    if manifest.frame_kind != T1_NATIVE_DAILY_OHLCV_FRAME.kind:
        raise NativeDailyBarError("manifest_is_not_a_native_daily_frame")
    if end_day < start_day or end_day > LAST_ADMISSIBLE_DAY_V1:
        raise NativeDailyBarError("query_window_invalid_or_reaches_holdout")
    store.verify(manifest)
    source = store.duckdb_relation_sql(manifest)  # store-built read_parquet over verified object paths
    connection = duckdb.connect()
    try:
        rows = connection.execute(
            f"SELECT symbol, utc_day, open, high, low, close FROM {source} "  # nosec B608
            "WHERE utc_day >= ? AND utc_day <= ? ORDER BY symbol, bar_open_at",
            [start_day.isoformat(), end_day.isoformat()],
        ).fetchall()
    finally:
        connection.close()
    return [(str(r[0]), str(r[1]), r[2], r[3], r[4], r[5]) for r in rows]


def _sha(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_acquisition_scope_v1(
    *, symbols: Sequence[str] = ("BTCUSDT",), start_day: date = PROPOSED_START_DAY_V1,
    end_day: date = PROPOSED_END_DAY_V1,
) -> dict[str, Any]:
    """The exact bounded request list a separate owner authorization would cover.

    Building it performs no call and grants nothing: ``authorization`` is always
    ``NOT_AUTHORIZED`` here.
    """
    if not symbols or len(set(symbols)) != len(symbols):
        raise NativeDailyBarError("symbols_empty_or_duplicated")
    ordered = [symbol for symbol in SYMBOL_PRIORITY_V1 if symbol in symbols]
    if list(symbols) != ordered:
        raise NativeDailyBarError("symbols_must_follow_btc_eth_sol_priority")
    requests: list[dict[str, Any]] = []
    for symbol in symbols:
        _check_window(symbol, start_day, end_day)
        window_start = start_day
        while window_start <= end_day:
            window_end = min(end_day, window_start + timedelta(days=PAGE_LIMIT_V1 - 1))
            params = {
                "category": CATEGORY_V1, "symbol": symbol, "interval": INTERVAL_V1,
                "start": str(_day_open_millis(window_start)),
                "end": str(_day_open_millis(window_end) + DAY_MILLIS - 1),
                "limit": str(PAGE_LIMIT_V1),
            }
            requests.append({
                "method": "GET", "host": HOST_V1, "path": PATH_V1, "params": params,
                "first_day": window_start.isoformat(), "last_day": window_end.isoformat(),
                "expected_rows": (window_end - window_start).days + 1,
                "max_response_bytes": MAX_RESPONSE_BYTES_V1,
            })
            window_start = window_end + timedelta(days=1)
    days = (end_day - start_day).days + 1
    body = {
        "schema_version": SCOPE_SCHEMA_VERSION_V1,
        "source_contract": SOURCE_CONTRACT_V1,
        "evidence_tier": EVIDENCE_TIER_V1,
        "claim_ceiling": CLAIM_CEILING_V1,
        "symbols": list(symbols),
        "start_day": start_day.isoformat(),
        "end_day": end_day.isoformat(),
        "days_per_symbol": days,
        "expected_rows_total": days * len(symbols),
        "requests": requests,
        "request_count": len(requests),
        "max_total_response_bytes": len(requests) * MAX_RESPONSE_BYTES_V1,
        "execution_rules": {
            "concurrency": 1,
            "automatic_retries": 0,
            "owner_dispatched_reruns_per_request": 1,
            "unauthenticated_public_endpoint_only": True,
            "holdout_last_admissible_day": LAST_ADMISSIBLE_DAY_V1.isoformat(),
        },
        "excluded": list(EXCLUDED_FROM_SCOPE_V1),
        "storage": {
            "frames": "content-addressed Parquet (research_data_plane_v1), one frame per symbol scope",
            "postgresql": "catalogue metadata and research results only; no bar rows in the database",
        },
        "requires": [
            "owner acceptance of the Bybit public REST terms for exactly this scope",
            "owner authorization naming this scope_sha256",
        ],
        "authorization": "NOT_AUTHORIZED",
    }
    return {**body, "scope_sha256": _sha(body)}
