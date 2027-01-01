"""What a large research campaign is (A-6.1): its declaration, its identity and how many evaluations it asks for.

``RESEARCH_ONLY``. A declaration is one JSON object. The command line and the terminal build the same :class:`PlanV1` from it,
so they give it the same identity. Nothing is evaluated here; ``campaign_runner_v1`` does that.

A campaign runs on invented markets or on the recorded history of a connected folder (``campaign_data_v1``), never on both:
the two are different evidence. The protection of reserved time is decided there, before any price is read.

Declaration
-----------
``datasets``     ``{"market", "timeframe", "source", "window": {"start", "stop"}}``; ``source`` is ``{"kind": "synthetic", "seed",
                 "bars", "persistence"}`` or ``{"kind": "binance-vision-um"}``. The window is declared in UTC; the bars before it
                 serve as warm-up only.
``strategies``   ``{"library": {"signals", "conditions", "exits", "directions"}}`` (parts of ``alpha_hypotheses_v1``: entry signal,
                 filter and way out) or ``{"family", "document"}`` (a rule strategy of ``rule_strategy_v1``). ``ranges`` replaces the
                 values of a parameter (a list, or ``{"from", "to", "step"}``). ``protect`` adds a stop loss or take profit to
                 rules that have none. ``sizing`` replaces the sizing.
``costs``        the five numbers of ``CostAssumptionsV1``; none has a default.
``minimum_trades``, ``seed``, ``sample_per_strategy`` (``null``: every admissible setting), ``exact_checks``.
``luck``         ``{"draws", "level"}``: how often the best of all settings is resampled without an edge, and the level a result is
                 held against. Needed for recorded prices, allowed for invented ones; one window for all datasets.
``research_use`` recorded prices only: ``"EXPLORATORY"``. The declared time becomes searched; nothing found in it can confirm.
``maintenance``  recorded prices only: ``null`` or ``{"rate", "source"}``, the maintenance margin and where it was read.
``budget``       limits of the run, not part of the identity: ``max_settings``, ``max_evaluations``, ``workers``,
                 ``max_memory_mb``, ``max_storage_mb``, ``max_seconds`` (``null``: none).

Counts that are kept apart
--------------------------
*Economic hypotheses* are the ideas: one signal, filter and direction, whatever the way out and the numbers. *Strategy
hypotheses* are rule documents that differ. *Settings* are admissible parameter points of them. *Evaluations* are
settings times datasets. A strategy declared twice is counted once and named in ``duplicate_strategies``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Any, Final

import numpy as np

from .alpha_discovery_v1 import bars_hash_v1, warm_up_v1
from .alpha_hypotheses_v1 import (
    CONDITIONS_V1,
    DIRECTIONS_V1,
    EXITS_V1,
    LIBRARY_VERSION_V1,
    SIGNALS_V1,
    HypothesisV1,
    library_v1,
)
from .campaign_data_v1 import (
    RECORDED_KIND_V1,
    RECORDED_VERSION_V1,
    DataRefused,
    HistoryV1,
    RecordedV1,
    identify_v1,
)
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    BarSeriesV1,
    CostAssumptionsV1,
    MarginTermsV1,
    RuleStrategyEngineError,
    parse_costs_v1,
)
from .rule_strategy_kernel_v1 import KERNEL_VERSION_V1, admissible_indices_v1
from .rule_strategy_v1 import FEATURES_V1, RuleStrategyRefused, parse_rule_strategy_v1
from .search_statistics_v1 import STATISTICS_VERSION_V1, TEST_BLOCKS_V1
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1
from .synthetic_markets_v1 import synthetic_market_v1

SCHEMA_V1: Final = "research-campaign-v1"
CAMPAIGN_VERSION_V1: Final = "research-campaign-1"
CHUNK_SETTINGS_V1: Final = 2048
TIMEFRAMES_V1: Final[Mapping[str, int]] = {"1h": 3_600, "4h": 14_400, "1d": 86_400}
#: Above this one strategy's parameter space is not walked to count its admissible points.
LARGEST_SPACE_V1: Final = 50_000_000
_MOST_BARS: Final = 200_000
_MOST_DATASETS: Final = 64
_MOST_VALUES: Final = 10_000
_BUDGET: Final = ("max_settings", "max_evaluations", "workers", "max_memory_mb", "max_storage_mb")
_KEYS: Final = frozenset({"schema", "name", "datasets", "strategies", "costs", "minimum_trades", "seed", "sample_per_strategy",
                          "exact_checks", "budget"})
_RECORDED_KEYS: Final = frozenset({"luck", "research_use", "maintenance"})
#: Features whose value depends on all earlier bars. Recorded history is read this many times their length before a window.
_RECURSIVE: Final = frozenset({"ema", "rsi", "atr_percent"})
_SETTLE: Final = 10


class CampaignRefused(ValueError):
    """The campaign cannot be run as declared. ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class DatasetV1:
    market: str
    timeframe: str
    source: Mapping[str, Any]
    bars_hash: str  # of the invented bars, or the identity of the recorded files
    start: int  # bar positions of the declared window; of recorded datasets they are known only when the prices are read
    stop: int
    recorded: RecordedV1 | None = None

    @property
    def key(self) -> str:
        return f"{self.market}|{self.timeframe}"

    @property
    def window_bars(self) -> int:
        """The candles of the window; of recorded datasets as the calendar counts them."""
        return self.stop - self.start if self.recorded is None else self.recorded.estimated_bars


