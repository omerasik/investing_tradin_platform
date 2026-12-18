"""Phase TL-2 -- reconciled equity and drawdown evidence for one persisted close-to-close backtest.

``RESEARCH_ONLY``, read-only and derived. Nothing here is stored, ordered, filled or
recommended; it re-reads two already-persisted artefacts of the same experiment -- the
engine's ``vector_result`` and the hash-verified trade ledger -- and proves that they
describe one consistent path before exposing it.

Three different quantities are kept apart and labelled, never merged:

``strategy_equity``
    Simulated strategy equity marked at **every bar close**, including the exposure that
    is still open. It is the compounding of the engine's per-period net returns
    (``equity[t] = equity[t-1] * (1 + net[t])``, ``equity[0] = 1``), in the explicit
    :data:`~trade_platform.backtest_trade_ledger_v1.CONTEXT_V1`. Unit: multiples of the
    initial equity; there is no account currency and no position size.

``realized_balance``
    The compounding of the **closed** trades only, stepping at the bar where each trade's
    last cost is realised. It is *not* mark-to-market: while a trade is open it does not
    move. It is shown beside the equity so the difference (the open exposure) is visible,
    and is never called equity.

``drawdown``
    ``strategy_equity / running_peak - 1`` over the declared bar-close series (the peak
    includes the initial ``1``). Its valuation frequency is therefore the bar frequency;
    a loss that happened and recovered **inside** one bar is invisible, and the
    ``intraperiod_risk`` block says so as ``UNAVAILABLE`` -- no intrabar price, adverse
    excursion or fill is inferred.

Fail-closed reconciliation (any failure raises :class:`EquityEvidenceError`)
----------------------------------------------------------------------------
* the persisted period returns are the very series the ledger was reconciled against
  (``period_returns_hash``) and the ledger's bar count matches;
* the recomputed equity curve equals the engine's persisted curve and the drawdown equals
  the engine's persisted ``max_drawdown`` within ``periods x 1e-26`` (28-digit arithmetic;
  in practice the difference is ``0`` because the operations are the engine's own);
* the exposure placement taken from the ledger reproduces every trade's net return from
  the period returns; and
* at every bar where a trade's last cost has been realised, the realised balance equals
  the strategy equity within the same bound -- the closed-trade view and the
  period view are two proofs of one path.
Non-positive equity, a missing field or an unadmitted tier is refused, never repaired.

Tier ceilings are inherited from the ledger (``T0_SYNTHETIC`` engineering evidence,
``T1_RETROSPECTIVE`` retrospective research evidence). Neither is a performance claim, a
live-trading claim or execution authority.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5

from .backtest_trade_ledger_v1 import (
    CONTEXT_V1,
    ExitCostAttributionV1,
    TradeLedgerError,
    TradeLedgerV1,
    TradeStatusV1,
    canonical_decimal_text,
)
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "backtest-equity-drawdown-v1"
CALCULATION_VERSION_V1: Final = "backtest-equity-drawdown-calculation-v1"
VALUATION_FREQUENCY_V1: Final = "BAR_CLOSE"
EQUITY_UNIT_V1: Final = "MULTIPLE_OF_INITIAL_EQUITY"
STRATEGY_EQUITY_BASIS_V1: Final = "SIMULATED_STRATEGY_EQUITY_MARKED_AT_BAR_CLOSE_INCLUDING_OPEN_EXPOSURE"
REALIZED_BALANCE_BASIS_V1: Final = "CLOSED_TRADES_ONLY_NOT_MARK_TO_MARKET"
DRAWDOWN_BASIS_V1: Final = "STRATEGY_EQUITY_OVER_RUNNING_PEAK_AT_BAR_CLOSE_FREQUENCY"
INTRAPERIOD_RISK_V1: Final = {
    "state": "UNAVAILABLE",
    "reason": "CLOSE_TO_CLOSE_BARS_ONLY_NO_INTRABAR_PRICES_FILLS_OR_ADVERSE_EXCURSION_ARE_RECORDED",
}
BAR_TIMESTAMPS_V1: Final = {
    "state": "UNAVAILABLE",
    "reason": "PERSISTED_EVIDENCE_HAS_BAR_INDEX_AND_FIRST_AND_LAST_BAR_TIME_ONLY",
}
LIMITATIONS_V1: Final = (
    "The series is marked at bar closes only; drawdown inside a bar is not observable.",
    "Exposure is a signed fraction of equity; there is no account currency, position size, margin or fill.",
    "Realised balance excludes open exposure and is not mark-to-market.",
    "Research evidence at the stated tier; not a performance guarantee and never execution authority.",
)
MAX_BARS_V1: Final = 100_000
_ONE: Final = Decimal(1)
_ZERO: Final = Decimal(0)
_STEP_BOUND: Final = Decimal("1E-26")
_NAMESPACE: Final = uuid5(NAMESPACE_URL, "trade_platform.backtest_equity_drawdown_v1")


class EquityEvidenceError(ValueError):
    """Equity/drawdown evidence cannot be produced, or does not reconcile; never partially returned."""


@dataclass(frozen=True, slots=True)
class PersistedVectorResultV1:
    """The engine's persisted ``vector_result``; every field is required."""

    period_returns: tuple[Decimal, ...]
    equity_curve: tuple[Decimal, ...]
    max_drawdown: Decimal

    @classmethod
    def from_wire(cls, wire: object) -> PersistedVectorResultV1:
        if not isinstance(wire, Mapping):
            raise EquityEvidenceError("vector_result_missing")
        try:
            returns = tuple(Decimal(str(item)) for item in wire["period_returns"])
            curve = tuple(Decimal(str(item)) for item in wire["equity_curve"])
            drawdown = Decimal(str(wire["max_drawdown"]))
        except (KeyError, TypeError, ArithmeticError) as error:
            raise EquityEvidenceError("vector_result_incomplete") from error
        if not all(item.is_finite() for item in (*returns, *curve, drawdown)):
            raise EquityEvidenceError("vector_result_not_finite")
        return cls(returns, curve, drawdown)


