"""Bounded backtests on the recorded Binance history, for the terminal and the command line alike (A-5).

``RESEARCH_ONLY``. One function, :func:`run_historical_backtest_v1`, is what both call, so a request gives the same report
wherever it is made. It reuses the archive reader (``binance_vision_um_history_v1``), the exact engine
(``rule_strategy_engine_v1``) with published funding and mark prices, and the register of research.

What a run is, and is not
-------------------------
A person chooses rules and dates and looks at the result, so every run is recorded in the register as ``SEARCHED`` *before*
prices are read: the time it covered can never later confirm anything. The same declaration run again is a **replay** (same
identity, same report, nothing new recorded); a changed rule, market, date, cost or size is a new experiment. No run here is
independent evidence, and none can become a candidate.

Every number comes from the request. Costs, capital, sizing and exits have no default. The report carries no time of its
making, so two runs on the same files give the same bytes.

Several markets are several accounts with equal parts of the capital, added up; they do not share margin and are not
rebalanced. Files of a folder that holds the file ``SYNTHETIC`` are invented test files; their results say so and are
not recorded in the register, which holds real markets only.
"""

from __future__ import annotations

import json
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any, Final

from .binance_vision_um_history_v1 import (
    HISTORY_VERSION_V1,
    SYMBOLS_V1,
    TIMEFRAMES_V1,
    BinanceHistoryError,
    market_history_v1,
)
from .funding_series_v1 import FundingSeriesError
from .research_registry_uses_v1 import register_uses_v1
from .research_registry_v1 import RegistryError, ResearchRegistryV1, UseV1
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    MarginTermsV1,
    RuleRunV1,
    RuleStrategyEngineError,
    buy_and_hold_v1,
    measures_v1,
    parse_costs_v1,
    run_rule_strategy_v1,
)
from .rule_strategy_v1 import (
    RULE_STRATEGY_SCHEMA_V1,
    RuleStrategyRefused,
    RuleStrategyV1,
    parse_rule_strategy_v1,
)
from .strategy_lab_study_v1 import identity_hash_v1

BACKTEST_SCHEMA_V1: Final = "historical-backtest-v1"
SYNTHETIC_MARKER_V1: Final = "SYNTHETIC"
HISTORY_ROOT_VARIABLE_V1: Final = "TRADE_PLATFORM_HISTORY_ROOT"
#: Hourly bars of one market: about eleven years. More is refused, not queued.
MAX_BARS_V1: Final = 100_000
_DAY: Final = timedelta(days=1)


