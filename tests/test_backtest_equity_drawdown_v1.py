import ast
import dataclasses
import decimal
import unittest
from decimal import Decimal as D
from pathlib import Path

from tests.test_backtest_trade_ledger_v1 import CLOSES, COSTS, EXPOSURES, build
from trade_platform import backtest_equity_drawdown_v1 as module
from trade_platform.backtest_equity_drawdown_v1 import (
    EquityEvidenceError,
    PersistedVectorResultV1,
    build_equity_drawdown_v1,
    equity_drawdown_view_v1,
)
from trade_platform.evidence_tier_authority_v1 import EvidenceTierV1
from trade_platform.research import run_vectorized_backtest


def wire(closes=CLOSES, exposures=EXPOSURES):
    result = run_vectorized_backtest(list(closes), list(exposures), COSTS)
    return result, {
        "period_returns": [str(x) for x in result.period_returns], "equity_curve": [str(x) for x in result.equity_curve],
        "max_drawdown": str(result.max_drawdown), "total_return": str(result.total_return),
    }


def evidence(closes=CLOSES, exposures=EXPOSURES, tier=EvidenceTierV1.T0_SYNTHETIC):
    ledger = build(closes=closes, exposures=exposures, tier=tier)
    result, payload = wire(closes, exposures)
    return ledger, result, payload, build_equity_drawdown_v1(ledger, PersistedVectorResultV1.from_wire(payload))


class ReconciliationTests(unittest.TestCase):
    def test_series_reproduces_the_engine_curve_and_max_drawdown_exactly(self) -> None:
        _, result, _, ev = evidence()
        self.assertEqual([p.strategy_equity for p in ev.series], list(result.equity_curve))
        self.assertEqual(ev.summary.max_drawdown, result.max_drawdown)
        self.assertEqual(ev.reconciliation.max_equity_difference_to_engine, D(0))
        self.assertEqual(ev.reconciliation.max_drawdown_difference_to_engine, D(0))
        self.assertEqual(ev.bar_count, len(CLOSES))
        self.assertEqual(len(ev.series), len(CLOSES))

    def test_realized_balance_is_a_step_function_that_meets_the_equity_when_each_trade_is_realized(self) -> None:
        ledger, _, _, ev = evidence()
        self.assertEqual(ev.reconciliation.realization_checkpoints, 3)
        series = ev.series
        # trade 0 holds periods 2-3 and pays its exit cost in period 4: nothing realised before bar 4
        self.assertEqual([p.realized_balance for p in series[:4]], [D(1)] * 4)
        self.assertNotEqual(series[2].realized_balance, series[2].strategy_equity)
        self.assertEqual(series[4].realized_balance, D(1) * (D(1) + ledger.trades[0].net_return))
        self.assertLessEqual(abs(series[4].realized_balance - series[4].strategy_equity), ev.reconciliation.bound)
        # a resize is realised in the bar where the first leg ends, not after the next period
        self.assertEqual(ledger.trades[1].exit_cost_attribution.value, "IN_NEXT_ENTRY")

    def test_open_exposure_at_the_end_is_in_equity_but_not_in_the_realized_balance(self) -> None:
        ledger, _, _, ev = evidence()
        self.assertTrue(ev.summary.open_exposure_at_end)
        self.assertEqual(ledger.trades[-1].status.value, "OPEN_AT_END_OF_DATA")
        self.assertNotEqual(ev.summary.final_realized_balance, ev.summary.final_strategy_equity)
        self.assertEqual(ev.series[-1].exposure, D(1))

    def test_a_series_that_ends_flat_has_no_open_exposure_and_equal_closing_values(self) -> None:
        exposures = [D(x) for x in ("0", "1", "1", "0", "0", "0", "0", "0", "0", "0", "0", "0")]
        _, _, _, ev = evidence(exposures=exposures)
        self.assertFalse(ev.summary.open_exposure_at_end)
        self.assertLessEqual(abs(ev.summary.final_realized_balance - ev.summary.final_strategy_equity), ev.reconciliation.bound)

    def test_per_period_exposure_is_the_position_carried_into_each_bar(self) -> None:
        _, _, _, ev = evidence()
        self.assertEqual([p.exposure for p in ev.series], [D(0)] + list(EXPOSURES[:-1]))

    def test_drawdown_follows_the_declared_bar_close_series(self) -> None:
        _, _, _, ev = evidence()
        peak = D(0)
        for point in ev.series:
            peak = max(peak, point.strategy_equity)
            self.assertEqual(point.drawdown, point.strategy_equity / peak - 1)
        trough = ev.series[ev.summary.trough_bar_index]
        self.assertEqual(trough.drawdown, ev.summary.max_drawdown)
        self.assertEqual(ev.series[ev.summary.peak_bar_index].strategy_equity, max(
            p.strategy_equity for p in ev.series[: ev.summary.trough_bar_index + 1]))
        self.assertLess(ev.summary.max_drawdown, 0)

    def test_a_series_without_trades_is_flat_with_no_drawdown(self) -> None:
        _, _, _, ev = evidence(exposures=[D(0)] * len(CLOSES))
        self.assertTrue(all(p.strategy_equity == 1 and p.drawdown == 0 and p.realized_balance == 1 for p in ev.series))
        self.assertEqual((ev.summary.max_drawdown, ev.summary.recovered_at_bar_index), (D(0), None))