@dataclass(frozen=True, slots=True)
class EquityPointV1:
    bar_index: int
    exposure: Decimal
    strategy_equity: Decimal
    drawdown: Decimal
    realized_balance: Decimal

    def payload(self) -> dict[str, Any]:
        return {
            "bar_index": self.bar_index, "exposure": canonical_decimal_text(self.exposure),
            "strategy_equity": canonical_decimal_text(self.strategy_equity),
            "drawdown": canonical_decimal_text(self.drawdown),
            "realized_balance": canonical_decimal_text(self.realized_balance),
        }


@dataclass(frozen=True, slots=True)
class DrawdownSummaryV1:
    max_drawdown: Decimal
    peak_bar_index: int
    trough_bar_index: int
    recovered_at_bar_index: int | None
    final_drawdown: Decimal
    final_strategy_equity: Decimal
    final_realized_balance: Decimal
    open_exposure_at_end: bool

    def payload(self) -> dict[str, Any]:
        return {
            "max_drawdown": canonical_decimal_text(self.max_drawdown), "peak_bar_index": self.peak_bar_index,
            "trough_bar_index": self.trough_bar_index, "recovered_at_bar_index": self.recovered_at_bar_index,
            "final_drawdown": canonical_decimal_text(self.final_drawdown),
            "final_strategy_equity": canonical_decimal_text(self.final_strategy_equity),
            "final_realized_balance": canonical_decimal_text(self.final_realized_balance),
            "open_exposure_at_end": self.open_exposure_at_end,
        }


