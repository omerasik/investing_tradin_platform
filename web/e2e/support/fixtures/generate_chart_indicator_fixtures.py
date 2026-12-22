"""Regenerates chart-indicators.json from the real builder (fictional prices; run from the repo root).

    PYTHONPATH=src python web/e2e/support/fixtures/generate_chart_indicator_fixtures.py

The candles are synthetic. The indicators are the exact output of ``build_chart_indicators_v1`` for them, so the
browser exercises the real contract. The hourly page holds a gap of three candles and one partial candle.
"""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from trade_platform.chart_indicators_v1 import build_chart_indicators_v1
from trade_platform.instrument_chart_v1 import (
    CHART_TIMEFRAMES_V1,
    ChartCandlesView,
    ChartCandleView,
    ChartCoverageView,
    ChartGapView,
    ChartSeriesRefView,
)
from trade_platform.technical_indicators_v1 import parse_indicator_spec_v1

OUT = Path(__file__).parent / "chart-indicators.json"
START = datetime(2026, 5, 1, tzinfo=UTC)
SPECS = ("sma:20", "sma:50", "ema:20", "bollinger:20,2", "vwap", "rsi:14", "macd:12,26,9", "atr:14")
SERIES = ChartSeriesRefView(
    manifest_hash="e" * 64, frame_kind="T2_ARCHIVE_OHLCV_1M", label="Fictional indicator bars",
    dataset_version_id=UUID("e0e0e0e0-e0e0-4e0e-8e0e-e0e0e0e0e0e0"), instrument="FICTIONAL-2", row_count=0,
    tier_ceiling="T0_SYNTHETIC", timeframes=["1h", "1d"],
)


def price(index: int) -> int:
    """Cents; a slow wave, a fast wave and deterministic noise. Rounded to whole cents, never a real market."""
    return round(10_000 + 600 * math.sin(index / 17) + 180 * math.sin(index / 3.1) + (index * 37) % 71)


def page(timeframe: str, count: int, missing: range, partial: int | None) -> dict:
    seconds = CHART_TIMEFRAMES_V1[timeframe]
    expected = seconds // 60
    candles = []
    for index in range(count):
        if index in missing:
            continue
        opened, close = price(index), price(index + 1)
        high, low = max(opened, close) + 15 + index % 23, min(opened, close) - 15 - index % 19
        at = START + timedelta(seconds=seconds * index)
        bars = expected - 7 if index == partial else expected
        candles.append(ChartCandleView(
            open_at=at, close_at=at + timedelta(seconds=seconds), first_bar_at=at,
            last_bar_at=at + timedelta(minutes=bars - 1), bar_count=bars, expected_bar_count=expected,
            complete=bars == expected, volume=f"{40 + (index * 29) % 53}.250",
            **{name: f"{value / 100:.2f}" for name, value in
               (("open", opened), ("high", high), ("low", low), ("close", close))},
        ))
    gaps = [ChartGapView(after_open_at=START + timedelta(seconds=seconds * (missing.start - 1)),
                         before_open_at=START + timedelta(seconds=seconds * missing.stop),
                         missing_candles=len(missing))] if missing else []
    source = sum(candle.bar_count for candle in candles)
    view = ChartCandlesView(
        state="AVAILABLE", series=SERIES, timeframe=timeframe, candles=candles, gaps=gaps, end=None, earlier_end=None,
        partial_candles=sum(not candle.complete for candle in candles), limitations=["Fictional prices for tests."],
        coverage=ChartCoverageView(
            first_bar_at=candles[0].open_at, last_bar_close_at=candles[-1].close_at, source_bars=source,
            source_bar_seconds=60, expected_source_bars=count * expected, missing_source_bars=count * expected - source,
            holdout_boundary=None,
        ),
    )
    indicators = build_chart_indicators_v1(view, [parse_indicator_spec_v1(text) for text in SPECS], limit=len(candles))
    return {"candles": view.model_dump(mode="json"), "indicators": indicators.model_dump(mode="json")}


OUT.write_text(json.dumps({
    "1h": page("1h", 150, range(80, 83), 120), "1d": page("1d", 40, range(0), None),
}, separators=(",", ":")) + "\n", encoding="utf-8")
