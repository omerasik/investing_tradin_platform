"""Valuation calculator: what a share is worth under stated assumptions, and what a price assumes (pure calculation).

Every number is supplied by the user. Nothing is stored and nothing here is a price target, a signal or advice. A missing
number is asked for by name; it is never replaced by a default.

``investment_engine_v2`` values a stored thesis from filed facts with its own recorded assumptions. This module stores
nothing, compares several scenarios and works backwards from a price.

Model (two stages, yearly cash flows at the end of each year)
    F       free cash flow of the last full year: operating cash flow minus capital expenditure
    g, t    growth per year during the forecast, and for ever after it
    r       return per year the shareholder requires; r > t
    n, N    forecast years; shares outstanding

    cash flow of year k     C_k = F * (1 + g)^k
    value of the forecast   A   = sum over k = 1..n of C_k / (1 + r)^k
    value after it          B   = C_n * (1 + t) / (r - t) / (1 + r)^n
    value per share             = (A + B) / N

Operating cash flow under US GAAP is measured after interest is paid, so F belongs to the shareholders. It is discounted
at the shareholder's required return, and debt is NOT subtracted again. Cash on hand is not added.

Growth a price assumes
    With r, t, n, F > 0 and N fixed, the value per share rises strictly with g. The reported growth is therefore the only
    solution: the largest step of 0.0001 percent whose value does not exceed the price.

Rounding: inputs carry at most 8 decimals. The arithmetic uses exact fractions. Only reported figures are rounded, each on
its own, half to even: money to 8 decimals, percentages to 4. Rounded parts can differ from their total in the last decimal.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from .trade_planner_v1 import PlanReason, read_number

CALCULATION_VERSION = "valuation-calculator-v1"
MAX_SCENARIOS = 5
MAX_YEARS = 50
#: Bounds of what is computed at all. They keep the arithmetic finite and say nothing about what is plausible.
MAX_PERCENT = Decimal(1000)
_STEPS_PER_UNIT = 1_000_000  # growth is searched in steps of 0.0001 percent
_LOWEST_STEP, _HIGHEST_STEP = 1 - _STEPS_PER_UNIT, 10 * _STEPS_PER_UNIT

LIMITATIONS: tuple[str, ...] = (
    "The result is only as good as the numbers entered. It is not a forecast, a price target or advice.",
    ("Small changes in the required return or in the growth after the forecast move the value a lot. Compare several "
    "scenarios instead of relying on one."),
    ("One year of cash flow can be unusual. A year with a one-off payment or a cut in investment gives a value that later "
    "years do not support."),
    ("Interest is already paid out of this cash flow, so debt is not subtracted. Cash on hand is not added, and a debt that "
    "must be repaid soon is not considered."),
    ("The share count is taken as fixed. New shares, for example for employees, lower the value of each share. Tax on your "
    "side is not included."),
)


class ValuationRefused(ValueError):
    """The value cannot be calculated; every reason found is listed."""

    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in self.reasons))


@dataclass(frozen=True, slots=True)
class _Scenario:
    name: str
    growth: Fraction
    terminal_growth: Fraction
    required_return: Fraction


@dataclass(frozen=True, slots=True)
class _Inputs:
    cash_flow: Fraction
    shares: Fraction
    years: int
    price: Fraction | None
    scenarios: tuple[_Scenario, ...]


def _text(value: Fraction, places: int = 8) -> str:
    units = round(value * 10**places)  # half to even, exact
    return format(Decimal(units).scaleb(-places), "f")


def _rate(raw: object, field: str, label: str, kind: str, reasons: list[PlanReason]) -> Fraction | None:
    value = read_number(raw, field, label, kind, reasons)
    if value is None:
        return None
    if value > MAX_PERCENT:
        reasons.append(PlanReason("percent_out_of_range", field, f"{label} must not exceed {MAX_PERCENT} percent."))
        return None
    if value <= -100:
        reasons.append(PlanReason("percent_out_of_range", field, f"{label} must be above -100 percent."))
        return None
    return Fraction(value) / 100


def _years(raw: object, reasons: list[PlanReason]) -> int | None:
    value = read_number(raw, "forecast_years", "Forecast years", "positive", reasons)
    if value is None:
        return None
    if value != value.to_integral_value() or value > MAX_YEARS:
        reasons.append(PlanReason("years_invalid", "forecast_years",
                                  f"Forecast years must be a whole number from 1 to {MAX_YEARS}."))
        return None
    return int(value)


def _scenario(raw: Mapping[str, object], index: int, reasons: list[PlanReason]) -> _Scenario | None:
    where = f"scenarios.{index}"
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        reasons.append(PlanReason("missing_input", f"{where}.name", f"Scenario {index + 1} has no name."))
    label = name.strip() if isinstance(name, str) and name.strip() else f"Scenario {index + 1}"
    growth = _rate(raw.get("growth_percent"), f"{where}.growth_percent", f"{label}: growth", "signed", reasons)
    terminal = _rate(raw.get("terminal_growth_percent"), f"{where}.terminal_growth_percent",
                     f"{label}: growth after the forecast", "signed", reasons)
    required = _rate(raw.get("required_return_percent"), f"{where}.required_return_percent",
                     f"{label}: required return", "positive", reasons)
    if terminal is not None and required is not None and required <= terminal:
        reasons.append(PlanReason(
            "return_not_above_terminal_growth", f"{where}.required_return_percent",
            f"{label}: the required return must be above the growth after the forecast. Otherwise the value has no limit."))
        return None
    if growth is None or terminal is None or required is None:
        return None
    return _Scenario(label, growth, terminal, required)


def _parse(raw: Mapping[str, object]) -> _Inputs:
    reasons: list[PlanReason] = []
    cash_flow = read_number(raw.get("free_cash_flow"), "free_cash_flow", "Free cash flow", "signed", reasons)
    if cash_flow is not None and cash_flow <= 0:
        reasons.append(PlanReason(
            "cash_flow_not_positive", "free_cash_flow",
            "Free cash flow must be above zero. This method cannot value a company that spends more cash than it earns."))
    shares = read_number(raw.get("shares_outstanding"), "shares_outstanding", "Shares outstanding", "positive", reasons)
    years = _years(raw.get("forecast_years"), reasons)
    price = None
    if raw.get("price") not in (None, ""):
        price = read_number(raw.get("price"), "price", "Share price", "positive", reasons)
    scenarios: list[_Scenario] = []
    listed = raw.get("scenarios")
    if listed is None or listed == [] or listed == ():
        reasons.append(PlanReason("missing_input", "scenarios", "At least one scenario is needed."))
    elif not isinstance(listed, (list, tuple)) or not all(isinstance(item, Mapping) for item in listed):
        reasons.append(PlanReason("scenarios_invalid", "scenarios", "Scenarios must be a list."))
    elif len(listed) > MAX_SCENARIOS:
        reasons.append(PlanReason("too_many_scenarios", "scenarios", f"At most {MAX_SCENARIOS} scenarios are supported."))
    else:
        parsed = [_scenario(item, index, reasons) for index, item in enumerate(listed)]
        scenarios = [item for item in parsed if item is not None]
        names = [item.name.casefold() for item in scenarios]
        if len(set(names)) != len(names):
            reasons.append(PlanReason("scenario_names_repeat", "scenarios", "Each scenario needs its own name."))
    if reasons or cash_flow is None or shares is None or years is None:
        raise ValuationRefused(reasons)
    return _Inputs(Fraction(cash_flow), Fraction(shares), years, None if price is None else Fraction(price), tuple(scenarios))


def _parts(p: _Inputs, s: _Scenario, growth: Fraction) -> tuple[list[tuple[Fraction, Fraction]], Fraction]:
    """(cash flow, present value) of every forecast year, and the present value of everything after them."""
    rows: list[tuple[Fraction, Fraction]] = []
    flow, factor = p.cash_flow, Fraction(1)
    for _ in range(p.years):
        flow *= 1 + growth
        factor *= 1 + s.required_return
        rows.append((flow, flow / factor))
    return rows, flow * (1 + s.terminal_growth) / (s.required_return - s.terminal_growth) / factor


def _total(p: _Inputs, s: _Scenario, growth: Fraction) -> Fraction:
    """A + B, with the forecast summed over one common denominator so that the search stays fast."""
    up, down = 1 + growth, 1 + s.required_return
    a, b, c, d = up.numerator, up.denominator, down.numerator, down.denominator
    ratio_up, ratio_down = a * d, b * c  # (1 + g) / (1 + r)
    summed = sum(ratio_up**k * ratio_down ** (p.years - k) for k in range(1, p.years + 1))
    scale = ratio_down**p.years
    after = Fraction(ratio_up**p.years, scale) * (1 + s.terminal_growth) / (s.required_return - s.terminal_growth)
    return p.cash_flow * (Fraction(summed, scale) + after)


def _assumed_growth(p: _Inputs, s: _Scenario, price: Fraction) -> tuple[Fraction | None, str | None]:
    wanted = price * p.shares
    low, high = _LOWEST_STEP, _HIGHEST_STEP
    if _total(p, s, Fraction(low, _STEPS_PER_UNIT)) > wanted:
        return None, "PRICE_BELOW_ANY_GROWTH"
    if _total(p, s, Fraction(high, _STEPS_PER_UNIT)) < wanted:
        return None, "PRICE_ABOVE_ANY_GROWTH"
    while low < high:  # the largest step whose value does not exceed the price
        middle = (low + high + 1) // 2
        if _total(p, s, Fraction(middle, _STEPS_PER_UNIT)) <= wanted:
            low = middle
        else:
            high = middle - 1
    return Fraction(low, _STEPS_PER_UNIT), None


def calculate_valuation(raw: Mapping[str, object]) -> dict[str, object]:
    """Calculate every scenario from the user's decimal texts, or raise :class:`ValuationRefused` with named reasons."""
    p = _parse(raw)
    results: list[dict[str, object]] = []
    for s in p.scenarios:
        rows, after = _parts(p, s, s.growth)
        forecast = sum((present for _, present in rows), Fraction(0))
        total = forecast + after
        per_share = total / p.shares
        assumed, reason = (None, None) if p.price is None else _assumed_growth(p, s, p.price)
        results.append({
            "name": s.name,
            "growth_percent": _text(s.growth * 100),
            "terminal_growth_percent": _text(s.terminal_growth * 100),
            "required_return_percent": _text(s.required_return * 100),
            "value_per_share": _text(per_share),
            "total_value": _text(total),
            "forecast_value": _text(forecast),
            "value_after_forecast": _text(after),
            "after_forecast_percent": _text(after / total * 100, 4),
            "value_above_price_percent": None if p.price is None else _text((per_share / p.price - 1) * 100, 4),
            "growth_assumed_by_price_percent": None if assumed is None else _text(assumed * 100, 4),
            "growth_assumed_reason": reason,
            "years": [{"year": index + 1, "cash_flow": _text(flow), "present_value": _text(present)}
                      for index, (flow, present) in enumerate(rows)],
        })
    return {
        "calculation_version": CALCULATION_VERSION,
        "free_cash_flow": _text(p.cash_flow),
        "shares_outstanding": _text(p.shares),
        "forecast_years": p.years,
        "price": None if p.price is None else _text(p.price),
        "scenarios": results,
        "limitations": list(LIMITATIONS),
    }