@dataclass(frozen=True, slots=True)
class StrategyV1:
    family: str
    item: HypothesisV1
    settings: int  # admissible points that this campaign evaluates


@dataclass(frozen=True, slots=True)
class PlanV1:
    declaration: Mapping[str, Any]
    datasets: tuple[DatasetV1, ...]
    strategies: tuple[StrategyV1, ...]
    costs: CostAssumptionsV1
    minimum_trades: int
    seed: int
    sample: int | None
    exact_checks: int
    duplicate_strategies: int
    warm_up: int = 1
    luck: tuple[int, Decimal] | None = None  # draws and level of the test against luck
    maintenance: MarginTermsV1 | None = None
    history: HistoryV1 | None = None  # where recorded files are; not part of the identity

    @property
    def recorded(self) -> bool:
        return self.datasets[0].recorded is not None

    @property
    def data(self) -> str:
        """``SYNTHETIC`` (invented markets), ``SYNTHETIC_FILES`` (invented files read as recorded ones) or ``RECORDED``."""
        if not self.recorded:
            return "SYNTHETIC"
        assert self.history is not None  # nosec B101 - a recorded plan is built with its history
        return "SYNTHETIC_FILES" if self.history.synthetic else "RECORDED"

    @property
    def settings(self) -> int:
        return sum(item.settings for item in self.strategies)

    @property
    def evaluations(self) -> int:
        return self.settings * len(self.datasets)

    def payload(self) -> dict[str, Any]:
        """Everything that can change a result, and nothing else: names, budgets and the order of the declaration cannot."""
        versions = [CAMPAIGN_VERSION_V1, KERNEL_VERSION_V1, ENGINE_VERSION_V1, LIBRARY_VERSION_V1]
        body: dict[str, Any] = {
            "schema": SCHEMA_V1, "versions": versions, "synthetic": self.data != "RECORDED", "market": self.market,
            "datasets": [[d.market, d.timeframe, d.bars_hash, d.start, d.stop] for d in self.datasets],
            "strategies": [[s.item.strategy.content_hash, s.family] for s in self.strategies],
            "costs": self.costs.payload(), "minimum_trades": self.minimum_trades, "seed": self.seed,
            "sample_per_strategy": self.sample, "exact_checks": self.exact_checks, "chunk": CHUNK_SETTINGS_V1,
        }
        if self.recorded:
            versions.append(RECORDED_VERSION_V1)
            body["datasets"] = [[d.market, d.timeframe, d.bars_hash, d.recorded.start_at.isoformat(), d.recorded.stop_at.isoformat()]
                                for d in self.datasets if d.recorded is not None]
            body["research_use"] = "EXPLORATORY"
            body["maintenance"] = None if self.maintenance is None else self.maintenance.payload()
        if self.luck is not None:
            versions.append(STATISTICS_VERSION_V1)
            body["luck"] = {"draws": self.luck[0], "level": format(self.luck[1].normalize(), "f"), "blocks": TEST_BLOCKS_V1}
        return body

    @property
    def market(self) -> str:
        """The name under which the ledger records the opening."""
        kind = "RECORDED" if self.recorded else "SYNTHETIC"
        return f"{kind}:" + sha256("|".join(f"{d.key}|{d.bars_hash}" for d in self.datasets).encode()).hexdigest()[:16]

    @property
    def campaign_hash(self) -> str:
        return identity_hash_v1(self.payload())

    def counts(self) -> dict[str, int]:
        ideas = {(s.item.signal, s.item.condition, s.item.direction) if s.item.signal else (s.item.strategy.content_hash,)
                 for s in self.strategies}
        return {"economic_hypotheses": len(ideas), "strategy_hypotheses": len(self.strategies), "duplicate_strategies": self.duplicate_strategies,
                "settings": self.settings, "markets": len({d.market for d in self.datasets}),
                "timeframes": len({d.timeframe for d in self.datasets}), "datasets": len(self.datasets),
                "evaluations": self.evaluations,
                "bars": sum(d.window_bars for d in self.datasets)}


