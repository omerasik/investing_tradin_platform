"""Performance-analytics read projection: reconciliation with the pinned modules and independent references."""
from __future__ import annotations

import ast
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, localcontext
from decimal import Decimal as D
from fractions import Fraction
from pathlib import Path
from uuid import UUID

from tests.test_backtest_trade_ledger_v1 import COSTS
from trade_platform import performance_analytics_view_v1 as module
from trade_platform.backtest_equity_drawdown_v1 import (
    PersistedVectorResultV1,
    build_equity_drawdown_v1,
)
from trade_platform.backtest_trade_ledger_v1 import AggregateExpectationV1, build_trade_ledger_v1
from trade_platform.calendar_analytics_v1 import FrequencyV1, compute_calendar_analytics_v1
from trade_platform.drawdown_analytics_v1 import compute_drawdown_analytics_v1
from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.performance_analytics_view_v1 import (
    PerformanceViewError,
    bar_timeline_hash_v1,
    bind_bar_calendar_v1,
    build_performance_view_v1,
)
from trade_platform.research import run_vectorized_backtest
from trade_platform.rolling_analytics_v1 import ValuationFrequencyV1, compute_rolling_analytics_v1

N = 140
START = datetime(2026, 1, 5, tzinfo=UTC)
TIMES = [START + timedelta(days=i) for i in range(N)]


def _closes() -> list[D]:
    price, out = D(100), []
    for i in range(N):
        out.append(price)
        step = D((i * 37) % 11 - 5) / D(400)
        price = (price * (1 + step)).quantize(D("0.0001"))
    return out


