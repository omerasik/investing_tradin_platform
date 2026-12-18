import ast
import decimal
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from uuid import UUID, uuid4

from trade_platform import backtest_trade_ledger_v1 as module
from trade_platform.backtest_trade_ledger_v1 import (
    AggregateExpectationV1,
    ExitCostAttributionV1,
    TradeLedgerError,
    TradeStatusV1,
    build_trade_ledger_v1,
    canonical_decimal_text,
    ledger_view_v1,
)
from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.research import CostModel, run_vectorized_backtest

START = datetime(2026, 1, 1, tzinfo=UTC)
COSTS = CostModel(fixed_per_turnover=D("0.0001"), percentage_per_turnover=D("0.0005"), spread_fraction_per_turnover=D("0.0002"))
#                   bar:   0    1    2    3    4    5    6    7    8    9   10   11
CLOSES = [D(x) for x in ("100", "102", "101", "105", "104", "103", "107", "106", "110", "108", "109", "111")]
#                  signal: s0  s1   s2    s3    s4   s5    s6    s7   s8    s9  s10  s11
EXPOSURES = [D(x) for x in ("0", "1", "1", "0", "-1", "-1", "-0.5", "0", "1", "1", "1", "1")]
TIMES = [START + timedelta(days=i) for i in range(len(CLOSES))]


def build(closes=CLOSES, exposures=EXPOSURES, costs=COSTS, tier=EvidenceTierV1.T0_SYNTHETIC, aggregate=None):
    replay = run_vectorized_backtest(list(closes), list(exposures), costs)
    return build_trade_ledger_v1(
        experiment_id=UUID(int=1), strategy_version_id=UUID(int=2), dataset_version_id=UUID(int=3),
        strategy_version="fictional-trend-1", dataset_version="fictional-bars-1", instrument_id="FICTIONAL-1",
        cost_model_version="fictional-cost-1", costs=costs, bar_times=TIMES[: len(closes)], closes=closes,
        exposures=exposures, evidence_tier=tier,
        aggregate=aggregate or AggregateExpectationV1.from_backtest_result(replay))


class TradeSplitTests(unittest.TestCase):
    def test_trades_follow_the_exposure_runs_in_order(self) -> None:
        ledger = build()
        shape = [(t.direction.value, t.status.value, t.entry_bar_index, t.last_held_bar_index) for t in ledger.trades]
        self.assertEqual(shape, [("LONG", "CLOSED", 1, 3), ("SHORT", "CLOSED", 4, 6), ("SHORT", "CLOSED", 6, 7),
                                 ("LONG", "OPEN_AT_END_OF_DATA", 8, 11)])
        self.assertEqual([t.trade_index for t in ledger.trades], list(range(len(ledger.trades))))

    def test_entry_exit_prices_times_and_holding(self) -> None:
        first = build().trades[0]
        self.assertEqual((first.entry_price, first.last_held_bar_price, first.exit_price), (D("102"), D("105"), D("105")))
        self.assertEqual(first.entry_at, TIMES[1])
        self.assertEqual(first.exit_at, TIMES[3])
        self.assertEqual(first.holding_periods, 2)
        self.assertEqual(first.holding_seconds, 2 * 86400)
        self.assertEqual(first.exit_cost_attribution, ExitCostAttributionV1.SEPARATE_PERIOD)

    def test_a_trade_open_at_the_end_has_no_exit_and_no_exit_cost(self) -> None:
        last = build().trades[-1]
        self.assertEqual(last.status, TradeStatusV1.OPEN_AT_END_OF_DATA)
        self.assertIsNone(last.exit_at)
        self.assertIsNone(last.exit_price)
        self.assertIsNone(last.exit_cost)
        self.assertEqual(last.exit_cost_attribution, ExitCostAttributionV1.NOT_REALIZED)

    def test_a_resize_is_one_charged_change_attributed_to_the_next_entry(self) -> None:
        trades = build().trades
        short, resized = trades[1], trades[2]
        self.assertEqual(short.exit_cost_attribution, ExitCostAttributionV1.IN_NEXT_ENTRY)
        self.assertEqual((short.exit_turnover, short.exit_cost), (D("0"), D("0")))
        self.assertEqual(resized.entry_turnover, D("0.5"))
        self.assertEqual(resized.entry_cost, COSTS.cost(D("0.5")))

    def test_costs_net_and_gross_use_the_declared_arithmetic(self) -> None:
        first = build().trades[0]
        gross_growth = (D(1) + (D("101") / D("102") - 1)) * (D(1) + (D("105") / D("101") - 1))
        self.assertEqual(first.gross_return, gross_growth - 1)
        self.assertLess(first.net_return, first.gross_return)
        self.assertEqual(first.entry_cost, COSTS.cost(D("1")))
        self.assertEqual(first.exit_cost, COSTS.cost(D("1")))

    def test_stop_target_and_r_multiple_are_declared_not_recorded(self) -> None:
        view = ledger_view_v1(build())
        self.assertEqual(view["not_recorded"], {name: "NOT_RECORDED" for name in ("stop_loss", "take_profit", "r_multiple", "quantity", "fills")})
        self.assertEqual(view["exposure_unit"], "FRACTION_OF_EQUITY")
        self.assertNotIn("stop_loss", view["trades"][0])

    def test_no_exposure_means_no_trades_and_a_ledger_that_still_reconciles(self) -> None:
        ledger = build(exposures=[D(0)] * len(CLOSES))
        self.assertEqual(ledger.trades, ())
        self.assertEqual(ledger.reconciliation.trade_compounding_residual, D(0))


