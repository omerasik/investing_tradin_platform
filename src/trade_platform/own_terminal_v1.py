"""The data behind ``scripts/my_terminal.py``: one person's own terminal with real filings and prices. ``RESEARCH_ONLY``.

The script starts the terminal; this module keeps its settings, its list of companies and funds, and says what is due.

* **The person decides.** The contact address for the SEC, the price provider's key and the day on which its terms were
  accepted are asked once and kept in a file that only this computer has. Without them that source stays off. Nothing is
  accepted for anybody.
* **Due means a new session or a new day.** Prices are asked for once after each finished session, filings once a day.
* **Funds need an entry too.** A company gets its entry from its filings; a fund has none, so it is entered here.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import tempfile
import zipfile
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from .domain import AssetClass
from .massive_eod_v1 import (
    MassiveError,
    PriceStoreV1,
    ShareV1,
    last_finished_session_v1,
    overview_url_v1,
)
from .persistence import PostgresDatabase
from .professional_instruments import (
    InstrumentType,
    PostgresProfessionalInstrumentMaster,
    ProfessionalInstrument,
    RepresentationKind,
    SessionType,
)
from .sec_fundamentals_refresh_v1 import LIST_SCHEMA, parse_company_list_v1

SETTINGS_SCHEMA_V1: Final = "own-terminal-settings-v1"
LIST_SCHEMA_V1: Final = "own-terminal-list-v1"
#: Characters of the password.
MIN_LENGTH_V1: Final = 10
#: Filings are looked up again after this time.
FILINGS_EVERY_V1: Final = timedelta(hours=20)
#: What could not be read is asked for again after this time.
RETRY_AFTER_V1: Final = timedelta(hours=6)
_FUND_EXCHANGES: Final = {"ARCX": "NYSE Arca", "XNAS": "NASDAQ", "BATS": "Cboe BZX", "XNYS": "New York Stock Exchange"}
_COMPANY_EXCHANGES: Final = ("XNAS", "XNYS")


class OwnTerminalError(ValueError):
    """The settings or the list cannot be used."""


def write_private_v1(path: Path, content: Mapping[str, Any]) -> None:
    """Replace a file in one step; readable by its owner alone where the system knows owners."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.unlink(missing_ok=True)
    with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        file.write(json.dumps(content, indent=2, sort_keys=True) + "\n")
    os.replace(partial, path)


# -- settings ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, repr=False)
class SettingsV1:
    database_password: str
    operator_token: str
    session_secret: str
    password: str  # to sign in to the terminal, chosen by the person
    sec_contact: str = ""
    massive_key: str = ""
    massive_terms_accepted_on: str = ""

    def __repr__(self) -> str:
        return "SettingsV1(...)"  # nothing of it belongs in a log


def new_settings_v1(password: str) -> SettingsV1:
    return with_password_v1(SettingsV1(secrets.token_hex(24), secrets.token_hex(32), secrets.token_hex(32), ""), password)


def with_password_v1(settings: SettingsV1, password: str) -> SettingsV1:
    if len(password) < MIN_LENGTH_V1 or password != password.strip() or not password.isprintable():
        raise OwnTerminalError(f"password_needs_{MIN_LENGTH_V1}_characters")
    return replace(settings, password=password)


def load_settings_v1(path: Path) -> SettingsV1 | None:
    """None when there are none yet. A damaged file is refused: new secrets would lock the person out of the database."""
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.pop("schema") != SETTINGS_SCHEMA_V1:
            raise OwnTerminalError("settings_schema_unexpected")
        found = SettingsV1(**raw)
        if not all(isinstance(value, str) for value in asdict(found).values()) or not all(
                (found.database_password, found.operator_token, found.session_secret, found.password)):
            raise OwnTerminalError("settings_incomplete")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        raise error if isinstance(error, OwnTerminalError) else OwnTerminalError("settings_unreadable") from None
    return found


def save_settings_v1(path: Path, settings: SettingsV1) -> None:
    write_private_v1(path, {"schema": SETTINGS_SCHEMA_V1, **asdict(settings)})


def with_sources_v1(settings: SettingsV1, *, sec_contact: str = "", massive_key: str = "", accepted_on: str = "", today: date) -> SettingsV1:
    """The settings with the answers of the person. A price key counts only together with the day the terms were accepted."""
    contact, key = sec_contact.strip(), massive_key.strip()
    if contact and ("@" not in contact or not contact.isascii() or not contact.isprintable()):
        raise OwnTerminalError("contact_needs_a_mail_address")
    if key:
        if not key.isascii() or not key.isprintable() or " " in key:
            raise OwnTerminalError("key_unreadable")
        try:
            accepted = date.fromisoformat(accepted_on.strip())
        except ValueError as error:
            raise OwnTerminalError("day_of_acceptance_missing") from error
        if accepted > today:
            raise OwnTerminalError("day_of_acceptance_in_the_future")
        settings = replace(settings, massive_key=key, massive_terms_accepted_on=accepted.isoformat())
    return replace(settings, sec_contact=contact) if contact else settings


