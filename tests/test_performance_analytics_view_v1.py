import ast
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from fractions import Fraction
from pathlib import Path

from tests.test_backtest_equity_drawdown_v1 import evidence
from tests.test_backtest_trade_ledger_v1 import TIMES
from trade_platform import performance_analytics_view_v1 as module
from trade_platform.backtest_equity_drawdown_v1 import PersistedVectorResultV1
from trade_platform.calendar_analytics_v1 import FrequencyV1, compute_calendar_analytics_v1
from trade_platform.drawdown_analytics_v1 import compute_drawdown_analytics_v1
from trade_platform.performance_analytics_view_v1 import (
    build_performance_view_v1,
    parse_assumptions_v1,
    performance_unavailable_view_v1,
    recover_bar_times_v1,
)
from trade_platform.rolling_analytics_v1 import ValuationFrequencyV1, compute_rolling_analytics_v1

ASSUME = {"window_length": 3, "periods_per_year": 365, "risk_free_per_period": "0.0001"}


def view(times=TIMES, **overrides):
    ledger, _, payload, ev = evidence()
    vector = PersistedVectorResultV1.from_wire(payload)
    args = {**ASSUME, **overrides}
    return build_performance_view_v1(evidence=ev, ledger=ledger, vector=vector, observed_bar_times=times, **args), ledger, vector


def exact_compound(values) -> Fraction:
    total = Fraction(1)
    for item in values:
        total *= 1 + Fraction(item)
    return total - 1


class ReconciliationToTheCalculationModules(unittest.TestCase):
    def test_every_section_equals_a_direct_call_of_its_pinned_module(self) -> None:
        body, _ledger, vector = view()
        returns, _ = module._quantize(vector.period_returns)
        dates = [t.date() for t in TIMES[1:]]
        series = list(zip(dates, returns, strict=True))
        direct = compute_drawdown_analytics_v1(series)
        self.assertEqual(body["drawdown"]["result_hash"], direct.result_hash)
        self.assertEqual(body["drawdown"]["summary"]["max_drawdown"], format(direct.max_drawdown, "f"))
        self.assertEqual(len(body["drawdown"]["episodes"]), len(direct.episodes))
        roll = compute_rolling_analytics_v1(series, window_length=3, valuation_frequency=ValuationFrequencyV1.DAILY,
                                            periods_per_year=365, risk_free_per_period=D("0.0001"))
        self.assertEqual(body["rolling"]["result_hash"], roll.result_hash)
        cal = compute_calendar_analytics_v1(series, valuation_frequency=FrequencyV1.DAILY, coverage_start=dates[0],
                                            coverage_end=dates[-1], as_of=dates[-1])
        self.assertEqual(body["calendar"]["result_hash"], cal.result_hash)
        self.assertEqual(body["calendar"]["heatmap"][0]["cells"][0]["value"], format(cal.heatmap[0].cells[0].value, "f"))

    def test_independent_oracles_reproduce_displayed_totals(self) -> None:
        body, _, vector = view()
        returns, _ = module._quantize(vector.period_returns)
        # calendar month total = exact compounding of every persisted return (all 11 fall in January 2026)
        shown = D(body["calendar"]["monthly"][0]["value"])
        self.assertLess(abs(Fraction(shown) - exact_compound(returns)), Fraction(1, 10**8))
        # rolling total return of the last 3-period window
        last = body["rolling"]["windows"][-1]
        self.assertEqual((last["end_index"], last["end_bar_index"]), (len(returns) - 1, len(returns)))
        self.assertLess(abs(Fraction(D(last["metrics"]["total_return"])) - exact_compound(returns[-3:])), Fraction(1, 10**8))
        # drawdown: equity view and the C6 analytics agree on the deepest fall
        peak, deepest, equity = Fraction(1), Fraction(0), Fraction(1)
        for item in returns:
            equity *= 1 + Fraction(item)
            peak = max(peak, equity)
            deepest = min(deepest, equity / peak - 1)
        self.assertLess(abs(Fraction(D(body["drawdown"]["summary"]["max_drawdown"])) - deepest), Fraction(1, 10**8))
        self.assertTrue(body["drawdown"]["reconciliation"]["reconciled"])

    def test_the_view_is_deterministic_and_hash_bound(self) -> None:
        first, _, _ = view()
        second, _, _ = view()
        self.assertEqual(first["content_hash"], second["content_hash"])
        changed, _, _ = view(risk_free_per_period="0.0002")
        self.assertNotEqual(first["content_hash"], changed["content_hash"])

    def test_the_quantization_error_is_disclosed(self) -> None:
        body, _, _ = view()
        self.assertEqual(body["evidence"]["input_quantum"], "0.000000000000000001")
        self.assertLessEqual(D(body["evidence"]["max_input_quantization_error"]), D("5E-19"))