class ReversalTests(unittest.TestCase):
    def test_a_direct_long_to_short_reversal_is_one_charged_change_in_the_new_trade(self) -> None:
        exposures = [D(x) for x in ("1", "1", "-1", "-1", "0", "0", "0", "0", "0", "0", "0", "0")]
        ledger = build(exposures=exposures)
        long, short = ledger.trades
        self.assertEqual((long.direction.value, short.direction.value), ("LONG", "SHORT"))
        self.assertEqual(long.exit_cost_attribution, ExitCostAttributionV1.IN_NEXT_ENTRY)
        self.assertEqual((long.exit_turnover, long.exit_cost), (D("0"), D("0")))
        self.assertEqual(short.entry_turnover, D("2"))
        self.assertEqual(short.entry_cost, COSTS.cost(D("2")))
        self.assertEqual(short.exit_cost_attribution, ExitCostAttributionV1.SEPARATE_PERIOD)
        self.assertEqual(ledger.reconciliation.cost_total, ledger.reconciliation.cost_attributed_to_trades)

    def test_a_trade_that_closes_on_the_last_period_is_closed_and_one_that_never_exits_is_open(self) -> None:
        closed = build(exposures=[D(x) for x in ("1", "1", "1", "1", "1", "1", "1", "1", "1", "1", "0", "0")])
        self.assertEqual(closed.trades[-1].status, TradeStatusV1.CLOSED)
        self.assertEqual(closed.trades[-1].last_held_bar_index, 10)
        # the final signal is never applied by the engine, so flat there leaves the trade held through the last bar
        still_open = build(exposures=[D(x) for x in ("1", "1", "1", "1", "1", "1", "1", "1", "1", "1", "1", "0")])
        self.assertEqual(still_open.trades[-1].status, TradeStatusV1.OPEN_AT_END_OF_DATA)