def _whole(value: Any, code: str, *, least: int = 0, most: int = 10**12) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not least <= value <= most:
        raise CampaignRefused(code)
    return value


def _decimal(value: Any, code: str) -> Decimal:
    try:
        number = Decimal(str(value)) if not isinstance(value, (bool, float)) else None
    except InvalidOperation:
        number = None
    if number is None or not number.is_finite():
        raise CampaignRefused(code)
    return number


def _when(value: Any) -> datetime:
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise CampaignRefused("window_time_unreadable") from None
    if at.tzinfo is None:
        raise CampaignRefused("window_time_without_zone")
    return at.astimezone(UTC)


def bars_v1(source: Mapping[str, Any], timeframe: str) -> BarSeriesV1:
    """The bars of one dataset, the same every time."""
    if not isinstance(source, Mapping) or source.get("kind") != "synthetic":
        raise CampaignRefused("source_not_supported_in_this_version")
    if set(source) - {"kind", "seed", "bars", "persistence"}:
        raise CampaignRefused("source_has_unknown_keys")
    if timeframe not in TIMEFRAMES_V1:
        raise CampaignRefused("timeframe_unknown")
    persistence = _decimal(source.get("persistence"), "persistence_unreadable")
    return synthetic_market_v1(
        seed=_whole(source.get("seed"), "seed_out_of_range"), bars=_whole(source.get("bars"), "bars_out_of_range", least=2, most=_MOST_BARS),
        step_seconds=TIMEFRAMES_V1[timeframe], persistence=float(persistence))


def _dataset(raw: Any, warm_up: int, settle: int, history: HistoryV1 | None, pinned: Mapping[str, RecordedV1] | None) -> DatasetV1:
    if not isinstance(raw, Mapping) or set(raw) != {"market", "timeframe", "source", "window"}:
        raise CampaignRefused("dataset_incomplete")
    market, timeframe, window = raw["market"], raw["timeframe"], raw["window"]
    if not isinstance(market, str) or not market.strip() or "|" in market or not isinstance(window, Mapping) or set(window) != {"start", "stop"}:
        raise CampaignRefused("dataset_incomplete")
    first, last = _when(window["start"]), _when(window["stop"])
    source = raw["source"]
    if isinstance(source, Mapping) and source.get("kind") == RECORDED_KIND_V1:
        if set(source) != {"kind"}:
            raise CampaignRefused("source_has_unknown_keys")
        if history is None:
            raise CampaignRefused("history_not_connected")
        if not isinstance(timeframe, str):
            raise CampaignRefused("timeframe_unknown")
        stored = None if pinned is None else pinned.get(f"{market.strip()}|{timeframe}")
        if stored is None:
            try:
                stored = identify_v1(history, market.strip(), timeframe, first, last, warm_up=warm_up, settle=settle)
            except DataRefused as refused:
                raise CampaignRefused(refused.code) from refused
        if stored.estimated_bars > _MOST_BARS:
            raise CampaignRefused("bars_out_of_range")
        return DatasetV1(stored.symbol, timeframe, dict(source), stored.identity, 0, 0, stored)
    bars = bars_v1(source, timeframe)
    if last > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise CampaignRefused("window_reaches_into_the_untouched_holdout")
    start = next((i for i, at in enumerate(bars.open_at) if at >= first), bars.size)
    stop = next((i for i, at in enumerate(bars.close_at) if at > last), bars.size)
    if first < bars.open_at[0] or last > bars.close_at[-1] or stop - start < 2:
        raise CampaignRefused("window_outside_the_bars")
    if start < warm_up:
        raise CampaignRefused("window_without_warm_up")
    return DatasetV1(market.strip(), timeframe, dict(raw["source"]), bars_hash_v1(bars), start, stop)


