"""Liquidation price: where a venue would close a margined position, from typed numbers (pure calculation).

Every number is supplied by the user. No venue's margin table or fee is stored or suggested here, nothing is saved and no
order exists. Rates, tiers and the exact formula differ between venues, so the result describes the typed numbers.

Conventions (one linear position; all money is in the quote currency of the instrument)
    d    +1 long, -1 short            W   quantity * contract multiplier
    E    entry price                  B   margin that stands behind the position
    r    maintenance margin rate + liquidation fee rate, both on the value of the position
    A    fixed amount that the venue's tier takes off the maintenance margin (0 without tiers)

    equity at price P     B + d*W*(P - E)
    needed at price P     max(0, W*P*r - A)
    The position is liquidated at the first price, seen from the entry, at which the equity is not above what is needed.

    margin used up        P0 = E - d*B/W
    maintenance reached   P1 = (W*E - d*(B + A)) / (W*(1 - d*r))
    liquidation price     the one of the two closer to the entry: the higher for a long, the lower for a short position
    A long position whose price would be zero or less cannot be liquidated by price alone.

The arithmetic is exact. Only reported figures are rounded, always against the user: the liquidation price towards the
entry, distances down, margin and leverage up.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from fractions import Fraction
from math import ceil, floor
from typing import Final

from .trade_planner_v1 import PlanReason, read_number

LIQUIDATION_VERSION: Final = "liquidation-price-v1"

LIMITATIONS: Final = (
    "Venues use their own formula and mark price. Compare the result with the price your venue shows before you rely on it.",
    "The margin counts as it stands now. Funding, interest and fees paid while the position is open lower it and move the liquidation price closer.",
    "With cross margin, other positions on the account share the margin. This calculation knows one position only.",
    "A price gap can jump over the stop and over the liquidation price.",
)

# name -> (label, kind)
_FIELDS: Final = (
    ("entry_price", "Entry price", "positive"),
    ("quantity", "Quantity", "positive"),
    ("contract_multiplier", "Contract multiplier", "positive"),
    ("margin", "Margin", "positive"),
    ("maintenance_percent", "Maintenance margin rate", "percent"),
    ("maintenance_deduction", "Maintenance deduction", "non_negative"),
    ("liquidation_fee_percent", "Liquidation fee", "percent"),
)


class LiquidationRefused(ValueError):
    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in self.reasons))


def _round(value: Fraction, places: int, *, up: bool) -> Fraction:
    scaled = value * 10**places
    return Fraction(ceil(scaled) if up else floor(scaled), 10**places)


def _text(value: Fraction) -> str:
    """Decimal text of a non-negative value that has at most 8 decimals."""
    whole, part = divmod(int(value * 10**8), 10**8)
    return f"{whole}.{part:08d}".rstrip("0").rstrip(".")


def calculate_liquidation(raw: Mapping[str, object]) -> dict[str, object]:
    """The liquidation price from the user's decimal texts, or :class:`LiquidationRefused` with every named reason."""
    reasons: list[PlanReason] = []
    side = raw.get("side")
    if side in (None, ""):
        reasons.append(PlanReason("missing_input", "side", "Side is missing: choose long or short."))
    elif side not in ("LONG", "SHORT"):
        reasons.append(PlanReason("side_invalid", "side", "Side must be LONG or SHORT."))
    values = {name: Fraction(value) for name, label, kind in _FIELDS
              if (value := read_number(raw.get(name), name, label, kind, reasons)) is not None}
    stop = None
    if raw.get("stop_price") not in (None, ""):
        typed = read_number(raw.get("stop_price"), "stop_price", "Stop price", "positive", reasons)
        stop = None if typed is None else Fraction(typed)
    if reasons:
        raise LiquidationRefused(reasons)

    long = side == "LONG"
    d = 1 if long else -1
    entry, margin, deduction = values["entry_price"], values["margin"], values["maintenance_deduction"]
    size = values["quantity"] * values["contract_multiplier"]
    rate = (values["maintenance_percent"] + values["liquidation_fee_percent"]) / 100
    if rate >= 1:
        reasons.append(PlanReason("rates_too_high", "maintenance_percent",
                                  "The maintenance margin rate and the liquidation fee must be below 100 percent together."))
    if stop is not None and (stop - entry) * d >= 0:
        reasons.append(PlanReason("stop_on_wrong_side", "stop_price",
                                  f"The stop of a {'long' if long else 'short'} position must be {'below' if long else 'above'} the entry."))

    def needed(price: Fraction) -> Fraction:
        return max(Fraction(0), size * price * rate - deduction)

    notional = size * entry
    if deduction and deduction > notional * values["maintenance_percent"] / 100:
        reasons.append(PlanReason("deduction_above_maintenance", "maintenance_deduction",
                                  "The deduction is larger than the maintenance margin at the entry. Check the tier of this position size."))
    elif margin <= needed(entry):
        reasons.append(PlanReason("margin_below_maintenance", "margin",
                                  f"The margin must be above {_text(_round(needed(entry), 8, up=True))}, which is needed at the entry already."))
    if reasons:
        raise LiquidationRefused(reasons)

    used_up = entry - d * margin / size
    reached = (notional - d * (margin + deduction)) / (size * (1 - d * rate))
    exact = max(used_up, reached) if long else min(used_up, reached)
    price = _round(exact, 8, up=long)
    distance = None if exact <= 0 else _round(abs(entry - price) / entry * 100, 4, up=False)
    at_stop: dict[str, object] | None = None
    if stop is not None:
        first = exact <= 0 or (stop - price) * d > 0
        at_stop = {
            "price": _text(_round(stop, 8, up=False)), "before_liquidation": first,
            "room_percent": _text(_round(abs(stop - price) / stop * 100, 4, up=False)) if first and exact > 0 else None,
            # With exactly this margin the position would be liquidated at the stop; more is needed to get there.
            "margin_to_reach": _text(_round(needed(stop) - d * size * (stop - entry), 8, up=True)),
        }
    return {
        "version": LIQUIDATION_VERSION, "side": side,
        "liquidation_price": None if exact <= 0 else _text(price),
        "distance_percent": None if distance is None else _text(distance),
        "position_value": _text(_round(notional, 8, up=True)),
        "leverage": _text(_round(notional / margin, 4, up=True)),
        "needed_at_entry": _text(_round(needed(entry), 8, up=True)),
        "stop": at_stop, "limitations": list(LIMITATIONS)}
