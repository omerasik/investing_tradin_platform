from __future__ import annotations

import math
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal

from trade_platform.attribution_v1 import SegmentInputV1, compute_brinson_fachler_v1
from trade_platform.carino_linking_v1 import (
    CarinoLinkingError,
    PeriodInputV1,
    compute_carino_linked_attribution_v1,
)

D = Decimal
START = date(2026, 1, 31)


def seg(i: str, wp: str, wb: str, rp: str | None, rb: str | None) -> SegmentInputV1:
    return SegmentInputV1(i, D(wp), D(wb), None if rp is None else D(rp), None if rb is None else D(rb))


def period(n: int, *segments: SegmentInputV1) -> PeriodInputV1:
    return PeriodInputV1(START + timedelta(days=31 * n), tuple(segments))


class CarinoTests(unittest.TestCase):
    def test_single_segment_selection_links_to_compounded_active_return(self) -> None:
        p = [period(0, seg("a", "1", "1", "0.10", "0.08")), period(1, seg("a", "1", "1", "0.05", "0.04"))]
        r = compute_carino_linked_attribution_v1(p)
        self.assertEqual((r.portfolio_return, r.benchmark_return), (D("0.155"), D("0.1232")))
        self.assertEqual(r.active_return, D("0.0318"))  # compounded, not 0.02 + 0.01
        self.assertEqual((r.total_allocation, r.total_interaction), (D(0), D(0)))
        self.assertEqual(r.total_selection, D("0.0318"))
        self.assertEqual(r.rounding_residual, D(0))

    def test_single_period_equals_single_period_attribution(self) -> None:
        book = (seg("a", "0.6", "0.5", "0.10", "0.08"), seg("b", "0.4", "0.5", "0.04", "0.02"))
        linked = compute_carino_linked_attribution_v1([period(0, *book)])
        single = compute_brinson_fachler_v1(book)
        self.assertEqual(linked.periods[0].scale_factor, D(1))
        self.assertEqual((linked.total_allocation, linked.total_selection, linked.total_interaction),
                         (single.total_allocation, single.total_selection, single.total_interaction))
        self.assertEqual([(s.allocation, s.selection, s.interaction) for s in linked.segments],
                         [(s.allocation, s.selection, s.interaction) for s in single.segments])

    def test_random_books_match_float_reference_and_sum_to_compounded_active(self) -> None:
        rng = random.Random(20261219)
        executed = 0
        for _ in range(40):
            m, t = rng.randint(2, 4), rng.randint(2, 6)
            periods, f_periods = [], []
            for n in range(t):
                wp_raw = [rng.randint(1, 50) for _ in range(m)]
                wb_raw = [rng.randint(1, 50) for _ in range(m)]
                wp = [D(x) / D(sum(wp_raw)) for x in wp_raw]
                wb = [D(x) / D(sum(wb_raw)) for x in wb_raw]
                wp = [w.quantize(D("1E-12")) for w in wp]
                wb = [w.quantize(D("1E-12")) for w in wb]
                wp[-1] = D(1) - sum(wp[:-1])
                wb[-1] = D(1) - sum(wb[:-1])
                rp = [D(rng.randint(-200, 300)) / D(10000) for _ in range(m)]
                rb = [D(rng.randint(-200, 300)) / D(10000) for _ in range(m)]
                segs = [SegmentInputV1(f"s{i}", wp[i], wb[i], rp[i], rb[i]) for i in range(m)]
                periods.append(period(n, *segs))
                f_periods.append((wp, wb, rp, rb))
            r = compute_carino_linked_attribution_v1(periods)
            executed += 1
            self.assertAlmostEqual(
                float(r.total_allocation + r.total_selection + r.total_interaction), float(r.active_return), places=6)
            # independent float Carino reference
            cp = cb = 1.0
            per = []
            for wp, wb, rp, rb in f_periods:
                Rp = sum(float(a * b) for a, b in zip(wp, rp, strict=True))
                Rb = sum(float(a * b) for a, b in zip(wb, rb, strict=True))
                k = 1 / (1 + Rp) if Rp == Rb else (math.log1p(Rp) - math.log1p(Rb)) / (Rp - Rb)
                per.append((k, Rp, Rb, wp, wb, rp, rb))
                cp *= 1 + Rp
                cb *= 1 + Rb
            K = (math.log(cp) - math.log(cb)) / ((cp - 1) - (cb - 1))
            sel = [0.0] * m
            for k, Rp, Rb, wp, wb, rp, rb in per:
                for i in range(m):
                    sel[i] += k / K * float(wb[i]) * float(rp[i] - rb[i])
            for i in range(m):
                self.assertAlmostEqual(float(r.segments[i].selection), sel[i], places=6)
        self.assertEqual(executed, 40)

    def test_equal_period_returns_use_the_limit_coefficient(self) -> None:
        # period 0 ties exactly, period 1 does not: k_0 = 1/(1.02), k_1 = (ln 1.05 - ln 1.03)/0.02
        p = [period(0, seg("a", "1", "1", "0.02", "0.02")), period(1, seg("a", "1", "1", "0.05", "0.03"))]
        r = compute_carino_linked_attribution_v1(p)
        k0 = 1 / 1.02
        k1 = (math.log(1.05) - math.log(1.03)) / 0.02
        big_k = (math.log(1.02 * 1.05) - math.log(1.02 * 1.03)) / (1.02 * 1.05 - 1.02 * 1.03)
        self.assertAlmostEqual(float(r.periods[0].scale_factor), k0 / big_k, places=7)
        self.assertAlmostEqual(float(r.periods[1].scale_factor), k1 / big_k, places=7)
        self.assertNotEqual(r.periods[0].scale_factor, D(1))
        self.assertEqual(r.total_selection, r.active_return)

    def test_rounding_noise_ties_use_the_same_limit_coefficient(self) -> None:
        # weights off by 1e-13 renormalise to Rp - Rb ~ 1e-60 noise; k must still be the limit value
        wb = ("0.333333333333333333", "0.333333333333333333", "0.333333333333333334")
        wp = ("0.333333333333433333", "0.333333333333333333", "0.333333333333233334")
        r_each = "-0.091639813817061083"
        book = tuple(seg(f"s{i}", wp[i], wb[i], r_each, r_each) for i in range(3))
        r = compute_carino_linked_attribution_v1([period(0, *book), period(1, *book)])
        self.assertEqual(r.periods[0].scale_factor, r.periods[1].scale_factor)
        compounded = 1.0 - (1 - 0.091639813817061083) ** 2
        k = 1 / (1 - 0.091639813817061083)
        big_k = 1 / (1 - compounded)
        self.assertAlmostEqual(float(r.periods[0].scale_factor), k / big_k, places=7)

    def test_identity_gate_and_size_caps_fail_closed(self) -> None:
        from unittest import mock

        from trade_platform import carino_linking_v1 as module

        p = [period(0, seg("a", "0.6", "0.5", "0.10", "0.08"), seg("b", "0.4", "0.5", "0.04", "0.02")),
             period(1, seg("a", "0.5", "0.5", "0.01", "0.03"), seg("b", "0.5", "0.5", "-0.02", "0.00"))]
        compute_carino_linked_attribution_v1(p)
        with mock.patch.object(module, "_LINK_TOLERANCE", D(0)):
            with self.assertRaises(CarinoLinkingError) as ctx:
                compute_carino_linked_attribution_v1(p)
            self.assertEqual(str(ctx.exception), "linking_identity_violated")
        many = tuple(seg(f"s{i:03d}", "0.002", "0.002", "0.01", "0.01") for i in range(501))
        with self.assertRaises(CarinoLinkingError) as ctx:
            compute_carino_linked_attribution_v1([PeriodInputV1(START, many)])
        self.assertEqual(str(ctx.exception), "segments_too_many")

    def test_zero_weight_segments_with_missing_returns_are_allowed_across_periods(self) -> None:
        p = [period(0, seg("a", "1", "1", "0.10", "0.08"), seg("z", "0", "0", None, None)),
             period(1, seg("a", "1", "1", "0.05", "0.04"), seg("z", "0", "0", None, None))]
        r = compute_carino_linked_attribution_v1(p)
        self.assertEqual(r.active_return, D("0.0318"))
        self.assertEqual(r.segments[1].total, D(0))

    def test_golden_hashes_pin_the_calculation(self) -> None:
        p = [period(0, seg("a", "1", "1", "0.10", "0.08")), period(1, seg("a", "1", "1", "0.05", "0.04"))]
        r = compute_carino_linked_attribution_v1(p)
        # Pinned regression values generated by this module; a change means a new CALCULATION_VERSION.
        self.assertEqual(r.input_hash, "ac988f78b736ce774340759b30a95fe63bdaeafc822ac94a22021068de072f76")
        self.assertEqual(r.result_hash, "88e1e303354ee1926e770a3d2ce75fb809a766b7f56142c26e6ef85128ffa61c")

    def test_invalid_inputs_fail_closed_with_stable_codes(self) -> None:
        a = seg("a", "1", "1", "0.1", "0.1")
        cases = {
            "periods_required": [],
            "period_invalid": [PeriodInputV1(None, (a,))],  # type: ignore[arg-type]
            "periods_must_strictly_increase": [PeriodInputV1(START, (a,)), PeriodInputV1(START, (a,))],
            "segment_set_mismatch": [period(0, a), period(1, seg("b", "1", "1", "0.1", "0.1"))],
            "period_segments_required": [period(0)],
            "period_portfolio_weights_must_sum_to_one": [period(0, seg("a", "0.5", "1", "0.1", "0.1"))],
            "period_portfolio_return_out_of_range": [period(0, seg("a", "1", "1", "-1", "0.1"))],
        }
        for code, periods in cases.items():
            with self.assertRaises(CarinoLinkingError, msg=code) as ctx:
                compute_carino_linked_attribution_v1(periods)
            self.assertEqual(str(ctx.exception), code)
        from datetime import datetime
        with self.assertRaises(CarinoLinkingError):
            compute_carino_linked_attribution_v1([PeriodInputV1(datetime(2026, 1, 1), (a,))])  # type: ignore[arg-type]

    def test_hash_sensitivity_signed_zero_and_context_independence(self) -> None:
        import decimal
        base = [period(0, seg("a", "0.6", "0.5", "0.10", "0.08"), seg("b", "0.4", "0.5", "0.04", "0.02")),
                period(1, seg("a", "0.5", "0.5", "0.01", "0.03"), seg("b", "0.5", "0.5", "-0.02", "0.00"))]
        ref = compute_carino_linked_attribution_v1(base)
        again = compute_carino_linked_attribution_v1(base)
        self.assertEqual((ref.input_hash, ref.result_hash), (again.input_hash, again.result_hash))
        changed = [base[0], period(1, seg("a", "0.5", "0.5", "0.0100001", "0.03"), seg("b", "0.5", "0.5", "-0.02", "0.00"))]
        self.assertNotEqual(ref.result_hash, compute_carino_linked_attribution_v1(changed).result_hash)
        neg = [base[0], period(1, seg("a", "0.5", "0.5", "0.01", "0.03"), seg("b", "0.5", "0.5", "-0.02", "-0"))]
        self.assertEqual(ref.input_hash, compute_carino_linked_attribution_v1(neg).input_hash)
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            decimal.getcontext().traps[decimal.InvalidOperation] = False
            other = compute_carino_linked_attribution_v1(base)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)


if __name__ == "__main__":
    unittest.main()
