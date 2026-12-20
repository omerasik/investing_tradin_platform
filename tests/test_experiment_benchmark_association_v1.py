"""Benchmark association + benchmark-relative performance section: fail-closed alignment and independent oracles.

Every exposed benchmark figure is reproduced here from the raw closes with exact rational arithmetic
(``fractions.Fraction``; square roots by integer square root to 40 digits) and no call into
``benchmark_analytics_v1``, ``compound_series_v1`` or the view module.
"""

import itertools
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal as D
from fractions import Fraction
from math import isqrt
from uuid import UUID, uuid4

from tests.test_backtest_equity_drawdown_v1 import evidence
from tests.test_backtest_trade_ledger_v1 import TIMES
from trade_platform import performance_analytics_view_v1 as module
from trade_platform.backtest_equity_drawdown_v1 import PersistedVectorResultV1
from trade_platform.experiment_benchmark_association_v1 import (
    BenchmarkAssociationError,
    BenchmarkAssociationV1,
    BenchmarkInputV1,
    BenchmarkObservationV1,
    PostgresBenchmarkAssociationStoreV1,
    align_benchmark_returns_v1,
)
from trade_platform.performance_analytics_view_v1 import build_performance_view_v1

ASSUME = {"window_length": 3, "periods_per_year": 365, "risk_free_per_period": "0.0001"}
BENCH_CLOSES = ("50", "50.5", "50.25", "51.75", "51", "51.4", "50.9", "52.2", "52.0", "51.1", "52.6", "53.4")
EXPERIMENT = UUID("11111111-1111-1111-1111-111111111111")
DATASET = UUID("22222222-2222-2222-2222-222222222222")
QUANTUM = Fraction(1, 10**8)


def association(**overrides) -> BenchmarkAssociationV1:
    fields = {"experiment_id": EXPERIMENT, "benchmark_dataset_version_id": DATASET,
              "benchmark_instrument_id": "synthetic:BENCH", "benchmark_label": "Synthetic benchmark", "currency": "USD"}
    return BenchmarkAssociationV1(**{**fields, **overrides})


def observations(closes=BENCH_CLOSES, times=TIMES, interval="1d", status="RAW"):
    return tuple(BenchmarkObservationV1(t, c, interval, status, 0) for t, c in zip(times, closes, strict=True))


def bench_input(**overrides) -> BenchmarkInputV1:
    fields = {"association": association(), "identity_reason": None, "benchmark_quote_currency": "USD",
              "strategy_quote_currency": "USD", "observations": observations()}
    return BenchmarkInputV1(**{**fields, **overrides})


def view(benchmark=None, times=TIMES, **assume):
    ledger, _, payload, ev = evidence()
    vector = PersistedVectorResultV1.from_wire(payload)
    return build_performance_view_v1(evidence=ev, ledger=ledger, vector=vector, observed_bar_times=times,
                                     benchmark_input=benchmark, **{**ASSUME, **assume}), vector


