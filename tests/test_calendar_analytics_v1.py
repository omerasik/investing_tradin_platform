from __future__ import annotations

import decimal
import random
import unittest
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from unittest import mock

from trade_platform.calendar_analytics_v1 import (
    CalendarAnalyticsError,
    FrequencyV1,
    ReasonV1,
    StatusV1,
    compute_calendar_analytics_v1,
)

D = Decimal
MONTHLY = FrequencyV1.MONTHLY
DAILY = FrequencyV1.DAILY
YEAR_2024 = [
    "0.01", "-0.02", "0.03", "0.00", "0.015", "-0.01", "0.02", "0.01", "-0.005", "0.03", "0.02", "-0.01",
]


def month_series(returns, year=2024, first_month=1):  # type: ignore[no-untyped-def]
    out = []
    for i, r in enumerate(returns):
        m = first_month + i
        y = year + (m - 1) // 12
        m = (m - 1) % 12 + 1
        out.append((date(y, m, 28), None if r is None else D(r)))
    return out


def run(series, freq=MONTHLY, start=date(2024, 1, 1), end=date(2024, 12, 31), as_of=date(2024, 6, 30)):  # type: ignore[no-untyped-def]
    return compute_calendar_analytics_v1(
        series, valuation_frequency=freq, coverage_start=start, coverage_end=end, as_of=as_of)


def exact_compound(values: list[str]) -> Decimal:
    f = Fraction(1)
    for v in values:
        f *= 1 + Fraction(v)
    with decimal.localcontext() as ctx:
        ctx.prec = 100
        x = D(f.numerator) / D(f.denominator) - 1
        return x.quantize(D("1E-8"), rounding=ROUND_HALF_EVEN)