class TimeMappingIsRecoveredNeverAssumed(unittest.TestCase):
    def check(self, times, reason):
        body, _, _ = view(times=times)
        self.assertEqual(body["time_mapping"]["state"], "UNAVAILABLE")
        self.assertEqual(body["time_mapping"]["reason"], reason)
        return body

    def test_no_times_leaves_calendar_and_rolling_unavailable_but_keeps_index_based_drawdown(self) -> None:
        body = self.check([], "NO_SEALED_DATASET_BAR_TIMES_FOR_THIS_EXPERIMENT")
        self.assertEqual(body["sections"], {"drawdown": "AVAILABLE", "rolling": "UNAVAILABLE", "calendar": "UNAVAILABLE"})
        self.assertEqual(body["state"], "AVAILABLE")
        self.assertTrue(body["calendar"]["reason"].startswith("TIME_MAPPING_UNAVAILABLE:"))
        self.assertEqual(body["drawdown"]["dates"], "BAR_INDEX_ONLY")
        for episode in body["drawdown"]["episodes"]:
            self.assertIsNone(episode["peak_date"])
            self.assertIsNone(episode["trough_date"])
            self.assertIsNone(episode["recovery_date"])
        self.assertNotIn("2000", str(body["drawdown"]))  # the ordinal carrier never leaks

    def test_count_first_last_order_and_trade_bar_mismatches_are_refused(self) -> None:
        self.check(TIMES[:-1], "SEALED_DATASET_BAR_COUNT_DIFFERS_FROM_LEDGER")
        self.check([t + timedelta(hours=1) for t in TIMES], "SEALED_DATASET_FIRST_OR_LAST_BAR_TIME_DIFFERS_FROM_LEDGER")
        shifted = list(TIMES)
        at = evidence()[0].trades[0].entry_bar_index
        shifted[at] = shifted[at] + timedelta(hours=1)
        self.check(shifted, "LEDGER_TRADE_BAR_TIME_DIFFERS_FROM_SEALED_DATASET_AT_THE_SAME_BAR_INDEX")
        duplicated = list(TIMES)
        duplicated[4] = duplicated[3]
        self.check(duplicated, "SEALED_DATASET_BAR_TIMES_NOT_STRICTLY_INCREASING_OR_DUPLICATED")
        self.check([t.replace(tzinfo=None) for t in TIMES], "SEALED_DATASET_BAR_TIME_NOT_TIMEZONE_AWARE")

    def test_a_verified_mapping_is_bound_to_the_ledger(self) -> None:
        ledger = evidence()[0]
        mapping, reason = recover_bar_times_v1(ledger, TIMES)
        self.assertEqual(reason, "VERIFIED")
        assert mapping is not None
        self.assertEqual(mapping.checked_trade_bars, 2 * len(ledger.trades))
        other, _ = recover_bar_times_v1(ledger, [t.astimezone(UTC) for t in TIMES])
        assert other is not None
        self.assertEqual(mapping.mapping_hash, other.mapping_hash)

    def test_a_grid_with_gaps_is_not_proven_daily_so_no_calendar_or_rolling_is_computed(self) -> None:
        # same count, first and last time, but a missing day replaced by a day shifted in the middle where no trade sits
        ledger = evidence()[0]
        sensitive = {t.entry_bar_index for t in ledger.trades} | {t.last_held_bar_index for t in ledger.trades}
        free = [i for i in range(1, len(TIMES) - 1) if i not in sensitive]
        if not free:
            self.skipTest("fixture has no unconstrained bar")
        gapped = list(TIMES)
        gapped[free[0]] = gapped[free[0]] + timedelta(hours=6)
        body, _, _ = view(times=gapped)
        self.assertEqual(body["time_mapping"]["state"], "VERIFIED")
        self.assertEqual(body["time_mapping"]["valuation_frequency"], None)
        self.assertEqual(body["time_mapping"]["frequency_reason"], "BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY")
        self.assertEqual(body["rolling"]["reason"], "BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY")
        self.assertEqual(body["calendar"]["reason"], "BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY")
        self.assertEqual(body["drawdown"]["state"], "AVAILABLE")

    def test_observation_counts_alone_never_prove_calendar_completeness(self) -> None:
        body, _, _ = view()
        january = body["calendar"]["monthly"][0]
        self.assertEqual(january["status"], "PARTIAL")  # coverage starts after 1 January and ends before 31 January
        self.assertIsNone(january["expected_periods"])
        self.assertEqual(body["calendar"]["year_to_date"]["status"], "PARTIAL")


