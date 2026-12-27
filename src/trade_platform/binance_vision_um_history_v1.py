"""Hourly prices and funding payments of three perpetual contracts from the public Binance Vision archive.

``RESEARCH_ONLY``. BTCUSDT, ETHUSDT and SOLUSDT of the USD-M futures market, whole months only, ending before the month of
the untouched holdout. Three published file families are read: one-hour klines, one-hour mark price klines, and funding rates.
Some monthly price files lack whole days that the publisher offers as daily files; those are fetched and read too.

Terms
-----
The owner approved the Dataset Terms on 2026-12-24 for these three contracts (:data:`TERMS_V1`). Version 1.1 of
2026-12-21 allows personal research and personal trading on one's own account with one's own funds, automated trading
included (4.2), and lets a computing provider process the files on the owner's behalf without keeping them (4.6). Trading
for others, selling signals and passing the files on stay forbidden. The approval is bound to the exact text: a download
starts only while the published terms still have that SHA-256. That is a reading, not legal advice, and it opens no way to
an order: this platform places none.

What is checked and what is not
-------------------------------
Every file must match the SHA-256 the publisher puts beside it, when it is stored and at every read. That proves the
transfer, not that the prices are right. Later files have a header row and earlier ones do not; both are read, any other
header is refused. A missing hour stays missing, and a day that neither file has is reported. Nothing says when a file first became known, so the bars carry no knowledge
time and serve retrospective research only.

A funding payment needs the value of the contract at its instant. The archive does not print it beside the rate, so the
open of the mark price hour that begins at that instant is used, which is a derived figure. The venue stamps payments some
milliseconds late; up to :data:`MAX_STAMP_DELAY_MS_V1` is read as the full hour.

The bars carry the mark price of their hours as well (``with_marks_v1``): the venue liquidates at the mark, not at the
last trade, and the engines read it there. A traded hour without its mark hour is refused, never filled with a traded price.

Each payment names the hours since the one before. Where the venue changed its interval, one record (SOLUSDT, 2022-11-10
04:00) already names the new interval although the old one had passed. Such a payment is read with the time that did pass,
and counted in ``odd_intervals``: whether a payment in between is missing cannot be told from the files. Any other gap is refused.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Final, Literal

from .funding_series_v1 import FundingSeriesV1, funding_series_v1, require_funding_v1
from .rule_strategy_engine_v1 import BarSeriesV1, continuous_bars_v1, with_marks_v1
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

HISTORY_VERSION_V1: Final = "binance-vision-um-history-v2"  # v2: bars carry the mark price of their hours (A-7)
SYMBOLS_V1: Final = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
BASE_URL_V1: Final = "https://data.binance.vision/data/futures/um/"
TERMS_URL_V1: Final = "https://raw.githubusercontent.com/binance/binance-public-data/master/TERMS_AND_CONDITIONS.md"
TERMS_V1: Final = {
    "version": "1.1", "last_updated": "2026-12-21", "approved_by_owner_on": "2026-12-24",
    "sha256": "4bceec727f9c6c7e5a747269900640ace4c205c9065ed1248f35864a06e00b07",  # pragma: allowlist secret
}
TIMEFRAMES_V1: Final = {"1h": 1, "4h": 4, "1d": 24}
MAX_STAMP_DELAY_MS_V1: Final = 1_000
_MAX_FILE: Final = 1_000_000
_HOUR: Final = timedelta(hours=1)
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_Hour = tuple[datetime, Decimal, Decimal, Decimal, Decimal, Decimal]
Family = Literal["klines", "markPriceKlines", "fundingRate"]
_FAMILIES: Final[tuple[Family, ...]] = ("klines", "markPriceKlines", "fundingRate")
_KLINE_HEADER: Final = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore"
_FUNDING_HEADER: Final = "calc_time,funding_interval_hours,last_funding_rate"
_NUMBER: Final = re.compile(r"-?[0-9]{1,20}(?:\.[0-9]{1,20})?(?:E-[0-9]{1,2})?")
_INTEGER: Final = re.compile(r"[0-9]{1,13}")
FetchV1 = Callable[[str], bytes | None]


class BinanceHistoryError(ValueError):
    """A refused request, file or record. ``code`` is one word."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _next(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def months_v1(first: date, last: date) -> list[date]:
    """First days of the months ``first`` to ``last``. The month that holds the holdout boundary is refused."""
    if first.day != 1 or last.day != 1 or first > last:
        raise BinanceHistoryError("months_invalid")
    if datetime(*_next(last).timetuple()[:3], tzinfo=UTC) > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise BinanceHistoryError("month_reaches_the_holdout")
    out = [first]
    while out[-1] < last:
        out.append(_next(out[-1]))
    return out


