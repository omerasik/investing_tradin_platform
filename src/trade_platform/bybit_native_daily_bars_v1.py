"""Phase 2A-2 -- native Bybit V5 daily (UTC) kline source contract and its offline research path.

``RESEARCH_ONLY``. No network code: this module never calls a provider. It defines

* the **source contract** ``bybit-v5-rest-native-daily-kline-v1``: what one public REST
  response of ``GET /v5/market/kline`` (``category=linear``, ``interval=D``) must look like
  to be accepted, and what it may claim;
* the **acquisition scope**: the exact bounded request list a separate owner authorization
  would cover, each request with its own identity. Building it authorizes nothing;
* a strict **parser** bound to one request of a verified scope;
* the **frame path**: recorded responses for one symbol of a verified scope are re-parsed
  from their raw bytes and written as a content-addressed Parquet frame
  (:data:`research_data_plane_v1.NATIVE_DAILY_OHLCV_FRAME`), read back through DuckDB.
  PostgreSQL stays reserved for catalogue metadata and research results.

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

Scope and request identity
--------------------------
A scope is valid only if it equals, field for field, the canonical scope rebuilt from its
own symbols and window (:func:`verify_acquisition_scope_v1`), so a hand-edited host, path,
parameter or hash is refused even when its hashes were recomputed. Every request carries a
``request_sha256``; a recorded response names the request it answers, and a frame is
written only when the responses cover exactly that symbol's requests, once each.

Provenance and claims
---------------------
The writer never trusts parsed objects: it re-parses every raw body itself. A response's
SHA-256 proves the bytes, not their market origin. ``data_origin`` is explicit:
``SYNTHETIC_FIXTURE`` frames are ``T0_SYNTHETIC`` with no market claim. A recorded provider
response could carry at most ``T1_RETROSPECTIVE`` (descriptive only, ``market_knowledge_at``
NULL), and only from a reviewed, owner-authorized runner, which does not exist: this module
refuses that origin. The future runner must retain the immutable raw response bytes with the
request, retrieval instant, HTTP status and manifest identity; enforce a streamed byte cap
and a timeout; refuse redirects and any non-200 status (403 geo/IP blocks included); make no
automatic retry; and need no new privilege. These bars are never aggregated verified
1-minute data; an archive-derived daily path is a separate, T2-capable contract.

Eligibility (unresolved)
------------------------
Bybit's V5 integration guide lists regional mainnet hosts and states "EEA users: use
https://api.bybit.eu for mainnet", noting the EU site API only supports "Connect to
Third-Party Applications" for API broker users
(https://bybit-exchange.github.io/docs/v5/guide, retrieved 2026-12-14). Whether
unauthenticated public market data from ``api.bybit.com`` may be used by an EEA-resident
owner is not established; a successful HTTP response is not permission. The scope records
this as ``UNRESOLVED`` and never switches host silently: a different host or source is a
different scope with a new identity and a new owner acceptance.

Fail-closed rules
-----------------
A response is refused on: a non-zero ``retCode``; a category or symbol other than requested;
a row that is not exactly seven non-empty strings; a ``startTime`` that is not ASCII digits or
not aligned; a price or amount that is not a plain ASCII decimal;
a duplicate day; a day outside the request window; a bar not closed by the retrieval
instant; a bar closing at or after the untouched holdout boundary; any non-finite,
non-positive price or negative volume/turnover; ``low``/``high`` that do not bound ``open``
and ``close``; a body over the byte bound. A frame is refused unless every UTC day of the
scope window is present exactly once.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .market_data_source_admission_v1 import UNIVERSE_SYMBOLS_V1
from .research_data_plane_v1 import (
    NATIVE_DAILY_OHLCV_FRAME,
    FrameManifestV1,
    ResearchFrameStoreV1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

SOURCE_CONTRACT_V1: Final = "bybit-v5-rest-native-daily-kline-v1"
SCOPE_SCHEMA_VERSION_V1: Final = "bybit-native-daily-acquisition-scope-v1"
PROVIDER_EVIDENCE_TIER_V1: Final = "T1_RETROSPECTIVE"
PROVIDER_CLAIM_CEILING_V1: Final = "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM"
PUBLISHED_SEMANTICS_SOURCE_V1: Final = "https://bybit-exchange.github.io/docs/v5/market/kline"

ORIGIN_SYNTHETIC_FIXTURE: Final = "SYNTHETIC_FIXTURE"
ORIGIN_RECORDED_PROVIDER_RESPONSE: Final = "RECORDED_PROVIDER_RESPONSE"
_ORIGIN_CLAIMS: Final = {
    ORIGIN_SYNTHETIC_FIXTURE: ("T0_SYNTHETIC", "SYNTHETIC_FIXTURE_NO_MARKET_CLAIM"),
}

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
#: Per-request wall-clock bound for the future runner (operational, not economic).
REQUEST_TIMEOUT_SECONDS_V1: Final = 30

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
HOST_ELIGIBILITY_V1: Final = {
    "status": "UNRESOLVED",
    "finding": ("Bybit V5 guide: 'EEA users: use https://api.bybit.eu for mainnet' (EU site API only "
                "supports 'Connect to Third-Party Applications' for API broker users)."),
    "source": "https://bybit-exchange.github.io/docs/v5/guide",
    "retrieved_on": "2026-12-14",
    "public_terms_reviewed_2026_12_15": [
        (
            "announcements.bybit.com notice of 2026-06-29: access to certain Bybit Global services is progressively "
            "limited for residents of 28 EEA countries (not Malta), who are directed to Bybit EU; API and market "
            "data are not addressed"
        ),
        (
            "bybit.com Service-Restricted-Countries: EEA and Belgium are not listed; the page does not say whether "
            "it covers website or API access"
        ),
        "bybit.com API Terms (legal/service-specific-terms/API-Terms): text not machine-readable here; unread",
        (
            "a bybit.com Terms and Conditions PDF effective 2026-10-16 (entity naming unclear) forbids automated "
            "harvesting and scraping of Site content, limits use to own account or internal business purposes, "
            "and forbids further distribution without consent; applicability to an EEA resident not established"
        ),
    ],
    "question": ("May an EEA (Belgium) resident owner use unauthenticated public market data from "
                 "api.bybit.com for private research? Successful HTTP is not permission."),
    "rule": "no silent host or source switch; a different host or source is a new scope and acceptance",
}


class NativeDailyBarError(ValueError):
    """Any contract, identity, integrity, completeness or holdout violation. Always fail closed."""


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
    request_sha256: str
    retrieved_at: datetime
    raw_page_sha256: str
    raw_page_bytes: int
    bars: tuple[DailyBarV1, ...]


@dataclass(frozen=True, slots=True)
class RecordedResponseV1:
    """One response body as recorded, naming the scope request it answers."""

    request_sha256: str
    retrieved_at: datetime
    body: bytes


def _sha(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _day_open_millis(day: date) -> int:
    return int(datetime.combine(day, datetime.min.time(), tzinfo=UTC).timestamp() * 1000)


def _check_window(symbol: str, start_day: date, end_day: date) -> None:
    if symbol not in UNIVERSE_SYMBOLS_V1:
        raise NativeDailyBarError("symbol_outside_closed_universe")
    if end_day < start_day:
        raise NativeDailyBarError("window_end_before_start")
    if end_day > LAST_ADMISSIBLE_DAY_V1:
        raise NativeDailyBarError("window_reaches_untouched_holdout")


# ---------------------------------------------------------------------------
# Scope
# ---------------------------------------------------------------------------


def build_acquisition_scope_v1(
    *, symbols: Sequence[str] = ("BTCUSDT",), start_day: date = PROPOSED_START_DAY_V1,
    end_day: date = PROPOSED_END_DAY_V1,
) -> dict[str, Any]:
    """The exact bounded request list a separate owner authorization would cover.

    Building it performs no call and grants nothing: ``authorization`` is always
    ``NOT_AUTHORIZED`` here, and host eligibility is ``UNRESOLVED``.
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
            request: dict[str, Any] = {
                "method": "GET", "host": HOST_V1, "path": PATH_V1,
                "params": {
                    "category": CATEGORY_V1, "symbol": symbol, "interval": INTERVAL_V1,
                    "start": str(_day_open_millis(window_start)),
                    "end": str(_day_open_millis(window_end) + DAY_MILLIS - 1),
                    "limit": str(PAGE_LIMIT_V1),
                },
                "first_day": window_start.isoformat(), "last_day": window_end.isoformat(),
                "expected_rows": (window_end - window_start).days + 1,
                "max_response_bytes": MAX_RESPONSE_BYTES_V1,
            }
            requests.append({**request, "request_sha256": _sha(request)})
            window_start = window_end + timedelta(days=1)
    days = (end_day - start_day).days + 1
    body = {
        "schema_version": SCOPE_SCHEMA_VERSION_V1,
        "source_contract": SOURCE_CONTRACT_V1,
        "evidence_tier_if_recorded_from_provider": PROVIDER_EVIDENCE_TIER_V1,
        "claim_ceiling": PROVIDER_CLAIM_CEILING_V1,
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
            "timeout_seconds": REQUEST_TIMEOUT_SECONDS_V1,
            "streamed_byte_cap": MAX_RESPONSE_BYTES_V1,
            "follow_redirects": False,
            "accept_status": 200,
            "refuse": "any non-200 status, 403 geo/IP blocks included; any redirect",
            "retain": ["raw response bytes", "request and request_sha256", "retrieval instant",
                       "HTTP status", "frame manifest identity"],
            "unauthenticated_public_endpoint_only": True,
            "new_privileges": "none",
            "holdout_last_admissible_day": LAST_ADMISSIBLE_DAY_V1.isoformat(),
        },
        "host_eligibility": copy.deepcopy(HOST_ELIGIBILITY_V1),
        "excluded": list(EXCLUDED_FROM_SCOPE_V1),
        "storage": {
            "frames": "content-addressed Parquet (research_data_plane_v1), one frame per symbol scope",
            "postgresql": "catalogue metadata and research results only; no bar rows in the database",
        },
        "requires": [
            "owner determination of host eligibility for an EEA-resident owner (host_eligibility)",
            "owner acceptance of the Bybit public REST terms for exactly this scope",
            "owner authorization naming this scope_sha256",
            "a reviewed runner meeting execution_rules (not built)",
        ],
        "authorization": "NOT_AUTHORIZED",
    }
    return {**body, "scope_sha256": _sha(body)}