class CalendarTests(unittest.TestCase):
    def test_hand_computed_tables_and_zero_vs_missing(self) -> None:
        r = run(month_series(YEAR_2024))
        self.assertEqual(len(r.monthly), 12)
        self.assertEqual([b.value for b in r.monthly[:4]], [D("0.01"), D("-0.02"), D("0.03"), D(0)])
        april = r.monthly[3]
        self.assertEqual((april.value, april.status, april.observed_periods, april.missing_periods),
                         (D(0), StatusV1.COMPLETE, 1, 0))
        q1 = r.quarterly[0]
        self.assertEqual((q1.label, q1.value, q1.expected_periods, q1.status), ("2024-Q1", D("0.019494"), 3, StatusV1.COMPLETE))
        annual = r.annual[0]
        self.assertEqual((annual.label, annual.start, annual.end, annual.expected_periods), ("2024", date(2024, 1, 1), date(2024, 12, 31), 12))
        self.assertEqual(annual.value, exact_compound(YEAR_2024))
        self.assertTrue(all(b.status is StatusV1.COMPLETE for b in (*r.monthly, *r.quarterly, *r.annual)))
        ytd = r.year_to_date
        self.assertEqual(ytd.value, exact_compound(YEAR_2024[:6]))
        self.assertEqual((ytd.label, ytd.status, ytd.end), ("2024-YTD@2024-06-30", StatusV1.COMPLETE, date(2024, 6, 30)))

    def test_geometric_not_arithmetic_and_quarters_chain_to_the_year(self) -> None:
        r = run(month_series(YEAR_2024))
        chained = D(1)
        for q in r.quarterly:
            assert q.value is not None
            chained *= 1 + q.value
        assert r.annual[0].value is not None
        self.assertAlmostEqual(float(chained - 1), float(r.annual[0].value), places=7)
        self.assertNotAlmostEqual(float(sum(D(x) for x in YEAR_2024)), float(r.annual[0].value), places=4)

    def test_missing_period_makes_enclosing_buckets_unavailable_not_zero(self) -> None:
        gap = YEAR_2024.copy()
        gap[1] = None  # type: ignore[call-overload]
        r = run(month_series(gap))
        feb = r.monthly[1]
        self.assertEqual((feb.value, feb.status, feb.reasons, feb.missing_periods),
                         (None, StatusV1.UNAVAILABLE, (ReasonV1.MISSING_PERIODS_IN_BUCKET,), 1))
        self.assertEqual((r.quarterly[0].value, r.quarterly[0].status), (None, StatusV1.UNAVAILABLE))
        self.assertEqual((r.annual[0].value, r.annual[0].missing_periods), (None, 1))
        self.assertEqual((r.quarterly[1].status, r.monthly[0].status), (StatusV1.COMPLETE, StatusV1.COMPLETE))
        self.assertEqual(r.year_to_date.status, StatusV1.UNAVAILABLE)
        zero = YEAR_2024.copy()
        zero[1] = "0"
        self.assertNotEqual(run(month_series(zero)).result_hash, r.result_hash)

    def test_partial_coverage_is_never_complete(self) -> None:
        late = run(month_series(YEAR_2024[2:], first_month=3), start=date(2024, 1, 1))
        jan, feb = late.monthly[0], late.monthly[1]
        self.assertEqual((jan.status, jan.reasons, jan.value), (StatusV1.UNAVAILABLE, (ReasonV1.NO_OBSERVATIONS,), None))
        self.assertEqual(feb.status, StatusV1.UNAVAILABLE)
        q1 = late.quarterly[0]
        self.assertEqual((q1.status, q1.reasons, q1.observed_periods, q1.expected_periods),
                         (StatusV1.PARTIAL, (ReasonV1.OBSERVATIONS_BELOW_EXPECTED,), 1, 3))
        self.assertEqual(q1.value, D("0.03"))
        self.assertEqual(late.annual[0].status, StatusV1.PARTIAL)
        mid = run(
            [(date(2024, 3, 18), D("0.01")), (date(2024, 3, 19), D("0.02")), (date(2024, 4, 2), D("0.03"))],
            freq=DAILY, start=date(2024, 3, 15), end=date(2024, 4, 30), as_of=date(2024, 4, 2))
        mar = mid.monthly[0]
        self.assertEqual((mar.status, mar.reasons, mar.value), (
            StatusV1.PARTIAL, (ReasonV1.PERIOD_STARTS_BEFORE_COVERAGE,), D("0.0302")))
        self.assertEqual(mid.monthly[1].status, StatusV1.COMPLETE)
        early = run(month_series(YEAR_2024[:10]), end=date(2024, 11, 30))
        self.assertEqual(len(early.monthly), 11)
        self.assertEqual(early.monthly[10].status, StatusV1.UNAVAILABLE)
        q4 = early.quarterly[3]
        self.assertEqual((q4.status, q4.reasons), (StatusV1.PARTIAL, (
            ReasonV1.PERIOD_ENDS_AFTER_COVERAGE, ReasonV1.OBSERVATIONS_BELOW_EXPECTED)))
        self.assertEqual(early.annual[0].reasons, (
            ReasonV1.PERIOD_ENDS_AFTER_COVERAGE, ReasonV1.OBSERVATIONS_BELOW_EXPECTED))

    def test_daily_series_buckets_and_missing_marker(self) -> None:
        rows = [(date(2024, 1, 30), D("0.01")), (date(2024, 1, 31), D("-0.02")), (date(2024, 2, 1), D("0.03")),
                (date(2024, 2, 2), None), (date(2024, 2, 5), D("0.01"))]
        r = run(rows, freq=DAILY, end=date(2024, 2, 29), as_of=date(2024, 2, 5))
        jan, feb = r.monthly
        self.assertEqual((jan.value, jan.status, jan.expected_periods), (D("-0.0102"), StatusV1.COMPLETE, None))
        self.assertEqual((feb.value, feb.missing_periods, feb.status), (None, 1, StatusV1.UNAVAILABLE))

    def test_year_to_date_is_point_in_time_and_explicit(self) -> None:
        base = run(month_series(YEAR_2024))
        changed = YEAR_2024.copy()
        changed[8:] = ["0.5", "-0.4", "0.2", "0.1"]
        later = run(month_series(changed))
        self.assertEqual(base.year_to_date, later.year_to_date)
        self.assertNotEqual(base.annual[0].value, later.annual[0].value)
        moved = run(month_series(YEAR_2024), as_of=date(2024, 3, 31)).year_to_date
        self.assertEqual((moved.value, moved.observed_periods), (D("0.019494"), 3))
        multi = month_series(["0.1"] * 12, year=2023) + month_series(YEAR_2024)
        two = run(multi, start=date(2023, 1, 1), end=date(2024, 12, 31), as_of=date(2024, 3, 31))
        self.assertEqual(two.year_to_date.value, D("0.019494"))
        self.assertEqual([a.label for a in two.annual], ["2023", "2024"])
        self.assertEqual(two.year_to_date.status, StatusV1.COMPLETE)
        part = run(month_series(YEAR_2024[2:], first_month=3), start=date(2024, 3, 1), as_of=date(2024, 6, 30)).year_to_date
        self.assertEqual((part.status, part.reasons), (StatusV1.PARTIAL, (ReasonV1.PERIOD_STARTS_BEFORE_COVERAGE,)))

    def test_heatmap_matches_monthly_table_and_marks_outside_coverage(self) -> None:
        r = run(month_series(YEAR_2024[:11], first_month=2, year=2024), start=date(2024, 2, 10), end=date(2024, 12, 31))
        self.assertEqual([row.year for row in r.heatmap], [2024])
        cells = r.heatmap[0].cells
        self.assertEqual(len(cells), 12)
        self.assertIsNone(cells[0])  # January wholly before coverage_start
        self.assertEqual([c for c in cells if c is not None], list(r.monthly))
        self.assertEqual(cells[1].status, StatusV1.PARTIAL)  # type: ignore[union-attr]
        two = run(month_series(["0.01"] * 24), start=date(2024, 1, 1), end=date(2025, 12, 31), as_of=date(2025, 6, 30))
        self.assertEqual([row.year for row in two.heatmap], [2024, 2025])
        self.assertEqual(len([c for row in two.heatmap for c in row.cells if c]), 24)

    def test_matches_exact_fraction_oracle_on_random_daily_series(self) -> None:
        rng = random.Random(23)
        for _ in range(30):
            days = [date(2023, 11, 20) + timedelta(days=i) for i in range(200) if rng.random() < 0.7]
            vals = [f"{rng.uniform(-0.03, 0.04):.6f}" for _ in days]
            r = run(list(zip(days, map(D, vals), strict=True)), freq=DAILY, start=date(2023, 11, 1),
                    end=date(2024, 6, 30), as_of=date(2024, 3, 15))
            for b in r.monthly:
                inside = [v for d, v in zip(days, vals, strict=True) if b.start <= d <= b.end]
                if inside:
                    self.assertEqual(b.value, exact_compound(inside))
                else:
                    self.assertEqual((b.value, b.status), (None, StatusV1.UNAVAILABLE))
            ytd_vals = [v for d, v in zip(days, vals, strict=True) if d.year == 2024 and d <= date(2024, 3, 15)]
            self.assertEqual(r.year_to_date.value, exact_compound(ytd_vals))
            self.assertEqual(r.year_to_date.observed_periods, len(ytd_vals))

    def test_invalid_requests_fail_closed(self) -> None:
        rows = month_series(YEAR_2024)
        gap = rows[:3] + rows[4:]
        cases = {
            "period_gap_unmarked": {"series": gap},
            "series_required": {"series": []},
            "series_outside_coverage": {"series": rows, "start": date(2024, 3, 1)},
            "as_of_outside_coverage": {"series": rows, "as_of": date(2025, 1, 1)},
            "coverage_invalid": {"series": rows, "start": date(2025, 1, 1), "end": date(2024, 1, 1)},
            "entry_malformed": {"series": [(date(2024, 1, 28), D("0.1"), 1)]},
            "period_must_be_a_date": {"series": [(datetime(2024, 1, 28), D("0.1"))]},
            "periods_must_strictly_increase": {"series": [(date(2024, 2, 28), D("0.1")), (date(2024, 1, 28), D("0.1"))]},
            "return_invalid": {"series": [(date(2024, 1, 28), D("-1"))]},
            "return_precision_unsupported": {"series": [(date(2024, 1, 28), D("0.1234567890123456789"))]},
        }
        for code, kw in cases.items():
            args = {"series": rows, **kw}
            with self.assertRaises(CalendarAnalyticsError, msg=code) as ctx:
                run(**args)
            self.assertEqual(str(ctx.exception), code)
        for value in (1.0, True, D("NaN"), D("1000.1")):
            with self.assertRaises(CalendarAnalyticsError):
                run([(date(2024, 1, 28), value)])  # type: ignore[list-item]
        with self.assertRaises(CalendarAnalyticsError):
            compute_calendar_analytics_v1(rows, valuation_frequency="MONTHLY", coverage_start=date(2024, 1, 1),  # type: ignore[arg-type]
                                          coverage_end=date(2024, 12, 31), as_of=date(2024, 6, 30))
        with self.assertRaises(CalendarAnalyticsError):
            run(rows, as_of="2024-06-30")  # type: ignore[arg-type]
        with mock.patch("trade_platform.calendar_analytics_v1._MAX_OBSERVATIONS", 5), self.assertRaises(CalendarAnalyticsError) as ctx:
            run(rows)
        self.assertEqual(str(ctx.exception), "series_too_long")
        with mock.patch("trade_platform.calendar_analytics_v1._MAX_YEARS", 1), self.assertRaises(CalendarAnalyticsError) as ctx:
            run(month_series(YEAR_2024[:2], year=2023, first_month=12), start=date(2023, 1, 1), end=date(2024, 12, 31))
        self.assertEqual(str(ctx.exception), "coverage_too_long")
        with self.assertRaises(CalendarAnalyticsError) as ctx:
            run([(date(2024, 1, 1) + timedelta(days=i), D("1000")) for i in range(20)], freq=DAILY, as_of=date(2024, 1, 31))
        self.assertEqual(str(ctx.exception), "arithmetic_invalid")

    def test_coverage_boundaries_are_inclusive_and_enforced(self) -> None:
        rows = month_series(YEAR_2024)
        edge = run(rows, as_of=date(2024, 12, 31))
        self.assertEqual((edge.year_to_date.value, edge.year_to_date.status), (edge.annual[0].value, StatusV1.COMPLETE))
        self.assertEqual(run(rows, as_of=date(2024, 1, 1)).year_to_date.status, StatusV1.UNAVAILABLE)
        with self.assertRaises(CalendarAnalyticsError) as ctx:
            run(rows, end=date(2024, 11, 30))
        self.assertEqual(str(ctx.exception), "series_outside_coverage")
        tight = run([(date(2024, 1, 1), D("0.1")), (date(2024, 1, 31), D("0.1"))], freq=DAILY, end=date(2024, 1, 31), as_of=date(2024, 1, 31))
        self.assertEqual(tight.monthly[0].status, StatusV1.COMPLETE)
        self.assertEqual(len(tight.heatmap[0].cells), 12)
        self.assertEqual([c is None for c in tight.heatmap[0].cells], [False] + [True] * 11)

    def test_single_day_coverage_edges_keep_their_buckets(self) -> None:
        r = run([(date(2024, 1, 31), D("0.1")), (date(2024, 3, 1), D("0.2"))], freq=DAILY,
                start=date(2024, 1, 31), end=date(2024, 3, 1), as_of=date(2024, 3, 1))
        self.assertEqual([b.label for b in r.monthly], ["2024-01", "2024-02", "2024-03"])
        self.assertEqual((r.monthly[0].status, r.monthly[2].status), (StatusV1.PARTIAL, StatusV1.PARTIAL))

    def test_daily_buckets_spanning_an_empty_month_are_never_complete(self) -> None:
        feb_mar = run([(date(2024, 2, 5), D("0.01")), (date(2024, 3, 5), D("0.02"))], freq=DAILY,
                      end=date(2024, 3, 31), as_of=date(2024, 3, 31))
        q1 = feb_mar.quarterly[0]
        self.assertEqual((q1.status, q1.reasons), (StatusV1.PARTIAL, (ReasonV1.MONTHS_WITHOUT_OBSERVATIONS,)))
        self.assertEqual(feb_mar.monthly[0].status, StatusV1.UNAVAILABLE)  # January has no evidence
        self.assertEqual(feb_mar.year_to_date.status, StatusV1.PARTIAL)
        self.assertEqual(feb_mar.year_to_date.reasons, (ReasonV1.MONTHS_WITHOUT_OBSERVATIONS,))
        fifth = [(date(2024, m, 5), D("0.01")) for m in range(2, 13)]
        annual = run(fifth, freq=DAILY, as_of=date(2024, 12, 31)).annual[0]
        self.assertEqual((annual.status, annual.reasons), (StatusV1.PARTIAL, (ReasonV1.MONTHS_WITHOUT_OBSERVATIONS,)))
        full = [(date(2024, m, 5), D("0.01")) for m in range(1, 13)]
        ok = run(full, freq=DAILY, as_of=date(2024, 12, 31))
        self.assertEqual((ok.annual[0].status, ok.year_to_date.status), (StatusV1.COMPLETE, StatusV1.COMPLETE))
        self.assertTrue(all(q.status is StatusV1.COMPLETE for q in ok.quarterly))
        # months wholly outside the declared coverage do not count against the bucket
        inner = run([(date(2024, 3, 5), D("0.01")), (date(2024, 4, 5), D("0.02"))], freq=DAILY,
                    start=date(2024, 3, 1), end=date(2024, 4, 30), as_of=date(2024, 4, 30))
        self.assertEqual([q.status for q in inner.quarterly], [StatusV1.PARTIAL, StatusV1.PARTIAL])
        self.assertEqual(inner.quarterly[0].reasons, (ReasonV1.PERIOD_STARTS_BEFORE_COVERAGE,))
        self.assertEqual(inner.year_to_date.reasons, (ReasonV1.PERIOD_STARTS_BEFORE_COVERAGE,))

    def test_ytd_month_evidence_ignores_entries_after_as_of(self) -> None:
        rows = [(date(2024, 1, 5), D("0.01")), (date(2024, 2, 20), D("0.02"))]
        r = run(rows, freq=DAILY, end=date(2024, 2, 29), as_of=date(2024, 2, 10))
        self.assertEqual((r.year_to_date.value, r.year_to_date.observed_periods), (D("0.01"), 1))
        self.assertEqual((r.year_to_date.status, r.year_to_date.reasons),
                         (StatusV1.PARTIAL, (ReasonV1.MONTHS_WITHOUT_OBSERVATIONS,)))

    def test_remaining_boundaries(self) -> None:
        early = run(month_series(YEAR_2024[:10]), end=date(2024, 11, 30))
        self.assertEqual(early.quarterly[3].expected_periods, 2)  # Oct, Nov inside coverage
        with self.assertRaises(CalendarAnalyticsError) as ctx:
            run([(date(2024, 1, 5), D("0.1")), (date(2024, 1, 5), D("0.1"))], freq=DAILY)
        self.assertEqual(str(ctx.exception), "periods_must_strictly_increase")
        with self.assertRaises(CalendarAnalyticsError) as ctx:
            run(month_series(YEAR_2024), start=date(2024, 1, 1), as_of=date(2023, 12, 31))
        self.assertEqual(str(ctx.exception), "as_of_outside_coverage")
        one = run([(date(2024, 5, 6), D("0.1"))], freq=DAILY, start=date(2024, 5, 6), end=date(2024, 5, 6),
                  as_of=date(2024, 5, 6))
        self.assertEqual(one.observations, 1)
        with mock.patch("trade_platform.calendar_analytics_v1._MAX_OBSERVATIONS", 5):
            run([(date(2024, 1, 1) + timedelta(days=i), D("0.01")) for i in range(5)], freq=DAILY, as_of=date(2024, 1, 5))

        class Sub(Decimal):
            pass

        with self.assertRaises(CalendarAnalyticsError):
            run([(date(2024, 1, 28), Sub("0.1"))])

    def test_hash_binds_inputs_and_ignores_context_and_signed_zero(self) -> None:
        rows = month_series(YEAR_2024)
        ref = run(rows)
        self.assertNotEqual(ref.result_hash, run(rows, as_of=date(2024, 7, 31)).result_hash)
        self.assertNotEqual(ref.input_hash, run(rows, as_of=date(2024, 7, 31)).input_hash)
        self.assertNotEqual(ref.input_hash, run(rows, start=date(2023, 12, 1)).input_hash)
        self.assertNotEqual(ref.input_hash, run(rows, end=date(2025, 1, 31)).input_hash)
        self.assertEqual(run(month_series(["0", "0.1"])).input_hash, run(month_series(["-0", "0.1"])).input_hash)
        self.assertEqual(ref.result_hash[:8], "4a2e0b37")
        saved = decimal.getcontext().copy()
        try:
            decimal.getcontext().prec = 5
            other = run(rows)
        finally:
            decimal.setcontext(saved)
        self.assertEqual(ref.result_hash, other.result_hash)


if __name__ == "__main__":
    unittest.main()