class SubstitutedIntermediateTimestamps(unittest.TestCase):
    def test_persisted_agreements_cannot_detect_a_substituted_intermediate_bar_time(self) -> None:
        _body, ledger, _vector = view()
        pinned = {t.entry_bar_index for t in ledger.trades} | {t.last_held_bar_index for t in ledger.trades}
        pinned |= {0, ledger.bar_count - 1}
        free = [i for i in range(ledger.bar_count) if i not in pinned]
        self.assertTrue(free, "fixture needs a bar that no persisted timestamp pins")
        substituted = list(TIMES)
        substituted[free[0]] += timedelta(hours=1)
        mapping, reason = recover_bar_times_v1(ledger, substituted)
        # Necessary conditions hold, so this mapping alone is NOT identity: the sealed dataset binding must exclude it.
        self.assertEqual(reason, "VERIFIED")
        self.assertNotEqual(mapping.mapping_hash, recover_bar_times_v1(ledger, TIMES)[0].mapping_hash)

    def test_an_unbound_sealed_identity_refuses_the_mapping_whatever_the_times_look_like(self) -> None:
        reason = "SEALED_DATASET_CONTENT_HASH_DIFFERS_FROM_THE_EXPERIMENT_DATASET"
        body, _, _ = view(sealed_identity_reason=reason)
        self.assertEqual((body["time_mapping"]["state"], body["time_mapping"]["reason"]), ("UNAVAILABLE", reason))
        self.assertEqual((body["rolling"]["state"], body["calendar"]["state"]), ("UNAVAILABLE", "UNAVAILABLE"))
        self.assertEqual(body["drawdown"]["dates"], "BAR_INDEX_ONLY")
        self.assertTrue(body["rolling"]["reason"].endswith(reason))
        bound, _, _ = view()
        self.assertEqual((bound["time_mapping"]["state"], bound["calendar"]["state"]), ("VERIFIED", "AVAILABLE"))


