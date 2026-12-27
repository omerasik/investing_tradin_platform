"""End-of-day prices, splits and dividends of US shares and funds from Massive. ``RESEARCH_ONLY``.

Written from the provider's documentation and Market Data Terms as published on 2026-12-24. No real response has been seen
yet, so the first run is also the test of this reader: whatever differs from the documentation is refused, never guessed.

What one run does
-----------------
For every share it asks for the description of the security, its daily bars *not* adjusted for splits, its splits and its
dividends. Every answer is kept byte for byte under its SHA-256, and a receipt names them. The same receipt reads the same
answers again without the network and has to give the same ``evidence_sha256``.

* **The security is checked, not trusted.** A symbol can belong to another company tomorrow. The exchange, the kind of
  security and the number of the company at the SEC must fit, and the symbol must have meant the same security on the first
  day of the period.
* **A missing session is shown.** The sessions come from the exchanges' rules (``nyse_calendar_v1``). A session without a
  bar is listed in the receipt; a bar on a day without a session is refused.
* **The day of a bar.** Until 2026-12-06 a bar is stamped with midnight in New York. Since 2026-12-07 it is stamped with
  21:00 of the evening before, when the overnight session opens. Any other time is refused.
* **When something was known.** The provider does not say when a split was announced. It counts as known from the open of
  the session that trades with it, which is later than in reality and never earlier. A dividend counts from the end of the
  day on which it was declared, or from its ex-dividend session when that day is missing.
* Trades before 9:30 and after 16:00 belong to the provider's day. The documentation does not say which of them its daily
  prices use.

The licence
-----------
The terms allow storing the data for personal use while the licence lasts. When it ends, everything stored has to be deleted
within 30 days. A store therefore begins with a record of who allowed what, and :meth:`PriceStoreV1.purge` deletes every
answer. Receipts stay: they hold hashes, counts and dates, from which no price can be recovered.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http.client import HTTPException
from pathlib import Path
from typing import Any, Final, NoReturn, Protocol, Self
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .corporate_actions import CorporateAction, CorporateActionType
from .nyse_calendar_v1 import NEW_YORK_V1, nyse_open_v1, nyse_session_days_v1
from .sec_fundamentals_refresh_v1 import ResponseArchiveV1, SecRefreshError
from .session_bars_v1 import SessionPriceV1

PROVIDER_V1: Final = "MASSIVE"
HOST_V1: Final = "https://api.massive.com"
KEY_VARIABLE_V1: Final = "MASSIVE_API_KEY"
RECEIPT_SCHEMA_V1: Final = "massive-eod-receipt-v1"
LICENCE_SCHEMA_V1: Final = "massive-eod-licence-v1"
TERMS_V1: Final = "https://massive.com/legal/market-data-terms-of-service"
#: The version whose storing and deleting clauses this store follows.
TERMS_VERSION_V1: Final = "2026-11-03"
#: The free plan allows five requests a minute.
SECONDS_BETWEEN_REQUESTS_V1: Final = 12.5
MAX_SHARES_V1: Final = 200

_COMPANY, _FUND = "CS", "ETF"
_VENUES: Final = frozenset({"XNYS", "XNAS", "ARCX", "XASE", "BATS"})
_STATUSES: Final = frozenset({"OK", "DELAYED"})
_MAX_BYTES: Final = 32 * 1024 * 1024


class MassiveError(ValueError):
    """The answer for one share cannot be used."""


class MassiveAccessError(MassiveError):
    """The provider refuses to serve this account at all; asking for the next share is pointless."""


# ---------------------------------------------------------------------------
# What is asked
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShareV1:
    """``cik10`` is the company's number at the SEC; None for a fund, which is checked by its exchange and kind alone."""

    symbol: str
    venue: str
    cik10: str | None

    def __post_init__(self) -> None:
        if not self.symbol or not all(part.isalnum() and part.isupper() and part.isascii() for part in self.symbol.split(".")):
            raise MassiveError(f"symbol_invalid:{self.symbol[:20]}")
        if self.venue not in _VENUES:
            raise MassiveError(f"exchange_not_supported:{self.symbol}")
        if self.cik10 is not None and (len(self.cik10) != 10 or not self.cik10.isdigit()):
            raise MassiveError(f"cik_invalid:{self.symbol}")