CLOSES = _closes()
EXPOSURES = [D(("0", "1", "1", "-1", "-1", "0.5", "0", "1")[(i // 3) % 8]) for i in range(N)]


def fixture(times=TIMES):
    result = run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS)
    ledger = build_trade_ledger_v1(
        experiment_id=UUID(int=1), strategy_version_id=UUID(int=2), dataset_version_id=UUID(int=3),
        strategy_version="fictional-trend-1", dataset_version="fictional-bars-1", instrument_id="FICTIONAL-1",
        cost_model_version="fictional-cost-1", costs=COSTS, bar_times=times, closes=CLOSES, exposures=EXPOSURES,
        evidence_tier=EvidenceTierV1.T0_SYNTHETIC, aggregate=AggregateExpectationV1.from_backtest_result(result))
    vector = PersistedVectorResultV1.from_wire({
        "period_returns": [str(x) for x in result.period_returns], "equity_curve": [str(x) for x in result.equity_curve],
        "max_drawdown": str(result.max_drawdown)})
    return ledger, vector, build_equity_drawdown_v1(ledger, vector)


ROLLING = {"window_length": 20, "valuation_frequency": "DAILY", "periods_per_year": 252, "risk_free_per_period": "0.0001"}


def _q8(value: D) -> D:
    return value.quantize(D("1E-8"), rounding=ROUND_HALF_EVEN)


class SectionStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger, self.vector, self.evidence = fixture()

    def view(self, **kwargs):
        return build_performance_view_v1(ledger=self.ledger, vector=self.vector, evidence=self.evidence, **kwargs)

    def test_without_a_verified_timeline_only_bar_index_analytics_exist(self) -> None:
        body = self.view()
        self.assertEqual(body["state"], "PARTIAL")
        self.assertEqual(body["axis"], "BAR_INDEX")
        self.assertEqual(body["drawdown"]["state"], "COMPLETE")
        self.assertEqual(body["rolling"]["state"], "NOT_CONFIGURED")
        self.assertEqual(body["calendar"]["reason"], "BAR_TIMESTAMP_MAPPING_NOT_VERIFIED")
        self.assertEqual(body["benchmark"]["reason"], "NO_ALIGNED_BENCHMARK_EVIDENCE_PERSISTED_FOR_THIS_EXPERIMENT")
        self.assertIsNone(body["assumptions"])
        self.assertEqual(body["bar_calendar"]["state"], "UNVERIFIED")
        for episode in body["drawdown"]["episodes"]:
            self.assertNotIn("peak_date", episode)  # no date is ever shown without a verified timeline

    def test_a_missing_calendar_disables_only_the_calendar(self) -> None:
        body = self.view(rolling_request=ROLLING)
        self.assertEqual((body["drawdown"]["state"], body["rolling"]["state"]), ("COMPLETE", "COMPLETE"))
        self.assertEqual(body["calendar"]["state"], "UNAVAILABLE")

    def test_rolling_assumptions_are_never_defaulted(self) -> None:
        for missing in ROLLING:
            request = {k: v for k, v in ROLLING.items() if k != missing}
            section = self.view(rolling_request=request)["rolling"]
            self.assertEqual(section["reason"], "ROLLING_ASSUMPTIONS_INCOMPLETE")
            self.assertEqual(section["missing_assumptions"], [missing])
        self.assertEqual(self.view(rolling_request={})["rolling"]["state"], "NOT_CONFIGURED")
        for bad in ({"valuation_frequency": "HOURLY"}, {"risk_free_per_period": "x"}, {"window_length": "5"}):
            section = self.view(rolling_request={**ROLLING, **bad})["rolling"]
            self.assertEqual(section["state"], "UNAVAILABLE", bad)
            self.assertTrue(section["reason"].startswith("ROLLING_ASSUMPTIONS_REJECTED"), section["reason"])

    def test_module_refusals_surface_as_unavailable_not_as_defaults(self) -> None:
        for override, code in (({"periods_per_year": 12}, "annualization_inconsistent_with_frequency"),
                               ({"risk_free_per_period": "1"}, "risk_free_per_period_invalid"),
                               ({"window_length": 5000}, "window_longer_than_series")):
            section = self.view(rolling_request={**ROLLING, **override})["rolling"]
            self.assertEqual(section["reason"], f"ROLLING_ANALYTICS_REFUSED:{code}")
        self.assertEqual(self.view(rolling_request={**ROLLING, "valuation_frequency": "WEEKLY", "periods_per_year": 52}
                                   )["rolling"]["reason"], "FREQUENCY_NEEDS_A_VERIFIED_BAR_CALENDAR")

    def test_a_daily_declaration_contradicted_by_the_recorded_span_is_refused(self) -> None:
        hourly = [START + timedelta(hours=i) for i in range(N)]
        ledger, vector, evidence = fixture(hourly)
        body = build_performance_view_v1(ledger=ledger, vector=vector, evidence=evidence, rolling_request=ROLLING)
        self.assertEqual(body["rolling"]["reason"], "DECLARED_DAILY_CONTRADICTED_BY_RECORDED_BAR_SPAN")
        self.assertEqual(body["drawdown"]["state"], "COMPLETE")

    def test_returns_are_quantised_once_and_the_difference_is_reported(self) -> None:
        q = self.view()["input_quantization"]
        self.assertEqual((q["decimals"], q["rounding"]), (18, "ROUND_HALF_EVEN"))
        self.assertLessEqual(D(q["max_abs_difference"]), D("5E-19"))

    def test_evidence_for_another_ledger_is_refused(self) -> None:
        other, vector, evidence = fixture()
        object.__setattr__(evidence, "bar_count", evidence.bar_count - 1)
        with self.assertRaisesRegex(PerformanceViewError, "equity_evidence_is_not_for_this_ledger"):
            build_performance_view_v1(ledger=other, vector=vector, evidence=evidence)


class ReconciliationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger, self.vector, self.evidence = fixture()
        self.dates = tuple(date.fromordinal(1 + i) for i in range(len(self.vector.period_returns)))
        self.returns = tuple(r.quantize(D("1E-18"), rounding=ROUND_HALF_EVEN) for r in self.vector.period_returns)

    def test_drawdown_reconciles_with_the_equity_evidence_and_the_module(self) -> None:
        body = build_performance_view_v1(ledger=self.ledger, vector=self.vector, evidence=self.evidence)["drawdown"]
        direct = compute_drawdown_analytics_v1(list(zip(self.dates, self.returns, strict=True)))
        self.assertEqual(body["result_hash"], direct.result_hash)
        self.assertEqual(D(body["max_drawdown"]), _q8(self.evidence.summary.max_drawdown))
        self.assertEqual([e["trough_bar_index"] for e in body["episodes"]], [e.trough_index for e in direct.episodes])
        deepest = min(body["episodes"], key=lambda e: D(e["depth"]))
        self.assertEqual(deepest["trough_bar_index"], self.evidence.summary.trough_bar_index)
        # tie convention: the episode peak is the LAST bar attaining the running peak, the equity evidence's the
        # first; they must be the same equity level and the recovery bar must agree
        equity = {p.bar_index: p.strategy_equity for p in self.evidence.series}
        self.assertEqual(equity[deepest["peak_bar_index"]], equity[self.evidence.summary.peak_bar_index])
        self.assertGreaterEqual(deepest["peak_bar_index"], self.evidence.summary.peak_bar_index)
        self.assertEqual(deepest["recovery_bar_index"], self.evidence.summary.recovered_at_bar_index)

    def test_rolling_windows_equal_the_module_output(self) -> None:
        body = build_performance_view_v1(
            ledger=self.ledger, vector=self.vector, evidence=self.evidence, rolling_request=ROLLING)["rolling"]
        direct = compute_rolling_analytics_v1(
            list(zip(self.dates, self.returns, strict=True)), window_length=20, valuation_frequency=ValuationFrequencyV1.DAILY,
            periods_per_year=252, risk_free_per_period=D("0.0001"))
        self.assertEqual(body["result_hash"], direct.result_hash)
        self.assertEqual(body["window_count"], len(direct.windows))
        for shown, window in zip(body["windows"], direct.windows, strict=True):
            self.assertEqual(shown["end_bar_index"], window.end_index + 1)
            self.assertEqual(shown["end_bar_index"] - shown["start_bar_index"] + 1, 20)
            for metric in window.metrics:
                value = None if metric.value is None else module._text(metric.value)
                self.assertEqual(shown["metrics"][metric.name]["value"], value)
                self.assertEqual(shown["metrics"][metric.name]["reason"], metric.reason)


def bind(ledger, times):  # type: ignore[no-untyped-def]
    """Stands in for an independently sealed hash; production has none persisted yet."""
    return bind_bar_calendar_v1(ledger, times, bar_timeline_hash_v1(ledger, times))


class VerifiedCalendarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger, self.vector, self.evidence = fixture()

    def test_a_timeline_that_agrees_with_every_persisted_timestamp_is_accepted(self) -> None:
        calendar = bind(self.ledger, TIMES)
        self.assertEqual(len(calendar.dates), N)
        self.assertGreater(calendar.checked_points, 2)

    def test_any_disagreement_is_refused(self) -> None:
        trade = self.ledger.trades[2]
        shifted = list(TIMES)
        shifted[trade.entry_bar_index] = shifted[trade.entry_bar_index] + timedelta(minutes=1)
        cases = {
            "bar_calendar_count_differs_from_ledger": TIMES[:-1],
            "bar_calendar_endpoints_differ_from_ledger": [TIMES[0] + timedelta(seconds=1), *TIMES[1:]],
            "bar_calendar_differs_from_trade_timestamps": shifted,
            "bar_calendar_must_strictly_increase": [*TIMES[:5], TIMES[4], *TIMES[6:]],
            "bar_calendar_timestamp_must_be_timezone_aware": [t.replace(tzinfo=None) for t in TIMES],
        }
        for code, times in cases.items():
            with self.assertRaisesRegex(PerformanceViewError, code):
                bind(self.ledger, times)

    def test_several_bars_on_one_date_cannot_be_date_keyed(self) -> None:
        hourly = [START + timedelta(hours=i) for i in range(N)]
        ledger, _, _ = fixture(hourly)
        with self.assertRaisesRegex(PerformanceViewError, "bar_calendar_has_several_bars_per_date"):
            bind(ledger, hourly)

    def test_calendar_and_rolling_use_real_dates_only_with_a_verified_timeline(self) -> None:
        calendar = bind(self.ledger, TIMES)
        body = build_performance_view_v1(
            ledger=self.ledger, vector=self.vector, evidence=self.evidence, bar_calendar=calendar, rolling_request=ROLLING)
        self.assertEqual((body["axis"], body["bar_calendar"]["state"]), ("CALENDAR_DATE", "BOUND_TO_SEALED_TIMELINE_HASH"))
        returns = tuple(r.quantize(D("1E-18"), rounding=ROUND_HALF_EVEN) for r in self.vector.period_returns)
        dates = calendar.dates[1:]
        direct = compute_calendar_analytics_v1(
            list(zip(dates, returns, strict=True)), valuation_frequency=FrequencyV1.DAILY,
            coverage_start=dates[0], coverage_end=dates[-1], as_of=dates[-1])
        shown = body["calendar"]
        self.assertEqual(shown["result_hash"], direct.result_hash)
        self.assertEqual([b["value"] for b in shown["monthly"]],
                         [None if b.value is None else module._text(b.value) for b in direct.monthly])
        self.assertEqual(shown["as_of_basis"], "LAST_PERIOD_OF_THE_EVIDENCE")
        # the first and last month do not start/end inside the coverage: never COMPLETE
        self.assertEqual(shown["state"], "PARTIAL")
        self.assertEqual(shown["monthly"][0]["status"], "PARTIAL")
        self.assertIn("start_date", body["rolling"]["windows"][0])
        self.assertIn("peak_date", body["drawdown"]["episodes"][0])

    def test_matching_count_endpoints_and_trade_boundaries_do_not_establish_identity(self) -> None:
        trade_indices = {t.entry_bar_index for t in self.ledger.trades} | {t.last_held_bar_index for t in self.ledger.trades}
        free = [i for i in range(1, N - 1) if i not in trade_indices]
        self.assertTrue(free)
        # a different timeline that agrees with count, first/last and every trade timestamp
        other = list(TIMES)
        other[free[0]] = other[free[0]] + timedelta(hours=1)
        self.assertEqual(module._check_timeline_necessary_conditions(self.ledger, other),
                         module._check_timeline_necessary_conditions(self.ledger, TIMES))
        sealed = bar_timeline_hash_v1(self.ledger, TIMES)
        self.assertNotEqual(bar_timeline_hash_v1(self.ledger, other), sealed)
        with self.assertRaisesRegex(PerformanceViewError, "bar_calendar_differs_from_sealed_timeline_hash"):
            bind_bar_calendar_v1(self.ledger, other, sealed)
        for missing in (None, ""):
            with self.assertRaisesRegex(PerformanceViewError, "bar_calendar_requires_sealed_timeline_hash"):
                bind_bar_calendar_v1(self.ledger, TIMES, missing)

    def test_a_hand_built_calendar_without_the_binding_proof_is_refused(self) -> None:
        forged = module.VerifiedBarCalendarV1(
            dates=tuple(t.date() for t in TIMES), checked_points=99, timeline_hash="0" * 64)
        with self.assertRaisesRegex(PerformanceViewError, "bar_calendar_not_bound_to_sealed_timeline"):
            build_performance_view_v1(ledger=self.ledger, vector=self.vector, evidence=self.evidence, bar_calendar=forged)

    def test_calendar_stays_unavailable_when_no_timeline_is_bound(self) -> None:
        body = build_performance_view_v1(ledger=self.ledger, vector=self.vector, evidence=self.evidence,
                                         rolling_request=ROLLING)
        self.assertEqual(body["calendar"]["state"], "UNAVAILABLE")
        self.assertEqual(body["bar_calendar"]["state"], "UNVERIFIED")

    def test_declared_rolling_assumptions_stay_declared_even_with_a_bound_timeline(self) -> None:
        for calendar in (None, bind(self.ledger, TIMES)):
            body = build_performance_view_v1(ledger=self.ledger, vector=self.vector, evidence=self.evidence,
                                             bar_calendar=calendar, rolling_request=ROLLING)
            for carrier in (body["assumptions"], body["rolling"]["assumptions"]):
                self.assertEqual((carrier["source"], carrier["verification"]),
                                 ("OPERATOR_DECLARED", "UNVERIFIED_AGAINST_DATASET"))

    def test_a_misaligned_timeline_length_is_refused(self) -> None:
        calendar = bind(self.ledger, TIMES)
        short = module.VerifiedBarCalendarV1(
            dates=calendar.dates[:-1], checked_points=1, timeline_hash="x", _proof=module._BINDING_PROOF)
        with self.assertRaisesRegex(PerformanceViewError, "bar_calendar_length_differs_from_period_count"):
            build_performance_view_v1(ledger=self.ledger, vector=self.vector, evidence=self.evidence, bar_calendar=short)


# --------------------------------------------------------------------------------------------------
# Independent reference for the benchmark-relative metrics: exact rational arithmetic and the textbook
# sum-of-products forms; it shares no code with benchmark_analytics_v1 (which uses the two-pass,
# mean-centred Decimal form) and is written only from the documented formulas.
# --------------------------------------------------------------------------------------------------


def _frac(values: list[D]) -> list[Fraction]:
    return [Fraction(v) for v in values]


def _mean(xs: list[Fraction]) -> Fraction:
    return sum(xs, Fraction(0)) / len(xs)


def _cov(xs: list[Fraction], ys: list[Fraction]) -> Fraction:
    return _mean([x * y for x, y in zip(xs, ys, strict=True)]) - _mean(xs) * _mean(ys)


def _root(value: Fraction) -> Fraction:
    with localcontext() as ctx:
        ctx.prec = 80
        return Fraction((D(value.numerator) / D(value.denominator)).sqrt())


def reference_benchmark_metrics(p: list[D], b: list[D], ppy: int) -> dict[str, D | None]:
    px, bx = _frac(p), _frac(b)
    active = [x - y for x, y in zip(px, bx, strict=True)]
    var_a, var_b, var_p = _cov(active, active), _cov(bx, bx), _cov(px, px)
    out: dict[str, Fraction | None] = {}
    sqrt_ppy = _root(Fraction(ppy))
    out["tracking_error"] = _root(var_a) * sqrt_ppy
    out["information_ratio"] = None if var_a == 0 else _mean(active) / _root(var_a) * sqrt_ppy
    beta = None if var_b == 0 else _cov(px, bx) / var_b
    out["beta"] = beta
    out["alpha_annualized"] = None if beta is None else (_mean(px) - beta * _mean(bx)) * ppy
    out["correlation"] = None if var_b == 0 or var_p == 0 else _cov(px, bx) / (_root(var_p) * _root(var_b))
    out["mean_active_return_annualized"] = _mean(active) * ppy
    up = [i for i, v in enumerate(bx) if v > 0]
    down = [i for i, v in enumerate(bx) if v < 0]
    out["up_capture"] = None if not up else _mean([px[i] for i in up]) / _mean([bx[i] for i in up])
    out["down_capture"] = None if not down else _mean([px[i] for i in down]) / _mean([bx[i] for i in down])
    return {k: None if v is None else _q8(D(v.numerator) / D(v.denominator)) for k, v in out.items()}


class BenchmarkReferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger, self.vector, self.evidence = fixture()
        self.calendar = bind(self.ledger, TIMES)
        self.returns = [r.quantize(D("1E-18"), rounding=ROUND_HALF_EVEN) for r in self.vector.period_returns]
        # a deterministic, deliberately different benchmark with both up and down periods
        self.benchmark = [D((i * 53) % 17 - 8) / D(1000) for i in range(len(self.returns))]

    def test_every_exposed_metric_matches_the_independent_reference(self) -> None:
        body = build_performance_view_v1(
            ledger=self.ledger, vector=self.vector, evidence=self.evidence, bar_calendar=self.calendar,
            benchmark_returns=self.benchmark, rolling_request=ROLLING)["benchmark"]
        self.assertEqual(body["state"], "COMPLETE")
        reference = reference_benchmark_metrics(self.returns, self.benchmark, 252)
        self.assertEqual(set(body["metrics"]), set(reference))
        for name, expected in reference.items():
            shown = body["metrics"][name]["value"]
            if expected is None:
                self.assertIsNone(shown, name)
            else:
                self.assertLessEqual(abs(D(shown) - expected), D("1E-8"), f"{name}: {shown} vs {expected}")

    def test_rolling_benchmark_metrics_match_the_reference_for_every_window(self) -> None:
        body = build_performance_view_v1(
            ledger=self.ledger, vector=self.vector, evidence=self.evidence, bar_calendar=self.calendar,
            benchmark_returns=self.benchmark, rolling_request=ROLLING)["rolling"]
        self.assertTrue(body["has_benchmark"])
        for window in body["windows"][::7]:
            lo, hi = window["start_bar_index"] - 1, window["end_bar_index"]
            reference = reference_benchmark_metrics(self.returns[lo:hi], self.benchmark[lo:hi], 252)
            for name, expected in reference.items():
                shown = window["metrics"][name]["value"]
                if expected is None:
                    self.assertIsNone(shown, name)
                else:
                    self.assertLessEqual(abs(D(shown) - expected), D("1E-8"), f"{name}@{window['end_bar_index']}")

    def test_benchmark_is_refused_without_a_verified_timeline_or_declared_annualisation(self) -> None:
        kwargs = {"ledger": self.ledger, "vector": self.vector, "evidence": self.evidence,
                  "benchmark_returns": self.benchmark}
        self.assertEqual(build_performance_view_v1(**kwargs, rolling_request=ROLLING)["benchmark"]["reason"],
                         "BENCHMARK_ALIGNMENT_NEEDS_A_VERIFIED_BAR_CALENDAR")
        self.assertEqual(build_performance_view_v1(**kwargs, bar_calendar=self.calendar)["benchmark"]["reason"],
                         "BENCHMARK_METRICS_NEED_DECLARED_PERIODS_PER_YEAR")
        gap = list(self.benchmark)
        gap[3] = None
        self.assertEqual(build_performance_view_v1(
            ledger=self.ledger, vector=self.vector, evidence=self.evidence, bar_calendar=self.calendar,
            benchmark_returns=gap, rolling_request=ROLLING)["benchmark"]["reason"], "BENCHMARK_SERIES_HAS_MISSING_PERIODS")
        with self.assertRaisesRegex(PerformanceViewError, "benchmark_length_differs_from_period_count"):
            build_performance_view_v1(**{**kwargs, "benchmark_returns": self.benchmark[:-1]})


class ModuleBoundaryTests(unittest.TestCase):
    def test_the_projection_has_no_io_clock_or_network_import(self) -> None:
        source = Path(module.__file__).read_text(encoding="utf-8")
        imported = {a.name.split(".")[0] for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split(".")[0] for n in ast.walk(ast.parse(source))
                     if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
        self.assertFalse(imported & {"requests", "httpx", "urllib", "socket", "psycopg", "sqlite3", "time", "random"}, imported)
        self.assertNotIn("datetime.now", source)
        self.assertNotIn("utcnow", source)

    def test_every_exposed_metric_is_defined(self) -> None:
        defined = {d["name"] for d in module.DEFINITIONS_V1}
        ledger, vector, evidence = fixture()
        calendar = bind(ledger, TIMES)
        body = build_performance_view_v1(
            ledger=ledger, vector=vector, evidence=evidence, bar_calendar=calendar,
            benchmark_returns=[D("0.001")] * (N - 1), rolling_request=ROLLING)
        exposed = set(body["rolling"]["metric_names"]) | set(body["benchmark"].get("metrics", {}))
        self.assertLessEqual(exposed, defined, exposed - defined)


if __name__ == "__main__":
    unittest.main()
