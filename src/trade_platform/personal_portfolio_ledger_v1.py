"""Personal portfolio ledger engine (research tracking only; pure, deterministic, ``Decimal``).

A personal portfolio is a *record of completed activity the user reports*, not an order path: nothing here routes,
sizes or authorises an order, and no broker or live-trading concept exists in this module.

Conventions (all explicit, none configurable):

* **Cost basis: weighted-average cost.** A buy adds ``quantity * price + fee`` (fees are capitalised) to the position
  cost. A sell removes ``average_cost * quantity`` from the cost (the *whole* remaining cost when the position is
  closed, so no rounding residue is ever left behind) and realises
  ``net_proceeds - cost_removed`` where ``net_proceeds = quantity * price - fee``.
* **Quantisation:** quantity, price, fee, amount and every derived money value are quantised to 8 decimal places
  (``ROUND_HALF_EVEN``) *before* they are used, compared or hashed, matching the ``NUMERIC(24,8)`` columns.
* **Long-only, cash-funded:** a sell may not exceed the held quantity, a withdrawal or buy may not exceed cash, and
  a sell whose fee exceeds its gross proceeds is refused. Unsupported states fail closed; they are never clamped.
* **Single currency:** every cash flow and price is in the portfolio base currency. Nothing is converted and no FX
  rate is ever assumed; a transaction or valuation in another currency is rejected.
* **Income and account fees:** a dividend (of an instrument the ledger has held), interest and an account fee are cash
  amounts as they were booked; tax withheld before the payment is not modelled. They never touch the cost basis or the
  realised P/L. ``total_pnl = realised + unrealised + dividends + interest - account_fees``, so that, exactly,
  ``total_value = net_contributions + total_pnl``.
* **Split:** ``new`` shares replace ``old`` shares. The quantity is scaled, the cost basis stays. A split takes effect
  before every other entry of its date. A fraction the broker paid out in cash is recorded as a sell of that fraction.
  A price dated before the latest split of an instrument is in old shares and is therefore not used.
* **Order of replay:** ``(trade_date, splits first, sequence)``. A correction voids a transaction and may add a replacement; the
  whole resulting active set is replayed, so a correction that would make any later row invalid is refused.
* **Valuation honesty:** a price the user typed is ``USER_PROVIDED_UNVERIFIED`` and is carried through every derived
  figure as such. Totals that need a price that does not exist are ``None`` with a reason, never zero or an estimate.
  Metrics that need dated historical evidence (time-weighted return, drawdown, volatility) are always unavailable
  here because no verified valuation history exists for a manually valued ledger.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, InvalidOperation, localcontext
from enum import StrEnum

from .portfolio_concentration_v1 import (
    ConcentrationError,
    HoldingWeightV1,
    compute_concentration_v1,
)

CALCULATION_VERSION = "personal-portfolio-ledger-v2"
COST_BASIS_CONVENTION = "WEIGHTED_AVERAGE_COST_FEES_CAPITALISED"
USER_PROVIDED_UNVERIFIED = "USER_PROVIDED_UNVERIFIED"
#: A close from the recorded share prices, joined when the portfolio is read. It is never stored with the portfolio.
RECORDED_CLOSE = "RECORDED_CLOSE"
CASH_ASSET_ID = "cash"
MAX_TRANSACTIONS = 20_000
MAX_SPLIT_TERM = 100_000

_QUANTUM = Decimal("1E-8")
_ZERO = Decimal(0)
_MAX_ABS = Decimal("1E15")
_ARITH = Context(prec=60, rounding=ROUND_HALF_EVEN)
_CURRENCY = re.compile(r"^[A-Z]{3}$")

UNAVAILABLE_METRICS: tuple[tuple[str, str], ...] = (
    ("time_weighted_return", "NO_VERIFIED_VALUATION_HISTORY"),
    ("max_drawdown", "NO_VERIFIED_VALUATION_HISTORY"),
    ("volatility", "NO_VERIFIED_VALUATION_HISTORY"),
    ("benchmark_relative_return", "NO_BENCHMARK_AND_NO_VERIFIED_VALUATION_HISTORY"),
)


class LedgerError(ValueError):
    """Fail-closed ledger rejection; the message is a stable machine-readable reason."""


class TransactionType(StrEnum):
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    BUY = "BUY"
    SELL = "SELL"
    DIVIDEND = "DIVIDEND"
    INTEREST = "INTEREST"
    FEE = "FEE"
    SPLIT = "SPLIT"


_CASH_TYPES = frozenset({TransactionType.DEPOSIT, TransactionType.WITHDRAWAL, TransactionType.INTEREST, TransactionType.FEE})


def quantize(value: Decimal) -> Decimal:
    """Quantise to the 8-dp ledger scale, rejecting non-finite or absurd values; ``-0`` becomes ``0``."""
    if not isinstance(value, Decimal) or isinstance(value, bool) or not value.is_finite():
        raise LedgerError("decimal_required")
    try:
        with localcontext(_ARITH):
            q = value.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    except InvalidOperation:
        raise LedgerError("decimal_out_of_range") from None
    if abs(q) > _MAX_ABS:
        raise LedgerError("decimal_out_of_range")
    return abs(q) if q.is_zero() else q


def canonical(value: Decimal | None) -> str | None:
    """Stable text form used for hashing and for the API (fixed 8 dp, no exponent)."""
    return None if value is None else format(quantize(value), "f")


def validate_currency(code: str) -> str:
    if not isinstance(code, str) or not _CURRENCY.match(code):
        raise LedgerError("currency_must_be_iso_4217_alpha3_uppercase")
    return code


@dataclass(frozen=True, slots=True)
class LedgerTransactionV1:
    """One *active* transaction as replayed. ``sequence`` is the store's insertion order (tie-break within a date)."""

    transaction_id: str
    sequence: int
    transaction_type: TransactionType
    trade_date: date
    currency: str
    instrument_id: str | None = None
    quantity: Decimal | None = None
    price: Decimal | None = None
    fee: Decimal = _ZERO
    amount: Decimal | None = None
    split_new: int | None = None
    split_old: int | None = None


