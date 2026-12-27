"""Rules over several markets with one account: rotation, relative strength and pairs, exact in ``Decimal``.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no numpy. A strategy only says which part of the account belongs into which
market. One function, :func:`trade_targets_v1`, turns that into fills, costs and equity, so every kind of strategy and
the simple alternative it is measured against share the same account.

Several markets at once
-----------------------
* Every market states when it was listed (or entered the list of candidates). A bar before that moment is refused, and
  features need bars, so nothing can be ranked or bought before it could have been.
* The panel states how its markets were chosen. A list written today contains the survivors, and results on it are too
  good; no calculation can repair that, so it is carried along as a limitation.
* All markets share one grid of bar times: a clock that never stops, or the sessions of one exchange
  (``session_bars_v1``). A market without a bar at a time has no score there and cannot be traded.

Timing
------
A decision reads the bars up to the close of its slot and is filled at the open of the next one. If a market has no bar
there, its order is missed and that money stays in cash. It is *not* given to another market: at the time of the decision
nobody could know that the bar would be missing. A market whose bars stop is closed at its last close, as in
``rule_strategy_engine_v1``; the window ends the same way.

Money
-----
A target is a part of the equity that is left *after* the cost of reaching all targets, so nothing is borrowed to pay
costs. The absolute parts add up to at most 1 when they are set. Prices move them afterwards, and a short position that
goes wrong grows, so the highest exposure at a close is reported. Costs are the ones of ``rule_strategy_engine_v1`` and
apply to every market alike; the holding cost is charged for every bar on the value at its open.
The account is lost when its worst value within a bar is zero or less. That value takes the low of every long and the
high of every short position together, which may never have happened at one moment: the check errs towards ruin. Markets
whose bars carry their published mark price are judged at the mark, as a venue liquidates (A-7); the others at traded
prices, and the run says which (``liquidation_basis``). No maintenance rate is declared here, so this is the point where
nothing is left, not where a venue would already have liquidated.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any, Final

from .rule_strategy_engine_v1 import (
    BASIS_TRADED_V1,
    DAYS_PER_YEAR_V1,
    EXIT_END,
    EXIT_GAP,
    EXIT_SIGNAL,
    AccountBarV1,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    RuleStrategyEngineError,
    TradeV1,
    feature_line_v1,
    rule_line_v1,
)
from .rule_strategy_v1 import (
    FEATURES_V1,
    MAX_HOLDING_V1,
    MAX_LENGTH_V1,
    RULE_STRATEGY_SCHEMA_V1,
    FeatureKeyV1,
    ResolvedRuleV1,
    RuleStrategyRefused,
    parse_rule_strategy_v1,
    rule_identity_v1,
)
from .session_bars_v1 import SESSION_LIMITATIONS_V1, SessionCalendarV1
from .strategy_lab_study_v1 import identity_hash_v1
from .trade_planner_v1 import PlanReason, read_number

MULTI_MARKET_SCHEMA_V1: Final = "multi-market-strategy-v1"
MULTI_MARKET_ENGINE_VERSION_V1: Final = "multi-market-engine-v2"  # v2: ruin read at the mark price where bars carry one (A-7)
CHOSEN_AS_KNOWN_THEN: Final = "AS_KNOWN_THEN"
CHOSEN_LATER: Final = "CHOSEN_LATER"
MAX_MARKETS_V1: Final = 200

_PRECISION: Final = 50
_MONEY: Final = Decimal("1E-12")  # NUMERIC(30, 12)
_ZERO, _ONE = Decimal(0), Decimal(1)
_SECOND: Final = timedelta(seconds=1)
_ROUNDING: Final = Decimal("1E-30")
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_NAME: Final = re.compile(r"[^\s\x00-\x1f\x7f](?:[^\x00-\x1f\x7f]{0,118}[^\s\x00-\x1f\x7f])?")

LIMITATIONS_V1: Final[tuple[str, ...]] = (
    "Past prices only. A good past result can be luck, above all after several versions were tried.",
    "Orders are assumed to fill completely at the open. Market impact is not modelled.",
    "Every market has the same costs, and the holding cost is one flat rate. Small markets cost more in reality.",
    "Positions are not rounded to a lot size. Margin calls on short positions are not modelled.",
)
_ROUND_THE_CLOCK: Final = "All markets must trade around the clock on the same bars. Shares need the sessions of their exchange."
SURVIVORS_V1: Final = (
    "The markets were chosen later. Markets that failed or were delisted are missing, so the result is too good.")


# ---------------------------------------------------------------------------
# Markets
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MarketV1:
    """``listed_at``: the first moment at which this market could be traded and was known as a candidate."""

    name: str
    bars: BarSeriesV1 = field(repr=False)
    listed_at: datetime


@dataclass(frozen=True, slots=True)
class MarketPanelV1:
    """Markets in the order of their names. ``at[m][s]`` is the index of market ``m``'s bar in slot ``s``, if it has one."""

    markets: tuple[MarketV1, ...]
    chosen: str
    slots: tuple[datetime, ...] = field(repr=False)  # opening times
    closes: tuple[datetime, ...] = field(repr=False)
    places: tuple[int, ...] = field(repr=False)  # the number of every slot on the clock or the calendar; a hole leaves some out
    at: tuple[tuple[int | None, ...], ...] = field(repr=False)
    paid_for: tuple[timedelta, ...] = field(repr=False)  # how long a position held through a slot costs money
    bars_per_year: Decimal
    calendar: SessionCalendarV1 | None = field(repr=False)

    @property
    def size(self) -> int:
        return len(self.slots)

    @property
    def limitations(self) -> tuple[str, ...]:
        kind = (_ROUND_THE_CLOCK,) if self.calendar is None else SESSION_LIMITATIONS_V1
        return (*LIMITATIONS_V1, *kind, *((SURVIVORS_V1,) if self.chosen == CHOSEN_LATER else ()))

    def follows(self, slot: int) -> bool:
        """Whether the next slot comes right after this one."""
        return slot + 1 < self.size and self.places[slot + 1] == self.places[slot] + 1

    def next_bar(self, market: int, slot: int) -> int | None:
        """The market's bar in the next slot, when it follows this slot's bar without a hole."""
        now = self.at[market][slot]
        return None if now is None or not self.follows(slot) else self.at[market][slot + 1]


