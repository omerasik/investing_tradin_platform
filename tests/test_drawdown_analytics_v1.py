from __future__ import annotations

import decimal
import unittest
from unittest import mock
from datetime import date, datetime, timedelta
from decimal import Decimal

from trade_platform.drawdown_analytics_v1 import (
    DrawdownAnalyticsError,
    compute_drawdown_analytics_v1,
)

D = Decimal
START = date(2026, 1, 1)


def series(*returns: str) -> list[tuple[date, Decimal]]:
    return [(START + timedelta(days=i), D(r)) for i, r in enumerate(returns)]


class DrawdownTests(unittest.TestCase):
    def test_hand_computed_recovered_episode(self) -> None:
        # equity 1.1, 0.88, 0.792, 1.188, 1.3068
        r = compute_drawdown_analytics_v1(series("0.1", "-0.2", "-0.1", "0.5", "0.1"))
        self.assertEqual(len(r.episodes), 1)
        e = r.episodes[0]
        self.assertEqual((e.peak_index, e.trough_index, e.recovery_index, e.recovered), (1, 3, 4, True))
        self.assertEqual((e.peak_date, e.trough_date, e.recovery_date), (date(2026, 1, 1), date(2026, 1, 3), date(2026, 1, 4)))
        self.assertEqual(e.depth, D("-0.28"))
        self.assertEqual((e.periods_peak_to_trough, e.periods_trough_to_recovery, e.periods_underwater), (2, 1, 3))
        self.assertEqual((r.max_drawdown, r.longest_underwater_periods), (D("-0.28"), 3))
        self.assertEqual((r.current_drawdown, r.current_underwater_periods), (D(0), 0))
        self.assertEqual((r.time_underwater_fraction, r.final_equity), (D("0.4"), D("1.3068")))
        self.assertEqual(r.ulcer_index, D("0.15388307"))

    def test_open_episode_and_initial_peak(self) -> None:
        r = compute_drawdown_analytics_v1(series("-0.1", "0.05"))
        e = r.episodes[0]
        self.assertEqual((e.peak_index, e.peak_date, e.recovery_index, e.recovery_date, e.recovered), (0, None, None, None, False))
        self.assertEqual((e.periods_underwater, e.periods_trough_to_recovery, e.depth), (2, None, D("-0.1")))
        self.assertEqual((r.current_drawdown, r.current_underwater_periods, r.max_drawdown), (D("-0.055"), 2, D("-0.1")))

    def test_tie_with_peak_recovers_and_first_trough_wins(self) -> None:
        r = compute_drawdown_analytics_v1(series("-0.5", "0", "1"))
        e = r.episodes[0]
        self.assertEqual((e.trough_index, e.recovery_index, e.recovered, e.depth), (1, 3, True, D("-0.5")))
        tie = compute_drawdown_analytics_v1(series("-0.5", "1"))
        self.assertEqual((tie.episodes[0].recovery_index, tie.current_underwater_periods), (2, 0))

    def test_flat_and_rising_series_have_no_episodes(self) -> None:
        r = compute_drawdown_analytics_v1(series("0", "0.1", "0"))
        self.assertEqual((r.episodes, r.max_drawdown, r.longest_underwater_periods, r.ulcer_index), ((), D(0), 0, D(0)))
        self.assertEqual(r.current_underwater_periods, 0)
        self.assertFalse(r.max_drawdown.is_signed())

    def test_multiple_episodes_ordering_and_longest(self) -> None:
        # eq: .9, 1.8 (new peak), 0.9, 0.45, 1.8
        r = compute_drawdown_analytics_v1(series("-0.1", "1", "-0.5", "-0.5", "3"))
        self.assertEqual([(e.peak_index, e.trough_index, e.recovery_index) for e in r.episodes], [(0, 1, 2), (2, 4, 5)])
        self.assertEqual([e.depth for e in r.episodes], [D("-0.1"), D("-0.75")])
        self.assertEqual((r.max_drawdown, r.longest_underwater_periods), (D("-0.75"), 3))

    def test_sub_quantum_depth_still_counts_as_episode(self) -> None:
        r = compute_drawdown_analytics_v1(series("-0.000000001", "0.000000002"))
        self.assertEqual(len(r.episodes), 1)
        self.assertEqual(r.episodes[0].depth, D(0))
        self.assertFalse(r.episodes[0].depth.is_signed())

    def test_invalid_inputs_fail_closed(self) -> None:
        good = series("0.1", "0.2")
        bad = {
            "series_required": [],
            "entry_malformed": [(START, D("0.1"), 1)],
            "period_must_be_a_date": [(datetime(2026, 1, 1), D("0.1"))],
            "periods_must_strictly_increase": [(START, D("0.1")), (START, D("0.1"))],
            "return_invalid": [(START, D("-1"))],
            "return_precision_unsupported": [(START, D("0.1234567890123456789"))],
        }
        for code, s in bad.items():
            with self.assertRaises(DrawdownAnalyticsError, msg=code) as ctx:
                compute_drawdown_analytics_v1(s)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), code)
        for value in (1.0, True, D("NaN"), D("1000.1"), 1):
            with self.assertRaises(DrawdownAnalyticsError):
                compute_drawdown_analytics_v1([(START, value)])  # type: ignore[list-item]
        self.assertEqual(compute_drawdown_analytics_v1(good).observations, 2)
        with self.assertRaises(DrawdownAnalyticsError):
            compute_drawdown_analytics_v1([(START, D("0.1")), (START - timedelta(days=1), D("0.1"))])

    def test_hash_binds_dates_and_returns_and_ignores_signed_zero_and_context(self) -> None:
        ref = compute_drawdown_analytics_v1(series("0.1", "-0.2"))
        shifted = compute_drawdown_analytics_v1([(d + timedelta(days=1), v) for d, v in series("0.1", "-0.2")])
        self.assertNotEqual(ref.input_hash, shifted.input_hash)
        self.assertNotEqual(ref.result_hash, compute_drawdown_analytics_v1(series("0.1", "-0.3")).result_hash)
        z1 = compute_drawdown_analytics_v1(series("0", "0.1"))
        z2 = compute_drawdown_analytics_v1(series("-0", "0.1"))
        self.assertEqual((z1.input_hash, z1.result_hash), (z2.input_hash, z2.result_hash))
        self.assertEqual(compute_drawdown_analytics_v1(series("0.10", "-0.20")).input_hash, ref.input_hash)
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            other = compute_drawdown_analytics_v1(series("0.1", "-0.2"))
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)

    def test_exact_tie_with_peak_survives_60_digit_rounding(self) -> None:
        rs = ["0.977024578892552267", "0.880572185794657841", "0.294074568487191762",
              "0.571197764309871498", "0.518227913935318853", "0.75123555356515133", "-0.5", "1"]
        r = compute_drawdown_analytics_v1(series(*rs))
        e = r.episodes[0]
        self.assertEqual((e.peak_index, e.trough_index, e.recovery_index, e.recovered), (6, 7, 8, True))
        self.assertEqual((r.current_drawdown, r.current_underwater_periods), (D(0), 0))

    def test_underflow_and_range_fail_closed(self) -> None:
        for count, value in ((60, "-0.999999999999999999"), (18, "1000")):
            with self.assertRaises(DrawdownAnalyticsError, msg=value) as ctx:
                compute_drawdown_analytics_v1([(START + timedelta(days=i), D(value)) for i in range(count)])
            self.assertEqual(str(ctx.exception), "arithmetic_invalid")

    def test_golden_result_hash_prefix_and_series_limits(self) -> None:
        r = compute_drawdown_analytics_v1(series("0.1", "-0.2", "-0.1", "0.5", "0.1"))
        self.assertEqual(r.result_hash[:10], "42639b8c54")
        self.assertEqual(r.calculation_version, "drawdown-analytics-v1")
        base = compute_drawdown_analytics_v1(series("0.1", "-0.2", "-0.1", "0.5", "0.2"))
        self.assertNotEqual(base.result_hash, r.result_hash)
        for bad in ((x for x in series("0.1")), "abc", None):
            with self.assertRaises(DrawdownAnalyticsError):
                compute_drawdown_analytics_v1(bad)  # type: ignore[arg-type]
        with mock.patch("trade_platform.drawdown_analytics_v1._MAX_OBSERVATIONS", 2):
            with self.assertRaises(DrawdownAnalyticsError) as ctx:
                compute_drawdown_analytics_v1(series("0.1", "0.1", "0.1"))
            self.assertEqual(str(ctx.exception), "series_too_long")
            self.assertEqual(compute_drawdown_analytics_v1(series("0.1", "0.1")).observations, 2)

    def test_overflow_is_a_stable_error(self) -> None:
        with self.assertRaises(DrawdownAnalyticsError) as ctx:
            compute_drawdown_analytics_v1([(START + timedelta(days=i), D("1000")) for i in range(400)])
        self.assertEqual(str(ctx.exception), "arithmetic_invalid")


if __name__ == "__main__":
    unittest.main()
