import random
import unittest
from dataclasses import MISSING, fields, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from tests.test_paper_execution import intent
from trade_platform import cross_engine
from trade_platform.corporate_actions import CorporateAction, CorporateActionType
from trade_platform.cross_engine import (
    ExecutionRecord,
    GoldenExecutionScenario,
    GoldenMarketBar,
    GoldenRunValidationError,
    RealisticGoldenRunReport,
    SQLiteGoldenRunStore,
    compare_execution_records,
    reconcile_engines,
    run_golden_vector_event_reconciliation,
    run_realistic_golden_vector_event_reconciliation,
)
from trade_platform.domain import OrderSide
from trade_platform.event_backtest import (
    EventDrivenBacktester,
    SimulatedOrderType,
    create_order,
)
from trade_platform.paper_execution import PaperOrder, Position, progress_to_acknowledged
from trade_platform.research import CostModel, run_vectorized_backtest

TOLERANCE = Decimal("0.00000001")
START = datetime(2025, 1, 2, 14, 30, tzinfo=timezone.utc)


def frictionless(version: str) -> GoldenExecutionScenario:
    return GoldenExecutionScenario(version, latency=timedelta(0), maximum_participation=Decimal("1"), commission_bps=Decimal("0"), fixed_fee=Decimal("0"), impact_coefficient=Decimal("0"))


def priced_bars(*closes: str, volume: str = "10") -> tuple[GoldenMarketBar, ...]:
    return tuple(GoldenMarketBar(START + timedelta(days=index), Decimal(close), Decimal(close), Decimal(close), Decimal(volume)) for index, close in enumerate(closes))


class CrossEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.vector = run_vectorized_backtest([Decimal("100"), Decimal("110")], [Decimal("1"), Decimal("0")], CostModel())
        self.order = progress_to_acknowledged(PaperOrder(intent())).fill(Decimal("10"), Decimal("100"))

    def test_matching_outputs_reconcile(self) -> None:
        report = reconcile_engines(self.vector, Decimal("1.1"), {"US:NYSE:SPY": Decimal("10")}, {"US:NYSE:SPY": Position("US:NYSE:SPY", Decimal("10"), Decimal("100"))}, Decimal("10"), [self.order], tolerance=Decimal("0.0001"), timestamp_tolerance=timedelta(0))
        self.assertTrue(report.reconciled)

    def test_material_difference_blocks_reconciliation(self) -> None:
        report = reconcile_engines(self.vector, Decimal("1.0"), {}, {}, Decimal("0"), [self.order], tolerance=Decimal("0.0001"), timestamp_tolerance=timedelta(0))
        self.assertFalse(report.reconciled)
        self.assertIn("final_equity_mismatch", report.differences)
        self.assertIn("fill_quantity_mismatch", report.differences)

    def test_fill_evidence_compares_identity_time_quantity_price_and_fee(self) -> None:
        timestamp = datetime(2025, 1, 2, 14, 30, tzinfo=timezone.utc)
        expected = ExecutionRecord("order-1", "US:NYSE:SPY", timestamp, "BUY", Decimal("2"), Decimal("100"), Decimal("0.2"))
        actual = ExecutionRecord("order-1", "US:NYSE:SPY", timestamp + timedelta(seconds=1), "BUY", Decimal("1"), Decimal("101"), Decimal("0.3"))
        differences = compare_execution_records((expected,), (actual,), tolerance=Decimal("0.0001"), timestamp_tolerance=timedelta(0))
        self.assertEqual(differences, ("fill:0:timestamp_mismatch", "fill:0:quantity_mismatch", "fill:0:price_mismatch", "fill:0:fee_mismatch"))
        report = reconcile_engines(self.vector, Decimal("1.1"), {"US:NYSE:SPY": Decimal("10")}, {"US:NYSE:SPY": Position("US:NYSE:SPY", Decimal("10"), Decimal("100"))}, Decimal("10"), [self.order], tolerance=Decimal("0.0001"), timestamp_tolerance=timedelta(0), expected_executions=(expected,), event_executions=(actual,))
        self.assertFalse(report.reconciled)
        self.assertIn("fill:0:fee_mismatch", report.differences)

    def test_golden_run_reconciles_vector_orders_event_fills_and_split_adjustment(self) -> None:
        start = datetime(2025, 1, 2, 14, 30, tzinfo=timezone.utc)
        bars = (
            GoldenMarketBar(start, Decimal("50"), Decimal("100"), Decimal("100"), Decimal("1")),
            GoldenMarketBar(start + timedelta(days=1), Decimal("50"), Decimal("50"), Decimal("50"), Decimal("1")),
            GoldenMarketBar(start + timedelta(days=2), Decimal("55"), Decimal("55"), Decimal("55"), Decimal("1")),
        )
        split = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, start, start + timedelta(days=1), start, "fixture", "split-2-for-1", ratio=Decimal("2"))
        report = run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="golden-v1", strategy_version="trend-v1", instrument_id="US:NYSE:SPY", bars=bars, signals=(Decimal("1"), Decimal("1"), Decimal("0")), corporate_actions=(split,))
        self.assertTrue(report.reconciled)
        self.assertEqual((report.vector_final_equity, report.event_final_equity, report.final_event_exposure, report.fill_count), (Decimal("1.10"), Decimal("1.10"), Decimal("1"), 1))
        self.assertEqual(report.applied_corporate_actions, ("fixture:split-2-for-1:0",))
        store = SQLiteGoldenRunStore(); store.append(report)
        self.assertEqual(store.get(report.artifact_id), report)
        with self.assertRaisesRegex(GoldenRunValidationError, "duplicate_golden"):
            store.append(report)

    def test_golden_run_rejects_unmatched_execution_assumptions_and_point_in_time_actions(self) -> None:
        start = datetime(2025, 1, 2, 14, 30, tzinfo=timezone.utc)
        bars = (GoldenMarketBar(start, Decimal("100"), Decimal("99"), Decimal("100"), Decimal("10")), GoldenMarketBar(start + timedelta(days=1), Decimal("101"), Decimal("101"), Decimal("101"), Decimal("10")))
        with self.assertRaisesRegex(GoldenRunValidationError, "single_price"):
            run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="golden-v1", strategy_version="trend-v1", instrument_id="US:NYSE:SPY", bars=bars, signals=(Decimal("1"), Decimal("0")))
        late = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, start, start + timedelta(days=1), start + timedelta(days=2), "fixture", "late-split", ratio=Decimal("2"))
        liquid_bars = (GoldenMarketBar(start, Decimal("100"), Decimal("100"), Decimal("100"), Decimal("10")), GoldenMarketBar(start + timedelta(days=1), Decimal("50"), Decimal("50"), Decimal("50"), Decimal("10")))
        with self.assertRaisesRegex(GoldenRunValidationError, "point_in_time_available"):
            run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="golden-v1", strategy_version="trend-v1", instrument_id="US:NYSE:SPY", bars=liquid_bars, signals=(Decimal("1"), Decimal("0")), corporate_actions=(late,))

    def test_realistic_golden_run_reconciles_dividend_split_and_symbol_change_at_parity(self) -> None:
        start = datetime(2025, 1, 2, 14, 30, tzinfo=timezone.utc)
        bars = (
            GoldenMarketBar(start, Decimal("50"), Decimal("100"), Decimal("100"), Decimal("10"), "US:NYSE:SPY"),
            GoldenMarketBar(start + timedelta(days=1), Decimal("50"), Decimal("50"), Decimal("50"), Decimal("10"), "US:NYSE:SPY"),
            GoldenMarketBar(start + timedelta(days=2), Decimal("50"), Decimal("49"), Decimal("49"), Decimal("10"), "US:NYSE:SPY"),
            GoldenMarketBar(start + timedelta(days=3), Decimal("50"), Decimal("49"), Decimal("49"), Decimal("10"), "US:NASDAQ:SPY"),
        )
        split = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, start, start + timedelta(days=1), start, "fixture", "split", ratio=Decimal("2"))
        dividend = CorporateAction("US:NYSE:SPY", CorporateActionType.CASH_DIVIDEND, start, start + timedelta(days=2), start, "fixture", "dividend", amount_per_share=Decimal("1"), currency="USD")
        symbol = CorporateAction("US:NYSE:SPY", CorporateActionType.SYMBOL_CHANGE, start, start + timedelta(days=3), start, "fixture", "symbol", successor_instrument_id="US:NASDAQ:SPY")
        report = run_realistic_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="golden-corporate-v1", strategy_version="trend-v1", instrument_id="US:NYSE:SPY", bars=bars, signals=(Decimal("1"), Decimal("1"), Decimal("1"), Decimal("0")), scenario=frictionless("close-auction-v1"), corporate_actions=(split, dividend, symbol))
        self.assertTrue(report.exact_parity); self.assertTrue(report.reconciled)
        self.assertEqual((report.vector_final_equity, report.applied_corporate_actions), (Decimal("1"), ("fixture:split:0", "fixture:dividend:0", "fixture:symbol:0")))
        self.assertLess(abs(report.event_final_equity - Decimal("1")), Decimal("0.00000001"))
        store = SQLiteGoldenRunStore(); store.append_realistic(report)
        self.assertEqual(store.get_realistic(report.artifact_id), report)

    def test_realistic_golden_run_persists_and_explains_execution_divergence(self) -> None:
        start = datetime(2025, 1, 2, 14, 30, tzinfo=timezone.utc)
        bars = tuple(GoldenMarketBar(start + timedelta(days=index), Decimal("100") + Decimal(index), Decimal("99") + Decimal(index), Decimal("101") + Decimal(index), Decimal("0.01")) for index in range(4))
        scenario = GoldenExecutionScenario("pessimistic-v1", latency=timedelta(days=1), maximum_participation=Decimal("0.5"), commission_bps=Decimal("10"), fixed_fee=Decimal("0.001"), impact_coefficient=Decimal("0.1"))
        report = run_realistic_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="golden-realism-v1", strategy_version="trend-v1", instrument_id="US:NYSE:SPY", bars=bars, signals=(Decimal("1"), Decimal("1"), Decimal("1"), Decimal("0")), scenario=scenario)
        self.assertFalse(report.exact_parity); self.assertTrue(report.reconciled); self.assertEqual(report.unexplained_differences, ())
        self.assertTrue({"latency", "participation_limit", "commission_or_fixed_fee", "market_impact", "bid_ask_spread"}.issubset(set(report.explained_by)))
        self.assertEqual(report.assumptions["version"], "pessimistic-v1")

    def test_golden_scenario_states_every_execution_assumption(self) -> None:
        self.assertTrue(all(item.default is MISSING for item in fields(GoldenExecutionScenario)))

    def _realistic(self, *, bars: tuple[GoldenMarketBar, ...] | None = None, scenario: GoldenExecutionScenario | None = None, ratio: str = "2") -> RealisticGoldenRunReport:
        split = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, START, START + timedelta(days=1), START, "fixture", "split", ratio=Decimal(ratio))
        return run_realistic_golden_vector_event_reconciliation(
            tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=bars or priced_bars("100", "50", "49"),
            signals=(Decimal("1"), Decimal("1"), Decimal("0")), scenario=scenario or frictionless("v1"), corporate_actions=(split,),
        )

    def test_identical_evidence_has_one_identity_and_changed_evidence_another(self) -> None:
        first, second = self._realistic(), self._realistic()
        self.assertEqual(first, replace(second, created_at=first.created_at))
        rescaled = tuple(replace(bar, bid=bar.bid.quantize(Decimal("0.000"))) for bar in priced_bars("100", "50", "49"))
        self.assertEqual(self._realistic(bars=rescaled).payload_digest, first.payload_digest)
        self.assertEqual(first.assumptions["execution_model_version"], "event-execution-v2")
        changed = (self._realistic(ratio="3"), self._realistic(bars=priced_bars("100", "50", "48")), self._realistic(scenario=replace(frictionless("v1"), fixed_fee=Decimal("0.001"))))
        self.assertEqual(len({first.artifact_id, *(item.artifact_id for item in changed)}), 4)
        with patch("trade_platform.cross_engine.EXECUTION_MODEL_VERSION", "event-execution-next"):
            self.assertNotEqual(self._realistic().payload_digest, first.payload_digest)
        golden = [run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=priced_bars("100", "101"), signals=(Decimal("1"), Decimal("0"))) for _ in range(2)]
        self.assertEqual((golden[0].artifact_id, golden[0].payload_digest), (golden[1].artifact_id, golden[1].payload_digest))

    def test_recorded_scale_does_not_break_parity_at_a_high_unit_price(self) -> None:
        # One quantity quantum is worth 1E-7 of a unit of equity at this price.
        closes = tuple(str(100000 + 137 * index * (-1) ** index) + ".3" for index in range(60))
        bars = priced_bars(*closes)
        signals = tuple(Decimal("1") for _ in bars)
        report = run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="CRYPTO:BTC", bars=bars, signals=signals)
        self.assertEqual(report.differences, ())
        # A quote one part in 10^5 away from the research close is a real difference and still blocks.
        shifted = (*bars[:-1], replace(bars[-1], bid=bars[-1].bid + 1, ask=bars[-1].ask + 1))
        report = run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="CRYPTO:BTC", bars=shifted, signals=signals)
        self.assertIn("final_equity_mismatch", report.differences)

    def test_expected_exposure_drifts_with_the_last_return(self) -> None:
        half = Decimal("0.5")
        for closes, expected in ((("100", "110"), "0.523809523810"), (("100", "100", "80"), "0.444444444444"), (("100", "100"), "0.5")):
            bars, signals = priced_bars(*closes), tuple(half for _ in closes)
            golden = run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=bars, signals=signals)
            realistic = run_realistic_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=bars, signals=signals, scenario=frictionless("v1"))
            for report in (golden, realistic):
                self.assertEqual((report.expected_event_exposure, report.differences), (Decimal(expected), ()))
                self.assertTrue(report.reconciled)

    def test_expected_exposure_separates_split_and_dividend_from_the_total_return(self) -> None:
        # One share at 100 becomes two at 50, which then trade at 49 after paying 1 each: no total return.
        bars = tuple(replace(bar, adjusted_close=Decimal("50")) for bar in priced_bars("100", "49"))
        at = bars[-1].occurred_at
        split = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, START, at - timedelta(hours=1), START, "fixture", "split", ratio=Decimal("2"))
        dividend = CorporateAction("US:NYSE:SPY", CorporateActionType.CASH_DIVIDEND, START, at, START, "fixture", "dividend", amount_per_share=Decimal("1"), currency="USD")
        report = run_golden_vector_event_reconciliation(tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=bars, signals=(Decimal("1"), Decimal("1")), corporate_actions=(split, dividend))
        self.assertEqual((report.expected_event_exposure, report.final_event_exposure, report.differences), (Decimal("0.98"), Decimal("0.98"), ()))

    # --- rebalancing with orders still working ---------------------------------

    def _run(self, bars: tuple[GoldenMarketBar, ...], signals: str, **assumptions: object) -> RealisticGoldenRunReport:
        scenario = replace(frictionless("v1"), **assumptions)  # type: ignore[arg-type]
        return run_realistic_golden_vector_event_reconciliation(
            tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=bars, signals=tuple(Decimal(item) for item in signals.split()), scenario=scenario,
        )

    def test_latency_of_two_bars_orders_the_target_once(self) -> None:
        flat = self._run(priced_bars("100", "100", "100", "100", "100"), "1 1 1 1 1", latency=timedelta(days=2))
        self.assertEqual((flat.final_event_exposure, flat.fill_count, flat.differences), (Decimal("1"), 1, ()))
        self.assertEqual(flat.explained_by, ())  # at a constant price the delay changed nothing, so it explains nothing
        moving = self._run(priced_bars("100", "104", "103", "107", "105"), "1 1 1 1 1", latency=timedelta(days=2))
        self.assertEqual((moving.explained_by, moving.unexplained_differences), (("latency", "unfilled_order"), ()))
        self.assertAlmostEqual(moving.final_event_exposure, Decimal("1"), delta=Decimal("0.05"))

    def test_partial_fills_are_completed_not_ordered_again(self) -> None:
        # 0.01 units are wanted and each bar supplies 0.002, so four bars fill 0.008 and the fifth completes the target.
        for count, exposure, partial in ((4, "0.8", 1), (5, "1", 0), (9, "1", 0)):
            report = self._run(priced_bars(*["100"] * count, volume="0.004"), " ".join("1" * count), maximum_participation=Decimal("0.5"))
            self.assertEqual((report.final_event_exposure, report.partially_filled_orders), (Decimal(exposure), partial))
            self.assertTrue(report.reconciled)

    def test_a_reversal_withdraws_what_is_still_resting(self) -> None:
        report = self._run(priced_bars(*["100"] * 6, volume="0.004"), "1 1 0 0 0 0", maximum_participation=Decimal("0.5"))
        # Three bars bought 0.006, the last just before the reversal; the next three sell it and buy nothing more.
        self.assertEqual((report.final_event_exposure, report.unexplained_differences), (Decimal("0"), ()))
        self.assertEqual((report.fill_count, report.partially_filled_orders + report.working_orders), (6, 0))

    def test_a_reversal_offsets_an_order_in_transit(self) -> None:
        report = self._run(priced_bars(*["100"] * 5), "1 0 0 0 0", latency=timedelta(days=2))
        self.assertEqual((report.fill_count, report.final_event_exposure, report.differences), (2, Decimal("0"), ()))
        in_between = self._run(priced_bars(*["100"] * 3), "1 0 0", latency=timedelta(days=2))
        # The purchase has just arrived and its offset has not: the gap is exactly the open order.
        self.assertEqual((in_between.final_event_exposure, in_between.expected_event_exposure), (Decimal("1"), Decimal("0")))
        self.assertEqual((in_between.explained_by, in_between.working_orders), (("latency", "unfilled_order"), 1))

    def test_a_split_replaces_orders_in_old_units(self) -> None:
        bars = priced_bars("100", "50", "50", "50")
        bars = tuple(replace(bar, adjusted_close=Decimal("50")) for bar in bars)
        split = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, START, START + timedelta(days=1), START, "fixture", "split", ratio=Decimal("2"))
        report = run_realistic_golden_vector_event_reconciliation(
            tolerance=TOLERANCE, dataset_version="d", strategy_version="s", instrument_id="US:NYSE:SPY", bars=bars, signals=(Decimal("1"),) * 4, scenario=replace(frictionless("v1"), latency=timedelta(days=2)), corporate_actions=(split,),
        )
        self.assertEqual((report.final_event_exposure, report.fill_count, report.unexplained_differences), (Decimal("1"), 1, ()))

    def test_configured_latency_cannot_excuse_over_ordering_or_bad_data(self) -> None:
        def ignoring_open_orders(engine: EventDrivenBacktester, instrument_id: str, target: Decimal, at: datetime) -> None:
            delta = target - engine.position(instrument_id)
            if delta:
                engine.submit(create_order(instrument_id, OrderSide.BUY if delta > 0 else OrderSide.SELL, SimulatedOrderType.MARKET, abs(delta), at))

        with patch.object(cross_engine, "_rebalance", ignoring_open_orders):
            report = self._run(priced_bars(*["100"] * 4), "1 1 1 1", latency=timedelta(days=2))
        self.assertEqual(report.final_event_exposure, Decimal("2"))
        self.assertIn("final_position_unaccounted", report.unexplained_differences)
        self.assertFalse(report.reconciled)

        bars = priced_bars("100", "101", "102", "103", "104")
        bars = (*bars[:-1], replace(bars[-1], adjusted_close=Decimal("120")))
        report = self._run(bars, "1 1 1 1 1", latency=timedelta(days=1))
        self.assertIn("latency", report.explained_by)
        self.assertIn("frictionless_control_final_equity_mismatch", report.unexplained_differences)
        self.assertFalse(report.reconciled)

    def test_rebalancing_never_shorts_or_loses_track_under_random_conditions(self) -> None:
        for seed in range(120):
            rng = random.Random(seed)  # nosec B311 - reproducible test data
            bars = tuple(replace(bar, ask=bar.bid + Decimal(rng.randint(0, 40)) / 100, available_volume=Decimal(rng.randint(5, 400)) / 10000) for bar in priced_bars(*[str(rng.randint(80, 125)) for _ in range(14)]))
            signals = tuple(Decimal(rng.choice(("0", "0", "0.4", "1", "1"))) for _ in bars)
            assumptions = replace(cross_engine._FRICTIONLESS, latency=timedelta(hours=rng.choice((0, 5, 24, 50, 80))), maximum_participation=Decimal(rng.randint(1, 10)) / 10)
            path = cross_engine._simulate(bars, signals, (), assumptions, "US:NYSE:SPY")
            self.assertEqual(path.unaccounted, Decimal("0"), seed)
            held = Decimal("0")
            for fill in path.fills:
                held += fill.quantity if fill.side is OrderSide.BUY else -fill.quantity
                self.assertGreaterEqual(held, Decimal("0"), seed)

    def test_the_tolerance_is_stated_recorded_and_part_of_the_identity(self) -> None:
        inputs = {"dataset_version": "d", "strategy_version": "s", "instrument_id": "US:NYSE:SPY", "bars": priced_bars("100", "101"), "signals": (Decimal("1"), Decimal("0"))}
        for run, extra, append, get in (
            (run_golden_vector_event_reconciliation, {}, "append", "get"),
            (run_realistic_golden_vector_event_reconciliation, {"scenario": frictionless("v1")}, "append_realistic", "get_realistic"),
        ):
            with self.assertRaises(TypeError):
                run(**inputs, **extra)  # type: ignore[operator]
            with self.assertRaisesRegex(GoldenRunValidationError, "invalid_reconciliation_tolerance"):
                run(**inputs, **extra, tolerance=Decimal("NaN"))  # type: ignore[operator]
            strict, loose = (run(**inputs, **extra, tolerance=Decimal(item)) for item in ("0.00000001", "0.0001"))  # type: ignore[operator]
            self.assertNotEqual(strict.payload_digest, loose.payload_digest)
            store = SQLiteGoldenRunStore()
            getattr(store, append)(loose)
            self.assertEqual(getattr(store, get)(loose.artifact_id).tolerance, Decimal("0.0001"))
            table = "golden_run_reports" if append == "append" else "realistic_golden_run_reports"
            store._connection.execute(f"UPDATE {table} SET report_json = json_remove(report_json, '$.tolerance')")  # nosec B608 - constant table names
            self.assertEqual(getattr(store, get)(loose.artifact_id), replace(loose, tolerance=None))  # a record from before the field
            store.close()
        report = reconcile_engines(self.vector, Decimal("1.1"), {}, {}, Decimal("10"), [self.order], tolerance=Decimal("0.0001"), timestamp_tolerance=timedelta(0))
        self.assertEqual((report.tolerance, report.timestamp_tolerance), (Decimal("0.0001"), timedelta(0)))


if __name__ == "__main__":
    unittest.main()