def verify_acquisition_scope_v1(scope: Mapping[str, Any]) -> dict[str, Any]:
    """Return the canonical scope iff ``scope`` equals it exactly; otherwise refuse."""
    try:
        symbols = tuple(scope["symbols"])
        start_day = date.fromisoformat(str(scope["start_day"]))
        end_day = date.fromisoformat(str(scope["end_day"]))
    except (KeyError, TypeError, ValueError) as error:
        raise NativeDailyBarError("scope_malformed") from error
    canonical = build_acquisition_scope_v1(symbols=symbols, start_day=start_day, end_day=end_day)
    if dict(scope) != canonical:
        raise NativeDailyBarError("scope_not_canonical_or_tampered")
    return canonical


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


#: A plain ASCII decimal as Bybit publishes it. ``Decimal()`` alone would also accept
#: surrounding whitespace, digit-group underscores, exponents, NaN and Infinity.
_PLAIN_DECIMAL_V1: Final = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


def _decimal(text: str, name: str) -> Decimal:
    if not _PLAIN_DECIMAL_V1.fullmatch(text):
        raise NativeDailyBarError(f"unparseable_{name}")
    try:
        return Decimal(text)
    except InvalidOperation as error:  # pragma: no cover - the pattern admits only valid decimals
        raise NativeDailyBarError(f"unparseable_{name}") from error