class BacktestRefused(ValueError):
    """``code`` is one word; ``message`` says it in a sentence."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


# -- strategies --------------------------------------------------------------------------------------------------------


def _cmp(left: str, op: str, right: str) -> dict[str, str]:
    return {"left": left, "op": op, "right": right}


#: What the form offers; lengths are in candles of the chosen length. ``preset`` rules come from the research trials.
TEMPLATES_V1: Final[Mapping[str, Mapping[str, Any]]] = {
    "momentum": {"label": "Momentum", "explanation": "Buys when the price is higher than some candles ago, sells short when it is lower.",
                 "lengths": ("length",)},
    "average": {"label": "Moving average", "explanation": "Buys when the price closes above its average, sells short below it.",
                "lengths": ("length",)},
    "breakout": {"label": "Channel breakout", "explanation": "Buys a new high of the last candles and leaves at a new low of a shorter span; short is the mirror.",
                 "lengths": ("entry", "exit")},
}
DIRECTIONS_V1: Final = ("long", "short", "both")


def template_document_v1(spec: Mapping[str, Any]) -> dict[str, Any]:
    """The rule document of one template with the person's numbers. Every exit and the size are asked for."""
    name, direction = spec.get("template"), spec.get("direction")
    if not isinstance(name, str) or name not in TEMPLATES_V1 or direction not in DIRECTIONS_V1:
        raise BacktestRefused("strategy_unknown", "Choose a strategy and a direction.")
    lengths: dict[str, str] = {}
    for key in TEMPLATES_V1[name]["lengths"]:
        value = str(spec.get(key) or "")
        if not value.isdigit() or not 2 <= int(value) <= 5_000:
            raise BacktestRefused("length_invalid", "A length is a whole number of candles from 2 to 5000.")
        lengths[key] = value
    if name == "momentum":
        features: dict[str, Any] = {"move": {"kind": "return_percent", "length": lengths["length"]}}
        up, down = _cmp("move", ">", "0"), _cmp("move", "<", "0")
        long: tuple[dict[str, str] | None, dict[str, str] | None] = (up, down)
        short: tuple[dict[str, str] | None, dict[str, str] | None] = (down, up)
    elif name == "average":
        features = {"line": {"kind": "sma", "length": lengths["length"]}}
        above, below = _cmp("close", ">", "line"), _cmp("close", "<", "line")
        long, short = (above, below), (below, above)
    else:
        features = {"top": {"kind": "highest", "length": lengths["entry"]}, "bottom": {"kind": "lowest", "length": lengths["entry"]},
                    "exit_top": {"kind": "highest", "length": lengths["exit"]}, "exit_bottom": {"kind": "lowest", "length": lengths["exit"]}}
        long = (_cmp("close", ">", "top"), _cmp("close", "<", "exit_bottom"))
        short = (_cmp("close", "<", "bottom"), _cmp("close", ">", "exit_top"))
    if direction == "long":
        short = (None, None)
    if direction == "short":
        long = (None, None)
    sizing = spec.get("sizing")
    if not isinstance(sizing, Mapping):
        raise BacktestRefused("sizing_missing", "Say how large a position is.")
    exits = {key: (str(spec[field]) if spec.get(field) not in (None, "") else None)
             for key, field in (("stop_loss_percent", "stop_percent"), ("take_profit_percent", "target_percent"),
                                ("trailing_stop_percent", "trailing_percent"), ("max_holding_bars", "max_holding"))}
    return {"schema": RULE_STRATEGY_SCHEMA_V1, "name": f"{name}-{direction}", "note": TEMPLATES_V1[name]["explanation"], "features": features,
            "long_entry": long[0], "long_exit": long[1], "short_entry": short[0], "short_exit": short[1], "exits": exits,
            "cooldown_bars": str(spec.get("cooldown") or "0"), "sizing": {key: str(value) for key, value in sizing.items()},
            "parameters": {}, "constraints": []}


def presets_v1() -> list[dict[str, Any]]:
    """The rules of the fixed-rule trials, exactly as they were run. They need the analytics extra; without it there are none."""
    try:
        from .fixed_rule_trial_v1 import published_trend_rules_v1, risk_sized_rules_v1
    except ImportError:
        return []
    out = [{"key": rule.key, "explanation": rule.source, "timeframe": "1d", "document": dict(rule.strategy.document)}
           for rule in published_trend_rules_v1()]
    out += [{"key": rule.key, "explanation": rule.source, "timeframe": "1h", "document": dict(rule.strategy.document)}
            for rule in risk_sized_rules_v1(3, Decimal(1))]
    return out


def _strategy(spec: Any) -> tuple[str, str, RuleStrategyV1]:
    if not isinstance(spec, Mapping):
        raise BacktestRefused("strategy_missing", "Choose a strategy.")
    if "preset" in spec:
        found = next((item for item in presets_v1() if item["key"] == spec["preset"]), None)
        if found is None:
            raise BacktestRefused("strategy_unknown", "This preset does not exist here.")
        name, explanation, document = found["key"], found["explanation"], found["document"]
    elif "template" in spec:
        document = template_document_v1(spec)
        name, explanation = document["name"], document["note"]
    else:
        document = spec.get("document")
        if not isinstance(document, Mapping):
            raise BacktestRefused("strategy_missing", "Choose a strategy.")
        name, explanation = str(document.get("name") or "custom"), str(document.get("note") or "")
    try:
        strategy = parse_rule_strategy_v1(document)
    except RuleStrategyRefused as refused:
        raise BacktestRefused("strategy_invalid", " ".join(reason.message for reason in refused.reasons)) from refused
    if strategy.cardinality != 1:
        raise BacktestRefused("one_version_only", "Give one value for every number; a search over values belongs to a campaign.")
    return name, explanation, strategy


