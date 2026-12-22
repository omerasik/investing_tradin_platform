"""Independent reconciliation evidence for research and event-driven simulation outputs.

Golden-run identity: ``payload_digest`` (``golden-run-digest-v2``) covers the inputs, the event execution model
version and the outcome; ``artifact_id`` is derived from it. Identical evidence therefore has an identical ID and
digest, and ``created_at`` is a wall-clock record outside both. Reports stored before v2 carry a random ID and a
digest of the inputs alone (without the terms of the corporate actions); they stay readable, are not
re-verified, and their digests are not comparable with v2 ones.

Realistic-run rebalancing (``net-open-orders-v1``): at each bar the order is ``target - held - open``, where ``open``
is the signed unfilled quantity of every order still working, so nothing is ordered twice. When that correction
opposes what is open, orders already resting at the market are cut back first, newest first, and only the
rest is ordered; an order in transit cannot be recalled, so it is offset by a new order instead. A split or
symbol change cancels the working orders, whose units no longer exist. A cut-back takes effect at once, which
is the one place where the configured latency is not applied.

A divergence counts as explained only when it is verified:

* the frictionless control (same quotes at mid, no latency, cost, impact or liquidity limit) matches the vector
  result, so the divergence comes from the execution assumptions and not from the data or the accounting;
* at the end ``held + open`` equals the last target exactly, so any missing exposure is an order still open; and
* removing one assumption from the run changes the outcome. Only such an assumption is named as an explanation.
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal
from pathlib import Path
from uuid import UUID, uuid5

from .corporate_actions import CorporateAction, CorporateActionType
from .domain import OrderSide, utc_now
from .event_backtest import (
    EXECUTION_MODEL_VERSION,
    QUANTUM,
    EventBacktestValidationError,
    EventDrivenBacktester,
    ExecutionAssumptions,
    MarketEvent,
    SimulatedFill,
    SimulatedOrder,
    SimulatedOrderStatus,
    SimulatedOrderType,
    canonical_decimal,
    create_order,
    quantize_to_scale,
)
from .paper_execution import PaperOrder, Position
from .research import BacktestResult, CostModel, run_vectorized_backtest

_NAMESPACE = UUID("b2c0b2de-3b0c-5b3a-8d0b-6a4f0f6f3c11")
_DIGEST_SCHEMA = "golden-run-digest-v2"
# A golden run accounts for one unit of normalized equity, held in the currency its dividend actions must name.
_GOLDEN_EQUITY = Decimal("1")
_GOLDEN_CURRENCY = "USD"
_REBALANCE_RULE = "net-open-orders-v1"
_FRICTIONLESS = ExecutionAssumptions(latency=timedelta(0), maximum_participation=Decimal("1"), commission_bps=Decimal("0"), fixed_fee=Decimal("0"), impact_coefficient=Decimal("0"))
# Volume of the control run, where liquidity must never bind; the engine records at most 18 integer digits.
_UNLIMITED_VOLUME = Decimal("1E17")

@dataclass(frozen=True, slots=True)
class CrossEngineReport:
    reconciled: bool
    differences: tuple[str, ...]
    vector_final_equity: Decimal
    event_final_equity: Decimal
    # None: the report does not say which tolerance decided it.
    tolerance: Decimal | None = None
    timestamp_tolerance: timedelta | None = None


@dataclass(frozen=True, slots=True)
class IndependentBarEngineReport:
    """Comparison with an independently implemented close-to-close engine.

    It validates research accounting, not execution quality.  The event-driven
    reconciliation below remains the stronger execution validation boundary.
    """

    reconciled: bool
    differences: tuple[str, ...]
    vector_final_equity: Decimal
    independent_final_equity: Decimal
    vector_turnover: Decimal
    independent_turnover: Decimal
    tolerance: Decimal | None = None


class GoldenRunValidationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class GoldenMarketBar:
    """An immutable raw execution quote paired with its total-return research close."""

    occurred_at: datetime
    adjusted_close: Decimal
    bid: Decimal
    ask: Decimal
    available_volume: Decimal
    instrument_id: str | None = None

    def validate(self, instrument_id: str, *, require_single_price: bool = True) -> None:
        if not instrument_id.strip() or (self.instrument_id is not None and not self.instrument_id.strip()) or self.occurred_at.tzinfo is None or self.adjusted_close <= 0:
            raise GoldenRunValidationError("invalid_golden_market_bar")
        # A golden run has deliberately exact close-auction semantics. Any spread,
        # latency, fee or impact belongs in a separate pessimistic event scenario.
        if self.bid <= 0 or self.ask < self.bid or self.available_volume <= 0:
            raise GoldenRunValidationError("invalid_golden_market_quote")
        if require_single_price and self.ask != self.bid:
            raise GoldenRunValidationError("golden_run_requires_single_price_liquid_quote")

    def resolved_instrument_id(self, default_instrument_id: str) -> str:
        return self.instrument_id or default_instrument_id


@dataclass(frozen=True, slots=True)
class GoldenRunReport:
    artifact_id: UUID
    dataset_version: str
    strategy_version: str
    instrument_id: str
    reconciled: bool
    differences: tuple[str, ...]
    vector_final_equity: Decimal
    event_final_equity: Decimal
    final_event_exposure: Decimal
    expected_event_exposure: Decimal
    fill_count: int
    applied_corporate_actions: tuple[str, ...]
    payload_digest: str
    created_at: datetime
    tolerance: Decimal | None = None  # None: stored before the parity tolerance was recorded


@dataclass(frozen=True, slots=True)
class GoldenExecutionScenario:
    """Versioned event assumptions deliberately separated from vector parity; none has a default."""

    version: str
    latency: timedelta
    maximum_participation: Decimal
    commission_bps: Decimal
    fixed_fee: Decimal
    impact_coefficient: Decimal

    def assumptions(self) -> ExecutionAssumptions:
        if not self.version.strip():
            raise GoldenRunValidationError("golden_execution_scenario_requires_version")
        try:
            item = ExecutionAssumptions(self.latency, self.maximum_participation, self.commission_bps, self.fixed_fee, self.impact_coefficient)
            item.validate()
        except ValueError as error:
            raise GoldenRunValidationError("invalid_golden_execution_scenario") from error
        return item


@dataclass(frozen=True, slots=True)
class RealisticGoldenRunReport:
    """Durable event-realism evidence with raw and explained divergences separate."""

    artifact_id: UUID
    dataset_version: str
    strategy_version: str
    initial_instrument_id: str
    scenario_version: str
    assumptions: dict[str, str]
    exact_parity: bool
    reconciled: bool
    differences: tuple[str, ...]
    explained_by: tuple[str, ...]
    unexplained_differences: tuple[str, ...]
    vector_final_equity: Decimal
    event_final_equity: Decimal
    final_event_exposure: Decimal
    expected_event_exposure: Decimal
    fill_count: int
    partially_filled_orders: int
    working_orders: int
    applied_corporate_actions: tuple[str, ...]
    payload_digest: str
    created_at: datetime
    tolerance: Decimal | None = None  # None: stored before the parity tolerance was recorded


def _action_payload(action: CorporateAction) -> dict[str, str | None]:
    def text(value: Decimal | None) -> str | None:
        return None if value is None else canonical_decimal(value)

    return {
        "id": f"{action.provider}:{action.source_identifier}:{action.revision}", "instrument_id": action.instrument_id,
        "type": action.action_type.value, "announced_at": _utc(action.announced_at), "effective_at": _utc(action.effective_at),
        "ingested_at": _utc(action.ingested_at), "ratio": text(action.ratio), "amount_per_share": text(action.amount_per_share),
        "currency": action.currency, "successor_instrument_id": action.successor_instrument_id,
    }


def _bar_payload(bar: GoldenMarketBar, instrument_id: str) -> dict[str, str]:
    return {
        "at": _utc(bar.occurred_at), "instrument_id": bar.resolved_instrument_id(instrument_id), "adjusted_close": canonical_decimal(bar.adjusted_close),
        "bid": canonical_decimal(bar.bid), "ask": canonical_decimal(bar.ask), "volume": canonical_decimal(bar.available_volume),
    }


def _utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _fill_payload(fill: SimulatedFill) -> dict[str, str]:
    return {
        "fill_id": str(fill.fill_id), "order_id": str(fill.order_id), "instrument_id": fill.instrument_id, "at": _utc(fill.occurred_at),
        "side": fill.side.value, "quantity": canonical_decimal(fill.quantity), "price": canonical_decimal(fill.price), "fee": canonical_decimal(fill.fee),
    }


def _payload_digest(payload: dict[str, object]) -> str:
    body = {"digest_schema": _DIGEST_SCHEMA, "execution_model_version": EXECUTION_MODEL_VERSION, **payload}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _rounding_allowance(bars: tuple[GoldenMarketBar, ...], equity_curve: tuple[Decimal, ...], *, has_actions: bool) -> Decimal:
    """Bound on the equity gap that recording at ``QUANTUM`` alone can cause; it covers no modelling difference.

    Holdings are rounded down, so each rebalance may leave one quantity quantum uninvested, which then misses the
    next return. Price, fee and cash rounding add a few cash quanta, and an action may drop a fraction of a unit.
    """
    allowance = Decimal("0")
    for before, after, equity in zip(bars, bars[1:], equity_curve):
        growth = after.adjusted_close / before.adjusted_close
        step = before.ask * abs(growth - 1) + 2 + equity / before.bid + (after.ask if has_actions else 0)
        allowance = (allowance + QUANTUM * step) * max(Decimal("1"), growth)
    return allowance


def _quote_allowance(bars: tuple[GoldenMarketBar, ...], equity_curve: tuple[Decimal, ...]) -> Decimal:
    """Bound on the equity gap of a run priced at mid when each research close may lie anywhere inside its quote."""
    allowance = Decimal("0")
    for before, after, equity in zip(bars, bars[1:], equity_curve):
        growth = after.adjusted_close / before.adjusted_close
        gap = (1 + (before.ask - before.bid) / (before.ask + before.bid)) / (1 - (after.ask - after.bid) / (after.ask + after.bid)) - 1
        allowance = allowance * max(Decimal("1"), growth) + equity * growth * gap
    return allowance


def _expected_final_exposure(bars: tuple[GoldenMarketBar, ...], signals: tuple[Decimal, ...], actions: tuple[CorporateAction, ...]) -> Decimal:
    """Exposure at the last bar of the holding set at the bar before it.

    The last rebalance sets the weight ``s``; no trade follows it. The holding then grows with the raw price (times
    any split ratio) and equity with the total return, so the weight drifts to ``s * h / (1 + s * (g - 1))``. The two
    growth rates differ only when a dividend moves value from the holding to cash in that interval.
    """
    before, last, weight = bars[-2], bars[-1], signals[-2]
    held = (last.bid + last.ask) / (before.bid + before.ask)
    for action in actions:
        if before.occurred_at < action.effective_at <= last.occurred_at and action.ratio is not None:
            held *= action.ratio
    total = last.adjusted_close / before.adjusted_close
    return quantize_to_scale(weight * held / (1 + weight * (total - 1)), ROUND_HALF_EVEN)


def _parity_differences(
    bars: tuple[GoldenMarketBar, ...], vector: BacktestResult, event_equity: Decimal, exposure: Decimal, expected_exposure: Decimal,
    *, tolerance: Decimal, has_actions: bool, quote_allowance: Decimal = Decimal("0"),
) -> tuple[str, ...]:
    allowance = _rounding_allowance(bars, vector.equity_curve, has_actions=has_actions) + quote_allowance
    unit = 2 * max(bar.ask for bar in bars) * QUANTUM
    exposure_allowance = (unit + 2 * allowance) / event_equity if event_equity > 0 else Decimal("0")
    differences: list[str] = []
    if abs(vector.equity_curve[-1] - event_equity) > tolerance + allowance:
        differences.append("final_equity_mismatch")
    if abs(exposure - expected_exposure) > tolerance + exposure_allowance:
        differences.append("final_exposure_mismatch")
    return tuple(differences)


def _require_tolerance(tolerance: Decimal) -> None:
    if not tolerance.is_finite() or tolerance < 0:
        raise GoldenRunValidationError("invalid_reconciliation_tolerance")


def _signed(order: SimulatedOrder) -> Decimal:
    return order.remaining_quantity if order.side is OrderSide.BUY else -order.remaining_quantity


def _open_quantity(engine: EventDrivenBacktester, instrument_id: str) -> Decimal:
    return sum((_signed(order) for order in engine.open_orders(instrument_id)), Decimal("0"))


def _cuttable(engine: EventDrivenBacktester, order: SimulatedOrder) -> Decimal:
    """How much of a resting order can go without a later sale in the queue finding too few units to sell."""
    if order.side is OrderSide.SELL:
        return order.remaining_quantity
    held, lowest, reached = engine.position(order.instrument_id), order.remaining_quantity, False
    for queued in engine.open_orders(order.instrument_id):
        held += _signed(queued)
        reached = reached or queued.order_id == order.order_id
        if reached:
            lowest = min(lowest, held)
    return max(Decimal("0"), lowest)


def _rebalance(engine: EventDrivenBacktester, instrument_id: str, target: Decimal, at: datetime) -> None:
    """Order what is missing after everything held and everything still open (see the module docstring)."""
    delta = target - engine.position(instrument_id) - _open_quantity(engine, instrument_id)
    for order in reversed(engine.open_orders(instrument_id)):
        opposes = delta < 0 if order.side is OrderSide.BUY else delta > 0
        if not opposes or order.status is SimulatedOrderStatus.PENDING_LATENCY:
            continue
        cut = min(abs(delta), _cuttable(engine, order))
        if cut > 0:
            engine.cancel(order.order_id, cut)
            delta += cut if delta < 0 else -cut
    if delta:
        engine.submit(create_order(instrument_id, OrderSide.BUY if delta > 0 else OrderSide.SELL, SimulatedOrderType.MARKET, abs(delta), at))


@dataclass(frozen=True, slots=True)
class _EventPath:
    equity: Decimal
    exposure: Decimal
    unaccounted: Decimal  # last target less held and open units; anything but zero is a rebalancing error
    rested: bool  # some order outlived an event that could fill it: liquidity was insufficient
    orders: tuple[SimulatedOrder, ...]
    fills: tuple[SimulatedFill, ...]
    applied_actions: tuple[str, ...]


def _simulate(
    bars: tuple[GoldenMarketBar, ...], signals: tuple[Decimal, ...], actions: tuple[CorporateAction, ...], assumptions: ExecutionAssumptions, instrument_id: str,
) -> _EventPath:
    engine = EventDrivenBacktester(assumptions, initial_cash=_GOLDEN_EQUITY, cash_currency=_GOLDEN_CURRENCY)
    pending_actions, applied_actions = list(actions), []
    target, rested, held_id = Decimal("0"), False, instrument_id
    for index, bar in enumerate(bars):
        held_id = bar.resolved_instrument_id(instrument_id)
        redenominated = False
        while pending_actions and pending_actions[0].effective_at <= bar.occurred_at:
            action = pending_actions.pop(0)
            if action.action_type is not CorporateActionType.CASH_DIVIDEND:
                redenominated = True
                for order in engine.open_orders(action.instrument_id):
                    engine.cancel(order.order_id)
            engine.apply_corporate_actions([action], as_of=bar.occurred_at)
            applied_actions.append(f"{action.provider}:{action.source_identifier}:{action.revision}")
        if redenominated:
            target = engine.position(held_id)
        event = MarketEvent(held_id, bar.occurred_at, bar.bid, bar.ask, bar.available_volume)
        engine.process(event)
        if index < len(bars) - 1:
            mark = bar.bid if signals[index] == 0 else bar.ask
            equity = engine.cash + engine.position(held_id) * mark
            target = quantize_to_scale(signals[index] * equity / mark, ROUND_DOWN)
            _rebalance(engine, held_id, target, bar.occurred_at)
            engine.process(event)
        rested = rested or any(order.status is not SimulatedOrderStatus.PENDING_LATENCY for order in engine.open_orders(held_id))
    if pending_actions:
        raise GoldenRunValidationError("golden_run_corporate_action_after_last_bar")
    held = engine.position(held_id)
    equity = quantize_to_scale(engine.cash + held * bars[-1].bid, ROUND_FLOOR)
    exposure = Decimal("0") if equity == 0 else quantize_to_scale(held * bars[-1].bid / equity, ROUND_HALF_EVEN)
    result = engine.result()
    return _EventPath(equity, exposure, target - held - _open_quantity(engine, held_id), rested, result.orders, result.fills, tuple(applied_actions))


def _at_mid(bars: tuple[GoldenMarketBar, ...]) -> tuple[GoldenMarketBar, ...]:
    return tuple(replace(bar, bid=(bar.bid + bar.ask) / 2, ask=(bar.bid + bar.ask) / 2) for bar in bars)


def _verified_causes(
    path: _EventPath, bars: tuple[GoldenMarketBar, ...], signals: tuple[Decimal, ...], actions: tuple[CorporateAction, ...], assumptions: ExecutionAssumptions, instrument_id: str,
) -> tuple[str, ...]:
    """Name the assumptions without which this run would have ended differently, plus observed liquidity shortfalls."""
    zero = Decimal("0")
    without = {
        "latency": (bars, replace(assumptions, latency=timedelta(0))),
        "participation_limit": (bars, replace(assumptions, maximum_participation=Decimal("1"))),
        "commission_or_fixed_fee": (bars, replace(assumptions, commission_bps=zero, fixed_fee=zero)),
        "market_impact": (bars, replace(assumptions, impact_coefficient=zero)),
        "bid_ask_spread": (_at_mid(bars), assumptions),
    }
    causes: list[str] = []
    for name, (other_bars, other_assumptions) in without.items():
        if other_bars == bars and other_assumptions == assumptions:
            continue
        try:
            other = _simulate(other_bars, signals, actions, other_assumptions, instrument_id)
        except EventBacktestValidationError:  # only this assumption keeps the run executable
            causes.append(name)
            continue
        if (other.equity, other.exposure) != (path.equity, path.exposure):
            causes.append(name)
    if path.rested:
        causes.append("partial_fill")
    if any(order.status in {SimulatedOrderStatus.PENDING_LATENCY, SimulatedOrderStatus.WORKING, SimulatedOrderStatus.PARTIALLY_FILLED} for order in path.orders):
        causes.append("unfilled_order")
    return tuple(sorted(causes))


def run_golden_vector_event_reconciliation(
    *, dataset_version: str, strategy_version: str, instrument_id: str, bars: tuple[GoldenMarketBar, ...],
    signals: tuple[Decimal, ...], tolerance: Decimal, corporate_actions: tuple[CorporateAction, ...] = (),
) -> GoldenRunReport:
    """Reconcile one transparent close-auction vector run with the event engine.

    The vector side receives total-return-adjusted closes; the event side receives
    raw single-price quotes and applies announced, ingested split/dividend events.
    Orders are submitted at each observed close and filled by a second immutable
    close-auction event at that same timestamp. This explicitly models the
    vector engine's existing close-to-next-close semantics and must never be
    presented as a latency/spread/market-impact execution result.
    """
    _require_tolerance(tolerance)
    if not dataset_version.strip() or not strategy_version.strip() or len(bars) < 2 or len(bars) != len(signals):
        raise GoldenRunValidationError("invalid_golden_run_inputs")
    if any(not Decimal("0") <= signal <= Decimal("1") for signal in signals):
        raise GoldenRunValidationError("golden_run_requires_bounded_long_flat_signals")
    previous_time: datetime | None = None
    for bar in bars:
        bar.validate(instrument_id)
        if previous_time is not None and bar.occurred_at <= previous_time:
            raise GoldenRunValidationError("golden_run_bars_must_be_strictly_chronological")
        previous_time = bar.occurred_at
    action_keys: set[tuple[str, str, int]] = set()
    for action in corporate_actions:
        action.validate()
        key = (action.provider, action.source_identifier, action.revision)
        if key in action_keys or action.instrument_id != instrument_id:
            raise GoldenRunValidationError("invalid_golden_run_corporate_action")
        action_keys.add(key)
        if action.action_type not in {CorporateActionType.SPLIT, CorporateActionType.CASH_DIVIDEND}:
            raise GoldenRunValidationError("golden_run_unsupported_corporate_action")
        if action.announced_at > action.effective_at or action.ingested_at > action.effective_at:
            raise GoldenRunValidationError("golden_run_corporate_action_not_point_in_time_available")
    vector = run_vectorized_backtest([bar.adjusted_close for bar in bars], list(signals), CostModel())
    # Vector parity is the claim under test, so every cost is stated as zero rather than left out.
    engine = EventDrivenBacktester(_FRICTIONLESS, initial_cash=_GOLDEN_EQUITY, cash_currency=_GOLDEN_CURRENCY)
    pending_actions = sorted(corporate_actions, key=lambda item: (item.effective_at, item.provider, item.source_identifier, item.revision))
    applied_actions: list[str] = []
    submitted_orders = 0
    for index, bar in enumerate(bars):
        while pending_actions and pending_actions[0].effective_at <= bar.occurred_at:
            action = pending_actions.pop(0)
            engine.apply_corporate_actions([action], as_of=bar.occurred_at)
            applied_actions.append(f"{action.provider}:{action.source_identifier}:{action.revision}")
        event = MarketEvent(instrument_id, bar.occurred_at, bar.bid, bar.ask, bar.available_volume)
        engine.process(event)
        # The last signal has no next period and must not create an unmeasured order.
        if index == len(bars) - 1:
            continue
        result_before_trade = engine.result()
        current_position = next((item for item in result_before_trade.positions if item.instrument_id == instrument_id), Position(instrument_id, Decimal("0"), Decimal("0")))
        equity_before_trade = result_before_trade.cash.amount + current_position.quantity * bar.bid
        desired_quantity = quantize_to_scale(signals[index] * equity_before_trade / bar.bid, ROUND_DOWN)
        delta = desired_quantity - current_position.quantity
        if delta == 0:
            continue
        if abs(delta) > bar.available_volume:
            raise GoldenRunValidationError("golden_run_insufficient_close_auction_liquidity")
        engine.submit(create_order(instrument_id, OrderSide.BUY if delta > 0 else OrderSide.SELL, SimulatedOrderType.MARKET, abs(delta), bar.occurred_at))
        submitted_orders += 1
        # A second same-timestamp close-auction event is intentional and keeps
        # the event-side order timing identical to the vector convention above.
        engine.process(event)
    if pending_actions:
        raise GoldenRunValidationError("golden_run_corporate_action_after_last_bar")
    event_result = engine.result()
    final_bar = bars[-1]
    final_position = next((item for item in event_result.positions if item.instrument_id == instrument_id), Position(instrument_id, Decimal("0"), Decimal("0")))
    event_final_equity = quantize_to_scale(event_result.cash.amount + final_position.quantity * final_bar.bid, ROUND_FLOOR)
    expected_exposure = _expected_final_exposure(bars, signals, corporate_actions)
    event_exposure = Decimal("0") if event_final_equity == 0 else quantize_to_scale(final_position.quantity * final_bar.bid / event_final_equity, ROUND_HALF_EVEN)
    differences = _parity_differences(bars, vector, event_final_equity, event_exposure, expected_exposure, tolerance=tolerance, has_actions=bool(corporate_actions))
    vector_final_equity = quantize_to_scale(vector.equity_curve[-1], ROUND_HALF_EVEN)
    payload: dict[str, object] = {
        "dataset_version": dataset_version, "strategy_version": strategy_version, "instrument_id": instrument_id, "tolerance": canonical_decimal(tolerance),
        "bars": [_bar_payload(item, instrument_id) for item in bars],
        "signals": [canonical_decimal(item) for item in signals],
        "corporate_actions": [_action_payload(item) for item in corporate_actions],
        "outcome": {
            "vector_final_equity": canonical_decimal(vector_final_equity), "event_final_equity": canonical_decimal(event_final_equity),
            "final_event_exposure": canonical_decimal(event_exposure), "expected_event_exposure": canonical_decimal(expected_exposure), "differences": differences,
            "applied_corporate_actions": applied_actions, "fills": [_fill_payload(item) for item in event_result.fills],
        },
    }
    digest = _payload_digest(payload)
    return GoldenRunReport(uuid5(_NAMESPACE, f"golden-run:{digest}"), dataset_version, strategy_version, instrument_id, not differences, differences, vector_final_equity, event_final_equity, event_exposure, expected_exposure, len(event_result.fills), tuple(applied_actions), digest, utc_now(), tolerance)


def run_realistic_golden_vector_event_reconciliation(
    *, dataset_version: str, strategy_version: str, instrument_id: str, bars: tuple[GoldenMarketBar, ...],
    signals: tuple[Decimal, ...], scenario: GoldenExecutionScenario, tolerance: Decimal,
    corporate_actions: tuple[CorporateAction, ...] = (),
) -> RealisticGoldenRunReport:
    """Run the same data and strategy through event realism without hiding gaps.

    Vector output remains the no-cost next-period baseline. Event divergence is
    reconciled only when every difference is verified to come from the persisted
    execution assumptions (module docstring). Corporate actions must
    still reconcile economically through the supplied adjusted-close series.
    """
    assumptions = scenario.assumptions()
    _require_tolerance(tolerance)
    if not dataset_version.strip() or not strategy_version.strip() or not instrument_id.strip() or len(bars) < 2 or len(bars) != len(signals):
        raise GoldenRunValidationError("invalid_realistic_golden_run_inputs")
    if any(not Decimal("0") <= signal <= Decimal("1") for signal in signals):
        raise GoldenRunValidationError("golden_run_requires_bounded_long_flat_signals")
    previous_time: datetime | None = None
    for bar in bars:
        bar.validate(instrument_id, require_single_price=False)
        if previous_time is not None and bar.occurred_at <= previous_time:
            raise GoldenRunValidationError("golden_run_bars_must_be_strictly_chronological")
        previous_time = bar.occurred_at
    pending_actions = sorted(corporate_actions, key=lambda item: (item.effective_at, item.provider, item.source_identifier, item.revision))
    action_keys: set[tuple[str, str, int]] = set()
    active_instrument_id = instrument_id
    for action in pending_actions:
        action.validate(); key = (action.provider, action.source_identifier, action.revision)
        if key in action_keys or action.instrument_id != active_instrument_id:
            raise GoldenRunValidationError("invalid_golden_run_corporate_action")
        action_keys.add(key)
        if action.action_type not in {CorporateActionType.SPLIT, CorporateActionType.CASH_DIVIDEND, CorporateActionType.SYMBOL_CHANGE}:
            raise GoldenRunValidationError("golden_run_unsupported_corporate_action")
        if action.announced_at > action.effective_at or action.ingested_at > action.effective_at:
            raise GoldenRunValidationError("golden_run_corporate_action_not_point_in_time_available")
        if action.effective_at <= bars[0].occurred_at:
            raise GoldenRunValidationError("golden_run_corporate_action_before_first_bar")
        if action.action_type is CorporateActionType.SYMBOL_CHANGE:
            active_instrument_id = action.successor_instrument_id  # type: ignore[assignment]
    expected_bar_instruments = [instrument_id]
    active_instrument_id = instrument_id
    for index in range(1, len(bars)):
        for action in sorted(corporate_actions, key=lambda item: (item.effective_at, item.provider, item.source_identifier, item.revision)):
            if action.effective_at <= bars[index].occurred_at and action.action_type is CorporateActionType.SYMBOL_CHANGE:
                active_instrument_id = action.successor_instrument_id  # type: ignore[assignment]
        expected_bar_instruments.append(active_instrument_id)
    if any(bar.instrument_id is not None and bar.instrument_id != expected_bar_instruments[index] for index, bar in enumerate(bars)):
        raise GoldenRunValidationError("golden_run_symbol_timeline_mismatch")
    vector = run_vectorized_backtest([bar.adjusted_close for bar in bars], list(signals), CostModel())
    actions = tuple(pending_actions)
    path = _simulate(bars, signals, actions, assumptions, instrument_id)
    expected_exposure = _expected_final_exposure(bars, signals, actions)
    has_actions = bool(actions)
    divergence = _parity_differences(bars, vector, path.equity, path.exposure, expected_exposure, tolerance=tolerance, has_actions=has_actions)
    control_bars = tuple(replace(bar, available_volume=_UNLIMITED_VOLUME) for bar in _at_mid(bars))
    control = _simulate(control_bars, signals, actions, _FRICTIONLESS, instrument_id)
    control_divergence = _parity_differences(
        control_bars, vector, control.equity, control.exposure, expected_exposure, tolerance=tolerance, has_actions=has_actions, quote_allowance=_quote_allowance(bars, vector.equity_curve),
    )
    explained_by = _verified_causes(path, bars, signals, actions, assumptions, instrument_id)
    unverified = tuple(f"frictionless_control_{item}" for item in control_divergence)
    if path.unaccounted or control.unaccounted:
        unverified += ("final_position_unaccounted",)
    unexplained = unverified + (divergence if not explained_by else ())
    differences = divergence + unverified
    vector_final_equity = quantize_to_scale(vector.equity_curve[-1], ROUND_HALF_EVEN)
    partial = sum(1 for item in path.orders if item.status is SimulatedOrderStatus.PARTIALLY_FILLED)
    working = sum(1 for item in path.orders if item.status in {SimulatedOrderStatus.PENDING_LATENCY, SimulatedOrderStatus.WORKING})
    recorded_assumptions = {
        "version": scenario.version, "execution_model_version": EXECUTION_MODEL_VERSION, "rebalance_rule": _REBALANCE_RULE, "latency_seconds": str(scenario.latency.total_seconds()),
        "maximum_participation": canonical_decimal(scenario.maximum_participation), "commission_bps": canonical_decimal(scenario.commission_bps),
        "fixed_fee": canonical_decimal(scenario.fixed_fee), "impact_coefficient": canonical_decimal(scenario.impact_coefficient),
    }
    payload: dict[str, object] = {
        "dataset_version": dataset_version, "strategy_version": strategy_version, "instrument_id": instrument_id, "tolerance": canonical_decimal(tolerance), "scenario": recorded_assumptions,
        "bars": [_bar_payload(item, instrument_id) for item in bars],
        "signals": [canonical_decimal(item) for item in signals], "actions": [_action_payload(item) for item in corporate_actions],
        "outcome": {
            "vector_final_equity": canonical_decimal(vector_final_equity), "event_final_equity": canonical_decimal(path.equity),
            "final_event_exposure": canonical_decimal(path.exposure), "expected_event_exposure": canonical_decimal(expected_exposure), "differences": differences, "explained_by": explained_by, "unexplained": unexplained,
            "partially_filled_orders": partial, "working_orders": working, "applied_corporate_actions": path.applied_actions,
            "fills": [_fill_payload(item) for item in path.fills],
        },
    }
    digest = _payload_digest(payload)
    return RealisticGoldenRunReport(uuid5(_NAMESPACE, f"realistic-golden-run:{digest}"), dataset_version, strategy_version, instrument_id, scenario.version, recorded_assumptions, not differences, not unexplained, differences, explained_by, unexplained, vector_final_equity, path.equity, path.exposure, expected_exposure, len(path.fills), partial, working, path.applied_actions, digest, utc_now(), tolerance)


def _stored_tolerance(item: dict[str, object]) -> Decimal | None:
    value = item.get("tolerance")
    return None if value is None else Decimal(str(value))


class SQLiteGoldenRunStore:
    """Append-only durable golden-run evidence; it has no promotion/execution authority."""

    def __init__(self, database_path: str | Path = ":memory:") -> None:
        self._connection = sqlite3.connect(str(database_path), check_same_thread=False)
        self._connection.execute("""CREATE TABLE IF NOT EXISTS golden_run_reports (
            artifact_id TEXT PRIMARY KEY, payload_digest TEXT NOT NULL UNIQUE, dataset_version TEXT NOT NULL,
            strategy_version TEXT NOT NULL, instrument_id TEXT NOT NULL, report_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
        self._connection.execute("""CREATE TABLE IF NOT EXISTS realistic_golden_run_reports (
            artifact_id TEXT PRIMARY KEY, payload_digest TEXT NOT NULL UNIQUE, dataset_version TEXT NOT NULL,
            strategy_version TEXT NOT NULL, instrument_id TEXT NOT NULL, report_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
        self._connection.commit()

    def append(self, report: GoldenRunReport) -> GoldenRunReport:
        payload = self._serialize(report)
        try:
            self._connection.execute("INSERT INTO golden_run_reports VALUES (?, ?, ?, ?, ?, ?, ?)", (str(report.artifact_id), report.payload_digest, report.dataset_version, report.strategy_version, report.instrument_id, json.dumps(payload, sort_keys=True), report.created_at.isoformat()))
        except sqlite3.IntegrityError as error:
            raise GoldenRunValidationError("duplicate_golden_run_payload") from error
        self._connection.commit()
        return report

    def get(self, artifact_id: UUID) -> GoldenRunReport:
        row = self._connection.execute("SELECT report_json FROM golden_run_reports WHERE artifact_id = ?", (str(artifact_id),)).fetchone()
        if row is None:
            raise KeyError(str(artifact_id))
        return self._deserialize(json.loads(row[0]))

    def append_realistic(self, report: RealisticGoldenRunReport) -> RealisticGoldenRunReport:
        payload = self._serialize_realistic(report)
        try:
            self._connection.execute("INSERT INTO realistic_golden_run_reports VALUES (?, ?, ?, ?, ?, ?, ?)", (str(report.artifact_id), report.payload_digest, report.dataset_version, report.strategy_version, report.initial_instrument_id, json.dumps(payload, sort_keys=True), report.created_at.isoformat()))
        except sqlite3.IntegrityError as error:
            raise GoldenRunValidationError("duplicate_realistic_golden_run_payload") from error
        self._connection.commit()
        return report

    def get_realistic(self, artifact_id: UUID) -> RealisticGoldenRunReport:
        row = self._connection.execute("SELECT report_json FROM realistic_golden_run_reports WHERE artifact_id = ?", (str(artifact_id),)).fetchone()
        if row is None:
            raise KeyError(str(artifact_id))
        item = json.loads(row[0])
        return RealisticGoldenRunReport(UUID(item["artifact_id"]), item["dataset_version"], item["strategy_version"], item["initial_instrument_id"], item["scenario_version"], item["assumptions"], bool(item["exact_parity"]), bool(item["reconciled"]), tuple(item["differences"]), tuple(item["explained_by"]), tuple(item["unexplained_differences"]), Decimal(item["vector_final_equity"]), Decimal(item["event_final_equity"]), Decimal(item["final_event_exposure"]), Decimal(item["expected_event_exposure"]), int(item["fill_count"]), int(item["partially_filled_orders"]), int(item["working_orders"]), tuple(item["applied_corporate_actions"]), item["payload_digest"], datetime.fromisoformat(item["created_at"]), _stored_tolerance(item))

    def close(self) -> None:
        self._connection.close()

    @staticmethod
    def _serialize(report: GoldenRunReport) -> dict[str, object]:
        return {"artifact_id": str(report.artifact_id), "dataset_version": report.dataset_version, "strategy_version": report.strategy_version, "instrument_id": report.instrument_id, "reconciled": report.reconciled, "differences": report.differences, "vector_final_equity": str(report.vector_final_equity), "event_final_equity": str(report.event_final_equity), "final_event_exposure": str(report.final_event_exposure), "expected_event_exposure": str(report.expected_event_exposure), "fill_count": report.fill_count, "applied_corporate_actions": report.applied_corporate_actions, "payload_digest": report.payload_digest, "created_at": report.created_at.isoformat(), "tolerance": None if report.tolerance is None else str(report.tolerance)}

    @staticmethod
    def _deserialize(item: dict[str, object]) -> GoldenRunReport:
        return GoldenRunReport(UUID(str(item["artifact_id"])), str(item["dataset_version"]), str(item["strategy_version"]), str(item["instrument_id"]), bool(item["reconciled"]), tuple(item["differences"]), Decimal(str(item["vector_final_equity"])), Decimal(str(item["event_final_equity"])), Decimal(str(item["final_event_exposure"])), Decimal(str(item["expected_event_exposure"])), int(item["fill_count"]), tuple(item["applied_corporate_actions"]), str(item["payload_digest"]), datetime.fromisoformat(str(item["created_at"])), _stored_tolerance(item))

    @staticmethod
    def _serialize_realistic(report: RealisticGoldenRunReport) -> dict[str, object]:
        return {"artifact_id": str(report.artifact_id), "dataset_version": report.dataset_version, "strategy_version": report.strategy_version, "initial_instrument_id": report.initial_instrument_id, "scenario_version": report.scenario_version, "assumptions": report.assumptions, "exact_parity": report.exact_parity, "reconciled": report.reconciled, "differences": report.differences, "explained_by": report.explained_by, "unexplained_differences": report.unexplained_differences, "vector_final_equity": str(report.vector_final_equity), "event_final_equity": str(report.event_final_equity), "final_event_exposure": str(report.final_event_exposure), "expected_event_exposure": str(report.expected_event_exposure), "fill_count": report.fill_count, "partially_filled_orders": report.partially_filled_orders, "working_orders": report.working_orders, "applied_corporate_actions": report.applied_corporate_actions, "payload_digest": report.payload_digest, "created_at": report.created_at.isoformat(), "tolerance": None if report.tolerance is None else str(report.tolerance)}


def run_independent_bar_backtest(
    closes: tuple[Decimal, ...], signals: tuple[Decimal, ...], *, fixed_per_turnover: Decimal,
    percentage_per_turnover: Decimal, spread_fraction_per_turnover: Decimal,
) -> tuple[Decimal, Decimal]:
    """Independently account for the documented signal-at-t, return-at-t+1 model."""
    if len(closes) < 2 or len(closes) != len(signals) or any(item <= 0 for item in closes):
        raise ValueError("invalid_independent_bar_inputs")
    if any(item < 0 for item in (fixed_per_turnover, percentage_per_turnover, spread_fraction_per_turnover)):
        raise ValueError("invalid_independent_bar_costs")
    equity, turnover, previous_position = Decimal("1"), Decimal("0"), Decimal("0")
    for index in range(1, len(closes)):
        position = signals[index - 1]
        traded = abs(position - previous_position)
        costs = Decimal("0") if traded == 0 else fixed_per_turnover + traded * (percentage_per_turnover + spread_fraction_per_turnover)
        equity *= Decimal("1") + position * ((closes[index] - closes[index - 1]) / closes[index - 1]) - costs
        turnover += traded
        previous_position = position
    return equity, turnover


def reconcile_independent_bar_engine(
    vector_result: BacktestResult, closes: tuple[Decimal, ...], signals: tuple[Decimal, ...], *,
    fixed_per_turnover: Decimal, percentage_per_turnover: Decimal, spread_fraction_per_turnover: Decimal,
    tolerance: Decimal = Decimal("0.00000001"),
) -> IndependentBarEngineReport:
    independent_equity, independent_turnover = run_independent_bar_backtest(
        closes, signals, fixed_per_turnover=fixed_per_turnover,
        percentage_per_turnover=percentage_per_turnover, spread_fraction_per_turnover=spread_fraction_per_turnover,
    )
    differences: list[str] = []
    if abs(vector_result.equity_curve[-1] - independent_equity) > tolerance:
        differences.append("final_equity_mismatch")
    if abs(vector_result.turnover - independent_turnover) > tolerance:
        differences.append("turnover_mismatch")
    return IndependentBarEngineReport(
        not differences, tuple(differences), vector_result.equity_curve[-1], independent_equity,
        vector_result.turnover, independent_turnover, tolerance,
    )


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    """Engine-neutral fill evidence used by promotion reconciliation."""

    order_key: str
    instrument_id: str
    occurred_at: datetime
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal


def compare_execution_records(
    expected: tuple[ExecutionRecord, ...], actual: tuple[ExecutionRecord, ...], *,
    tolerance: Decimal, timestamp_tolerance: timedelta,
) -> tuple[str, ...]:
    """Compare order/fill timing, prices, quantities and fees without hiding differences."""
    differences: list[str] = []
    if len(expected) != len(actual):
        differences.append("fill_count_mismatch")
    for index, (left, right) in enumerate(zip(expected, actual)):
        prefix = f"fill:{index}"
        if (left.order_key, left.instrument_id, left.side) != (right.order_key, right.instrument_id, right.side):
            differences.append(f"{prefix}:identity_mismatch")
        if abs(left.occurred_at - right.occurred_at) > timestamp_tolerance:
            differences.append(f"{prefix}:timestamp_mismatch")
        if abs(left.quantity - right.quantity) > tolerance:
            differences.append(f"{prefix}:quantity_mismatch")
        if abs(left.price - right.price) > tolerance:
            differences.append(f"{prefix}:price_mismatch")
        if abs(left.fee - right.fee) > tolerance:
            differences.append(f"{prefix}:fee_mismatch")
    return tuple(differences)


def reconcile_engines(vector_result: BacktestResult, event_final_equity: Decimal,
                      expected_positions: dict[str, Decimal], event_positions: dict[str, Position],
                      expected_filled_quantity: Decimal, event_orders: list[PaperOrder],
                      *, tolerance: Decimal, timestamp_tolerance: timedelta,
                      expected_executions: tuple[ExecutionRecord, ...] = (),
                      event_executions: tuple[ExecutionRecord, ...] = ()) -> CrossEngineReport:
    differences: list[str] = []
    if abs(vector_result.equity_curve[-1] - event_final_equity) > tolerance:
        differences.append("final_equity_mismatch")
    filled = sum((order.filled_quantity for order in event_orders), Decimal("0"))
    if abs(filled - expected_filled_quantity) > tolerance:
        differences.append("fill_quantity_mismatch")
    for instrument_id in set(expected_positions) | set(event_positions):
        actual = event_positions.get(instrument_id)
        if actual is None or abs(expected_positions.get(instrument_id, Decimal("0")) - actual.quantity) > tolerance:
            differences.append(f"position_mismatch:{instrument_id}")
    differences.extend(compare_execution_records(expected_executions, event_executions, tolerance=tolerance, timestamp_tolerance=timestamp_tolerance))
    return CrossEngineReport(not differences, tuple(differences), vector_result.equity_curve[-1], event_final_equity, tolerance, timestamp_tolerance)
