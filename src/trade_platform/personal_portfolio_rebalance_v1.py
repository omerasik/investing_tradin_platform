"""What to buy or sell so that a personal portfolio reaches the shares its owner typed (pure calculation).

The current values come from the owner's own ledger and typed prices. The target shares, the money to add and whether
selling is allowed come from the request. Nothing is stored, no order object is built and nothing here reaches a broker.
No target, tolerance or cost is suggested or assumed: a missing one is asked for by name.

Definitions (all money in the portfolio's currency)
    V_i     current value of holding i; C current cash; A money to add
    T       C + A + sum(V_i), the value to divide
    gap_i   T * target_i / 100 - V_i

* **Selling allowed.** Every holding moves by its gap.
* **Buying only.** The money to spend is ``C + A`` less the cash target. It is split over the holdings below their target
  in proportion to their gaps, so each closes the same part of its gap. Without a sale the targets are usually not
  reached; ``reaches_targets`` says so.
* **Rounding.** The arithmetic is exact. A purchase is rounded down and a sale up, on 1e-8 or on whole units, and a sale
  never exceeds the holding. So the plan never spends more than there is; what is left stays in cash.
* **Missing evidence blocks the plan.** One holding without a usable price makes ``T`` unknown and with it every amount.
  An instrument that is not held yet needs no price: it gets an amount but no quantity.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import ceil, floor
from typing import Final
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .persistence import PersistenceError
from .personal_portfolio_ledger_v1 import HoldingViewV1, LedgerError, PortfolioSnapshotV1, canonical
from .personal_portfolio_store_v1 import PortfolioNotFound, PostgresPersonalPortfolioStoreV1
from .security import data_steward_operator
from .trade_planner_v1 import PlanReason, read_number

REBALANCE_VERSION: Final = "personal-portfolio-rebalance-v1"
MAX_TARGETS: Final = 200
_SCALE: Final = 10**8

LIMITATIONS: Final = (
    "Fees, taxes and the difference between buying and selling prices are not included. Real amounts will differ.",
    "The amounts use the prices you entered. Enter new prices before you act on them.",
    "The targets are your own. This page does not say whether they suit you.",
)


class RebalanceRefused(ValueError):
    def __init__(self, reasons: list[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in reasons))


@dataclass(frozen=True, slots=True)
class RebalanceRowV1:
    instrument_id: str
    symbol: str
    current_value: Decimal
    current_percent: Decimal
    target_percent: Decimal
    #: Positive to buy, negative to sell.
    trade_amount: Decimal
    #: ``None`` when the instrument has no price because it is not held.
    trade_quantity: Decimal | None
    price: Decimal | None
    value_after: Decimal
    percent_after: Decimal


@dataclass(frozen=True, slots=True)
class RebalancePlanV1:
    currency: str
    contribution: Decimal
    total_after: Decimal
    rows: tuple[RebalanceRowV1, ...]
    cash_before: Decimal
    cash_after: Decimal
    cash_percent_before: Decimal
    cash_target_percent: Decimal
    cash_percent_after: Decimal
    total_bought: Decimal
    total_sold: Decimal
    #: False when buying only leaves a holding or the cash away from its target by more than rounding.
    reaches_targets: bool
    oldest_price_day: date | None
    newest_price_day: date | None


def _decimal(value: Fraction, *, up: bool = False) -> Decimal:
    """``value`` on 1e-8, towards minus infinity or, with ``up``, towards plus infinity."""
    units = ceil(value * _SCALE) if up else floor(value * _SCALE)
    return Decimal(units).scaleb(-8)


def _percent(value: Decimal, total: Fraction) -> Decimal:
    return Decimal(round(Fraction(value) / total * 100 * 10**4)).scaleb(-4)


def _trade(change: Fraction, held: HoldingViewV1 | None, *, whole_units: bool) -> tuple[Decimal, Decimal | None]:
    """The amount and quantity for one wanted change; see "Rounding" in the module docstring."""
    if held is None or not held.price or held.market_value is None:
        return _decimal(change), None
    price, step = Fraction(held.price), 1 if whole_units else _SCALE
    if change >= 0:
        units = Fraction(floor(change / price * step), step)
        return (_decimal(units * price) if whole_units else _decimal(change)), _decimal(units)
    units = Fraction(ceil(-change / price * step), step)
    if units >= Fraction(held.quantity) or -change >= Fraction(held.market_value):
        return -held.market_value, -held.quantity
    return (-_decimal(units * price) if whole_units else _decimal(change)), -_decimal(units)


def rebalance_plan_v1(
    snapshot: PortfolioSnapshotV1, symbols: Mapping[str, str], *, targets: Mapping[str, str | None], cash_percent: str | None,
    contribution: str | None, allow_selling: bool, whole_units: bool,
) -> RebalancePlanV1:
    """``contribution`` may be absent, which means no money is added. Every held instrument and cash need a target."""
    reasons: list[PlanReason] = []
    if snapshot.unvalued_instruments:
        names = ", ".join(symbols.get(i, i) for i in snapshot.unvalued_instruments)
        reasons.append(PlanReason("missing_price", None, f"Enter a current price for {names} first."))
    holdings = {h.instrument_id: h for h in snapshot.holdings}
    order = [*holdings, *(i for i in targets if i not in holdings)]
    shares = {i: read_number(targets.get(i), f"targets.{i}", f"The target for {symbols.get(i, i)}", "non_negative", reasons)
              for i in order}
    cash_share = read_number(cash_percent, "cash_percent", "The target for cash", "non_negative", reasons)
    added = Decimal(0)
    if contribution is not None and contribution.strip():
        added = read_number(contribution, "contribution", "The money to add", "non_negative", reasons) or Decimal(0)
    known = [share for share in (*shares.values(), cash_share) if share is not None]
    if len(known) == len(shares) + 1 and (total_share := sum(known, Decimal(0))) != 100:
        reasons.append(PlanReason("targets_not_100", "targets", f"The targets add up to {total_share.normalize():f}%, not 100%."))
    if reasons or cash_share is None:
        raise RebalanceRefused(reasons)
    wanted = {i: Fraction(share) / 100 for i, share in shares.items() if share is not None}
    values = {i: Fraction(h.market_value) for i, h in holdings.items() if h.market_value is not None}
    money = Fraction(snapshot.cash) + Fraction(added)
    total = money + sum(values.values(), Fraction(0))
    if total <= 0:
        raise RebalanceRefused([PlanReason("nothing_to_divide", None, "There is nothing to divide yet. Enter the money you want to add.")])
    changes = {i: total * wanted[i] - values.get(i, Fraction(0)) for i in order}
    reaches = True
    if not allow_selling:
        reaches = all(change >= 0 for change in changes.values()) and money >= total * Fraction(cash_share) / 100
        spend = max(Fraction(0), money - total * Fraction(cash_share) / 100)
        need = sum((change for change in changes.values() if change > 0), Fraction(0))
        part = spend / need if need else Fraction(0)
        changes = {i: max(Fraction(0), change) * part for i, change in changes.items()}
    rows = []
    for i in order:
        held = holdings.get(i)
        value = held.market_value if held is not None and held.market_value is not None else Decimal(0)
        amount, quantity = _trade(changes[i], held, whole_units=whole_units)
        rows.append(RebalanceRowV1(
            i, symbols.get(i, i), value, _percent(value, total - Fraction(added)) if total != added else Decimal(0),
            shares[i] or Decimal(0), amount, quantity, held.price if held else None, value + amount, _percent(value + amount, total)))
    bought = sum((r.trade_amount for r in rows if r.trade_amount > 0), Decimal(0))
    sold = -sum((r.trade_amount for r in rows if r.trade_amount < 0), Decimal(0))
    cash_after = snapshot.cash + added - bought + sold
    days = sorted(h.price_as_of for h in snapshot.holdings if h.price_as_of is not None)
    return RebalancePlanV1(
        snapshot.base_currency, added, _decimal(total), tuple(rows), snapshot.cash, cash_after,
        _percent(snapshot.cash, total - Fraction(added)) if total != added else Decimal(0), cash_share, _percent(cash_after, total),
        bought, sold, reaches, days[0] if days else None, days[-1] if days else None)


class RebalanceTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    instrument_id: str = Field(min_length=1, max_length=200)
    percent: str | None = Field(default=None, max_length=64)


class RebalanceRequest(BaseModel):
    """A missing number is asked for by name. The two switches have no default, so a plan never sells unasked."""

    model_config = ConfigDict(extra="forbid", strict=True)

    targets: list[RebalanceTarget] = Field(max_length=MAX_TARGETS)
    cash_percent: str | None = Field(default=None, max_length=64)
    contribution: str | None = Field(default=None, max_length=64)
    allow_selling: bool
    whole_units: bool


def _view(plan: RebalancePlanV1) -> dict[str, object]:
    def percent(value: Decimal) -> str:
        return format(value.normalize(), "f")

    return {
        "version": REBALANCE_VERSION, "currency": plan.currency, "contribution": canonical(plan.contribution),
        "total_after": canonical(plan.total_after), "total_bought": canonical(plan.total_bought), "total_sold": canonical(plan.total_sold),
        "reaches_targets": plan.reaches_targets, "oldest_price_day": plan.oldest_price_day, "newest_price_day": plan.newest_price_day,
        "cash": {"before": canonical(plan.cash_before), "percent_before": percent(plan.cash_percent_before),
                 "target_percent": percent(plan.cash_target_percent), "after": canonical(plan.cash_after),
                 "percent_after": percent(plan.cash_percent_after)},
        "rows": [{
            "instrument_id": r.instrument_id, "symbol": r.symbol, "current_value": canonical(r.current_value),
            "current_percent": percent(r.current_percent), "target_percent": percent(r.target_percent),
            "trade_amount": canonical(r.trade_amount), "trade_quantity": canonical(r.trade_quantity), "price": canonical(r.price),
            "value_after": canonical(r.value_after), "percent_after": percent(r.percent_after)} for r in plan.rows],
        "limitations": list(LIMITATIONS)}


personal_portfolio_rebalance_router = APIRouter()
_UNAVAILABLE: Final = "Personal portfolio authority unavailable."


def _store(request: Request) -> PostgresPersonalPortfolioStoreV1:
    store = request.app.state.personal_portfolio
    if store is None:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE)
    return store


@personal_portfolio_rebalance_router.post("/personal-portfolios/{portfolio_id}/rebalance-plan")
def calculate_rebalance_plan(
    portfolio_id: UUID, request: RebalanceRequest, _: str = Depends(data_steward_operator),
    store: PostgresPersonalPortfolioStoreV1 = Depends(_store),
) -> dict[str, object]:
    """Reads the portfolio and calculates; it writes nothing."""
    targets = {target.instrument_id: target.percent for target in request.targets}
    try:
        if len(targets) != len(request.targets):
            raise RebalanceRefused([PlanReason("duplicate_target", "targets", "One instrument has two targets.")])
        snapshot, symbols = store.snapshot_with(portfolio_id, list(targets))
        return _view(rebalance_plan_v1(
            snapshot, symbols, targets=targets, cash_percent=request.cash_percent, contribution=request.contribution,
            allow_selling=request.allow_selling, whole_units=request.whole_units))
    except RebalanceRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "REBALANCE_PLAN_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
    except PortfolioNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except LedgerError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from error
