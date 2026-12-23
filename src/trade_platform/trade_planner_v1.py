"""Trade planner: position size, loss at the stop, gain at the target, costs and break-even (pure calculation).

Every number is supplied by the user. Nothing is stored, no order object is built and nothing here is connected to a
broker or to the paper order path. A missing number is asked for by name; it is never replaced by a default.

``risk.evaluate_per_trade_risk`` is a different calculation: it checks a given order quantity against a policy and leaves
out costs and the contract multiplier. This module derives the quantity from a stated risk amount.

Conventions (linear instruments; all money is in the instrument's quote currency)
    d       +1 long, -1 short
    E, X    quoted entry price; quoted exit price (the stop S, or a target T)
    M       contract multiplier: money per one point of price for a quantity of 1
    s       slippage as a fraction of price, applied AGAINST the user on every fill (entry, stop and target)
    fe, fx  entry and exit fee as a fraction of the filled notional

    entry fill    E' = E * (1 + d*s)
    exit fill     X' = X * (1 - d*s)
    net result per unit of quantity at exit X
        N(X) = M * ( d*(X' - E') - fe*E' - fx*X' )
             = M * d * ( X*(1 - d*s)*(1 - d*fx)  -  E*(1 + d*s)*(1 + d*fe) )

Position size (costs are part of the risk)
    risk amount  R = the stated amount, or equity * risk percent / 100 rounded DOWN to 1e-8
    quantity     q = step * floor( R / ( -N(S) * step ) )
    so the loss at the stop, q * -N(S), includes both fees and slippage and never exceeds R.

Targets
    Target i closes q_i = step * floor( q * share_i / 100 / step ). What rounding leaves over is added to the target
    closest to the entry, which has the smallest gain, so rounding never flatters the plan.

Ratios
    gross reward to risk = gross gain at all targets / gross loss at the stop, before any cost
    net reward to risk   = net gain at all targets / net loss at the stop
    break-even win rate  = loss / (loss + gain), both net. This is arithmetic and not a prediction, and it treats the
                           trade as all or nothing: either every target is reached or the whole position hits the stop.
    break-even price     = the quoted exit price at which N = 0

Rounding: inputs carry at most 8 decimals. The arithmetic is exact (any inexact step raises). Only reported figures are
rounded, each on its own and always against the user: losses, costs, margin and the break-even win rate up; gains and
ratios down; the break-even price away from the entry. Money, prices and quantities have 8 decimals, ratios and
percentages 4. Separately rounded parts can therefore differ from their total in the last decimal.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import (
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
    localcontext,
)

CALCULATION_VERSION = "trade-planner-v1"
MAX_TARGETS = 10

_Q8 = Decimal("1E-8")
_Q4 = Decimal("1E-4")
_ZERO, _ONE, _HUNDRED = Decimal(0), Decimal(1), Decimal(100)
_MAX = Decimal("1E15")
_EXACT = Context(prec=400, traps=[Inexact, InvalidOperation, DivisionByZero, Overflow])
_PLAIN = re.compile(r"[+-]?\d+(\.\d+)?", re.ASCII)

# name -> (label, kind); see read_number for the kinds
_REQUIRED: tuple[tuple[str, str, str], ...] = (
    ("entry_price", "Entry price", "positive"),
    ("stop_price", "Stop price", "positive"),
    ("equity", "Account equity", "positive"),
    ("entry_fee_percent", "Entry fee", "percent"),
    ("exit_fee_percent", "Exit fee", "percent"),
    ("slippage_percent", "Slippage", "percent"),
    ("quantity_step", "Quantity step", "positive"),
    ("minimum_notional", "Minimum notional", "non_negative"),
    ("contract_multiplier", "Contract multiplier", "positive"),
)

LIMITATIONS: tuple[str, ...] = (
    ("A price gap or a fast market can fill the stop at a worse price than planned. The loss can then be larger than the "
    "loss at the stop shown here, and with leverage larger than the margin."),
    "A liquidation price is not calculated. A leveraged position can be closed by the venue before the stop is reached.",
    ("The break-even win rate is arithmetic from the numbers entered, not a prediction of how often the trade wins. It treats "
    "the trade as all or nothing: every target is reached, or the whole position hits the stop."),
    "Funding, borrowing cost, tax and currency conversion are not included.",
)


@dataclass(frozen=True, slots=True)
class PlanReason:
    """One named refusal or warning. ``field`` is the input it belongs to, or ``None`` for the plan as a whole."""

    code: str
    field: str | None
    message: str

    def payload(self) -> dict[str, str | None]:
        return {"code": self.code, "field": self.field, "message": self.message}


class TradePlanRefused(ValueError):
    """The plan cannot be calculated; every reason found at the failing stage is listed."""

    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in self.reasons))


@dataclass(frozen=True, slots=True)
class _Inputs:
    long: bool
    entry: Decimal
    stop: Decimal
    targets: tuple[tuple[Decimal, Decimal], ...]  # (price, share in percent)
    equity: Decimal
    risk_percent: Decimal | None
    risk_amount: Decimal | None
    entry_fee: Decimal
    exit_fee: Decimal
    slippage: Decimal
    step: Decimal
    minimum_notional: Decimal
    multiplier: Decimal
    leverage: Decimal | None


def _divide(numerator: Decimal, denominator: Decimal, quantum: Decimal, *, up: bool) -> Decimal:
    """numerator/denominator (denominator > 0) on ``quantum``, rounded once, towards +inf or towards -inf."""
    unit = denominator * quantum
    whole = numerator // unit  # truncates towards zero
    remainder = numerator - whole * unit
    if up and remainder > 0:
        whole += 1
    elif not up and remainder < 0:
        whole -= 1
    return whole * quantum


def _up(value: Decimal, quantum: Decimal = _Q8) -> Decimal:
    return _divide(value, _ONE, quantum, up=True)


def _down(value: Decimal, quantum: Decimal = _Q8) -> Decimal:
    return _divide(value, _ONE, quantum, up=False)


def _text(value: Decimal, places: int = 8) -> str:
    quantized = value.quantize(Decimal(1).scaleb(-places))  # exact: every caller is already on this quantum
    return format(abs(quantized) if quantized.is_zero() else quantized, "f")


def read_number(raw: object, field: str, label: str, kind: str, reasons: list[PlanReason]) -> Decimal | None:
    """One user number as an exact Decimal, or a named reason. Text only: a float has already lost its digits.

    ``kind`` is "positive", "non_negative", "percent" (0 <= p < 100) or "signed" (any sign).
    """
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        reasons.append(PlanReason("missing_input", field, f"{label} is missing."))
        return None
    if not isinstance(raw, str):
        reasons.append(PlanReason("decimal_text_required", field, f"{label} must be sent as decimal text."))
        return None
    text = raw.strip()
    if not _PLAIN.fullmatch(text):
        reasons.append(PlanReason("not_a_plain_decimal", field,
                                  f"{label} is not a plain number. Use digits and a point, for example 1234.5."))
        return None
    if len(text.partition(".")[2]) > 8:
        reasons.append(PlanReason("too_many_decimals", field, f"{label} has more than 8 decimals."))
        return None
    if len(text) > 40 or abs(value := Decimal(text)) > _MAX:
        reasons.append(PlanReason("out_of_range", field, f"{label} is too large."))
        return None
    if kind == "positive" and value <= 0:
        reasons.append(PlanReason("must_be_positive", field, f"{label} must be above zero."))
        return None
    if kind in ("non_negative", "percent") and value < 0:
        reasons.append(PlanReason("must_not_be_negative", field, f"{label} must not be negative."))
        return None
    if kind == "percent" and value >= _HUNDRED:
        reasons.append(PlanReason("percent_out_of_range", field, f"{label} must be below 100 percent."))
        return None
    return value


def _parse(raw: Mapping[str, object]) -> _Inputs:
    reasons: list[PlanReason] = []
    side = raw.get("side")
    if side is None or side == "":
        reasons.append(PlanReason("missing_input", "side", "Side is missing: choose long or short."))
    elif side not in ("LONG", "SHORT"):
        reasons.append(PlanReason("side_invalid", "side", "Side must be LONG or SHORT."))
    values = {name: read_number(raw.get(name), name, label, kind, reasons) for name, label, kind in _REQUIRED}

    percent_raw, amount_raw = raw.get("risk_percent"), raw.get("risk_amount")
    risk_percent = risk_amount = None
    if percent_raw not in (None, "") and amount_raw not in (None, ""):
        reasons.append(PlanReason("risk_given_twice", "risk", "Give the risk as a percentage or as an amount, not both."))
    elif amount_raw not in (None, ""):
        risk_amount = read_number(amount_raw, "risk_amount", "Risk amount", "positive", reasons)
    elif percent_raw not in (None, ""):
        risk_percent = read_number(percent_raw, "risk_percent", "Risk percentage", "positive", reasons)
        if risk_percent is not None and risk_percent > _HUNDRED:
            reasons.append(PlanReason("percent_out_of_range", "risk_percent", "Risk percentage must not exceed 100."))
    else:
        reasons.append(PlanReason("missing_input", "risk",
                                  "Risk per trade is missing: give a percentage of equity or an amount."))

    leverage = None
    if raw.get("leverage") not in (None, ""):
        leverage = read_number(raw.get("leverage"), "leverage", "Leverage", "positive", reasons)
        if leverage is not None and leverage < 1:
            reasons.append(PlanReason("leverage_below_one", "leverage", "Leverage must be 1 or more, or left empty."))

    targets: list[tuple[Decimal, Decimal]] = []
    raw_targets = raw.get("targets")
    if raw_targets is None or raw_targets == [] or raw_targets == ():
        reasons.append(PlanReason("missing_input", "targets", "At least one target is needed."))
    elif not isinstance(raw_targets, (list, tuple)) or not all(isinstance(item, Mapping) for item in raw_targets):
        reasons.append(PlanReason("targets_invalid", "targets", "Targets must be a list of price and share."))
    elif len(raw_targets) > MAX_TARGETS:
        reasons.append(PlanReason("too_many_targets", "targets", f"At most {MAX_TARGETS} targets are supported."))
    else:
        for index, item in enumerate(raw_targets):
            where = f"targets.{index}"
            price = read_number(item.get("price"), f"{where}.price", f"Target {index + 1} price", "positive", reasons)
            share = read_number(item.get("close_percent"), f"{where}.close_percent",
                            f"Target {index + 1} share", "positive", reasons)
            if price is not None and share is not None:
                targets.append((price, share))
    if reasons:
        raise TradePlanRefused(reasons)

    def required(name: str) -> Decimal:
        value = values[name]
        if value is None:  # unreachable: a missing value has already been refused
            raise TradePlanRefused([PlanReason("missing_input", name, f"{name} is missing.")])
        return value

    return _Inputs(
        long=side == "LONG", entry=required("entry_price"), stop=required("stop_price"), targets=tuple(targets),
        equity=required("equity"), risk_percent=risk_percent, risk_amount=risk_amount,
        entry_fee=required("entry_fee_percent") / _HUNDRED, exit_fee=required("exit_fee_percent") / _HUNDRED,
        slippage=required("slippage_percent") / _HUNDRED, step=required("quantity_step"),
        minimum_notional=required("minimum_notional"), multiplier=required("contract_multiplier"), leverage=leverage)


def _check_geometry(p: _Inputs) -> None:
    reasons: list[PlanReason] = []
    below, above = ("below", "above") if p.long else ("above", "below")
    name = "long" if p.long else "short"
    if p.stop == p.entry:
        reasons.append(PlanReason("zero_risk_distance", "stop_price",
                                  "The stop equals the entry, so there is no distance to size the position from."))
    elif (p.stop > p.entry) == p.long:
        reasons.append(PlanReason("stop_on_wrong_side", "stop_price",
                                  f"The stop of a {name} position must be {below} the entry."))
    for index, (price, _) in enumerate(p.targets):
        if price == p.entry or (price < p.entry) == p.long:
            reasons.append(PlanReason("target_on_wrong_side", f"targets.{index}.price",
                                      f"Target {index + 1} of a {name} position must be {above} the entry."))
    total = sum((share for _, share in p.targets), _ZERO)
    if total != _HUNDRED:
        reasons.append(PlanReason("target_shares_not_100_percent", "targets",
                                  f"The target shares add up to {total.normalize():f} percent. They must add up to 100."))
    if p.risk_amount is not None and p.risk_amount > p.equity:
        reasons.append(PlanReason("risk_amount_above_equity", "risk_amount", "The risk amount is above the account equity."))
    if reasons:
        raise TradePlanRefused(reasons)


def _target_quantities(p: _Inputs, quantity: Decimal) -> list[Decimal]:
    quantities = [_divide(quantity * share, _HUNDRED * p.step, _ONE, up=False) * p.step for _, share in p.targets]
    closest = min(range(len(quantities)), key=lambda i: abs(p.targets[i][0] - p.entry))
    quantities[closest] += quantity - sum(quantities, _ZERO)
    empty = [PlanReason("target_quantity_below_step", f"targets.{index}.close_percent",
                        f"Target {index + 1} closes less than one quantity step of this position.")
             for index, value in enumerate(quantities) if value == 0]
    if empty:
        raise TradePlanRefused(empty)
    return quantities


def plan_trade(raw: Mapping[str, object]) -> dict[str, object]:
    """Calculate the plan from the user's decimal texts, or raise :class:`TradePlanRefused` with named reasons."""
    with localcontext(_EXACT):
        return _plan(_parse(raw))