class LabelTests(unittest.TestCase):
    def test_closed_trade_balance_is_never_labelled_mark_to_market_and_intraperiod_risk_is_unavailable(self) -> None:
        _, _, _, ev = evidence()
        view = equity_drawdown_view_v1(ev)
        self.assertEqual(view["realized_balance_basis"], "CLOSED_TRADES_ONLY_NOT_MARK_TO_MARKET")
        self.assertIn("INCLUDING_OPEN_EXPOSURE", view["strategy_equity_basis"])
        self.assertEqual(view["valuation_frequency"], "BAR_CLOSE")
        self.assertEqual(view["intraperiod_risk"]["state"], "UNAVAILABLE")
        self.assertEqual(view["bar_timestamps"]["state"], "UNAVAILABLE")
        self.assertNotIn("mark_to_market", str(view["series"][0]).lower())
        self.assertTrue(any("not mark-to-market" in text for text in view["limitations"]))

    def test_tier_ceiling_is_inherited_from_the_ledger(self) -> None:
        for tier in (EvidenceTierV1.T0_SYNTHETIC, EvidenceTierV1.T1_RETROSPECTIVE):
            ledger, _, _, ev = evidence(tier=tier)
            self.assertEqual((ev.evidence_tier, ev.claim_ceiling), (tier.value, ledger.claim_ceiling))

    def test_building_does_not_rederive_the_ledgers_full_identity(self) -> None:
        ledger = build()
        _, payload = wire()
        calls = []
        original = type(ledger).identity
        type(ledger).identity = lambda self: (calls.append(1), original(self))[1]  # type: ignore[method-assign,assignment]
        try:
            build_equity_drawdown_v1(ledger, PersistedVectorResultV1.from_wire(payload))
        finally:
            type(ledger).identity = original  # type: ignore[method-assign]
        self.assertEqual(calls, [])

    def test_unavailable_view_carries_a_reason_and_no_series(self) -> None:
        view = equity_drawdown_view_v1(None, reason="NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT")
        self.assertEqual((view["state"], view["series"]), ("UNAVAILABLE", []))
        self.assertIn("NO_TRADE_LEDGER", view["reason"])


class FailClosedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = build()
        _, self.payload = wire()

    def attempt(self, payload):
        return build_equity_drawdown_v1(self.ledger, PersistedVectorResultV1.from_wire(payload))

    def test_period_returns_that_are_not_the_ledgers_series_are_refused(self) -> None:
        payload = dict(self.payload, period_returns=list(self.payload["period_returns"]))
        payload["period_returns"][3] = "0.5"
        with self.assertRaisesRegex(EquityEvidenceError, "not_the_series_the_ledger_reconciled"):
            self.attempt(payload)

    def test_a_tampered_equity_curve_is_refused(self) -> None:
        curve = list(self.payload["equity_curve"])
        curve[-1] = str(D(curve[-1]) + D("0.001"))
        with self.assertRaisesRegex(EquityEvidenceError, "recomputed_equity_differs_from_engine_curve"):
            self.attempt(dict(self.payload, equity_curve=curve))

    def test_a_tampered_max_drawdown_is_refused(self) -> None:
        with self.assertRaisesRegex(EquityEvidenceError, "recomputed_drawdown_differs"):
            self.attempt(dict(self.payload, max_drawdown="-0.5"))

    def test_missing_or_misaligned_evidence_is_refused(self) -> None:
        for bad, reason in ((None, "vector_result_missing"), ({"period_returns": []}, "vector_result_incomplete"),
                            (dict(self.payload, equity_curve=self.payload["equity_curve"][:-1]), "series_length")):
            with self.subTest(reason=reason), self.assertRaisesRegex(EquityEvidenceError, reason):
                self.attempt(bad)

    def test_a_curve_that_does_not_start_at_one_is_refused(self) -> None:
        curve = list(self.payload["equity_curve"])
        curve[0] = "2"
        with self.assertRaisesRegex(EquityEvidenceError, "equity_curve_must_start_at_one"):
            self.attempt(dict(self.payload, equity_curve=curve))

    def test_a_ledger_whose_trade_return_does_not_follow_the_periods_is_refused(self) -> None:
        trade = dataclasses.replace(self.ledger.trades[0], net_return=self.ledger.trades[0].net_return + D("0.01"))
        broken = dataclasses.replace(self.ledger, trades=(trade, *self.ledger.trades[1:]))
        with self.assertRaisesRegex(EquityEvidenceError, "trade_net_return_differs_from_the_period_returns"):
            build_equity_drawdown_v1(broken, PersistedVectorResultV1.from_wire(self.payload))

    def test_non_positive_equity_is_refused(self) -> None:
        result, payload = wire(exposures=[D(x) for x in ("0", "50", "50", "50", "50", "0", "0", "0", "0", "0", "0", "0")],
                               closes=[D(x) for x in ("100", "100", "10", "10", "10", "10", "10", "10", "10", "10", "10", "10")])
        ledger = build(closes=[D(x) for x in ("100", "100", "10", "10", "10", "10", "10", "10", "10", "10", "10", "10")],
                       exposures=[D(x) for x in ("0", "50", "50", "50", "50", "0", "0", "0", "0", "0", "0", "0")])
        self.assertLessEqual(min(result.equity_curve), 0)
        with self.assertRaisesRegex(EquityEvidenceError, "strategy_equity_not_positive"):
            build_equity_drawdown_v1(ledger, PersistedVectorResultV1.from_wire(payload))


class DeterminismTests(unittest.TestCase):
    def test_hash_is_stable_and_independent_of_the_ambient_decimal_context(self) -> None:
        _, _, payload, first = evidence()
        ledger, vector = build(), PersistedVectorResultV1.from_wire(payload)
        with decimal.localcontext() as ambient:
            ambient.prec = 6
            ambient.rounding = decimal.ROUND_DOWN
            second = build_equity_drawdown_v1(ledger, vector)
        self.assertEqual((first.content_hash, first.evidence_id), (second.content_hash, second.evidence_id))

    def test_a_different_series_changes_the_hash(self) -> None:
        self.assertNotEqual(evidence()[3].content_hash,
                            evidence(exposures=[D(0)] * len(CLOSES))[3].content_hash)

    def test_values_are_canonical_text_without_float(self) -> None:
        point = evidence()[3].series[5].payload()
        self.assertTrue(all(isinstance(point[k], str) for k in ("exposure", "strategy_equity", "drawdown", "realized_balance")))
        source = Path(module.__file__).read_text()
        tree = ast.parse(source)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        self.assertNotIn("float", names)
        imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertFalse(imported & {"requests", "httpx", "socket", "subprocess", "random"})


if __name__ == "__main__":
    unittest.main()