class AssumptionsAreExplicit(unittest.TestCase):
    def test_declared_assumptions_are_machine_labelled_apart_from_verified_properties(self) -> None:
        for times in (TIMES, []):
            body, _, _ = view(times)
            echoed = body["rolling"]["assumptions"]
            self.assertEqual((echoed["source"], echoed["verification"]),
                             ("OPERATOR_DECLARED", "NOT_A_PROPERTY_OF_THE_SEALED_DATASET"))
        verified, _, _ = view()
        # the verified property (frequency) is reported by the time mapping, never inside the declared echo
        self.assertEqual(verified["time_mapping"]["valuation_frequency"], "DAILY")
        self.assertNotIn("valuation_frequency", verified["rolling"]["assumptions"])
        missing, _ = parse_assumptions_v1(None, None, None)
        self.assertEqual(missing["source"], "OPERATOR_DECLARED")

    def test_missing_assumptions_leave_rolling_unavailable_and_are_named(self) -> None:
        body, _, _ = view(window_length=None, risk_free_per_period=None)
        self.assertEqual(body["rolling"]["state"], "UNAVAILABLE")
        self.assertEqual(body["rolling"]["reason"], "ASSUMPTIONS_NOT_SUPPLIED:window_length,risk_free_per_period")
        self.assertEqual(body["calendar"]["state"], "AVAILABLE")

    def test_malformed_assumptions_are_refused(self) -> None:
        for args in ((1, 365, "0"), (3, 7, "0"), (3, 365, "1"), (3, 365, "-0.1"), (3, 365, "abc"),
                     (3, 365, "0.1234567890123456789"), (1001, 365, "0"), (3, 365, "NaN")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                parse_assumptions_v1(*args)

    def test_a_window_longer_than_the_series_has_no_window(self) -> None:
        body, _, _ = view(window_length=500)
        self.assertEqual(body["rolling"]["state"], "UNAVAILABLE")
        self.assertEqual(body["rolling"]["reason"], "ROLLING_ANALYTICS_REFUSED:window_longer_than_series")

    def test_there_are_no_defaults_for_the_risk_free_rate(self) -> None:
        body, _, _ = view(risk_free_per_period="0")
        self.assertEqual(body["rolling"]["assumptions"]["risk_free_per_period"], "0")


class BenchmarkIsNotInventedOrExposed(unittest.TestCase):
    def test_benchmark_relative_metrics_are_unavailable_and_none_is_exposed(self) -> None:
        body, _, _ = view()
        self.assertEqual(body["benchmark"]["state"], "UNAVAILABLE")
        self.assertEqual(body["benchmark"]["exposed_metrics"], [])
        self.assertEqual(body["benchmark"]["reason"], module.NO_BENCHMARK_REASON_V1)
        names = {name for window in body["rolling"]["windows"] for name in window["metrics"]}
        for relative in ("alpha_annualized", "beta", "correlation", "tracking_error", "information_ratio",
                         "up_capture", "down_capture", "mean_active_return_annualized"):
            self.assertNotIn(relative, names)
        source = Path(module.__file__).read_text(encoding="utf-8")
        self.assertNotIn("benchmark=", source)

    def test_unavailable_projection_is_explicit(self) -> None:
        out = performance_unavailable_view_v1("NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT")
        self.assertEqual((out["state"], out["drawdown"]["state"], out["rolling"]["state"], out["calendar"]["state"]),
                         ("UNAVAILABLE",) * 4)
        self.assertEqual(out["benchmark"]["exposed_metrics"], [])


class SourceDiscipline(unittest.TestCase):
    def test_no_floats_and_no_financial_formula_in_the_read_model(self) -> None:
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                self.fail(f"float literal at line {node.lineno}")
            if isinstance(node, ast.Name) and node.id == "float":
                self.fail(f"float at line {node.lineno}")
            if isinstance(node, ast.Import | ast.ImportFrom):
                name = getattr(node, "module", None) or ""
                self.assertNotIn("math", name)
                self.assertNotIn("statistics", name)
                self.assertNotIn("numpy", name)

    def test_import_has_no_io_or_provider_surface(self) -> None:
        text = Path(module.__file__).read_text(encoding="utf-8")
        for forbidden in ("requests", "urllib", "socket", "psycopg", "open(", "datetime.now", "date.today"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(datetime(2026, 1, 1, tzinfo=UTC), TIMES[0])


if __name__ == "__main__":
    unittest.main()