class ReconciliationTests(unittest.TestCase):
    def test_reconciliation_records_exact_totals(self) -> None:
        ledger = build()
        replay = run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS)
        self.assertEqual(ledger.reconciliation.total_return, replay.total_return)
        self.assertEqual(ledger.reconciliation.turnover, replay.turnover)
        self.assertEqual(ledger.reconciliation.cost_total, ledger.reconciliation.cost_attributed_to_trades)
        self.assertLessEqual(ledger.reconciliation.trade_compounding_residual, ledger.reconciliation.residual_bound)

    def test_a_different_cost_model_cannot_reconcile(self) -> None:
        replay = run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS)
        with self.assertRaisesRegex(TradeLedgerError, "engine_replay_differs_from_experiment_aggregate"):
            build(costs=CostModel(percentage_per_turnover=D("0.01")), aggregate=AggregateExpectationV1.from_backtest_result(replay))

    def test_a_tampered_aggregate_is_refused(self) -> None:
        replay = run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS)
        for field, value in (("total_return", D("0.5")), ("turnover", D("9"))):
            aggregate = AggregateExpectationV1(replay.period_returns, replay.total_return, replay.turnover)
            object.__setattr__(aggregate, field, value)
            with self.assertRaisesRegex(TradeLedgerError, "engine_replay_differs"):
                build(aggregate=aggregate)
        shifted = AggregateExpectationV1((replay.period_returns[0] + D("1E-20"), *replay.period_returns[1:]),
                                         replay.total_return, replay.turnover)
        with self.assertRaisesRegex(TradeLedgerError, "engine_replay_differs"):
            build(aggregate=shifted)

    def test_a_missing_aggregate_is_refused(self) -> None:
        for bad in (None, AggregateExpectationV1((), D(0), D(0))):
            with self.assertRaisesRegex(TradeLedgerError, "aggregate_result_incomplete"):
                build(aggregate=bad) if bad is not None else build_trade_ledger_v1(
                    experiment_id=uuid4(), strategy_version_id=uuid4(), dataset_version_id=uuid4(), strategy_version="a",
                    dataset_version="b", instrument_id="c", cost_model_version="d", costs=COSTS, bar_times=TIMES,
                    closes=CLOSES, exposures=EXPOSURES, evidence_tier=EvidenceTierV1.T0_SYNTHETIC, aggregate=None)  # type: ignore[arg-type]

    def test_wire_aggregates_round_trip_and_incomplete_wire_is_refused(self) -> None:
        replay = run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS)
        wire = {"period_returns": [str(i) for i in replay.period_returns], "total_return": str(replay.total_return),
                "turnover": str(replay.turnover)}
        self.assertEqual(build(aggregate=AggregateExpectationV1.from_wire(wire)).content_hash, build().content_hash)
        with self.assertRaisesRegex(TradeLedgerError, "aggregate_result_incomplete"):
            AggregateExpectationV1.from_wire({"period_returns": []})


class IdentityTests(unittest.TestCase):
    def test_hash_is_stable_and_independent_of_the_ambient_decimal_context(self) -> None:
        aggregate = AggregateExpectationV1.from_backtest_result(run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS))
        baseline = build(aggregate=aggregate).content_hash
        for prec in (6, 50):
            with decimal.localcontext() as context:
                context.prec = prec
                context.rounding = decimal.ROUND_DOWN
                self.assertEqual(build(aggregate=aggregate).content_hash, baseline)

    def test_an_aggregate_produced_under_another_context_does_not_reconcile(self) -> None:
        with decimal.localcontext() as context:
            context.prec = 6
            foreign = AggregateExpectationV1.from_backtest_result(run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS))
        with self.assertRaisesRegex(TradeLedgerError, "engine_replay_differs_from_experiment_aggregate"):
            build(aggregate=foreign)

    def test_identity_binds_every_declared_input(self) -> None:
        base = build()
        other_tier = build(tier=EvidenceTierV1.T1_RETROSPECTIVE)
        other_costs = build(costs=CostModel(fixed_per_turnover=D("0.0001"), percentage_per_turnover=D("0.0005"),
                                            spread_fraction_per_turnover=D("0.0003")))
        self.assertEqual(len({base.content_hash, other_tier.content_hash, other_costs.content_hash}), 3)
        self.assertEqual(base.ledger_id, build().ledger_id)
        self.assertNotEqual(base.claim_ceiling, other_tier.claim_ceiling)

    def test_trailing_zeros_do_not_change_identity(self) -> None:
        scaled = [item.quantize(D("0.0000")) for item in EXPOSURES]
        self.assertEqual(build(exposures=scaled).content_hash, build().content_hash)

    def test_canonical_text(self) -> None:
        cases = {D("1.50"): "1.5", D("0.000"): "0", D("-0.0"): "0", D("100"): "100", D("1E+3"): "1000",
                 D("-0.00123"): "-0.00123", D("12.340"): "12.34"}
        for value, text in cases.items():
            self.assertEqual(canonical_decimal_text(value), text)

    def test_unsupported_precision_is_refused_not_rounded(self) -> None:
        for value in (D("1." + "1" * 28), D("1E-70"), D("1E+40")):
            with self.assertRaisesRegex(TradeLedgerError, "decimal_precision_unsupported"):
                canonical_decimal_text(value)
        for value in (D("NaN"), D("Infinity"), 1.5, "1"):
            with self.assertRaisesRegex(TradeLedgerError, "finite_decimal"):
                canonical_decimal_text(value)  # type: ignore[arg-type]
        with self.assertRaisesRegex(TradeLedgerError, "decimal_precision_unsupported"):
            build(closes=[D("100." + "1" * 27) if i == 1 else c for i, c in enumerate(CLOSES)])


