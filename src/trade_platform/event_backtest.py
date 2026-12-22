"""Deterministic event-driven order simulation for research validation.

This module deliberately has no network, broker, or live-order integration.  It is
an independent execution model used to validate a vectorized research result under
explicit timing, liquidity, and cost assumptions.

Execution rules:

* every execution assumption is stated by the caller; a cost of zero is an explicit claim, never a default;
* the participation cap applies to a market event, not to an order: all orders filled by one event, on both
  sides, share ``available_volume * maximum_participation`` in submission order, also when the event is
  processed again;
* a limit price bounds the price *after* impact of every unit filled, so a limit order fills only while the
  marginal impacted price respects its limit (nothing at the touch when impact is modelled);
* a stop is triggered only by an open-session quote of its own instrument;
* an order cannot be dated before an event already processed (its latency would then have elapsed in the past),
  and an event is applied completely or, when any of its orders is refused, not at all.

Impact (``c`` = ``impact_coefficient``, ``V`` = the event's available volume, ``ref`` = ask for a buy, bid for
a sell). Filling a side of an event up to a cumulative quantity ``Q`` costs

    C(Q) = ref * c * Q * sqrt(Q / V)

in total, so a fill that takes the side from ``Q0`` to ``Q1`` is charged ``C(Q1) - C(Q0)``. The charges
telescope: however ``Q`` is split into orders the total is that of one order of size ``Q`` (up to rounding).
With ``x = sqrt(Q / V)`` the average impact of a fill is ``c * (x0^2 + x0*x1 + x1^2) / (x0 + x1)``, which is
``c * sqrt(Q / V)`` for the first fill. The marginal impact at ``Q`` is ``1.5 * c * sqrt(Q / V)``: it decides
how much a limit order fills and refuses a sale whose last unit would be priced at or below zero, so neither
outcome depends on how the quantity was split. Each side accumulates its own ``Q``: opposite orders share the
participation cap, but a buy never improves the price of a sale in the same event, or the reverse. The fixed
fee is charged per fill and therefore is not split-invariant.

Numbers: quantities, prices, fees, cash and average costs are recorded at ``NUMERIC(30, 12)``, the scale of
the paper order and fill tables, and are rounded against the account: buy prices and fees up, sell prices,
fill quantities and cash down. An instruction (order quantity, limit, stop) that this scale cannot represent is
rejected, not altered. Arithmetic runs in a module-owned decimal context, not in the caller's.

Identity: the engine numbers submissions and fills. Order and fill IDs are UUIDv5 values of the run
configuration, that number and the content, so the same inputs in the same order reproduce the same IDs while
two identical orders stay distinct.
"""

import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)
from enum import StrEnum
from uuid import UUID, uuid5

from .corporate_actions import CorporateAction, CorporateActionError, apply_actions
from .domain import OrderSide
from .paper_execution import CashBalance, Position

# Part of every order ID and of the golden-run digests: change it whenever the same inputs can fill differently.
EXECUTION_MODEL_VERSION = "event-execution-v2"
QUANTUM = Decimal("1E-12")  # scale of NUMERIC(30, 12)
_NUMERIC_LIMIT = Decimal(10) ** 18  # integer digits of NUMERIC(30, 12)
_CONTEXT = Context(prec=60, rounding=ROUND_HALF_EVEN, traps=[InvalidOperation, DivisionByZero, Overflow])
_NAMESPACE = UUID("6f0b0f0a-5f0c-5d0e-9b7e-3c0f6a1d2e54")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_MARGINAL = Decimal("1.5")  # derivative of Q * sqrt(Q / V) in units of sqrt(Q / V)


class EventBacktestValidationError(ValueError):
    pass


def quantize_to_scale(value: Decimal, rounding: str) -> Decimal:
    """Round to the recorded scale in the stated direction; refuse what ``NUMERIC(30, 12)`` cannot hold."""
    if not value.is_finite() or abs(value) >= _NUMERIC_LIMIT:
        raise EventBacktestValidationError("value_not_representable_at_recorded_scale")
    return value.quantize(QUANTUM, rounding=rounding, context=_CONTEXT)


