"""Phase TL-1 -- an immutable, content-addressed trade ledger for one close-to-close backtest.

``RESEARCH_ONLY``. A ledger is a *reading* of an experiment that already exists: the
exposure series, the bar closes and the cost model that produced the aggregate result
are replayed through the existing engine
(:func:`trade_platform.research.run_vectorized_backtest`) and then split into round
trips. It adds no strategy, no signal and no economic assumption, and it is never an
order, a fill or a recommendation.

Execution model (``close-to-close-vectorized-v1``)
--------------------------------------------------
The engine applies the exposure ``signals[t-1]`` to the close-to-close return of period
``t`` (``closes[t] / closes[t-1] - 1``) and charges ``CostModel.cost(|position change|)``
in the first period that carries the new position. A *trade* is a maximal run of periods
with one unchanged, non-zero exposure:

* entry: the close of bar ``s-1`` (the bar whose signal first carries the exposure);
* last held bar: bar ``e``; the exit price is its close when the trade is closed;
* ``entry_cost`` is the cost charged in period ``s`` for the whole position change
  (a flip or a resize is one change, charged once, to the trade it opens);
* ``exit_cost`` is the cost charged in period ``e+1`` when the exposure returns to zero
  (``SEPARATE_PERIOD``); when another exposure follows directly, the change is already in
  that trade's entry cost (``IN_NEXT_ENTRY``, exit cost ``0``);
* a trade still held at the last bar is ``OPEN_AT_END_OF_DATA``: no exit price, no exit
  cost, and its returns are marked at the last bar, not realised.

Stop-loss, take-profit, R-multiple, order quantity and fills do not exist in this
execution model and are declared ``NOT_RECORDED``; nothing reconstructs them. Exposure
is a signed fraction of equity (``FRACTION_OF_EQUITY``), not a quantity.

Arithmetic and identity
-----------------------
Every calculation runs in the explicit :data:`CONTEXT_V1` (28 significant digits,
round-half-even), never in the ambient decimal context, and the module refuses inputs
that need more than 28 digits instead of rounding them. A value is serialised by
:func:`canonical_decimal_text`, which reads the decimal's digit tuple and therefore
cannot depend on any context. The ledger hash covers exactly the persisted values; a
read-back that does not reproduce it is refused.

Reconciliation (mandatory; a ledger that does not reconcile is never built)
--------------------------------------------------------------------------
1. The engine replay equals the experiment's own aggregate (period returns, total return,
   turnover), exactly.
2. The per-period returns this module derives equal the engine's, exactly.
3. Every period with a position change is attributed to exactly one trade, and the trade
   costs sum to the engine's period costs, exactly.
4. Compounding the trades' net growth reproduces ``1 + total_return`` within the declared
   rounding bound (28-digit arithmetic cannot make a different multiplication order
   byte-identical).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)
from enum import StrEnum
from itertools import pairwise
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5

from .evidence_tier_authority_v1 import EvidenceTierV1
from .research import BacktestResult, CostModel, ResearchValidationError, run_vectorized_backtest
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "backtest-trade-ledger-v1"
CALCULATION_VERSION_V1: Final = "backtest-trade-ledger-calculation-v1"
EXECUTION_MODEL_VERSION_V1: Final = "close-to-close-vectorized-v1"
EXPOSURE_UNIT_V1: Final = "FRACTION_OF_EQUITY"
NOT_RECORDED: Final = "NOT_RECORDED"
NOT_RECORDED_FIELDS_V1: Final = ("stop_loss", "take_profit", "r_multiple", "quantity", "fills")
MAX_DIGITS_V1: Final = 28
MAX_SCALE_V1: Final = 64
MAX_TRADES_V1: Final = 100_000
CLAIM_CEILINGS_V1: Final[Mapping[EvidenceTierV1, str]] = {
    EvidenceTierV1.T0_SYNTHETIC: "ENGINEERING_ONLY_SYNTHETIC_FIXTURE_NOT_MARKET_DATA",
    EvidenceTierV1.T1_RETROSPECTIVE: "DESCRIPTIVE_ONLY_RETROSPECTIVE_NO_PERFORMANCE_OR_EXECUTABLE_RETURN_CLAIM",
}
CLAIM_V1: Final = "RESEARCH_REPLAY_OF_CLOSE_TO_CLOSE_EXPOSURE_NOT_EXECUTABLE_RETURNS"

# The one arithmetic context of calculation version 1. It equals Python's default
# precision but is stated here so no ambient setting can change an identity.
CONTEXT_V1: Final = Context(prec=MAX_DIGITS_V1, rounding=ROUND_HALF_EVEN, Emin=-999_999, Emax=999_999,
                            capitals=1, clamp=0, flags=[], traps=[InvalidOperation, DivisionByZero, Overflow])
_WIDE: Final = Context(prec=200, rounding=ROUND_HALF_EVEN, Emin=-999_999, Emax=999_999, traps=[InvalidOperation])
_SYNTHETIC_MARKER: Final = "synthetic"
_NAMESPACE: Final = uuid5(NAMESPACE_URL, "trade_platform.backtest_trade_ledger_v1")
_ZERO: Final = Decimal(0)
_ONE: Final = Decimal(1)


class TradeLedgerError(ValueError):
    """A stable, code-style message: the ledger is refused, never partially built."""


class TradeDirectionV1(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class TradeStatusV1(StrEnum):
    CLOSED = "CLOSED"
    OPEN_AT_END_OF_DATA = "OPEN_AT_END_OF_DATA"


class ExitCostAttributionV1(StrEnum):
    SEPARATE_PERIOD = "SEPARATE_PERIOD"
    IN_NEXT_ENTRY = "IN_NEXT_ENTRY"
    NOT_REALIZED = "NOT_REALIZED"


# ---------------------------------------------------------------------------
# Canonical values
# ---------------------------------------------------------------------------


def canonical_decimal_text(value: Decimal) -> str:
    """Plain, minimal text of ``value``; independent of the ambient decimal context.

    ``1.50`` and ``1.5`` give ``1.5`` and zero gives ``0``. More than
    :data:`MAX_DIGITS_V1` significant digits, or an exponent outside the supported range,
    is refused rather than rounded.
    """
    if not isinstance(value, Decimal) or not value.is_finite():
        raise TradeLedgerError("value_must_be_a_finite_decimal")
    sign, digits_tuple, exponent = value.as_tuple()
    if not isinstance(exponent, int):
        raise TradeLedgerError("value_must_be_a_finite_decimal")
    digits = list(digits_tuple)
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exponent += 1
    if all(item == 0 for item in digits):
        return "0"
    if len(digits) > MAX_DIGITS_V1 or exponent < -MAX_SCALE_V1 or exponent + len(digits) > MAX_DIGITS_V1:
        raise TradeLedgerError("decimal_precision_unsupported")
    text = "".join(str(item) for item in digits)
    if exponent >= 0:
        text += "0" * exponent
    elif -exponent >= len(text):
        text = "0." + "0" * (-exponent - len(text)) + text
    else:
        text = text[:exponent] + "." + text[exponent:]
    return "-" + text if sign else text


def _iso(value: datetime) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise TradeLedgerError("timestamp_must_be_timezone_aware")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _utc(value: datetime) -> datetime:
    _iso(value)
    return value.astimezone(UTC)


def _optional_text(value: Decimal | None) -> str | None:
    return None if value is None else canonical_decimal_text(value)


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LedgerTradeV1:
    trade_index: int
    direction: TradeDirectionV1
    status: TradeStatusV1
    exposure: Decimal
    entry_bar_index: int
    entry_at: datetime
    entry_price: Decimal
    last_held_bar_index: int
    last_held_bar_at: datetime
    last_held_bar_price: Decimal
    exit_at: datetime | None
    exit_price: Decimal | None
    holding_periods: int
    holding_seconds: int
    entry_turnover: Decimal
    entry_cost: Decimal
    exit_turnover: Decimal | None
    exit_cost: Decimal | None
    exit_cost_attribution: ExitCostAttributionV1
    gross_return: Decimal
    net_return: Decimal

    def payload(self) -> dict[str, Any]:
        """The exact values that are hashed and persisted."""
        return {
            "trade_index": self.trade_index, "direction": self.direction.value, "status": self.status.value,
            "exposure": canonical_decimal_text(self.exposure), "entry_bar_index": self.entry_bar_index,
            "entry_at": _iso(self.entry_at), "entry_price": canonical_decimal_text(self.entry_price),
            "last_held_bar_index": self.last_held_bar_index, "last_held_bar_at": _iso(self.last_held_bar_at),
            "last_held_bar_price": canonical_decimal_text(self.last_held_bar_price),
            "exit_at": None if self.exit_at is None else _iso(self.exit_at),
            "exit_price": _optional_text(self.exit_price),
            "holding_periods": self.holding_periods, "holding_seconds": self.holding_seconds,
            "entry_turnover": canonical_decimal_text(self.entry_turnover),
            "entry_cost": canonical_decimal_text(self.entry_cost),
            "exit_turnover": _optional_text(self.exit_turnover), "exit_cost": _optional_text(self.exit_cost),
            "exit_cost_attribution": self.exit_cost_attribution.value,
            "gross_return": canonical_decimal_text(self.gross_return),
            "net_return": canonical_decimal_text(self.net_return),
        }


@dataclass(frozen=True, slots=True)
class AggregateExpectationV1:
    """The experiment's own aggregate result, which the ledger must reproduce."""

    period_returns: tuple[Decimal, ...]
    total_return: Decimal
    turnover: Decimal

    @classmethod
    def from_backtest_result(cls, result: BacktestResult) -> AggregateExpectationV1:
        return cls(tuple(result.period_returns), result.total_return, result.turnover)

    @classmethod
    def from_wire(cls, wire: Mapping[str, Any]) -> AggregateExpectationV1:
        """From a persisted ``vector_result`` (``Decimal`` values were stored as text)."""
        try:
            returns = tuple(Decimal(str(item)) for item in wire["period_returns"])
            return cls(returns, Decimal(str(wire["total_return"])), Decimal(str(wire["turnover"])))
        except (KeyError, TypeError, ArithmeticError) as error:
            raise TradeLedgerError("aggregate_result_incomplete") from error


