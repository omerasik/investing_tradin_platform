"""Tests for single-period Brinson-Fachler attribution."""

from __future__ import annotations

import random
import unittest
from decimal import Decimal

from trade_platform.attribution_v1 import (
    AttributionError,
    SegmentInputV1,
    compute_brinson_fachler_v1,
)

D = Decimal


def seg(i, wp, wb, rp, rb) -> SegmentInputV1:
    f = lambda v: None if v is None else D(str(v))
    return SegmentInputV1(i, f(wp), f(wb), f(rp), f(rb))


CLASSIC = [seg("a", "0.6", "0.5", "0.10", "0.08"), seg("b", "0.4", "0.5", "0.02", "0.04")]


class AttributionTests(unittest.TestCase):
    def test_hand_computed_classic_example(self) -> None:
        r = compute_brinson_fachler_v1(CLASSIC)
        self.assertEqual((r.portfolio_return, r.benchmark_return, r.active_return),
                         (D("0.068"), D("0.06"), D("0.008")))
        e = {x.segment_id: x for x in r.segments}
        self.assertEqual((e["a"].allocation, e["a"].selection, e["a"].interaction), (D("0.002"), D("0.01"), D("0.002")))
        self.assertEqual((e["b"].allocation, e["b"].selection, e["b"].interaction), (D("0.002"), D("-0.01"), D("0.002")))
        self.assertEqual((r.total_allocation, r.total_selection, r.total_interaction),
                         (D("0.004"), D("0.000"), D("0.004")))
        self.assertEqual(r.rounding_residual, D(0))

    def test_effects_sum_to_active_return_for_random_books(self) -> None:
        rng = random.Random(5)
        executed = 0
        for _ in range(200):
            n = rng.randint(1, 8)
            raw_p = [rng.randint(0, 100) for _ in range(n)]
            raw_b = [rng.randint(0, 100) for _ in range(n)]
            if sum(raw_p) == 0 or sum(raw_b) == 0:
                continue
            wp = [D(x) / D(sum(raw_p)) for x in raw_p]
            wb = [D(x) / D(sum(raw_b)) for x in raw_b]
            wp[-1] = D(1) - sum(wp[:-1])
            wb[-1] = D(1) - sum(wb[:-1])
            segs = [SegmentInputV1(f"s{i}", round(wp[i], 18), round(wb[i], 18),
                                   D(rng.randint(-300, 500)) / 1000, D(rng.randint(-300, 500)) / 1000)
                    for i in range(n)]
            if abs(sum(s.portfolio_weight for s in segs) - 1) > D("1E-12") or abs(sum(s.benchmark_weight for s in segs) - 1) > D("1E-12"):
                continue
            executed += 1
            r = compute_brinson_fachler_v1(segs)
            total = r.total_allocation + r.total_selection + r.total_interaction
            self.assertEqual(total + r.rounding_residual, r.active_return)
            self.assertLessEqual(abs(r.rounding_residual), D("2E-8"))
            # independent float reference
            f_rb = sum(float(s.benchmark_weight * s.benchmark_return) for s in segs)
            f_rp = sum(float(s.portfolio_weight * s.portfolio_return) for s in segs)
            self.assertAlmostEqual(float(r.active_return), f_rp - f_rb, delta=2e-8)
            f_alloc = sum(float(s.portfolio_weight - s.benchmark_weight) * (float(s.benchmark_return) - f_rb) for s in segs)
            self.assertAlmostEqual(float(r.total_allocation), f_alloc, delta=2e-8)
        self.assertGreaterEqual(executed, 100)

    def test_identical_book_has_zero_effects(self) -> None:
        r = compute_brinson_fachler_v1([seg("a", "0.7", "0.7", "0.05", "0.05"), seg("b", "0.3", "0.3", "-0.02", "-0.02")])
        self.assertEqual((r.active_return, r.total_allocation, r.total_selection, r.total_interaction),
                         (D(0), D(0), D(0), D(0)))
        for e in r.segments:
            self.assertFalse(e.total.is_signed())

    def test_missing_return_only_allowed_when_both_weights_zero(self) -> None:
        ok = compute_brinson_fachler_v1([seg("a", "1", "1", "0.03", "0.02"), seg("b", "0", "0", None, None)])
        self.assertEqual(ok.portfolio_return, D("0.03"))
        self.assertEqual(ok.segments[1].total, D(0))
        bad_cases = (
            [seg("a", "1", "0.5", "0.03", "0.02"), seg("b", "0", "0.5", None, "0.04")],
            [seg("a", "0.5", "1", "0.03", "0.02"), seg("b", "0.5", "0", "0.07", None)],
            [seg("a", "1", "0.5", None, "0.02"), seg("b", "0", "0.5", "0.01", "0.04")],
        )
        for bad in bad_cases:
            with self.assertRaises(AttributionError):
                compute_brinson_fachler_v1(bad)

    def test_negative_zero_inputs_hash_like_zero(self) -> None:
        a = compute_brinson_fachler_v1([seg("a", "1", "1", "0.1", "0.1"), seg("b", "0", "0", "0", "0")])
        b = compute_brinson_fachler_v1([seg("a", "1", "1", "0.1", "0.1"), seg("b", "-0", "-0", "-0", "-0")])
        self.assertEqual(a.input_hash, b.input_hash)
        self.assertEqual(a.result_hash, b.result_hash)

    def test_invalid_inputs_fail_closed_with_stable_codes(self) -> None:
        cases = {
            "segments_required": [],
            "segment_id_duplicate": [seg("a", "0.5", "0.5", "0.1", "0.1"), seg("a", "0.5", "0.5", "0.1", "0.1")],
            "segment_invalid": [seg("A b", "1", "1", "0.1", "0.1")],
            "portfolio_weights_must_sum_to_one": [seg("a", "0.5", "1", "0.1", "0.1")],
            "benchmark_weights_must_sum_to_one": [seg("a", "1", "0.9", "0.1", "0.1")],
            "portfolio_weight_out_of_range": [seg("a", "1.5", "1", "0.1", "0.1")],
            "benchmark_weight_out_of_range": [seg("a", "1", "-0.1", "0.1", "0.1")],
            "portfolio_return_out_of_range": [seg("a", "1", "1", "-1", "0.1")],
            "benchmark_return_invalid": [SegmentInputV1("a", D(1), D(1), D("0.1"), D("NaN"))],
            "portfolio_weight_invalid": [SegmentInputV1("a", 1.0, D(1), D("0.1"), D("0.1"))],  # type: ignore[arg-type]
            "portfolio_return_precision_unsupported": [seg("a", "1", "1", "0.1234567890123456789", "0.1")],
        }
        for code, segs in cases.items():
            with self.assertRaises(AttributionError, msg=code) as ctx:
                compute_brinson_fachler_v1(segs)
            self.assertEqual(str(ctx.exception), code)

    def test_order_independence_and_hash_sensitivity(self) -> None:
        a = compute_brinson_fachler_v1(CLASSIC)
        b = compute_brinson_fachler_v1(list(reversed(CLASSIC)))
        self.assertEqual(a.result_hash, b.result_hash)
        self.assertEqual([s.segment_id for s in a.segments], ["a", "b"])
        changed = [seg("a", "0.6", "0.5", "0.1000001", "0.08"), CLASSIC[1]]
        self.assertNotEqual(a.result_hash, compute_brinson_fachler_v1(changed).result_hash)
        renamed = [seg("x", "0.6", "0.5", "0.10", "0.08"), CLASSIC[1]]
        self.assertNotEqual(a.input_hash, compute_brinson_fachler_v1(renamed).input_hash)
        swapped = [seg("a", "0.5", "0.6", "0.08", "0.10"), seg("b", "0.5", "0.4", "0.04", "0.02")]
        self.assertNotEqual(a.result_hash, compute_brinson_fachler_v1(swapped).result_hash)

    def test_ambient_decimal_context_cannot_change_results(self) -> None:
        import decimal
        ref = compute_brinson_fachler_v1(CLASSIC)
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            decimal.getcontext().traps[decimal.InvalidOperation] = False
            other = compute_brinson_fachler_v1(CLASSIC)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)

    def test_tolerated_weight_residual_is_renormalised(self) -> None:
        r = compute_brinson_fachler_v1([seg("a", "0.5000000000005", "0.5", "0.2", "0.1"), seg("b", "0.5", "0.5", "0.0", "0.1")])
        # normalised weights: wp = (0.5000000000005/1.0000000000005, 0.5/1.0000000000005)
        self.assertEqual(r.portfolio_return, D("0.1"))
        self.assertEqual(r.benchmark_return, D("0.1"))
        self.assertEqual(r.active_return, D(0))


if __name__ == "__main__":
    unittest.main()