def canonical_decimal(value: Decimal) -> str:
    """One text per numeric value, so ``1``, ``1.0`` and ``1E0`` hash identically."""
    if not value:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _is_positive(value: Decimal | None) -> bool:
    return value is not None and value.is_finite() and value > 0


class SimulatedOrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class SimulatedOrderStatus(StrEnum):
    PENDING_LATENCY = "PENDING_LATENCY"
    WORKING = "WORKING"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


_TERMINAL = frozenset({SimulatedOrderStatus.FILLED, SimulatedOrderStatus.CANCELLED, SimulatedOrderStatus.EXPIRED})


@dataclass(frozen=True, slots=True)
class MarketEvent:
    instrument_id: str
    occurred_at: datetime
    bid: Decimal
    ask: Decimal
    available_volume: Decimal
    session_open: bool = True

    def validate(self) -> None:
        if not all(item.is_finite() for item in (self.bid, self.ask, self.available_volume)):
            raise EventBacktestValidationError("invalid_market_event")
        if self.bid <= 0 or self.ask < self.bid or self.available_volume < 0 or self.occurred_at.tzinfo is None:
            raise EventBacktestValidationError("invalid_market_event")


@dataclass(frozen=True, slots=True)
class ExecutionAssumptions:
    """Economic assumptions of one run. No field has a default: the caller states each one, zero included."""

    latency: timedelta
    maximum_participation: Decimal
    commission_bps: Decimal
    fixed_fee: Decimal
    impact_coefficient: Decimal

    def validate(self) -> None:
        if not all(item.is_finite() for item in (self.maximum_participation, self.commission_bps, self.fixed_fee, self.impact_coefficient)):
            raise EventBacktestValidationError("invalid_execution_assumptions")
        if self.latency < timedelta(0) or not Decimal("0") < self.maximum_participation <= Decimal("1"):
            raise EventBacktestValidationError("invalid_execution_assumptions")
        if self.commission_bps < 0 or self.fixed_fee < 0 or self.impact_coefficient < 0:
            raise EventBacktestValidationError("invalid_execution_assumptions")


@dataclass(frozen=True, slots=True)
class OrderRequest:
    """An instruction without identity; ``EventDrivenBacktester.submit`` assigns the order ID."""

    instrument_id: str
    side: OrderSide
    order_type: SimulatedOrderType
    quantity: Decimal
    submitted_at: datetime
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    expires_at: datetime | None = None

    def validate(self) -> None:
        if not self.instrument_id or not _is_positive(self.quantity) or self.submitted_at.tzinfo is None:
            raise EventBacktestValidationError("invalid_order")
        if self.order_type is SimulatedOrderType.LIMIT and not _is_positive(self.limit_price):
            raise EventBacktestValidationError("limit_order_requires_limit_price")
        if self.order_type is SimulatedOrderType.STOP and not _is_positive(self.stop_price):
            raise EventBacktestValidationError("stop_order_requires_stop_price")
        if self.order_type is SimulatedOrderType.STOP_LIMIT and not (_is_positive(self.stop_price) and _is_positive(self.limit_price)):
            raise EventBacktestValidationError("stop_limit_order_requires_prices")
        if self.expires_at is not None and (self.expires_at.tzinfo is None or self.expires_at <= self.submitted_at):
            raise EventBacktestValidationError("invalid_order_expiry")
        for value in (self.quantity, self.limit_price, self.stop_price):
            if value is not None and quantize_to_scale(value, ROUND_DOWN) != value:
                raise EventBacktestValidationError("order_value_exceeds_recorded_scale")