def market_panel_v1(markets: Sequence[MarketV1], *, chosen: str, calendar: SessionCalendarV1 | None = None) -> MarketPanelV1:
    """Markets on one grid. Without a ``calendar`` they trade around the clock, on bars of one length."""
    if chosen not in (CHOSEN_AS_KNOWN_THEN, CHOSEN_LATER):
        raise RuleStrategyEngineError("say_how_the_markets_were_chosen")
    if not 2 <= len(markets) <= MAX_MARKETS_V1:
        raise RuleStrategyEngineError("number_of_markets_out_of_range")
    if any(not isinstance(item.name, str) or not _NAME.fullmatch(item.name) for item in markets):
        raise RuleStrategyEngineError("market_name_invalid")
    if len({" ".join(item.name.split()).casefold() for item in markets}) != len(markets):
        raise RuleStrategyEngineError("market_named_twice")
    ordered = tuple(sorted(markets, key=lambda item: item.name))
    step = ordered[0].bars.close_at[0] - ordered[0].bars.open_at[0]
    phase = (ordered[0].bars.open_at[0] - _EPOCH) % step
    for item in ordered:
        if not isinstance(item.listed_at, datetime) or item.listed_at.tzinfo is None:
            raise RuleStrategyEngineError("listing_time_must_be_timezone_aware")
        if item.bars.open_at[0] < item.listed_at:
            raise RuleStrategyEngineError(f"bars_before_the_listing:{item.name}")
        times = zip(item.bars.open_at, item.bars.close_at, strict=True)
        if (any(closed - opened != step or (opened - _EPOCH) % step != phase for opened, closed in times) if calendar is None
                else not set(times) <= set(calendar.sessions)):
            raise RuleStrategyEngineError(f"markets_do_not_share_their_bar_times:{item.name}")
    slots = tuple(sorted({at for item in ordered for at in item.bars.open_at}))
    places = [{at: index for index, at in enumerate(item.bars.open_at)} for item in ordered]
    at = tuple(tuple(place.get(at) for at in slots) for place in places)
    if calendar is None:
        return MarketPanelV1(ordered, chosen, slots, tuple(opened + step for opened in slots), tuple((opened - _EPOCH) // step for opened in slots),
                             at, (step,) * len(slots), Decimal(DAYS_PER_YEAR_V1 * 86_400) / (step // _SECOND), None)
    numbers = {opened: number for number, (opened, _) in enumerate(calendar.sessions)}
    numbered = tuple(numbers[opened] for opened in slots)
    # A position is paid for until the next session opens, so nights and weekends cost money too.
    until = [opened for opened, _ in calendar.sessions[1:]] + [calendar.sessions[-1][1]]
    return MarketPanelV1(ordered, chosen, slots, tuple(calendar.sessions[number][1] for number in numbered), numbered, at,
                         tuple(until[number] - opened for number, opened in zip(numbered, slots, strict=True)), calendar.bars_per_year, calendar)


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SideV1:
    """One side of a rotation: hold ``count`` markets, and let a held one go only when it ranks below ``keep``."""

    count: int
    keep: int
    only_if: ResolvedRuleV1 | None


@dataclass(frozen=True, slots=True)
class RotationV1:
    score: FeatureKeyV1
    prefer_highest: bool
    features: tuple[FeatureKeyV1, ...]
    long: SideV1 | None
    short: SideV1 | None
    volatility_length: int | None  # None: equal parts
    invested: Decimal
    every_bars: int
    offset_bars: int
    minimum_markets: int


@dataclass(frozen=True, slots=True)
class PairV1:
    length: int
    enter_at: Decimal
    leave_at: Decimal
    give_up_at: Decimal | None
    max_holding_bars: int | None
    invested: Decimal


@dataclass(frozen=True, slots=True)
class MultiMarketStrategyV1:
    name: str
    note: str
    document: Mapping[str, Any] = field(repr=False)  # canonical, without name and note
    plan: RotationV1 | PairV1
    content_hash: str

    @property
    def rules_hash(self) -> str:
        """What this strategy holds and when, whatever its features are called and however much of the account it uses."""
        plan = self.plan
        if isinstance(plan, PairV1):
            return identity_hash_v1({"pair": [plan.length, _text(plan.enter_at), _text(plan.leave_at), _text(plan.give_up_at), plan.max_holding_bars]})
        sides = [None if side is None else [side.count, side.keep, rule_identity_v1(side.only_if)] for side in (plan.long, plan.short)]
        return identity_hash_v1({"rotation": [
            [plan.score[0], list(plan.score[1])], plan.prefer_highest, *sides, plan.volatility_length, plan.every_bars, plan.offset_bars,
            plan.minimum_markets]})


_COMMON: Final = frozenset({"schema", "name", "note", "kind", "invested"})
_ROTATION: Final = _COMMON | {"features", "score", "long", "short", "weighting", "rebalance", "minimum_markets"}
_PAIR: Final = _COMMON | {"length", "enter_at", "leave_at", "give_up_at", "max_holding_bars"}


def _text(value: Decimal | int | None) -> str | None:
    return None if value is None else format(Decimal(value).normalize(), "f")


class ReaderV1:
    def __init__(self) -> None:
        self.reasons: list[PlanReason] = []

    def refuse(self, code: str, where: str, message: str) -> None:
        self.reasons.append(PlanReason(code, where, message))

    def number(self, raw: object, where: str, label: str, *, low: Decimal | int, high: Decimal | int,
               whole: bool = False) -> Decimal:
        """A number within ``[low, high]``; after a refusal ``low``, which is never used."""
        value = read_number(raw, where, label, "signed", self.reasons)
        if value is None:
            return Decimal(low)
        if whole and value != value.to_integral_value():
            self.refuse("whole_number_required", where, f"{label} must be a whole number.")
        elif not low <= value <= high:
            self.refuse("out_of_range", where, f"{label} must be at least {low} and at most {high}.")
        else:
            return value
        return Decimal(low)

    def whole(self, raw: object, where: str, label: str, *, low: int, high: int) -> int:
        return int(self.number(raw, where, label, low=low, high=high, whole=True))

    def table(self, raw: object, where: str, keys: set[str]) -> Mapping[str, Any]:
        if isinstance(raw, Mapping) and set(raw) == keys:
            return raw
        self.refuse("missing_input", where, f"{where} needs exactly: {', '.join(sorted(keys))}.")
        return dict.fromkeys(keys)

    def stop(self) -> None:
        if self.reasons:
            raise RuleStrategyRefused(self.reasons)


def parse_multi_market_strategy_v1(raw: Mapping[str, Any]) -> MultiMarketStrategyV1:
    """Check a declaration completely; raises :class:`RuleStrategyRefused` with the reasons.

    ``kind`` "rotation" ranks all markets by one feature every ``rebalance.every_bars`` bars. ``long`` and ``short`` are
    ``{"count", "keep", "only_if"}`` or ``None``. A chosen market whose ``only_if`` rule is not true stays in cash.
    ``kind`` "pair" trades the price ratio of exactly two markets back to its mean, with half the money on each side.
    Every choice must be stated, with ``None`` for one that is not used; nothing is assumed.
    """
    read = ReaderV1()
    if not isinstance(raw, Mapping) or raw.get("schema") != MULTI_MARKET_SCHEMA_V1 or raw.get("kind") not in ("rotation", "pair"):
        read.refuse("schema_unknown", "schema", f"The schema must be {MULTI_MARKET_SCHEMA_V1} and the kind rotation or pair.")
        read.stop()
    keys = _ROTATION if raw["kind"] == "rotation" else _PAIR
    if set(raw) != keys:
        read.refuse("fields_do_not_match", "schema", "Missing or unknown: " + ", ".join(sorted(map(str, set(raw) ^ keys))) + ".")
        read.stop()
    name, note = raw["name"], raw["note"]
    if not isinstance(name, str) or len(name) > 120 or not isinstance(note, str) or len(note) > 2_000:
        read.refuse("text_too_long", "name", "The name can have 120 characters and the note 2,000.")
    invested = read.number(raw["invested"], "invested", "The invested part of the account", low=Decimal("0.01"), high=1)
    plan, document = (_rotation if raw["kind"] == "rotation" else _pair)(read, raw, invested)
    read.stop()
    document = {"schema": MULTI_MARKET_SCHEMA_V1, "kind": raw["kind"], "invested": _text(invested), **document}
    return MultiMarketStrategyV1(name, note, document, plan, identity_hash_v1(document))


def _rotation(read: ReaderV1, raw: Mapping[str, Any], invested: Decimal) -> tuple[RotationV1, dict[str, Any]]:
    score = read.table(raw["score"], "score", {"feature", "prefer"})
    if score["prefer"] not in ("highest", "lowest"):
        read.refuse("choice_unknown", "score.prefer", "Say whether the highest or the lowest score is preferred.")
    sides: dict[str, tuple[int, int, Any]] = {}
    for side in ("long", "short"):
        if raw[side] is not None:
            item = read.table(raw[side], side, {"count", "keep", "only_if"})
            count = read.whole(item["count"], f"{side}.count", "The number of markets", low=1, high=MAX_MARKETS_V1)
            keep = read.whole(item["keep"], f"{side}.keep", "The rank down to which a market is kept", low=1, high=MAX_MARKETS_V1)
            if keep < count:
                read.refuse("out_of_range", f"{side}.keep", "The rank to keep must not be smaller than the number of markets.")
            sides[side] = (count, keep, item["only_if"])
    if not sides:
        read.refuse("no_entry", "long", "A rotation needs a long side, a short side or both.")
    weighting = raw["weighting"]
    length = None
    if isinstance(weighting, Mapping) and weighting.get("kind") == "inverse_volatility":
        weighting = read.table(weighting, "weighting", {"kind", "length"})
        length = read.whole(weighting["length"], "weighting.length", "The volatility length", low=2, high=MAX_LENGTH_V1)
    elif weighting != {"kind": "equal"}:
        read.refuse("choice_unknown", "weighting", "The weighting is equal, or inverse_volatility with a length.")
    rebalance = read.table(raw["rebalance"], "rebalance", {"every_bars", "offset_bars"})
    every = read.whole(rebalance["every_bars"], "rebalance.every_bars", "The bars between two decisions", low=1, high=MAX_HOLDING_V1)
    offset = read.whole(rebalance["offset_bars"], "rebalance.offset_bars", "The bar of the first decision", low=0, high=every - 1)
    minimum = read.whole(raw["minimum_markets"], "minimum_markets", "The smallest number of ranked markets", low=2, high=MAX_MARKETS_V1)
    if minimum < sum(keep for _, keep, _ in sides.values()):
        read.refuse("out_of_range", "minimum_markets",
                    "The smallest number of ranked markets must cover the ranks to keep on both sides, or a market could be on both.")
    read.stop()

    # The score and the rules go through the parser of single-market strategies: same features, same words, same refusals.
    given = {side: item[2] for side, item in sides.items() if item[2] is not None}
    ranked = {"left": score["feature"], "op": ">", "right": "0"}
    try:
        checked = parse_rule_strategy_v1({
            "schema": RULE_STRATEGY_SCHEMA_V1, "name": "", "note": "", "features": raw["features"],
            "long_entry": {"all": [ranked, *given.values()]}, "long_exit": None, "short_entry": None, "short_exit": None,
            "exits": {"stop_loss_percent": None, "take_profit_percent": None, "trailing_stop_percent": None,
                      "max_holding_bars": "1"},
            "cooldown_bars": "0", "sizing": {"kind": "fraction", "fraction": "1"}, "parameters": {}, "constraints": []})
    except RuleStrategyRefused as refused:
        places = {f"long_entry.{i}": name for i, name in enumerate(("score.feature", *(f"{side}.only_if" for side in given)))}
        raise RuleStrategyRefused([PlanReason(reason.code, places.get(".".join((reason.field or "").split(".")[:2]), reason.field),
                                              reason.message) for reason in refused.reasons]) from refused
    resolved = checked.resolve({})
    assert resolved.long_entry is not None  # nosec B101 - it was written above
    first, *rules = resolved.long_entry[1]
    feature = first[2].feature
    if feature is None or FEATURES_V1[feature[0]].unit == "price" or FEATURES_V1[feature[0]].group == "calendar":
        read.refuse("score_not_comparable", "score.feature",
                    "Markets can be ranked by a declared feature without a price scale, such as return_percent.")
        read.stop()
    assert feature is not None  # nosec B101 - refused above
    gates = dict(zip(given, rules, strict=True))
    words = dict(zip(given, checked.document["long_entry"]["all"][1:], strict=True))
    built = {side: SideV1(count, keep, gates.get(side)) for side, (count, keep, _) in sides.items()}
    document = {
        "features": checked.document["features"], "score": dict(score),
        **{side: None if side not in sides else {"count": str(sides[side][0]), "keep": str(sides[side][1]), "only_if": words.get(side)}
           for side in ("long", "short")},
        "weighting": {"kind": "equal"} if length is None else {"kind": "inverse_volatility", "length": str(length)},
        "rebalance": {"every_bars": str(every), "offset_bars": str(offset)}, "minimum_markets": str(minimum)}
    return RotationV1(feature, score["prefer"] == "highest", resolved.features(), built.get("long"), built.get("short"), length,
                      invested, every, offset, minimum), document


def _pair(read: ReaderV1, raw: Mapping[str, Any], invested: Decimal) -> tuple[PairV1, dict[str, Any]]:
    smallest, largest = Decimal("0.01"), Decimal(100)
    length = read.whole(raw["length"], "length", "The length of the mean", low=2, high=MAX_LENGTH_V1)
    enter = read.number(raw["enter_at"], "enter_at", "The distance to enter at", low=smallest, high=largest)
    leave = read.number(raw["leave_at"], "leave_at", "The distance to leave at", low=0, high=largest)
    give_up = None if raw["give_up_at"] is None else read.number(
        raw["give_up_at"], "give_up_at", "The distance to give up at", low=smallest, high=largest)
    holding = None if raw["max_holding_bars"] is None else read.whole(
        raw["max_holding_bars"], "max_holding_bars", "The longest holding time", low=1, high=MAX_HOLDING_V1)
    if leave >= enter or (give_up is not None and give_up <= enter):
        read.refuse("distances_not_ordered", "enter_at", "The distances must grow from leaving to entering to giving up.")
    plan = PairV1(length, enter, leave, give_up, holding, invested)
    return plan, {"length": str(length), "enter_at": _text(enter), "leave_at": _text(leave), "give_up_at": _text(give_up),
                  "max_holding_bars": _text(holding)}


# ---------------------------------------------------------------------------
# Decisions: slot -> market -> part of the equity (negative for a short position). No entry means: change nothing.
# ---------------------------------------------------------------------------

TargetsV1 = Mapping[int, Mapping[int, Decimal]]


def _window(panel: MarketPanelV1, start: int, stop: int | None) -> int:
    end = panel.size if stop is None else stop
    if not 0 <= start < end <= panel.size or end - start < 2:
        raise RuleStrategyEngineError("window_outside_the_bars")
    return end


def _rebalance_slots(panel: MarketPanelV1, start: int, end: int, every: int, offset: int) -> list[int]:
    """Counted on the clock or the calendar from the start of the window, so a hole does not move the later decisions."""
    return [slot for slot in range(start, end - 1) if (panel.places[slot] - panel.places[start]) % every == offset]


#: Feature and rule lines by market, kept between calls on the *same* panel.
LinesV1 = dict[tuple[int, Any], Any]


def decide_v1(panel: MarketPanelV1, strategy: MultiMarketStrategyV1, *, start: int = 0, stop: int | None = None,
              lines: LinesV1 | None = None, swap: Sequence[int] | None = None) -> TargetsV1:
    """What the strategy wants at the close of every slot of the window at which it wants something new.

    ``swap`` is for ``multi_market_luck_v1`` only: market ``m`` is ranked with the score of market ``swap[m]``.
    """
    end = _window(panel, start, stop)
    if swap is not None and (sorted(swap) != list(range(len(panel.markets))) or not isinstance(strategy.plan, RotationV1)):
        raise RuleStrategyEngineError("only_the_scores_of_a_rotation_can_be_swapped")
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        if isinstance(strategy.plan, RotationV1):
            return _decide_rotation(panel, strategy.plan, start, end, {} if lines is None else lines, swap)
        return _decide_pair(panel, strategy.plan, start, end)


def _swapped(scores: Mapping[int, Decimal], swap: Sequence[int]) -> dict[int, Decimal]:
    """Hand the scores on along ``swap``, passing over markets without one: again every score is used exactly once."""
    out = {}
    for market in scores:
        other = swap[market]
        while other not in scores:
            other = swap[other]
        out[market] = scores[other]
    return out


def _decide_rotation(panel: MarketPanelV1, plan: RotationV1, start: int, end: int, kept_lines: LinesV1,
                     swap: Sequence[int] | None) -> TargetsV1:
    def line(market: int, key: FeatureKeyV1) -> list[Decimal | None]:
        if (market, key) not in kept_lines:
            kept_lines[market, key] = feature_line_v1(panel.markets[market].bars, key)
        found: list[Decimal | None] = kept_lines[market, key]
        return found

    def rule(market: int, asked: ResolvedRuleV1) -> list[bool | None]:
        if (market, asked) not in kept_lines:
            kept_lines[market, asked] = rule_line_v1(panel.markets[market].bars, asked, {key: line(market, key) for key in plan.features})
        found: list[bool | None] = kept_lines[market, asked]
        return found

    volatility = None if plan.volatility_length is None else ("volatility_percent", (plan.volatility_length,))
    markets = range(len(panel.markets))
    score_lines = [line(m, plan.score) for m in markets]
    volatility_lines = None if volatility is None else [line(m, volatility) for m in markets]
    sides = [(sign, side, None if side.only_if is None else [rule(m, side.only_if) for m in markets])
             for sign, side in ((1, plan.long), (-1, plan.short)) if side is not None]
    places = sum(side.count for _, side, _ in sides)
    before: dict[int, list[int]] = {1: [], -1: []}
    out: dict[int, dict[int, Decimal]] = {}
    for slot in _rebalance_slots(panel, start, end, plan.every_bars, plan.offset_bars):
        scores: dict[int, Decimal] = {}
        parts: dict[int, Decimal] = {}  # the size of a market relative to the others on its side
        for market in markets:
            bar = panel.at[market][slot]
            score = None if bar is None else score_lines[market][bar]
            deviation = _ONE if volatility_lines is None or bar is None else volatility_lines[market][bar]
            if score is not None and deviation:
                scores[market], parts[market] = score, 1 / deviation
        if swap is not None:
            scores = _swapped(scores, swap)
        best = sorted(scores, key=lambda m: (-scores[m] if plan.prefer_highest else scores[m], m))
        out[slot] = {}
        if len(best) < plan.minimum_markets:
            before = {1: [], -1: []}
            continue
        for sign, side, gate in sides:
            ranks = best if sign > 0 else best[::-1]
            kept = [m for m in ranks[:side.keep] if m in before[sign]]
            picks = (kept + [m for m in ranks if m not in kept])[:side.count]
            before[sign] = picks
            total = sum(parts[m] for m in picks)
            for m in picks:
                bar = panel.at[m][slot]
                if gate is None or (bar is not None and gate[m][bar] is True):
                    out[slot][m] = sign * plan.invested * side.count / places * parts[m] / total
    return out


def _decide_pair(panel: MarketPanelV1, plan: PairV1, start: int, end: int) -> TargetsV1:
    if len(panel.markets) != 2:
        raise RuleStrategyEngineError("a_pair_needs_exactly_two_markets")
    one, two = (item.bars for item in panel.markets)
    both = [(s, one.close[a] / two.close[b]) for s, (a, b) in enumerate(zip(*panel.at, strict=True)) if a is not None and b is not None]
    distance: dict[int, Decimal | None] = {}
    if both:
        found, ratios = zip(*both, strict=True)
        starts = [0]
        for index in range(1, len(found)):
            starts.append(starts[-1] if panel.places[found[index]] == panel.places[found[index - 1]] + 1 else index)
        ratio = BarSeriesV1(tuple(panel.slots[s] for s in found), tuple(panel.closes[s] for s in found), ratios, ratios, ratios, ratios,
                            (_ZERO,) * len(found), tuple(starts), panel.bars_per_year)
        distance = dict(zip(found, feature_line_v1(ratio, ("zscore", (plan.length,))), strict=True))
    half = plan.invested / 2
    side = entered = 0  # side 1: the ratio is high, so the first market is sold and the second one bought
    waiting = False  # after giving up, until the ratio has come back once
    out: dict[int, dict[int, Decimal]] = {}
    for slot in range(start, end - 1):
        z, old = distance.get(slot), side
        if z is None:
            side = 0
        else:
            if abs(z) <= plan.leave_at:
                waiting = False
            if side and side * z <= plan.leave_at:
                side = 0
            elif side and ((plan.give_up_at is not None and side * z >= plan.give_up_at)
                           or (plan.max_holding_bars is not None and slot - entered >= plan.max_holding_bars)):
                side, waiting = 0, True
            if not side and not waiting and abs(z) >= plan.enter_at and (plan.give_up_at is None or abs(z) < plan.give_up_at):
                side, entered = (1 if z > 0 else -1), slot
        if side != old:
            out[slot] = {0: -side * half, 1: side * half} if side else {}
    return out


def equal_parts_v1(panel: MarketPanelV1, *, every_bars: int, offset_bars: int, start: int = 0,
                   stop: int | None = None) -> TargetsV1:
    """The simple alternative: the same part in every market that has a bar, set again on the same schedule."""
    if every_bars < 1 or not 0 <= offset_bars < every_bars:
        raise RuleStrategyEngineError("schedule_invalid")
    out = {}
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        for slot in _rebalance_slots(panel, start, _window(panel, start, stop), every_bars, offset_bars):
            there = [m for m, line in enumerate(panel.at) if line[slot] is not None]
            out[slot] = {m: _ONE / len(there) for m in there}
    return out


# ---------------------------------------------------------------------------
# The account
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MultiMarketRunV1:
    """``account`` can be read by every measure of ``rule_strategy_engine_v1``; ``held`` counts the markets held.

    A trade lasts from the first unit to the last one of a market. Its prices are averages when it was changed on the way.
    """

    account: RuleRunV1
    markets: tuple[str, ...]  # the market of every trade
    orders: int
    missed_orders: int
    closed_at_holes: int
    highest_exposure: Decimal  # long and short values together, as a part of the equity at a close
    limitations: tuple[str, ...]

    def net_by_market(self) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for name, trade in zip(self.markets, self.account.trades, strict=True):
            out[name] = out.get(name, _ZERO) + trade.net
        return dict(sorted(out.items()))


@dataclass(slots=True)
class _Holding:
    side: int
    opened_slot: int
    quantity: Decimal = _ZERO  # negative for a short position
    added: Decimal = _ZERO  # units and money of every order that made the position larger
    added_value: Decimal = _ZERO
    reduced_value: Decimal = _ZERO
    cost: Decimal = _ZERO
    carry: Decimal = _ZERO
    basis: Decimal = _ZERO  # what the units that are held now were bought or sold for


def _equity_after_costs(equity: Decimal, rate: Decimal, orders: Sequence[tuple[Decimal, Decimal]]) -> Decimal:
    """``x`` with ``x + rate * sum(|part * x - value|) = equity`` for ``(part, value now)``; negative if none is left.

    The left side grows with ``x`` and is straight between the points where an order changes its direction.
    """
    def spent(x: Decimal) -> Decimal:
        return x + rate * sum((abs(part * x - value) for part, value in orders), _ZERO)

    turns = sorted({value / part for part, value in orders if part and value / part > 0})
    below = max((x for x in turns if spent(x) <= equity), default=_ZERO)
    above = min((x for x in turns if x > below), default=below + 1)
    middle = (below + above) / 2
    slope = 1 + rate * sum((part if part * middle > value else -part for part, value in orders), _ZERO)
    return below + (equity - spent(below)) / slope


def trade_targets_v1(panel: MarketPanelV1, targets: TargetsV1, costs: CostAssumptionsV1, *, capital: Decimal,
                     identity: str, start: int = 0, stop: int | None = None,
                     book: list[AccountBarV1] | None = None) -> MultiMarketRunV1:
    """Trade ``targets`` over the slots ``[start, stop)`` with one account, flat at the beginning.

    ``book`` receives the account during every slot, with the worst (and the best) prices of all markets taken together.
    """
    end = _window(panel, start, stop)
    if not isinstance(capital, Decimal) or not capital.is_finite() or capital <= 0:
        raise RuleStrategyEngineError("capital_must_be_a_positive_decimal")
    if costs.per_side >= 1:
        raise RuleStrategyEngineError("costs_eat_the_whole_order")
    for slot, parts in targets.items():
        if not start <= slot < end or any(not 0 <= m < len(panel.markets) for m in parts):
            raise RuleStrategyEngineError("target_outside_the_panel")
        if sum((abs(part) for part in parts.values()), _ZERO) > 1 + _ROUNDING:
            raise RuleStrategyEngineError("targets_need_borrowed_money")
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        return _Account(panel, costs, capital).run(targets, identity, start, end, book)


class _Account:
    def __init__(self, panel: MarketPanelV1, costs: CostAssumptionsV1, capital: Decimal) -> None:
        self.panel, self.costs, self.rate = panel, costs, costs.per_side
        self.cash = self.capital = capital
        self.holdings: dict[int, _Holding] = {}
        self.trades: list[TradeV1] = []
        self.names: list[str] = []
        self.orders = self.entries = self.missed = self.holes = 0
        self.turnover = _ZERO

    def value(self, slot: int, prices: str, short_prices: str | None = None) -> Decimal:
        """Cash and positions at one price of every bar, or at another one for the short positions."""
        total = self.cash
        for m, item in self.holdings.items():
            total += item.quantity * self.price(m, slot, prices if short_prices is None or item.side > 0 else short_prices)
        return total

    def at_marks(self, slot: int) -> Decimal:
        """The account at the worst mark of every bar: lows of long and highs of short positions, as the venue liquidates.

        A market whose bars carry no published mark is read at its traded prices (``liquidation_basis``).
        """
        total = self.cash
        for m, item in self.holdings.items():
            bars, bar = self.panel.markets[m].bars, self.panel.at[m][slot]
            assert bar is not None  # nosec B101 - a position is closed before a slot without a bar
            if bars.marks is None:
                total += item.quantity * (bars.low if item.side > 0 else bars.high)[bar]
            else:
                total += item.quantity * bars.marks[bar][2 if item.side > 0 else 1]
        return total

    def price(self, market: int, slot: int, which: str) -> Decimal:
        bar = self.panel.at[market][slot]
        assert bar is not None  # nosec B101 - a position is closed before a slot without a bar
        price: Decimal = getattr(self.panel.markets[market].bars, which)[bar]
        return price

    def order(self, market: int, slot: int, quantity: Decimal, price: Decimal, at: datetime, reason: str) -> None:
        """Change a position to ``quantity``. A change of side is two orders: one out, one in."""
        now = self.holdings.get(market)
        held = _ZERO if now is None else now.quantity
        if held and quantity * held < 0:
            self.order(market, slot, _ZERO, price, at, reason)
            now, held = None, _ZERO
        change = quantity - held
        if not change:
            return
        if now is None:
            now = self.holdings[market] = _Holding(1 if change > 0 else -1, slot)
        value = abs(change) * price
        self.cash -= change * price + value * self.rate
        self.turnover += value
        self.orders += 1
        now.cost += value * self.rate
        now.basis = now.basis + value if change * now.side > 0 else now.basis * quantity / held
        now.quantity = quantity
        if change * now.side > 0:
            self.entries += 1
            now.added += abs(change)
            now.added_value += value
        else:
            now.reduced_value += value
        if quantity:
            return
        del self.holdings[market]
        gross = now.side * (now.reduced_value - now.added_value)
        self.names.append(self.panel.markets[market].name)
        self.trades.append(TradeV1(
            direction=now.side, opened_at=self.panel.slots[now.opened_slot], closed_at=at, entry_price=now.added_value / now.added,
            exit_price=now.reduced_value / now.added, quantity=now.added.quantize(_MONEY), gross=gross.quantize(_MONEY),
            trading_cost=now.cost.quantize(_MONEY), carry=now.carry.quantize(_MONEY),
            net=(gross - now.cost - now.carry).quantize(_MONEY),
            bars_held=slot - now.opened_slot + 1, exit_reason=reason))

    def rebalance(self, slot: int, parts: Mapping[int, Decimal]) -> bool:
        """Fill the targets of the slot before at this open; ``False`` when the account does not survive it."""
        wanted = {m: part for m, part in parts.items() if part}
        reachable = {m: part for m, part in wanted.items() if self.panel.next_bar(m, slot - 1) is not None}
        self.missed += len(wanted) - len(reachable)
        prices = {m: self.price(m, slot, "open") for m in sorted({*reachable, *self.holdings})}
        values = {m: self.holdings[m].quantity * price if m in self.holdings else _ZERO for m, price in prices.items()}
        left = _equity_after_costs(self.cash + sum(values.values(), _ZERO), self.rate,
                                   [(reachable.get(m, _ZERO), values[m]) for m in prices])
        if left <= 0:
            return False
        for m, price in prices.items():
            self.order(m, slot, reachable.get(m, _ZERO) * left / price, price, self.panel.slots[slot], EXIT_SIGNAL)
        return True

    def run(self, targets: TargetsV1, identity: str, start: int, end: int,
            book: list[AccountBarV1] | None) -> MultiMarketRunV1:
        panel, year = self.panel, Decimal(DAYS_PER_YEAR_V1 * 86_400)
        equity: list[Decimal] = []
        held: list[int] = []
        exposure = _ZERO
        ruined = False
        for slot in range(start, end):
            bar_part = Decimal(panel.paid_for[slot] // _SECOND) / year
            entries, lowest, highest, value = self.entries, _ZERO, _ZERO, _ZERO
            if slot > start and slot - 1 in targets:
                ruined = not self.rebalance(slot, targets[slot - 1])
            held.append(len(self.holdings))
            for m, item in self.holdings.items():
                carry = abs(item.quantity) * self.price(m, slot, "open") * self.costs.carry(item.side) * bar_part
                item.carry += carry
                self.cash -= carry
            ruined = ruined or (bool(self.holdings) and self.at_marks(slot) <= 0)
            if not ruined:
                closed, last = panel.closes[slot], slot + 1 == end
                marked = self.value(slot, "close")
                value = sum((abs(item.quantity) * self.price(m, slot, "close") for m, item in self.holdings.items()), _ZERO)
                exposure = max(exposure, value / marked)
                if book is not None:
                    lowest, highest = self.value(slot, "low", "high"), self.value(slot, "high", "low")
                for m in sorted(self.holdings):
                    if last or panel.next_bar(m, slot) is None:
                        self.holes += not last
                        self.order(m, slot, _ZERO, self.price(m, slot, "close"), closed, EXIT_END if last else EXIT_GAP)
                marked = self.value(slot, "close")
                ruined = marked <= 0
            equity.append(_ZERO if ruined else marked.quantize(_MONEY))
            if book is not None:
                balance = self.cash + sum((item.side * item.basis for item in self.holdings.values()), _ZERO)
                opened = panel.slots[slot]
                book.append(AccountBarV1(opened, panel.closes[slot], _ZERO if ruined else min(lowest, marked), max(highest, equity[-1]),
                                         equity[-1], _ZERO if ruined else balance, value, self.entries != entries))
            if ruined:
                break
        account = RuleRunV1(
            variant_hash=identity, capital=self.capital, times=panel.closes[start:start + len(equity)],
            equity=tuple(equity), held=tuple(held), trades=tuple(self.trades), ambiguous_bars=0, conflicting_entries=0, ruined=ruined,
            turnover=self.turnover.quantize(_MONEY), bars_per_year=panel.bars_per_year, started_at=panel.slots[start],
            liquidation_basis=_basis(panel))
        return MultiMarketRunV1(account, tuple(self.names), self.orders, self.missed, self.holes, exposure.quantize(_MONEY),
                                panel.limitations)


def _basis(panel: MarketPanelV1) -> str:
    sources = {item.bars.mark_source or BASIS_TRADED_V1 for item in panel.markets}
    return sources.pop() if len(sources) == 1 else "MIXED"


def run_multi_market_v1(panel: MarketPanelV1, strategy: MultiMarketStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
                        start: int = 0, stop: int | None = None, lines: LinesV1 | None = None,
                        book: list[AccountBarV1] | None = None) -> MultiMarketRunV1:
    """Decide and trade. Slots before ``start`` warm the features up; no result depends on a slot at or after ``stop``."""
    return trade_targets_v1(panel, decide_v1(panel, strategy, start=start, stop=stop, lines=lines), costs, capital=capital,
                            identity=strategy.content_hash, start=start, stop=stop, book=book)


__all__ = [
    "CHOSEN_AS_KNOWN_THEN",
    "CHOSEN_LATER",
    "LIMITATIONS_V1",
    "MULTI_MARKET_ENGINE_VERSION_V1",
    "MULTI_MARKET_SCHEMA_V1",
    "SURVIVORS_V1",
    "LinesV1",
    "MarketPanelV1",
    "MarketV1",
    "MultiMarketRunV1",
    "MultiMarketStrategyV1",
    "PairV1",
    "RotationV1",
    "SideV1",
    "decide_v1",
    "equal_parts_v1",
    "market_panel_v1",
    "parse_multi_market_strategy_v1",
    "run_multi_market_v1",
    "trade_targets_v1",
]
