"""Indicators for the Market Chart: the calculation of :mod:`technical_indicators_v1` over the chart's own candles.

``RESEARCH_ONLY``, read-only. The candles come from :func:`read_chart_candles_v1`, so the catalogue, the holdout
cut, the per-read hash checks and the tier ceiling are exactly the chart's. The response names the frame, the
SHA-256 of the candles that were used, the indicator version and every parameter.

Lead-in
-------
A page shows at most :data:`MAX_INDICATOR_CANDLES_V1` candles, but up to :data:`INDICATOR_LEAD_IN_CANDLES_V1`
earlier ones are read too, so an earlier candle that exists is used instead of reported as warm-up. The averages
that remember everything (EMA, MACD, RSI, ATR) are seeded at the first candle read. ``starts_at_series_start``
says whether that is the series' own first candle. When it is not, the seed's remaining weight after the lead-in
is at most ``(199/200)**2800``, below one part in a million at the longest period and far below the
published scale at the conventional ones.

Partial candles are used as recorded, because the chart draws them as recorded, and are counted in
``partial_candles_used``. A whole missing candle ends the run (see the calculation module).

A frame that declares no bar interval has no timeframes. Its gaps cannot be detected, so it has no indicators.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .instrument_chart_v1 import (
    CHART_TIMEFRAMES_V1,
    ChartCandlesView,
    ChartCandleView,
    ChartSeriesRefView,
    ChartTimeframeUnavailable,
    read_chart_candles_v1,
)
from .technical_indicators_v1 import (
    INDICATOR_ROUNDING_V1,
    INDICATOR_SCALE_V1,
    TECHNICAL_INDICATORS_VERSION_V1,
    IndicatorBarV1,
    IndicatorLineV1,
    IndicatorSpecV1,
    SessionDefinition,
    TechnicalIndicatorError,
    compute_indicator_v1,
    parse_indicator_spec_v1,
)

CHART_INDICATORS_VERSION_V1: Final = "chart-indicators-v1"
MAX_INDICATOR_CANDLES_V1: Final = 2_000
INDICATOR_LEAD_IN_CANDLES_V1: Final = 3_000
MAX_INDICATORS_V1: Final = 8

#: Both kinds hold Bybit crypto perpetual trades, a 24/7 market. Any other frame's session is unknown.
_SESSION_BY_FRAME_KIND: Final[dict[str, SessionDefinition]] = {
    "T2_ARCHIVE_OHLCV_1M": SessionDefinition.UTC_DAY,
    "T4_OHLCV_1M": SessionDefinition.UTC_DAY,
}


class UnavailableRangeView(BaseModel):
    first_open_at: datetime
    last_open_at: datetime
    candles: int
    reason: str


class IndicatorLineView(BaseModel):
    name: str
    #: One entry per ``open_at``: decimal text, or ``None`` inside one of the ``unavailable`` ranges.
    values: list[str | None]
    unavailable: list[UnavailableRangeView]


class IndicatorView(BaseModel):
    key: str
    kind: str
    parameters: dict[str, str]
    #: ``UNAVAILABLE`` when no candle of this page has a value on any line.
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    lines: list[IndicatorLineView]


class IndicatorCalculationView(BaseModel):
    """What the values were calculated from, lead-in included."""

    first_candle_open_at: datetime | None
    last_candle_open_at: datetime | None
    candles: int
    starts_at_series_start: bool
    gaps: int
    partial_candles_used: int
    candles_sha256: str
    session: SessionDefinition | None


class ChartIndicatorsView(BaseModel):
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    version: str = CHART_INDICATORS_VERSION_V1
    indicator_version: str = TECHNICAL_INDICATORS_VERSION_V1
    provenance: Literal["CALCULATED"] = "CALCULATED"
    series: ChartSeriesRefView
    timeframe: str
    end: datetime | None
    value_scale: int = INDICATOR_SCALE_V1
    rounding: str = INDICATOR_ROUNDING_V1
    calculation: IndicatorCalculationView
    open_at: list[datetime]
    indicators: list[IndicatorView]
    limitations: list[str]


def _candles_sha256(candles: list[ChartCandleView]) -> str:
    payload = [candle.model_dump(mode="json") for candle in candles]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _line_view(line: IndicatorLineV1, shown: list[ChartCandleView]) -> IndicatorLineView:
    offset = len(line.values) - len(shown)
    ranges: list[UnavailableRangeView] = []
    previous: str | None = None
    for candle, reason in zip(shown, line.reasons[offset:], strict=True):
        if reason is None:
            previous = None
            continue
        if previous == reason:
            ranges[-1].last_open_at = candle.open_at
            ranges[-1].candles += 1
        else:
            ranges.append(UnavailableRangeView(
                first_open_at=candle.open_at, last_open_at=candle.open_at, candles=1, reason=reason.value,
            ))
        previous = reason
    return IndicatorLineView(
        name=line.name, values=[None if value is None else format(value, "f") for value in line.values[offset:]],
        unavailable=ranges,
    )


def build_chart_indicators_v1(
    view: ChartCandlesView, specs: list[IndicatorSpecV1], *, limit: int,
) -> ChartIndicatorsView:
    """Indicators for the last ``limit`` candles of ``view``; the earlier ones are lead-in."""
    session = _SESSION_BY_FRAME_KIND.get(view.series.frame_kind)
    bars = [
        IndicatorBarV1(candle.open_at, Decimal(candle.high), Decimal(candle.low), Decimal(candle.close),
                       Decimal(candle.volume))
        for candle in view.candles
    ]
    shown = view.candles[-limit:]
    indicators = []
    for spec in specs:
        lines = [
            _line_view(line, shown)
            for line in compute_indicator_v1(
                spec, bars, step_seconds=CHART_TIMEFRAMES_V1[view.timeframe], session=session,
            )
        ]
        available = any(value is not None for line in lines for value in line.values)
        indicators.append(IndicatorView(
            key=spec.key, kind=spec.kind.value, parameters=spec.parameters,
            state="AVAILABLE" if available else "UNAVAILABLE", lines=lines,
        ))
    return ChartIndicatorsView(
        state="AVAILABLE" if shown else "UNAVAILABLE", series=view.series, timeframe=view.timeframe, end=view.end,
        calculation=IndicatorCalculationView(
            first_candle_open_at=view.candles[0].open_at if view.candles else None,
            last_candle_open_at=view.candles[-1].open_at if view.candles else None,
            candles=len(view.candles), starts_at_series_start=bool(view.candles) and view.earlier_end is None,
            gaps=len(view.gaps), partial_candles_used=view.partial_candles,
            candles_sha256=_candles_sha256(view.candles), session=session,
        ),
        open_at=[candle.open_at for candle in shown], indicators=indicators,
        limitations=[
            "Calculated by this platform from the recorded candles; not published by the data source.",
            "A description of past prices: never a buy or sell signal, a score or evidence of profitability.",
            "Warm-up candles have no value. A missing candle restarts every indicator; it is never bridged.",
            "Partial candles are used as recorded, so a value that includes one inherits its missing minutes.",
            "Session VWAP uses each candle's (high + low + close) / 3, not individual trades.",
            *view.limitations,
        ],
    )


def _parse_specs(texts: list[str]) -> list[IndicatorSpecV1]:
    try:
        specs = [parse_indicator_spec_v1(text) for text in texts]
    except TechnicalIndicatorError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if len({spec.key for spec in specs}) != len(specs):
        raise HTTPException(status_code=422, detail="indicator_requested_twice")
    return specs


def chart_indicator_router_v1(
    *,
    operator: Callable[..., Any],
    queries: Callable[..., Any],
    series_ref: Callable[[str, Any], ChartSeriesRefView],
    research_root: Callable[[], Path | None],
) -> APIRouter:
    """The protected GET route. The app's own guards and catalogue lookup are passed in, never re-implemented."""
    router = APIRouter()

    @router.get("/operator-dashboard/chart-series/{manifest_hash}/indicators", response_model=ChartIndicatorsView)
    def chart_series_indicators(
        manifest_hash: str,
        timeframe: str = Query(min_length=2, max_length=3),
        indicator: list[str] = Query(min_length=1, max_length=MAX_INDICATORS_V1),
        end: datetime | None = Query(default=None),
        limit: int = Query(default=MAX_INDICATOR_CANDLES_V1, ge=1, le=MAX_INDICATOR_CANDLES_V1),
        _: None = Depends(operator), dashboard: Any = Depends(queries),
    ) -> object:
        """Technical indicators over the candles of one catalogued 1-minute frame."""
        if timeframe not in CHART_TIMEFRAMES_V1:
            raise HTTPException(status_code=422, detail="Unsupported chart timeframe.")
        if end is not None and end.tzinfo is None:
            raise HTTPException(status_code=422, detail="Chart end must carry a UTC offset.")
        specs = _parse_specs(indicator)
        series = series_ref(manifest_hash, dashboard)
        root = research_root()
        if root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        try:
            view = read_chart_candles_v1(
                series, research_root=root, timeframe=timeframe, end=end,
                limit=limit + INDICATOR_LEAD_IN_CANDLES_V1,
            )
            return build_chart_indicators_v1(view, specs, limit=limit)
        except ChartTimeframeUnavailable as error:
            raise HTTPException(status_code=404, detail="Chart timeframe unavailable for this series.") from error
        except Exception as error:
            raise HTTPException(status_code=503, detail="Chart indicators unavailable.") from error

    return router


__all__ = [
    "CHART_INDICATORS_VERSION_V1",
    "INDICATOR_LEAD_IN_CANDLES_V1",
    "MAX_INDICATORS_V1",
    "MAX_INDICATOR_CANDLES_V1",
    "ChartIndicatorsView",
    "build_chart_indicators_v1",
    "chart_indicator_router_v1",
]