@dataclass(frozen=True, slots=True)
class SimulatedOrder:
    order_id: UUID
    instrument_id: str
    side: OrderSide
    order_type: SimulatedOrderType
    quantity: Decimal
    submitted_at: datetime
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    expires_at: datetime | None = None
    status: SimulatedOrderStatus = SimulatedOrderStatus.PENDING_LATENCY
    triggered: bool = False
    filled_quantity: Decimal = _ZERO

    @property
    def remaining_quantity(self) -> Decimal:
        return self.quantity - self.filled_quantity


@dataclass(frozen=True, slots=True)
class SimulatedFill:
    fill_id: UUID
    order_id: UUID
    instrument_id: str
    occurred_at: datetime
    side: OrderSide
    quantity: Decimal
    price: Decimal
    fee: Decimal


@dataclass(frozen=True, slots=True)
class EventBacktestResult:
    orders: tuple[SimulatedOrder, ...]
    fills: tuple[SimulatedFill, ...]
    total_fees: Decimal
    net_cash_change: Decimal
    positions: tuple[Position, ...]
    cash: CashBalance


def create_order(
    instrument_id: str,
    side: OrderSide,
    order_type: SimulatedOrderType,
    quantity: Decimal,
    submitted_at: datetime,
    *,
    limit_price: Decimal | None = None,
    stop_price: Decimal | None = None,
    expires_at: datetime | None = None,
) -> OrderRequest:
    request = OrderRequest(instrument_id, side, order_type, quantity, submitted_at, limit_price, stop_price, expires_at)
    request.validate()
    return request


def _identity(namespace: UUID, kind: str, *parts: object) -> UUID:
    def wire(value: object) -> object:
        if isinstance(value, Decimal):
            return canonical_decimal(value)
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc).isoformat()
        return value if value is None or isinstance(value, int) else str(value)

    return uuid5(namespace, json.dumps([kind, *(wire(part) for part in parts)], separators=(",", ":")))