def fsqrt(value: Fraction, digits: int = 40) -> Fraction:
    scale = 10**digits
    return Fraction(isqrt(value.numerator * scale * scale // value.denominator), scale)


def mean(values) -> Fraction:
    return sum(values, Fraction(0)) / len(values)


def pvar(values) -> Fraction:
    center = mean(values)
    return sum(((v - center) ** 2 for v in values), Fraction(0)) / len(values)


def pcov(xs, ys) -> Fraction:
    mx, my = mean(xs), mean(ys)
    return sum(((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)), Fraction(0)) / len(xs)


def oracle(strategy, closes, ppy):
    """Every benchmark figure straight from the definitions, from the raw closes."""
    bench = [Fraction(D(b)) / Fraction(D(a)) - 1 for a, b in itertools.pairwise(closes)]
    port = [Fraction(x) for x in strategy]
    active = [p - b for p, b in zip(port, bench, strict=True)]
    beta = pcov(port, bench) / pvar(bench)
    out = {
        "tracking_error": fsqrt(pvar(active)) * fsqrt(Fraction(ppy)),
        "information_ratio": mean(active) / fsqrt(pvar(active)) * fsqrt(Fraction(ppy)),
        "beta": beta,
        "correlation": pcov(port, bench) / (fsqrt(pvar(port)) * fsqrt(pvar(bench))),
        "alpha_annualized": (mean(port) - beta * mean(bench)) * ppy,
        "mean_active_return_annualized": mean(active) * ppy,
    }
    up = [i for i, b in enumerate(bench) if b > 0]
    down = [i for i, b in enumerate(bench) if b < 0]
    out["up_capture"] = mean([port[i] for i in up]) / mean([bench[i] for i in up])
    out["down_capture"] = mean([port[i] for i in down]) / mean([bench[i] for i in down])
    growth_p = growth_b = Fraction(1)
    curve_p, curve_b = [growth_p], [growth_b]
    for p, b in zip(port, bench, strict=True):
        growth_p *= 1 + p
        growth_b *= 1 + b
        curve_p.append(growth_p)
        curve_b.append(growth_b)
    out["strategy_total_return"] = growth_p - 1
    out["benchmark_total_return"] = growth_b - 1
    out["excess_total_return"] = growth_p - growth_b
    return out, curve_p, curve_b


class IndependentReferenceCalculations(unittest.TestCase):
    def test_every_exposed_metric_and_the_chart_match_exact_rational_oracles(self) -> None:
        body, vector = view(bench_input())
        section = body["benchmark"]
        self.assertEqual(section["state"], "AVAILABLE", section.get("reason"))
        returns, _ = module._quantize(vector.period_returns)
        expected, curve_p, curve_b = oracle(returns, BENCH_CLOSES, 365)
        self.assertEqual(set(section["exposed_metrics"]), set(expected))
        self.assertEqual(sorted(section["metrics"]), section["exposed_metrics"])
        for name, value in expected.items():
            entry = section["metrics"][name]
            self.assertIsNone(entry["reason"], name)
            self.assertLessEqual(abs(Fraction(D(entry["value"])) - value), QUANTUM, name)
        points = section["chart"]["points"]
        self.assertEqual(len(points), len(BENCH_CLOSES))
        for index, point in enumerate(points):
            self.assertEqual(point["bar_index"], index)
            self.assertEqual(point["time"], TIMES[index].isoformat().replace("+00:00", "Z"))
            self.assertLessEqual(abs(Fraction(D(point["strategy"])) - curve_p[index]), Fraction(1, 10**11))
            self.assertLessEqual(abs(Fraction(D(point["benchmark"])) - curve_b[index]), Fraction(1, 10**11))
        self.assertEqual(points[0]["strategy"], points[0]["benchmark"])
        self.assertEqual(D(points[0]["strategy"]), D(1))

    def test_first_strategy_return_pairs_with_the_return_of_the_same_instant_not_the_first_benchmark_value(self) -> None:
        body, _ = view(bench_input())
        verification = body["benchmark"]["verification"]
        self.assertEqual(verification["first_return_date"], TIMES[1].date().isoformat())
        self.assertEqual(verification["aligned_periods"], len(TIMES) - 1)
        self.assertEqual(verification["aligned_observations"], len(TIMES))
        self.assertEqual(verification["alignment"], "EXACT_TIMESTAMP_MATCH_NO_FILL")
        self.assertEqual(verification["currency_source"], "INSTRUMENT_MASTER_QUOTE_CURRENCY")

    def test_the_section_is_deterministic_and_changes_with_any_input(self) -> None:
        first, _ = view(bench_input())
        second, _ = view(bench_input())
        self.assertEqual(first["content_hash"], second["content_hash"])
        other, _ = view(bench_input(observations=observations(closes=BENCH_CLOSES[:-1] + ("53.5",))))
        self.assertNotEqual(first["content_hash"], other["content_hash"])
        self.assertNotEqual(first["benchmark"]["relative"]["input_hash"], other["benchmark"]["relative"]["input_hash"])

    def test_missing_periods_per_year_keeps_totals_but_makes_relative_statistics_unavailable(self) -> None:
        body, vector = view(bench_input(), periods_per_year=None)
        section = body["benchmark"]
        self.assertEqual(section["relative"], {"state": "UNAVAILABLE", "reason": "ASSUMPTIONS_NOT_SUPPLIED:periods_per_year"})
        self.assertEqual(set(section["exposed_metrics"]),
                         {"strategy_total_return", "benchmark_total_return", "excess_total_return"})
        returns, _ = module._quantize(vector.period_returns)
        expected, _, _ = oracle(returns, BENCH_CLOSES, 365)
        self.assertLessEqual(abs(Fraction(D(section["metrics"]["excess_total_return"]["value"]))
                                 - expected["excess_total_return"]), QUANTUM)

    def test_zero_benchmark_variance_reports_a_reason_instead_of_a_number(self) -> None:
        flat = tuple("50" for _ in BENCH_CLOSES)
        body, _ = view(bench_input(observations=observations(closes=flat)))
        metrics = body["benchmark"]["metrics"]
        self.assertEqual(metrics["beta"], {"value": None, "unit": "ratio", "reason": "ZERO_VARIANCE_BENCHMARK"})
        self.assertEqual(metrics["up_capture"]["reason"], "NO_UP_PERIODS")
        self.assertEqual(metrics["down_capture"]["reason"], "NO_DOWN_PERIODS")


class FailClosedAlignment(unittest.TestCase):
    def refused(self, reason: str, benchmark: BenchmarkInputV1, times=TIMES) -> dict:
        body, _ = view(benchmark, times=times)
        section = body["benchmark"]
        self.assertEqual(section["state"], "UNAVAILABLE", section)
        self.assertEqual(section["reason"], reason)
        self.assertEqual(section["exposed_metrics"], [])
        self.assertNotIn("metrics", section)
        self.assertNotIn("chart", section)
        self.assertEqual(section["association"]["source"], "OPERATOR_DECLARED_ASSOCIATION")
        self.assertEqual(body["sections"]["benchmark"], "UNAVAILABLE")
        return section

    def test_no_association_keeps_the_legacy_unavailable_section_and_section_map(self) -> None:
        body, _ = view(None)
        self.assertEqual(body["benchmark"], {"state": "UNAVAILABLE", "reason": module.NO_BENCHMARK_REASON_V1,
                                             "exposed_metrics": []})
        self.assertEqual(set(body["sections"]), {"drawdown", "rolling", "calendar"})
        self.assertIn("No benchmark is persisted, so no benchmark-relative metric is computed.", body["assumptions"])

    def test_currency_mismatch_or_unknown_currency_is_refused(self) -> None:
        self.refused("BENCHMARK_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY",
                     bench_input(benchmark_quote_currency="EUR"))
        self.refused("BENCHMARK_INSTRUMENT_NOT_IN_THE_INSTRUMENT_MASTER", bench_input(benchmark_quote_currency=None))
        self.refused("STRATEGY_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY", bench_input(strategy_quote_currency="EUR"))
        self.refused("STRATEGY_INSTRUMENT_NOT_IN_THE_INSTRUMENT_MASTER", bench_input(strategy_quote_currency=None))

    def test_unverified_benchmark_dataset_identity_is_refused(self) -> None:
        self.refused("BENCHMARK_DATASET_NOT_SEALED", bench_input(identity_reason="BENCHMARK_DATASET_NOT_SEALED"))

    def test_missing_extra_shifted_or_duplicated_bars_are_refused(self) -> None:
        self.refused("NO_SEALED_BENCHMARK_OBSERVATIONS", bench_input(observations=()))
        self.refused("BENCHMARK_BAR_COUNT_DIFFERS_FROM_THE_EXPERIMENT", bench_input(observations=observations()[1:]))
        extra = observations() + (BenchmarkObservationV1(TIMES[-1] + timedelta(days=1), "54", "1d", "RAW", 0),)
        self.refused("BENCHMARK_BAR_COUNT_DIFFERS_FROM_THE_EXPERIMENT", bench_input(observations=extra))
        shifted_one_bar = observations(times=[t + timedelta(days=1) for t in TIMES])
        self.refused("BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT", bench_input(observations=shifted_one_bar))
        shifted_hours = observations(times=[t + timedelta(hours=1) for t in TIMES])
        self.refused("BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT", bench_input(observations=shifted_hours))
        gap = list(TIMES)
        gap[5] = gap[5] + timedelta(hours=12)  # one interior bar displaced; count and endpoints still agree
        self.refused("BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT", bench_input(observations=observations(times=gap)))
        duplicated = list(observations())
        duplicated[6] = replace(duplicated[6], event_at=duplicated[5].event_at)
        self.refused("BENCHMARK_BAR_TIMES_DUPLICATED_OR_REVISED_OR_NOT_INCREASING", bench_input(observations=tuple(duplicated)))
        reordered = list(observations())
        reordered[3], reordered[4] = reordered[4], reordered[3]
        self.refused("BENCHMARK_BAR_TIMES_DUPLICATED_OR_REVISED_OR_NOT_INCREASING", bench_input(observations=tuple(reordered)))

    def test_valuation_convention_interval_adjustment_and_close_checks(self) -> None:
        self.refused("BENCHMARK_OBSERVATION_INTERVAL_NOT_DAILY", bench_input(observations=observations(interval="1m")))
        self.refused("BENCHMARK_ADJUSTMENT_STATUS_MIXED_OR_LATEST_ADJUSTED",
                     bench_input(observations=observations(status="LATEST_ADJUSTED")))
        mixed = list(observations())
        mixed[2] = replace(mixed[2], adjustment_status="AS_REPORTED")
        self.refused("BENCHMARK_ADJUSTMENT_STATUS_MIXED_OR_LATEST_ADJUSTED", bench_input(observations=tuple(mixed)))
        for bad in (None, "0", "-1", "NaN", "abc"):
            closes = list(BENCH_CLOSES)
            closes[4] = bad
            self.refused("BENCHMARK_CLOSE_MISSING_OR_NOT_POSITIVE", bench_input(observations=observations(closes=tuple(closes))))

    def test_an_unverified_experiment_time_mapping_never_reaches_the_benchmark(self) -> None:
        body, _ = view(bench_input(), times=[])
        self.assertEqual(body["benchmark"]["state"], "UNAVAILABLE")
        self.assertTrue(body["benchmark"]["reason"].startswith("BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:"))
        weekly = [TIMES[0] + timedelta(days=7 * i) for i in range(len(TIMES))]
        # a non-daily grid cannot even be recovered against this ledger; the section follows the mapping
        body, _ = view(bench_input(observations=observations(times=weekly)), times=weekly)
        self.assertEqual(body["benchmark"]["state"], "UNAVAILABLE")
        self.assertTrue(body["benchmark"]["reason"].startswith("BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:"))

    def test_alignment_function_refuses_a_return_count_that_differs_from_the_strategy_periods(self) -> None:
        aligned, reason = align_benchmark_returns_v1(bench_input(), TIMES, [t.date() for t in TIMES[2:]])
        self.assertIsNone(aligned)
        self.assertEqual(reason, "BENCHMARK_RETURN_COUNT_DIFFERS_FROM_THE_STRATEGY_PERIOD_COUNT")


class AssociationValueObject(unittest.TestCase):
    def test_identity_is_content_addressed_and_stable(self) -> None:
        first, second = association(), association()
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertEqual(first.association_id, second.association_id)
        self.assertRegex(first.content_hash, r"^[0-9a-f]{64}$")
        for change in ({"benchmark_label": "Other"}, {"currency": "EUR"}, {"benchmark_instrument_id": "x"},
                       {"benchmark_dataset_version_id": uuid4()}, {"experiment_id": uuid4()}):
            self.assertNotEqual(association(**change).content_hash, first.content_hash, change)

    def test_malformed_declarations_are_refused(self) -> None:
        for change in ({"currency": "usd"}, {"currency": "US"}, {"currency": "USDT"}, {"currency": ""},
                       {"benchmark_label": ""}, {"benchmark_label": " padded "}, {"benchmark_label": "x" * 121},
                       {"benchmark_instrument_id": " "}, {"return_convention": "LOG_RETURN"},
                       {"valuation_frequency": "WEEKLY"}, {"alignment": "FORWARD_FILL"},
                       {"experiment_id": str(EXPERIMENT)}, {"benchmark_dataset_version_id": "x"}):
            with self.assertRaises(BenchmarkAssociationError, msg=str(change)):
                association(**change)

    def test_the_store_is_the_only_writer_and_demands_an_aware_timestamp(self) -> None:
        store = PostgresBenchmarkAssociationStoreV1(database=None)
        with self.assertRaises(BenchmarkAssociationError) as raised:
            store.associate(association(), created_at=datetime(2026, 1, 1))
        self.assertEqual(str(raised.exception), "created_at_must_be_timezone_aware")


if __name__ == "__main__":
    unittest.main()
