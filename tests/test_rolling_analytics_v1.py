from __future__ import annotations

import decimal
import random
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from trade_platform.benchmark_analytics_v1 import compute_benchmark_analytics_v1
from trade_platform.rolling_analytics_v1 import (
    RollingAnalyticsError,
    ValuationFrequencyV1,
    compute_rolling_analytics_v1,
)
from trade_platform.strategy_scorecard_v2 import performance_metrics

D = Decimal
M = ValuationFrequencyV1.MONTHLY


def months(*returns: str | None, start: tuple[int, int] = (2024, 1)) -> list[tuple[date, Decimal | None]]:
    out: list[tuple[date, Decimal | None]] = []
    y, m = start
    for r in returns:
        out.append((date(y, m, 28), None if r is None else D(r)))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def run(rows, window=3, rf="0", ppy=12, freq=M, benchmark=None):  # type: ignore[no-untyped-def]
    return compute_rolling_analytics_v1(
        rows, window_length=window, valuation_frequency=freq, periods_per_year=ppy,
        risk_free_per_period=D(rf), benchmark=benchmark)


def oracle(returns: list[Decimal], ppy: int, rf: Decimal) -> dict[str, Decimal]:
    """Independent re-derivation at 80 digits (does not call the scorecard)."""
    with decimal.localcontext() as ctx:
        ctx.prec = 80
        n = D(len(returns))
        equity = D(1)
        for r in returns:
            equity *= 1 + r
        x = [r - rf for r in returns]
        mean_r = sum(returns) / n
        mean_x = sum(x) / n
        std = (sum((r - mean_r) ** 2 for r in returns) / n).sqrt()
        down = (sum(min(v, D(0)) ** 2 for v in x) / n).sqrt()
        return {
            "total_return": equity - 1,
            "annualized_volatility": std * D(ppy).sqrt(),
            "sharpe": mean_x / std * D(ppy).sqrt(),
            "sortino": mean_x / down * D(ppy).sqrt(),
            "annualized_return": equity ** (D(ppy) / n) - 1,
        }