@dataclass(frozen=True, slots=True)
class LedgerReconciliationV1:
    period_count: int
    trade_count: int
    total_return: Decimal
    turnover: Decimal
    cost_total: Decimal
    cost_attributed_to_trades: Decimal
    trade_compounding_residual: Decimal
    residual_bound: Decimal
    period_returns_hash: str

    def payload(self) -> dict[str, Any]:
        return {
            "period_count": self.period_count, "trade_count": self.trade_count,
            "total_return": canonical_decimal_text(self.total_return), "turnover": canonical_decimal_text(self.turnover),
            "cost_total": canonical_decimal_text(self.cost_total),
            "cost_attributed_to_trades": canonical_decimal_text(self.cost_attributed_to_trades),
            "trade_compounding_residual": canonical_decimal_text(self.trade_compounding_residual),
            "residual_bound": canonical_decimal_text(self.residual_bound),
            "period_returns_hash": self.period_returns_hash, "reconciled": True,
        }


@dataclass(frozen=True, slots=True)
class TradeLedgerV1:
    experiment_id: UUID
    strategy_version_id: UUID
    dataset_version_id: UUID
    strategy_version: str
    dataset_version: str
    instrument_id: str
    cost_model_version: str
    fixed_per_turnover: Decimal
    percentage_per_turnover: Decimal
    spread_fraction_per_turnover: Decimal
    evidence_tier: EvidenceTierV1
    first_bar_at: datetime
    last_bar_at: datetime
    bar_count: int
    trades: tuple[LedgerTradeV1, ...]
    reconciliation: LedgerReconciliationV1
    ledger_id: UUID = field(init=False)
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "ledger_id", uuid5(_NAMESPACE, digest))

    @property
    def claim_ceiling(self) -> str:
        return CLAIM_CEILINGS_V1[self.evidence_tier]

    def header_identity(self) -> dict[str, Any]:
        """Every identity field except the trade list and the reconciliation (cheap: no per-trade work)."""
        return {
            "schema_version": SCHEMA_VERSION_V1, "claim": CLAIM_V1, "claim_ceiling": self.claim_ceiling,
            "calculation_version": CALCULATION_VERSION_V1, "execution_model_version": EXECUTION_MODEL_VERSION_V1,
            "exposure_unit": EXPOSURE_UNIT_V1, "not_recorded": list(NOT_RECORDED_FIELDS_V1),
            "experiment_id": str(self.experiment_id), "strategy_version_id": str(self.strategy_version_id),
            "dataset_version_id": str(self.dataset_version_id), "strategy_version": self.strategy_version,
            "dataset_version": self.dataset_version, "instrument_id": self.instrument_id,
            "cost_model_version": self.cost_model_version,
            "costs": {
                "fixed_per_turnover": canonical_decimal_text(self.fixed_per_turnover),
                "percentage_per_turnover": canonical_decimal_text(self.percentage_per_turnover),
                "spread_fraction_per_turnover": canonical_decimal_text(self.spread_fraction_per_turnover),
            },
            "evidence_tier": self.evidence_tier.value, "first_bar_at": _iso(self.first_bar_at),
            "last_bar_at": _iso(self.last_bar_at), "bar_count": self.bar_count,
        }

    def identity(self) -> dict[str, Any]:
        return {
            **self.header_identity(),
            "trades": [trade.payload() for trade in self.trades], "reconciliation": self.reconciliation.payload(),
        }


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or not value.isascii():
        raise TradeLedgerError(f"{name}_must_be_nonempty_trimmed_ascii_text")
    return value


