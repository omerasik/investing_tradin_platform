"""Rebalance planner: which trades move typed holdings toward the owner's own target percentages.

One calculation answers two questions with the same inputs. ``new_money_only`` never sells: it spends the free cash on
what is furthest below its target. ``buy_and_sell`` moves every holding to its target. Nothing is stored and no order
object exists here; the targets, the prices and the trading cost are the owner's numbers and none has a default.

Method, in exact fractions. For a level ``L`` (the size the portfolio would have), holding ``i`` should be worth
``w_i * L`` and cash ``w_cash * L``. Raising a holding by ``d`` costs ``d * (1 + c)``; lowering it frees ``d * (1 - c)``,
where ``c`` is the trading cost. The level is the one at which cash is exactly used up:

    w_cash * L + sum(cost of moving i to w_i * L) = cash + new money

The left side never falls as ``L`` rises, and it is linear between the points ``value_i / w_i``, so the level is found
exactly, without a search. Without sales a holding above ``w_i * L`` stays as it is.

Units are then rounded so that cash can never end below its target: purchases down, sales up (never above what is held).
What rounding leaves over stays in cash and is shown.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import ceil, floor

from .trade_planner_v1 import PlanReason, read_number

CALCULATION_VERSION = "rebalance-planner-v1"
MAX_HOLDINGS = 40
_FRACTION_STEP = Fraction(1, 10**8)

LIMITATIONS: tuple[str, ...] = (
    "The target percentages are yours. This page does not judge whether they suit you.",
    "The plan uses the prices entered. At other prices the number of units changes.",
    ("Selling can lead to tax, and many brokers charge a smallest fee per order. Neither is included; the cost is only "
    "the percentage entered."),
    "All prices and amounts must be in one currency.",
)


class RebalanceRefused(ValueError):
    """The plan cannot be calculated; every reason found is listed."""

    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in self.reasons))


@dataclass(frozen=True, slots=True)
class _Holding:
    name: str
    quantity: Fraction
    price: Fraction
    target: Fraction
    step: Fraction

    @property
    def value(self) -> Fraction:
        return self.quantity * self.price


@dataclass(frozen=True, slots=True)
class _Inputs:
    cash: Fraction
    new_money: Fraction
    cost: Fraction
    cash_target: Fraction
    holdings: tuple[_Holding, ...]


def _text(value: Fraction, places: int = 8) -> str:
    return format(Decimal(round(value * 10**places)).scaleb(-places), "f")  # half to even, exact


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _share(raw: object, field: str, label: str, reasons: list[PlanReason]) -> Decimal | None:
    value = read_number(raw, field, label, "non_negative", reasons)
    if value is not None and value > 100:
        reasons.append(PlanReason("percent_out_of_range", field, f"{label} must not exceed 100 percent."))
        return None
    return value


def _holding(raw: Mapping[str, object], index: int, reasons: list[PlanReason]) -> tuple[_Holding | None, Decimal | None]:
    where = f"holdings.{index}"
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        reasons.append(PlanReason("missing_input", f"{where}.name", f"Holding {index + 1} has no name."))
    label = name.strip() if isinstance(name, str) and name.strip() else f"Holding {index + 1}"
    quantity = read_number(raw.get("quantity"), f"{where}.quantity", f"{label}: quantity", "non_negative", reasons)
    price = read_number(raw.get("price"), f"{where}.price", f"{label}: price", "positive", reasons)
    target = _share(raw.get("target_percent"), f"{where}.target_percent", f"{label}: target percentage", reasons)
    whole = raw.get("whole_units")
    if not isinstance(whole, bool):
        reasons.append(PlanReason("missing_input", f"{where}.whole_units",
                                  f"{label}: say whether only whole units can be traded."))
    elif whole and quantity is not None and quantity != quantity.to_integral_value():
        reasons.append(PlanReason("fraction_held", f"{where}.whole_units",
                                  f"{label}: part of a unit is held, so whole units only cannot apply."))
    if quantity is None or price is None or target is None or not isinstance(whole, bool):
        return None, target
    return _Holding(label, Fraction(quantity), Fraction(price), Fraction(target) / 100,
                    Fraction(1) if whole else _FRACTION_STEP), target


def _parse(raw: Mapping[str, object]) -> _Inputs:
    reasons: list[PlanReason] = []
    cash = read_number(raw.get("cash"), "cash", "Cash", "non_negative", reasons)
    new_money = read_number(raw.get("new_money"), "new_money", "New money", "non_negative", reasons)
    cost = read_number(raw.get("cost_percent"), "cost_percent", "Trading cost", "percent", reasons)
    cash_target = _share(raw.get("cash_target_percent"), "cash_target_percent", "Cash: target percentage", reasons)
    holdings: list[_Holding] = []
    listed = raw.get("holdings")
    if listed is None or listed == [] or listed == ():
        reasons.append(PlanReason("missing_input", "holdings", "At least one holding is needed."))
    elif not isinstance(listed, (list, tuple)) or not all(isinstance(item, Mapping) for item in listed):
        reasons.append(PlanReason("holdings_invalid", "holdings", "Holdings must be a list."))
    elif len(listed) > MAX_HOLDINGS:
        reasons.append(PlanReason("too_many_holdings", "holdings", f"At most {MAX_HOLDINGS} holdings are supported."))
    else:
        parsed = [_holding(item, index, reasons) for index, item in enumerate(listed)]
        holdings = [item for item, _ in parsed if item is not None]
        names = [item.name.casefold() for item in holdings]
        if len(set(names)) != len(names):
            reasons.append(PlanReason("holding_names_repeat", "holdings", "Each holding must appear once."))
        targets = [target for _, target in parsed if target is not None]
        if cash_target is not None and len(targets) == len(parsed):
            total = sum(targets, cash_target)
            if total != 100:
                reasons.append(PlanReason("targets_not_100", "holdings",
                                          f"The targets add up to {_plain(total)} percent. They must add up to 100."))
    if reasons or cash is None or new_money is None or cost is None or cash_target is None:
        raise RebalanceRefused(reasons)
    inputs = _Inputs(Fraction(cash), Fraction(new_money), Fraction(cost) / 100, Fraction(cash_target) / 100, tuple(holdings))
    if inputs.cash + inputs.new_money + sum((h.value for h in holdings), Fraction(0)) == 0:
        raise RebalanceRefused([PlanReason("nothing_to_plan", "new_money", "There is no money and no holding to plan with.")])
    return inputs


def _cash_used(p: _Inputs, level: Fraction, sell: bool) -> Fraction:
    used = p.cash_target * level
    for h in p.holdings:
        change = h.target * level - h.value
        if change > 0:
            used += change * (1 + p.cost)
        elif sell:
            used += change * (1 - p.cost)
    return used


def _level(p: _Inputs, sell: bool) -> Fraction:
    """The lowest level at which the free cash is used up, exactly."""
    free = p.cash + p.new_money
    low, low_used = Fraction(0), _cash_used(p, Fraction(0), sell)
    if low_used >= free:
        return low
    for point in sorted({h.value / h.target for h in p.holdings if h.target > 0 and h.value > 0}):
        used = _cash_used(p, point, sell)
        if used >= free:
            return low + (free - low_used) * (point - low) / (used - low_used)
        low, low_used = point, used
    slope = _cash_used(p, low + 1, sell) - low_used  # above the last point every target adds to it, so it is positive
    return low + (free - low_used) / slope


def _plan(p: _Inputs, sell: bool) -> dict[str, object]:
    level = _level(p, sell)
    cash = p.cash + p.new_money
    costs = Fraction(0)
    traded: list[tuple[_Holding, Fraction]] = []
    for h in p.holdings:
        steps = (h.target * level - h.value) / h.price / h.step
        units = Fraction(0)
        if steps > 0:
            units = floor(steps) * h.step
        elif steps < 0 and sell:
            units = -min(ceil(-steps) * h.step, h.quantity)
        amount = units * h.price
        cost = abs(amount) * p.cost
        cash -= amount + cost
        costs += cost
        traded.append((h, units))
    if cash < 0:  # impossible by construction; a wrong plan must never leave this function
        raise ArithmeticError("rebalance_plan_overspends")
    before = p.cash + p.new_money + sum((h.value for h in p.holdings), Fraction(0))
    after = before - costs
    rows: list[dict[str, object]] = []
    gaps: list[Fraction] = [abs(cash / after - p.cash_target)]
    for h, units in traded:
        value = (h.quantity + units) * h.price
        gaps.append(abs(value / after - h.target))
        rows.append({
            "name": h.name, "action": "BUY" if units > 0 else "SELL" if units < 0 else "NONE",
            "units": _text(abs(units)), "amount": _text(abs(units) * h.price), "cost": _text(abs(units) * h.price * p.cost),
            "quantity_after": _text(h.quantity + units), "value_after": _text(value),
            "share_after_percent": _text(100 * value / after, 4),
        })
    return {
        "rows": rows, "trades": sum(1 for _, units in traded if units), "total_cost": _text(costs),
        "cash_after": _text(cash), "cash_share_after_percent": _text(100 * cash / after, 4),
        "total_after": _text(after), "largest_gap_percent": _text(100 * max(gaps), 4),
    }


def calculate_rebalance(raw: Mapping[str, object]) -> dict[str, object]:
    """Both plans as decimal text, or ``RebalanceRefused`` with every reason found."""
    p = _parse(raw)
    total = p.cash + p.new_money + sum((h.value for h in p.holdings), Fraction(0))
    free = p.cash + p.new_money
    gaps = [abs(free / total - p.cash_target), *(abs(h.value / total - h.target) for h in p.holdings)]
    return {
        "calculation_version": CALCULATION_VERSION,
        "total_before": _text(total), "free_cash": _text(free),
        "free_cash_share_percent": _text(100 * free / total, 4), "cash_target_percent": _text(100 * p.cash_target),
        "largest_gap_percent": _text(100 * max(gaps), 4),
        "holdings": [{
            "name": h.name, "value": _text(h.value), "share_percent": _text(100 * h.value / total, 4),
            "target_percent": _text(100 * h.target),
        } for h in p.holdings],
        "new_money_only": _plan(p, sell=False), "buy_and_sell": _plan(p, sell=True),
        "limitations": list(LIMITATIONS),
    }
