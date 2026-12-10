"""Connectivity probe from the runtime that would acquire data. Standard library only.

Public, unauthenticated, header-or-one-row requests; no data is stored, no credential is sent.
Run it where the acquisition would run (a Cloud Run job in the same region, or Cloud Shell):
the answer depends on the egress country, and a block is reported, never worked around.
"""

from __future__ import annotations

import sys
import urllib.error
import urllib.request

PROBES = (
    ("bybit_rest_time", "GET", "https://api.bybit.com/v5/market/time"),
    ("bybit_rest_kline", "GET",
     "https://api.bybit.com/v5/market/kline?category=linear&symbol=BTCUSDT&interval=D&limit=1"),
    ("bybit_public_archive_head", "HEAD",
     "https://public.bybit.com/trading/BTCUSDT/BTCUSDT2026-08-01.csv.gz"),
    ("binance_vision_head", "HEAD",
     "https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-08-01.zip"),
)


def probe(method: str, url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "trade-platform-probe/1"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - fixed https URLs
            return response.status, response.read(2048).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read(2048).decode("utf-8", "replace")
    except OSError as error:
        return 0, type(error).__name__


def main() -> int:
    reachable = 0
    for name, method, url in PROBES:
        status, body = probe(method, url)
        blocked = status == 403 and "block access from your country" in body
        verdict = "GEO_BLOCKED" if blocked else "OK" if 200 <= status < 300 else "UNAVAILABLE"
        reachable += verdict == "OK"
        print(f"{name} status={status} {verdict}")
    print(f"reachable={reachable}/{len(PROBES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