def _checked_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise TradeLedgerError(f"{name}_must_be_a_decimal")
    canonical_decimal_text(value)  # finite and within the supported precision
    return value


def _compound(factors: Sequence[Decimal]) -> Decimal:
    growth = _ONE
    for factor in factors:
        growth = CONTEXT_V1.multiply(growth, factor)
    return growth


def build_trade_ledger_v1(
    *, experiment_id: UUID, strategy_version_id: UUID, dataset_version_id: UUID, strategy_version: str,
    dataset_version: str, instrument_id: str, cost_model_version: str, costs: CostModel,
    bar_times: Sequence[datetime], closes: Sequence[Decimal], exposures: Sequence[Decimal],
    evidence_tier: EvidenceTierV1, aggregate: AggregateExpectationV1,
) -> TradeLedgerV1:
    """Replay one experiment, split it into trades and prove the split reconciles."""
    if not isinstance(evidence_tier, EvidenceTierV1) or evidence_tier not in CLAIM_CEILINGS_V1:
        raise TradeLedgerError("evidence_tier_not_admitted_for_a_trade_ledger")
    for name, identity in (("experiment_id", experiment_id), ("strategy_version_id", strategy_version_id),
                           ("dataset_version_id", dataset_version_id)):
        if not isinstance(identity, UUID):
            raise TradeLedgerError(f"{name}_must_be_a_uuid")
    _text(strategy_version, "strategy_version")
    _text(dataset_version, "dataset_version")
    _text(instrument_id, "instrument_id")
    _text(cost_model_version, "cost_model_version")
    if not isinstance(costs, CostModel):
        raise TradeLedgerError("cost_model_missing")
    cost_parts = tuple(_checked_decimal(item, "cost_parameter") for item in (
        costs.fixed_per_turnover, costs.percentage_per_turnover, costs.spread_fraction_per_turnover))
    if any(item < 0 for item in cost_parts):
        raise TradeLedgerError("cost_parameter_must_not_be_negative")
    count = len(closes)
    if count < 2 or len(bar_times) != count or len(exposures) != count:
        raise TradeLedgerError("bars_and_exposures_must_align_and_cover_two_bars")
    times = tuple(_utc(item) for item in bar_times)
    if any(later <= earlier for earlier, later in pairwise(times)):
        raise TradeLedgerError("bar_times_must_be_strictly_increasing")
    prices = tuple(_checked_decimal(item, "close") for item in closes)
    signals = tuple(_checked_decimal(item, "exposure") for item in exposures)
    if any(item <= 0 for item in prices):
        raise TradeLedgerError("close_must_be_positive")
    if not isinstance(aggregate, AggregateExpectationV1) or not aggregate.period_returns:
        raise TradeLedgerError("aggregate_result_incomplete")
    for item in (*aggregate.period_returns, aggregate.total_return, aggregate.turnover):
        _checked_decimal(item, "aggregate_value")

    with localcontext(CONTEXT_V1):
        try:
            replay = run_vectorized_backtest(list(prices), list(signals), costs)
        except ResearchValidationError as error:
            raise TradeLedgerError("engine_replay_refused") from error
        if (tuple(replay.period_returns) != tuple(aggregate.period_returns)
                or replay.total_return != aggregate.total_return or replay.turnover != aggregate.turnover):
            raise TradeLedgerError("engine_replay_differs_from_experiment_aggregate")
        trades, derived = _split_trades(times, prices, signals, costs)

    if derived["period_returns"] != tuple(replay.period_returns):
        raise TradeLedgerError("derived_period_returns_differ_from_engine")
    if derived["cost_total"] != derived["cost_attributed"]:
        raise TradeLedgerError("trade_costs_do_not_cover_every_position_change")
    if len(trades) > MAX_TRADES_V1:
        raise TradeLedgerError("too_many_trades")
    growth = _compound([CONTEXT_V1.add(_ONE, trade.net_return) for trade in trades])
    residual = abs(CONTEXT_V1.subtract(growth, CONTEXT_V1.add(_ONE, aggregate.total_return)))
    bound = Decimal(count + len(trades)) * Decimal("1E-26")
    if residual > bound:
        raise TradeLedgerError("trade_compounding_differs_from_aggregate_beyond_rounding_bound")
    reconciliation = LedgerReconciliationV1(
        period_count=count - 1, trade_count=len(trades), total_return=aggregate.total_return,
        turnover=aggregate.turnover, cost_total=derived["cost_total"], cost_attributed_to_trades=derived["cost_attributed"],
        trade_compounding_residual=residual, residual_bound=bound,
        period_returns_hash=identity_hash_v1({"period_returns": [canonical_decimal_text(i) for i in aggregate.period_returns]}),
    )
    return TradeLedgerV1(
        experiment_id=experiment_id, strategy_version_id=strategy_version_id, dataset_version_id=dataset_version_id,
        strategy_version=strategy_version, dataset_version=dataset_version, instrument_id=instrument_id,
        cost_model_version=cost_model_version, fixed_per_turnover=cost_parts[0], percentage_per_turnover=cost_parts[1],
        spread_fraction_per_turnover=cost_parts[2], evidence_tier=evidence_tier, first_bar_at=times[0],
        last_bar_at=times[-1], bar_count=count, trades=trades, reconciliation=reconciliation,
    )