# -- the files ---------------------------------------------------------------------------------------------------------


def stored_months_v1(root: Path, symbol: str) -> list[date]:
    """First days of the months whose price, mark and funding files are all there."""
    found = []
    for path in sorted((root / "monthly" / "klines" / symbol / "1h").glob(f"{symbol}-1h-*.zip")):
        month = path.name[len(symbol) + 4:-4]
        others = (root / "monthly" / "markPriceKlines" / symbol / "1h" / f"{symbol}-1h-{month}.zip",
                  root / "monthly" / "fundingRate" / symbol / f"{symbol}-fundingRate-{month}.zip")
        try:
            first = date.fromisoformat(f"{month}-01")
        except ValueError:
            continue
        if all(other.is_file() for other in others):
            found.append(first)
    return found


def history_status_v1(root: Path | None) -> dict[str, Any]:
    if root is None or not root.is_dir():
        return {"connected": False, "synthetic": False, "markets": []}
    markets = []
    for symbol in SYMBOLS_V1:
        months = stored_months_v1(root, symbol)
        if months:
            markets.append({"symbol": symbol, "first": months[0].isoformat()[:7], "last": months[-1].isoformat()[:7], "months": len(months)})
    return {"connected": True, "synthetic": (root / SYNTHETIC_MARKER_V1).is_file(), "markets": markets}