@dataclass(frozen=True, slots=True)
class EquityReconciliationV1:
    period_count: int
    ledger_content_hash: str
    period_returns_hash: str
    max_equity_difference_to_engine: Decimal
    max_drawdown_difference_to_engine: Decimal
    max_trade_return_difference: Decimal
    max_realized_vs_equity_difference: Decimal
    realization_checkpoints: int
    bound: Decimal

    def payload(self) -> dict[str, Any]:
        return {
            "period_count": self.period_count, "ledger_content_hash": self.ledger_content_hash,
            "period_returns_hash": self.period_returns_hash,
            "max_equity_difference_to_engine": canonical_decimal_text(self.max_equity_difference_to_engine),
            "max_drawdown_difference_to_engine": canonical_decimal_text(self.max_drawdown_difference_to_engine),
            "max_trade_return_difference": canonical_decimal_text(self.max_trade_return_difference),
            "max_realized_vs_equity_difference": canonical_decimal_text(self.max_realized_vs_equity_difference),
            "realization_checkpoints": self.realization_checkpoints,
            "bound": canonical_decimal_text(self.bound), "reconciled": True,
        }


@dataclass(frozen=True, slots=True)
class EquityDrawdownEvidenceV1:
    ledger_id: UUID
    experiment_id: UUID
    dataset_version_id: UUID
    dataset_version: str
    strategy_version_id: UUID
    strategy_version: str
    instrument_id: str
    cost_model_version: str
    evidence_tier: str
    claim_ceiling: str
    first_bar_at: str
    last_bar_at: str
    bar_count: int
    series: tuple[EquityPointV1, ...]
    summary: DrawdownSummaryV1
    reconciliation: EquityReconciliationV1
    evidence_id: UUID = field(init=False)
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        digest = identity_hash_v1(self.identity())
        object.__setattr__(self, "content_hash", digest)
        object.__setattr__(self, "evidence_id", uuid5(_NAMESPACE, digest))

    def identity(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION_V1, "calculation_version": CALCULATION_VERSION_V1,
            "valuation_frequency": VALUATION_FREQUENCY_V1, "equity_unit": EQUITY_UNIT_V1,
            "strategy_equity_basis": STRATEGY_EQUITY_BASIS_V1, "realized_balance_basis": REALIZED_BALANCE_BASIS_V1,
            "drawdown_basis": DRAWDOWN_BASIS_V1, "intraperiod_risk": dict(INTRAPERIOD_RISK_V1),
            "bar_timestamps": dict(BAR_TIMESTAMPS_V1), "limitations": list(LIMITATIONS_V1),
            "ledger_id": str(self.ledger_id), "experiment_id": str(self.experiment_id),
            "dataset_version_id": str(self.dataset_version_id), "dataset_version": self.dataset_version,
            "strategy_version_id": str(self.strategy_version_id), "strategy_version": self.strategy_version,
            "instrument_id": self.instrument_id, "cost_model_version": self.cost_model_version,
            "evidence_tier": self.evidence_tier, "claim_ceiling": self.claim_ceiling,
            "first_bar_at": self.first_bar_at, "last_bar_at": self.last_bar_at, "bar_count": self.bar_count,
            "summary": self.summary.payload(), "reconciliation": self.reconciliation.payload(),
            "series": [point.payload() for point in self.series],
        }


def _compound(factors: Sequence[Decimal]) -> Decimal:
    result = _ONE
    for factor in factors:
        result = CONTEXT_V1.multiply(result, factor)
    return result


def _growth(returns: Sequence[Decimal]) -> Decimal:
    return _compound([CONTEXT_V1.add(_ONE, item) for item in returns])


def _periods_of(trade: Any) -> range:
    """Periods (1-based, == bar index) in which the trade's cost and return accrue."""
    last = trade.last_held_bar_index
    if trade.exit_cost_attribution is ExitCostAttributionV1.SEPARATE_PERIOD:
        last += 1
    return range(trade.entry_bar_index + 1, last + 1)


