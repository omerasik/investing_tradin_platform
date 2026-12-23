"""Challenge odds: how often typed trade results reach a profit target before they break a loss limit (pure calculation).

Every rule and every trade figure is supplied by the user. No firm's rules are stored or suggested here; the rulebook of
one firm is ``prop_firm_rulebook_v1``. Nothing is stored and no order exists. The result describes the typed numbers, not
a firm's decision and not the future.

Model (all percentages are parts of the starting balance)
    Each trade ends with a gain of ``w`` with probability ``p``, otherwise with a loss of ``l``. Trades are independent and
    the amounts do not change with the balance. There are ``k`` trades on each of ``D`` days. The balance starts at 0.

    target      the balance is at or above the target: the target is reached and trading stops
    total loss  the balance is at or below the floor. The floor is ``-L`` (FIXED), or the highest balance so far less ``L``.
                The highest balance is updated after every trade (TRAILING_TRADE) or at the end of a day (TRAILING_DAY).
    daily loss  the balance is at or below the balance at the start of the day less the daily limit
    A trade that breaks both limits counts as a total loss. Whatever is undecided after ``D`` days is reported as open.

The probabilities are calculated, not simulated. The ways that lead to every end are counted exactly, as integers, and then
weighted with the win rate, so the same input always gives the same answer. The number of steps is bounded; an input that
needs more is refused.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Final

from .trade_planner_v1 import PlanReason, read_number

CHALLENGE_ODDS_VERSION: Final = "challenge-odds-v1"
LOSS_LIMIT_KINDS: Final = ("FIXED", "TRAILING_TRADE", "TRAILING_DAY")
DAILY_LIMIT_KINDS: Final = ("NONE", "PERCENT")
MAX_DAYS: Final = 365
MAX_TRADES_PER_DAY: Final = 20
#: Steps of the calculation; at most about two seconds.
MAX_STEPS: Final = 5_000_000
#: The same trades with a win rate that is off by so many points. This is arithmetic, not an estimate of the error.
WIN_RATE_SHIFTS: Final = (-10, -5, 0, 5, 10)

LIMITATIONS: Final = (
    "Every trade ends in one of your two results, and one trade says nothing about the next. Losses that come in clusters break a limit more often.",
    "Only closed trades count. Many firms also count open losses, which breaks a limit earlier.",
    "Rules such as minimum trading days, consistency or a floor that stops rising are not included. Read the firm's own document.",
)

_HUNDRED: Final = Decimal(100)
_ONE_E4: Final = Decimal("0.0001")


class ChallengeOddsRefused(ValueError):
    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in reasons))


@dataclass(frozen=True, slots=True)
class ChallengeV1:
    """Balances in units of 1e-8 percent of the starting balance."""

    gain: int
    loss: int
    target: int
    total_limit: int
    kind: str
    daily_limit: int | None
    trades_per_day: int
    days: int


@dataclass(frozen=True, slots=True)
class OutcomeV1:
    """Probabilities between 0 and 1. ``target_by_day[d]`` is the probability of the target on day ``d + 1``."""

    target: Decimal
    total_loss: Decimal
    daily_loss: Decimal
    open: Decimal
    target_by_day: tuple[Decimal, ...]


def challenge_outcomes_v1(challenge: ChallengeV1, win_rates: Sequence[Decimal], *, max_steps: int = MAX_STEPS) -> list[OutcomeV1]:
    """One outcome for every win rate (a probability). Raises ``ChallengeOddsRefused`` when more than ``max_steps`` are needed."""
    c = challenge
    trailing = c.kind != "FIXED"
    daily = c.daily_limit if c.daily_limit is not None and c.daily_limit <= c.trades_per_day * c.loss else None
    steps = done = 0
    # After n trades the number of wins fixes the balance, so a state is (wins, highest balance, balance at the start of the
    # day) with the number of ways that lead there. A part that no rule reads stays 0.
    states: dict[tuple[int, int, int], int] = {(0, 0, 0): 1}
    # For every end: (day, trades, wins) and the number of ways that end there.
    ends: tuple[dict[tuple[int, int, int], int], ...] = ({}, {}, {}, {})
    reached, total_loss, daily_loss, still_open = ends
    for day in range(c.days):
        for _ in range(c.trades_per_day):
            done += 1
            steps += 2 * len(states)
            if steps > max_steps:
                raise ChallengeOddsRefused([PlanReason(
                    "too_many_steps", None, "These numbers need too many steps. Use percentages with fewer decimals, or fewer days or trades.")])
            following: dict[tuple[int, int, int], int] = {}
            for (before, high, start), ways in states.items():
                for wins in (before, before + 1):
                    balance = wins * c.gain - (done - wins) * c.loss
                    if balance >= c.target:
                        end = reached
                    elif balance <= high - c.total_limit:
                        end = total_loss
                    elif daily is not None and balance <= start - daily:
                        end = daily_loss
                    else:
                        key = (wins, balance if c.kind == "TRAILING_TRADE" and balance > high else high, start)
                        following[key] = following.get(key, 0) + ways
                        continue
                    end[day, done, wins] = end.get((day, done, wins), 0) + ways
            states = following
        morning: dict[tuple[int, int, int], int] = {}
        for (wins, high, _start), ways in states.items():
            balance = wins * c.gain - (done - wins) * c.loss
            key = (wins, max(high, balance) if trailing else 0, balance if daily is not None else 0)
            morning[key] = morning.get(key, 0) + ways
        states = morning
    for (wins, _high, _start), ways in states.items():
        still_open[c.days, done, wins] = still_open.get((c.days, done, wins), 0) + ways
    return [_weigh(ends, rate, c.days, done) for rate in win_rates]


def _weigh(ends: Sequence[Mapping[tuple[int, int, int], int]], rate: Decimal, days: int, most: int) -> OutcomeV1:
    """The probability of every end: each way with ``w`` wins in ``n`` trades has the probability rate^w * (1 - rate)^(n - w)."""
    with localcontext() as context:
        context.prec = 40
        won, lost = [Decimal(1)], [Decimal(1)]
        for _ in range(most):
            won.append(won[-1] * rate)
            lost.append(lost[-1] * (1 - rate))
        by_day = [Decimal(0)] * days
        sums = [Decimal(0)] * len(ends)
        for index, end in enumerate(ends):
            for (day, trades, wins), ways in end.items():
                part = ways * won[wins] * lost[trades - wins]
                sums[index] += part
                if index == 0:
                    by_day[day] += part
        return OutcomeV1(sums[0], sums[1], sums[2], sums[3], tuple(by_day))


def _choice(raw: Mapping[str, object], field: str, label: str, allowed: tuple[str, ...], reasons: list[PlanReason]) -> str | None:
    value = raw.get(field)
    if value is None:
        reasons.append(PlanReason("missing_input", field, f"{label} is missing."))
    elif value not in allowed:
        reasons.append(PlanReason("unknown_choice", field, f"{label} is not one of the offered choices."))
    else:
        return str(value)
    return None


def _count(raw: Mapping[str, object], field: str, label: str, most: int, reasons: list[PlanReason]) -> int | None:
    value = read_number(raw.get(field), field, label, "positive", reasons)
    if value is None:
        return None
    if value != value.to_integral_value() or value > most:
        reasons.append(PlanReason("not_a_count", field, f"{label} must be a whole number up to {most}."))
        return None
    return int(value)


def _text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _percent(probability: Decimal) -> Decimal:
    return (probability * _HUNDRED).quantize(_ONE_E4, rounding=ROUND_HALF_EVEN)


def calculate_challenge_odds(raw: Mapping[str, object]) -> dict[str, object]:
    reasons: list[PlanReason] = []

    def number(field: str, label: str, kind: str = "positive") -> Decimal | None:
        value = read_number(raw.get(field), field, label, kind, reasons)
        if value is not None and value > _HUNDRED and field != "target_percent" and field != "gain_percent":
            reasons.append(PlanReason("percent_out_of_range", field, f"{label} must not be above 100 percent."))
            return None
        return value

    target = number("target_percent", "The profit target")
    total = number("total_loss_percent", "The total loss limit")
    kind = _choice(raw, "total_loss_kind", "How the total loss limit works", LOSS_LIMIT_KINDS, reasons)
    daily_kind = _choice(raw, "daily_loss_kind", "Whether there is a daily loss limit", DAILY_LIMIT_KINDS, reasons)
    daily = number("daily_loss_percent", "The daily loss limit") if daily_kind == "PERCENT" else None
    days = _count(raw, "days", "The number of trading days", MAX_DAYS, reasons)
    trades = _count(raw, "trades_per_day", "The number of trades per day", MAX_TRADES_PER_DAY, reasons)
    win_rate = number("win_rate_percent", "The win rate", "non_negative")
    gain = number("gain_percent", "The gain of a winning trade")
    loss = number("loss_percent", "The loss of a losing trade")
    if (reasons or target is None or total is None or kind is None or days is None or trades is None or win_rate is None
            or gain is None or loss is None):
        raise ChallengeOddsRefused(reasons)

    def units(value: Decimal) -> int:
        return int(value.scaleb(8))

    challenge = ChallengeV1(units(gain), units(loss), units(target), units(total), kind,
                            None if daily is None else units(daily), trades, days)
    rates = [win_rate + shift for shift in WIN_RATE_SHIFTS if 0 <= win_rate + shift <= _HUNDRED]
    outcomes = challenge_outcomes_v1(challenge, [rate / _HUNDRED for rate in rates])
    main = outcomes[rates.index(win_rate)]
    rows = [{"win_rate_percent": _text(rate), "target_percent": _text(_percent(outcome.target)),
             "loss_percent": _text(_percent(outcome.total_loss) + _percent(outcome.daily_loss)), "typed": rate == win_rate}
            for rate, outcome in zip(rates, outcomes, strict=True)]
    parts = [_percent(part) for part in (main.target, main.total_loss, main.daily_loss, main.open)]
    parts[parts.index(max(parts))] += _HUNDRED - sum(parts)  # the four rounded parts add up to exactly 100
    median = None
    so_far = Decimal(0)
    for day, part in enumerate(main.target_by_day, 1):
        so_far += part
        if main.target > 0 and so_far * 2 >= main.target:
            median = day
            break
    return {
        "version": CHALLENGE_ODDS_VERSION, "target_reached_percent": _text(parts[0]), "total_loss_percent": _text(parts[1]),
        "daily_loss_percent": _text(parts[2]), "open_percent": _text(parts[3]),
        "half_of_targets_by_day": median, "days": days,
        "average_trade_percent": _text((win_rate * gain - (_HUNDRED - win_rate) * loss) / _HUNDRED),
        "break_even_win_rate_percent": _text((loss / (gain + loss) * _HUNDRED).quantize(_ONE_E4)),
        "win_rates": rows, "limitations": list(LIMITATIONS)}
