"""Closed candidate-source table and deterministic continuous-coverage plan (BTC/ETH/SOL).

``RESEARCH_ONLY``. Pure and offline: no network, no database, no file access, and
**no admission change**. Nothing here marks any data ready, grants a tier or
registers a timing contract. The output is a *plan of blockers*, not authority.

Evidence rows are frozen facts as recorded on 2026-12-08 from primary documents
that were actually readable. A host the research session could not reach is
recorded as ``UNVERIFIED``; a coverage window is ``None`` unless the publisher
itself states it (``None`` is "unknown", never "empty" and never a default).

* **Bybit public trade archive**: reuses :mod:`bybit_public_archive_v1` (source
  contract, lag slot) and :mod:`bybit_universe_instrument_contract_v1` (the
  OR-2b capture state) and :mod:`evidence_tier_authority_v1` (tier enum and the
  closed registry of timing contracts); none is redefined or relaxed.
* **Binance Vision**: the publisher's repository README and
  ``TERMS_AND_CONDITIONS.md`` were read (``raw.githubusercontent.com``); the
  ``data.binance.vision`` host was later reached read-only (HEAD requests and
  one ``.CHECKSUM`` file; no data ingested). The first published monthly ``1d``
  kline file per market and symbol is recorded as a listing *observation*
  (:class:`ListingObservationV1`), which is neither a publisher-stated coverage
  window nor trade-level coverage, so ``windows`` stays unstated. The terms say CC BY-NC-SA 4.0 (clause 3.1), permit
  "algorithmic historical backtesting for purely personal non-production
  research" (clause 4.1) and forbid commercial use (3.4, 4.2-4.4). Whether this
  platform's use falls inside that wording is an owner confirmation item, so the
  status is ``OWNER_CONFIRMED_REQUIRED``, not an inference of permission.
* **Tardis**: ``PROHIBITED_BY_OWNER_DECISION`` (paid data is closed).
* Coinbase, Kraken, OKX, Bitstamp: hosts unreachable from the research session;
  every fact is ``UNVERIFIED`` and rights are ``RIGHTS_UNVERIFIED``.

Every planned segment carries blockers; ``ready`` is structurally ``False``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from typing import Any, Final

from .bybit_public_archive_v1 import (
    T2_PUBLICATION_LAG_SLOT_V1,
    bybit_public_trade_archive_contract_v1,
)
from .bybit_universe_instrument_contract_v1 import UNIVERSE_V1
from .evidence_tier_authority_v1 import (
    EvidenceTierV1,
    authorized_timing_contracts_v1,
)

SCHEMA_VERSION_V1: Final = "market-data-source-admission-v1"
PLAN_SCHEMA_VERSION_V1: Final = "continuous-coverage-plan-v1"
UNIVERSE_SYMBOLS_V1: Final = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
UNVERIFIED: Final = "UNVERIFIED"

BLOCKER_PUBLICATION_LAG_UNSET: Final = "OR-5_PUBLICATION_LAG_UNSET"
BLOCKER_RIGHTS_UNVERIFIED: Final = "RIGHTS_UNVERIFIED_OWNER_CONFIRMATION_REQUIRED"
BLOCKER_RIGHTS_OWNER_CONFIRM: Final = "TERMS_READ_OWNER_CONFIRMATION_REQUIRED"
BLOCKER_PROHIBITED: Final = "PROHIBITED_BY_OWNER_DECISION"
BLOCKER_INSTRUMENT_CAPTURE: Final = "OR-2b_INSTRUMENTS_INFO_CAPTURE_MISSING"
BLOCKER_WINDOW_UNSTATED: Final = "PUBLISHER_COVERAGE_WINDOW_UNSTATED"
BLOCKER_NO_CHECKSUM: Final = "NO_PUBLISHER_CHECKSUM_PLATFORM_HASH_ONLY"
BLOCKER_NOT_REGISTERED: Final = "TIMING_CONTRACT_NOT_REGISTERED_TIER_CEILING_NOT_GRANTED"
BLOCKER_FACTS_UNVERIFIED: Final = "SOURCE_FACTS_UNVERIFIED_HOST_NOT_READ"
BLOCKER_SEMANTICS_DIFFER: Final = "SOURCE_SEMANTICS_DIFFER_FROM_BYBIT_NO_CROSS_VENUE_SPLICE"
BLOCKER_UNCOVERED: Final = "NO_ADMISSIBLE_SOURCE_COVERS_RANGE"


class MarketDataAdmissionError(ValueError):
    """Fail-closed refusal; ``str(error)`` is a stable code."""


class RightsStatusV1(StrEnum):
    RIGHTS_UNVERIFIED = "RIGHTS_UNVERIFIED"
    OWNER_CONFIRMED_REQUIRED = "OWNER_CONFIRMED_REQUIRED"
    PROHIBITED_BY_OWNER_DECISION = "PROHIBITED_BY_OWNER_DECISION"


@dataclass(frozen=True, slots=True)
class CoverageWindowV1:
    """Publisher-stated window. ``start`` None = unknown; ``end`` None = rolling to the previous UTC day."""

    start: date | None
    end: date | None
    stated_by_publisher: bool


@dataclass(frozen=True, slots=True)
class ListingObservationV1:
    """One read-only observation of a publisher listing (not a publisher-stated coverage window)."""

    market: str
    symbol: str
    interval: str
    first_monthly_file: str  # YYYY-MM of the earliest monthly file observed
    method: str


@dataclass(frozen=True, slots=True)
class SourceEvidenceRowV1:
    source_id: str
    venue: str
    instrument_kind: str
    published_semantics: str
    inferred_semantics: str
    windows: Mapping[str, CoverageWindowV1]
    rights_status: RightsStatusV1
    rights_evidence: str
    checksum_published: bool | str
    rate_limit_stated: str
    evidence_tier_ceiling: EvidenceTierV1
    facts_verified: bool
    zero_cost: bool
    blockers: tuple[str, ...]
    listing_observations: tuple[ListingObservationV1, ...] = ()

    def payload(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "venue": self.venue,
            "instrument_kind": self.instrument_kind,
            "published_semantics": self.published_semantics,
            "inferred_semantics": self.inferred_semantics,
            "windows": {
                sym: {
                    "start": w.start.isoformat() if w.start else None,
                    "end": w.end.isoformat() if w.end else None,
                    "stated_by_publisher": w.stated_by_publisher,
                }
                for sym, w in sorted(self.windows.items())
            },
            "rights_status": self.rights_status.value,
            "rights_evidence": self.rights_evidence,
            "checksum_published": self.checksum_published,
            "rate_limit_stated": self.rate_limit_stated,
            "evidence_tier_ceiling": self.evidence_tier_ceiling.value,
            "facts_verified": self.facts_verified,
            "zero_cost": self.zero_cost,
            "blockers": list(self.blockers),
            "listing_observations": [
                {
                    "market": o.market,
                    "symbol": o.symbol,
                    "interval": o.interval,
                    "first_monthly_file": o.first_monthly_file,
                    "method": o.method,
                }
                for o in self.listing_observations
            ],
        }


def _unknown(symbols: Sequence[str] = UNIVERSE_SYMBOLS_V1) -> dict[str, CoverageWindowV1]:
    return {s: CoverageWindowV1(None, None, False) for s in symbols}


def _bybit_row() -> SourceEvidenceRowV1:
    contract = bybit_public_trade_archive_contract_v1()
    windows = _unknown()
    # Start of BTCUSDT daily files as recorded in bybit_public_archive_v1's docstring
    # (verified 2026-09-24); ETH/SOL starts were never recorded there -> unknown.
    windows["BTCUSDT"] = CoverageWindowV1(date(2020, 3, 25), None, True)
    return SourceEvidenceRowV1(
        source_id=str(contract.source_id),
        venue="BYBIT",
        instrument_kind="LINEAR_PERPETUAL_TRADES",
        published_semantics=contract.event_time_semantics,
        inferred_semantics="1m bars are platform reconstruction from trades",
        windows=windows,
        rights_status=RightsStatusV1.RIGHTS_UNVERIFIED,
        rights_evidence="ToS text not machine-verified 2026-09-24 (ARCHIVE_TERMS_VERSION_V1)",
        checksum_published=False,
        rate_limit_stated=UNVERIFIED,
        evidence_tier_ceiling=EvidenceTierV1.T2_EVENT_TIME,
        facts_verified=True,
        zero_cost=True,
        blockers=(),
    )


_BINANCE_LISTING_METHOD: Final = "HEAD on monthly 1d kline zip names at data.binance.vision; earliest existing month"
_BINANCE_FIRST_MONTHLY_1D: Final = (
    ("SPOT", "BTCUSDT", "2017-08"),
    ("SPOT", "ETHUSDT", "2017-08"),
    ("SPOT", "SOLUSDT", "2020-08"),
    ("USD_M_FUTURES", "BTCUSDT", "2020-01"),
    ("USD_M_FUTURES", "ETHUSDT", "2020-01"),
    ("USD_M_FUTURES", "SOLUSDT", "2020-09"),
)


def _binance_row() -> SourceEvidenceRowV1:
    return SourceEvidenceRowV1(
        source_id="binance-vision-public-data-v1",
        venue="BINANCE",
        instrument_kind="SPOT_AND_USDM_FUTURES_TRADES_AGGTRADES_KLINES",
        published_semantics=(
            "daily/monthly zip files; aggTrades, trades, klines (all intervals 1s..1mo) "
            "from the exchange REST endpoints; SPOT timestamps are microseconds from 2025-01-01; "
            "README binance-public-data (raw.githubusercontent.com)"
        ),
        inferred_semantics="no publication lag or knowledge time published",
        windows=_unknown(),
        rights_status=RightsStatusV1.OWNER_CONFIRMED_REQUIRED,
        rights_evidence=(
            "TERMS_AND_CONDITIONS.md v1.0 clauses 3.1 (CC BY-NC-SA 4.0), 3.4, 4.1, 4.2-4.5; "
            "per-file .CHECKSUM (SHA-256 + file name) observed on one file; "
            "listing observations are not publisher-stated windows"
        ),
        checksum_published="PER_FILE_SHA256_CHECKSUM_FILE",
        rate_limit_stated="clause 7.1 refers to posted limits; numeric limit not read",
        evidence_tier_ceiling=EvidenceTierV1.T2_EVENT_TIME,
        facts_verified=False,
        zero_cost=True,
        blockers=(),
        listing_observations=tuple(
            ListingObservationV1(m, sym, "1d", first, _BINANCE_LISTING_METHOD)
            for m, sym, first in _BINANCE_FIRST_MONTHLY_1D
        ),
    )


def _unread_public_api_row(venue: str) -> SourceEvidenceRowV1:
    return SourceEvidenceRowV1(
        source_id=f"{venue.lower()}-public-rest-candles-v1",
        venue=venue,
        instrument_kind="PUBLIC_REST_CANDLES",
        published_semantics=UNVERIFIED,
        inferred_semantics=UNVERIFIED,
        windows=_unknown(),
        rights_status=RightsStatusV1.RIGHTS_UNVERIFIED,
        rights_evidence="host not reachable from research session; no text read",
        checksum_published=UNVERIFIED,
        rate_limit_stated=UNVERIFIED,
        evidence_tier_ceiling=EvidenceTierV1.T1_RETROSPECTIVE,
        facts_verified=False,
        zero_cost=True,
        blockers=(),
    )


def _tardis_row() -> SourceEvidenceRowV1:
    return SourceEvidenceRowV1(
        source_id="tardis-paid-v1",
        venue="TARDIS",
        instrument_kind="PAID_HISTORICAL",
        published_semantics=UNVERIFIED,
        inferred_semantics=UNVERIFIED,
        windows=_unknown(),
        rights_status=RightsStatusV1.PROHIBITED_BY_OWNER_DECISION,
        rights_evidence="owner decision: paid data permanently closed",
        checksum_published=UNVERIFIED,
        rate_limit_stated=UNVERIFIED,
        evidence_tier_ceiling=EvidenceTierV1.T1_RETROSPECTIVE,
        facts_verified=False,
        zero_cost=False,
        blockers=(),
    )


def candidate_sources_v1() -> tuple[SourceEvidenceRowV1, ...]:
    """The closed candidate table (deterministic order)."""
    return (
        _bybit_row(),
        _binance_row(),
        _unread_public_api_row("COINBASE"),
        _unread_public_api_row("KRAKEN"),
        _unread_public_api_row("OKX"),
        _unread_public_api_row("BITSTAMP"),
        _tardis_row(),
    )


def _row_blockers(row: SourceEvidenceRowV1, symbol: str) -> list[str]:
    out: list[str] = []
    if row.rights_status is RightsStatusV1.PROHIBITED_BY_OWNER_DECISION:
        out.append(BLOCKER_PROHIBITED)
    elif row.rights_status is RightsStatusV1.RIGHTS_UNVERIFIED:
        out.append(BLOCKER_RIGHTS_UNVERIFIED)
    else:
        out.append(BLOCKER_RIGHTS_OWNER_CONFIRM)
    if not row.facts_verified:
        out.append(BLOCKER_FACTS_UNVERIFIED)
    window = row.windows.get(symbol)
    if window is None or window.start is None or not window.stated_by_publisher:
        out.append(BLOCKER_WINDOW_UNSTATED)
    if row.checksum_published is False or row.checksum_published == UNVERIFIED:
        out.append(BLOCKER_NO_CHECKSUM)
    if row.evidence_tier_ceiling is EvidenceTierV1.T2_EVENT_TIME:
        # The lag slot is a Bybit-module constant; any T2 candidate needs OR-5 too.
        out.append(BLOCKER_PUBLICATION_LAG_UNSET)
        out.append(BLOCKER_NOT_REGISTERED)
    if row.venue == "BYBIT":
        entry = UNIVERSE_V1.get(symbol)
        if entry is None or entry.expected_payload_sha256 is None:
            out.append(BLOCKER_INSTRUMENT_CAPTURE)
    else:
        out.append(BLOCKER_SEMANTICS_DIFFER)
    return sorted(set(out))


def _sha(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _merge(ranges: list[tuple[date, date]]) -> list[tuple[date, date]]:
    merged: list[tuple[date, date]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + timedelta(days=1):
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def build_continuous_coverage_plan_v1(
    *,
    as_of: date,
    request_start: date,
    request_end: date,
    symbols: Sequence[str] = UNIVERSE_SYMBOLS_V1,
    sources: Sequence[SourceEvidenceRowV1] | None = None,
) -> dict[str, Any]:
    """Deterministic, content-hashed plan: per symbol, source segments, gaps and blockers.

    ``as_of`` is explicit (no clock read). Rolling windows end at ``as_of - 1 day``.
    Prohibited sources never contribute coverage. Segments from different venues are
    listed side by side and never spliced into one series. ``ready`` is always False.
    """
    if request_end < request_start:
        raise MarketDataAdmissionError("request_window_inverted")
    rows = tuple(candidate_sources_v1() if sources is None else sources)
    ids = [r.source_id for r in rows]
    if len(set(ids)) != len(ids):
        raise MarketDataAdmissionError("duplicate_source_id")
    for symbol in symbols:
        if symbol not in UNIVERSE_SYMBOLS_V1:
            raise MarketDataAdmissionError("symbol_not_in_universe")
    registered = {str(c.source_id) for c in authorized_timing_contracts_v1()}
    per_symbol: dict[str, Any] = {}
    for symbol in sorted(set(symbols)):
        segments: list[dict[str, Any]] = []
        usable: list[tuple[date, date]] = []
        for row in rows:
            window = row.windows.get(symbol)
            blockers = _row_blockers(row, symbol)
            if row.source_id in registered:
                blockers = [b for b in blockers if b != BLOCKER_NOT_REGISTERED]
            if (
                window is None
                or window.start is None
                or not window.stated_by_publisher
                or row.rights_status is RightsStatusV1.PROHIBITED_BY_OWNER_DECISION
            ):
                continue
            end = window.end if window.end is not None else as_of - timedelta(days=1)
            start = max(window.start, request_start)
            end = min(end, request_end)
            if start > end:
                continue
            segments.append(
                {
                    "source_id": row.source_id,
                    "venue": row.venue,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "evidence_tier_ceiling": row.evidence_tier_ceiling.value,
                    "effective_tier_today": EvidenceTierV1.T1_RETROSPECTIVE.value,
                    "blockers": blockers,
                    "ready": False,
                }
            )
            usable.append((start, end))
        gaps: list[dict[str, str]] = []
        cursor = request_start
        for start, end in _merge(usable):
            if start > cursor:
                gaps.append({"start": cursor.isoformat(), "end": (start - timedelta(days=1)).isoformat()})
            cursor = max(cursor, end + timedelta(days=1))
        if cursor <= request_end:
            gaps.append({"start": cursor.isoformat(), "end": request_end.isoformat()})
        rejected = sorted(
            {
                row.source_id: {
                    "source_id": row.source_id,
                    "venue": row.venue,
                    "blockers": _row_blockers(row, symbol),
                }
                for row in rows
                if not any(s["source_id"] == row.source_id for s in segments)
            }.values(),
            key=lambda item: str(item["source_id"]),
        )
        per_symbol[symbol] = {
            "segments": segments,
            "gaps": gaps,
            "uncovered_blocker": BLOCKER_UNCOVERED if gaps else None,
            "sources_without_stated_coverage": rejected,
            "ready": False,
        }
    body = {
        "schema_version": PLAN_SCHEMA_VERSION_V1,
        "as_of": as_of.isoformat(),
        "request_start": request_start.isoformat(),
        "request_end": request_end.isoformat(),
        "or5_publication_lag_slot": T2_PUBLICATION_LAG_SLOT_V1,
        "sources": [r.payload() for r in rows],
        "symbols": per_symbol,
        "ready": False,
    }
    return {**body, "content_sha256": _sha(body)}
