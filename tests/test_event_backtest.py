import unittest
from dataclasses import MISSING, fields, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext

from trade_platform.corporate_actions import CorporateAction, CorporateActionType
from trade_platform.domain import OrderSide
from trade_platform.event_backtest import (
    EventBacktestResult,
    EventBacktestValidationError,
    EventDrivenBacktester,
    ExecutionAssumptions,
    MarketEvent,
    OrderRequest,
    SimulatedFill,
    SimulatedOrderStatus,
    SimulatedOrderType,
    create_order,
)

UTC = timezone.utc
T0 = datetime(2025, 1, 2, 14, 30, tzinfo=UTC)


def event(seconds: int, *, bid: str = "100", ask: str = "101", volume: str = "100", open: bool = True) -> MarketEvent:
    return MarketEvent("US:NYSE:SPY", T0 + timedelta(seconds=seconds), Decimal(bid), Decimal(ask), Decimal(volume), open)


def backtester(*, participation: str = "1", impact: str = "0", latency: timedelta = timedelta(0), commission: str = "0", fee: str = "0", cash: str = "0") -> EventDrivenBacktester:
    """A frictionless engine unless the test states otherwise."""
    assumptions = ExecutionAssumptions(latency=latency, maximum_participation=Decimal(participation), commission_bps=Decimal(commission), fixed_fee=Decimal(fee), impact_coefficient=Decimal(impact))
    return EventDrivenBacktester(assumptions, initial_cash=Decimal(cash), cash_currency="USD")


def market(side: OrderSide, quantity: str) -> OrderRequest:
    return create_order("US:NYSE:SPY", side, SimulatedOrderType.MARKET, Decimal(quantity), T0)


def limited(side: OrderSide, quantity: str, limit: str) -> OrderRequest:
    return create_order("US:NYSE:SPY", side, SimulatedOrderType.LIMIT, Decimal(quantity), T0, limit_price=Decimal(limit))


def notional(fills: tuple[SimulatedFill, ...], side: OrderSide) -> Decimal:
    return sum((fill.quantity * fill.price for fill in fills if fill.side is side), Decimal("0"))


