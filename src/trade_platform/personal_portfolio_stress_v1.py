"""What a personal portfolio would be worth after price changes its owner typed (pure calculation).

The current values come from the owner's own ledger and typed prices. The change of every price comes from the request.
Nothing is stored. No change is suggested, taken from history or given a probability: a missing one is asked for by name.

Definitions (all money in the portfolio's currency)
    V_i         current value of holding i; T the value of the portfolio, cash included
    change_i    V_i * p_i / 100 for a typed change p_i of at least -100, rounded towards minus infinity on 1e-8, so a loss
                is never understated
    part_i      change_i / T, in percent: what holding i adds to the change of the whole portfolio
    recovery    the rise that would bring the portfolio back to T, in percent of its value afterwards: -change / after

Cash keeps its value. One holding without a usable price makes ``T`` unknown and blocks the calculation.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import floor
from typing import Final
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .personal_portfolio_calculation_v1 import (
    CalculationRefused,
    calculation_errors,
    missing_prices,
    portfolio_store,
)
from .personal_portfolio_ledger_v1 import PortfolioSnapshotV1, canonical
from .personal_portfolio_store_v1 import PostgresPersonalPortfolioStoreV1
from .security import data_steward_operator
from .trade_planner_v1 import PlanReason, read_number

STRESS_VERSION: Final = "personal-portfolio-stress-v1"
MAX_CHANGES: Final = 200

LIMITATIONS: Final = (
    "The price changes are your own. This page does not say how likely they are.",
    "The amounts start from the latest prices, recorded or entered. Trading costs and taxes are not included.",
)


@dataclass(frozen=True, slots=True)
class StressRowV1:
    instrument_id: str
    symbol: str
    value_before: Decimal
    price_change_percent: Decimal
    change: Decimal
    value_after: Decimal
    #: ``change`` in percent of the whole portfolio before.
    part_percent: Decimal
    percent_before: Decimal
    percent_after: Decimal


@dataclass(frozen=True, slots=True)
class StressResultV1:
    currency: str
    cash: Decimal
    value_before: Decimal
    value_after: Decimal
    change: Decimal
    change_percent: Decimal
    #: ``None`` when nothing was lost or nothing is left to rise.
    recovery_percent: Decimal | None
    #: The largest loss first.
    rows: tuple[StressRowV1, ...]
    oldest_price_day: date | None
    newest_price_day: date | None


def _percent(value: Decimal, whole: Decimal) -> Decimal:
    return Decimal(round(Fraction(value) / Fraction(whole) * 100 * 10**4)).scaleb(-4) if whole else Decimal(0)


def stress_v1(snapshot: PortfolioSnapshotV1, symbols: dict[str, str], changes: Mapping[str, str | None]) -> StressResultV1:
    """``changes`` maps every held instrument to its typed price change in percent; "0" keeps a price."""
    reasons = missing_prices(snapshot, symbols)
    held = {h.instrument_id: h for h in snapshot.holdings}
    typed: dict[str, Decimal] = {}
    for i in held:
        label = f"The price change of {symbols.get(i, i)}"
        value = read_number(changes.get(i), f"changes.{i}", label, "signed", reasons)
        if value is not None and value < -100:
            reasons.append(PlanReason("percent_out_of_range", f"changes.{i}", f"{label} must not be below -100 percent."))
        elif value is not None:
            typed[i] = value
    reasons += [PlanReason("not_held", f"changes.{i}", f"{symbols.get(i, i)} is not in this portfolio.") for i in changes if i not in held]
    if not held:
        reasons.append(PlanReason("nothing_held", None, "This portfolio holds nothing whose price could change."))
    if reasons:
        raise CalculationRefused(reasons)
    moved = {i: Decimal(floor(Fraction(h.market_value or 0) * Fraction(typed[i]) / 100 * 10**8)).scaleb(-8) for i, h in held.items()}
    before = snapshot.cash + sum((h.market_value or Decimal(0) for h in held.values()), Decimal(0))
    change = sum(moved.values(), Decimal(0))
    after = before + change
    rows = []
    for i, h in held.items():
        value = h.market_value or Decimal(0)
        rows.append(StressRowV1(i, symbols.get(i, i), value, typed[i], moved[i], value + moved[i], _percent(moved[i], before),
                                _percent(value, before), _percent(value + moved[i], after)))
    days = sorted(h.price_as_of for h in held.values() if h.price_as_of is not None)
    return StressResultV1(
        snapshot.base_currency, snapshot.cash, before, after, change, _percent(change, before),
        _percent(-change, after) if change < 0 < after else None, tuple(sorted(rows, key=lambda row: row.change)),
        days[0] if days else None, days[-1] if days else None)


class PriceChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    instrument_id: str = Field(min_length=1, max_length=200)
    percent: str | None = Field(default=None, max_length=64)


class StressRequest(BaseModel):
    """A missing change is asked for by name."""

    model_config = ConfigDict(extra="forbid", strict=True)

    changes: list[PriceChange] = Field(max_length=MAX_CHANGES)


def _view(result: StressResultV1) -> dict[str, object]:
    def percent(value: Decimal | None) -> str | None:
        return None if value is None else format(value.normalize(), "f")

    return {
        "version": STRESS_VERSION, "currency": result.currency, "cash": canonical(result.cash),
        "value_before": canonical(result.value_before), "value_after": canonical(result.value_after), "change": canonical(result.change),
        "change_percent": percent(result.change_percent), "recovery_percent": percent(result.recovery_percent),
        "oldest_price_day": result.oldest_price_day, "newest_price_day": result.newest_price_day,
        "rows": [{
            "instrument_id": r.instrument_id, "symbol": r.symbol, "value_before": canonical(r.value_before),
            "price_change_percent": percent(r.price_change_percent), "change": canonical(r.change), "value_after": canonical(r.value_after),
            "part_percent": percent(r.part_percent), "percent_before": percent(r.percent_before),
            "percent_after": percent(r.percent_after)} for r in result.rows],
        "limitations": list(LIMITATIONS)}


personal_portfolio_stress_router = APIRouter()


@personal_portfolio_stress_router.post("/personal-portfolios/{portfolio_id}/stress-test")
def calculate_stress(
    portfolio_id: UUID, request: StressRequest, _: str = Depends(data_steward_operator),
    store: PostgresPersonalPortfolioStoreV1 = Depends(portfolio_store),
) -> dict[str, object]:
    """Reads the portfolio and calculates; it writes nothing."""
    changes = {change.instrument_id: change.percent for change in request.changes}
    with calculation_errors("STRESS_TEST_REFUSED"):
        if len(changes) != len(request.changes):
            raise CalculationRefused([PlanReason("duplicate_change", "changes", "One instrument has two price changes.")])
        snapshot, symbols = store.snapshot_with(portfolio_id, list(changes))
        return _view(stress_v1(snapshot, symbols, changes))