def _price(text: str, name: str) -> Decimal:
    value = _decimal(text, name)
    if value <= 0:
        raise NativeDailyBarError(f"non_positive_or_non_finite_{name}")
    return value


def _amount(text: str, name: str) -> Decimal:
    value = _decimal(text, name)
    if value < 0:
        raise NativeDailyBarError(f"negative_or_non_finite_{name}")
    return value


def parse_daily_kline_page_v1(
    body: bytes, *, request: Mapping[str, Any], retrieved_at: datetime,
) -> DailyKlinePageV1:
    """Parse one ``interval=D`` response body against one request of a verified scope."""
    try:
        params = request["params"]
        symbol = str(params["symbol"])
        start_day = date.fromisoformat(str(request["first_day"]))
        end_day = date.fromisoformat(str(request["last_day"]))
        request_sha256 = str(request["request_sha256"])
    except (KeyError, TypeError, ValueError) as error:
        raise NativeDailyBarError("request_malformed") from error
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
        if not (row[0].isascii() and row[0].isdigit()):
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
    return DailyKlinePageV1(symbol, request_sha256, retrieved_at.astimezone(UTC),
                            hashlib.sha256(body).hexdigest(), len(body), tuple(bars))


def missing_days_v1(pages: Iterable[DailyKlinePageV1], *, start_day: date, end_day: date) -> list[date]:
    present = {bar.utc_day for page in pages for bar in page.bars}
    return [start_day + timedelta(days=offset) for offset in range((end_day - start_day).days + 1)
            if start_day + timedelta(days=offset) not in present]