class EventDrivenBacktester:
    """Processes events in chronological order; no event can fill before its latency window."""

    def __init__(self, assumptions: ExecutionAssumptions, *, initial_cash: Decimal, cash_currency: str) -> None:
        assumptions.validate()
        if not initial_cash.is_finite() or initial_cash < 0 or not cash_currency.strip():
            raise EventBacktestValidationError("invalid_initial_portfolio")
        if quantize_to_scale(initial_cash, ROUND_DOWN) != initial_cash:
            raise EventBacktestValidationError("initial_cash_exceeds_recorded_scale")
        self._run_id = _identity(
            _NAMESPACE, "run", EXECUTION_MODEL_VERSION, assumptions.latency, assumptions.maximum_participation,
            assumptions.commission_bps, assumptions.fixed_fee, assumptions.impact_coefficient, initial_cash, cash_currency,
        )
        self._assumptions = assumptions
        self._orders: dict[UUID, SimulatedOrder] = {}
        self._open: dict[UUID, None] = {}  # IDs of the orders not yet in a terminal state, in submission order
        self._fills: list[SimulatedFill] = []
        self._last_event_at: datetime | None = None
        self._positions: dict[str, Position] = {}
        self._cash = CashBalance(cash_currency, quantize_to_scale(initial_cash, ROUND_DOWN))
        self._applied_corporate_actions: set[tuple[str, str, int]] = set()
        # Volume each side already took from each event at the current timestamp.
        self._consumed_volume: dict[tuple[MarketEvent, OrderSide], Decimal] = {}

    def submit(self, request: OrderRequest) -> SimulatedOrder:
        """Accept an instruction and return the order carrying its engine-assigned, reproducible ID."""
        request.validate()
        if self._last_event_at is not None and request.submitted_at < self._last_event_at:
            raise EventBacktestValidationError("order_predates_last_event")
        quantity = quantize_to_scale(request.quantity, ROUND_DOWN)  # validated as exact: sets the exponent only
        order_id = _identity(
            self._run_id, "order", len(self._orders), request.instrument_id, request.side, request.order_type, request.quantity,
            request.submitted_at, request.limit_price, request.stop_price, request.expires_at,
        )
        order = SimulatedOrder(
            order_id, request.instrument_id, request.side, request.order_type, quantity, request.submitted_at,
            request.limit_price, request.stop_price, request.expires_at,
        )
        self._store(order)
        return order

    def _store(self, order: SimulatedOrder) -> None:
        self._orders[order.order_id] = order
        if order.status in _TERMINAL:
            self._open.pop(order.order_id, None)
        else:
            self._open[order.order_id] = None

    @property
    def cash(self) -> Decimal:
        return self._cash.amount

    def position(self, instrument_id: str) -> Decimal:
        """Signed units held."""
        held = self._positions.get(instrument_id)
        return _ZERO if held is None else held.quantity

    def open_orders(self, instrument_id: str) -> tuple[SimulatedOrder, ...]:
        """Orders in transit, resting or partly filled, in submission order."""
        return tuple(self._orders[key] for key in self._open if self._orders[key].instrument_id == instrument_id)

    def cancel(self, order_id: UUID, quantity: Decimal | None = None) -> SimulatedOrder:
        """Cancel an order, or only ``quantity`` of its unfilled remainder; the rest keeps its place in the queue."""
        try:
            order = self._orders[order_id]
        except KeyError as error:
            raise EventBacktestValidationError("unknown_order") from error
        if order.status in _TERMINAL:
            raise EventBacktestValidationError("order_not_cancellable")
        if quantity is not None and (not _is_positive(quantity) or quantity > order.remaining_quantity or quantize_to_scale(quantity, ROUND_DOWN) != quantity):
            raise EventBacktestValidationError("invalid_cancel_quantity")
        if quantity is None or quantity == order.remaining_quantity:
            cancelled = replace(order, status=SimulatedOrderStatus.CANCELLED)
        else:
            with localcontext(_CONTEXT):
                cancelled = replace(order, quantity=order.quantity - quantity)
        self._store(cancelled)
        return cancelled

    def process(self, event: MarketEvent) -> tuple[SimulatedFill, ...]:
        """Fill the open orders this event can fill; a refusal restores the state from before the event."""
        orders = {key: self._orders[key] for key in self._open}
        fill_count, positions, cash = len(self._fills), dict(self._positions), self._cash
        consumed, last_event_at = dict(self._consumed_volume), self._last_event_at
        try:
            with localcontext(_CONTEXT):
                return self._process(event)
        except BaseException:
            self._orders.update(orders)
            self._open = dict.fromkeys(orders)
            del self._fills[fill_count:]
            self._positions, self._cash, self._consumed_volume, self._last_event_at = positions, cash, consumed, last_event_at
            raise

    def _process(self, event: MarketEvent) -> tuple[SimulatedFill, ...]:
        event.validate()
        if self._last_event_at is not None and event.occurred_at < self._last_event_at:
            raise EventBacktestValidationError("event_time_regression")
        if event.occurred_at != self._last_event_at:
            self._consumed_volume.clear()
        self._last_event_at = event.occurred_at
        event_fills: list[SimulatedFill] = []
        for order_id in tuple(self._open):
            order = self._advance_order(self._orders[order_id], event)
            self._store(order)
            if order.status not in {SimulatedOrderStatus.WORKING, SimulatedOrderStatus.PARTIALLY_FILLED}:
                continue
            if not event.session_open or order.instrument_id != event.instrument_id or not self._is_executable(order, event):
                continue
            taken = self._consumed_volume.get((event, order.side), _ZERO)
            opposite = OrderSide.SELL if order.side is OrderSide.BUY else OrderSide.BUY
            capacity = quantize_to_scale(event.available_volume * self._assumptions.maximum_participation, ROUND_DOWN)
            quantity = min(order.remaining_quantity, capacity - taken - self._consumed_volume.get((event, opposite), _ZERO))
            limit = order.limit_price if order.order_type in {SimulatedOrderType.LIMIT, SimulatedOrderType.STOP_LIMIT} else None
            if limit is not None:
                quantity = min(quantity, self._quantity_within_limit(order.side, event, limit, taken))
            if quantity <= 0:
                continue
            price = self._execution_price(order.side, event, taken, quantity)
            if limit is not None:  # absorbs the last-digit rounding of the square roots only
                price = min(price, limit) if order.side is OrderSide.BUY else max(price, limit)
            self._consumed_volume[(event, order.side)] = taken + quantity
            fee = self._fee(quantity, price)
            fill_id = _identity(order_id, "fill", len(self._fills), event.occurred_at, quantity, price, fee)
            fill = SimulatedFill(fill_id, order_id, order.instrument_id, event.occurred_at, order.side, quantity, price, fee)
            self._fills.append(fill)
            event_fills.append(fill)
            self._apply_fill_to_portfolio(fill)
            filled_quantity = order.filled_quantity + quantity
            status = SimulatedOrderStatus.FILLED if filled_quantity == order.quantity else SimulatedOrderStatus.PARTIALLY_FILLED
            self._store(replace(order, filled_quantity=filled_quantity, status=status))
        return tuple(event_fills)

    def result(self) -> EventBacktestResult:
        fills = tuple(self._fills)
        with localcontext(_CONTEXT):
            total_fees = sum((fill.fee for fill in fills), _ZERO)
            cash = sum((self._cash_change(fill) for fill in fills), _ZERO)
        return EventBacktestResult(tuple(self._orders.values()), fills, total_fees, cash, tuple(sorted(self._positions.values(), key=lambda item: item.instrument_id)), self._cash)

    def apply_corporate_actions(self, actions: list[CorporateAction], *, as_of: datetime) -> None:
        """Apply each effective, known action exactly once to simulated positions/cash."""
        if as_of.tzinfo is None:
            raise EventBacktestValidationError("corporate_action_timestamp_must_be_timezone_aware")
        for action in sorted(actions, key=lambda item: (item.effective_at, item.provider, item.source_identifier, item.revision)):
            key = (action.provider, action.source_identifier, action.revision)
            if key in self._applied_corporate_actions:
                continue
            if action.effective_at > as_of:
                raise EventBacktestValidationError("future_corporate_action")
            position = self._positions.get(action.instrument_id)
            if position is None or position.quantity == 0:
                self._applied_corporate_actions.add(key)
                continue
            try:
                with localcontext(_CONTEXT):
                    applied = apply_actions(position, self._cash, [action], as_of=as_of)
            except CorporateActionError as error:
                raise EventBacktestValidationError("corporate_action_rejected") from error
            successor_id = applied.position.instrument_id
            if applied.position.quantity != 0 and successor_id != action.instrument_id and self.position(successor_id) != 0:
                raise EventBacktestValidationError("corporate_action_position_merge_unsupported")
            del self._positions[action.instrument_id]
            if applied.position.quantity != 0:
                self._positions[applied.position.instrument_id] = self._recorded_position(
                    applied.position.instrument_id, applied.position.quantity, applied.position.average_cost
                )
            self._cash = CashBalance(applied.cash.currency, quantize_to_scale(applied.cash.amount, ROUND_FLOOR))
            self._applied_corporate_actions.add(key)

    def _advance_order(self, order: SimulatedOrder, event: MarketEvent) -> SimulatedOrder:
        if order.expires_at is not None and event.occurred_at >= order.expires_at:
            return replace(order, status=SimulatedOrderStatus.EXPIRED)
        if event.occurred_at < order.submitted_at + self._assumptions.latency:
            return order
        if order.order_type in {SimulatedOrderType.STOP, SimulatedOrderType.STOP_LIMIT} and not order.triggered:
            quoted = event.session_open and event.instrument_id == order.instrument_id
            triggered = quoted and (event.ask >= order.stop_price if order.side is OrderSide.BUY else event.bid <= order.stop_price)
            if not triggered:
                return replace(order, status=SimulatedOrderStatus.WORKING)
            order = replace(order, triggered=True, status=SimulatedOrderStatus.WORKING)
        elif order.status is SimulatedOrderStatus.PENDING_LATENCY:
            order = replace(order, status=SimulatedOrderStatus.WORKING)
        return order

    @staticmethod
    def _is_executable(order: SimulatedOrder, event: MarketEvent) -> bool:
        if order.order_type is SimulatedOrderType.LIMIT or (order.order_type is SimulatedOrderType.STOP_LIMIT and order.triggered):
            return event.ask <= order.limit_price if order.side is OrderSide.BUY else event.bid >= order.limit_price
        return order.order_type is SimulatedOrderType.MARKET or (order.order_type is SimulatedOrderType.STOP and order.triggered)

    def _execution_price(self, side: OrderSide, event: MarketEvent, taken: Decimal, quantity: Decimal) -> Decimal:
        """Average price of the units from ``taken`` to ``taken + quantity`` on this side of the event."""
        coefficient = self._assumptions.impact_coefficient
        start = (taken / event.available_volume).sqrt()
        end = ((taken + quantity) / event.available_volume).sqrt()
        impact = coefficient * (start * start + start * end + end * end) / (start + end)
        if side is OrderSide.BUY:
            return quantize_to_scale(event.ask * (_ONE + impact), ROUND_CEILING)
        price = quantize_to_scale(event.bid * (_ONE - impact), ROUND_FLOOR)
        if _MARGINAL * coefficient * end >= 1 or price <= 0:
            raise EventBacktestValidationError("impact_model_yields_non_positive_price")
        return price

    def _quantity_within_limit(self, side: OrderSide, event: MarketEvent, limit: Decimal, taken: Decimal) -> Decimal:
        """Quantity this side can still fill before its marginal impacted price reaches ``limit``."""
        coefficient = self._assumptions.impact_coefficient
        reachable = _ONE
        if coefficient > 0:
            headroom = limit / event.ask - 1 if side is OrderSide.BUY else 1 - limit / event.bid
            reachable = min(_ONE, max(_ZERO, headroom) / (_MARGINAL * coefficient)) ** 2
        return max(_ZERO, quantize_to_scale(event.available_volume * reachable, ROUND_DOWN) - taken)

    def _fee(self, quantity: Decimal, price: Decimal) -> Decimal:
        return quantize_to_scale(self._assumptions.fixed_fee + quantity * price * self._assumptions.commission_bps / Decimal("10000"), ROUND_CEILING)

    @staticmethod
    def _cash_change(fill: SimulatedFill) -> Decimal:
        notional = fill.quantity * fill.price
        return quantize_to_scale((-notional if fill.side is OrderSide.BUY else notional) - fill.fee, ROUND_FLOOR)

    @staticmethod
    def _recorded_position(instrument_id: str, quantity: Decimal, average_cost: Decimal) -> Position:
        """Round a holding against the account: fewer long units, more short ones, and the less favourable cost."""
        cost_rounding = ROUND_CEILING if quantity > 0 else ROUND_FLOOR
        return Position(instrument_id, quantize_to_scale(quantity, ROUND_FLOOR), quantize_to_scale(average_cost, cost_rounding))

    def _apply_fill_to_portfolio(self, fill: SimulatedFill) -> None:
        existing = self._positions.get(fill.instrument_id, Position(fill.instrument_id, Decimal("0"), Decimal("0")))
        delta = fill.quantity if fill.side is OrderSide.BUY else -fill.quantity
        updated_quantity = existing.quantity + delta
        if existing.quantity == 0 or existing.quantity * delta > 0:
            average_cost = (abs(existing.quantity) * existing.average_cost + abs(delta) * fill.price) / abs(updated_quantity)
        elif updated_quantity == 0:
            average_cost = Decimal("0")
        elif existing.quantity * updated_quantity < 0:
            average_cost = fill.price
        else:
            average_cost = existing.average_cost
        self._positions[fill.instrument_id] = self._recorded_position(fill.instrument_id, updated_quantity, average_cost)
        self._cash = CashBalance(self._cash.currency, self._cash.amount + self._cash_change(fill))
