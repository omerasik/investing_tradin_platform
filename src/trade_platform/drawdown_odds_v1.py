"""How deep can a run of trades fall? The odds of a fall from the highest balance, for typed trade figures.

``RESEARCH_ONLY``. A pure calculation: nothing is stored, no order exists, and every figure is supplied by the user.

Model
    Each trade risks the same part ``f`` of the balance at that moment. It wins ``g`` times the risk with probability ``p``
    and otherwise loses the risk: the balance is multiplied by ``1 + f * g`` or by ``1 - f``. Trades are independent.
    The *fall* is the distance from the highest balance so far, the start included, as a part of that highest balance.

The odds are calculated, not simulated. Between two highest balances the run is an excursion. All excursions are alike, so
their odds are worked out once, by the number of trades they last, and then joined: the chance to stand at a new highest
balance after ``n`` trades is the sum over the length of the last excursion. That takes about ``n`` squared steps instead of
following every path, and the tests compare it with every path of short runs.

A fall of exactly the asked size counts as one.
Balances are products of up to 500 factors, kept to 40 digits; two that agree to 30 digits count as equal.
"""
from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from operator import mul
from typing import Any, Final

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .security import protected_operator
from .trade_planner_v1 import PlanReason, read_number

DRAWDOWN_ODDS_VERSION: Final = "drawdown-odds-v1"
MAX_TRADES_V1: Final = 500  # at most about two seconds
#: The typed risk times these; the answer shows what a smaller or larger risk would have meant. Nothing is recommended.
RISK_FACTORS_V1: Final = (Decimal("0.25"), Decimal("0.5"), Decimal(1), Decimal(2))
#: The same trades with a win rate that is off by so many points. This is arithmetic, not an estimate of the error.
WIN_RATE_SHIFTS_V1: Final = (-10, -5, 0, 5, 10)

LIMITATIONS: Final = (
    "Every trade ends in one of your two results, and one trade says nothing about the next. Losses that come in clusters fall deeper.",
    "Only closed trades count. An open position can stand lower in between, and a price gap can cost more than the planned risk.",
    "The answer is only as good as your win rate. Few trades say little about it, so read the rows with a lower one too.",
)

_ONE: Final = Decimal(1)
_ZERO: Final = Decimal(0)
_HUNDRED: Final = Decimal(100)
_ONE_E4: Final = Decimal("0.0001")
_SAME: Final = Decimal("1e-30")
_DIGITS: Final = 40


class DrawdownOddsRefused(ValueError):
    def __init__(self, reasons: list[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in reasons))


def chance_of_fall_v1(win_rate: Decimal, gain: Decimal, risk: Decimal, trades: int, fall: Decimal) -> Decimal:
    """The chance that the balance falls by ``fall`` or more from its highest value within ``trades`` trades. All as parts of 1."""
    with localcontext(prec=_DIGITS, rounding=ROUND_HALF_EVEN):
        up, down, lose = _ONE + risk * gain, _ONE - risk, _ONE - win_rate
        floor = _ONE - fall + _SAME
        # Per number of trades: the chance that an excursion ends by then exactly, and that it still lasts without the fall.
        ends, lasts = [_ZERO, win_rate], [_ONE, _ZERO]
        live = {}  # losses of the excursion so far -> (chance, balance as a part of the highest one)
        if down > floor:
            live[1] = (lose, down)
            lasts[1] = lose
        for _ in range(2, trades + 1):
            following: dict[int, tuple[Decimal, Decimal]] = {}
            ended = _ZERO
            for losses, (chance, balance) in live.items():  # from few losses to many, so only a win can meet a filled place
                higher, lower = balance * up, balance * down
                if higher >= _ONE:
                    ended = chance * win_rate  # at most one number of losses can end the excursion at this trade
                else:
                    before = following.get(losses)
                    following[losses] = (chance * win_rate + (before[0] if before else _ZERO), higher)
                if lower > floor:
                    following[losses + 1] = (chance * lose, lower)
            live = following
            ends.append(ended)
            lasts.append(sum((chance for chance, _ in live.values()), _ZERO))
        at_top = [_ONE]
        for n in range(1, trades + 1):
            at_top.append(sum(map(mul, ends[1:n + 1], reversed(at_top)), _ZERO))
        return max(_ZERO, _ONE - sum(map(mul, at_top, reversed(lasts[:trades + 1])), _ZERO))


def usual_fall_v1(win_rate: Decimal, gain: Decimal, risk: Decimal, trades: int, share: Decimal) -> Decimal:
    """The largest fall, in steps of 0.1 percent, that at least ``share`` of all runs reach."""
    low, high = 0, 1_000
    while high - low > 1:
        middle = (low + high) // 2
        if chance_of_fall_v1(win_rate, gain, risk, trades, Decimal(middle) / 1_000) >= share:
            low = middle
        else:
            high = middle
    return Decimal(low) / 1_000


def chance_of_streak_v1(win_rate: Decimal, trades: int, length: int) -> Decimal:
    """The chance of ``length`` or more losing trades in a row within ``trades`` trades."""
    with localcontext(prec=_DIGITS, rounding=ROUND_HALF_EVEN):
        lose = _ONE - win_rate
        now = [_ONE] + [_ZERO] * (length - 1)  # the chance of 0, 1, ... losses in a row right now, the streak not reached yet
        for _ in range(trades):
            now = [win_rate * sum(now, _ZERO), *(chance * lose for chance in now[:-1])]
        return max(_ZERO, _ONE - sum(now, _ZERO))


def usual_streak_v1(win_rate: Decimal, trades: int) -> int:
    """The longest losing streak that at least half of all runs contain."""
    low, high = 0, trades + 1
    while high - low > 1:
        middle = (low + high) // 2
        if chance_of_streak_v1(win_rate, trades, middle) >= Decimal("0.5"):
            low = middle
        else:
            high = middle
    return low