@dataclass(frozen=True, slots=True)
class ArchiveFileV1:
    """One published file. The kinds of files say which times may be read."""

    family: Family
    symbol: str
    month: date
    #: A single day of that month, for prices the monthly file lacks.
    day: date | None = None

    def __post_init__(self) -> None:
        if self.symbol not in SYMBOLS_V1:
            raise BinanceHistoryError("symbol_not_approved", self.symbol)
        if self.month.day != 1:
            raise BinanceHistoryError("months_invalid")
        if self.day is not None and (self.day.replace(day=1) != self.month or self.family == "fundingRate"):
            raise BinanceHistoryError("day_invalid")

    @property
    def name(self) -> str:
        return f"{self.symbol}-{'fundingRate' if self.family == 'fundingRate' else '1h'}-{self.day or format(self.month, '%Y-%m')}"

    @property
    def path(self) -> str:
        return f"{'daily' if self.day else 'monthly'}/{self.family}/{self.symbol}/{'' if self.family == 'fundingRate' else '1h/'}{self.name}.zip"


@dataclass(frozen=True, slots=True)
class HistoryFileV1(ArchiveFileV1):
    """A file for retrospective research. It ends before the untouched holdout."""

    def __post_init__(self) -> None:
        ArchiveFileV1.__post_init__(self)
        months_v1(self.month, self.month)


def files_v1(symbol: str, first: date, last: date) -> list[HistoryFileV1]:
    return [HistoryFileV1(family, symbol, month) for month in months_v1(first, last) for family in _FAMILIES]


def _verified(file: ArchiveFileV1, content: bytes, checksum: bytes) -> bytes:
    if len(content) > _MAX_FILE:
        raise BinanceHistoryError("file_too_large", file.path)
    found = re.fullmatch(rb"([0-9a-f]{64}) [ *](\S+)\s*", checksum)
    if found is None or found[2].decode() != f"{file.name}.zip":
        raise BinanceHistoryError("checksum_file_unreadable", file.path)
    if sha256(content).hexdigest() != found[1].decode():
        raise BinanceHistoryError("checksum_mismatch", file.path)
    return content


def fetch_v1(url: str) -> bytes | None:
    """An HTTPS GET to the archive or to its published terms; None when the file does not exist."""
    from urllib.error import HTTPError
    from urllib.request import HTTPRedirectHandler, Request, build_opener

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *_: object, **__: object) -> None:
            return None

    if not url.startswith(BASE_URL_V1) and url != TERMS_URL_V1:
        raise BinanceHistoryError("address_outside_the_archive")
    try:
        with build_opener(NoRedirect).open(Request(url), timeout=60) as response:  # nosec B310
            return response.read(_MAX_FILE + 1)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise BinanceHistoryError("archive_refused", str(error.code)) from error
    except OSError as error:
        raise BinanceHistoryError("archive_did_not_answer") from error


def require_terms_v1(fetch: FetchV1) -> None:
    if sha256(fetch(TERMS_URL_V1) or b"").hexdigest() != TERMS_V1["sha256"]:
        raise BinanceHistoryError("terms_changed_since_the_approval")


def store_file_v1(root: Path, file: ArchiveFileV1, fetch: FetchV1) -> bool | None:
    """True: fetched now. False: it was there and is unchanged. None: not published. A stored file is never replaced."""
    target = root / file.path
    if target.exists():
        read_file_v1(root, file)
        return False
    content, checksum = fetch(BASE_URL_V1 + file.path), fetch(f"{BASE_URL_V1}{file.path}.CHECKSUM")
    if content is None or checksum is None:
        return None
    _verified(file, content, checksum)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.with_name(f"{target.name}.CHECKSUM").write_bytes(checksum)
    part = target.with_name(f"{target.name}.part")
    part.write_bytes(content)
    part.replace(target)  # the file itself comes last: an interrupted download leaves none that looks whole
    return True


def download_v1(root: Path, files: Sequence[HistoryFileV1], *, fetch: FetchV1 = fetch_v1, pause: Callable[[], None] = lambda: None) -> tuple[int, int]:
    """Store the files that are not there yet; returns how many were new and how many were already there."""
    require_terms_v1(fetch)
    new, known = 0, 0

    def store(file: HistoryFileV1, *, required: bool) -> None:
        nonlocal new, known
        done = store_file_v1(root, file, fetch)
        if done is None and required:
            raise BinanceHistoryError("file_not_published", file.path)
        known += done is False
        if done:
            new += 1
            pause()

    for file in files:
        store(file, required=True)
        for day in _missing_days(root, file):
            store(day, required=False)
    return new, known