@dataclass(frozen=True, slots=True)
class ManualValuationV1:
    instrument_id: str
    price: Decimal
    currency: str
    as_of: date
    source: str = USER_PROVIDED_UNVERIFIED


@dataclass(frozen=True, slots=True)
class PositionV1:
    instrument_id: str
    quantity: Decimal
    cost_basis: Decimal
    average_cost: Decimal
    realized_pnl: Decimal


@dataclass(frozen=True, slots=True)
class RealizedLotV1:
    transaction_id: str
    instrument_id: str
    trade_date: date
    quantity: Decimal
    net_proceeds: Decimal
    cost_removed: Decimal
    realized_pnl: Decimal


@dataclass(frozen=True, slots=True)
class LedgerStateV1:
    base_currency: str
    cash: Decimal
    net_contributions: Decimal
    total_fees: Decimal
    positions: tuple[PositionV1, ...]
    realized_pnl: Decimal
    realized_lots: tuple[RealizedLotV1, ...]
    # Cash after each replayed transaction, keyed by transaction_id (running balance for the history view).
    cash_after: tuple[tuple[str, Decimal], ...]
    dividends_received: Decimal = _ZERO
    interest_received: Decimal = _ZERO
    account_fees: Decimal = _ZERO  # also part of total_fees
    last_split: tuple[tuple[str, date], ...] = ()


def _require_decimal(value: object, reason: str, *, positive: bool) -> Decimal:
    if value is None:
        raise LedgerError(reason)
    q = quantize(value)  # type: ignore[arg-type]
    if positive and q <= _ZERO:
        raise LedgerError(reason)
    return q


def _require_instrument(tx: LedgerTransactionV1) -> str:
    if not tx.instrument_id or not tx.instrument_id.strip():
        raise LedgerError("instrument_required")
    return tx.instrument_id