def end_of_run_v1(win_rate: Decimal, gain: Decimal, risk: Decimal, trades: int) -> tuple[Decimal, Decimal]:
    """The balance at the end that half of all runs reach at least (1 is the start), and the chance to end below the start."""
    with localcontext(prec=_DIGITS, rounding=ROUND_HALF_EVEN):
        up, down, lose = _ONE + risk * gain, _ONE - risk, _ONE - win_rate
        won, lost = [_ONE], [_ONE]  # powers; a Decimal zero has no power of zero
        for _ in range(trades):
            won.append(won[-1] * win_rate)
            lost.append(lost[-1] * lose)
        ways, below, reached = 1, _ZERO, _ZERO
        middle: Decimal | None = None
        for losses in range(trades + 1):  # from the best end to the worst
            chance = ways * won[trades - losses] * lost[losses]
            balance = up ** (trades - losses) * down ** losses
            reached += chance
            if middle is None and reached >= Decimal("0.5") - _SAME:
                middle = balance
            if balance < _ONE - _SAME:
                below += chance
            ways = ways * (trades - losses) // (losses + 1)
        assert middle is not None  # nosec B101 - all chances together are 1
        return middle, min(_ONE, below)


def _text(value: Decimal) -> str:
    return format(value.normalize(), "f") if value else "0"


def _percent(part: Decimal) -> str:
    return _text((part * _HUNDRED).quantize(_ONE_E4, rounding=ROUND_HALF_EVEN))


def calculate_drawdown_odds(raw: Mapping[str, object]) -> dict[str, Any]:
    reasons: list[PlanReason] = []
    win_rate = read_number(raw.get("win_rate_percent"), "win_rate_percent", "The win rate", "non_negative", reasons)
    if win_rate is not None and win_rate > _HUNDRED:
        reasons.append(PlanReason("percent_out_of_range", "win_rate_percent", "The win rate must not be above 100 percent."))
    gain = read_number(raw.get("gain_per_risk"), "gain_per_risk", "The gain of a winning trade", "positive", reasons)
    if gain is not None and gain > 1_000:
        reasons.append(PlanReason("out_of_range", "gain_per_risk", "The gain of a winning trade must not be above 1000 times the risk."))
    parts: dict[str, Decimal] = {}
    for field, label in (("risk_percent", "The risk of a trade"), ("fall_percent", "The fall")):
        value = read_number(raw.get(field), field, label, "positive", reasons)
        if value is not None and value >= _HUNDRED:
            reasons.append(PlanReason("percent_out_of_range", field, f"{label} must be below 100 percent."))
        elif value is not None:
            parts[field] = value / _HUNDRED
    trades = read_number(raw.get("trades"), "trades", "The number of trades", "positive", reasons)
    if trades is not None and (trades != trades.to_integral_value() or trades > MAX_TRADES_V1):
        reasons.append(PlanReason("not_a_count", "trades", f"The number of trades must be a whole number up to {MAX_TRADES_V1}."))
    if reasons or win_rate is None or gain is None or trades is None:
        raise DrawdownOddsRefused(reasons)
    rate, risk, fall, count = win_rate / _HUNDRED, parts["risk_percent"], parts["fall_percent"], int(trades)

    risks = []
    for factor in RISK_FACTORS_V1:
        if risk * factor < 1:
            middle, below = end_of_run_v1(rate, gain, risk * factor, count)
            risks.append({"risk_percent": _percent_exact(risk * factor), "fall_chance_percent": _percent(chance_of_fall_v1(rate, gain, risk * factor, count, fall)),
                          "middle_result_percent": _percent(middle - 1), "end_below_start_percent": _percent(below), "typed": factor == 1})
    rates = [{"win_rate_percent": _text(win_rate + shift), "typed": shift == 0,
              "fall_chance_percent": _percent(chance_of_fall_v1((win_rate + shift) / _HUNDRED, gain, risk, count, fall))}
             for shift in WIN_RATE_SHIFTS_V1 if 0 <= win_rate + shift <= _HUNDRED]
    return {
        "version": DRAWDOWN_ODDS_VERSION, "trades": count, "fall_percent": _percent_exact(fall),
        "fall_chance_percent": next(row["fall_chance_percent"] for row in risks if row["typed"]),
        "usual_fall_percent": _percent_exact(usual_fall_v1(rate, gain, risk, count, Decimal("0.5"))),
        "bad_fall_percent": _percent_exact(usual_fall_v1(rate, gain, risk, count, Decimal("0.1"))),
        "usual_losing_streak": usual_streak_v1(rate, count),
        "average_trade_in_risks": _text((rate * gain - (_ONE - rate)).quantize(_ONE_E4, rounding=ROUND_HALF_EVEN)),
        "risks": risks, "win_rates": rates, "limitations": list(LIMITATIONS)}


def _percent_exact(part: Decimal) -> str:
    return _text(part * _HUNDRED)


class DrawdownOddsRequest(BaseModel):
    """Every field may be absent so that the calculation can ask for it by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    win_rate_percent: str | None = Field(default=None, max_length=64)
    gain_per_risk: str | None = Field(default=None, max_length=64)
    risk_percent: str | None = Field(default=None, max_length=64)
    trades: str | None = Field(default=None, max_length=64)
    fall_percent: str | None = Field(default=None, max_length=64)


drawdown_odds_router = APIRouter()


@drawdown_odds_router.post("/drawdown-odds/calculate")
def calculate(request: DrawdownOddsRequest, _: str = Depends(protected_operator)) -> dict[str, Any]:
    try:
        return calculate_drawdown_odds(request.model_dump())
    except DrawdownOddsRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "DRAWDOWN_ODDS_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
