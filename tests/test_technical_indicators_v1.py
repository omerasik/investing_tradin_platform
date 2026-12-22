"""P1-7: indicators against an independent exact-fraction reference, hand vectors and edge cases."""

from __future__ import annotations

import random
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal, getcontext
from fractions import Fraction
from math import isqrt

from trade_platform.technical_indicators_v1 import (
    INDICATOR_SCALE_V1,
    IndicatorBarV1,
    IndicatorLineV1,
    SessionDefinition,
    TechnicalIndicatorError,
    Unavailable,
    compute_indicator_v1,
    parse_indicator_spec_v1,
)

START = datetime(2026, 5, 1, tzinfo=UTC)
HOUR = 3_600
UNIT = 10**INDICATOR_SCALE_V1
ALL = ("sma:5", "ema:5", "rsi:5", "macd:3,6,4", "atr:5", "bollinger:5,2.5", "vwap")


def _bar(hour: int, close: object, high: object = None, low: object = None, volume: object = "1") -> IndicatorBarV1:
    price = Decimal(str(close))
    return IndicatorBarV1(
        START + timedelta(hours=hour), price if high is None else Decimal(str(high)),
        price if low is None else Decimal(str(low)), price, Decimal(str(volume)),
    )


def _random_bars(count: int, seed: int = 7) -> list[IndicatorBarV1]:
    rng = random.Random(seed)
    bars, price = [], 6_000_000
    for hour in range(count):
        price += rng.randint(-40_000, 40_000)
        high, low = price + rng.randint(0, 20_000), price - rng.randint(0, 20_000)
        bars.append(_bar(hour, Decimal(price) / 100, Decimal(high) / 100, Decimal(low) / 100,
                         Decimal(rng.randint(0, 10**9)) / 10**6))
    return bars


def _lines(text: str, bars: list[IndicatorBarV1], **overrides: object) -> dict[str, IndicatorLineV1]:
    options: dict = {"step_seconds": HOUR, "session": SessionDefinition.UTC_DAY, **overrides}
    lines = compute_indicator_v1(parse_indicator_spec_v1(text), bars, **options)
    for line in lines:
        assert len(line.values) == len(line.reasons) == len(bars)
        assert all((value is None) != (reason is None) for value, reason in zip(line.values, line.reasons, strict=True))
    return {line.name: line for line in lines}


# ---- the reference: exact fractions, closed forms instead of the module's recursions ----


def _round(value: Fraction) -> Decimal:
    return Decimal(round(value * UNIT)) / UNIT  # Fraction rounds half to even


def _weighted(values: list[Fraction], period: int, alpha: Fraction) -> list[Fraction | None]:
    """Seed mean times its remaining weight plus every later value times its own weight."""
    result: list[Fraction | None] = []
    for index in range(len(values)):
        if index < period - 1:
            result.append(None)
            continue
        later = values[period:index + 1]
        total = Fraction(sum(values[:period]), period) * (1 - alpha) ** len(later)
        result.append(total + sum(alpha * (1 - alpha) ** (len(later) - 1 - k) * x for k, x in enumerate(later)))
    return result