def _run_of_months(root: Path, symbol: str, first: date, last: date) -> tuple[date, date]:
    """The longest run of stored months, ending with the month of ``last``, that holds the month of ``first``."""
    stored = set(stored_months_v1(root, symbol))
    month, end = first.replace(day=1), last.replace(day=1)
    step = month
    while step <= end:
        if step not in stored:
            raise BacktestRefused("month_not_stored", f"{symbol} has no complete files for {step:%Y-%m}. Import or download that month first.")
        step = date(step.year + step.month // 12, step.month % 12 + 1, 1)
    while (before := (month - _DAY).replace(day=1)) in stored:  # earlier months warm up the rules
        month = before
    return month, end


# -- one run -----------------------------------------------------------------------------------------------------------


def _text(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.quantize(Decimal("1E-8")).normalize(), "f")
    return value


def _measures(run: RuleRunV1) -> dict[str, Any]:
    return {name: _text(value) for name, value in measures_v1(run).items()}


def _daily(run: RuleRunV1, hold: RuleRunV1) -> list[list[str]]:
    """Value of the strategy and of holding at the last close of every UTC day."""
    other = dict(zip(hold.times, hold.equity, strict=True))
    days: dict[str, tuple[Decimal, Decimal]] = {}
    last_hold = hold.capital
    for at, value in zip(run.times, run.equity, strict=True):
        last_hold = other.get(at, last_hold)
        days[(at - timedelta(microseconds=1)).date().isoformat()] = (value, last_hold)
    return [[day, format(one.quantize(Decimal("0.01")), "f"), format(two.quantize(Decimal("0.01")), "f")] for day, (one, two) in days.items()]


def _trades(run: RuleRunV1) -> list[dict[str, Any]]:
    return [{"direction": "LONG" if t.direction > 0 else "SHORT", "opened_at": t.opened_at.isoformat(), "closed_at": t.closed_at.isoformat(),
             "entry_price": _text(t.entry_price), "exit_price": _text(t.exit_price), "net": _text(t.net), "trading_cost": _text(t.trading_cost),
             "funding": _text(t.carry), "candles": t.bars_held, "exit_reason": t.exit_reason} for t in run.trades]


def _together(runs: Sequence[RuleRunV1]) -> RuleRunV1:
    """Separate accounts added up on the union of their closes; an account keeps its last value where it has no candle."""
    times = sorted({at for run in runs for at in run.times})
    columns = []
    for run in runs:
        known, value, held, column, states = dict(zip(run.times, run.equity, strict=True)), run.capital, 0, [], []
        kept = dict(zip(run.times, run.held, strict=True))
        for at in times:
            value, held = known.get(at, value), kept.get(at, held)
            column.append(value)
            states.append(held)
        columns.append((column, states))
    trades = sorted((trade for run in runs for trade in run.trades), key=lambda trade: (trade.closed_at, trade.opened_at))
    return replace(runs[0], capital=sum((run.capital for run in runs), Decimal(0)), times=tuple(times),
                   equity=tuple(sum(values, Decimal(0)) for values in zip(*(column for column, _ in columns), strict=True)),
                   held=tuple(int(any(values)) for values in zip(*(states for _, states in columns), strict=True)), trades=tuple(trades),
                   turnover=sum((run.turnover for run in runs), Decimal(0)), started_at=min(run.started_at for run in runs))


def _day(value: Any, name: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise BacktestRefused("date_invalid", f"Give the {name} date as year-month-day.") from None


def _positive(value: Any, code: str, message: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except ArithmeticError:
        raise BacktestRefused(code, message) from None
    if not number.is_finite() or number <= 0:
        raise BacktestRefused(code, message)
    return number


def run_historical_backtest_v1(request: Mapping[str, Any], *, history_root: Path, registry: ResearchRegistryV1,
                               now: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    """The report, and whether this declaration had been run before with how the register knew the time."""
    name, explanation, strategy = _strategy(request.get("strategy"))
    markets = list(request.get("markets") or [])
    if not markets or len(set(markets)) != len(markets) or any(symbol not in SYMBOLS_V1 for symbol in markets):
        raise BacktestRefused("markets_invalid", f"Choose one or more of {', '.join(SYMBOLS_V1)}, each once.")
    timeframe = request.get("timeframe")
    if timeframe not in TIMEFRAMES_V1:
        raise BacktestRefused("timeframe_invalid", "Choose 1 hour, 4 hour or 1 day candles.")
    first, last = _day(request.get("start"), "first"), _day(request.get("end"), "last")
    if first >= last:
        raise BacktestRefused("window_invalid", "The last day must be after the first day.")
    capital = _positive(request.get("capital"), "capital_invalid", "Give the starting money as a positive number.")
    try:
        costs = parse_costs_v1(request.get("costs") or {})
    except RuleStrategyRefused as refused:
        raise BacktestRefused("costs_invalid", " ".join(reason.message for reason in refused.reasons)) from refused
    if costs.long_carry_percent_per_year or costs.short_carry_percent_per_year:
        raise BacktestRefused("carry_not_allowed", "Funding is charged as the venue published it; a flat holding cost would charge it twice.")
    margin = None
    if request.get("maintenance"):
        terms = request["maintenance"]
        try:
            margin = MarginTermsV1(Decimal(str(terms.get("rate"))), str(terms.get("source") or ""))
        except (ArithmeticError, RuleStrategyEngineError, AttributeError):
            raise BacktestRefused("maintenance_invalid", "A maintenance rate is a fraction below 1 and needs the source it was read from.") from None
    status = history_status_v1(history_root)
    if not status["connected"]:
        raise BacktestRefused("history_not_connected", "No recorded price history is connected to this terminal.")
    synthetic = status["synthetic"]
    runs_of_months = {symbol: _run_of_months(history_root, symbol, first, last) for symbol in markets}
    start_at = datetime(first.year, first.month, first.day, tzinfo=UTC)
    stop_at = datetime(last.year, last.month, last.day, tzinfo=UTC) + _DAY
    declaration = {
        "engine": ENGINE_VERSION_V1, "source": HISTORY_VERSION_V1, "strategy_hash": strategy.content_hash, "markets": markets,
        "timeframe": timeframe, "start": first.isoformat(), "end": last.isoformat(), "capital": format(capital.normalize(), "f"),
        "costs": costs.payload(), "maintenance": None if margin is None else margin.payload(), "synthetic": synthetic,
    }
    experiment = identity_hash_v1(declaration)

    # Invented test files are not research on a real market: the register knows no name for them and nothing is recorded.
    uses = [] if synthetic else [UseV1(experiment, BACKTEST_SCHEMA_V1, symbol, start_at, stop_at, "SEARCHED",
                                       note="A backtest a person ran and looked at.") for symbol in markets]
    try:
        replay = None if synthetic else all(registry.recorded(use) is not None for use in uses)
        standings = register_uses_v1(registry, uses, now=now, evaluations=1)
    except RegistryError as error:
        raise BacktestRefused(error.code, "The register of research refused this time; nothing was read.") from error

    per_market = (capital / len(markets)).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    if per_market <= 0:
        raise BacktestRefused("capital_invalid", "The starting money is too small to split.")
    fixed = strategy.resolve({})
    warm = max((length for _, lengths in fixed.features() for length in lengths), default=0) + 1
    found, runs, holds = [], [], []
    for symbol in markets:
        try:
            history = market_history_v1(history_root, symbol, *runs_of_months[symbol], timeframe=timeframe)
        except (BinanceHistoryError, FundingSeriesError, RuleStrategyEngineError) as error:
            raise BacktestRefused(getattr(error, "code", "files_unreadable"), f"The files of {symbol} were refused: {error}") from error
        bars = history.bars
        if bars.size > MAX_BARS_V1:
            raise BacktestRefused("too_many_candles", "Choose a shorter time or longer candles.")
        begin, stop = max(bisect_left(bars.open_at, start_at), warm), bisect_right(bars.close_at, stop_at)
        if stop - begin < 2:
            raise BacktestRefused("too_few_candles", f"{symbol} has too few candles between these days after the rules warmed up.")
        try:
            run = run_rule_strategy_v1(bars, fixed, costs, capital=per_market, start=begin, stop=stop, funding=history.funding, margin=margin)
            hold = buy_and_hold_v1(bars, costs, capital=per_market, start=begin, stop=stop, funding=history.funding)
        except (RuleStrategyEngineError, FundingSeriesError) as error:
            raise BacktestRefused("test_refused", f"{symbol}: {error}") from error
        runs.append(run)
        holds.append(hold)
        found.append({
            "symbol": symbol, "from": bars.open_at[begin].isoformat(), "to": bars.close_at[stop - 1].isoformat(),
            "candles": stop - begin, "incomplete_candles": history.incomplete_bars, "missing_hours": history.missing_hours,
            "funding_payments_read": len(history.funding.at), "files_hash": history.files_hash, "liquidation_basis": run.liquidation_basis,
            "liquidated": run.liquidated, "lowest_margin_ratio": _text(run.lowest_margin_ratio), "ambiguous_bars": run.ambiguous_bars,
            "ambiguous_liquidations": run.ambiguous_liquidations, "measures": _measures(run), "holding": _measures(hold),
            "curve": _daily(run, hold), "trades": _trades(run)})
    together = None
    if len(runs) > 1:
        whole, held = _together(runs), _together(holds)
        together = {"measures": _measures(whole), "holding": _measures(held), "curve": _daily(whole, held)}
    body = {
        "schema": BACKTEST_SCHEMA_V1, "authority": "RESEARCH_ONLY", "promotable": False, "data": "SYNTHETIC" if synthetic else "RECORDED",
        "experiment": experiment, "declaration": declaration,
        "strategy": {"name": name, "explanation": explanation, "document": dict(strategy.document)},
        "capital_per_market": format(per_market, "f"), "markets": found, "together": together,
    }
    report = {**body, "content_hash": sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}
    usage = {"replay": replay, "standings": [{"instrument": item.instrument, "standing": item.standing, "experiments": item.experiments} for item in standings]}
    return report, usage


__all__ = [
    "BACKTEST_SCHEMA_V1", "DIRECTIONS_V1", "HISTORY_ROOT_VARIABLE_V1", "MAX_BARS_V1", "SYNTHETIC_MARKER_V1", "TEMPLATES_V1", "BacktestRefused",
    "history_status_v1", "presets_v1", "run_historical_backtest_v1", "stored_months_v1", "template_document_v1",
]