def _validate_split(tx: LedgerTransactionV1, fee: Decimal) -> LedgerTransactionV1:
    if tx.quantity is not None or tx.price is not None or tx.amount is not None or fee != _ZERO:
        raise LedgerError("split_takes_only_an_instrument_and_a_ratio")
    for term in (tx.split_new, tx.split_old):
        if type(term) is not int or not 1 <= term <= MAX_SPLIT_TERM:
            raise LedgerError("split_ratio_must_be_two_positive_whole_numbers")
    if tx.split_new == tx.split_old:
        raise LedgerError("split_ratio_changes_nothing")
    return replace(tx, instrument_id=_require_instrument(tx), fee=_ZERO)


def validate_transaction(tx: LedgerTransactionV1, base_currency: str) -> LedgerTransactionV1:
    """Normalise (quantise) and validate one transaction in isolation; returns the normalised copy."""
    if tx.currency != base_currency:
        raise LedgerError("currency_must_equal_portfolio_base_currency_no_fx")
    fee = quantize(tx.fee)
    if fee < _ZERO:
        raise LedgerError("fee_must_not_be_negative")
    if tx.transaction_type is TransactionType.SPLIT:
        return _validate_split(tx, fee)
    if tx.split_new is not None or tx.split_old is not None:
        raise LedgerError("split_ratio_only_on_a_split")
    if tx.transaction_type is TransactionType.DIVIDEND:
        if tx.quantity is not None or tx.price is not None or fee != _ZERO:
            raise LedgerError("dividend_takes_only_an_instrument_and_an_amount")
        return replace(tx, instrument_id=_require_instrument(tx), fee=_ZERO,
                       amount=_require_decimal(tx.amount, "amount_must_be_positive", positive=True))
    if tx.transaction_type in _CASH_TYPES:
        if tx.instrument_id is not None or tx.quantity is not None or tx.price is not None:
            raise LedgerError("cash_transaction_must_not_carry_instrument_quantity_or_price")
        if fee != _ZERO:
            raise LedgerError("cash_transaction_fee_not_supported")
        amount = _require_decimal(tx.amount, "amount_must_be_positive", positive=True)
        return LedgerTransactionV1(tx.transaction_id, tx.sequence, tx.transaction_type, tx.trade_date,
                                   tx.currency, None, None, None, _ZERO, amount)
    if tx.amount is not None:
        raise LedgerError("trade_amount_is_derived_not_accepted")
    instrument_id = _require_instrument(tx)
    qty = _require_decimal(tx.quantity, "quantity_must_be_positive", positive=True)
    price = _require_decimal(tx.price, "price_must_be_positive", positive=True)
    return LedgerTransactionV1(tx.transaction_id, tx.sequence, tx.transaction_type, tx.trade_date,
                               tx.currency, instrument_id, qty, price, fee, None)