# -- companies and funds -----------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FundV1:
    symbol: str
    venue: str
    listing_date: date


#: The usual yardstick. More are added with ``--add``.
DEFAULT_FUNDS_V1: Final = (FundV1("SPY", "ARCX", date(1993, 1, 22)),)


@dataclass(frozen=True, slots=True)
class OwnListV1:
    """``added`` holds what the person added to the delivered company list, in the form of that list."""

    added: tuple[Mapping[str, str], ...] = ()
    funds: tuple[FundV1, ...] = DEFAULT_FUNDS_V1


def load_list_v1(path: Path) -> OwnListV1:
    if not path.exists():
        return OwnListV1()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["schema"] != LIST_SCHEMA_V1:
            raise OwnTerminalError("list_schema_unexpected")
        added = tuple({name: str(item[name]) for name in ("symbol", "venue", "cik", "listing_date")} for item in raw["companies"])
        return OwnListV1(added, tuple(FundV1(str(f["symbol"]), str(f["venue"]), date.fromisoformat(f["listing_date"])) for f in raw["funds"]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise error if isinstance(error, OwnTerminalError) else OwnTerminalError("list_unreadable") from error


def save_list_v1(path: Path, found: OwnListV1) -> None:
    write_private_v1(path, {"schema": LIST_SCHEMA_V1, "companies": [dict(item) for item in found.added],
                            "funds": [{"symbol": f.symbol, "venue": f.venue, "listing_date": f.listing_date.isoformat()} for f in found.funds]})


def company_list_v1(delivered: bytes, own: OwnListV1) -> bytes:
    """The delivered list with the added companies, as ``parse_company_list_v1`` reads it. A company in both counts once."""
    raw = json.loads(delivered)
    if raw.get("schema") != LIST_SCHEMA:
        raise OwnTerminalError("company_list_schema_unexpected")
    known = {item["cik"] for item in raw["companies"]}
    raw["companies"] += [dict(item) for item in own.added if item["cik"] not in known]
    body = json.dumps(raw, sort_keys=True).encode()
    parse_company_list_v1(body)
    return body


def shares_v1(companies: bytes, own: OwnListV1) -> tuple[ShareV1, ...]:
    return (*(ShareV1(item.symbol, item.venue, item.cik10) for item in parse_company_list_v1(companies).companies),
            *(ShareV1(fund.symbol, fund.venue, None) for fund in own.funds))


def add_v1(own: OwnListV1, symbol: str, fetch: Callable[[str], bytes], day: date) -> OwnListV1:
    """Look a symbol up at the price provider and add it as a company or as a fund. Anything else is refused by name."""
    share = ShareV1(symbol, "XNAS", None)  # checks the spelling
    try:
        found = json.loads(fetch(overview_url_v1(share.symbol, day)))["results"]
        kind, venue, listed = found["type"], found["primary_exchange"], date.fromisoformat(found["list_date"])
        if found["ticker"] != symbol or found["market"] != "stocks" or found["currency_name"].upper() != "USD":
            raise OwnTerminalError("symbol_is_another_security")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise error if isinstance(error, (OwnTerminalError, MassiveError)) else OwnTerminalError("symbol_description_incomplete") from error
    if kind == "ETF" and venue in _FUND_EXCHANGES:
        kept = tuple(fund for fund in own.funds if fund.symbol != symbol)
        return replace(own, funds=(*kept, FundV1(symbol, venue, listed)))
    if kind == "CS" and venue in _COMPANY_EXCHANGES and isinstance(found.get("cik"), str):
        entry = {"symbol": symbol, "venue": venue, "cik": found["cik"], "listing_date": listed.isoformat()}
        return replace(own, added=(*(item for item in own.added if item["cik"] != entry["cik"]), entry))
    raise OwnTerminalError(f"only_us_companies_and_funds:{kind}:{venue}"[:80])


def register_funds_v1(database: PostgresDatabase, funds: Sequence[FundV1], now: datetime) -> list[str]:
    """Enter each fund once, so that a portfolio can hold it. Returns the symbols that are new."""
    master, new = PostgresProfessionalInstrumentMaster(database), []
    for fund in funds:
        with database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM professional_instruments WHERE canonical_symbol=%s AND venue=%s", (fund.symbol, fund.venue))
            if cursor.fetchone() is not None:
                continue
        master.register(ProfessionalInstrument(
            instrument_id=f"US:{fund.venue}:{fund.symbol}", asset_class=AssetClass.ETF, instrument_type=InstrumentType.ETF,
            exchange_name=_FUND_EXCHANGES[fund.venue], venue=fund.venue, mic=fund.venue, canonical_symbol=fund.symbol,
            listing_date=fund.listing_date, base_currency="USD", quote_currency="USD", settlement_currency="USD",
            contract_multiplier=Decimal(1), contract_size=Decimal(1), tick_size=Decimal("0.01"), lot_size=Decimal(1), price_precision=2,
            quantity_precision=0, trading_timezone="America/New_York", market_session_type=SessionType.US_EQUITY,
            representation_kind=RepresentationKind.DIRECT, registered_at=now))
        new.append(fund.symbol)
    return new


# -- what is due -------------------------------------------------------------------------------------------------------


def prices_due_v1(store: PriceStoreV1, shares: Sequence[ShareV1], now: datetime) -> bool:
    """Whether a finished session or a share of the list is missing in the newest whole run."""
    store.check_licence()
    try:
        receipt = store.newest_receipt(with_prices=True)
    except MassiveError:
        return True
    asked = {(row["symbol"], row["venue"]) for row in receipt["shares"]}
    if any(row["status"] != "OK" for row in receipt["shares"]) and now - datetime.fromisoformat(receipt["finished_at"]) >= RETRY_AFTER_V1:
        return True
    return (bool(receipt.get("cut_short", False)) or date.fromisoformat(receipt["last"]) < last_finished_session_v1(now)
            or any((share.symbol, share.venue) not in asked for share in shares))


def filings_due_v1(receipt: Path, companies_sha256: str, now: datetime) -> bool:
    try:
        raw = json.loads(receipt.read_text(encoding="utf-8"))
        if raw["company_list_sha256"] != companies_sha256 or not raw["company_counts"].get("OK"):
            return True  # another list, or nothing arrived at all, such as without a connection
        wait = FILINGS_EVERY_V1 if raw["status"] == "OK" else RETRY_AFTER_V1
        return bool(now - datetime.fromisoformat(raw["finished_at"]) >= wait)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


# -- the research files -------------------------------------------------------------------------------------------------


def save_research_v1(folders: Mapping[str, Path], target: Path) -> list[str]:
    """One archive with what the searches and the tracking found: their databases and reports, never their price files.

    These files are not in the database of the terminal. They hold every try, every look at a period and every strategy that
    was fixed before its first day; without them the count of tries would begin again. Returns the names inside. A file
    that is damaged, empty or cannot be read is left out and named in the error, after the archive of all others was stored.
    """
    names: list[str] = []
    damaged: list[str] = []
    partial = target.with_name(target.name + ".partial")
    with tempfile.TemporaryDirectory(dir=target.parent) as between, zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
        for label, folder in sorted(folders.items()):
            for path in sorted((*folder.glob("*.sqlite"), *folder.glob("*.json"))):
                source = Path(between) / f"{label}-{path.name}"
                try:
                    if path.suffix == ".sqlite":  # a plain copy of a database that is being written can be torn
                        with closing(sqlite3.connect(path, timeout=60)) as old, closing(sqlite3.connect(source)) as new:
                            old.backup(new)
                            # An empty file passes the check of SQLite, but it holds no table.
                            sound = new.execute("PRAGMA quick_check").fetchone()[0] == "ok" and new.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] > 0
                    else:
                        source.write_bytes(path.read_bytes())
                        json.loads(source.read_bytes())
                        sound = True
                except (sqlite3.Error, OSError, ValueError):
                    sound = False
                if not sound:
                    damaged.append(path.name)
                    continue
                archive.write(source, f"{label}/{path.name}")
                names.append(f"{label}/{path.name}")
    if names:
        partial.chmod(0o600)
        os.replace(partial, target)
    else:
        partial.unlink()
    if damaged:
        raise OwnTerminalError(f"these files are damaged and were left out: {', '.join(damaged)}")
    return names


def spare_research_v1(archives: Sequence[Path], keep: int) -> tuple[list[Path], list[str]]:
    """Which older archives may go, and which files the newest one lacks. An archive that holds a file the newest lacks is never spare."""
    held: dict[Path, set[str]] = {}
    for path in sorted(archives):
        try:
            with zipfile.ZipFile(path) as archive:
                held[path] = set(archive.namelist())
        except (OSError, zipfile.BadZipFile):
            held[path] = set()
    if not held:
        return [], []
    newest = held[max(held)]
    return [path for path in list(held)[:-keep] if held[path] <= newest], sorted(set().union(*held.values()) - newest)


__all__ = [
    "DEFAULT_FUNDS_V1", "FundV1", "OwnListV1", "OwnTerminalError", "SettingsV1", "add_v1", "company_list_v1", "filings_due_v1", "load_list_v1",
    "load_settings_v1", "new_settings_v1", "prices_due_v1", "register_funds_v1", "save_list_v1", "save_research_v1", "save_settings_v1", "shares_v1", "spare_research_v1", "with_password_v1",
    "with_sources_v1",
    "write_private_v1",
]