def overview_url_v1(symbol: str, day: date) -> str:
    return f"{HOST_V1}/v3/reference/tickers/{quote(symbol, safe='')}?{urlencode({'date': day.isoformat()})}"


def bars_url_v1(symbol: str, first: date, last: date) -> str:
    asked = urlencode({"adjusted": "false", "sort": "asc", "limit": 50000})
    return f"{HOST_V1}/v2/aggs/ticker/{quote(symbol, safe='')}/range/1/day/{first}/{last}?{asked}"


def splits_url_v1(symbol: str, first: date, last: date) -> str:
    return f"{HOST_V1}/stocks/v1/splits?" + urlencode({
        "ticker": symbol, "execution_date.gte": first, "execution_date.lte": last, "sort": "execution_date.asc", "limit": 5000})


def dividends_url_v1(symbol: str, first: date, last: date) -> str:
    return f"{HOST_V1}/stocks/v1/dividends?" + urlencode({
        "ticker": symbol, "ex_dividend_date.gte": first, "ex_dividend_date.lte": last, "sort": "ex_dividend_date.asc", "limit": 5000})


# ---------------------------------------------------------------------------
# What is read
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SplitV1:
    day: date
    ratio: Decimal  # new shares for one old share
    source_id: str


@dataclass(frozen=True, slots=True)
class DividendV1:
    day: date  # the first session that trades without it
    amount: Decimal
    currency: str
    declared: date | None
    source_id: str


@dataclass(frozen=True, slots=True)
class SharePricesV1:
    """Prices as they were traded, in time order, with what a holder received besides them."""

    share: ShareV1
    figi: str
    currency: str
    first: date
    last: date
    prices: tuple[SessionPriceV1, ...] = field(repr=False)
    splits: tuple[SplitV1, ...]
    dividends: tuple[DividendV1, ...]
    missing: tuple[date, ...]
    fetched_at: datetime
    #: Splits before ``first``, asked for from ``splits_from`` on. The prices contain them already; a number of shares filed before them does not.
    earlier_splits: tuple[SplitV1, ...] = ()
    splits_from: date | None = None

    def actions(self, instrument_id: str) -> tuple[CorporateAction, ...]:
        """Splits and dividends for ``session_bars_v1``, never known earlier than they really were."""
        found = []
        for split in (*self.earlier_splits, *self.splits):
            opened = nyse_open_v1(split.day)
            found.append(CorporateAction(
                instrument_id, CorporateActionType.SPLIT, opened, opened, max(self.fetched_at, opened), PROVIDER_V1, split.source_id,
                ratio=split.ratio))
        for paid in self.dividends:
            opened = nyse_open_v1(paid.day)
            known = opened if paid.declared is None else min(
                opened, datetime.combine(paid.declared + timedelta(days=1), datetime.min.time(), NEW_YORK_V1))
            found.append(CorporateAction(
                instrument_id, CorporateActionType.CASH_DIVIDEND, known, opened, max(self.fetched_at, opened), PROVIDER_V1, paid.source_id,
                amount_per_share=paid.amount, currency=paid.currency))
        return tuple(sorted(found, key=lambda item: (item.effective_at, item.source_identifier)))

    def evidence_sha256(self) -> str:
        """Identity of everything read, apart from the time of reading."""
        content = [
            [self.share.symbol, self.share.venue, self.share.cik10, self.figi, self.currency, str(self.first), str(self.last)],
            [[item.opened.isoformat(), *(format(value.normalize(), "f") for value in (item.open, item.high, item.low, item.close, item.volume))]
             for item in self.prices],
            [[str(item.day), str(item.ratio), item.source_id] for item in self.splits],
            [[str(item.day), format(item.amount.normalize(), "f"), item.currency, str(item.declared), item.source_id] for item in self.dividends]]
        if self.splits_from is not None:
            content.append([str(self.splits_from), [[str(item.day), str(item.ratio), item.source_id] for item in self.earlier_splits]])
        return hashlib.sha256(json.dumps(content, separators=(",", ":")).encode()).hexdigest()


