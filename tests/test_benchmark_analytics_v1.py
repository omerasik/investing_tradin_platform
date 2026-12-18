"""Tests for benchmark-relative analytics: independent float reference, exact cases, fail-closed."""

from __future__ import annotations

import math
import random
import statistics
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from trade_platform.benchmark_analytics_v1 import (
    CALCULATION_VERSION,
    BenchmarkAnalyticsError,
    ReasonV1,
    compute_benchmark_analytics_v1,
)

D = Decimal
START = date(2025, 1, 1)


def series(values) -> tuple[tuple[date, Decimal], ...]:
    return tuple((START + timedelta(days=i), D(str(v))) for i, v in enumerate(values))


def float_reference(p: list[float], b: list[float], ppy: int) -> dict[str, float]:
    """Independent implementation using the statistics module (population estimators)."""
    a = [x - y for x, y in zip(p, b, strict=True)]
    mp, mb = statistics.fmean(p), statistics.fmean(b)
    cov = statistics.fmean([(x - mp) * (y - mb) for x, y in zip(p, b, strict=True)])
    var_b = statistics.pvariance(b)
    beta = cov / var_b
    up = [i for i, x in enumerate(b) if x > 0]
    dn = [i for i, x in enumerate(b) if x < 0]
    return {
        "tracking_error": statistics.pstdev(a) * math.sqrt(ppy),
        "information_ratio": statistics.fmean(a) / statistics.pstdev(a) * math.sqrt(ppy),
        "beta": beta,
        "alpha_annualized": (mp - beta * mb) * ppy,
        "correlation": cov / (statistics.pstdev(p) * statistics.pstdev(b)),
        "mean_active_return_annualized": statistics.fmean(a) * ppy,
        "up_capture": statistics.fmean([p[i] for i in up]) / statistics.fmean([b[i] for i in up]),
        "down_capture": statistics.fmean([p[i] for i in dn]) / statistics.fmean([b[i] for i in dn]),
    }