def _values(raw: Any, kind: str) -> list[str]:
    """The values of a parameter: a list, or every step from ``from`` to ``to``."""
    if isinstance(raw, Mapping):
        if set(raw) != {"from", "to", "step"}:
            raise CampaignRefused("range_incomplete")
        low, high, step = (_decimal(raw[key], "range_unreadable") for key in ("from", "to", "step"))
        if step <= 0 or high < low or (high - low) / step >= _MOST_VALUES:
            raise CampaignRefused("range_out_of_bounds")
        values = [low + step * i for i in range(int((high - low) / step) + 1)]
    elif isinstance(raw, Sequence) and not isinstance(raw, str) and 0 < len(raw) <= _MOST_VALUES:
        values = [_decimal(value, "range_unreadable") for value in raw]
    else:
        raise CampaignRefused("range_unreadable")
    if len(set(values)) != len(values):
        raise CampaignRefused("range_repeats_a_value")
    if kind == "integer" and any(value != int(value) for value in values):
        raise CampaignRefused("range_needs_whole_numbers")
    return [str(int(value)) if kind == "integer" else format(value, "f") for value in values]


def _changed(item: HypothesisV1, entry: Mapping[str, Any], used: set[str]) -> HypothesisV1:
    """``item`` with the declared ranges, protection and sizing."""
    ranges, protect, sizing = entry.get("ranges") or {}, entry.get("protect") or {}, entry.get("sizing")
    if not isinstance(ranges, Mapping) or not isinstance(protect, Mapping) or not (sizing is None or isinstance(sizing, Mapping)):
        raise CampaignRefused("strategy_entry_unreadable")
    if not ranges and not protect and sizing is None:
        return item
    document = json.loads(json.dumps(item.strategy.canonical_document()))
    document["schema"] = "rule-strategy-v1"
    parameters = document.setdefault("parameters", {})
    for name, key, label in (("stop_loss_percent", "stop_loss_percent", "stop_level"), ("take_profit_percent", "take_profit_percent", "target_level")):
        if key not in protect:
            continue
        if document["exits"].get(name) is None:
            document["exits"][name] = f"${label}"
            parameters[label] = {"type": "decimal", "values": _values(protect[key], "decimal")}
    if set(protect) - {"stop_loss_percent", "take_profit_percent"}:
        raise CampaignRefused("protect_has_unknown_keys")
    for name, raw in ranges.items():
        if name in parameters:
            parameters[name] = {"type": parameters[name]["type"], "values": _values(raw, parameters[name]["type"])}
            used.add(name)
    if sizing is not None:
        document["sizing"] = dict(sizing)
    try:
        strategy = parse_rule_strategy_v1(document)
    except RuleStrategyRefused as error:
        raise CampaignRefused(f"strategy_refused:{error.reasons[0].code}") from None
    return HypothesisV1(item.key, item.signal, item.condition, item.exit, item.direction, item.reason, strategy)