def replay_ledger_v1(base_currency: str, transactions: Iterable[LedgerTransactionV1]) -> LedgerStateV1:
    """Replay active transactions by date, splits first, then sequence; raises ``LedgerError`` on any invalid state."""
    validate_currency(base_currency)
    ordered = sorted(transactions, key=lambda t: (t.trade_date, t.transaction_type is not TransactionType.SPLIT, t.sequence))
    if len(ordered) > MAX_TRANSACTIONS:
        raise LedgerError("transaction_volume_exceeds_bound")
    if len({t.transaction_id for t in ordered}) != len(ordered):
        raise LedgerError("transaction_id_duplicate")
    cash = net_contrib = fees = realized = dividends = interest = account_fees = _ZERO
    last_split: dict[str, date] = {}
    qty_by: dict[str, Decimal] = {}
    cost_by: dict[str, Decimal] = {}
    realized_by: dict[str, Decimal] = {}
    lots: list[RealizedLotV1] = []
    running: list[tuple[str, Decimal]] = []
    with localcontext(_ARITH):
        for raw in ordered:
            tx = validate_transaction(raw, base_currency)
            if tx.transaction_type is TransactionType.DEPOSIT:
                if tx.amount is None:
                    raise LedgerError("amount_must_be_positive")
                cash = quantize(cash + tx.amount)
                net_contrib = quantize(net_contrib + tx.amount)
            elif tx.transaction_type is TransactionType.WITHDRAWAL:
                if tx.amount is None:
                    raise LedgerError("amount_must_be_positive")
                if tx.amount > cash:
                    raise LedgerError(f"insufficient_cash_for_withdrawal:{tx.transaction_id}")
                cash = quantize(cash - tx.amount)
                net_contrib = quantize(net_contrib - tx.amount)
            elif tx.transaction_type is TransactionType.INTEREST:
                if tx.amount is None:
                    raise LedgerError("amount_must_be_positive")
                cash = quantize(cash + tx.amount)
                interest = quantize(interest + tx.amount)
            elif tx.transaction_type is TransactionType.FEE:
                if tx.amount is None:
                    raise LedgerError("amount_must_be_positive")
                if tx.amount > cash:
                    raise LedgerError(f"insufficient_cash_for_fee:{tx.transaction_id}")
                cash = quantize(cash - tx.amount)
                account_fees = quantize(account_fees + tx.amount)
                fees = quantize(fees + tx.amount)
            elif tx.transaction_type is TransactionType.DIVIDEND:
                if tx.amount is None:
                    raise LedgerError("amount_must_be_positive")
                if tx.instrument_id not in qty_by:  # it may be sold already: payment follows the ex-date
                    raise LedgerError(f"dividend_of_an_instrument_never_held:{tx.transaction_id}")
                cash = quantize(cash + tx.amount)
                dividends = quantize(dividends + tx.amount)
            elif tx.transaction_type is TransactionType.SPLIT:
                if not tx.instrument_id or tx.split_new is None or tx.split_old is None:
                    raise LedgerError("split_ratio_must_be_two_positive_whole_numbers")
                before_split = qty_by.get(tx.instrument_id, _ZERO)
                if before_split <= _ZERO:
                    raise LedgerError(f"split_without_a_holding:{tx.transaction_id}")
                after_split = quantize(before_split * tx.split_new / tx.split_old)
                if after_split <= _ZERO:
                    raise LedgerError(f"split_leaves_no_quantity:{tx.transaction_id}")
                qty_by[tx.instrument_id] = after_split
                last_split[tx.instrument_id] = tx.trade_date
            else:
                if not tx.instrument_id or tx.quantity is None or tx.price is None:
                    raise LedgerError("trade_fields_required")
                inst = tx.instrument_id
                gross = quantize(tx.quantity * tx.price)
                held = qty_by.get(inst, _ZERO)
                if tx.transaction_type is TransactionType.BUY:
                    total = quantize(gross + tx.fee)
                    if total > cash:
                        raise LedgerError(f"insufficient_cash_for_buy:{tx.transaction_id}")
                    cash = quantize(cash - total)
                    qty_by[inst] = quantize(held + tx.quantity)
                    cost_by[inst] = quantize(cost_by.get(inst, _ZERO) + total)
                else:
                    if tx.quantity > held:
                        raise LedgerError(f"sell_exceeds_held_quantity:{tx.transaction_id}")
                    if tx.fee > gross:
                        raise LedgerError(f"sell_fee_exceeds_gross_proceeds:{tx.transaction_id}")
                    net = quantize(gross - tx.fee)
                    cost_total = cost_by[inst]
                    removed = cost_total if tx.quantity == held else quantize(cost_total / held * tx.quantity)
                    pnl = quantize(net - removed)
                    cash = quantize(cash + net)
                    qty_by[inst] = quantize(held - tx.quantity)
                    cost_by[inst] = quantize(cost_total - removed)
                    realized = quantize(realized + pnl)
                    realized_by[inst] = quantize(realized_by.get(inst, _ZERO) + pnl)
                    lots.append(RealizedLotV1(tx.transaction_id, inst, tx.trade_date, tx.quantity, net, removed, pnl))
                fees = quantize(fees + tx.fee)
            running.append((tx.transaction_id, cash))
        positions = []
        for inst in sorted(set(qty_by) | set(realized_by)):
            q = qty_by.get(inst, _ZERO)
            c = cost_by.get(inst, _ZERO)
            avg = quantize(c / q) if q > _ZERO else _ZERO
            positions.append(PositionV1(inst, q, c, avg, realized_by.get(inst, _ZERO)))
    return LedgerStateV1(base_currency, cash, net_contrib, fees, tuple(positions), realized, tuple(lots), tuple(running),
                         dividends, interest, account_fees, tuple(sorted(last_split.items())))