# ---------------------------------------------------------------------------
# Frames
# ---------------------------------------------------------------------------


def write_daily_bar_frame_v1(
    store: ResearchFrameStoreV1, responses: Sequence[RecordedResponseV1], *, scope: Mapping[str, Any],
    symbol: str, origin: str,
) -> FrameManifestV1:
    """Write one symbol of a verified scope as a content-addressed frame, or refuse.

    The trusted boundary: the scope must be canonical, the responses must answer exactly
    that symbol's requests (once each), and every body is re-parsed here from its bytes.
    """
    if origin not in _ORIGIN_CLAIMS:
        raise NativeDailyBarError("provider_origin_requires_reviewed_authorized_runner_not_built")
    tier, ceiling = _ORIGIN_CLAIMS[origin]
    canonical = verify_acquisition_scope_v1(scope)
    if symbol not in canonical["symbols"]:
        raise NativeDailyBarError("symbol_not_in_scope")
    expected = {item["request_sha256"]: item for item in canonical["requests"] if item["params"]["symbol"] == symbol}
    named = [response.request_sha256 for response in responses]
    if len(named) != len(set(named)) or set(named) != set(expected):
        raise NativeDailyBarError("responses_do_not_match_scope_requests_exactly")
    pages = [parse_daily_kline_page_v1(response.body, request=expected[response.request_sha256],
                                       retrieved_at=response.retrieved_at) for response in responses]
    start_day = date.fromisoformat(canonical["start_day"])
    end_day = date.fromisoformat(canonical["end_day"])
    rows: dict[date, tuple[object, ...]] = {}
    for page in pages:
        for bar in page.bars:
            if bar.symbol != symbol or bar.utc_day in rows:
                raise NativeDailyBarError("foreign_symbol_or_duplicate_utc_day_across_pages")
            rows[bar.utc_day] = (
                symbol, bar.utc_day.isoformat(), bar.bar_open_at, bar.bar_close_at, None, page.retrieved_at,
                bar.open, bar.high, bar.low, bar.close, bar.provider_volume, bar.provider_turnover,
                SOURCE_CONTRACT_V1, origin, page.request_sha256, page.raw_page_sha256,
            )
    if missing_days_v1(pages, start_day=start_day, end_day=end_day):
        raise NativeDailyBarError("scope_incomplete_missing_utc_days")
    lineage = {
        "source_contract": SOURCE_CONTRACT_V1,
        "data_origin": origin,
        "evidence_tier": tier,
        "claim_ceiling": ceiling,
        "origin_note": "a body hash proves the bytes, not their market origin",
        "symbol": symbol,
        "start_day": start_day.isoformat(),
        "end_day": end_day.isoformat(),
        "acquisition_scope_sha256": canonical["scope_sha256"],
        "pages": [{"request_sha256": page.request_sha256, "raw_sha256": page.raw_page_sha256,
                   "bytes": page.raw_page_bytes, "retrieved_at": page.retrieved_at.isoformat()}
                  for page in sorted(pages, key=lambda item: item.request_sha256)],
        "published_semantics": PUBLISHED_SEMANTICS_SOURCE_V1,
    }
    return store.write_frame(NATIVE_DAILY_OHLCV_FRAME, (rows[day] for day in sorted(rows)), lineage=lineage)