def _reference(text: str, bars: list[IndicatorBarV1]) -> dict[str, list[Decimal | None]]:
    name, _, rest = text.partition(":")
    parameters = rest.split(",") if rest else []
    close = [Fraction(bar.close) for bar in bars]
    high, low = [Fraction(bar.high) for bar in bars], [Fraction(bar.low) for bar in bars]
    count = len(bars)

    def rounded(values: list[Fraction | None]) -> list[Decimal | None]:
        return [None if value is None else _round(value) for value in values]

    if name == "vwap":
        output: list[Fraction | None] = []
        for i in range(count):
            day = [j for j in range(i + 1) if bars[j].open_at.date() == bars[i].open_at.date()]
            volume = sum(Fraction(bars[j].volume) for j in day)
            output.append(
                sum((high[j] + low[j] + close[j]) / 3 * Fraction(bars[j].volume) for j in day) / volume if volume else None
            )
        return {"vwap": rounded(output)}
    n = int(parameters[0])
    if name == "sma":
        return {"sma": rounded([None if i < n - 1 else sum(close[i - n + 1:i + 1]) / n for i in range(count)])}
    if name == "ema":
        return {"ema": rounded(_weighted(close, n, Fraction(2, n + 1)))}
    if name == "rsi":
        ups = _weighted([max(close[i] - close[i - 1], Fraction(0)) for i in range(1, count)], n, Fraction(1, n))
        downs = _weighted([max(close[i - 1] - close[i], Fraction(0)) for i in range(1, count)], n, Fraction(1, n))
        return {"rsi": rounded([None, *(
            None if up is None or down is None else 100 - 100 / (1 + up / down) if down else Fraction(100)
            for up, down in zip(ups, downs, strict=True))])}
    if name == "macd":
        slow, signal = int(parameters[1]), int(parameters[2])
        fast_line, slow_line = _weighted(close, n, Fraction(2, n + 1)), _weighted(close, slow, Fraction(2, slow + 1))
        macd = [None if a is None or b is None else a - b for a, b in zip(fast_line, slow_line, strict=True)]
        signals = [None] * (slow - 1) + _weighted([m for m in macd if m is not None], signal, Fraction(2, signal + 1))
        return {"macd": rounded(macd), "signal": rounded(signals), "histogram": rounded(
            [None if a is None or b is None else a - b for a, b in zip(macd, signals, strict=True)])}
    if name == "atr":
        ranges = [max(high[i], close[i - 1]) - min(low[i], close[i - 1]) for i in range(1, count)]
        return {"atr": rounded([None, *_weighted(ranges, n, Fraction(1, n))])}
    k = Fraction(parameters[1])
    middle: list[Decimal | None] = []
    upper: list[Decimal | None] = []
    lower: list[Decimal | None] = []
    for i in range(count):
        if i < n - 1:
            for line in (middle, upper, lower):
                line.append(None)
            continue
        window = close[i - n + 1:i + 1]
        mean = sum(window) / n
        variance = sum((x - mean) ** 2 for x in window) / n
        fine = 10**40  # integer square root to 40 decimals, far below the published scale
        width = k * Fraction(isqrt(variance.numerator * fine**2 // variance.denominator), fine)
        middle.append(_round(mean))
        upper.append(_round(mean + width))
        lower.append(_round(mean - width))
    return {"middle": middle, "upper": upper, "lower": lower}


class ReferenceParityTests(unittest.TestCase):
    def test_every_line_equals_the_exact_fraction_reference(self) -> None:
        bars = _random_bars(90)
        for text in (*ALL, "sma:20", "ema:20", "rsi:14", "macd:12,26,9", "atr:14", "bollinger:20,2"):
            with self.subTest(text):
                lines = _lines(text, bars)
                expected = _reference(text, bars)
                self.assertEqual(set(expected), set(lines))
                for name, line in lines.items():
                    self.assertEqual(expected[name], list(line.values), name)
                    self.assertTrue(any(value is not None for value in line.values))

    def test_hand_computed_vectors(self) -> None:
        bars = [_bar(i, c, c + 1, c - 1, v) for i, (c, v) in enumerate([(10, 1), (12, 3), (11, 0), (15, 4)])]
        d = Decimal
        self.assertEqual([None, d(11), d("11.5"), d(13)], list(_lines("sma:2", bars)["sma"].values))
        # alpha 2/3: 11 -> 11*2/3 + 11/3 = 11 -> 15*2/3 + 11/3 = 41/3
        self.assertEqual([None, d(11), d(11), d("13.666666666667")], list(_lines("ema:2", bars)["ema"].values))
        # changes +2 -1 +4: gain 1 then (1+4)/2, loss 0.5 then 0.25 -> 100*1/1.5 and 100*2.5/2.75
        self.assertEqual([None, None, d("66.666666666667"), d("90.909090909091")], list(_lines("rsi:2", bars)["rsi"].values))
        # TR 3, 2, 5 (13-10, 12-10, 16-11) -> 2.5 then (2.5+5)/2
        self.assertEqual([None, None, d("2.5"), d("3.75")], list(_lines("atr:2", bars)["atr"].values))
        bands = _lines("bollinger:2,2", bars)
        self.assertEqual([None, d(13), d("12.5"), d(17)], list(bands["upper"].values))
        self.assertEqual([None, d(9), d("10.5"), d(9)], list(bands["lower"].values))
        # typical price equals close here: 10, 46/4, 46/4, 106/8
        self.assertEqual([d(10), d("11.5"), d("11.5"), d("13.25")], list(_lines("vwap", bars)["vwap"].values))

    def test_result_does_not_depend_on_the_callers_decimal_context(self) -> None:
        bars = _random_bars(40)
        before = [_lines(text, bars) for text in ALL]
        context = getcontext()
        precision = context.prec
        try:
            context.prec = 6
            self.assertEqual(before, [_lines(text, bars) for text in ALL])
        finally:
            context.prec = precision


class EdgeCaseTests(unittest.TestCase):
    def test_no_look_ahead_appending_bars_never_changes_earlier_values(self) -> None:
        bars = _random_bars(60)
        del bars[33]  # with a gap in the way too
        for text in ALL:
            full = _lines(text, bars)
            for length in range(len(bars)):
                for name, line in _lines(text, bars[:length]).items():
                    self.assertEqual(full[name].values[:length], line.values, (text, length))
                    self.assertEqual(full[name].reasons[:length], line.reasons, (text, length))

    def test_warm_up_lengths_are_exact_and_reasoned(self) -> None:
        bars = _random_bars(30)
        first = {"sma:5": {"sma": 4}, "ema:5": {"ema": 4}, "rsi:5": {"rsi": 5}, "atr:5": {"atr": 5},
                 "macd:3,6,4": {"macd": 5, "signal": 8, "histogram": 8},
                 "bollinger:5,2": {"middle": 4, "upper": 4, "lower": 4}}
        for text, expected in first.items():
            for name, line in _lines(text, bars).items():
                self.assertEqual([Unavailable.WARM_UP] * expected[name] + [None] * (30 - expected[name]), list(line.reasons))

    def test_empty_and_single_bar(self) -> None:
        for text in ALL:
            for line in _lines(text, []).values():
                self.assertEqual((), line.values)
            for line in _lines(text, [_bar(0, 10)]).values():
                self.assertEqual((Decimal(10) if text == "vwap" else None,), line.values)

    def test_constant_prices(self) -> None:
        bars = [_bar(i, "0.00001234") for i in range(20)]
        price = Decimal("0.00001234")
        for text, name, value in (("sma:5", "sma", price), ("ema:5", "ema", price), ("atr:5", "atr", 0),
                                  ("macd:3,6,4", "histogram", 0), ("bollinger:5,2", "upper", price), ("vwap", "vwap", price)):
            self.assertEqual(value, _lines(text, bars)[name].values[-1], text)
        rsi = _lines("rsi:5", bars)["rsi"]
        self.assertEqual({None}, set(rsi.values))  # 0/0 is not 50
        self.assertEqual([Unavailable.WARM_UP] * 5 + [Unavailable.NO_PRICE_CHANGE] * 15, list(rsi.reasons))

    def test_rsi_without_losses_or_gains(self) -> None:
        self.assertEqual(Decimal(100), _lines("rsi:5", [_bar(i, 10 + i) for i in range(9)])["rsi"].values[-1])
        self.assertEqual(Decimal(0), _lines("rsi:5", [_bar(i, 30 - i) for i in range(9)])["rsi"].values[-1])

    def test_a_gap_restarts_every_indicator_and_equals_a_fresh_series(self) -> None:
        bars = _random_bars(60)
        before, after = bars[:25], bars[26:]
        for text in ALL[:-1]:
            whole, fresh, first = _lines(text, before + after), _lines(text, after), _lines(text, before)
            for name, line in whole.items():
                self.assertEqual(first[name].values + fresh[name].values, line.values)
                self.assertIs(Unavailable.WARM_UP_AFTER_GAP, line.reasons[25])
                self.assertNotIn(Unavailable.WARM_UP, line.reasons[25:])

    def test_vwap_session_rules(self) -> None:
        bars = [_bar(i, 10 + i) for i in range(72)]
        vwap = _lines("vwap", bars[:30] + bars[31:])["vwap"]  # 06:00 of day two is missing
        self.assertEqual(Decimal(34), vwap.values[24])  # a new UTC day starts from its own first bar
        self.assertEqual([None] * 6, list(vwap.reasons[24:30]))
        self.assertEqual([Unavailable.SESSION_HAS_GAP] * 17, list(vwap.reasons[30:47]))
        self.assertIsNone(vwap.reasons[47])  # day three is whole again
        late = _lines("vwap", bars[3:26])["vwap"]
        self.assertEqual([Unavailable.SESSION_START_MISSING] * 21 + [None] * 2, list(late.reasons))
        unknown = _lines("vwap", bars, session=None)["vwap"]
        self.assertEqual({Unavailable.SESSION_UNKNOWN}, set(unknown.reasons))
        daily = [_bar(24 * i, 10) for i in range(3)]
        self.assertEqual({Unavailable.INTRADAY_BARS_REQUIRED}, set(_lines("vwap", daily, step_seconds=86_400)["vwap"].reasons))

    def test_zero_volume_never_divides_or_fills(self) -> None:
        bars = [_bar(0, 10, volume=0), _bar(1, 11, volume=0), _bar(2, 12, volume=5), _bar(3, 50, volume=0)]
        vwap = _lines("vwap", bars)["vwap"]
        self.assertEqual((None, None, Decimal(12), Decimal(12)), vwap.values)
        self.assertEqual((Unavailable.NO_SESSION_VOLUME,) * 2 + (None,) * 2, vwap.reasons)

    def test_bad_bars_are_refused(self) -> None:
        good = [_bar(0, 10), _bar(1, 11)]
        broken = {
            "order": [good[1], good[0]], "duplicate": [good[0], good[0]],
            "off grid": [good[0], IndicatorBarV1(START + timedelta(minutes=90), *[Decimal(1)] * 4)],
            "naive": [IndicatorBarV1(datetime(2026, 5, 1), *[Decimal(1)] * 4)],
            "close above high": [_bar(0, 10, high=9, low=8)], "zero price": [_bar(0, 0)],
            "negative volume": [_bar(0, 10, volume=-1)], "nan": [_bar(0, 10, volume="NaN")],
            "infinite": [_bar(0, 10, volume="Infinity")], "too fine": [_bar(0, 10, volume="1E-19")],
            "too large": [_bar(0, 10, volume="1E+20")],
        }
        for label, bars in broken.items():
            with self.subTest(label), self.assertRaises(TechnicalIndicatorError):
                _lines("sma:2", bars)


class SpecTests(unittest.TestCase):
    def test_canonical_keys_and_parameters(self) -> None:
        self.assertEqual("bollinger:20,2", parse_indicator_spec_v1("bollinger:20,2.00").key)
        self.assertEqual("bollinger:20,10", parse_indicator_spec_v1("bollinger:20,10").key)
        self.assertEqual({"fast": "12", "slow": "26", "signal": "9"}, parse_indicator_spec_v1("macd:12,26,9").parameters)
        self.assertEqual(({}, "vwap"), (parse_indicator_spec_v1("vwap").parameters, parse_indicator_spec_v1("vwap").key))

    def test_missing_malformed_or_out_of_range_parameters_are_refused(self) -> None:
        for text in ("", "sma", "sma:", "sma:1", "sma:201", "sma:014", "sma:+5", "sma: 5", "sma:5,6", "sma:٥", "sma:2.5",
                     "SMA:5", "vwap:1", "vwap:", "macd:12,26", "macd:26,12,9", "macd:12,12,9", "bollinger:20",
                     "bollinger:20,0", "bollinger:20,10.01", "bollinger:20,1.234", "bollinger:20,-2", "bollinger:20,1e1",
                     "score:5"):
            with self.subTest(text), self.assertRaises(TechnicalIndicatorError):
                parse_indicator_spec_v1(text)


if __name__ == "__main__":
    unittest.main()