@dataclass(frozen=True, slots=True)
class HoldingViewV1:
    instrument_id: str
    quantity: Decimal
    average_cost: Decimal
    cost_basis: Decimal
    realized_pnl: Decimal
    price: Decimal | None
    price_as_of: date | None
    price_source: str | None
    market_value: Decimal | None
    unrealized_pnl: Decimal | None
    unrealized_pnl_pct: Decimal | None
    weight: Decimal | None


@dataclass(frozen=True, slots=True)
class AllocationRowV1:
    asset_id: str
    label: str
    weight: Decimal
    value: Decimal


@dataclass(frozen=True, slots=True)
class ConcentrationSummaryV1:
    herfindahl: Decimal
    effective_holdings: Decimal
    top1_weight: Decimal
    top1_asset: str
    top3_weight: Decimal
    top5_weight: Decimal
    calculation_version: str
    input_hash: str
    result_hash: str


@dataclass(frozen=True, slots=True)
class PortfolioSnapshotV1:
    base_currency: str
    cost_basis_convention: str
    cash: Decimal
    net_contributions: Decimal
    total_fees: Decimal
    holdings: tuple[HoldingViewV1, ...]
    holdings_cost_basis: Decimal
    realized_pnl: Decimal
    # ``None`` + reason when any open position lacks a price; the valued subtotal is still reported.
    valuation_status: str  # COMPLETE_USER_PROVIDED_UNVERIFIED | COMPLETE_WITH_RECORDED_CLOSES | PARTIAL | NO_OPEN_POSITIONS
    unvalued_instruments: tuple[str, ...]
    valued_market_value: Decimal
    holdings_market_value: Decimal | None
    total_value: Decimal | None
    unrealized_pnl: Decimal | None
    total_pnl: Decimal | None
    allocation: tuple[AllocationRowV1, ...] | None
    allocation_unavailable_reason: str | None
    concentration: ConcentrationSummaryV1 | None
    concentration_unavailable_reason: str | None
    unavailable_metrics: tuple[tuple[str, str], ...]
    verified_market_evidence: str
    calculation_version: str
    dividends_received: Decimal
    interest_received: Decimal
    account_fees: Decimal
    # Open positions whose latest price is dated before their latest split; they count as unvalued.
    prices_before_split: tuple[str, ...]


def _asset_id(instrument_id: str) -> str:
    """Map an instrument id onto the concentration engine's slug alphabet (injective enough per portfolio)."""
    slug = re.sub(r"[^a-z0-9_.-]", "_", instrument_id.lower())
    return slug if re.match(r"^[a-z]", slug) else f"i_{slug}"


