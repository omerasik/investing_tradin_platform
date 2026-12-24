"""Writes ``share-price-chart.json``: real ``share_price_chart_v1`` output over invented prices with one split and one missing day.

Run from the repository root: ``PYTHONPATH=src:. python web/e2e/support/fixtures/generate_share_price_fixture.py``."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from tests.test_share_price_evidence_v1 import FETCHED, price_set
from trade_platform.massive_eod_v1 import SplitV1
from trade_platform.share_price_chart_v1 import share_price_chart_v1

SPLIT_DAY, GAP = date(2026, 11, 16), date(2026, 12, 11)
prices = price_set(symbol="FICTPX", first=date(2026, 8, 3), splits=(SplitV1(SPLIT_DAY, Decimal(2), "s"),))
share = prices.shares["FICTPX", "XNAS"]
bars, before = [], Decimal(40)
for index, bar in enumerate(share.prices):
    close = before + Decimal((index * 7) % 11 - 4) / 10
    factor = 2 if bar.opened.date() < SPLIT_DAY else 1
    low, high = min(before, close) - Decimal("0.3"), max(before, close) + Decimal("0.4")
    if bar.opened.date() != GAP:
        bars.append(replace(bar, open=before * factor, high=high * factor, low=low * factor, close=close * factor, volume=Decimal(1000 + index * 13)))
    before = close
prices = replace(prices, shares={("FICTPX", "XNAS"): replace(share, prices=tuple(bars))})
view = share_price_chart_v1(prices, instrument_id="US:XNAS:FICTPX", symbol="FICTPX", venue="XNAS", as_of=FETCHED)
Path(__file__).with_name("share-price-chart.json").write_text(view.model_dump_json() + "\n", encoding="utf-8")