def _split_trades(
    times: Sequence[datetime], prices: Sequence[Decimal], signals: Sequence[Decimal], costs: CostModel,
) -> tuple[tuple[LedgerTradeV1, ...], dict[str, Any]]:
    """Mirror the engine's per-period arithmetic and cut it into trades (context set by the caller)."""
    count = len(prices)
    previous = _ZERO
    period_returns: list[Decimal] = []
    cost_total = _ZERO
    segments: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for index in range(1, count):
        position = signals[index - 1]
        turnover = abs(position - previous)
        cost = costs.cost(turnover)
        gross = position * (prices[index] / prices[index - 1] - _ONE)
        net = gross - cost
        period_returns.append(net)
        cost_total = _WIDE.add(cost_total, cost)
        if position != previous and current is not None:
            if position == 0:
                current["exit_period"] = {"turnover": turnover, "cost": cost, "net": net}
                current["end"] = "FLAT"
            else:
                current["end"] = "CHANGE"
            segments.append(current)
            current = None
        if position != 0 and current is None:
            current = {"position": position, "start": index, "last": index, "entry_turnover": turnover,
                       "entry_cost": cost, "gross": [_ONE + gross], "net": [_ONE + net], "exit_period": None, "end": None}
        elif position != 0 and current is not None:
            current["last"] = index
            current["gross"].append(_ONE + gross)
            current["net"].append(_ONE + net)
        previous = position
    if current is not None:
        current["end"] = "OPEN"
        segments.append(current)

    trades: list[LedgerTradeV1] = []
    attributed = _ZERO
    for number, segment in enumerate(segments):
        start, last = segment["start"], segment["last"]
        position = segment["position"]
        entry_index = start - 1
        closed = segment["end"] != "OPEN"
        exit_period = segment["exit_period"]
        net_factors = list(segment["net"])
        if exit_period is not None:
            net_factors.append(_ONE + exit_period["net"])
            exit_turnover, exit_cost = exit_period["turnover"], exit_period["cost"]
            attribution = ExitCostAttributionV1.SEPARATE_PERIOD
        elif closed:
            exit_turnover, exit_cost = _ZERO, _ZERO
            attribution = ExitCostAttributionV1.IN_NEXT_ENTRY
        else:
            exit_turnover = exit_cost = None
            attribution = ExitCostAttributionV1.NOT_REALIZED
        attributed = _WIDE.add(_WIDE.add(attributed, segment["entry_cost"]), exit_cost if exit_cost is not None else _ZERO)
        trades.append(LedgerTradeV1(
            trade_index=number, direction=TradeDirectionV1.LONG if position > 0 else TradeDirectionV1.SHORT,
            status=TradeStatusV1.CLOSED if closed else TradeStatusV1.OPEN_AT_END_OF_DATA, exposure=position,
            entry_bar_index=entry_index, entry_at=times[entry_index], entry_price=prices[entry_index],
            last_held_bar_index=last, last_held_bar_at=times[last], last_held_bar_price=prices[last],
            exit_at=times[last] if closed else None, exit_price=prices[last] if closed else None,
            holding_periods=last - start + 1, holding_seconds=int((times[last] - times[entry_index]).total_seconds()),
            entry_turnover=segment["entry_turnover"], entry_cost=segment["entry_cost"], exit_turnover=exit_turnover,
            exit_cost=exit_cost, exit_cost_attribution=attribution,
            gross_return=_compound(segment["gross"]) - _ONE, net_return=_compound(net_factors) - _ONE,
        ))
    derived = {"period_returns": tuple(period_returns), "cost_total": cost_total, "cost_attributed": attributed}
    return tuple(trades), derived


