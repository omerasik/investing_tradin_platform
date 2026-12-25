"""Hypotheses for the discovery engine: a reason first, then the rule that tests it, then the ranges to search.

``RESEARCH_ONLY``. Pure. A hypothesis is composed from four parts: an entry *signal* with the reason why it might work, a
market *condition* that says when, an *exit*, and a direction. Each combination is one :class:`HypothesisV1` with one
rule strategy and its parameter ranges. Composing them systematically keeps the count of what was tried honest: the search
is what this module lists, not what somebody remembers.

Nothing here is a recommendation. The signals are the well-known price effects of the literature; most of them are
expected to fail after costs, and a failure is a result that is kept.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

from .rule_strategy_v1 import RULE_STRATEGY_SCHEMA_V1, RuleStrategyV1, parse_rule_strategy_v1

LIBRARY_VERSION_V1: Final = "alpha-hypotheses-v1"
DIRECTIONS_V1: Final = ("long", "short", "both")
_WHOLE: Final = {"kind": "fraction", "fraction": "1"}


@dataclass(frozen=True, slots=True)
class HypothesisV1:
    key: str
    signal: str
    condition: str
    exit: str
    direction: str
    reason: str
    strategy: RuleStrategyV1 = field(repr=False)


@dataclass(frozen=True, slots=True)
class PartV1:
    reason: str
    features: dict[str, Any] = field(default_factory=dict)
    parameters: dict[str, Any] = field(default_factory=dict)
    long: Any = None  # entry rule, or the condition for a long entry
    long_exit: Any = None
    short: Any = None
    short_exit: Any = None
    exits: dict[str, str] = field(default_factory=dict)
    constraints: tuple[tuple[str, str, str], ...] = ()


def _integers(*values: int) -> dict[str, Any]:
    return {"type": "integer", "values": [str(value) for value in values]}


def _decimals(*values: str) -> dict[str, Any]:
    return {"type": "decimal", "values": list(values)}


def _is(left: Any, op: str, right: Any) -> dict[str, Any]:
    return {"left": left, "op": op, "right": right}


def _minus(name: str) -> dict[str, str]:
    return {"of": name, "times": "-1"}


SIGNALS_V1: Final[dict[str, PartV1]] = {
    "trend": PartV1(
        "Large investors build positions slowly, so a trend can last longer than chance allows.",
        {"fast": {"kind": "sma", "length": "$fast_length"}, "slow": {"kind": "sma", "length": "$slow_length"}},
        {"fast_length": _integers(3, 5, 10, 15, 20, 30, 50), "slow_length": _integers(20, 30, 50, 75, 100, 150, 200)},
        _is("fast", ">", "slow"), _is("fast", "<", "slow"), _is("fast", "<", "slow"), _is("fast", ">", "slow"),
        constraints=(("fast_length", "<", "slow_length"),)),
    "momentum": PartV1(
        "News is taken in with a delay, so past winners keep an advantage for a while.",
        {"move": {"kind": "return_percent", "length": "$move_length"}},
        {"move_length": _integers(5, 10, 20, 30, 45, 60, 90, 120, 180, 250), "move_least": _decimals("0", "2", "5", "10")},
        _is("move", ">", "$move_least"), _is("move", "<", "0"), _is(_minus("move"), ">", "$move_least"), _is("move", ">", "0")),
    "breakout": PartV1(
        "A new extreme shows demand that did not wait, and stop orders beyond it add to the move.",
        {"top": {"kind": "highest", "length": "$break_length"}, "bottom": {"kind": "lowest", "length": "$break_length"},
         "exit_top": {"kind": "highest", "length": "$back_length"}, "exit_bottom": {"kind": "lowest", "length": "$back_length"}},
        {"break_length": _integers(10, 15, 20, 30, 40, 55, 80, 120, 200), "back_length": _integers(3, 5, 10, 20, 40)},
        _is("close", ">", "top"), _is("close", "<", "exit_bottom"), _is("close", "<", "bottom"), _is("close", ">", "exit_top"),
        constraints=(("back_length", "<", "break_length"),)),
    "reversion": PartV1(
        "Forced or hurried orders push the price too far, and those who provide liquidity are paid for its return.",
        {"stretch": {"kind": "zscore", "length": "$stretch_length"}},
        {"stretch_length": _integers(5, 8, 10, 15, 20, 30, 40, 60), "stretch_least": _decimals("1", "1.25", "1.5", "1.75", "2", "2.5"),
         "stretch_exit": _decimals("-0.5", "0", "0.5")},
        _is(_minus("stretch"), ">", "$stretch_least"), _is("stretch", ">", "$stretch_exit"),
        _is("stretch", ">", "$stretch_least"), _is(_minus("stretch"), ">", "$stretch_exit")),
    "pullback": PartV1(
        "Within a trend a short setback is supply that is soon used up.",
        {"trend_line": {"kind": "sma", "length": "$trend_length"}, "strength": {"kind": "rsi", "length": "$strength_length"}},
        {"trend_length": _integers(50, 100, 150, 200), "strength_length": _integers(2, 3, 5, 9, 14),
         "strength_low": _decimals("10", "20", "30", "40"), "strength_high": _decimals("50", "60", "70")},
        {"all": [_is("close", ">", "trend_line"), _is("strength", "<", "$strength_low")]}, _is("strength", ">", "$strength_high")),
    "weekday": PartV1(
        "Regular flows, such as funding, settlement and salary dates, fall on fixed days.",
        {"day": {"kind": "weekday_utc"}}, {"which_day": _integers(0, 1, 2, 3, 4, 5, 6)},
        {"all": [_is("day", ">=", "$which_day"), _is("day", "<=", "$which_day")]}, None,
        {"all": [_is("day", ">=", "$which_day"), _is("day", "<=", "$which_day")]}, None),
}

#: Parts that only the automatic search uses. The library above stays as it was, because earlier campaigns name it.
#: Lengths are hours: they are read from hourly bars and stretched by the pace of a strategy like all others.
MORE_SIGNALS_V1: Final[dict[str, PartV1]] = {
    "hour": PartV1(
        "Trading in Asia, Europe and America begins and ends at fixed hours, and so do its flows.",
        {"clock": {"kind": "hour_utc"}}, {"which_hour": _integers(*range(24))},
        {"all": [_is("clock", ">=", "$which_hour"), _is("clock", "<=", "$which_hour")]}, None,
        {"all": [_is("clock", ">=", "$which_hour"), _is("clock", "<=", "$which_hour")]}, None),
}
#: The usual funding of a perpetual is about 11 % a year, paid by the long side.
FUNDING_SIGNALS_V1: Final[dict[str, PartV1]] = {
    "crowded": PartV1(
        "When one side pays much to stay, it is crowded, and its positions are the first that are forced out.",
        {"crowd": {"kind": "funding_percent_per_year", "length": "$crowd_length"}},
        {"crowd_length": _integers(24, 72, 168, 336), "crowd_low": _decimals("-20", "-10", "0", "5"),
         "crowd_middle": _decimals("8", "12"), "crowd_high": _decimals("20", "30", "50", "80")},
        _is("crowd", "<", "$crowd_low"), _is("crowd", ">", "$crowd_middle"), _is("crowd", ">", "$crowd_high"), _is("crowd", "<", "$crowd_middle")),
    "eager": PartV1(
        "Buyers who pay much for their positions expect more than others know, and they keep buying.",
        {"push": {"kind": "funding_percent_per_year", "length": "$push_length"}},
        {"push_length": _integers(24, 72, 168, 336), "push_low": _decimals("-20", "-10", "0", "5"),
         "push_middle": _decimals("8", "12"), "push_high": _decimals("15", "20", "30", "50")},
        _is("push", ">", "$push_high"), _is("push", "<", "$push_middle"), _is("push", "<", "$push_low"), _is("push", ">", "$push_middle")),
}
FUNDING_CONDITIONS_V1: Final[dict[str, PartV1]] = {
    "cheap_to_hold": PartV1(
        "Only while the position costs little to hold or is even paid.",
        {"price_of_time": {"kind": "funding_percent_per_year", "length": "$cost_length"}},
        {"cost_length": _integers(24, 72, 168), "cost_long": _decimals("0", "8", "12"), "cost_short": _decimals("0", "8", "12")},
        _is("price_of_time", "<", "$cost_long"), None, _is("price_of_time", ">", "$cost_short")),
}

CONDITIONS_V1: Final[dict[str, PartV1]] = {
    "always": PartV1("In every market."),
    "with_the_trend": PartV1(
        "Only in the direction of the long trend.",
        {"regime": {"kind": "sma", "length": "$regime_length"}}, {"regime_length": _integers(50, 100, 150, 200)},
        _is("close", ">", "regime"), None, _is("close", "<", "regime")),
    "calm": PartV1(
        "Only when the market is quieter than usual, because a move out of calm is less crowded.",
        {"noise": {"kind": "volatility_ratio", "length": "$noise_length", "long_length": "100"}},
        {"noise_length": _integers(5, 10, 20), "noise_most": _decimals("0.6", "0.8", "1")},
        _is("noise", "<", "$noise_most"), None, _is("noise", "<", "$noise_most")),
    "restless": PartV1(
        "Only when the market moves more than usual, because that is when positions are forced.",
        {"noise": {"kind": "volatility_ratio", "length": "$noise_length", "long_length": "100"}},
        {"noise_length": _integers(5, 10, 20), "noise_least": _decimals("1", "1.25", "1.5")},
        _is("noise", ">", "$noise_least"), None, _is("noise", ">", "$noise_least")),
    "straight": PartV1(
        "Only when the price has recently travelled in a straight line.",
        {"line": {"kind": "efficiency_percent", "length": "$line_length"}},
        {"line_length": _integers(10, 20, 40), "line_least": _decimals("20", "35", "50")},
        _is("line", ">", "$line_least"), None, _is("line", ">", "$line_least")),
    "heavy_volume": PartV1(
        "Only on volume above the usual, because then the move is backed by real trading.",
        {"flow": {"kind": "volume_ratio", "length": "$flow_length"}},
        {"flow_length": _integers(10, 20, 50), "flow_least": _decimals("1", "1.5", "2")},
        _is("flow", ">", "$flow_least"), None, _is("flow", ">", "$flow_least")),
}

EXITS_V1: Final[dict[str, PartV1]] = {
    "signal": PartV1("Out when the reason for the position is gone."),
    "stop": PartV1("As above, with a stop loss.", parameters={"stop": _decimals("2", "3", "5", "8", "12")},
                  exits={"stop_loss_percent": "$stop"}),
    "trailing": PartV1("As above, with a stop that follows the price.",
                      parameters={"trail": _decimals("3", "5", "8", "12", "20")}, exits={"trailing_stop_percent": "$trail"}),
    "time": PartV1("As above, or after a fixed time.", parameters={"hold": _integers(1, 2, 3, 5, 10, 20, 40)},
                  exits={"max_holding_bars": "$hold"}),
}


def assemble_v1(key: str, entry: PartV1, filters: Sequence[PartV1], leaves: Sequence[PartV1], direction: str, *,
                cooldown: str = "0", sizing: Mapping[str, str] = _WHOLE) -> HypothesisV1 | None:
    """One rule from parts: ``entry`` with every filter, left by its own exit or by one of ``leaves``. ``None`` without a short side or a way out."""
    if direction not in DIRECTIONS_V1:
        raise ValueError("direction_unknown")
    parts, long, short = (entry, *filters, *leaves), direction in ("long", "both"), direction in ("short", "both")
    if short and any(part.short is None and part.long is not None for part in (entry, *filters)):
        return None
    exits: dict[str, str | None] = dict.fromkeys(("stop_loss_percent", "take_profit_percent", "trailing_stop_percent", "max_holding_bars"))
    for leave in leaves:
        exits.update(leave.exits)
    if entry.long_exit is None and exits["max_holding_bars"] is None:
        return None

    def side(name: str) -> Any:
        rules = [getattr(part, name) for part in (entry, *filters) if getattr(part, name) is not None]
        return rules[0] if len(rules) == 1 else {"all": rules}

    rules = {
        "long_entry": side("long") if long else None, "long_exit": entry.long_exit if long else None,
        "short_entry": side("short") if short else None, "short_exit": entry.short_exit if short else None,
    }
    text = repr(rules)
    features = {name: use for part in parts for name, use in part.features.items() if f"'{name}'" in text}
    text += repr(features) + repr(exits)
    parameters = {name: use for part in parts for name, use in part.parameters.items() if f"'${name}'" in text}
    reason = " ".join(part.reason for part in parts)
    strategy = parse_rule_strategy_v1({
        "schema": RULE_STRATEGY_SCHEMA_V1, "name": key, "note": reason, "features": features, **rules, "exits": exits,
        "cooldown_bars": cooldown, "sizing": dict(sizing), "parameters": parameters,
        "constraints": [list(item) for part in parts for item in part.constraints if item[0] in parameters and item[2] in parameters],
    })
    return HypothesisV1(key, "", "", "", direction, reason, strategy)


def compose_v1(signal: str, condition: str, exit_style: str, direction: str) -> HypothesisV1 | None:
    """One hypothesis, or ``None`` when the parts do not make a strategy (no short side, or no way out)."""
    if signal == "weekday" and direction == "both":
        return None  # both sides on the same day cancel each other
    found = assemble_v1(f"{signal}.{condition}.{exit_style}.{direction}", SIGNALS_V1[signal], (CONDITIONS_V1[condition],), (EXITS_V1[exit_style],), direction)
    return None if found is None else replace(found, signal=signal, condition=condition, exit=exit_style)


def library_v1(signals: Iterable[str] | None = None, conditions: Iterable[str] | None = None,
               exits: Iterable[str] | None = None, directions: Iterable[str] | None = None) -> tuple[HypothesisV1, ...]:
    """Every combination that makes a strategy, in a fixed order; each argument narrows one part."""
    found = (compose_v1(signal, condition, leave, direction)
             for signal in (signals or SIGNALS_V1) for condition in (conditions or CONDITIONS_V1)
             for leave in (exits or EXITS_V1) for direction in (directions or DIRECTIONS_V1))
    return tuple(item for item in found if item is not None)


__all__ = [
    "CONDITIONS_V1",
    "DIRECTIONS_V1",
    "EXITS_V1",
    "FUNDING_CONDITIONS_V1",
    "FUNDING_SIGNALS_V1",
    "LIBRARY_VERSION_V1",
    "MORE_SIGNALS_V1",
    "SIGNALS_V1",
    "HypothesisV1",
    "PartV1",
    "assemble_v1",
    "compose_v1",
    "library_v1",
]
