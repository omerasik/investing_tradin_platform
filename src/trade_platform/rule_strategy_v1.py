"""Rule strategies: a strategy written as data, with typed features, conditions, exits, sizing and parameter ranges.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no numpy. This module says what a strategy *is*. It evaluates nothing;
``rule_strategy_engine_v1`` (exact) and ``rule_strategy_kernel_v1`` (fast) run it.

One specification with parameter ranges describes every variant, so a million variants are one document and an index,
never a million files. A variant is ``(specification hash, parameter point)``.

Specification
-------------
``features``     name -> ``{"kind": ..., "length": ...}``; the kinds are :data:`FEATURES_V1`.
``long_entry``, ``long_exit``, ``short_entry``, ``short_exit``   a rule, or ``None``.
``exits``        ``stop_loss_percent``, ``take_profit_percent``, ``trailing_stop_percent``, ``max_holding_bars``; each a
                 number or ``None``. All four keys are required: no exit is ever assumed.
``cooldown_bars``  bars after an exit before a new entry may be decided; required, 0 for none.
``sizing``       ``{"kind": "fraction", "fraction": "1"}`` (part of the equity put into a position), or
                 ``{"kind": "risk", "risk_percent": "1", "max_fraction": "1"}``: the part that loses ``risk_percent`` of
                 the equity at the stop loss, which is then required. A part above 1 is refused: leverage needs a
                 liquidation model, which this version does not have.
``parameters``   name -> ``{"type": "integer" | "decimal", "values": [...]}``; ``"$name"`` uses one anywhere a number may be.
``constraints``  ``["fast", "<", "slow"]``: a point that breaks one is inadmissible and is not evaluated.

A rule is ``{"all": [...]}``, ``{"any": [...]}``, ``{"not": rule}`` or ``{"left": x, "op": ">", "right": y}``. An operand
is a bar field, a feature name, a number, ``"$name"``, or ``{"of": operand, "times": number}``.

Unknown is not false
--------------------
A feature that is still warming up, or is undefined (a z-score without variation), has no value. A comparison with it is
*unknown*, and so is the negation of an unknown. ``all`` is false as soon as one part is false, ``any`` true as soon as
one part is true, otherwise an unknown part makes them unknown. Only a rule that is *true* acts.

Identity
--------
The hash covers everything that can change a result. The name and the note are not part of it. Numbers are normalised, so
``1.50`` and ``1.5`` are one strategy. Floats are refused.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .strategy_lab_study_v1 import (
    ParameterDomainV1,
    ParameterSpaceV1,
    StrategyLabStudyError,
    identity_hash_v1,
)
from .trade_planner_v1 import PlanReason

RULE_STRATEGY_SCHEMA_V1: Final = "rule-strategy-v1"

BAR_FIELDS_V1: Final = ("open", "high", "low", "close", "volume")
OPERATORS_V1: Final = (">", ">=", "<", "<=", "crosses_above", "crosses_below")
RULE_SLOTS_V1: Final = ("long_entry", "long_exit", "short_entry", "short_exit")
EXIT_KEYS_V1: Final = ("stop_loss_percent", "take_profit_percent", "trailing_stop_percent", "max_holding_bars")

#: Operational bounds on the size of a declaration; they say nothing about what is a sensible strategy.
MAX_LENGTH_V1: Final = 2_000
MAX_FEATURES_V1: Final = 16
MAX_PARAMETERS_V1: Final = 12
MAX_COMPARISONS_V1: Final = 32
MAX_DEPTH_V1: Final = 6
MAX_HOLDING_V1: Final = 100_000

_NAME: Final = re.compile(r"[a-z][a-z0-9_]{0,39}")
_KEYS: Final = frozenset({"schema", "name", "note", "features", *RULE_SLOTS_V1, "exits", "cooldown_bars", "sizing",
                          "parameters", "constraints"})


@dataclass(frozen=True, slots=True)
class FeatureKindV1:
    """One registered bar feature. ``lengths`` names its integer arguments with their lowest admissible value."""

    kind: str
    group: str
    lengths: tuple[tuple[str, int], ...]
    unit: str
    definition: str
    needs: str | None = None  # what the bars must carry besides prices and volume


#: Every value at bar ``i`` reads bars up to ``i`` of the same unbroken run only.
FEATURES_V1: Final[dict[str, FeatureKindV1]] = {item.kind: item for item in (
    FeatureKindV1("sma", "trend", (("length", 1),), "price", "Mean of the last n closes."),
    FeatureKindV1("ema", "trend", (("length", 1),), "price",
                  "Exponential average with weight 2/(n+1), started with the mean of the first n closes."),
    FeatureKindV1("return_percent", "trend", (("length", 1),), "%", "Close against the close n bars earlier."),
    FeatureKindV1("efficiency_percent", "trend", (("length", 2),), "%",
                  "Net move over n bars as a part of the path travelled: 100 is a straight line, 0 went nowhere."),
    FeatureKindV1("highest", "channel", (("length", 1),), "price", "Highest high of the n bars before this one."),
    FeatureKindV1("lowest", "channel", (("length", 1),), "price", "Lowest low of the n bars before this one."),
    FeatureKindV1("channel_percent", "channel", (("length", 2),), "%",
                  "Where the close lies between the lowest low (0) and highest high (100) of the last n bars."),
    FeatureKindV1("zscore", "reversion", (("length", 2),), "deviations",
                  "Distance of the close from its n-bar mean in population standard deviations."),
    FeatureKindV1("rsi", "reversion", (("length", 2),), "0 to 100", "Wilder's relative strength index."),
    FeatureKindV1("autocorrelation", "regime", (("length", 4),), "-1 to 1",
                  "Correlation of neighbouring one-bar returns within the last n: above 0 moves tend to continue."),
    FeatureKindV1("volatility_percent", "volatility", (("length", 2),), "% per bar",
                  "Sample standard deviation of the last n one-bar returns."),
    FeatureKindV1("volatility_ratio", "volatility", (("length", 2), ("long_length", 3)), "ratio",
                  "Volatility of the last n returns against that of the last m: below 1 the market is quieter than usual."),
    FeatureKindV1("atr_percent", "volatility", (("length", 1),), "% of close", "Wilder's average true range."),
    FeatureKindV1("volume_ratio", "volume", (("length", 1),), "ratio",
                  "Volume against the mean volume of the n bars before this one."),
    FeatureKindV1("hour_utc", "calendar", (), "0 to 23", "UTC hour at which the bar closes and the decision is made."),
    FeatureKindV1("weekday_utc", "calendar", (), "0 to 6", "UTC weekday at which the bar closes; 0 is Monday."),
    FeatureKindV1("day_of_month_utc", "calendar", (), "1 to 31", "UTC day of the month at which the bar closes."),
    FeatureKindV1("funding_percent_per_year", "funding", (("length", 1),), "% per year",
                  "Funding that long positions paid within the last n bars, as a yearly rate; below 0 they received it.", "funding"),
)}

#: Asked for often, and impossible from bars. Named here so that they are refused with the reason, never approximated.
NEEDS_OTHER_DATA_V1: Final[dict[str, str]] = {
    "order_book_imbalance": "recorded order book snapshots",
    "order_flow_imbalance": "recorded order book updates",
    "microprice": "recorded best bid and ask with their sizes",
    "bid_ask_spread": "recorded quotes",
    "cumulative_volume_delta": "individual trades with the aggressor side",
    "funding_rate": "a forecast of the next payment; the payments made are funding_percent_per_year",
    "open_interest": "a recorded open interest history",
    "implied_volatility": "recorded option quotes",
}


class RuleStrategyRefused(ValueError):
    """The specification cannot be used; every reason found is listed."""

    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(f"{reason.code}:{reason.field}" for reason in self.reasons))


# ---------------------------------------------------------------------------
# Resolved form: what the engines read. Plain nested tuples, so they are hashable cache keys.
#   feature   (kind, lengths)
#   operand   ("bar", field) | ("feature", kind, lengths) | ("value",) -- each followed by the multiplier/value
#   rule      ("all", rules) | ("any", rules) | ("not", rule) | ("cmp", op, operand, operand)
# ---------------------------------------------------------------------------

FeatureKeyV1 = tuple[str, tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class OperandV1:
    source: str  # "bar", "feature" or "value"
    bar_field: str | None
    feature: FeatureKeyV1 | None
    times: Decimal  # the multiplier, or the number itself for a value


ResolvedRuleV1 = tuple[Any, ...]


@dataclass(frozen=True, slots=True)
class ResolvedStrategyV1:
    """One variant: every parameter replaced by its number."""

    strategy_hash: str
    parameters: Mapping[str, str]
    long_entry: ResolvedRuleV1 | None
    long_exit: ResolvedRuleV1 | None
    short_entry: ResolvedRuleV1 | None
    short_exit: ResolvedRuleV1 | None
    stop_loss: Decimal | None  # the exits are fractions here, not percentages
    take_profit: Decimal | None
    trailing_stop: Decimal | None
    max_holding_bars: int | None
    cooldown_bars: int
    fraction: Decimal

    @property
    def variant_hash(self) -> str:
        return variant_hash_v1(self.strategy_hash, self.parameters)

    @property
    def rules_hash(self) -> str:
        """When this variant trades, whatever document it came from: rules, exits and pause, not the size of a position.

        Two documents that write the same rules with other names, parameters or order of conditions share it.
        """
        return identity_hash_v1({
            "long_entry": rule_identity_v1(self.long_entry), "long_exit": rule_identity_v1(self.long_exit),
            "short_entry": rule_identity_v1(self.short_entry), "short_exit": rule_identity_v1(self.short_exit),
            "stop_loss": _plain(self.stop_loss), "take_profit": _plain(self.take_profit), "trailing_stop": _plain(self.trailing_stop),
            "max_holding_bars": self.max_holding_bars, "cooldown_bars": self.cooldown_bars})

    def features(self) -> tuple[FeatureKeyV1, ...]:
        found: dict[FeatureKeyV1, None] = {}
        for rule in (self.long_entry, self.long_exit, self.short_entry, self.short_exit):
            for operand in _operands(rule):
                if operand.feature is not None:
                    found[operand.feature] = None
        return tuple(found)


def _plain(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")


def rule_identity_v1(raw: ResolvedRuleV1 | None) -> Any:
    """A rule as plain values that do not depend on names or on the order of conditions."""
    if raw is None:
        return None
    if raw[0] == "cmp":
        return ["cmp", raw[1], *([item.source, item.bar_field, None if item.feature is None else [item.feature[0], list(item.feature[1])],
                                  _plain(item.times)] for item in raw[2:])]
    if raw[0] == "not":
        return ["not", rule_identity_v1(raw[1])]
    parts = sorted({json.dumps(rule_identity_v1(part)) for part in raw[1]})
    return json.loads(parts[0]) if len(parts) == 1 else [raw[0], parts]


def variant_hash_v1(strategy_hash: str, parameters: Mapping[str, str]) -> str:
    return identity_hash_v1({"strategy": strategy_hash, "parameters": dict(sorted(parameters.items()))})


def _operands(rule: ResolvedRuleV1 | None) -> Iterator[OperandV1]:
    if rule is None:
        return
    if rule[0] == "cmp":
        yield rule[2]
        yield rule[3]
    elif rule[0] == "not":
        yield from _operands(rule[1])
    else:
        for part in rule[1]:
            yield from _operands(part)


@dataclass(frozen=True, slots=True)
class RuleStrategyV1:
    """A checked specification. Build it with :func:`parse_rule_strategy_v1`."""

    name: str
    note: str
    document: Mapping[str, Any] = field(repr=False)  # canonical, without name and note
    space: ParameterSpaceV1 | None
    constraints: tuple[tuple[str, str, str], ...]
    content_hash: str

    @property
    def cardinality(self) -> int:
        """Points of the parameter space, inadmissible ones included."""
        return 1 if self.space is None else self.space.cardinality

    def point_at(self, index: int) -> dict[str, str]:
        if self.space is None:
            if index != 0:
                raise StrategyLabStudyError("parameter_point_index_out_of_range")
            return {}
        return self.space.point_at(index)

    def admissible(self, point: Mapping[str, str]) -> bool:
        return all(_compare(Decimal(point[left]), op, Decimal(point[right])) for left, op, right in self.constraints)

    def canonical_document(self) -> dict[str, Any]:
        """The specification as it can be stored and parsed again, name and note included."""
        return {"name": self.name, "note": self.note, **self.document}

    def resolve(self, point: Mapping[str, str]) -> ResolvedStrategyV1:
        if self.space is None:
            if point:
                raise StrategyLabStudyError("parameter_point_names_mismatch")
        else:
            self.space.index_of(point)  # refuses a name or a value outside the declared space
        if not self.admissible(point):
            raise StrategyLabStudyError("parameter_point_breaks_a_constraint")
        doc = self.document

        def number(value: Any) -> Decimal:
            return Decimal(point[value[1:]] if value.startswith("$") else value)

        def percent(value: Any) -> Decimal | None:
            return None if value is None else number(value) / 100

        features: dict[str, FeatureKeyV1] = {
            name: (use["kind"], tuple(int(number(use[arg])) for arg, _ in FEATURES_V1[use["kind"]].lengths))
            for name, use in doc["features"].items()
        }

        def operand(raw: Any) -> OperandV1:
            if isinstance(raw, dict):
                inner = operand(raw["of"])
                return OperandV1(inner.source, inner.bar_field, inner.feature, inner.times * number(raw["times"]))
            if raw in BAR_FIELDS_V1:
                return OperandV1("bar", raw, None, Decimal(1))
            if raw in features:
                return OperandV1("feature", None, features[raw], Decimal(1))
            return OperandV1("value", None, None, number(raw))

        def rule(raw: Any) -> ResolvedRuleV1 | None:
            if raw is None:
                return None
            if "op" in raw:
                return ("cmp", raw["op"], operand(raw["left"]), operand(raw["right"]))
            if "not" in raw:
                return ("not", rule(raw["not"]))
            key = "all" if "all" in raw else "any"
            return (key, tuple(rule(part) for part in raw[key]))

        exits, sizing = doc["exits"], doc["sizing"]
        stop = percent(exits["stop_loss_percent"])
        if sizing["kind"] == "fraction":
            fraction = number(sizing["fraction"])
        else:
            assert stop is not None  # nosec B101 - the parser refuses risk sizing without a stop loss
            fraction = min(number(sizing["risk_percent"]) / 100 / stop, number(sizing["max_fraction"]))
        holding = exits["max_holding_bars"]
        return ResolvedStrategyV1(
            strategy_hash=self.content_hash, parameters=dict(sorted(point.items())),
            long_entry=rule(doc["long_entry"]), long_exit=rule(doc["long_exit"]),
            short_entry=rule(doc["short_entry"]), short_exit=rule(doc["short_exit"]),
            stop_loss=stop, take_profit=percent(exits["take_profit_percent"]),
            trailing_stop=percent(exits["trailing_stop_percent"]),
            max_holding_bars=None if holding is None else int(number(holding)),
            cooldown_bars=int(number(doc["cooldown_bars"])), fraction=fraction,
        )


def _compare(left: Decimal, op: str, right: Decimal) -> bool:
    return {"<": left < right, "<=": left <= right, ">": left > right, ">=": left >= right}[op]


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def _number_text(raw: object) -> str | None:
    """Canonical text of a plain decimal given as text or int; ``None`` when it is not one."""
    if isinstance(raw, bool) or not isinstance(raw, (str, int)):
        return None
    if isinstance(raw, str) and not re.fullmatch(r"-?\d{1,15}(\.\d{1,8})?", raw, re.ASCII):
        return None
    try:
        text = format(Decimal(raw).normalize(), "f")
    except InvalidOperation:
        return None
    return "0" if text in ("0", "-0") else text


class _Parser:
    def __init__(self, raw: Mapping[str, Any]) -> None:
        self.raw = raw
        self.reasons: list[PlanReason] = []
        self.domains: dict[str, ParameterDomainV1] = {}
        self.kinds: dict[str, str] = {}
        self.features: dict[str, dict[str, Any]] = {}
        self.used_parameters: set[str] = set()
        self.used_features: set[str] = set()
        self.comparisons = 0

    def refuse(self, code: str, where: str, message: str) -> None:
        self.reasons.append(PlanReason(code, where, message))

    # -- numbers -----------------------------------------------------------

    def number(self, raw: object, where: str, label: str, *, low: Decimal | None = None, high: Decimal | None = None,
               above: Decimal | None = None, integer: bool = False) -> str | None:
        """A number or ``$parameter`` as canonical text; every value a parameter can take must be admissible here."""
        if isinstance(raw, str) and raw.startswith("$"):
            name = raw[1:]
            domain = self.domains.get(name)
            if domain is None:
                self.refuse("parameter_not_declared", where, f"{label} uses the parameter {raw}, which is not declared.")
                return None
            self.used_parameters.add(name)
            values, text = list(domain.values), raw
        else:
            plain = _number_text(raw)
            if plain is None:
                self.refuse("not_a_plain_decimal", where,
                            f"{label} is missing or is not a plain number. Use digits and a point, sent as text.")
                return None
            values, text = [plain], plain
        for value in values:
            number = Decimal(value)
            if integer and number != number.to_integral_value():
                self.refuse("whole_number_required", where, f"{label} must be a whole number, not {value}.")
                return None
            if (low is not None and number < low) or (high is not None and number > high) or (
                    above is not None and number <= above):
                floor = f"above {above}" if above is not None else f"at least {low}"
                limit = floor if high is None else f"{floor} and at most {high}"
                self.refuse("out_of_range", where, f"{label} must be {limit}, not {value}.")
                return None
        return text

    # -- parts -------------------------------------------------------------

    def parse_parameters(self) -> None:
        raw = self.raw.get("parameters")
        if not isinstance(raw, Mapping):
            self.refuse("missing_input", "parameters", "The list of parameters is missing. Send an empty one for none.")
            return
        if len(raw) > MAX_PARAMETERS_V1:
            self.refuse("too_many", "parameters", f"At most {MAX_PARAMETERS_V1} parameters are possible.")
            return
        for name, item in raw.items():
            where = f"parameters.{name}"
            if not isinstance(name, str) or not _NAME.fullmatch(name):
                self.refuse("name_invalid", where, "A parameter name uses small letters, digits and underscores.")
                continue
            kind = item.get("type") if isinstance(item, Mapping) else None
            values = item.get("values") if isinstance(item, Mapping) else None
            if kind not in ("integer", "decimal") or not isinstance(values, list) or not values:
                self.refuse("parameter_invalid", where, f"The parameter {name} needs a type (integer or decimal) and values.")
                continue
            texts = [_number_text(value) for value in values]
            if None in texts:
                self.refuse("not_a_plain_decimal", where, f"A value of the parameter {name} is not a plain number.")
                continue
            try:
                self.domains[name] = (
                    ParameterDomainV1.integer_values(name, [int(str(text)) for text in texts]) if kind == "integer"
                    else ParameterDomainV1.decimal_set(name, [str(text) for text in texts]))
                self.kinds[name] = kind
            except (StrategyLabStudyError, ValueError):
                self.refuse("parameter_invalid", where,
                            f"The values of the parameter {name} repeat, are too many or do not match its type.")

    def parse_features(self) -> dict[str, Any]:
        raw = self.raw.get("features")
        out: dict[str, Any] = {}
        if not isinstance(raw, Mapping):
            self.refuse("missing_input", "features", "The list of features is missing. Send an empty one for none.")
            return out
        if len(raw) > MAX_FEATURES_V1:
            self.refuse("too_many", "features", f"At most {MAX_FEATURES_V1} features are possible.")
            return out
        for name, item in raw.items():
            where = f"features.{name}"
            if not isinstance(name, str) or not _NAME.fullmatch(name) or name in BAR_FIELDS_V1:
                self.refuse("name_invalid", where,
                            "A feature name uses small letters, digits and underscores, and is not a bar field.")
                continue
            kind = item.get("kind") if isinstance(item, Mapping) else None
            if isinstance(kind, str) and kind in NEEDS_OTHER_DATA_V1:
                self.refuse("feature_needs_other_data", where,
                            f"{kind} needs {NEEDS_OTHER_DATA_V1[kind]}. It cannot be calculated from bars.")
                continue
            definition = FEATURES_V1.get(kind) if isinstance(kind, str) else None
            if definition is None:
                self.refuse("feature_unknown", where, f"The feature {name} has no known kind.")
                continue
            if set(item) != {"kind", *(arg for arg, _ in definition.lengths)}:
                self.refuse("feature_arguments", where,
                            f"{kind} takes exactly: {', '.join(arg for arg, _ in definition.lengths) or 'no length'}.")
                continue
            entry: dict[str, Any] = {"kind": kind}
            for arg, lowest in definition.lengths:
                entry[arg] = self.number(item[arg], f"{where}.{arg}", f"The {arg.replace('_', ' ')} of {name}",
                                         low=Decimal(lowest), high=Decimal(MAX_LENGTH_V1), integer=True)
            out[name] = entry
            self.features[name] = entry
        return out

    def operand(self, raw: object, where: str, depth: int = 0) -> Any:
        if isinstance(raw, Mapping):
            if set(raw) != {"of", "times"} or depth:
                self.refuse("operand_invalid", where, "A multiplied value needs exactly 'of' and 'times'.")
                return None
            return {"of": self.operand(raw["of"], where, depth + 1),
                    "times": self.number(raw["times"], where, "The multiplier")}
        if isinstance(raw, str) and raw in BAR_FIELDS_V1:
            return raw
        if isinstance(raw, str) and _NAME.fullmatch(raw):
            if raw not in self.features:
                self.refuse("feature_not_declared", where, f"{raw} is not a bar field and not a declared feature.")
                return None
            self.used_features.add(raw)
            return raw
        return self.number(raw, where, "A compared value")

    def rule(self, raw: object, where: str, depth: int = 1) -> Any:
        if depth > MAX_DEPTH_V1:
            self.refuse("rule_too_deep", where, f"A rule can be nested {MAX_DEPTH_V1} levels deep.")
            return None
        if isinstance(raw, Mapping):
            keys = set(raw)
            if keys == {"left", "op", "right"}:
                self.comparisons += 1
                if raw["op"] not in OPERATORS_V1:
                    self.refuse("operator_unknown", where, f"The comparison must be one of {', '.join(OPERATORS_V1)}.")
                    return None
                return {"left": self.operand(raw["left"], where), "op": raw["op"],
                        "right": self.operand(raw["right"], where)}
            if keys == {"not"}:
                return {"not": self.rule(raw["not"], where, depth + 1)}
            if keys in ({"all"}, {"any"}):
                (key,) = keys
                parts = raw[key]
                if isinstance(parts, list) and parts:
                    return {key: [self.rule(part, f"{where}.{index}", depth + 1) for index, part in enumerate(parts)]}
        self.refuse("rule_invalid", where, "A rule needs a comparison, or a list under 'all' or 'any', or 'not'.")
        return None

    def parse_exits(self) -> dict[str, Any]:
        raw = self.raw.get("exits")
        if not isinstance(raw, Mapping) or set(raw) != set(EXIT_KEYS_V1):
            self.refuse("missing_input", "exits",
                        f"State every exit, with null for one you do not use: {', '.join(EXIT_KEYS_V1)}.")
            return dict.fromkeys(EXIT_KEYS_V1)
        labels = {"stop_loss_percent": "The stop loss", "take_profit_percent": "The profit target",
                  "trailing_stop_percent": "The trailing stop", "max_holding_bars": "The longest holding time"}
        out: dict[str, Any] = {}
        for key in EXIT_KEYS_V1:
            if raw[key] is None:
                out[key] = None
            elif key == "max_holding_bars":
                out[key] = self.number(raw[key], f"exits.{key}", labels[key], low=Decimal(1),
                                       high=Decimal(MAX_HOLDING_V1), integer=True)
            else:
                # A target above 100 % is possible for a long position only; for a short one it is simply never reached.
                out[key] = self.number(raw[key], f"exits.{key}", labels[key], above=Decimal(0),
                                       high=Decimal(1000) if key == "take_profit_percent" else Decimal(99))
        return out

    def parse_sizing(self, exits: Mapping[str, Any]) -> dict[str, Any]:
        raw = self.raw.get("sizing")
        kind = raw.get("kind") if isinstance(raw, Mapping) else None
        one = Decimal(1)
        if kind == "fraction" and isinstance(raw, Mapping) and set(raw) == {"kind", "fraction"}:
            return {"kind": kind, "fraction": self.number(
                raw["fraction"], "sizing.fraction", "The part of the equity in a position", above=Decimal(0), high=one)}
        if kind == "risk" and isinstance(raw, Mapping) and set(raw) == {"kind", "risk_percent", "max_fraction"}:
            if exits["stop_loss_percent"] is None:
                self.refuse("risk_sizing_needs_a_stop", "sizing", "Sizing by risk needs a stop loss.")
            return {"kind": kind,
                    "risk_percent": self.number(raw["risk_percent"], "sizing.risk_percent", "The risk per trade",
                                                above=Decimal(0), high=Decimal(100)),
                    "max_fraction": self.number(raw["max_fraction"], "sizing.max_fraction",
                                                "The largest part of the equity in a position", above=Decimal(0), high=one)}
        self.refuse("sizing_invalid", "sizing",
                    "State the position size: a part of the equity, or a risk per trade with a largest part.")
        return {}

    def parse_constraints(self) -> tuple[tuple[str, str, str], ...]:
        raw = self.raw.get("constraints")
        if not isinstance(raw, list):
            self.refuse("missing_input", "constraints", "The list of constraints is missing. Send an empty one for none.")
            return ()
        out = []
        for item in raw:
            if (not isinstance(item, list) or len(item) != 3 or not all(isinstance(part, str) for part in item) or item[1] not in ("<", "<=", ">", ">=")
                    or item[0] not in self.domains or item[2] not in self.domains or item[0] == item[2]):
                self.refuse("constraint_invalid", "constraints", "A constraint compares two different declared parameters.")
                continue
            out.append((item[0], item[1], item[2]))
        return tuple(sorted(set(out)))

    def run(self) -> RuleStrategyV1:
        raw = self.raw
        unknown = sorted(str(key) for key in set(raw) - _KEYS)
        if unknown:
            self.refuse("unknown_field", unknown[0], f"Unknown field: {', '.join(unknown)}.")
        if raw.get("schema") != RULE_STRATEGY_SCHEMA_V1:
            self.refuse("schema_unknown", "schema", f"The schema must be {RULE_STRATEGY_SCHEMA_V1}.")
        name, note = raw.get("name", ""), raw.get("note", "")
        if not isinstance(name, str) or len(name) > 120 or not isinstance(note, str) or len(note) > 2_000:
            self.refuse("text_too_long", "name", "The name can have 120 characters and the note 2,000.")
            name = note = ""
        self.parse_parameters()
        features = self.parse_features()
        rules: dict[str, Any] = {}
        for slot in RULE_SLOTS_V1:
            if slot not in raw:
                self.refuse("missing_input", slot, f"State {slot.replace('_', ' ')}, with null when there is none.")
                rules[slot] = None
            else:
                rules[slot] = None if raw[slot] is None else self.rule(raw[slot], slot)
        exits = self.parse_exits()
        cooldown = self.number(raw.get("cooldown_bars"), "cooldown_bars", "The pause after an exit",
                               low=Decimal(0), high=Decimal(MAX_HOLDING_V1), integer=True)
        sizing = self.parse_sizing(exits)
        constraints = self.parse_constraints()
        if raw.get("long_entry") is None and raw.get("short_entry") is None:
            self.refuse("no_entry", "long_entry", "A strategy needs an entry rule, long or short.")
        for side in ("long", "short"):
            if raw.get(f"{side}_entry") is None and raw.get(f"{side}_exit") is not None:
                self.refuse("exit_without_entry", f"{side}_exit", f"There is a {side} exit but no {side} entry.")
            other = "short" if side == "long" else "long"
            if (raw.get(f"{side}_entry") is not None and raw.get(f"{side}_exit") is None
                    and raw.get(f"{other}_entry") is None and all(value is None for value in exits.values())):
                self.refuse("no_exit", f"{side}_exit", "A position would never be closed. Add an exit rule or an exit.")
        if self.comparisons > MAX_COMPARISONS_V1:
            self.refuse("too_many", "long_entry", f"At most {MAX_COMPARISONS_V1} comparisons are possible.")
        for unused in sorted(set(self.domains) - self.used_parameters):
            self.refuse("parameter_not_used", f"parameters.{unused}",
                        f"The parameter {unused} changes nothing. Each of its values would count as another trial.")
        for unused in sorted(set(self.features) - self.used_features):
            self.refuse("feature_not_used", f"features.{unused}", f"The feature {unused} is not used by any rule.")
        for feature_name, use in self.features.items():
            if use["kind"] == "volatility_ratio" and not self._ordered(use["length"], use["long_length"], constraints):
                self.refuse("lengths_not_ordered", f"features.{feature_name}.long_length",
                            f"The long length of {feature_name} must always be larger than its length.")
        if self.reasons:
            raise RuleStrategyRefused(self.reasons)
        document: dict[str, Any] = {
            "schema": RULE_STRATEGY_SCHEMA_V1, "features": dict(sorted(features.items())), **rules, "exits": exits,
            "cooldown_bars": cooldown, "sizing": sizing,
            "parameters": {key: {"type": self.kinds[key], "values": list(self.domains[key].values)}
                           for key in sorted(self.domains)},
            "constraints": [list(item) for item in constraints],
        }
        space = ParameterSpaceV1.of(*self.domains.values()) if self.domains else None
        return RuleStrategyV1(name=name, note=note, document=document, space=space, constraints=constraints,
                              content_hash=identity_hash_v1(document))

    def _ordered(self, short: Any, long: Any, constraints: tuple[tuple[str, str, str], ...]) -> bool:
        if short is None or long is None:
            return True  # already refused
        pair = (short.removeprefix("$"), long.removeprefix("$"))
        if (pair[0], "<", pair[1]) in constraints or (pair[1], ">", pair[0]) in constraints:
            return True

        def values(text: str) -> list[Decimal]:
            return [Decimal(v) for v in (self.domains[text[1:]].values if text.startswith("$") else (text,))]

        return max(values(short)) < min(values(long))


def parse_rule_strategy_v1(raw: Mapping[str, Any]) -> RuleStrategyV1:
    """Check a specification completely; raises :class:`RuleStrategyRefused` with every reason."""
    if not isinstance(raw, Mapping):
        raise RuleStrategyRefused([PlanReason("specification_invalid", None, "The specification must be an object.")])
    return _Parser(raw).run()


# ---------------------------------------------------------------------------
# Plain words
# ---------------------------------------------------------------------------

_WORDS: Final = {">": "is above", ">=": "is at or above", "<": "is below", "<=": "is at or below",
                 "crosses_above": "crosses above", "crosses_below": "crosses below"}


def describe_rule_v1(document: Mapping[str, Any], rule: Any) -> str:
    """One rule of a canonical document in words, with parameters by name."""

    def operand(raw: Any) -> str:
        if isinstance(raw, dict):
            return f"{operand(raw['of'])} times {raw['times']}"
        use = document["features"].get(raw)
        if use is None:
            return str(raw)
        lengths = ", ".join(str(use[arg]) for arg, _ in FEATURES_V1[use["kind"]].lengths)
        return f"{use['kind']}({lengths})" if lengths else str(use["kind"])

    def words(raw: Any, inner: bool) -> str:
        if "op" in raw:
            return f"{operand(raw['left'])} {_WORDS[raw['op']]} {operand(raw['right'])}"
        if "not" in raw:
            return f"not ({words(raw['not'], False)})"
        key, joint = ("all", " and ") if "all" in raw else ("any", " or ")
        text = joint.join(words(part, True) for part in raw[key])
        return f"({text})" if inner and len(raw[key]) > 1 else text

    return "never" if rule is None else words(rule, False)


__all__ = [
    "BAR_FIELDS_V1",
    "EXIT_KEYS_V1",
    "FEATURES_V1",
    "MAX_LENGTH_V1",
    "NEEDS_OTHER_DATA_V1",
    "OPERATORS_V1",
    "RULE_SLOTS_V1",
    "RULE_STRATEGY_SCHEMA_V1",
    "FeatureKeyV1",
    "FeatureKindV1",
    "OperandV1",
    "ResolvedRuleV1",
    "ResolvedStrategyV1",
    "RuleStrategyRefused",
    "RuleStrategyV1",
    "describe_rule_v1",
    "parse_rule_strategy_v1",
    "rule_identity_v1",
    "variant_hash_v1",
]