# ---------------------------------------------------------------------------
# Adapter for the Trend V2 research run (the existing, fully-evidenced producer)
# ---------------------------------------------------------------------------


def build_ledger_from_trend_run_v1(run: Any, *, costs: CostModel, cost_model_version: str,
                                   evidence_tier: EvidenceTierV1) -> TradeLedgerV1:
    """Ledger for a :class:`~trade_platform.trend_research_v2.TrendResearchRun`.

    The run supplies the experiment identity, the sealed dataset bars, the exposure series
    and the engine's aggregate result; the caller supplies the cost model that produced it
    and the dataset's evidence tier. A wrong cost model cannot reconcile and is refused.
    """
    dataset = run.dataset
    exposures = run.signal_series.require_available()
    return build_trade_ledger_v1(
        experiment_id=run.run_id, strategy_version_id=run.definition.strategy_version_id,
        dataset_version_id=run.dataset.dataset_version_id, strategy_version=run.definition.strategy_version,
        dataset_version=dataset.version, instrument_id=dataset.instrument_id, cost_model_version=cost_model_version,
        costs=costs, bar_times=[bar.occurred_at for bar in dataset.bars], closes=[bar.close for bar in dataset.bars],
        exposures=exposures, evidence_tier=evidence_tier,
        aggregate=AggregateExpectationV1.from_backtest_result(run.vector_result),
    )