def query_daily_bars_v1(
    store: ResearchFrameStoreV1, manifest: FrameManifestV1, *, start_day: date, end_day: date,
) -> list[tuple[str, str, Decimal, Decimal, Decimal, Decimal, str]]:
    """``(symbol, utc_day, open, high, low, close, data_origin)`` through DuckDB, after full verification.

    DuckDB only filters and orders; it performs no arithmetic on the decimals.
    """
    import duckdb

    if manifest.frame_kind != NATIVE_DAILY_OHLCV_FRAME.kind:
        raise NativeDailyBarError("manifest_is_not_a_native_daily_frame")
    if end_day < start_day or end_day > LAST_ADMISSIBLE_DAY_V1:
        raise NativeDailyBarError("query_window_invalid_or_reaches_holdout")
    store.verify(manifest)
    source = store.duckdb_relation_sql(manifest)  # store-built read_parquet over verified object paths
    connection = duckdb.connect()
    try:
        rows = connection.execute(
            f"SELECT symbol, utc_day, open, high, low, close, data_origin FROM {source} "  # nosec B608
            "WHERE utc_day >= ? AND utc_day <= ? ORDER BY symbol, bar_open_at",
            [start_day.isoformat(), end_day.isoformat()],
        ).fetchall()
    finally:
        connection.close()
    return [(str(r[0]), str(r[1]), r[2], r[3], r[4], r[5], str(r[6])) for r in rows]


AUTHORIZATION_SCHEMA_VERSION_V1: Final = "bybit-native-daily-authorization-request-v1"


def build_authorization_request_v1(scope: Mapping[str, Any]) -> dict[str, Any]:
    """The owner authorization record for one verified scope, with every owner field unfilled.

    It grants nothing: it lists what the owner must state before any request may run.
    """
    canonical = verify_acquisition_scope_v1(scope)
    body = {
        "schema_version": AUTHORIZATION_SCHEMA_VERSION_V1,
        "scope_sha256": canonical["scope_sha256"],
        "requests": [{"request_sha256": item["request_sha256"], "method": item["method"], "host": item["host"],
                      "path": item["path"], "params": item["params"], "expected_rows": item["expected_rows"],
                      "max_response_bytes": item["max_response_bytes"]} for item in canonical["requests"]],
        "claim_if_executed": {"evidence_tier": PROVIDER_EVIDENCE_TIER_V1, "claim_ceiling": PROVIDER_CLAIM_CEILING_V1},
        "owner_must_state": {
            "host_eligibility_determination": "REQUIRED (permitted for an EEA resident, with its source)",
            "terms_reviewed": "REQUIRED (document, version or effective date, read on)",
            "terms_accepted_for_exactly_this_scope": "REQUIRED",
            "authorized_by": "REQUIRED",
            "authorized_on": "REQUIRED",
        },
        "still_required_after_owner_statement": ["a reviewed runner meeting the scope's execution_rules (not built)"],
        "status": "AWAITING_OWNER_NOT_AUTHORIZED",
    }
    return {**body, "authorization_request_sha256": _sha(body)}
