"""Authorized-provider connectivity probe. Standard library only, read-only.

Only the approved Bybit V5 public REST path is probed, bounded to five 1-minute BTCUSDT
candles at the start of the approved 2026-08-01 UTC pilot day (before the 2026-08-20 holdout).
The *response* is validated, not just the HTTP status: retCode, category, symbol, row shape,
exact expected timestamps, numeric OHLCV and OHLC consistency. Nothing is stored; no credential
is sent. The result depends on the egress country; a block is reported, never worked around.
Providers without an approved licence or acquisition decision (public archive, other venues)
are deliberately not contacted.

Exit status: 0 = verified, 2 = geo-blocked, 1 = unavailable or invalid response.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

BASE = "https://api.bybit.com"
SYMBOL = "BTCUSDT"
CATEGORY = "linear"
WINDOW_START_MS = int(datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() * 1000)
CANDLES = 5
STEP_MS = 60_000
WINDOW_END_MS = WINDOW_START_MS + (CANDLES - 1) * STEP_MS
KLINE_PATH = (
    f"/v5/market/kline?category={CATEGORY}&symbol={SYMBOL}&interval=1"
    f"&start={WINDOW_START_MS}&end={WINDOW_END_MS}&limit={CANDLES}"
)


def fetch(path: str) -> tuple[int, str]:
    request = urllib.request.Request(BASE + path, headers={"User-Agent": "trade-platform-probe/1"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.read(65536).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read(2048).decode("utf-8", "replace")
    except OSError as error:
        return 0, type(error).__name__


def is_geo_blocked(status: int, body: str) -> bool:
    return status == 403 and "block access from your country" in body


def validate_time(body: str) -> str | None:
    """Return None when valid, else a short reason."""
    try:
        payload = json.loads(body)
        if payload.get("retCode") != 0:
            return f"retCode={payload.get('retCode')}"
        if int(payload["result"]["timeSecond"]) <= 0:
            return "bad timeSecond"
    except (ValueError, KeyError, TypeError):
        return "malformed time response"
    return None


def validate_kline(body: str) -> str | None:
    """Return None when the payload is exactly the bounded pilot window, else a short reason."""
    try:
        payload = json.loads(body)
        if payload.get("retCode") != 0:
            return f"retCode={payload.get('retCode')}"
        result = payload["result"]
        if result.get("category") != CATEGORY or result.get("symbol") != SYMBOL:
            return "category/symbol mismatch"
        rows = result["list"]
        if len(rows) != CANDLES:
            return f"expected {CANDLES} rows, got {len(rows)}"
        starts = []
        for row in rows:
            if len(row) != 7:
                return "row is not [start,open,high,low,close,volume,turnover]"
            starts.append(int(row[0]))
            _, o, h, low, c, volume, turnover = (Decimal(str(value)) for value in row)
            if not all(v.is_finite() for v in (o, h, low, c, volume, turnover)):
                return "non-finite value"
            if min(o, h, low, c) <= 0 or volume < 0 or turnover < 0:
                return "non-positive price or negative volume"
            if not (low <= o <= h and low <= c <= h):
                return "OHLC inconsistent"
        expected = [WINDOW_START_MS + i * STEP_MS for i in range(CANDLES)]
        if sorted(starts) != expected:
            return "timestamps outside or not equal to the approved window"
        if max(starts) >= int(datetime(2026, 8, 20, tzinfo=timezone.utc).timestamp() * 1000):
            return "holdout violation"
    except (ValueError, KeyError, TypeError, InvalidOperation):
        return "malformed kline response"
    return None


def main() -> int:
    verdicts = []
    for name, path, validate in (
        ("bybit_rest_time", "/v5/market/time", validate_time),
        ("bybit_rest_kline_2026-08-01_1m", KLINE_PATH, validate_kline),
    ):
        status, body = fetch(path)
        if is_geo_blocked(status, body):
            verdict, reason = "GEO_BLOCKED", "provider refuses this egress country"
        elif not 200 <= status < 300:
            verdict, reason = "UNAVAILABLE", f"http {status}"
        else:
            problem = validate(body)
            verdict, reason = ("OK", "response validated") if problem is None else ("INVALID", problem)
        verdicts.append(verdict)
        print(f"{name} status={status} {verdict} ({reason})")
    if all(v == "OK" for v in verdicts):
        print("PROVIDER_VERIFIED bybit_v5_public_rest window=2026-08-01T00:00Z..00:04Z")
        return 0
    return 2 if "GEO_BLOCKED" in verdicts else 1


if __name__ == "__main__":
    sys.exit(main())