# ---------------------------------------------------------------------------
# Persistence and read-back
# ---------------------------------------------------------------------------

_TRADE_COLUMNS: Final = (
    "trade_index", "direction", "status", "exposure", "entry_bar_index", "entry_at", "entry_price",
    "last_held_bar_index", "last_held_bar_at", "last_held_bar_price", "exit_at", "exit_price", "holding_periods",
    "holding_seconds", "entry_turnover", "entry_cost", "exit_turnover", "exit_cost", "exit_cost_attribution",
    "gross_return", "net_return",
)


def _trade_from_row(row: Sequence[Any]) -> LedgerTradeV1:
    values = dict(zip(_TRADE_COLUMNS, row, strict=True))
    return LedgerTradeV1(
        trade_index=int(values["trade_index"]), direction=TradeDirectionV1(values["direction"]),
        status=TradeStatusV1(values["status"]), exposure=values["exposure"],
        entry_bar_index=int(values["entry_bar_index"]), entry_at=_utc(values["entry_at"]),
        entry_price=values["entry_price"], last_held_bar_index=int(values["last_held_bar_index"]),
        last_held_bar_at=_utc(values["last_held_bar_at"]), last_held_bar_price=values["last_held_bar_price"],
        exit_at=None if values["exit_at"] is None else _utc(values["exit_at"]), exit_price=values["exit_price"],
        holding_periods=int(values["holding_periods"]), holding_seconds=int(values["holding_seconds"]),
        entry_turnover=values["entry_turnover"], entry_cost=values["entry_cost"],
        exit_turnover=values["exit_turnover"], exit_cost=values["exit_cost"],
        exit_cost_attribution=ExitCostAttributionV1(values["exit_cost_attribution"]),
        gross_return=values["gross_return"], net_return=values["net_return"],
    )


