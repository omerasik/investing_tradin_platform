"""Phase 2A-2 -- Binance Vision USD-M daily kline archive source contract (offline only).

``RESEARCH_ONLY``. No network code: this module never downloads anything. It is a
*distinct* source contract, not a substitute for the Bybit contract in
:mod:`bybit_native_daily_bars_v1`: a different venue (Binance USD-M futures), a different
access path (published archive files, not REST), its own scope identity and its own owner
authorization. Bars from the two venues are never spliced.

It defines

* the **source contract** ``binance-vision-um-daily-kline-v1``: what one published
  ``1d`` kline archive file (ZIP plus its ``.CHECKSUM``) must look like to be accepted;
* the **acquisition scope**: the exact file list a separate owner authorization would
  cover, each file request with its own identity. Building it authorizes nothing;
* a strict **parser** bound to one file request of a verified scope;
* the **frame path**: synthetic archive files for one symbol of a verified scope are
  re-verified and re-parsed from their bytes and written as a
  :data:`research_data_plane_v1.NATIVE_DAILY_OHLCV_FRAME` frame, read back through
  DuckDB via :func:`bybit_native_daily_bars_v1.query_daily_bars_v1`.

Publisher-stated layout (kept apart from anything checked or inferred here)
---------------------------------------------------------------------------
From the publisher's repository (``binance/binance-public-data``, README and
``python/utility.py`` / ``python/download-kline.py``, read 2026-12-15):
USD-M futures kline files come from ``/fapi/v1/klines``; ``1d`` is a daily and a monthly
interval; files live under ``data/futures/um/{daily|monthly}/klines/<SYMBOL>/1d/`` and are
named ``<SYMBOL>-1d-<YYYY-MM-DD>.zip`` (daily) or ``<SYMBOL>-1d-<YYYY-MM>.zip`` (monthly),
each with ``<file>.zip.CHECKSUM`` beside it (SHA-256, checked with ``sha256sum -c``); the
columns are ``Open time, Open, High, Low, Close, Volume, Close time, Quote asset volume,
Number of trades, Taker buy base asset volume, Taker buy quote asset volume, Ignore``; the
futures example uses millisecond times (only SPOT moved to microseconds in 2025); new
daily files appear the next day, monthly files on the first Monday of the month; archived
files "may be updated at a later date".

Checked, never assumed (not published): the ZIP holds exactly one member named after the
file with ``.csv``; there is no header row (a header row is refused until an authorized
retrieval shows otherwise, and then the contract is revised, not relaxed); open times are
13-digit milliseconds aligned to UTC midnight; ``Close time`` is open time plus one day
minus one millisecond. ``Volume`` and ``Quote asset volume`` are stored verbatim as
``provider_volume`` and ``provider_turnover``; no unit is inferred. ``Number of trades``,
the taker-buy columns and ``Ignore`` are validated for presence only and not stored.

Holdout
-------
A monthly file covers its whole month, so the month containing the untouched holdout
boundary is never requested: its days up to the last admissible day are daily files.
Partial months at the window start are daily files too, so every requested file covers
only days inside the scope window and no file carries holdout bars.

Rights (owner confirmation required; this is a recorded reading, not legal advice)
-------------------------------------------------------------------------------
:data:`RIGHTS_V1` is the reading of an older text; the terms approved on 2026-12-24 are in ``binance_vision_um_history_v1``. It records the Binance Vision Dataset Terms v1.0 (last updated
2026-08-26) as read on 2026-12-15, with the SHA-256 of the text read. CC BY-NC-SA 4.0
(clause 3.1); permitted uses include "algorithmic historical backtesting for purely
personal non-production research" (4.1); live proprietary trading execution, commercial
order generation and paid signals are excluded (4.2), as are licensing, selling,
hosting or commercial exploitation (4.3) and commercial integration (4.4). Whether this
platform's use fits 4.1 (a purpose description, not a legal eligibility finding), whether
the Binance Terms of Use (which the dataset terms are subject to, clause 1.2, and whose
prohibited-countries list was not machine-readable) admit an EEA (Belgium) resident, and
whether private cloud processing and indefinite retention are permitted given clause 4.3
("host") and the incorporated Terms of Use, are owner determinations that need current
documentation or written provider confirmation. None is deemed permitted here. A file's SHA-256 proves its
bytes, not market origin; the publisher's ``.CHECKSUM`` proves transport integrity
against the same publisher, nothing more.

Provenance and claims
---------------------
``SYNTHETIC_FIXTURE`` frames are ``T0_SYNTHETIC`` with no market claim. A recorded
provider file could carry at most ``T1_RETROSPECTIVE`` (descriptive only,
``market_knowledge_at`` NULL; no publication lag is published) and only from a reviewed,
owner-authorized runner, which does not exist: this module refuses that origin.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .bybit_native_daily_bars_v1 import (
    LAST_ADMISSIBLE_DAY_V1,
    ORIGIN_SYNTHETIC_FIXTURE,
    PROPOSED_END_DAY_V1,
    PROPOSED_START_DAY_V1,
    PROVIDER_CLAIM_CEILING_V1,
    PROVIDER_EVIDENCE_TIER_V1,
    SYMBOL_PRIORITY_V1,
    DailyBarV1,
)
from .market_data_source_admission_v1 import UNIVERSE_SYMBOLS_V1
from .research_data_plane_v1 import (
    NATIVE_DAILY_OHLCV_FRAME,
    FrameManifestV1,
    ResearchFrameStoreV1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

SOURCE_CONTRACT_V1: Final = "binance-vision-um-daily-kline-v1"
SCOPE_SCHEMA_VERSION_V1: Final = "binance-vision-um-daily-acquisition-scope-v1"
AUTHORIZATION_SCHEMA_VERSION_V1: Final = "binance-vision-um-daily-authorization-request-v1"
PUBLISHED_LAYOUT_SOURCE_V1: Final = "https://github.com/binance/binance-public-data (README, python/utility.py)"

_ORIGIN_CLAIMS: Final = {
    ORIGIN_SYNTHETIC_FIXTURE: ("T0_SYNTHETIC", "SYNTHETIC_FIXTURE_NO_MARKET_CLAIM"),
}

HOST_V1: Final = "data.binance.vision"
MARKET_PATH_V1: Final = "/data/futures/um"
INTERVAL_V1: Final = "1d"
CSV_FIELDS_V1: Final = 12
DAY_MILLIS: Final = 86_400_000
#: Refusal bounds per file (operational, not economic). They cap what a runner may read; they
#: are not an estimate or guarantee of the actual compressed size of any published file.
MAX_ZIP_BYTES_V1: Final = 65_536
MAX_CSV_BYTES_V1: Final = 65_536
MAX_CHECKSUM_BYTES_V1: Final = 512
REQUEST_TIMEOUT_SECONDS_V1: Final = 30

RIGHTS_V1: Final = {
    "status": "OWNER_CONFIRMATION_REQUIRED",
    "terms_document": "https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md",
    "terms_version": "1.0",
    "terms_last_updated": "2026-08-26",
    "terms_read_on": "2026-12-15",
    "terms_text_sha256": "99c4921dbe023cd68c1a447775707d621453cc78aec6ac0bfe2e6c06a5114ee0",  # pragma: allowlist secret
    "provider_entity": "NEST EXCHANGE LIMITED (ADGM, FSRA), clause 1.3",
    "licence": "CC BY-NC-SA 4.0 (clause 3.1); bound on downloading, caching, querying or utilizing (3.2)",
    "permitted_use_clause_4_1": "algorithmic historical backtesting for purely personal non-production research",
    "excluded_uses": [
        "4.2 live proprietary trading execution, automated commercial order generation, paid signal distribution",
        "4.3 licensing, sub-licensing, selling, renting, leasing, hosting or commercially exploiting the data",
        "4.4 integration into commercial financial products, fund tools, paid newsletters or bot platforms",
        "8.2-8.3 implying Binance endorsement or using its marks",
        "9.2 de-anonymization of transaction identifiers",
    ],
    "cloud_processing": (
        "NOT_DETERMINED: the terms do not affirmatively permit private cloud processing; clause 4.3 "
        "forbids 'host' and clause 1.2 incorporates the general Terms of Use. A current, documented "
        "determination or written provider confirmation is required before any download or cloud processing"
    ),
    "retention": (
        "NOT_DETERMINED: clause 1.4 addresses amendments only and does not by itself permit indefinite "
        "retention; a documented determination or written provider confirmation is required"
    ),
    "redistribution": (
        "none planned; clause 4.5 requires attribution to Binance Vision and CC BY-NC-SA 4.0 for any "
        "redistributed derivative work"
    ),
    "access": "clauses 7.1-7.3: posted limits apply; no numeric limit is published in the README",
    "jurisdiction": (
        "clause 1.2 subjects these terms to the Binance Terms of Use; its eligibility clauses and the "
        "prohibited-countries list (binance.com/en/legal/list-of-prohibited-countries) are PDF-only and "
        "were not read; EEA (Belgium) eligibility is an owner determination"
    ),
    "governing_law": "clause 12 incorporates the Terms of Use arbitration and governing-law clauses (not read)",
    "purpose_note": (
        "'personal non-production research' describes the platform's purpose; it is not a legal "
        "eligibility finding"
    ),
    "owner_must_confirm": [
        "this platform's use is 'purely personal non-production research' (clause 4.1)",
        "an EEA (Belgium) resident may use the Datasets under the Binance Terms of Use",
        "a documented hosting, cloud-processing and retention determination, or written provider confirmation",
    ],
}

EXCLUDED_FROM_SCOPE_V1: Final = (
    "spot and COIN-M archives", "aggTrades, trades, bookTicker, metrics, funding and mark/index archives",
    "intervals other than 1d", "any monthly file whose month reaches the untouched holdout",
    "any authenticated or account endpoint",
)


class BinanceVisionDailyBarError(ValueError):
    """Any contract, identity, integrity, completeness, rights or holdout violation. Fail closed."""


@dataclass(frozen=True, slots=True)
class ArchiveFileV1:
    """One archive file as recorded, naming the scope request it answers."""

    request_sha256: str
    retrieved_at: datetime
    zip_bytes: bytes
    checksum_bytes: bytes


@dataclass(frozen=True, slots=True)
class ParsedArchiveFileV1:
    symbol: str
    request_sha256: str
    retrieved_at: datetime
    zip_sha256: str
    zip_bytes: int
    bars: tuple[DailyBarV1, ...]


def _sha(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _day_open_millis(day: date) -> int:
    return int(datetime.combine(day, datetime.min.time(), tzinfo=UTC).timestamp() * 1000)


def _month_end(day: date) -> date:
    first_next = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first_next - timedelta(days=1)


def _check_window(symbol: str, start_day: date, end_day: date) -> None:
    if symbol not in UNIVERSE_SYMBOLS_V1:
        raise BinanceVisionDailyBarError("symbol_outside_closed_universe")
    if end_day < start_day:
        raise BinanceVisionDailyBarError("window_end_before_start")
    if end_day > LAST_ADMISSIBLE_DAY_V1:
        raise BinanceVisionDailyBarError("window_reaches_untouched_holdout")


def _file_plan(start_day: date, end_day: date) -> list[tuple[str, date, date]]:
    """``(period, first_day, last_day)``: whole months inside the window are monthly files."""
    plan: list[tuple[str, date, date]] = []
    day = start_day
    while day <= end_day:
        month_end = _month_end(day)
        if day.day == 1 and month_end <= end_day:
            plan.append(("monthly", day, month_end))
            day = month_end + timedelta(days=1)
        else:
            plan.append(("daily", day, day))
            day += timedelta(days=1)
    return plan


def _file_name(symbol: str, period: str, first_day: date) -> str:
    stamp = first_day.strftime("%Y-%m") if period == "monthly" else first_day.isoformat()
    return f"{symbol}-{INTERVAL_V1}-{stamp}.zip"


# ---------------------------------------------------------------------------
# Scope
# ---------------------------------------------------------------------------


def build_acquisition_scope_v1(
    *, symbols: Sequence[str] = ("BTCUSDT",), start_day: date = PROPOSED_START_DAY_V1,
    end_day: date = PROPOSED_END_DAY_V1,
) -> dict[str, Any]:
    """The exact archive file list a separate owner authorization would cover.

    Building it performs no call and grants nothing: ``authorization`` is always
    ``NOT_AUTHORIZED`` and the rights record is ``OWNER_CONFIRMATION_REQUIRED``.
    """
    if not symbols or len(set(symbols)) != len(symbols):
        raise BinanceVisionDailyBarError("symbols_empty_or_duplicated")
    if list(symbols) != [symbol for symbol in SYMBOL_PRIORITY_V1 if symbol in symbols]:
        raise BinanceVisionDailyBarError("symbols_must_follow_btc_eth_sol_priority")
    requests: list[dict[str, Any]] = []
    for symbol in symbols:
        _check_window(symbol, start_day, end_day)
        for period, first_day, last_day in _file_plan(start_day, end_day):
            name = _file_name(symbol, period, first_day)
            directory = f"{MARKET_PATH_V1}/{period}/klines/{symbol}/{INTERVAL_V1}"
            request: dict[str, Any] = {
                "method": "GET", "host": HOST_V1, "symbol": symbol, "period": period,
                "path": f"{directory}/{name}", "checksum_path": f"{directory}/{name}.CHECKSUM",
                "file_name": name, "csv_member": name.removesuffix(".zip") + ".csv",
                "first_day": first_day.isoformat(), "last_day": last_day.isoformat(),
                "expected_rows": (last_day - first_day).days + 1,
                "max_zip_bytes": MAX_ZIP_BYTES_V1, "max_checksum_bytes": MAX_CHECKSUM_BYTES_V1,
            }
            requests.append({**request, "request_sha256": _sha(request)})
    days = (end_day - start_day).days + 1
    body = {
        "schema_version": SCOPE_SCHEMA_VERSION_V1,
        "source_contract": SOURCE_CONTRACT_V1,
        "venue_and_instrument": "BINANCE USD-M futures (perpetual symbol), interval 1d",
        "substitutes_nothing": "distinct from the Bybit scope; venues are never spliced",
        "evidence_tier_if_recorded_from_provider": PROVIDER_EVIDENCE_TIER_V1,
        "claim_ceiling": PROVIDER_CLAIM_CEILING_V1,
        "symbols": list(symbols),
        "start_day": start_day.isoformat(),
        "end_day": end_day.isoformat(),
        "days_per_symbol": days,
        "expected_rows_total": days * len(symbols),
        "requests": requests,
        "file_count": len(requests),
        "http_get_count": 2 * len(requests),
        "max_total_bytes_refusal_bound": len(requests) * (MAX_ZIP_BYTES_V1 + MAX_CHECKSUM_BYTES_V1),
        "actual_bytes": "unknown until an authorized retrieval; the bound is not an estimate",
        "execution_rules": {
            "concurrency": 1,
            "automatic_retries": 0,
            "owner_dispatched_reruns_per_file": 1,
            "timeout_seconds": REQUEST_TIMEOUT_SECONDS_V1,
            "streamed_byte_caps": {"zip": MAX_ZIP_BYTES_V1, "checksum": MAX_CHECKSUM_BYTES_V1},
            "follow_redirects": False,
            "accept_status": 200,
            "refuse": "any non-200 status (403 geo/IP blocks included); any redirect; a checksum mismatch",
            "retain": ["zip bytes", "CHECKSUM bytes", "request and request_sha256", "retrieval instant",
                       "HTTP status", "terms version and text hash", "frame manifest identity"],
            "unauthenticated_public_files_only": True,
            "new_privileges": "none",
            "storage": "no download or cloud processing until the rights record is determined; then private only",
            "holdout_last_admissible_day": LAST_ADMISSIBLE_DAY_V1.isoformat(),
        },
        "rights": copy.deepcopy(RIGHTS_V1),
        "excluded": list(EXCLUDED_FROM_SCOPE_V1),
        "storage": {
            "frames": "content-addressed Parquet (research_data_plane_v1), one frame per symbol scope",
            "postgresql": "catalogue metadata and research results only; no bar rows in the database",
        },
        "requires": [
            "owner confirmation that the use is purely personal non-production research (rights)",
            "owner determination of EEA eligibility under the Binance Terms of Use (rights)",
            "documented hosting/cloud-processing/retention determination or written provider confirmation (rights)",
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
        raise BinanceVisionDailyBarError("scope_malformed") from error
    canonical = build_acquisition_scope_v1(symbols=symbols, start_day=start_day, end_day=end_day)
    if dict(scope) != canonical:
        raise BinanceVisionDailyBarError("scope_not_canonical_or_tampered")
    return canonical


def build_authorization_request_v1(scope: Mapping[str, Any]) -> dict[str, Any]:
    """The owner authorization record for one verified scope, every owner field unfilled."""
    canonical = verify_acquisition_scope_v1(scope)
    body = {
        "schema_version": AUTHORIZATION_SCHEMA_VERSION_V1,
        "scope_sha256": canonical["scope_sha256"],
        "source_contract": SOURCE_CONTRACT_V1,
        "host": HOST_V1,
        "files": [{"request_sha256": item["request_sha256"], "path": item["path"],
                   "checksum_path": item["checksum_path"], "expected_rows": item["expected_rows"]}
                  for item in canonical["requests"]],
        "http_get_count": canonical["http_get_count"],
        "max_total_bytes_refusal_bound": canonical["max_total_bytes_refusal_bound"],
        "claim_if_executed": {"evidence_tier": PROVIDER_EVIDENCE_TIER_V1, "claim_ceiling": PROVIDER_CLAIM_CEILING_V1},
        "terms": {key: canonical["rights"][key] for key in
                  ("terms_document", "terms_version", "terms_last_updated", "terms_text_sha256")},
        "owner_must_state": {
            "personal_non_production_research_confirmation": "REQUIRED (clause 4.1)",
            "eea_eligibility_determination": "REQUIRED (under the Binance Terms of Use, with its source)",
            "hosting_processing_retention_determination": "REQUIRED (documented, or written provider confirmation)",
            "terms_accepted_for_exactly_this_scope": "REQUIRED",
            "authorized_by": "REQUIRED",
            "authorized_on": "REQUIRED",
        },
        "still_required_after_owner_statement": ["a reviewed runner meeting the scope's execution_rules (not built)"],
        "status": "AWAITING_OWNER_NOT_AUTHORIZED",
    }
    return {**body, "authorization_request_sha256": _sha(body)}


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_PLAIN_DECIMAL_V1: Final = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_MILLIS_V1: Final = re.compile(r"[0-9]{13}")
_CHECKSUM_LINE_V1: Final = re.compile(r"([0-9a-f]{64}) [ *](\S+)\n?")


def _decimal(text: str, name: str) -> Decimal:
    if not _PLAIN_DECIMAL_V1.fullmatch(text):
        raise BinanceVisionDailyBarError(f"unparseable_{name}")
    try:
        return Decimal(text)
    except InvalidOperation as error:  # pragma: no cover - the pattern admits only valid decimals
        raise BinanceVisionDailyBarError(f"unparseable_{name}") from error


def _millis(text: str, name: str) -> int:
    if not _MILLIS_V1.fullmatch(text):
        raise BinanceVisionDailyBarError(f"{name}_not_13_digit_milliseconds")
    return int(text)


def _verify_checksum(zip_bytes: bytes, checksum_bytes: bytes, file_name: str) -> str:
    if len(checksum_bytes) > MAX_CHECKSUM_BYTES_V1:
        raise BinanceVisionDailyBarError("checksum_exceeds_byte_bound")
    try:
        text = checksum_bytes.decode("ascii")
    except UnicodeDecodeError as error:
        raise BinanceVisionDailyBarError("checksum_not_ascii") from error
    match = _CHECKSUM_LINE_V1.fullmatch(text)
    if match is None:
        raise BinanceVisionDailyBarError("checksum_malformed")
    if match.group(2) != file_name:
        raise BinanceVisionDailyBarError("checksum_names_another_file")
    digest = hashlib.sha256(zip_bytes).hexdigest()
    if match.group(1) != digest:
        raise BinanceVisionDailyBarError("checksum_mismatch")
    return digest


def _read_member(zip_bytes: bytes, member: str) -> str:
    if len(zip_bytes) > MAX_ZIP_BYTES_V1:
        raise BinanceVisionDailyBarError("zip_exceeds_byte_bound")
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as error:
        raise BinanceVisionDailyBarError("not_a_zip_archive") from error
    with archive:
        infos = archive.infolist()
        if len(infos) != 1 or infos[0].filename != member:
            raise BinanceVisionDailyBarError("zip_must_hold_exactly_the_named_csv_member")
        if infos[0].file_size > MAX_CSV_BYTES_V1 or infos[0].flag_bits & 0x1:
            raise BinanceVisionDailyBarError("csv_member_too_large_or_encrypted")
        try:
            with archive.open(infos[0]) as handle:
                raw = handle.read(MAX_CSV_BYTES_V1 + 1)
        except (zipfile.BadZipFile, NotImplementedError, OSError) as error:
            raise BinanceVisionDailyBarError("zip_member_unreadable") from error
    if len(raw) > MAX_CSV_BYTES_V1:
        raise BinanceVisionDailyBarError("csv_member_too_large_or_encrypted")
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError as error:
        raise BinanceVisionDailyBarError("csv_not_ascii") from error


def parse_archive_file_v1(
    archive_file: ArchiveFileV1, *, request: Mapping[str, Any],
) -> ParsedArchiveFileV1:
    """Verify and parse one ``1d`` archive file against one request of a verified scope."""
    try:
        symbol = str(request["symbol"])
        first_day = date.fromisoformat(str(request["first_day"]))
        last_day = date.fromisoformat(str(request["last_day"]))
        file_name = str(request["file_name"])
        member = str(request["csv_member"])
        request_sha256 = str(request["request_sha256"])
    except (KeyError, TypeError, ValueError) as error:
        raise BinanceVisionDailyBarError("request_malformed") from error
    _check_window(symbol, first_day, last_day)
    if archive_file.request_sha256 != request_sha256:
        raise BinanceVisionDailyBarError("file_answers_another_request")
    retrieved_at = archive_file.retrieved_at
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise BinanceVisionDailyBarError("retrieved_at_requires_timezone")
    digest = _verify_checksum(archive_file.zip_bytes, archive_file.checksum_bytes, file_name)
    text = _read_member(archive_file.zip_bytes, member)
    lines = text.splitlines()
    if not lines:
        raise BinanceVisionDailyBarError("csv_empty")
    first, last = _day_open_millis(first_day), _day_open_millis(last_day)
    seen: set[date] = set()
    bars: list[DailyBarV1] = []
    for line in lines:
        cells = line.split(",")
        if len(cells) != CSV_FIELDS_V1 or not all(cells):
            raise BinanceVisionDailyBarError("unexpected_csv_row_shape")
        if not cells[0].isascii() or not cells[0].isdigit():
            raise BinanceVisionDailyBarError("header_or_non_numeric_open_time_refused")
        open_ms = _millis(cells[0], "open_time")
        close_ms = _millis(cells[6], "close_time")
        if open_ms % DAY_MILLIS:
            raise BinanceVisionDailyBarError("open_time_not_aligned_to_utc_midnight")
        if close_ms != open_ms + DAY_MILLIS - 1:
            raise BinanceVisionDailyBarError("close_time_is_not_open_plus_one_day")
        if not first <= open_ms <= last:
            raise BinanceVisionDailyBarError("bar_outside_requested_file_window")
        day = datetime.fromtimestamp(open_ms / 1000, tz=UTC).date()
        if day in seen:
            raise BinanceVisionDailyBarError("duplicate_utc_day")
        seen.add(day)
        open_, high, low, close = (_decimal(cells[i], name) for i, name in
                                   ((1, "open"), (2, "high"), (3, "low"), (4, "close")))
        if min(open_, high, low, close) <= 0:
            raise BinanceVisionDailyBarError("non_positive_price")
        if not (low <= min(open_, close) and max(open_, close) <= high):
            raise BinanceVisionDailyBarError("ohlc_bounds_inconsistent")
        volume, turnover = _decimal(cells[5], "volume"), _decimal(cells[7], "quote_asset_volume")
        if volume < 0 or turnover < 0:
            raise BinanceVisionDailyBarError("negative_volume_or_quote_asset_volume")
        if not (cells[8].isascii() and cells[8].isdigit()):
            raise BinanceVisionDailyBarError("unparseable_number_of_trades")
        for index, name in ((9, "taker_buy_base_asset_volume"), (10, "taker_buy_quote_asset_volume")):
            if _decimal(cells[index], name) < 0:
                raise BinanceVisionDailyBarError(f"negative_{name}")
        bar = DailyBarV1(symbol, day, open_, high, low, close, volume, turnover)
        if bar.bar_close_at > retrieved_at:
            raise BinanceVisionDailyBarError("bar_not_closed_at_retrieval")
        if bar.bar_close_at >= UNTOUCHED_HOLDOUT_BOUNDARY_V1:
            raise BinanceVisionDailyBarError("bar_reaches_untouched_holdout")  # pragma: no cover - window guard
        bars.append(bar)
    if len(bars) != (last_day - first_day).days + 1:
        raise BinanceVisionDailyBarError("file_incomplete_missing_utc_days")
    bars.sort(key=lambda item: item.utc_day)
    return ParsedArchiveFileV1(symbol, request_sha256, retrieved_at.astimezone(UTC), digest,
                               len(archive_file.zip_bytes), tuple(bars))


# ---------------------------------------------------------------------------
# Frames
# ---------------------------------------------------------------------------


def write_daily_bar_frame_v1(
    store: ResearchFrameStoreV1, files: Sequence[ArchiveFileV1], *, scope: Mapping[str, Any],
    symbol: str, origin: str,
) -> FrameManifestV1:
    """Write one symbol of a verified scope as a content-addressed frame, or refuse.

    The trusted boundary: the scope must be canonical, the files must answer exactly that
    symbol's requests (once each), and every file is checksum-verified and re-parsed here.
    """
    if origin not in _ORIGIN_CLAIMS:
        raise BinanceVisionDailyBarError("provider_origin_requires_reviewed_authorized_runner_not_built")
    tier, ceiling = _ORIGIN_CLAIMS[origin]
    canonical = verify_acquisition_scope_v1(scope)
    if symbol not in canonical["symbols"]:
        raise BinanceVisionDailyBarError("symbol_not_in_scope")
    expected = {item["request_sha256"]: item for item in canonical["requests"] if item["symbol"] == symbol}
    named = [item.request_sha256 for item in files]
    if len(named) != len(set(named)) or set(named) != set(expected):
        raise BinanceVisionDailyBarError("files_do_not_match_scope_requests_exactly")
    parsed = [parse_archive_file_v1(item, request=expected[item.request_sha256]) for item in files]
    rows: dict[date, tuple[object, ...]] = {}
    for page in parsed:
        for bar in page.bars:
            if bar.symbol != symbol or bar.utc_day in rows:
                raise BinanceVisionDailyBarError("foreign_symbol_or_duplicate_utc_day_across_files")
            rows[bar.utc_day] = (
                symbol, bar.utc_day.isoformat(), bar.bar_open_at, bar.bar_close_at, None, page.retrieved_at,
                bar.open, bar.high, bar.low, bar.close, bar.provider_volume, bar.provider_turnover,
                SOURCE_CONTRACT_V1, origin, page.request_sha256, page.zip_sha256,
            )
    if len(rows) != canonical["days_per_symbol"]:
        raise BinanceVisionDailyBarError("scope_incomplete_missing_utc_days")  # pragma: no cover - per-file guard
    lineage = {
        "source_contract": SOURCE_CONTRACT_V1,
        "data_origin": origin,
        "evidence_tier": tier,
        "claim_ceiling": ceiling,
        "origin_note": "a file hash and the publisher CHECKSUM prove the bytes, not their market origin",
        "symbol": symbol,
        "start_day": canonical["start_day"],
        "end_day": canonical["end_day"],
        "acquisition_scope_sha256": canonical["scope_sha256"],
        "column_mapping": {"provider_volume": "Volume", "provider_turnover": "Quote asset volume"},
        "rights": {key: canonical["rights"][key] for key in
                   ("terms_version", "terms_last_updated", "terms_text_sha256", "licence")},
        "files": [{"request_sha256": page.request_sha256, "zip_sha256": page.zip_sha256,
                   "bytes": page.zip_bytes, "retrieved_at": page.retrieved_at.isoformat()}
                  for page in sorted(parsed, key=lambda item: item.request_sha256)],
        "published_layout": PUBLISHED_LAYOUT_SOURCE_V1,
    }
    return store.write_frame(NATIVE_DAILY_OHLCV_FRAME, (rows[day] for day in sorted(rows)), lineage=lineage)