def _missing_days(root: Path, file: HistoryFileV1) -> list[HistoryFileV1]:
    """The days without any hour in a monthly price file, days before the contract was listed included."""
    if file.family == "fundingRate":
        return []
    seen = {_instant(row[0], file).date() for row in read_file_v1(root, file)}
    days = [file.month + timedelta(days=n) for n in range((_next(file.month) - file.month).days)]
    return [HistoryFileV1(file.family, file.symbol, file.month, day) for day in days if day not in seen]


def read_file_v1(root: Path, file: ArchiveFileV1) -> list[list[str]]:
    target = root / file.path
    try:
        content = _verified(file, target.read_bytes(), target.with_name(f"{target.name}.CHECKSUM").read_bytes())
    except OSError as error:
        raise BinanceHistoryError("file_missing", file.path) from error
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            (member,) = archive.infolist()
            if member.filename != f"{file.name}.csv" or member.file_size > _MAX_FILE:
                raise BinanceHistoryError("archive_member_unexpected", file.path)
            lines = archive.read(member).decode("ascii").splitlines()
    except (zipfile.BadZipFile, ValueError) as error:
        if isinstance(error, BinanceHistoryError):
            raise
        raise BinanceHistoryError("file_unreadable", file.path) from error
    header = _FUNDING_HEADER if file.family == "fundingRate" else _KLINE_HEADER
    if lines and lines[0] == header:
        lines = lines[1:]
    rows = [line.split(",") for line in lines]
    if not rows or any(len(row) != header.count(",") + 1 for row in rows):
        raise BinanceHistoryError("row_malformed", file.path)
    return rows


def _number(text: str) -> Decimal:
    if not _NUMBER.fullmatch(text):
        raise BinanceHistoryError("number_malformed")
    return Decimal(text)