def _strategies(entries: Any) -> list[tuple[str, HypothesisV1]]:
    if not isinstance(entries, list) or not entries:
        raise CampaignRefused("no_strategies")
    found: list[tuple[str, HypothesisV1]] = []
    for entry in entries:
        if not isinstance(entry, Mapping) or set(entry) - {"library", "family", "document", "ranges", "protect", "sizing"}:
            raise CampaignRefused("strategy_entry_unreadable")
        used: set[str] = set()
        if "library" in entry:
            parts = entry["library"]
            known = {"signals": SIGNALS_V1, "conditions": CONDITIONS_V1, "exits": EXITS_V1, "directions": DIRECTIONS_V1}
            if not isinstance(parts, Mapping) or set(parts) - set(known):
                raise CampaignRefused("library_part_unknown")
            for name, values in parts.items():
                if not isinstance(values, list) or not values or set(values) - set(known[name]):
                    raise CampaignRefused("library_part_unknown")
            mine = [(item.signal, _changed(item, entry, used)) for item in library_v1(**dict(parts))]
        elif "document" in entry and isinstance(entry.get("family"), str) and entry["family"].strip():
            try:
                strategy = parse_rule_strategy_v1(entry["document"])
            except RuleStrategyRefused as error:
                raise CampaignRefused(f"strategy_refused:{error.reasons[0].code}") from None
            family = entry["family"].strip()
            mine = [(family, _changed(HypothesisV1(family, "", "", "", "", "", strategy), entry, used))]
        else:
            raise CampaignRefused("strategy_entry_unreadable")
        if not mine:
            raise CampaignRefused("library_parts_make_no_strategy")
        unused = sorted(set(entry.get("ranges") or {}) - used)
        if unused:
            raise CampaignRefused(f"range_unused:{unused[0]}")
        found += mine
    return found


def indices_v1(item: HypothesisV1, seed: int, sample: int | None) -> np.ndarray:
    """The admissible parameter points that are evaluated, in order. With ``sample``, a random part of them, fixed by the seed."""
    size = item.strategy.cardinality
    if size > LARGEST_SPACE_V1:
        raise CampaignRefused("strategy_space_too_large")
    found = [admissible_indices_v1(item.strategy, np.arange(at, min(at + 1_000_000, size), dtype=np.int64)) for at in range(0, size, 1_000_000)]
    all_points = np.concatenate(found)
    if sample is None or sample >= all_points.size:
        return all_points
    drawn = int.from_bytes(sha256(f"{seed}|{item.strategy.content_hash}".encode()).digest()[:8], "big")
    return np.sort(np.random.default_rng(drawn).choice(all_points, sample, replace=False))


def budget_v1(declaration: Mapping[str, Any]) -> dict[str, int | None]:
    raw = declaration.get("budget")
    if not isinstance(raw, Mapping) or set(raw) != {*_BUDGET, "max_seconds"}:
        raise CampaignRefused("budget_incomplete")
    found: dict[str, int | None] = {name: _whole(raw[name], f"budget_out_of_range:{name}", least=1) for name in _BUDGET}
    found["max_seconds"] = None if raw["max_seconds"] is None else _whole(raw["max_seconds"], "budget_out_of_range:max_seconds", least=1)
    return found


def _is_recorded(datasets: Any) -> bool:
    if not isinstance(datasets, list) or not 0 < len(datasets) <= _MOST_DATASETS:
        raise CampaignRefused("datasets_out_of_range")
    kinds = {raw["source"].get("kind") == RECORDED_KIND_V1 for raw in datasets
             if isinstance(raw, Mapping) and isinstance(raw.get("source"), Mapping)}
    if len(kinds) > 1:
        raise CampaignRefused("real_and_synthetic_data_mixed")
    return kinds == {True}


def _luck(raw: Any) -> tuple[int, Decimal]:
    if not isinstance(raw, Mapping) or set(raw) != {"draws", "level"}:
        raise CampaignRefused("luck_test_incomplete")
    draws = _whole(raw["draws"], "luck_draws_out_of_range", least=99, most=9_999)
    level = _decimal(raw["level"], "luck_level_out_of_range")
    if not 0 < level <= Decimal("0.5") or level * (draws + 1) < 1:  # too few draws for the level can never be reached
        raise CampaignRefused("luck_level_out_of_range")
    return draws, level


def _maintenance(raw: Any) -> MarginTermsV1 | None:
    if raw is None:
        return None
    if not isinstance(raw, Mapping) or set(raw) != {"rate", "source"}:
        raise CampaignRefused("maintenance_invalid")
    try:
        return MarginTermsV1(_decimal(raw["rate"], "maintenance_invalid"), raw["source"])
    except RuleStrategyEngineError:
        raise CampaignRefused("maintenance_invalid") from None