def build_snapshot_v1(
    state: LedgerStateV1, valuations: Sequence[ManualValuationV1], *, labels: dict[str, str] | None = None,
) -> PortfolioSnapshotV1:
    """Derive the portfolio view from a replayed state and the *latest* valuation per instrument, typed or a recorded close."""
    labels = labels or {}
    latest: dict[str, ManualValuationV1] = {}
    for v in sorted(valuations, key=lambda v: v.as_of):
        if v.currency != state.base_currency:
            raise LedgerError("valuation_currency_must_equal_portfolio_base_currency_no_fx")
        if v.source not in (USER_PROVIDED_UNVERIFIED, RECORDED_CLOSE):
            raise LedgerError("valuation_source_not_supported")
        latest[v.instrument_id] = v
    split_on = dict(state.last_split)
    outdated = {i for i, v in latest.items() if i in split_on and v.as_of < split_on[i]}
    latest = {i: v for i, v in latest.items() if i not in outdated}
    open_positions = [p for p in state.positions if p.quantity > _ZERO]
    unvalued = tuple(p.instrument_id for p in open_positions if p.instrument_id not in latest)
    with localcontext(_ARITH):
        mv: dict[str, Decimal] = {
            p.instrument_id: quantize(p.quantity * latest[p.instrument_id].price)
            for p in open_positions if p.instrument_id in latest
        }
        valued_total = quantize(sum(mv.values(), _ZERO))
        complete = not unvalued
        holdings_mv = valued_total if complete else None
        total = quantize(state.cash + valued_total) if complete else None
        holdings_cost = quantize(sum((p.cost_basis for p in open_positions), _ZERO))
        unrealized = quantize(valued_total - holdings_cost) if complete else None
        total_pnl = (quantize(state.realized_pnl + unrealized + state.dividends_received + state.interest_received
                              - state.account_fees) if unrealized is not None else None)
        views = []
        for p in open_positions:
            val = latest.get(p.instrument_id)
            value = mv.get(p.instrument_id)
            unreal = quantize(value - p.cost_basis) if value is not None else None
            pct = quantize(unreal / p.cost_basis) if unreal is not None and p.cost_basis > _ZERO else None
            weight = quantize(value / total) if value is not None and total is not None and total > _ZERO else None
            views.append(HoldingViewV1(
                p.instrument_id, p.quantity, p.average_cost, p.cost_basis, p.realized_pnl,
                val.price if val else None, val.as_of if val else None, val.source if val else None,
                value, unreal, pct, weight))
    allocation: tuple[AllocationRowV1, ...] | None = None
    alloc_reason: str | None = None
    concentration: ConcentrationSummaryV1 | None = None
    conc_reason: str | None = None
    if not open_positions and state.cash <= _ZERO:
        alloc_reason = conc_reason = "NO_VALUE_TO_ALLOCATE"
    elif not complete:
        alloc_reason = conc_reason = "MISSING_USER_VALUATION:" + ",".join(unvalued)
    elif total is None or total <= _ZERO:
        alloc_reason = conc_reason = "NON_POSITIVE_TOTAL_VALUE"
    else:
        rows = [(_asset_id(i), labels.get(i, i), v) for i, v in mv.items()]
        if state.cash > _ZERO:
            rows.append((CASH_ASSET_ID, "Cash", state.cash))
        if len({a for a, _, _ in rows}) != len(rows):
            alloc_reason = conc_reason = "ASSET_ID_COLLISION"
        else:
            weights = {a: quantize(v / total) for a, _, v in rows}
            residue = quantize(Decimal(1) - sum(weights.values(), _ZERO))
            biggest = max(weights, key=lambda a: (weights[a], a))
            weights[biggest] = quantize(weights[biggest] + residue)  # exact sum-to-one for the concentration engine
            allocation = tuple(AllocationRowV1(a, lab, weights[a], v)
                               for a, lab, v in sorted(rows, key=lambda r: (-weights[r[0]], r[0])))
            try:
                c = compute_concentration_v1([HoldingWeightV1(a, w) for a, w in weights.items()])
                concentration = ConcentrationSummaryV1(
                    c.hhi, c.effective_n, c.max_weight, c.max_weight_asset, c.top_3, c.top_5,
                    c.calculation_version, c.input_hash, c.result_hash)
            except ConcentrationError as error:
                conc_reason = f"CONCENTRATION_UNAVAILABLE:{error}"
    status = ("NO_OPEN_POSITIONS" if not open_positions
              else "PARTIAL" if not complete
              else "COMPLETE_USER_PROVIDED_UNVERIFIED" if all(latest[p.instrument_id].source == USER_PROVIDED_UNVERIFIED for p in open_positions)
              else "COMPLETE_WITH_RECORDED_CLOSES")
    return PortfolioSnapshotV1(
        state.base_currency, COST_BASIS_CONVENTION, state.cash, state.net_contributions, state.total_fees,
        tuple(views), holdings_cost, state.realized_pnl, status, unvalued, valued_total, holdings_mv, total,
        unrealized, total_pnl, allocation, alloc_reason, concentration, conc_reason, UNAVAILABLE_METRICS,
        "UNAVAILABLE_NO_VERIFIED_MARKET_DATA_SOURCE", CALCULATION_VERSION,
        state.dividends_received, state.interest_received, state.account_fees,
        tuple(p.instrument_id for p in open_positions if p.instrument_id in outdated))
