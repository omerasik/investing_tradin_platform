"""Technical indicators over stored bars: SMA, EMA, RSI, MACD, ATR, Bollinger bands, session VWAP.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no provider call. The values are *calculated* descriptions of
recorded bars. They are never a buy or sell signal, a score, or evidence that a strategy works.

Arithmetic
----------
Everything is ``Decimal`` at :data:`WORKING_PRECISION_V1` significant digits. Inputs are bounded so that every
window sum, and every sum of squares, is exact; only division, the square root and the recursive averages round.
A published value is rounded once, at the end, to :data:`INDICATOR_SCALE_V1` decimal places half to even.
Recursions run on unrounded state, so a rounded output never feeds back. A MACD histogram is likewise rounded
from the unrounded difference and can differ by one last-place unit from the difference of the rounded lines.

Definitions and seeding
-----------------------
* **SMA(n)**: mean of the last ``n`` closes. First value at bar ``n`` (counting from 1).
* **EMA(n)**: ``alpha = 2 / (n + 1)``. Seeded with the SMA of the first ``n`` closes, published at bar ``n``;
  then ``alpha * close + (1 - alpha) * previous``.
* **RSI(n), Wilder**: gains and losses are close-to-close changes, so the first bar has none. Both averages are
  seeded with the plain mean of the first ``n`` changes, published at bar ``n + 1``; then
  ``(previous * (n - 1) + change) / n``. ``RSI = 100 * gain / (gain + loss)``: exactly 100 with no loss and 0
  with no gain. When neither moved, the ratio is ``0 / 0`` and the value is unavailable, not 50.
* **MACD(fast, slow, signal)**: ``EMA(fast) - EMA(slow)``, each EMA with its own seed, first published at bar
  ``slow``. The signal line is an EMA of the MACD line seeded with the mean of its first ``signal`` values, first
  published at bar ``slow + signal - 1``. The histogram is MACD minus signal.
* **ATR(n), Wilder**: ``TR = max(high - low, |high - previous close|, |low - previous close|)``. A bar with no
  previous close has no true range (its high-low range is not substituted). Seeded with the mean of the first
  ``n`` true ranges, published at bar ``n + 1``; then ``(previous * (n - 1) + TR) / n``.
* **Bollinger(n, k)**: SMA(n) plus and minus ``k`` population standard deviations (divisor ``n``) of the same
  ``n`` closes.
* **Session VWAP**: running ``sum(typical * volume) / sum(volume)`` from the session's first bar, with
  ``typical = (high + low + close) / 3`` of each bar. It is a bar approximation, not a tick VWAP. The only known
  session is ``UTC_DAY`` (24/7 markets); any other market has no session here and so no VWAP. Bars of a day or
  longer cannot resolve a session.

Unavailable values
------------------
Warm-up bars carry ``None`` and a reason; nothing is back-filled or computed over a shorter window.

A missing bar *ends the run*. Carrying a window or an average across it would treat two distant closes as
neighbours, so each indicator restarts from nothing at the next bar and warms up again
(``WARM_UP_AFTER_GAP``). A VWAP whose session lacks its first bar, or any bar so far, is unavailable for the rest
of that session, because the traded volume in the hole is unknown.

No look-ahead: a value at bar ``i`` reads bars ``0..i`` only.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from enum import StrEnum
from itertools import pairwise
from typing import Final

from .research import simple_moving_average

TECHNICAL_INDICATORS_VERSION_V1: Final = "technical-indicators-v1"
INDICATOR_SCALE_V1: Final = 12
INDICATOR_ROUNDING_V1: Final = "ROUND_HALF_EVEN"
WORKING_PRECISION_V1: Final = 100

MIN_PERIOD_V1: Final = 2
MAX_PERIOD_V1: Final = 200
MAX_BAND_MULTIPLIER_V1: Final = Decimal("10")

_QUANTUM: Final = Decimal(1).scaleb(-INDICATOR_SCALE_V1)
_ZERO: Final = Decimal(0)
_DAY_SECONDS: Final = 86_400
#: Inputs stay below 10**20 with at most 18 decimals (the frames' DECIMAL(38,18)), so 200 squares sum exactly.
_MAX_INPUT_DECIMALS: Final = 18
_MAX_INPUT: Final = Decimal(10) ** 20


class TechnicalIndicatorError(ValueError):
    """Refused parameters or bars. Always fail closed."""


class IndicatorKind(StrEnum):
    SMA = "sma"
    EMA = "ema"
    RSI = "rsi"
    MACD = "macd"
    ATR = "atr"
    BOLLINGER = "bollinger"
    VWAP = "vwap"


class SessionDefinition(StrEnum):
    """When a trading session starts. A market without an entry has an unknown session."""

    UTC_DAY = "UTC_DAY"


class Unavailable(StrEnum):
    WARM_UP = "WARM_UP"
    WARM_UP_AFTER_GAP = "WARM_UP_AFTER_GAP"
    NO_PRICE_CHANGE = "NO_PRICE_CHANGE"
    SESSION_UNKNOWN = "SESSION_UNKNOWN"
    INTRADAY_BARS_REQUIRED = "INTRADAY_BARS_REQUIRED"
    SESSION_START_MISSING = "SESSION_START_MISSING"
    SESSION_HAS_GAP = "SESSION_HAS_GAP"
    NO_SESSION_VOLUME = "NO_SESSION_VOLUME"


@dataclass(frozen=True, slots=True)
class IndicatorBarV1:
    open_at: datetime
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, slots=True)
class IndicatorSpecV1:
    """One requested indicator. Parameters are display choices and have no server default."""

    kind: IndicatorKind
    periods: tuple[int, ...] = ()
    multiplier: Decimal | None = None

    @property
    def key(self) -> str:
        """Canonical text, e.g. ``macd:12,26,9``; also the accepted request form."""
        values = [str(period) for period in self.periods]
        if self.multiplier is not None:
            values.append(format(self.multiplier, "f"))
        return f"{self.kind.value}:{','.join(values)}" if values else self.kind.value

    @property
    def parameters(self) -> dict[str, str]:
        names = _PARAMETER_NAMES[self.kind]
        return dict(zip(names, self.key.partition(":")[2].split(","), strict=True)) if names else {}


@dataclass(frozen=True, slots=True)
class IndicatorLineV1:
    """One value or one reason per input bar, never both and never neither."""

    name: str
    values: tuple[Decimal | None, ...]
    reasons: tuple[Unavailable | None, ...]


_PARAMETER_NAMES: Final[dict[IndicatorKind, tuple[str, ...]]] = {
    IndicatorKind.SMA: ("period",),
    IndicatorKind.EMA: ("period",),
    IndicatorKind.RSI: ("period",),
    IndicatorKind.MACD: ("fast", "slow", "signal"),
    IndicatorKind.ATR: ("period",),
    IndicatorKind.BOLLINGER: ("period", "multiplier"),
    IndicatorKind.VWAP: (),
}
_PERIOD_TEXT: Final = re.compile(r"[1-9][0-9]{0,3}", re.ASCII)
_MULTIPLIER_TEXT: Final = re.compile(r"[0-9]{1,2}(\.[0-9]{1,2})?", re.ASCII)


def parse_indicator_spec_v1(text: str) -> IndicatorSpecV1:
    """``sma:20``, ``macd:12,26,9``, ``bollinger:20,2``, ``vwap``. Every parameter is required and bounded."""
    name, separator, rest = text.partition(":")
    try:
        kind = IndicatorKind(name)
    except ValueError as error:
        raise TechnicalIndicatorError("indicator_not_supported") from error
    parts = rest.split(",") if separator else []
    if len(parts) != len(_PARAMETER_NAMES[kind]):
        raise TechnicalIndicatorError("indicator_parameters_incomplete")
    multiplier: Decimal | None = None
    if kind is IndicatorKind.BOLLINGER:
        raw = parts.pop()
        if not _MULTIPLIER_TEXT.fullmatch(raw) or not _ZERO < Decimal(raw) <= MAX_BAND_MULTIPLIER_V1:
            raise TechnicalIndicatorError("indicator_multiplier_out_of_range")
        trimmed = raw.rstrip("0").rstrip(".") if "." in raw else raw
        multiplier = Decimal(trimmed)
    if any(not _PERIOD_TEXT.fullmatch(part) or not MIN_PERIOD_V1 <= int(part) <= MAX_PERIOD_V1 for part in parts):
        raise TechnicalIndicatorError("indicator_period_out_of_range")
    periods = tuple(int(part) for part in parts)
    if kind is IndicatorKind.MACD and periods[0] >= periods[1]:
        raise TechnicalIndicatorError("macd_fast_must_be_shorter_than_slow")
    return IndicatorSpecV1(kind, periods, multiplier)


def ema_next(previous: Decimal, value: Decimal, alpha: Decimal) -> Decimal:
    """One EMA step in the caller's decimal context; the seed is the caller's choice."""
    return alpha * value + (Decimal(1) - alpha) * previous


def _wilder_next(previous: Decimal, value: Decimal, period: int) -> Decimal:
    return (previous * (period - 1) + value) / period


def _mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, _ZERO) / len(values)


def _recursive(
    values: Sequence[Decimal], period: int, advance: Callable[[Decimal, Decimal], Decimal],
) -> list[Decimal | None]:
    """Seed with the plain mean of the first ``period`` values, then ``advance`` once per value."""
    output: list[Decimal | None] = [None] * len(values)
    if len(values) < period:
        return output
    state = _mean(values[:period])
    output[period - 1] = state
    for index in range(period, len(values)):
        state = advance(state, values[index])
        output[index] = state
    return output


def ema_line(values: Sequence[Decimal], period: int) -> list[Decimal | None]:
    alpha = Decimal(2) / (period + 1)
    return _recursive(values, period, lambda previous, value: ema_next(previous, value, alpha))


def wilder_line(values: Sequence[Decimal], period: int) -> list[Decimal | None]:
    return _recursive(values, period, lambda previous, value: _wilder_next(previous, value, period))


def _difference(a: Sequence[Decimal | None], b: Sequence[Decimal | None]) -> list[Decimal | None]:
    return [None if x is None or y is None else x - y for x, y in zip(a, b, strict=True)]


_Raw = dict[str, list[Decimal | None]]


def _run_lines(spec: IndicatorSpecV1, bars: Sequence[IndicatorBarV1]) -> _Raw:
    """Unrounded lines over one gap-free run. ``None`` is warm-up, except as noted for RSI."""
    closes = [bar.close for bar in bars]
    period = spec.periods[0]
    if spec.kind is IndicatorKind.SMA:
        return {"sma": simple_moving_average(closes, period)}
    if spec.kind is IndicatorKind.EMA:
        return {"ema": ema_line(closes, period)}
    if spec.kind is IndicatorKind.RSI:
        changes = [after - before for before, after in pairwise(closes)]
        gains = wilder_line([max(change, _ZERO) for change in changes], period)
        losses = wilder_line([max(-change, _ZERO) for change in changes], period)
        rsi: list[Decimal | None] = [None]
        for gain, loss in zip(gains, losses, strict=True):
            # Past the warm-up a ``None`` here means neither side moved (see ``compute_indicator_v1``).
            rsi.append(None if gain is None or loss is None or gain + loss == 0 else 100 * gain / (gain + loss))
        return {"rsi": rsi}
    if spec.kind is IndicatorKind.MACD:
        fast, slow, signal_period = spec.periods
        macd = _difference(ema_line(closes, fast), ema_line(closes, slow))
        signal: list[Decimal | None] = [None] * min(slow - 1, len(bars))
        signal += ema_line([value for value in macd if value is not None], signal_period)
        return {"macd": macd, "signal": signal, "histogram": _difference(macd, signal)}
    if spec.kind is IndicatorKind.ATR:
        ranges = [
            max(bar.high - bar.low, abs(bar.high - before.close), abs(bar.low - before.close))
            for before, bar in pairwise(bars)
        ]
        return {"atr": [None, *wilder_line(ranges, period)]}
    if spec.kind is IndicatorKind.BOLLINGER and spec.multiplier is not None:
        middle = simple_moving_average(closes, period)
        upper: list[Decimal | None] = []
        lower: list[Decimal | None] = []
        for index, average in enumerate(middle):
            if average is None:
                upper.append(None)
                lower.append(None)
                continue
            window = closes[index + 1 - period:index + 1]
            # n * sum(x^2) - (sum x)^2 is exact and never negative, unlike a sum of rounded deviations.
            spread = period * sum((x * x for x in window), _ZERO) - sum(window, _ZERO) ** 2
            width = spec.multiplier * spread.sqrt() / period
            upper.append(average + width)
            lower.append(average - width)
        return {"middle": middle, "upper": upper, "lower": lower}
    raise TechnicalIndicatorError("indicator_not_supported")


_LINE_NAMES: Final[dict[IndicatorKind, tuple[str, ...]]] = {
    IndicatorKind.SMA: ("sma",),
    IndicatorKind.EMA: ("ema",),
    IndicatorKind.RSI: ("rsi",),
    IndicatorKind.MACD: ("macd", "signal", "histogram"),
    IndicatorKind.ATR: ("atr",),
    IndicatorKind.BOLLINGER: ("middle", "upper", "lower"),
    IndicatorKind.VWAP: ("vwap",),
}


def _vwap(
    bars: Sequence[IndicatorBarV1], step_seconds: int, session: SessionDefinition | None,
) -> IndicatorLineV1:
    if session is None or step_seconds >= _DAY_SECONDS:
        never = Unavailable.SESSION_UNKNOWN if session is None else Unavailable.INTRADAY_BARS_REQUIRED
        return IndicatorLineV1("vwap", (None,) * len(bars), (never,) * len(bars))
    step = timedelta(seconds=step_seconds)
    values: list[Decimal | None] = []
    reasons: list[Unavailable | None] = []
    day: datetime | None = None
    expected: datetime | None = None
    broken: Unavailable | None = None
    turnover_x3 = volume = _ZERO
    for bar in bars:
        opened = bar.open_at.astimezone(UTC)
        start = opened.replace(hour=0, minute=0, second=0, microsecond=0)
        if start != day:
            day, turnover_x3, volume = start, _ZERO, _ZERO
            broken = None if opened == start else Unavailable.SESSION_START_MISSING
        elif opened != expected and broken is None:
            broken = Unavailable.SESSION_HAS_GAP
        expected = opened + step
        turnover_x3 += (bar.high + bar.low + bar.close) * bar.volume
        volume += bar.volume
        reason: Unavailable | None = broken or (Unavailable.NO_SESSION_VOLUME if volume == 0 else None)
        reasons.append(reason)
        values.append(None if reason else turnover_x3 / (3 * volume))
    return IndicatorLineV1("vwap", tuple(values), tuple(reasons))


def _check_number(value: Decimal) -> None:
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -_MAX_INPUT_DECIMALS or not _ZERO <= value < _MAX_INPUT:
        raise TechnicalIndicatorError("indicator_bar_value_out_of_range")


def _runs(bars: Sequence[IndicatorBarV1], step_seconds: int) -> list[tuple[int, int]]:
    """Half-open index ranges of consecutive bars; validates the bars on the way."""
    step = timedelta(seconds=step_seconds)
    starts: list[int] = []
    for index, bar in enumerate(bars):
        if bar.open_at.tzinfo is None:
            raise TechnicalIndicatorError("indicator_bar_time_must_be_timezone_aware")
        for value in (bar.high, bar.low, bar.close, bar.volume):
            _check_number(value)
        if not _ZERO < bar.low <= bar.close <= bar.high:
            raise TechnicalIndicatorError("indicator_bar_prices_inconsistent")
        delta = bar.open_at - bars[index - 1].open_at if index else None
        if delta is not None and (delta <= timedelta(0) or delta % step):
            raise TechnicalIndicatorError("indicator_bars_not_ordered_on_the_interval_grid")
        if delta != step:
            starts.append(index)
    return list(pairwise([*starts, len(bars)]))


def compute_indicator_v1(
    spec: IndicatorSpecV1,
    bars: Sequence[IndicatorBarV1],
    *,
    step_seconds: int,
    session: SessionDefinition | None,
) -> tuple[IndicatorLineV1, ...]:
    """The indicator's lines, one entry per bar. ``step_seconds`` is the bars' declared interval."""
    if step_seconds <= 0:
        raise TechnicalIndicatorError("indicator_step_must_be_positive")
    with localcontext(Context(prec=WORKING_PRECISION_V1, rounding=ROUND_HALF_EVEN)):
        runs = _runs(bars, step_seconds)
        if spec.kind is IndicatorKind.VWAP:
            line = _vwap(bars, step_seconds, session)
            return (IndicatorLineV1(line.name, tuple(_quantized(v) for v in line.values), line.reasons),)
        values: dict[str, list[Decimal | None]] = {name: [] for name in _LINE_NAMES[spec.kind]}
        reasons: dict[str, list[Unavailable | None]] = {name: [] for name in values}
        for number, (first, last) in enumerate(runs):
            warm_up = Unavailable.WARM_UP_AFTER_GAP if number else Unavailable.WARM_UP
            for name, line_values in _run_lines(spec, bars[first:last]).items():
                values[name].extend(_quantized(value) for value in line_values)
                reasons[name].extend(
                    None if value is not None
                    else Unavailable.NO_PRICE_CHANGE if name == "rsi" and position >= spec.periods[0]
                    else warm_up
                    for position, value in enumerate(line_values)
                )
        return tuple(IndicatorLineV1(name, tuple(values[name]), tuple(reasons[name])) for name in values)


def _quantized(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    rounded = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    return abs(rounded) if rounded == 0 else rounded  # never "-0.000000000000"


__all__ = [
    "INDICATOR_ROUNDING_V1",
    "INDICATOR_SCALE_V1",
    "MAX_PERIOD_V1",
    "MIN_PERIOD_V1",
    "TECHNICAL_INDICATORS_VERSION_V1",
    "IndicatorBarV1",
    "IndicatorKind",
    "IndicatorLineV1",
    "IndicatorSpecV1",
    "SessionDefinition",
    "TechnicalIndicatorError",
    "Unavailable",
    "compute_indicator_v1",
    "ema_line",
    "ema_next",
    "parse_indicator_spec_v1",
    "wilder_line",
]