def _refuse_constant(name: str) -> NoReturn:
    raise ValueError(name)


def _answer(body: bytes, what: str) -> dict[str, Any]:
    try:
        answer = json.loads(body, parse_float=Decimal, parse_int=Decimal, parse_constant=_refuse_constant)
    except ValueError as error:
        raise MassiveError(f"{what}_unreadable") from error
    if not isinstance(answer, dict) or answer.get("status") not in _STATUSES:
        raise MassiveError(f"{what}_status_unexpected")
    if answer.get("next_url"):
        raise MassiveError(f"{what}_incomplete")
    return answer


def _rows(answer: Mapping[str, Any], what: str) -> list[dict[str, Any]]:
    rows = answer.get("results", [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise MassiveError(f"{what}_unreadable")
    return rows


def _number(row: Mapping[str, Any], name: str, what: str) -> Decimal:
    value = row.get(name)
    if not isinstance(value, Decimal) or value <= 0:
        raise MassiveError(f"{what}_{name}_invalid")
    return value


def _text(row: Mapping[str, Any], name: str, what: str) -> str:
    value = row.get(name)
    if not isinstance(value, str) or not value.strip():
        raise MassiveError(f"{what}_{name}_missing")
    return value


def _day(row: Mapping[str, Any], name: str, what: str) -> date:
    try:
        return date.fromisoformat(_text(row, name, what))
    except ValueError as error:
        if isinstance(error, MassiveError):
            raise
        raise MassiveError(f"{what}_{name}_invalid") from error


@dataclass(frozen=True, slots=True)
class SecurityV1:
    figi: str
    currency: str
    listed: date | None


def parse_overview_v1(body: bytes, share: ShareV1) -> SecurityV1:
    """The security behind the symbol. Refuses another exchange, another kind and another company."""
    found = _answer(body, "description").get("results")
    if not isinstance(found, dict):
        raise MassiveError("description_unreadable")
    if found.get("ticker") != share.symbol or found.get("market") != "stocks":
        raise MassiveError("description_of_another_security")
    if found.get("primary_exchange") != share.venue:
        raise MassiveError("security_on_another_exchange")
    if found.get("type") != (_FUND if share.cik10 is None else _COMPANY):
        raise MassiveError("security_of_another_kind")
    if share.cik10 is not None and found.get("cik") != share.cik10:
        raise MassiveError("symbol_belongs_to_another_company")
    return SecurityV1(_text(found, "composite_figi", "description"), _text(found, "currency_name", "description").upper(),
                      _day(found, "list_date", "description") if found.get("list_date") else None)


def bar_day_v1(milliseconds: Decimal) -> date:
    """The trading day of a daily bar, from the start of its window."""
    if milliseconds % 1000:
        raise MassiveError("bar_time_unexpected")
    start = datetime.fromtimestamp(int(milliseconds) // 1000, UTC).astimezone(NEW_YORK_V1)
    if (start.minute, start.second) != (0, 0) or start.hour not in (0, 21):
        raise MassiveError("bar_time_unexpected")
    return start.date() + timedelta(days=1 if start.hour == 21 else 0)


def parse_bars_v1(body: bytes, symbol: str, days: Sequence[date]) -> tuple[SessionPriceV1, ...]:
    """The bars of ``symbol``, each on one of ``days``."""
    answer = _answer(body, "bars")
    if answer.get("ticker") != symbol:
        raise MassiveError("bars_of_another_security")
    if answer.get("adjusted") is not False:
        raise MassiveError("bars_are_adjusted")
    sessions, before = set(days), date.min
    prices = []
    for row in _rows(answer, "bars"):
        if row.get("otc"):
            raise MassiveError("bars_from_outside_an_exchange")
        day = bar_day_v1(_number(row, "t", "bars"))
        if day not in sessions:
            raise MassiveError(f"bar_without_a_session:{day}")
        if day <= before:
            raise MassiveError(f"bars_out_of_order:{day}")
        before = day
        opened, high, low, closed = (_number(row, name, "bars") for name in "ohlc")
        if low > min(opened, closed) or high < max(opened, closed):
            raise MassiveError(f"bar_contradicts_itself:{day}")
        prices.append(SessionPriceV1(nyse_open_v1(day), opened, high, low, closed, _number(row, "v", "bars")))
    return tuple(prices)


def _events(body: bytes, what: str, symbol: str, day_name: str, days: Sequence[date]) -> list[tuple[date, str, dict[str, Any]]]:
    sessions, seen, found = set(days), set(), []
    for row in _rows(_answer(body, what), what):
        if row.get("ticker") != symbol:
            raise MassiveError(f"{what}_of_another_security")
        day, source_id = _day(row, day_name, what), _text(row, "id", what)
        if day not in sessions:
            raise MassiveError(f"{what}_without_a_session:{day}")
        if source_id in seen:
            raise MassiveError(f"{what}_named_twice")
        seen.add(source_id)
        found.append((day, source_id, row))
    return sorted(found, key=lambda item: item[:2])


def parse_splits_v1(body: bytes, symbol: str, days: Sequence[date]) -> tuple[SplitV1, ...]:
    return tuple(SplitV1(day, _number(row, "split_to", "splits") / _number(row, "split_from", "splits"), source_id)
                 for day, source_id, row in _events(body, "splits", symbol, "execution_date", days))


def parse_dividends_v1(body: bytes, symbol: str, days: Sequence[date]) -> tuple[DividendV1, ...]:
    return tuple(DividendV1(day, _number(row, "cash_amount", "dividends"), _text(row, "currency", "dividends").upper(),
                            _day(row, "declaration_date", "dividends") if row.get("declaration_date") else None, source_id)
                 for day, source_id, row in _events(body, "dividends", symbol, "ex_dividend_date", days))


def read_share_v1(share: ShareV1, first: date, last: date, get: Callable[[str], bytes], fetched_at: datetime,
                  splits_from: date | None = None) -> SharePricesV1:
    """Ask for everything about one share and check it. A share listed later starts on its first day.

    ``splits_from`` asks for splits from an earlier day than the prices: whoever multiplies a price by a number of shares from an
    older report needs every split since that report."""
    if splits_from is not None and splits_from > first:
        raise MassiveError("splits_must_start_before_the_prices")
    security = parse_overview_v1(get(overview_url_v1(share.symbol, last)), share)
    if security.listed is not None and security.listed > first:
        first = security.listed
    elif parse_overview_v1(get(overview_url_v1(share.symbol, first)), share).figi != security.figi:
        raise MassiveError("symbol_meant_another_security_before")
    days = nyse_session_days_v1(first, last)
    if not days:
        raise MassiveError("no_session_in_the_period")
    prices = parse_bars_v1(get(bars_url_v1(share.symbol, first, last)), share.symbol, days)
    if not prices:
        raise MassiveError("no_prices")
    since = first if splits_from is None else splits_from
    splits = parse_splits_v1(get(splits_url_v1(share.symbol, since, last)), share.symbol, nyse_session_days_v1(since, last))
    dividends = parse_dividends_v1(get(dividends_url_v1(share.symbol, first, last)), share.symbol, days)
    if any(item.currency != security.currency for item in dividends):
        raise MassiveError("dividends_in_another_currency")
    traded = {item.opened.date() for item in prices}
    return SharePricesV1(share, security.figi, security.currency, first, last, prices, tuple(item for item in splits if item.day >= first), dividends,
                         tuple(day for day in days if day not in traded), fetched_at, tuple(item for item in splits if item.day < first), splits_from)


# ---------------------------------------------------------------------------
# The provider
# ---------------------------------------------------------------------------


class _NoRedirect(HTTPRedirectHandler):
    """Following a redirect would hand the key to whatever address the answer names."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class _Answer(Protocol):
    def read(self, amount: int) -> bytes: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, *args: object) -> object: ...


class MassiveClientV1:
    """Asks one question at a time, slowly enough for the free plan. The key goes into a header, never into an address."""

    def __init__(self, key: str, *, send: Callable[..., _Answer] | None = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if not key.strip() or not key.isascii() or not key.isprintable():
            raise MassiveAccessError("massive_key_missing")
        self._key, self._sleep, self._clock = key.strip(), sleep, clock
        self._send = send or build_opener(_NoRedirect()).open
        self._next = 0.0

    def fetch(self, url: str) -> bytes:
        if not url.startswith(HOST_V1 + "/"):
            raise MassiveError("address_outside_the_provider")
        for attempt in range(4):
            wait = self._next - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._next = self._clock() + SECONDS_BETWEEN_REQUESTS_V1
            request = Request(url, headers={"Authorization": f"Bearer {self._key}", "Accept": "application/json"})
            try:
                with self._send(request, timeout=30) as response:
                    body = response.read(_MAX_BYTES + 1)
            except HTTPError as error:
                code = error.code
                error.close()
                if code in (429, 500, 502, 503, 504) and attempt < 3:
                    self._sleep(60)
                    continue
                if code in (401, 403, 429):
                    raise MassiveAccessError(f"massive_refused:{code}") from None
                raise MassiveError(f"massive_request_failed:{code}") from None
            except (URLError, TimeoutError, ConnectionError, HTTPException) as error:
                raise MassiveAccessError("massive_not_reachable") from error
            if len(body) > _MAX_BYTES:
                raise MassiveError("massive_answer_too_large")
            return body
        raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------


class PriceStoreV1:
    """A directory with the licence record, the exact answers and the receipts."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.answers = ResponseArchiveV1(root / "responses")

    def begin(self, *, terms_accepted_on: date, today: date, invented: bool = False) -> None:
        """Record that the account holder accepted the terms. The platform never accepts them for anybody.

        ``invented`` marks a store for tests and demonstrations. Every page that shows its prices says so."""
        if terms_accepted_on > today:
            raise MassiveError("terms_accepted_in_the_future")
        if self.root.exists() and any(self.root.iterdir()):
            raise MassiveError("store_directory_is_not_empty")
        self.root.mkdir(parents=True, exist_ok=True)
        self._write("LICENCE.json", {
            "schema": LICENCE_SCHEMA_V1, "provider": PROVIDER_V1, "plan": "Stocks Basic", "terms": TERMS_V1, "terms_version": TERMS_VERSION_V1,
            "terms_accepted_on": terms_accepted_on.isoformat(), "allowed_use": "personal, non-business", "invented": invented,
            "delete_within_days_after_the_end": 30, "ended_on": None})

    def licence(self) -> dict[str, Any]:
        try:
            found: dict[str, Any] = json.loads((self.root / "LICENCE.json").read_bytes())
            if found["schema"] != LICENCE_SCHEMA_V1:
                raise MassiveError("licence_record_unexpected")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise MassiveError("licence_record_missing") from error
        return found

    def check_licence(self) -> None:
        if self.licence()["ended_on"] is not None:
            raise MassiveError("licence_has_ended")

    def _write(self, name: str, content: Mapping[str, Any]) -> None:
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        partial = path.with_name(path.name + ".partial")
        partial.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(partial, path)

    def _receipt_paths(self) -> list[Path]:
        return sorted((self.root / "receipts").glob("fetch-*.json"))

    def save_receipt(self, receipt: Mapping[str, Any]) -> None:
        name = f"receipts/fetch-{datetime.fromisoformat(receipt['started_at']).astimezone(UTC):%Y%m%dT%H%M%S%fZ}.json"
        if (self.root / name).exists():
            raise MassiveError("receipt_exists")
        self._write(name, receipt)

    def newest_receipt(self, *, with_prices: bool = False) -> dict[str, Any]:
        """The last run. ``with_prices`` prefers the last one that asked for every share: a run that was cut short, as by a
        lost connection, must not hide the prices of an earlier whole one. Runs that brought no share at all never count."""
        cut_short: dict[str, Any] | None = None
        for path in reversed(self._receipt_paths()):
            receipt: dict[str, Any] = json.loads(path.read_bytes())
            if receipt.get("schema") != RECEIPT_SCHEMA_V1:
                raise MassiveError("receipt_unexpected")
            if not with_prices:
                return receipt
            if receipt["counts"].get("OK"):
                if not receipt.get("cut_short", False):
                    return receipt
                cut_short = cut_short or receipt
        if cut_short is not None:
            return cut_short
        raise MassiveError("no_receipt")

    def unfinished(self, first: date, last: date) -> dict[str, str]:
        """Answers that a run for the same period already has, by address. Only of shares that were read without a problem."""
        try:
            found = json.loads((self.root / "UNFINISHED.json").read_bytes())
            answers = found["answers"] if (found["first"], found["last"]) == (str(first), str(last)) else {}
            return {str(url): str(sha) for url, sha in answers.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}

    def answered(self, first: date, last: date) -> dict[str, str]:
        """The answers of the last run, if it was for the same period, by address. Only of shares that were read without a problem."""
        try:
            receipt = self.newest_receipt(with_prices=True)
        except MassiveError:
            return {}
        if (receipt["first"], receipt["last"]) != (str(first), str(last)):
            return {}
        return {url: sha for row in receipt["shares"] if row["status"] == "OK" for url, sha in row["responses"].items()}

    def save_unfinished(self, first: date, last: date, answers: Mapping[str, str]) -> None:
        self._write("UNFINISHED.json", {"first": str(first), "last": str(last), "answers": dict(answers)})

    def forget_unfinished(self) -> None:
        (self.root / "UNFINISHED.json").unlink(missing_ok=True)

    def stored_files(self) -> list[Path]:
        """Every file that holds provider data. Anything that this store did not write is refused, never deleted."""
        self.licence()
        folder = self.root / "responses"
        if folder.is_symlink():
            raise MassiveError("store_holds_a_link")
        found = []
        for path in sorted(folder.rglob("*")) if folder.exists() else []:
            if path.is_symlink():
                raise MassiveError("store_holds_a_link")
            if path.is_dir():
                continue
            if ".json.gz" not in path.name or path.parent.name != path.name[:2] or path.parent.parent != folder:
                raise MassiveError(f"store_holds_an_unknown_file:{path.name[:40]}")
            found.append(path)
        return found

    def purge(self, *, ended_on: date, now: datetime) -> dict[str, Any]:
        """Delete every answer of the provider and close the store for good."""
        if ended_on > now.date():
            raise MassiveError("licence_ends_in_the_future")
        files, licence = self.stored_files(), self.licence()
        self._write("LICENCE.json", {**licence, "ended_on": ended_on.isoformat()})  # first: an interrupted purge can only go on
        for path in files:
            path.unlink()
        done = {"schema": "massive-eod-purge-v1", "ended_on": ended_on.isoformat(), "purged_at": now.isoformat(),
                "deleted": sorted({path.name.split(".")[0] for path in files}), "left": len(self.stored_files())}
        self._write(f"receipts/purge-{now.astimezone(UTC):%Y%m%dT%H%M%S%fZ}.json", done)
        return done


# ---------------------------------------------------------------------------
# A run
# ---------------------------------------------------------------------------


def last_finished_session_v1(now: datetime) -> date:
    """The newest session whose whole day is over in New York, the evening included."""
    yesterday = now.astimezone(NEW_YORK_V1).date() - timedelta(days=1)
    return nyse_session_days_v1(yesterday - timedelta(days=14), yesterday)[-1]


def _described(prices: SharePricesV1) -> dict[str, Any]:
    return {"first": str(prices.first), "last": str(prices.last), "figi": prices.figi, "currency": prices.currency,
            "sessions": len(prices.prices), "missing_sessions": [str(day) for day in prices.missing],
            "splits": len(prices.splits), "dividends": len(prices.dividends), "evidence_sha256": prices.evidence_sha256()}


def fetch_shares_v1(shares: Sequence[ShareV1], first: date, last: date, fetch: Callable[[str], bytes], store: PriceStoreV1, *,
                    clock: Callable[[], datetime] = lambda: datetime.now(UTC), reuse: bool = False,
                    splits_from: date | None = None) -> dict[str, Any]:
    """Fetch every share, keep the answers and the receipt. One unusable share does not stop the others.

    A run that was interrupted goes on where it stopped: at five requests a minute a new start would take long.
    ``reuse`` also takes the answers of the last run for the same period, so that one more share costs five requests."""
    store.check_licence()
    if not 1 <= len(shares) <= MAX_SHARES_V1 or len({share.symbol for share in shares}) != len(shares):
        raise MassiveError("list_of_shares_invalid")
    started = clock()
    if first > last or last > last_finished_session_v1(started):
        raise MassiveError("period_invalid")
    rows: list[dict[str, Any]] = []
    stopped = False
    had = {**(store.answered(first, last) if reuse else {}), **store.unfinished(first, last)}
    for share in shares:
        answers: dict[str, str] = {}
        row: dict[str, Any] = {"symbol": share.symbol, "venue": share.venue, "cik": share.cik10, "responses": answers}

        def get(url: str, kept: dict[str, str] = answers) -> bytes:
            if url in had:
                try:
                    body = store.answers.get(had[url])
                    kept[url] = had[url]
                    return body
                except SecRefreshError:
                    pass  # lost or altered: ask again
            body = fetch(url)
            kept[url] = store.answers.put(body)
            return body

        if stopped:
            row.update(status="NOT_ATTEMPTED")
        else:
            try:
                row.update(status="OK", **_described(read_share_v1(share, first, last, get, started, splits_from)))
                had.update(answers)
                store.save_unfinished(first, last, had)
            except MassiveError as error:
                row.update(status="FAILED", reason=str(error)[:200])
                stopped = isinstance(error, MassiveAccessError)
        rows.append(row)
    states = Counter(str(row["status"]) for row in rows)
    receipt = {"schema": RECEIPT_SCHEMA_V1, "first": str(first), "last": str(last), "started_at": started.isoformat(),
               "finished_at": clock().isoformat(), "status": "OK" if states["OK"] == len(rows) else "INCOMPLETE",
               "counts": dict(states), "cut_short": stopped, "shares": rows}
    if splits_from is not None:
        receipt["splits_from"] = str(splits_from)
    store.save_receipt(receipt)
    if not stopped:
        store.forget_unfinished()
    return receipt


def stored_shares_v1(store: PriceStoreV1, receipt: Mapping[str, Any]) -> tuple[SharePricesV1, ...]:
    """The shares of a receipt, read again from the stored answers. Refuses anything that no longer gives the same."""
    store.check_licence()
    found = []
    for row in receipt["shares"]:
        if row["status"] != "OK":
            continue
        responses: Mapping[str, str] = row["responses"]

        def get(url: str, kept: Mapping[str, str] = responses) -> bytes:
            if url not in kept:
                raise MassiveError("answer_not_in_the_receipt")
            try:
                return store.answers.get(kept[url])
            except SecRefreshError as error:
                raise MassiveError(str(error)) from error

        prices = read_share_v1(ShareV1(row["symbol"], row["venue"], row["cik"]), date.fromisoformat(receipt["first"]),
                               date.fromisoformat(receipt["last"]), get, datetime.fromisoformat(receipt["started_at"]),
                               date.fromisoformat(receipt["splits_from"]) if "splits_from" in receipt else None)
        if prices.evidence_sha256() != row["evidence_sha256"]:
            raise MassiveError(f"stored_answers_read_differently:{row['symbol']}")
        found.append(prices)
    return tuple(found)


__all__ = [
    "HOST_V1", "KEY_VARIABLE_V1", "PROVIDER_V1", "DividendV1", "MassiveAccessError", "MassiveClientV1", "MassiveError",
    "PriceStoreV1", "SecurityV1", "SharePricesV1", "ShareV1", "SplitV1", "bar_day_v1", "bars_url_v1", "dividends_url_v1",
    "fetch_shares_v1", "last_finished_session_v1", "overview_url_v1", "parse_bars_v1", "parse_dividends_v1", "parse_overview_v1",
    "parse_splits_v1", "read_share_v1", "splits_url_v1", "stored_shares_v1",
]