_LEDGER_INSERT_SQL: Final = (
    "INSERT INTO backtest_trade_ledgers (ledger_id,experiment_id,strategy_version_id,dataset_version_id,"
    "strategy_version,dataset_version,instrument_id,cost_model_version,cost_fixed_per_turnover,"
    "cost_percentage_per_turnover,cost_spread_fraction_per_turnover,evidence_tier,claim_ceiling,schema_version,"
    "calculation_version,execution_model_version,exposure_unit,first_bar_at,last_bar_at,bar_count,trade_count,"
    "reconciliation,content_hash) VALUES "
    "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) "
    "ON CONFLICT (ledger_id) DO NOTHING RETURNING ledger_id"
)
_TRADE_INSERT_SQL: Final = (
    "INSERT INTO backtest_trades (ledger_id,trade_index,direction,status,exposure,entry_bar_index,entry_at,"
    "entry_price,last_held_bar_index,last_held_bar_at,last_held_bar_price,exit_at,exit_price,holding_periods,"
    "holding_seconds,entry_turnover,entry_cost,exit_turnover,exit_cost,exit_cost_attribution,gross_return,"
    "net_return) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
)
_TRADE_SELECT_SQL: Final = (
    "SELECT trade_index,direction,status,exposure,entry_bar_index,entry_at,entry_price,last_held_bar_index,"
    "last_held_bar_at,last_held_bar_price,exit_at,exit_price,holding_periods,holding_seconds,entry_turnover,"
    "entry_cost,exit_turnover,exit_cost,exit_cost_attribution,gross_return,net_return "
    "FROM backtest_trades WHERE ledger_id=%s ORDER BY trade_index"
)
_LEDGER_SELECT_SQL: Final = (
    "SELECT l.ledger_id,l.experiment_id,l.strategy_version_id,l.dataset_version_id,l.strategy_version,"
    "l.dataset_version,l.instrument_id,l.cost_model_version,l.cost_fixed_per_turnover,"
    "l.cost_percentage_per_turnover,l.cost_spread_fraction_per_turnover,l.evidence_tier,l.first_bar_at,"
    "l.last_bar_at,l.bar_count,l.reconciliation,l.content_hash,l.trade_count,l.schema_version "
    "FROM backtest_trade_ledgers l WHERE "
)
_BY_LEDGER_SQL: Final = _LEDGER_SELECT_SQL + "l.ledger_id=%s"
BY_EXPERIMENT_SQL: Final = (
    _LEDGER_SELECT_SQL + "l.experiment_id=%s AND l.calculation_version=%s AND l.execution_model_version=%s"
)


class PostgresTradeLedgerStoreV1:
    """Append-only persistence. Re-materialising the same ledger is a verified no-op."""

    def __init__(self, database: Any) -> None:
        self._database = database

    def persist(self, ledger: TradeLedgerV1) -> UUID:
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT e.strategy_version_id,e.dataset_version_id,sv.version,dv.version,ds.provider "
                    "FROM research_experiments e JOIN strategy_versions sv USING(strategy_version_id) "
                    "JOIN dataset_versions dv USING(dataset_version_id) JOIN datasets ds ON ds.dataset_id=dv.dataset_id "
                    "WHERE e.experiment_id=%s",
                    (ledger.experiment_id,),
                )
                experiment = cursor.fetchone()
                if experiment is None:
                    raise TradeLedgerError("experiment_not_found")
                if ((UUID(str(experiment[0])), UUID(str(experiment[1])), str(experiment[2]), str(experiment[3]))
                        != (ledger.strategy_version_id, ledger.dataset_version_id, ledger.strategy_version,
                            ledger.dataset_version)):
                    raise TradeLedgerError("ledger_identity_differs_from_experiment")
                # The claimed tier must agree with the dataset's own provenance: a synthetic provider is T0 and
                # nothing else; real-provider data can never be labelled synthetic engineering evidence.
                if (_SYNTHETIC_MARKER in str(experiment[4]).lower()) != (ledger.evidence_tier is EvidenceTierV1.T0_SYNTHETIC):
                    raise TradeLedgerError("evidence_tier_differs_from_dataset_provenance")
                cursor.execute(
                    _LEDGER_INSERT_SQL,
                    (ledger.ledger_id, ledger.experiment_id, ledger.strategy_version_id, ledger.dataset_version_id,
                     ledger.strategy_version, ledger.dataset_version, ledger.instrument_id, ledger.cost_model_version,
                     ledger.fixed_per_turnover, ledger.percentage_per_turnover, ledger.spread_fraction_per_turnover,
                     ledger.evidence_tier.value, ledger.claim_ceiling, SCHEMA_VERSION_V1, CALCULATION_VERSION_V1,
                     EXECUTION_MODEL_VERSION_V1, EXPOSURE_UNIT_V1, ledger.first_bar_at, ledger.last_bar_at,
                     ledger.bar_count, len(ledger.trades), _json(ledger.reconciliation.payload()), ledger.content_hash),
                )
                inserted = cursor.fetchone()
                if inserted is not None:
                    for trade in ledger.trades:
                        cursor.execute(
                            _TRADE_INSERT_SQL,
                            (ledger.ledger_id, trade.trade_index, trade.direction.value, trade.status.value,
                             trade.exposure, trade.entry_bar_index, trade.entry_at, trade.entry_price,
                             trade.last_held_bar_index, trade.last_held_bar_at, trade.last_held_bar_price,
                             trade.exit_at, trade.exit_price, trade.holding_periods, trade.holding_seconds,
                             trade.entry_turnover, trade.entry_cost, trade.exit_turnover, trade.exit_cost,
                             trade.exit_cost_attribution.value, trade.gross_return, trade.net_return),
                        )
        except TradeLedgerError:
            raise
        except Exception as error:
            raise TradeLedgerError("trade_ledger_persistence_failed") from error
        stored = self.get(ledger.ledger_id)
        if stored is None or stored.content_hash != ledger.content_hash:
            raise TradeLedgerError("stored_ledger_does_not_reproduce_its_hash")
        return ledger.ledger_id

    def get(self, ledger_id: UUID) -> TradeLedgerV1 | None:
        return self._load(_BY_LEDGER_SQL, (ledger_id,))

    def get_for_experiment(self, experiment_id: UUID) -> TradeLedgerV1 | None:
        return self._load(BY_EXPERIMENT_SQL, (experiment_id, CALCULATION_VERSION_V1, EXECUTION_MODEL_VERSION_V1))

    def _load(self, sql: str, params: tuple[Any, ...]) -> TradeLedgerV1 | None:
        with self._database.transaction() as connection, connection.cursor() as cursor:
            return load_ledger_v1(cursor, sql, params)