class BenchmarkAnalyticsTests(unittest.TestCase):
    def test_matches_independent_float_reference(self) -> None:
        rng = random.Random(11)
        for ppy in (252, 365, 12):
            b = [round(rng.uniform(-0.03, 0.03), 6) for _ in range(120)]
            p = [round(0.8 * x + rng.uniform(-0.01, 0.012), 6) for x in b]
            result = compute_benchmark_analytics_v1(series(p), series(b), periods_per_year=ppy)
            ref = float_reference(p, b, ppy)
            for name, expected in ref.items():
                got = float(result.get(name).value)
                self.assertAlmostEqual(got, expected, delta=5e-8, msg=f"{name} ppy={ppy}")

    def test_exact_hand_computed_case(self) -> None:
        b = ["0.005", "0.01", "-0.005"]
        p = ["0.01", "0.02", "-0.01"]  # p = 2 * b exactly
        r = compute_benchmark_analytics_v1(series(p), series(b), periods_per_year=252)
        self.assertEqual(r.get("beta").value, D("2.00000000"))
        self.assertEqual(r.get("alpha_annualized").value, D("0E-8"))
        self.assertEqual(r.get("correlation").value, D("1.00000000"))
        self.assertEqual(r.get("up_capture").value, D("2.00000000"))
        self.assertEqual(r.get("down_capture").value, D("2.00000000"))
        # active = b ; mean = 0.01/3 ; annualized arithmetic mean active
        self.assertEqual(r.get("mean_active_return_annualized").value,
                         (D("0.01") / 3 * 252).quantize(D("1E-8")))

    def test_population_not_sample_estimator(self) -> None:
        rng = random.Random(3)
        b = [round(rng.uniform(-0.02, 0.02), 6) for _ in range(40)]
        p = [round(x + rng.uniform(-0.01, 0.01), 6) for x in b]
        a = [x - y for x, y in zip(p, b, strict=True)]
        n = len(a)
        r = compute_benchmark_analytics_v1(series(p), series(b), periods_per_year=252)
        sample_te = statistics.stdev(a) * math.sqrt(252)
        self.assertAlmostEqual(float(r.get("tracking_error").value) * math.sqrt(n / (n - 1)), sample_te, delta=1e-7)

    def test_benchmark_against_itself(self) -> None:
        b = [0.01, -0.02, 0.015, 0.003, -0.004]
        r = compute_benchmark_analytics_v1(series(b), series(b), periods_per_year=252)
        self.assertEqual(r.get("beta").value, D("1.00000000"))
        self.assertEqual(r.get("alpha_annualized").value, D("0E-8"))
        self.assertEqual(r.get("tracking_error").value, D("0E-8"))
        self.assertEqual((r.get("information_ratio").value, r.get("information_ratio").reason),
                         (None, ReasonV1.ZERO_VARIANCE_ACTIVE))

    def test_unavailable_states_are_explicit(self) -> None:
        flat = compute_benchmark_analytics_v1(series([0.01, 0.02, 0.03]), series([0.01] * 3), periods_per_year=252)
        for name in ("beta", "alpha_annualized", "correlation"):
            self.assertEqual((flat.get(name).value, flat.get(name).reason), (None, ReasonV1.ZERO_VARIANCE_BENCHMARK))
        one = compute_benchmark_analytics_v1(series([0.01]), series([0.02]), periods_per_year=252)
        for name in ("tracking_error", "information_ratio", "beta", "correlation", "alpha_annualized"):
            self.assertEqual(one.get(name).reason, ReasonV1.INSUFFICIENT_OBSERVATIONS)
        up_only = compute_benchmark_analytics_v1(series([0.01, 0.02]), series([0.01, 0.03]), periods_per_year=252)
        self.assertEqual(up_only.get("down_capture").reason, ReasonV1.NO_DOWN_PERIODS)
        self.assertIsNotNone(up_only.get("up_capture").value)
        const_p = compute_benchmark_analytics_v1(series([0.01, 0.01, 0.01]), series([0.01, 0.02, -0.01]), periods_per_year=252)
        self.assertEqual(const_p.get("correlation").reason, ReasonV1.ZERO_VARIANCE_PORTFOLIO)

    def test_alignment_and_input_validation_fail_closed(self) -> None:
        good = series([0.01, 0.02])
        shifted = tuple((d + timedelta(days=1), v) for d, v in good)
        bad_inputs = [
            (good, shifted), (good, series([0.01])), ((), good), (good, ()),
            (series([0.01, -1]), good), (series([0.01, 2000]), good),
            (series([D("NaN"), D("0.01")]), good), (series([D("Infinity"), D("0.01")]), good),
            (((START, 0.01), (START + timedelta(days=1), 0.02)), good),  # floats
            (((START + timedelta(days=1), D("0.01")), (START, D("0.02"))), good),  # unordered
            (((START, D("0.01")), (START, D("0.02"))), good),  # duplicate period
            (((datetime(2025, 1, 1), D("0.01")), (datetime(2025, 1, 2), D("0.02"))), good),  # datetimes
        ]
        for pf, bm in bad_inputs:
            with self.assertRaises(BenchmarkAnalyticsError, msg=str((pf, bm))[:80]) as ctx:
                compute_benchmark_analytics_v1(pf, bm, periods_per_year=252)
            self.assertRegex(str(ctx.exception), r"^[a-z_]+$")
        for ppy in (0, -1, True, 1.5, 10**9):
            with self.assertRaises(BenchmarkAnalyticsError):
                compute_benchmark_analytics_v1(good, good, periods_per_year=ppy)

    def test_hash_identity_and_determinism(self) -> None:
        p, b = series([0.01, -0.02, 0.03]), series([0.005, -0.01, 0.02])
        a = compute_benchmark_analytics_v1(p, b, periods_per_year=252)
        again = compute_benchmark_analytics_v1(p, b, periods_per_year=252)
        self.assertEqual(a.result_hash, again.result_hash)
        self.assertEqual(a.calculation_version, CALCULATION_VERSION)
        self.assertNotEqual(a.result_hash, compute_benchmark_analytics_v1(p, b, periods_per_year=365).result_hash)
        changed = series([0.01, -0.02, 0.0300001])
        self.assertNotEqual(a.input_hash, compute_benchmark_analytics_v1(changed, b, periods_per_year=252).input_hash)
        # representation-independent: Decimal("0.010") == Decimal("0.01")
        spelled = tuple((d, D(format(v, "f") + "0")) for d, v in p)
        self.assertEqual(a.input_hash, compute_benchmark_analytics_v1(spelled, b, periods_per_year=252).input_hash)

    def test_extreme_values_cannot_underflow_or_overflow_silently(self) -> None:
        for tiny in ("1E-600", "1E-30", "1E-19"):
            with self.assertRaises(BenchmarkAnalyticsError) as ctx:
                compute_benchmark_analytics_v1(series([D(tiny), D("0.01")]), series([D("0.01"), D("0.02")]), periods_per_year=252)
            self.assertEqual(str(ctx.exception), "portfolio_return_precision_unsupported")
        with self.assertRaises(BenchmarkAnalyticsError):
            compute_benchmark_analytics_v1(series([D("0.1234567890123456789012345678901")] * 2), series([0.01, 0.02]), periods_per_year=252)
        # smallest supported scale still gives finite, correct answers
        p = series([D("2E-18"), D("4E-18"), D("2E-18")])
        b = series([D("1E-18"), D("2E-18"), D("1E-18")])
        r = compute_benchmark_analytics_v1(p, b, periods_per_year=252)
        self.assertEqual(r.get("beta").value, D("2.00000000"))
        self.assertEqual(r.get("correlation").value, D("1.00000000"))
        # large sensitivity: beta ~1e18 still representable
        r2 = compute_benchmark_analytics_v1(series([1, 2, 1]), series([D("1E-18"), D("2E-18"), D("1E-18")]), periods_per_year=1)
        self.assertIsNotNone(r2.get("beta").value)
        self.assertEqual(r2.get("beta").value, D("1E18").quantize(D("1E-8")))

    def test_zero_results_are_unsigned_and_hash_covers_dates_and_roles(self) -> None:
        p = series([D("1E-18"), D("2E-18"), D("1E-18")])
        b = series([D("2E-18"), D("1E-18"), D("3E-18")])
        r = compute_benchmark_analytics_v1(p, b, periods_per_year=252)
        for m in r.metrics:
            if m.value is not None:
                self.assertFalse(m.value.is_signed() and m.value.is_zero(), m.name)
        base = compute_benchmark_analytics_v1(series([0.01, -0.02, 0.03]), series([0.005, -0.01, 0.02]), periods_per_year=252)
        shifted = tuple((d + timedelta(days=100), v) for d, v in series([0.01, -0.02, 0.03]))
        shifted_b = tuple((d + timedelta(days=100), v) for d, v in series([0.005, -0.01, 0.02]))
        self.assertNotEqual(base.input_hash, compute_benchmark_analytics_v1(shifted, shifted_b, periods_per_year=252).input_hash)
        swapped = compute_benchmark_analytics_v1(series([0.005, -0.01, 0.02]), series([0.01, -0.02, 0.03]), periods_per_year=252)
        self.assertNotEqual(base.result_hash, swapped.result_hash)
        self.assertNotEqual(base.input_hash, swapped.input_hash)

    def test_ambient_decimal_context_cannot_change_results(self) -> None:
        import decimal
        p, b = series([0.011, -0.021, 0.0317, 0.004]), series([0.005, -0.01, 0.02, -0.003])
        ref = compute_benchmark_analytics_v1(p, b, periods_per_year=252)
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 8
            decimal.getcontext().traps[decimal.InvalidOperation] = False
            other = compute_benchmark_analytics_v1(p, b, periods_per_year=252)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)


if __name__ == "__main__":
    unittest.main()