class EventDrivenBacktesterTests(unittest.TestCase):
    def test_market_order_respects_latency_partial_fills_spread_impact_and_fees(self) -> None:
        engine = backtester(latency=timedelta(seconds=1), participation="0.5", commission="10", fee="1", impact="0.1")
        order = create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("75"), T0)
        engine.submit(order)
        self.assertEqual(engine.process(event(0)), ())
        first = engine.process(event(1))
        self.assertEqual(first[0].quantity, Decimal("50"))
        self.assertEqual(first[0].price, Decimal("108.141778489985"))
        self.assertEqual(first[0].fee, Decimal("6.407088924500"))
        second = engine.process(event(2))
        self.assertEqual(second[0].quantity, Decimal("25"))
        result = engine.result()
        self.assertEqual(result.orders[0].status, SimulatedOrderStatus.FILLED)
        self.assertEqual(len(result.fills), 2)
        self.assertLess(result.net_cash_change, Decimal("0"))

    def test_limit_stop_and_stop_limit_follow_quote_semantics(self) -> None:
        engine = backtester()
        limit = create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.LIMIT, Decimal("1"), T0, limit_price=Decimal("100"))
        stop = create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.STOP, Decimal("1"), T0, stop_price=Decimal("105"))
        stop_limit = create_order("US:NYSE:SPY", OrderSide.SELL, SimulatedOrderType.STOP_LIMIT, Decimal("1"), T0, stop_price=Decimal("98"), limit_price=Decimal("99"))
        for order in (limit, stop, stop_limit):
            engine.submit(order)
        self.assertEqual(engine.process(event(1)), ())
        self.assertEqual(len(engine.process(event(2, bid="99", ask="100"))), 1)  # buy limit at ask 100
        self.assertEqual(len(engine.process(event(3, bid="104", ask="105"))), 1)  # buy stop at ask 105
        self.assertEqual(len(engine.process(event(4, bid="98", ask="99"))), 0)  # stop-limit triggers but bid below limit
        self.assertEqual(len(engine.process(event(5, bid="99", ask="100"))), 1)
        self.assertTrue(all(order.status is SimulatedOrderStatus.FILLED for order in engine.result().orders))

    def test_expiry_closed_sessions_cancellation_and_time_regression_are_explicit(self) -> None:
        engine = backtester()
        order = create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("1"), T0, expires_at=T0 + timedelta(seconds=2))
        engine.submit(order)
        self.assertEqual(engine.process(event(1, open=False)), ())
        self.assertEqual(engine.process(event(2)), ())
        self.assertEqual(engine.result().orders[0].status, SimulatedOrderStatus.EXPIRED)
        cancelled = create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("1"), T0 + timedelta(seconds=3))
        self.assertEqual(engine.cancel(engine.submit(cancelled).order_id).status, SimulatedOrderStatus.CANCELLED)
        with self.assertRaises(EventBacktestValidationError):
            engine.process(event(1))

    def test_invalid_order_contract_is_rejected(self) -> None:
        with self.assertRaises(EventBacktestValidationError):
            create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.LIMIT, Decimal("1"), T0)
        with self.assertRaises(EventBacktestValidationError):
            backtester(participation="0")

    def test_portfolio_accounting_and_corporate_actions_are_applied_once(self) -> None:
        engine = backtester(cash="1000")
        order = create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("10"), T0)
        engine.submit(order)
        engine.process(event(1, bid="99", ask="100"))
        action_time = T0 + timedelta(days=1)
        split = CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, T0, action_time, T0, "fixture", "split", ratio=Decimal("2"))
        dividend = CorporateAction("US:NYSE:SPY", CorporateActionType.CASH_DIVIDEND, T0, action_time + timedelta(seconds=1), T0, "fixture", "dividend", amount_per_share=Decimal("1"), currency="USD")
        engine.apply_corporate_actions([split, dividend], as_of=dividend.effective_at)
        engine.apply_corporate_actions([split, dividend], as_of=dividend.effective_at)
        result = engine.result()
        self.assertEqual((result.positions[0].quantity, result.positions[0].average_cost, result.cash.amount), (Decimal("20"), Decimal("50"), Decimal("20")))
        with self.assertRaisesRegex(EventBacktestValidationError, "future_corporate_action"):
            engine.apply_corporate_actions([CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, T0, action_time + timedelta(days=1), T0, "fixture", "future", ratio=Decimal("2"))], as_of=action_time)

    def test_orders_filled_by_one_event_share_its_participation_cap(self) -> None:
        engine = backtester(participation="0.1")
        for _ in range(3):
            engine.submit(create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("6"), T0))
        self.assertEqual([fill.quantity for fill in engine.process(event(1))], [Decimal("6"), Decimal("4")])
        self.assertEqual(engine.process(event(1)), ())  # the same event offers no fresh volume
        self.assertEqual([fill.quantity for fill in engine.process(event(2))], [Decimal("2"), Decimal("6")])

    def test_a_limit_order_never_fills_through_its_limit_after_impact(self) -> None:
        for side, at_touch, inside in ((OrderSide.BUY, "101", "104.03"), (OrderSide.SELL, "100", "97")):
            engine = backtester(impact="0.1")
            engine.submit(limited(side, "50", at_touch))
            self.assertEqual(engine.process(event(1)), ())
            engine = backtester(impact="0.1")
            engine.submit(limited(side, "50", inside))
            (fill,) = engine.process(event(1))
            # The marginal unit reaches 3 % of headroom at (0.03 / (1.5 * 0.1))^2 = 4 % of the event volume,
            # where the average impact is 0.1 * sqrt(0.04) = 2 %.
            self.assertEqual(fill.quantity, Decimal("4"))
            self.assertEqual(fill.price, Decimal("103.02") if side is OrderSide.BUY else Decimal("98"))

    def test_a_stop_is_triggered_only_by_its_own_open_session_quote(self) -> None:
        engine = backtester()
        engine.submit(create_order("US:NYSE:SPY", OrderSide.SELL, SimulatedOrderType.STOP, Decimal("1"), T0, stop_price=Decimal("90")))
        engine.process(MarketEvent("CRYPTO:ETHUSDT", T0 + timedelta(seconds=1), Decimal("5"), Decimal("6"), Decimal("100")))
        engine.process(event(2, bid="80", ask="81", open=False))
        self.assertFalse(engine.result().orders[0].triggered)
        self.assertEqual(engine.process(event(3)), ())
        self.assertEqual(len(engine.process(event(4, bid="90", ask="91"))), 1)

    def test_an_impact_that_would_price_a_sale_at_or_below_zero_is_refused(self) -> None:
        engine = backtester(impact="1")
        engine.submit(create_order("US:NYSE:SPY", OrderSide.SELL, SimulatedOrderType.MARKET, Decimal("100"), T0))
        with self.assertRaisesRegex(EventBacktestValidationError, "impact_model_yields_non_positive_price"):
            engine.process(event(1))

    # --- explicit assumptions -------------------------------------------------

    def test_no_execution_assumption_or_portfolio_input_has_a_default(self) -> None:
        self.assertTrue(all(item.default is MISSING and item.default_factory is MISSING for item in fields(ExecutionAssumptions)))
        with self.assertRaises(TypeError):
            ExecutionAssumptions()  # type: ignore[call-arg]
        assumptions = ExecutionAssumptions(timedelta(0), Decimal("1"), Decimal("0"), Decimal("0"), Decimal("0"))
        with self.assertRaises(TypeError):
            EventDrivenBacktester(assumptions)  # type: ignore[call-arg]

    def test_non_finite_inputs_fail_closed(self) -> None:
        for bad in ("NaN", "Infinity"):
            with self.assertRaisesRegex(EventBacktestValidationError, "invalid_execution_assumptions"):
                backtester(impact=bad)
            with self.assertRaisesRegex(EventBacktestValidationError, "invalid_order"):
                market(OrderSide.BUY, bad)
            with self.assertRaisesRegex(EventBacktestValidationError, "invalid_market_event"):
                backtester().process(event(1, ask=bad))

    # --- deterministic identity -----------------------------------------------

    @staticmethod
    def _busy_run(*, fee: str = "0.01") -> EventBacktestResult:
        engine = backtester(participation="0.3", impact="0.07", commission="3", fee=fee, cash="100000")
        for request in (market(OrderSide.BUY, "7"), market(OrderSide.BUY, "7"), limited(OrderSide.BUY, "31", "104"), market(OrderSide.SELL, "11")):
            engine.submit(request)
        for second in range(1, 5):
            engine.process(event(second, bid=f"{100 + second}.{second}", ask=f"{101 + second}.7", volume="37"))
        return engine.result()

    def test_the_same_inputs_reproduce_ids_and_the_whole_result(self) -> None:
        first = self._busy_run()
        self.assertGreater(len(first.fills), 4)
        with localcontext() as context:
            context.prec = 9  # the caller's decimal context must not reach the evidence
            second = self._busy_run()
        self.assertEqual(first, second)
        self.assertEqual(repr(first), repr(second))

    def test_identical_orders_and_fills_stay_distinct(self) -> None:
        result = self._busy_run()
        self.assertEqual(len({order.order_id for order in result.orders}), 4)
        self.assertEqual(len({fill.fill_id for fill in result.fills}), len(result.fills))
        other = self._busy_run(fee="0.02")
        self.assertFalse({order.order_id for order in result.orders} & {order.order_id for order in other.orders})

    def test_numerically_equal_inputs_have_one_identity(self) -> None:
        self.assertEqual(backtester().submit(market(OrderSide.BUY, "1")).order_id, backtester(fee="0.00").submit(market(OrderSide.BUY, "1.000")).order_id)

    # --- recorded scale -------------------------------------------------------

    def test_recorded_values_have_the_numeric_scale_and_round_against_the_account(self) -> None:
        engine = backtester(participation="0.3", impact="0.07", commission="3", fee="0", cash="1000")
        engine.submit(market(OrderSide.BUY, "1"))
        engine.submit(market(OrderSide.SELL, "1"))
        buy, sell = engine.process(event(1, volume="7"))
        with localcontext() as context:
            context.prec = 50
            impact = Decimal("0.07") * (Decimal("1") / Decimal("7")).sqrt()
            exact_buy, exact_sell = 101 * (1 + impact), 100 * (1 - impact)
            quantum = Decimal("1E-12")
            self.assertTrue(exact_buy < buy.price < exact_buy + quantum)
            self.assertTrue(exact_sell - quantum < sell.price < exact_sell)
            self.assertTrue(buy.price * Decimal("0.0003") <= buy.fee < buy.price * Decimal("0.0003") + quantum)
            self.assertLessEqual(engine.result().net_cash_change, sell.price - buy.price - buy.fee - sell.fee)
        result = engine.result()
        self.assertEqual(result.cash.amount, Decimal("1000") + result.net_cash_change)
        recorded = [result.cash.amount, result.net_cash_change, result.total_fees]
        recorded += [value for fill in result.fills for value in (fill.quantity, fill.price, fill.fee)]
        self.assertTrue(all(value.as_tuple().exponent == -12 for value in recorded), recorded)

    def test_a_partial_fill_never_exceeds_the_participation_cap(self) -> None:
        volume = "0.0000000000199"  # 13 decimals: half of it is not representable
        engine = backtester(participation="0.5")
        engine.submit(market(OrderSide.BUY, "1"))
        (fill,) = engine.process(event(1, volume=volume))
        self.assertEqual(fill.quantity, Decimal("0.000000000009"))
        self.assertEqual(engine.process(event(1, volume=volume)), ())

    def test_instructions_beyond_the_recorded_scale_are_rejected_not_altered(self) -> None:
        with self.assertRaisesRegex(EventBacktestValidationError, "order_value_exceeds_recorded_scale"):
            market(OrderSide.BUY, "0.0000000000001")
        with self.assertRaisesRegex(EventBacktestValidationError, "order_value_exceeds_recorded_scale"):
            limited(OrderSide.BUY, "1", "100.0000000000001")
        with self.assertRaisesRegex(EventBacktestValidationError, "value_not_representable"):
            market(OrderSide.BUY, "1E18")
        with self.assertRaisesRegex(EventBacktestValidationError, "initial_cash_exceeds_recorded_scale"):
            backtester(cash="0.0000000000001")

    def test_a_corporate_action_leaves_recorded_values_rounded_down(self) -> None:
        engine = backtester(cash="1000")
        engine.submit(market(OrderSide.BUY, "1"))
        engine.process(event(1, bid="100", ask="100"))
        at = T0 + timedelta(days=1)
        engine.apply_corporate_actions([CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, T0, at, T0, "fixture", "ratio", ratio=Decimal("0.6666667"))], as_of=at)
        (position,) = engine.result().positions
        self.assertEqual((position.quantity, position.average_cost), (Decimal("0.666666700000"), Decimal("149.999992500001")))
        later = at + timedelta(days=1)
        engine.apply_corporate_actions([CorporateAction("US:NYSE:SPY", CorporateActionType.SPLIT, T0, later, T0, "fixture", "reverse", ratio=Decimal("0.0000011"))], as_of=later)
        self.assertEqual(engine.result().positions[0].quantity, Decimal("0.000000733333"))  # 0.00000073333337 units

    # --- path-consistent impact -----------------------------------------------

    def test_splitting_an_order_within_one_event_does_not_change_its_cost(self) -> None:
        for side in OrderSide:
            single = backtester(impact="0.13")
            single.submit(market(side, "60"))
            whole = notional(single.process(event(1)), side)
            for pieces in (("30", "30"), ("1", "59"), ("59", "1"), ("0.5",) * 120):
                split = backtester(impact="0.13")
                for piece in pieces:
                    split.submit(market(side, piece))
                fills = split.process(event(1))
                self.assertEqual(sum(fill.quantity for fill in fills), Decimal("60"))
                difference = notional(fills, side) - whole
                self.assertLessEqual(abs(difference), Decimal("60") * Decimal("1E-12"))
                later_is_worse = fills[-1].price > fills[0].price if side is OrderSide.BUY else fills[-1].price < fills[0].price
                self.assertTrue(later_is_worse)

    def test_reprocessing_an_event_continues_its_impact_path(self) -> None:
        engine = backtester(impact="0.13")
        engine.submit(market(OrderSide.BUY, "30"))
        first = engine.process(event(1))
        engine.submit(replace(market(OrderSide.BUY, "30"), submitted_at=T0 + timedelta(seconds=1)))
        second = engine.process(event(1))
        self.assertGreater(second[0].price, first[0].price)
        single = backtester(impact="0.13")
        single.submit(market(OrderSide.BUY, "60"))
        self.assertAlmostEqual(notional(first + second, OrderSide.BUY), notional(single.process(event(1)), OrderSide.BUY), places=9)

    def test_splitting_a_limit_order_changes_neither_its_quantity_nor_its_cost(self) -> None:
        for side, limit in ((OrderSide.BUY, "104.03"), (OrderSide.SELL, "97")):
            single, split = backtester(impact="0.1"), backtester(impact="0.1")
            single.submit(limited(side, "9", limit))
            for piece in ("1", "2", "1.5", "4.5"):
                split.submit(limited(side, piece, limit))
            whole, parts = single.process(event(1)), split.process(event(1))
            self.assertEqual(sum(fill.quantity for fill in parts), whole[0].quantity)
            self.assertAlmostEqual(notional(parts, side), notional(whole, side), places=10)
            self.assertTrue(all(fill.price <= Decimal(limit) if side is OrderSide.BUY else fill.price >= Decimal(limit) for fill in parts))

    def test_a_limit_order_sees_the_volume_market_orders_already_took(self) -> None:
        engine = backtester(impact="0.1")
        engine.submit(market(OrderSide.BUY, "3"))
        engine.submit(limited(OrderSide.BUY, "9", "104.03"))
        self.assertEqual([fill.quantity for fill in engine.process(event(1))], [Decimal("3"), Decimal("1")])
        engine = backtester(impact="0.1")
        engine.submit(market(OrderSide.BUY, "5"))
        engine.submit(limited(OrderSide.BUY, "9", "104.03"))
        self.assertEqual(len(engine.process(event(1))), 1)

    def test_limit_and_cap_hold_for_awkward_values(self) -> None:
        for index in range(1, 60):
            volume, coefficient = Decimal(index * 7919) / Decimal("977"), Decimal(index) / Decimal("613")
            for side in OrderSide:
                sign = 1 if side is OrderSide.BUY else -1
                limit = (Decimal("100") * (1 + sign * Decimal(index) / Decimal("997"))).quantize(Decimal("1E-12"))
                engine = backtester(participation="0.37", impact=str(coefficient))
                for _ in range(4):
                    engine.submit(limited(side, "33.333333333333", str(limit)))
                fills = engine.process(event(1, bid="100", ask="100", volume=str(volume)))
                self.assertTrue(fills)
                self.assertTrue(all(sign * fill.price <= sign * limit for fill in fills))
                self.assertLessEqual(sum(fill.quantity for fill in fills), volume * Decimal("0.37"))

    def test_opposite_sides_share_the_cap_but_never_subsidise_each_other(self) -> None:
        alone = backtester(impact="0.1")
        alone.submit(market(OrderSide.SELL, "40"))
        (sale_alone,) = alone.process(event(1))
        both = backtester(impact="0.1", participation="0.7")
        both.submit(market(OrderSide.BUY, "40"))
        both.submit(market(OrderSide.SELL, "40"))
        purchase, sale = both.process(event(1))
        self.assertEqual((purchase.quantity, sale.quantity), (Decimal("40"), Decimal("30")))
        unaffected = backtester(impact="0.1")
        unaffected.submit(market(OrderSide.SELL, "30"))
        self.assertEqual(sale.price, unaffected.process(event(1))[0].price)
        self.assertLess(sale_alone.price, sale.price)

    def test_a_refused_sale_is_refused_however_it_is_split(self) -> None:
        for pieces in (("100",), ("50", "50"), ("1",) * 100):
            engine = backtester(impact="0.9")  # average price stays positive at full volume, the last unit's does not
            for piece in pieces:
                engine.submit(market(OrderSide.SELL, piece))
            with self.assertRaisesRegex(EventBacktestValidationError, "impact_model_yields_non_positive_price"):
                engine.process(event(1))

    # --- event atomicity and order dating -------------------------------------

    def test_an_order_cannot_be_dated_before_a_processed_event(self) -> None:
        engine = backtester(latency=timedelta(seconds=5))
        engine.process(event(10))
        with self.assertRaisesRegex(EventBacktestValidationError, "order_predates_last_event"):
            engine.submit(market(OrderSide.BUY, "1"))
        self.assertEqual(engine.result().orders, ())
        engine.submit(create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("1"), T0 + timedelta(seconds=10)))
        self.assertEqual(engine.process(event(14)), ())
        self.assertEqual(len(engine.process(event(15))), 1)

    def test_a_refused_event_leaves_no_trace(self) -> None:
        def prepared() -> EventDrivenBacktester:
            engine = backtester(impact="0.9", cash="5000", participation="1")
            engine.submit(market(OrderSide.BUY, "20"))
            engine.submit(limited(OrderSide.BUY, "5", "90"))
            engine.process(event(1))
            engine.submit(create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.MARKET, Decimal("1"), T0 + timedelta(seconds=1)))
            engine.submit(create_order("US:NYSE:SPY", OrderSide.BUY, SimulatedOrderType.STOP, Decimal("1"), T0 + timedelta(seconds=1), stop_price=Decimal("100")))
            return engine

        engine, reference = prepared(), prepared()
        refused = engine.submit(create_order("US:NYSE:SPY", OrderSide.SELL, SimulatedOrderType.MARKET, Decimal("90"), T0 + timedelta(seconds=1)))
        before = engine.result()
        for _ in range(2):
            with self.assertRaisesRegex(EventBacktestValidationError, "non_positive_price"):
                engine.process(event(2))
            self.assertEqual(engine.result(), before)
        with self.assertRaisesRegex(EventBacktestValidationError, "invalid_market_event"):
            engine.process(event(3, bid="0"))
        self.assertEqual(engine.result(), before)
        engine.cancel(refused.order_id)
        self.assertEqual([(fill.quantity, fill.price) for fill in engine.process(event(2))], [(fill.quantity, fill.price) for fill in reference.process(event(2))])

    def test_part_of_a_remainder_can_be_cancelled(self) -> None:
        engine = backtester(participation="0.1")
        order = engine.submit(market(OrderSide.BUY, "25"))
        engine.process(event(1))
        with self.assertRaisesRegex(EventBacktestValidationError, "invalid_cancel_quantity"):
            engine.cancel(order.order_id, Decimal("15.1"))
        self.assertEqual(engine.cancel(order.order_id, Decimal("12")).remaining_quantity, Decimal("3"))
        self.assertEqual(engine.open_orders("US:NYSE:SPY")[0].status, SimulatedOrderStatus.PARTIALLY_FILLED)
        self.assertEqual(engine.process(event(2))[0].quantity, Decimal("3"))
        self.assertEqual((engine.position("US:NYSE:SPY"), engine.open_orders("US:NYSE:SPY")), (Decimal("13"), ()))
        with self.assertRaisesRegex(EventBacktestValidationError, "order_not_cancellable"):
            engine.cancel(order.order_id)