def _json(value: Mapping[str, Any]) -> str:
    import json
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def load_ledger_v1(cursor: Any, sql: str, params: tuple[Any, ...]) -> TradeLedgerV1 | None:
    """Run one of this module's fixed ledger queries and rebuild it; the rebuilt hash must equal the stored one."""
    cursor.execute(sql, params)
    row = cursor.fetchone()
    if row is None:
        return None
    cursor.execute(_TRADE_SELECT_SQL, (row[0],))
    trades = tuple(_trade_from_row(item) for item in cursor.fetchall())
    stored = row[15]
    reconciliation = LedgerReconciliationV1(
        period_count=int(stored["period_count"]), trade_count=int(stored["trade_count"]),
        total_return=Decimal(stored["total_return"]), turnover=Decimal(stored["turnover"]),
        cost_total=Decimal(stored["cost_total"]), cost_attributed_to_trades=Decimal(stored["cost_attributed_to_trades"]),
        trade_compounding_residual=Decimal(stored["trade_compounding_residual"]),
        residual_bound=Decimal(stored["residual_bound"]), period_returns_hash=str(stored["period_returns_hash"]),
    )
    ledger = TradeLedgerV1(
        experiment_id=UUID(str(row[1])), strategy_version_id=UUID(str(row[2])), dataset_version_id=UUID(str(row[3])),
        strategy_version=str(row[4]), dataset_version=str(row[5]), instrument_id=str(row[6]),
        cost_model_version=str(row[7]), fixed_per_turnover=row[8], percentage_per_turnover=row[9],
        spread_fraction_per_turnover=row[10], evidence_tier=EvidenceTierV1(row[11]), first_bar_at=_utc(row[12]),
        last_bar_at=_utc(row[13]), bar_count=int(row[14]), trades=trades, reconciliation=reconciliation,
    )
    if (ledger.content_hash != str(row[16]) or ledger.ledger_id != UUID(str(row[0])) or len(trades) != int(row[17])
            or str(row[18]) != SCHEMA_VERSION_V1):
        raise TradeLedgerError("stored_ledger_does_not_reproduce_its_hash")
    return ledger


def ledger_view_v1(ledger: TradeLedgerV1 | None) -> dict[str, Any]:
    """The read-only projection: the ledger, or an explicit ``NOT_RECORDED`` -- never a guess."""
    if ledger is None:
        return {"state": NOT_RECORDED, "reason": "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT", "trades": []}
    return {
        "state": "AVAILABLE", "ledger_id": str(ledger.ledger_id), "content_hash": ledger.content_hash,
        "schema_version": SCHEMA_VERSION_V1, "calculation_version": CALCULATION_VERSION_V1,
        "execution_model_version": EXECUTION_MODEL_VERSION_V1, "exposure_unit": EXPOSURE_UNIT_V1,
        "evidence_tier": ledger.evidence_tier.value, "claim_ceiling": ledger.claim_ceiling, "claim": CLAIM_V1,
        "not_recorded": {name: NOT_RECORDED for name in NOT_RECORDED_FIELDS_V1},
        **{key: ledger.header_identity()[key] for key in (
            "experiment_id", "strategy_version_id", "dataset_version_id", "strategy_version", "dataset_version",
            "instrument_id", "cost_model_version", "costs", "first_bar_at", "last_bar_at", "bar_count")},
        "reconciliation": ledger.reconciliation.payload(),
        "trades": [trade.payload() for trade in ledger.trades],
    }