class RefusalTests(unittest.TestCase):
    def test_only_t0_and_t1_are_admitted(self) -> None:
        for tier in (EvidenceTierV1.T2_EVENT_TIME, EvidenceTierV1.T3_PUBLICATION_TIME, EvidenceTierV1.T4_FIRST_PARTY_CAPTURE):
            with self.assertRaisesRegex(TradeLedgerError, "evidence_tier_not_admitted"):
                build(tier=tier)
        with self.assertRaisesRegex(TradeLedgerError, "evidence_tier_not_admitted"):
            build(tier="T0_SYNTHETIC")  # type: ignore[arg-type]

    def test_malformed_inputs_are_refused(self) -> None:
        with self.assertRaisesRegex(TradeLedgerError, "bar_times_must_be_strictly_increasing"):
            kwargs = dict(experiment_id=uuid4(), strategy_version_id=uuid4(), dataset_version_id=uuid4(), strategy_version="a",  # noqa: C408
                          dataset_version="b", instrument_id="c", cost_model_version="d", costs=COSTS, closes=CLOSES,
                          exposures=EXPOSURES, evidence_tier=EvidenceTierV1.T0_SYNTHETIC,
                          aggregate=AggregateExpectationV1.from_backtest_result(run_vectorized_backtest(list(CLOSES), list(EXPOSURES), COSTS)))
            build_trade_ledger_v1(bar_times=[TIMES[0]] * len(CLOSES), **kwargs)  # type: ignore[arg-type]
        with self.assertRaisesRegex(TradeLedgerError, "timestamp_must_be_timezone_aware"):
            build_trade_ledger_v1(bar_times=[t.replace(tzinfo=None) for t in TIMES], **kwargs)  # type: ignore[arg-type]
        with self.assertRaisesRegex(TradeLedgerError, "bars_and_exposures_must_align"):
            build_trade_ledger_v1(bar_times=TIMES[:-1], **kwargs)  # type: ignore[arg-type]
        with self.assertRaisesRegex(TradeLedgerError, "close_must_be_positive"):
            build_trade_ledger_v1(bar_times=TIMES, **{**kwargs, "closes": [D(0), *CLOSES[1:]]})  # type: ignore[arg-type]
        with self.assertRaisesRegex(TradeLedgerError, "cost_parameter_must_not_be_negative"):
            build_trade_ledger_v1(bar_times=TIMES, **{**kwargs, "costs": CostModel(fixed_per_turnover=D("-1"))})  # type: ignore[arg-type]
        with self.assertRaisesRegex(TradeLedgerError, "instrument_id_must_be_nonempty"):
            build_trade_ledger_v1(bar_times=TIMES, **{**kwargs, "instrument_id": " "})  # type: ignore[arg-type]

    def test_missing_ledger_is_an_explicit_not_recorded_never_a_guess(self) -> None:
        view = ledger_view_v1(None)
        self.assertEqual((view["state"], view["trades"]), ("NOT_RECORDED", []))
        self.assertEqual(ledger_view_v1(build())["state"], "AVAILABLE")

    def test_content_hash_is_pinned_across_the_identity_refactor(self) -> None:
        # Measured on main before the read-path performance change: the stored identity must not move.
        ledger = build()
        self.assertEqual(ledger.content_hash, "8b5e58330a70b76d4665f7f05d88736ea2fb6fd7e2b4488ef1d50c546be0e90f")  # pragma: allowlist secret
        self.assertEqual(str(ledger.ledger_id), "a1963746-e520-5489-9cc4-f8e0ccb1d28f")
        full = ledger.identity()
        self.assertEqual(list(full), [*ledger.header_identity(), "trades", "reconciliation"])

    def test_the_read_projection_never_rebuilds_the_full_identity(self) -> None:
        ledger = build()
        calls = []
        original = type(ledger).identity
        type(ledger).identity = lambda self: (calls.append(1), original(self))[1]  # type: ignore[method-assign,assignment]
        try:
            ledger_view_v1(ledger)
        finally:
            type(ledger).identity = original  # type: ignore[method-assign]
        self.assertEqual(calls, [], "projecting a verified ledger must not re-derive every trade payload per field")

    def test_the_module_has_no_network_or_provider_import(self) -> None:
        tree = ast.parse(Path(module.__file__).read_text())
        imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertFalse({i for i in imported if i.split(".")[0] in {"requests", "httpx", "urllib", "socket", "aiohttp"}})


if __name__ == "__main__":
    unittest.main()