def plan_v1(declaration: Mapping[str, Any], history: HistoryV1 | None = None, *,
            pinned: Mapping[str, RecordedV1] | None = None) -> PlanV1:
    """Check a declaration and count what it asks for. Refuses before anything is evaluated and before any price is read.

    ``history`` is needed for recorded prices. ``pinned`` are the recorded datasets as a campaign stored them: with them the
    plan of a stored campaign is read again without opening any file."""
    if not isinstance(declaration, Mapping) or declaration.get("schema") != SCHEMA_V1 or not _KEYS <= set(declaration):
        raise CampaignRefused("declaration_incomplete")
    recorded = _is_recorded(declaration.get("datasets"))
    extra = set(declaration) - _KEYS
    if recorded and extra != _RECORDED_KEYS:
        raise CampaignRefused("declaration_incomplete")
    if not recorded and extra - {"luck"}:
        raise CampaignRefused("declaration_incomplete")
    if recorded and declaration["research_use"] != "EXPLORATORY":
        raise CampaignRefused("recorded_prices_are_exploratory_only")
    luck = _luck(declaration["luck"]) if "luck" in declaration else None
    maintenance = _maintenance(declaration.get("maintenance"))
    if not isinstance(declaration["name"], str) or not declaration["name"].strip():
        raise CampaignRefused("declaration_incomplete")
    budget = budget_v1(declaration)
    try:
        costs = parse_costs_v1(declaration["costs"])
    except (RuleStrategyRefused, AttributeError):
        raise CampaignRefused("costs_refused") from None
    if min(costs.long_carry_percent_per_year, costs.short_carry_percent_per_year) < 0:
        raise CampaignRefused("holding_income_is_not_evidence")
    if recorded and (costs.long_carry_percent_per_year or costs.short_carry_percent_per_year):
        raise CampaignRefused("funding_is_charged_so_holding_costs_must_be_zero")
    seed = _whole(declaration["seed"], "seed_out_of_range")
    sample = declaration["sample_per_strategy"]
    if sample is not None:
        sample = _whole(sample, "sample_out_of_range", least=1)
    unique: dict[str, tuple[str, HypothesisV1]] = {}
    declared = _strategies(declaration["strategies"])
    for family, item in declared:
        unique.setdefault(item.strategy.content_hash, (family, item))
    ordered = [unique[key] for key in sorted(unique)]
    kinds = {use["kind"] for _, item in ordered for use in item.strategy.document["features"].values()}
    if not recorded and any(FEATURES_V1[kind].needs == "funding" for kind in kinds):
        raise CampaignRefused("strategy_needs_funding")  # invented markets carry none
    strategies = tuple(StrategyV1(family, item, int(indices_v1(item, seed, sample).size)) for family, item in ordered)
    if any(not item.settings for item in strategies):
        raise CampaignRefused("strategy_without_admissible_setting")
    warm_up = warm_up_v1([s.item for s in strategies])
    settle = _SETTLE if kinds & _RECURSIVE else 1
    datasets = tuple(sorted((_dataset(raw, warm_up, settle, history, pinned) for raw in declaration["datasets"]), key=lambda d: d.key))
    if len({d.key for d in datasets}) != len(datasets) or len({d.bars_hash for d in datasets}) != len(datasets):
        raise CampaignRefused("dataset_declared_twice")
    if luck is not None:
        windows = {(_when(raw["window"]["start"]), _when(raw["window"]["stop"])) for raw in declaration["datasets"]}
        if len(windows) != 1:  # the draws resample the same times for all datasets
            raise CampaignRefused("luck_test_needs_one_common_window")
        if any(d.window_bars < 4 * TEST_BLOCKS_V1 for d in datasets):
            raise CampaignRefused("window_too_short_for_the_luck_test")
    plan = PlanV1(dict(declaration), datasets, strategies, costs, _whole(declaration["minimum_trades"], "minimum_trades_out_of_range", least=1),
                  seed, sample, _whole(declaration["exact_checks"], "exact_checks_out_of_range", most=1_000), len(declared) - len(unique),
                  warm_up, luck, maintenance, history if recorded else None)
    if plan.settings > int(budget["max_settings"] or 0):
        raise CampaignRefused("more_settings_than_the_budget")
    if plan.evaluations > int(budget["max_evaluations"] or 0):
        raise CampaignRefused("more_evaluations_than_the_budget")
    return plan