class RollingTests(unittest.TestCase):
    def test_hand_computed_windows_and_dates(self) -> None:
        r = run(months("0.02", "-0.01", "0.03", "0.01"))
        self.assertEqual((len(r.windows), r.complete_windows, r.observations), (2, 2, 4))
        w = r.windows[0]
        self.assertEqual((w.end_index, w.start_date, w.end_date), (2, date(2024, 1, 28), date(2024, 3, 28)))
        self.assertEqual(w.get("total_return").value, D("0.040094"))  # 1.02 x 0.99 x 1.03 - 1
        self.assertEqual(w.get("max_drawdown").value, D("-0.01"))
        second = r.windows[1]
        self.assertEqual(second.get("total_return").value, D("0.029897"))  # 0.99 x 1.03 x 1.01 - 1
        annual = w.get("annualized_return")
        self.assertEqual((annual.value, annual.reason), (None, "WINDOW_BELOW_ONE_YEAR"))

    def test_metrics_match_an_independent_oracle(self) -> None:
        rng = random.Random(11)
        for rf in ("0", "0.002"):
            rets = [D(f"{rng.uniform(-0.05, 0.06):.6f}") for _ in range(30)]
            r = run(months(*[str(x) for x in rets], start=(2020, 1)), window=12, rf=rf)
            for w in r.windows:
                lo = w.end_index - 11
                ref = oracle(rets[lo:w.end_index + 1], 12, D(rf))
                for name, value in ref.items():
                    got = w.get(name).value
                    assert got is not None
                    self.assertAlmostEqual(float(got), float(value), places=7, msg=f"{name} rf={rf}")

    def test_zero_risk_free_equals_scorecard_and_rf_changes_only_excess_metrics(self) -> None:
        rets = [D(x) for x in ("0.02", "-0.01", "0.03", "0.015", "-0.02", "0.01")]
        rows = months(*[str(x) for x in rets])
        base = run(rows, window=6, rf="0").windows[0]
        ref = {m.name: m.value for m in performance_metrics(tuple(rets), periods_per_year=12)}
        for name in ("total_return", "annualized_volatility", "sharpe", "sortino", "max_drawdown"):
            assert ref[name] is not None
            self.assertAlmostEqual(float(base.get(name).value or 0), float(ref[name]), places=7)
        shifted = run(rows, window=6, rf="0.003").windows[0]
        for name in ("total_return", "annualized_volatility", "max_drawdown"):
            self.assertEqual(shifted.get(name).value, base.get(name).value)
        self.assertNotEqual(shifted.get("sharpe").value, base.get("sharpe").value)
        self.assertLess(shifted.get("sharpe").value, base.get("sharpe").value)  # type: ignore[operator]

    def test_missing_periods_are_never_filled(self) -> None:
        gap = run(months("0.01", "0.02", None, "0.03", "0.01", "0.02"), window=3)
        flags = [w.complete for w in gap.windows]
        self.assertEqual(flags, [False, False, False, True])
        self.assertEqual(gap.complete_windows, 1)
        for w in gap.windows[:3]:
            self.assertTrue(all(m.value is None and m.reason == "MISSING_PORTFOLIO_PERIOD_IN_WINDOW" for m in w.metrics))
        zero = run(months("0.01", "0.02", "0", "0.03", "0.01", "0.02"), window=3)
        self.assertEqual(zero.complete_windows, 4)
        self.assertNotEqual(gap.result_hash, zero.result_hash)

    def test_unmarked_gap_and_grid_rules(self) -> None:
        rows = months("0.01", "0.02", "0.03")
        del rows[1]
        with self.assertRaises(RollingAnalyticsError) as ctx:
            run(rows, window=2)
        self.assertEqual(str(ctx.exception), "portfolio_period_gap_unmarked")
        daily = [(date(2024, 1, 2), D("0.01")), (date(2024, 1, 5), D("0.02")), (date(2024, 1, 8), D("0.01"))]
        self.assertEqual(run(daily, window=2, ppy=252, freq=ValuationFrequencyV1.DAILY).complete_windows, 2)
        weekly = [(date(2024, 1, 5) + timedelta(days=7 * i), D("0.01")) for i in range(3)]
        self.assertEqual(run(weekly, window=2, ppy=52, freq=ValuationFrequencyV1.WEEKLY).complete_windows, 2)
        with self.assertRaises(RollingAnalyticsError):
            run([weekly[0], weekly[2]], window=2, ppy=52, freq=ValuationFrequencyV1.WEEKLY)
        quarterly = [(date(2024, 3, 31), D("0.01")), (date(2024, 6, 30), D("0.01")), (date(2024, 9, 30), D("0.01"))]
        self.assertEqual(run(quarterly, window=2, ppy=4, freq=ValuationFrequencyV1.QUARTERLY).complete_windows, 2)
        annual = [(date(2022 + i, 12, 31), D("0.01")) for i in range(3)]
        self.assertEqual(run(annual, window=2, ppy=1, freq=ValuationFrequencyV1.ANNUAL).complete_windows, 2)

    def test_grid_rules_at_calendar_edges(self) -> None:
        wk = ValuationFrequencyV1.WEEKLY
        ok = [(date(2020, 12, 31), D("0.01")), (date(2021, 1, 4), D("0.01"))]  # ISO 2020-W53 -> 2021-W01
        self.assertEqual(run(ok, window=2, ppy=52, freq=wk).complete_windows, 1)
        ok2 = [(date(2019, 12, 27), D("0.01")), (date(2019, 12, 30), D("0.01"))]  # 2019-W52 -> 2020-W01
        self.assertEqual(run(ok2, window=2, ppy=52, freq=wk).complete_windows, 1)
        bad_cases = [
            ("weekly same week", [(date(2024, 1, 1), D("0.01")), (date(2024, 1, 5), D("0.01"))], 52, wk),
            ("weekly skipped week 53", [(date(2020, 12, 21), D("0.01")), (date(2021, 1, 4), D("0.01"))], 52, wk),
            ("monthly same month", [(date(2024, 1, 5), D("0.01")), (date(2024, 1, 28), D("0.01"))], 12, M),
            ("quarterly same quarter", [(date(2024, 1, 15), D("0.01")), (date(2024, 3, 15), D("0.01"))], 4,
             ValuationFrequencyV1.QUARTERLY),
            ("annual same year", [(date(2023, 1, 1), D("0.01")), (date(2023, 12, 31), D("0.01"))], 1,
             ValuationFrequencyV1.ANNUAL),
            ("daily duplicate", [(date(2024, 1, 2), D("0.01")), (date(2024, 1, 2), D("0.01"))], 252,
             ValuationFrequencyV1.DAILY),
        ]
        for label, rows, ppy, freq in bad_cases:
            with self.assertRaises(RollingAnalyticsError, msg=label):
                run(rows, window=2, ppy=ppy, freq=freq)
        q_ok = [(date(2024, 2, 15), D("0.01")), (date(2024, 5, 15), D("0.01")), (date(2024, 8, 15), D("0.01"))]
        self.assertEqual(run(q_ok, window=2, ppy=4, freq=ValuationFrequencyV1.QUARTERLY).complete_windows, 2)

    def test_domain_edges_and_strict_types(self) -> None:
        edge = run(months("-0.4", "0.1", "0.1"), window=3, rf="0.6").windows[0]  # excess exactly -1
        self.assertEqual(edge.get("sharpe").reason, "EXCESS_RETURN_OUT_OF_DOMAIN")
        run([(date(2024, 1, 31), D("1000")), (date(2024, 2, 29), D("0.1"))], window=2)
        with self.assertRaises(RollingAnalyticsError):
            run([(date(2024, 1, 31), D("1000.00000001")), (date(2024, 2, 29), D("0.1"))], window=2)
        for kw in ({"ppy": True}, {"rf": "NaN"}, {"rf": "0.0000000000000000001"}):
            with self.assertRaises(RollingAnalyticsError):
                run(months("0.01", "0.02"), window=2, **kw)  # type: ignore[arg-type]

        class Sub(Decimal):
            pass

        for bad in (Sub("0.1"),):
            with self.assertRaises(RollingAnalyticsError):
                run([(date(2024, 1, 31), bad), (date(2024, 2, 29), D("0.1"))], window=2)
        with self.assertRaises(RollingAnalyticsError):
            compute_rolling_analytics_v1(
                months("0.01", "0.02"), window_length=2, valuation_frequency=M, periods_per_year=12,
                risk_free_per_period=Sub("0"))
        self.assertEqual(run([(date(2024, 1, 2), D("0.01")), (date(2024, 1, 3), D("0.02"))], window=2, ppy=260,
                             freq=ValuationFrequencyV1.DAILY).complete_windows, 1)

    def test_arithmetic_failure_is_per_window_not_fatal(self) -> None:
        rows = [(date(2020, 1, 1) + timedelta(days=i), D("1000")) for i in range(80)]
        r = run(rows, window=80, ppy=252, freq=ValuationFrequencyV1.DAILY)
        self.assertEqual((len(r.windows), r.complete_windows), (1, 0))
        self.assertTrue(all(m.value is None and m.reason == "ARITHMETIC_INVALID" for m in r.windows[0].metrics))
        mixed = [(date(2020, 1, 1) + timedelta(days=i), D("1000") if i < 80 else D("0.01")) for i in range(100)]
        m = run(mixed, window=20, ppy=252, freq=ValuationFrequencyV1.DAILY)
        self.assertGreater(m.complete_windows, 0)

    def test_benchmark_reasons_pass_through_on_complete_windows(self) -> None:
        r = run(months("0.02", "-0.01", "0.03"), window=3, benchmark=months("0.01", "0.01", "0.01"))
        w = r.windows[0]
        self.assertTrue(w.complete)
        self.assertEqual((w.get("beta").value, w.get("beta").reason), (None, "ZERO_VARIANCE_BENCHMARK"))
        self.assertEqual(w.get("down_capture").reason, "NO_DOWN_PERIODS")

    def test_point_in_time_prefix_invariance(self) -> None:
        rng = random.Random(5)
        rets = [f"{rng.uniform(-0.04, 0.05):.5f}" for _ in range(20)]
        full = run(months(*rets), window=4, rf="0.001")
        for k in (4, 9, 15):
            part = run(months(*rets[:k]), window=4, rf="0.001")
            self.assertEqual(part.windows, full.windows[:len(part.windows)])

    def test_zero_denominators_and_domain_are_explicit(self) -> None:
        const = run(months("0.01", "0.01", "0.01"), window=3).windows[0]
        self.assertEqual((const.get("sharpe").value, const.get("sharpe").reason), (None, "ZERO_VOLATILITY"))
        up = run(months("0.01", "0.02", "0.03"), window=3).windows[0]
        self.assertEqual((up.get("sortino").value, up.get("sortino").reason), (None, "ZERO_DOWNSIDE_DEVIATION"))
        self.assertIsNotNone(up.get("sharpe").value)
        out = run(months("-0.5", "0.1", "0.1"), window=3, rf="0.6").windows[0]
        self.assertEqual((out.get("sharpe").reason, out.get("sortino").reason), ("EXCESS_RETURN_OUT_OF_DOMAIN",) * 2)
        self.assertIsNotNone(out.get("total_return").value)

    def test_benchmark_relative_reuses_the_benchmark_module(self) -> None:
        p = ["0.02", "-0.01", "0.03", "0.01", "-0.02"]
        b = ["0.01", "-0.02", "0.02", "0.015", "-0.01"]
        r = run(months(*p), window=4, benchmark=months(*b))
        w = r.windows[1]
        ref = compute_benchmark_analytics_v1(
            [(d, v) for d, v in months(*p)[1:5] if v is not None],  # type: ignore[misc]
            [(d, v) for d, v in months(*b)[1:5] if v is not None],  # type: ignore[misc]
            periods_per_year=12)
        for m in ref.metrics:
            self.assertEqual((w.get(m.name).value, w.get(m.name).unit), (m.value, m.unit), m.name)
        self.assertTrue(r.has_benchmark)
        miss = run(months(*p), window=4, benchmark=months("0.01", None, "0.02", "0.015", "-0.01"))
        self.assertEqual([x.complete for x in miss.windows], [False, False])
        self.assertEqual(miss.windows[0].get("beta").reason, "MISSING_BENCHMARK_PERIOD_IN_WINDOW")
        with self.assertRaises(RollingAnalyticsError) as ctx:
            run(months(*p), window=4, benchmark=months(*b, start=(2024, 2))[:5])
        self.assertEqual(str(ctx.exception), "series_periods_not_aligned")

    def test_invalid_requests_fail_closed(self) -> None:
        rows = months("0.01", "0.02", "0.03")
        cases = {
            "annualization_inconsistent_with_frequency": {"ppy": 252},
            "window_length_invalid": {"window": 1},
            "window_longer_than_series": {"window": 4},
            "risk_free_per_period_invalid": {"rf": "-0.001"},
        }
        for code, kw in cases.items():
            with self.assertRaises(RollingAnalyticsError, msg=code) as ctx:
                run(rows, **kw)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), code)
        with self.assertRaises(RollingAnalyticsError):
            run(rows, rf="1")
        with self.assertRaises(RollingAnalyticsError):
            run([(date(2024, 1, 2), D("0.01")), (date(2024, 1, 3), D("0.01"))], window=2, ppy=12,
                freq=ValuationFrequencyV1.DAILY)
        for bad in (True, 2.0):
            with self.assertRaises(RollingAnalyticsError):
                run(rows, window=bad)  # type: ignore[arg-type]
        with self.assertRaises(RollingAnalyticsError):
            compute_rolling_analytics_v1(
                rows, window_length=2, valuation_frequency="MONTHLY",  # type: ignore[arg-type]
                periods_per_year=12, risk_free_per_period=D(0))
        with self.assertRaises(RollingAnalyticsError):
            compute_rolling_analytics_v1(
                rows, window_length=2, valuation_frequency=M, periods_per_year=12,
                risk_free_per_period=0.0)  # type: ignore[arg-type]
        bad_series = {
            "portfolio_series_required": [],
            "portfolio_entry_malformed": [(date(2024, 1, 1), D("0.1"), 1)],
            "portfolio_period_must_be_a_date": [(datetime(2024, 1, 1), D("0.1"))],
            "portfolio_return_invalid": [(date(2024, 1, 31), D("-1")), (date(2024, 2, 29), D("0.1"))],
            "portfolio_return_precision_unsupported": [(date(2024, 1, 31), D("0.1234567890123456789"))],
            "portfolio_periods_must_strictly_increase": [(date(2024, 2, 29), D("0.1")), (date(2024, 1, 31), D("0.1"))],
        }
        for code, s in bad_series.items():
            with self.assertRaises(RollingAnalyticsError, msg=code) as ctx:
                run(s, window=2)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), code)
        for value in (1.0, True, D("NaN")):
            with self.assertRaises(RollingAnalyticsError):
                run([(date(2024, 1, 31), value), (date(2024, 2, 29), D("0.1"))], window=2)  # type: ignore[list-item]
        with mock.patch("trade_platform.rolling_analytics_v1._MAX_WINDOW_WORK", 6):
            self.assertEqual(run(months("0.01", "0.02", "0.03", "0.04"), window=3).complete_windows, 2)
        with mock.patch("trade_platform.rolling_analytics_v1._MAX_WINDOW_WORK", 5):
            with self.assertRaises(RollingAnalyticsError) as ctx:
                run(months("0.01", "0.02", "0.03", "0.04"), window=3)
            self.assertEqual(str(ctx.exception), "problem_too_large")
        with mock.patch("trade_platform.rolling_analytics_v1._MAX_WINDOWS", 2):
            self.assertEqual(run(months("0.01", "0.02", "0.03", "0.04"), window=3).complete_windows, 2)
            with self.assertRaises(RollingAnalyticsError) as ctx:
                run(months("0.01", "0.02", "0.03", "0.04", "0.05"), window=3)
            self.assertEqual(str(ctx.exception), "problem_too_large")
        with mock.patch("trade_platform.rolling_analytics_v1._MAX_OBSERVATIONS", 2):
            with self.assertRaises(RollingAnalyticsError) as ctx:
                run(rows, window=2)
            self.assertEqual(str(ctx.exception), "portfolio_series_too_long")

    def test_hash_binds_parameters_and_ignores_context_and_signed_zero(self) -> None:
        rows = months("0.02", "-0.01", "0.03", "0.01")
        ref = run(rows)
        self.assertNotEqual(ref.result_hash, run(rows, rf="0.001").result_hash)
        self.assertNotEqual(ref.input_hash, run(rows, rf="0.001").input_hash)
        self.assertNotEqual(ref.result_hash, run(rows, window=2).result_hash)
        self.assertNotEqual(ref.input_hash, run(months("0.02", "-0.01", "0.03", "0.02")).input_hash)
        self.assertEqual(run(months("0", "0.1", "0.2")).input_hash, run(months("-0", "0.1", "0.2")).input_hash)
        self.assertEqual(ref.result_hash[:8], "d8480300")
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            other = run(rows)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)


if __name__ == "__main__":
    unittest.main()