def _instant(text: str, file: ArchiveFileV1, *, late_ms: int = 0) -> datetime:
    """The full hour of a published millisecond stamp, which must lie in the month of its file."""
    if not _INTEGER.fullmatch(text) or int(text) % 3_600_000 > late_ms:
        raise BinanceHistoryError("time_is_not_a_full_hour", file.path)
    at = _EPOCH + timedelta(hours=int(text) // 3_600_000)
    if at.date().replace(day=1) != file.month:
        raise BinanceHistoryError("time_outside_the_month", file.path)
    if file.day is not None and at.date() != file.day:
        raise BinanceHistoryError("time_outside_the_day", file.path)
    return at


def _price_files(root: Path, family: Family, symbol: str, months: Sequence[date]) -> list[HistoryFileV1]:
    out = []
    for month in months:
        file = HistoryFileV1(family, symbol, month)
        out += [file, *(day for day in _missing_days(root, file) if (root / day.path).exists())]
    return out


def hours_v1(root: Path, files: Sequence[ArchiveFileV1]) -> list[_Hour]:
    out: list[_Hour] = []
    for file in files:
        rows: list[_Hour] = []
        for row in read_file_v1(root, file):
            at = _instant(row[0], file)
            if rows and at <= rows[-1][0]:
                raise BinanceHistoryError("hours_out_of_order", file.path)
            if not _INTEGER.fullmatch(row[6]) or int(row[6]) != int(row[0]) + 3_599_999:
                raise BinanceHistoryError("close_time_unexpected", file.path)
            rows.append((at, _number(row[1]), _number(row[2]), _number(row[3]), _number(row[4]), _number(row[5])))
        out += rows
    return sorted(out, key=lambda hour: hour[0])  # daily files only hold days that their month lacks


def _bar_start(at: datetime, size: int) -> datetime:
    return at - timedelta(hours=at.hour % size)


def payments_v1(root: Path, files: Sequence[ArchiveFileV1], mark: dict[datetime, Decimal], start: datetime) -> tuple[FundingSeriesV1, int]:
    out: list[tuple[datetime, Decimal, Decimal, int]] = []
    odd, before = 0, None
    for file in files:
        for stamp, interval, rate in read_file_v1(root, file):
            at = _instant(stamp, file, late_ms=MAX_STAMP_DELAY_MS_V1)
            if not _INTEGER.fullmatch(interval):
                raise BinanceHistoryError("funding_interval_malformed", file.path)
            named, passed = int(interval) * 3_600, int(interval) * 3_600
            if before is not None and at - before[0] != timedelta(seconds=named) and at - before[0] == timedelta(seconds=before[1]):
                passed, odd = before[1], odd + (at >= start)
            before = (at, named)
            if at < start:
                continue  # settled before the first bar
            if at not in mark:
                raise BinanceHistoryError("no_mark_price_at_a_payment", at.isoformat())
            out.append((at, _number(rate), mark[at], passed))
    return funding_series_v1(out), odd


def bars_of_hours_v1(hours: Sequence[_Hour], size: int, marks: Sequence[_Hour] | None = None) -> tuple[BarSeriesV1, int]:
    """Bars of ``size`` hours on UTC boundaries, and how many of them lack an hour.

    With ``marks`` (the hours of the mark price klines) every bar carries the mark price of the same hours. A traded hour
    without its mark hour is refused: a traded price never stands in for a mark (see ``rule_strategy_engine_v1``).
    """
    buckets: dict[datetime, list[_Hour]] = {}
    for hour in hours:
        buckets.setdefault(_bar_start(hour[0], size), []).append(hour)
    bars = continuous_bars_v1(
        ((at, rows[0][1], max(r[2] for r in rows), min(r[3] for r in rows), rows[-1][4], sum((r[5] for r in rows), Decimal(0)))
         for at, rows in buckets.items()), step_seconds=size * 3_600)
    if marks is not None:
        mark = {hour[0]: hour for hour in marks}
        missing = [hour[0] for hour in hours if hour[0] not in mark]
        if missing:
            raise BinanceHistoryError("no_mark_price_for_an_hour", f"{missing[0].isoformat()}:{len(missing)}")
        # Every mark hour from the first traded hour of a bar to its end counts, also one whose traded hour is missing: the
        # position was held through it, and its mark could liquidate it.
        by_bar: dict[datetime, list[_Hour]] = {}
        for one in sorted(mark.values(), key=lambda one: one[0]):
            by_bar.setdefault(_bar_start(one[0], size), []).append(one)
        groups = [[one for one in by_bar[start] if one[0] >= rows[0][0]] for start, rows in buckets.items()]
        bars = with_marks_v1(bars, ((at, rows[0][1], max(r[2] for r in rows), min(r[3] for r in rows), rows[-1][4])
                                    for at, rows in zip(buckets, groups, strict=True)))
    return bars, sum(len(rows) != size for rows in buckets.values())


@dataclass(frozen=True, slots=True)
class MarketHistoryV1:
    symbol: str
    timeframe: str
    bars: BarSeriesV1
    funding: FundingSeriesV1
    #: Bars whose own hours are not all there, and hours missing between the first and the last one.
    incomplete_bars: int
    missing_hours: int
    #: Payments that name another interval than the one that passed.
    odd_intervals: int
    #: Identity of the published files that were read.
    files_hash: str


def market_history_v1(root: Path, symbol: str, first: date, last: date, *, timeframe: str) -> MarketHistoryV1:
    """Bars on UTC boundaries with every funding payment between them. A missing payment or its price is refused.

    Bars are cut off where the payment that follows the last file would be needed.
    """
    if timeframe not in TIMEFRAMES_V1:
        raise BinanceHistoryError("timeframe_not_supported", timeframe)
    months, size = months_v1(first, last), TIMEFRAMES_V1[timeframe]
    traded, marked = _price_files(root, "klines", symbol, months), _price_files(root, "markPriceKlines", symbol, months)
    paid = [HistoryFileV1("fundingRate", symbol, month) for month in months]
    hours, mark_hours = hours_v1(root, traded), hours_v1(root, marked)
    funding, odd = payments_v1(root, paid, {hour[0]: hour[1] for hour in mark_hours}, _bar_start(hours[0][0], size))
    until = funding.at[-1] + timedelta(seconds=funding.interval_seconds[-1])
    bars, incomplete = bars_of_hours_v1([hour for hour in hours if _bar_start(hour[0], size) + size * _HOUR < until], size, mark_hours)
    if bars.close_at[-1] > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise BinanceHistoryError("bars_reach_the_holdout")
    require_funding_v1(funding, bars.open_at[0], bars.close_at[-1])
    digest = sha256(HISTORY_VERSION_V1.encode())
    for item in (*traded, *marked, *paid):
        digest.update(f"\n{item.path} {sha256((root / item.path).read_bytes()).hexdigest()}".encode())
    return MarketHistoryV1(symbol=symbol, timeframe=timeframe, bars=bars, funding=funding, incomplete_bars=incomplete,
                           missing_hours=(hours[-1][0] - hours[0][0]) // _HOUR + 1 - len(hours), odd_intervals=odd, files_hash=digest.hexdigest())


__all__ = [
    "HISTORY_VERSION_V1", "MAX_STAMP_DELAY_MS_V1", "SYMBOLS_V1", "TERMS_V1", "TIMEFRAMES_V1", "ArchiveFileV1", "BinanceHistoryError", "HistoryFileV1",
    "MarketHistoryV1", "bars_of_hours_v1", "download_v1", "fetch_v1", "files_v1", "hours_v1", "market_history_v1", "months_v1", "payments_v1",
    "read_file_v1", "require_terms_v1", "store_file_v1",
]
