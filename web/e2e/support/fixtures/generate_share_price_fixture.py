"""Writes ``share-price-chart.json`` and ``share-price-board.json``: real output over invented prices with one split and one missing day.

Run from the repository root: ``PYTHONPATH=src:. python web/e2e/support/fixtures/generate_share_price_fixture.py``."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from tests.test_share_price_evidence_v1 import FETCHED, price_set
from trade_platform.massive_eod_v1 import SplitV1
from trade_platform.share_price_board_v1 import share_price_board_v1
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

# Two more: one that fell on the newest day, and one whose newest close is a day older and stands alone after a missing day.
fell = tuple(replace(bar, low=bar.close * Decimal("0.9"), close=bar.close * Decimal("0.93")) if bar is bars[-1] else bar for bar in bars)
short = tuple(bar for bar in bars[-12:-1] if bar is not bars[-3])
prices = replace(prices, shares={
    ("FICTPX", "XNAS"): replace(share, prices=tuple(bars)), ("FICTGM", "XNAS"): replace(share, prices=fell), ("FICTFUND", "ARCX"): replace(share, prices=short)})
board = share_price_board_v1(prices, [("US:XNAS:FICTPX", "FICTPX", "XNAS"), ("US:XNAS:FICTGM", "FICTGM", "XNAS"), ("US:ARCX:FICTFUND", "FICTFUND", "ARCX")], as_of=FETCHED)
Path(__file__).with_name("share-price-board.json").write_text(board.model_dump_json() + "\n", encoding="utf-8")
