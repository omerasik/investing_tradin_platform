"""An invented store of closing prices, filled through the real reader, so that the browser tests read it as the terminal does.

Two symbols that do not exist: a share that rises 1 % on every fifth session, with one split, and a fund that never moves.
"""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from trade_platform.massive_eod_v1 import (
    PriceStoreV1,
    ShareV1,
    fetch_shares_v1,
    last_finished_session_v1,
)
from trade_platform.nyse_calendar_v1 import NEW_YORK_V1, nyse_session_days_v1

SHARE, FUND = "ZZHIST", "ZZFLAT"
SESSIONS = 300
#: Counted from the newest session: the day of the split.
SPLIT_BACK = 100


def _stamp(day):
    start = datetime(day.year, day.month, day.day, tzinfo=NEW_YORK_V1)
    if day.isoformat() >= "2026-12-07":
        start = (start - timedelta(days=1)).replace(hour=21)
    return int(start.timestamp()) * 1000


def write(root: Path) -> None:
    now = datetime.now(UTC)
    last = last_finished_session_v1(now)
    days = nyse_session_days_v1(last - timedelta(days=SESSIONS * 2), last)[-SESSIONS:]
    split_at = SESSIONS - 1 - SPLIT_BACK

    def price(index):
        whole = round(100 * 1.01 ** (index // 5), 2)
        return round(whole / (2 if index >= split_at else 1), 3)

    def get(url):
        parts, fund = urlsplit(url), FUND in url
        if parts.path.startswith("/v3/"):
            return json.dumps({"status": "OK", "results": {
                "ticker": FUND if fund else SHARE, "market": "stocks", "primary_exchange": "ARCX" if fund else "XNAS", "type": "ETF" if fund else "CS",
                "cik": None if fund else "0000000042", "composite_figi": "BBGFLAT" if fund else "BBGHIST", "currency_name": "usd",
                "list_date": "1999-01-04", "name": "Invented"}}).encode()
        if parts.path.startswith("/v2/"):
            rows = [{"o": c, "h": c, "l": c, "c": c, "v": 10, "t": _stamp(day)} for index, day in enumerate(days) for c in [50 if fund else price(index)]]
            return json.dumps({"ticker": FUND if fund else SHARE, "adjusted": False, "status": "OK", "results": rows}).encode()
        rows = []
        if parts.path.endswith("splits") and not fund:
            rows = [{"ticker": SHARE, "execution_date": str(days[split_at]), "split_to": 2, "split_from": 1, "id": "s"}]
        return json.dumps({"status": "OK", "results": rows}).encode()

    store = PriceStoreV1(root)
    store.begin(terms_accepted_on=now.date(), today=now.date(), invented=True)
    receipt = fetch_shares_v1((ShareV1(SHARE, "XNAS", "0000000042"), ShareV1(FUND, "ARCX", None)), days[0], days[-1], get, store)
    if receipt["status"] != "OK":
        raise RuntimeError(json.dumps(receipt["shares"])[:500])