def _plan(p: _Inputs) -> dict[str, object]:
    _check_geometry(p)
    d = _ONE if p.long else -_ONE
    m, s = p.multiplier, p.slippage
    entry_fill = p.entry * (1 + d * s)

    def net(price: Decimal) -> Decimal:
        """N(X): net result per unit of quantity when the position is closed at quoted price X."""
        exit_fill = price * (1 - d * s)
        return m * (d * (exit_fill - entry_fill) - p.entry_fee * entry_fill - p.exit_fee * exit_fill)

    risk = p.risk_amount
    if risk is None:
        if p.risk_percent is None:  # unreachable: _parse requires exactly one of the two
            raise TradePlanRefused([PlanReason("missing_input", "risk", "Risk per trade is missing.")])
        risk = _down(p.equity * p.risk_percent / _HUNDRED)
    unit_loss = -net(p.stop)
    quantity = _divide(risk, unit_loss * p.step, _ONE, up=False) * p.step
    if quantity == 0:
        raise TradePlanRefused([PlanReason(
            "size_below_quantity_step", "quantity_step",
            f"The risk amount {_text(risk)} is too small: one quantity step already loses {_text(_up(unit_loss * p.step))} "
            "at the stop, costs included.")])
    if quantity > _MAX:
        raise TradePlanRefused([PlanReason("quantity_out_of_range", None, "The calculated quantity is too large to be meaningful.")])

    notional = quantity * m * p.entry
    if notional < p.minimum_notional:
        raise TradePlanRefused([PlanReason(
            "notional_below_minimum", "minimum_notional",
            f"The position is worth {_text(_down(notional))} at the entry, below the minimum notional of "
            f"{_text(p.minimum_notional)}. The size is not raised, because that would exceed the risk amount.")])
    if p.leverage is None and notional > p.equity:
        raise TradePlanRefused([PlanReason(
            "notional_above_equity_without_leverage", "leverage",
            f"The position is worth {_text(_up(notional))} at the entry, above the account equity of {_text(p.equity)}. "
            "State the leverage, or change the plan.")])
    margin = notional if p.leverage is None else _divide(notional, p.leverage, _Q8, up=True)
    entry_fee = quantity * m * p.entry_fee * entry_fill
    capital = margin + entry_fee + quantity * m * s * p.entry
    if capital > p.equity:
        raise TradePlanRefused([PlanReason(
            "capital_needed_above_equity", "equity",
            f"Margin plus entry costs come to {_text(_up(capital))}, above the account equity of {_text(p.equity)}.")])

    quantities = _target_quantities(p, quantity)
    loss = quantity * unit_loss
    gross_loss = quantity * m * abs(p.entry - p.stop)
    gross_gain = net_gain = target_exit_fees = target_slippage = _ZERO
    warnings: list[PlanReason] = []
    rows: list[dict[str, str]] = []
    for index, ((price, share), size) in enumerate(zip(p.targets, quantities, strict=True)):
        gross, result = size * m * abs(price - p.entry), size * net(price)
        gross_gain, net_gain = gross_gain + gross, net_gain + result
        target_exit_fees += size * m * p.exit_fee * price * (1 - d * s)
        target_slippage += size * m * s * (p.entry + price)
        rows.append({
            "price": _text(price), "close_percent": _text(share), "quantity": _text(size),
            "gross_gain": _text(_down(gross)), "net_gain": _text(_down(result)),
            "net_reward_to_risk": _text(_divide(net(price), unit_loss, _Q4, up=False), 4)})
        if size * m * price < p.minimum_notional:
            warnings.append(PlanReason(
                "target_notional_below_minimum", f"targets.{index}.close_percent",
                f"Target {index + 1} closes less than the minimum notional. The venue may refuse that partial exit."))
    if net_gain <= 0:
        warnings.append(PlanReason("no_net_gain_at_targets", "targets",
                                   "Costs use up the whole gain at the targets. No win rate breaks even."))
    if p.leverage is not None and loss >= margin:
        warnings.append(PlanReason("loss_at_stop_reaches_margin", "leverage",
                                   "The loss at the stop is at least the margin. The venue may close the position before the stop."))
    win_rate = _divide(_HUNDRED * loss, loss + net_gain, _Q4, up=True) if net_gain > 0 else None
    break_even = _divide(entry_fill * (1 + d * p.entry_fee), (1 - d * s) * (1 - d * p.exit_fee), _Q8, up=p.long)
    return {
        "calculation_version": CALCULATION_VERSION,
        "side": "LONG" if p.long else "SHORT",
        "quantity": _text(quantity),
        "notional": _text(_up(notional)),
        "margin": _text(_up(margin)),
        "leverage": None if p.leverage is None else _text(p.leverage),
        "capital_needed": _text(_up(capital)),
        "risk_amount": _text(risk),
        "risk_unused": _text(risk - _up(loss)),
        "loss_at_stop": _text(_up(loss)),
        "loss_at_stop_percent_of_equity": _text(_divide(_HUNDRED * loss, p.equity, _Q4, up=True), 4),
        "gross_loss_at_stop": _text(_up(gross_loss)),
        "gain_at_targets": _text(_down(net_gain)),
        "gross_gain_at_targets": _text(_down(gross_gain)),
        "gross_reward_to_risk": _text(_divide(gross_gain, gross_loss, _Q4, up=False), 4),
        "net_reward_to_risk": _text(_divide(net_gain, loss, _Q4, up=False), 4),
        "break_even_win_rate_percent": None if win_rate is None else _text(win_rate, 4),
        "break_even_price": _text(break_even),
        "costs_at_stop": _costs(entry_fee, quantity * m * p.exit_fee * p.stop * (1 - d * s),
                                quantity * m * s * (p.entry + p.stop)),
        "costs_at_targets": _costs(entry_fee, target_exit_fees, target_slippage),
        "targets": rows,
        "warnings": [warning.payload() for warning in warnings],
        "limitations": list(LIMITATIONS),
    }


def _costs(entry_fee: Decimal, exit_fee: Decimal, slippage: Decimal) -> dict[str, str]:
    return {"entry_fee": _text(_up(entry_fee)), "exit_fee": _text(_up(exit_fee)), "slippage": _text(_up(slippage)),
            "total": _text(_up(entry_fee + exit_fee + slippage))}