def build_equity_drawdown_v1(ledger: TradeLedgerV1, vector: PersistedVectorResultV1) -> EquityDrawdownEvidenceV1:
    """Prove the ledger and the engine's persisted series are one path, then expose it."""
    if not isinstance(ledger, TradeLedgerV1) or not isinstance(vector, PersistedVectorResultV1):
        raise EquityEvidenceError("ledger_and_vector_result_required")
    header = ledger.header_identity()
    count = ledger.bar_count
    if count < 2 or count > MAX_BARS_V1:
        raise EquityEvidenceError("bar_count_outside_supported_range")
    returns = vector.period_returns
    if len(returns) != count - 1 or len(vector.equity_curve) != count:
        raise EquityEvidenceError("series_length_differs_from_ledger_bar_count")
    try:
        returns_hash = identity_hash_v1({"period_returns": [canonical_decimal_text(item) for item in returns]})
    except TradeLedgerError as error:
        raise EquityEvidenceError("period_returns_precision_unsupported") from error
    if returns_hash != ledger.reconciliation.period_returns_hash:
        raise EquityEvidenceError("period_returns_are_not_the_series_the_ledger_reconciled")
    if vector.equity_curve[0] != _ONE:
        raise EquityEvidenceError("equity_curve_must_start_at_one")

    with localcontext(CONTEXT_V1):
        equity = [_ONE]
        for item in returns:
            equity.append(CONTEXT_V1.multiply(equity[-1], CONTEXT_V1.add(_ONE, item)))
        if any(value <= 0 for value in equity):
            raise EquityEvidenceError("strategy_equity_not_positive")
        # Absolute rounding bound: one 28-digit rounding per step, scaled to the largest equity reached.
        scale = max(_ONE, max(equity))
        bound = Decimal(count + len(ledger.trades)) * _STEP_BOUND * scale
        equity_gap = max((abs(CONTEXT_V1.subtract(a, b)) for a, b in zip(equity, vector.equity_curve, strict=True)),
                         default=_ZERO)
        if equity_gap > bound:
            raise EquityEvidenceError("recomputed_equity_differs_from_engine_curve")

        peak = equity[0]
        peak_index = 0
        drawdowns: list[Decimal] = []
        peaks: list[int] = []
        for index, value in enumerate(equity):
            if value > peak:
                peak, peak_index = value, index
            drawdowns.append(CONTEXT_V1.subtract(CONTEXT_V1.divide(value, peak), _ONE))
            peaks.append(peak_index)
        trough = min(range(count), key=lambda position: (drawdowns[position], position))
        max_drawdown = drawdowns[trough]
        drawdown_gap = abs(CONTEXT_V1.subtract(max_drawdown, vector.max_drawdown))
        if drawdown_gap > bound:
            raise EquityEvidenceError("recomputed_drawdown_differs_from_engine_max_drawdown")
        recovered_at = None
        if max_drawdown < 0:
            target = equity[peaks[trough]]
            recovered_at = next((i for i in range(trough + 1, count) if equity[i] >= target), None)

        exposure = [_ZERO] * count
        occupied = [False] * count
        trade_gap = _ZERO
        for trade in ledger.trades:
            for period in range(trade.entry_bar_index + 1, trade.last_held_bar_index + 1):
                if occupied[period]:
                    raise EquityEvidenceError("trades_overlap_in_a_period")
                occupied[period] = True
                exposure[period] = trade.exposure
            periods = _periods_of(trade)
            if periods.stop > count or periods.start < 1:
                raise EquityEvidenceError("trade_periods_outside_the_series")
            from_periods = CONTEXT_V1.subtract(_growth([returns[p - 1] for p in periods]), _ONE)
            difference = abs(CONTEXT_V1.subtract(from_periods, trade.net_return))
            trade_gap = max(trade_gap, difference)
            if difference > Decimal(len(periods) + 1) * _STEP_BOUND * scale:
                raise EquityEvidenceError("trade_net_return_differs_from_the_period_returns")

        # Realised balance: steps only when a closed trade's last cost is realised.
        realized = [_ONE] * count
        balance = _ONE
        realised_gap = _ZERO
        checkpoints = 0
        cursor = 1
        for trade in ledger.trades:
            if trade.status is not TradeStatusV1.CLOSED:
                continue
            at = trade.last_held_bar_index + (
                1 if trade.exit_cost_attribution is ExitCostAttributionV1.SEPARATE_PERIOD else 0)
            for index in range(cursor, at):
                realized[index] = balance
            balance = CONTEXT_V1.multiply(balance, CONTEXT_V1.add(_ONE, trade.net_return))
            realized[at] = balance
            cursor = at + 1
            realised_gap = max(realised_gap, abs(CONTEXT_V1.subtract(balance, equity[at])))
            checkpoints += 1
            if abs(CONTEXT_V1.subtract(balance, equity[at])) > bound:
                raise EquityEvidenceError("realized_balance_differs_from_strategy_equity_at_realization")
        for index in range(cursor, count):
            realized[index] = balance

    open_at_end = any(trade.status is TradeStatusV1.OPEN_AT_END_OF_DATA for trade in ledger.trades)
    series = tuple(EquityPointV1(i, exposure[i], equity[i], drawdowns[i], realized[i]) for i in range(count))
    summary = DrawdownSummaryV1(
        max_drawdown=max_drawdown, peak_bar_index=peaks[trough], trough_bar_index=trough,
        recovered_at_bar_index=recovered_at, final_drawdown=drawdowns[-1], final_strategy_equity=equity[-1],
        final_realized_balance=realized[-1], open_exposure_at_end=open_at_end,
    )
    reconciliation = EquityReconciliationV1(
        period_count=count - 1, ledger_content_hash=ledger.content_hash, period_returns_hash=returns_hash,
        max_equity_difference_to_engine=equity_gap, max_drawdown_difference_to_engine=drawdown_gap,
        max_trade_return_difference=trade_gap, max_realized_vs_equity_difference=realised_gap,
        realization_checkpoints=checkpoints, bound=bound,
    )
    try:
        return EquityDrawdownEvidenceV1(
            ledger_id=ledger.ledger_id, experiment_id=ledger.experiment_id, dataset_version_id=ledger.dataset_version_id,
            dataset_version=ledger.dataset_version, strategy_version_id=ledger.strategy_version_id,
            strategy_version=ledger.strategy_version, instrument_id=ledger.instrument_id,
            cost_model_version=ledger.cost_model_version, evidence_tier=ledger.evidence_tier.value,
            claim_ceiling=ledger.claim_ceiling, first_bar_at=header["first_bar_at"],
            last_bar_at=header["last_bar_at"], bar_count=count, series=series, summary=summary,
            reconciliation=reconciliation,
        )
    except TradeLedgerError as error:
        raise EquityEvidenceError("series_precision_unsupported") from error


def equity_drawdown_view_v1(evidence: EquityDrawdownEvidenceV1 | None, *, reason: str | None = None) -> dict[str, Any]:
    """Read projection: the evidence, or an explicit UNAVAILABLE with a reason -- never a guess."""
    if evidence is None:
        return {"state": "UNAVAILABLE", "reason": reason or "EQUITY_EVIDENCE_NOT_PRODUCIBLE", "series": []}
    identity = evidence.identity()
    return {
        "state": "AVAILABLE", "evidence_id": str(evidence.evidence_id), "content_hash": evidence.content_hash,
        **{key: identity[key] for key in (
            "schema_version", "calculation_version", "valuation_frequency", "equity_unit", "strategy_equity_basis",
            "realized_balance_basis", "drawdown_basis", "intraperiod_risk", "bar_timestamps", "limitations",
            "ledger_id", "experiment_id", "dataset_version_id", "dataset_version", "strategy_version_id",
            "strategy_version", "instrument_id", "cost_model_version", "evidence_tier", "claim_ceiling",
            "first_bar_at", "last_bar_at", "bar_count", "summary", "reconciliation")},
        "series": identity["series"],
    }
