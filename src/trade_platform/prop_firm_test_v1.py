"""A saved strategy test under the rules of a trading evaluation, while the reader waits.

``RESEARCH_ONLY``. It calculates and stores nothing. The strategy, its costs and its prices are those of a saved test
(``strategy_log_v1``), on one market or on several with one account. The rules are typed by the reader and become one
``prop_firm_rulebook_v1``. The days are tried by ``prop_firm_simulation_v1``.

* No rule has a default. What is not typed is asked for by name, and "the document has no such rule" is an own answer.
* Rules of a firm need the address, the version and the reading date of its document. Invented rules are marked
  FICTIONAL and never carry the name of a firm.
* The build part and the check part of the test stay apart, as in the builder: the rules of the strategy were chosen on
  the first one, so its result flatters them.
* The prices must be the ones of the saved test. When they changed, nothing is calculated.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, Final, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .instrument_chart_v1 import CHART_TIMEFRAMES_V1, ChartCandlesView, ChartSeriesRefView
from .multi_market_builder_v1 import markets_hash_v1, panel_from_candles_v1
from .multi_market_engine_v1 import (
    SURVIVORS_V1,
    LinesV1,
    parse_multi_market_strategy_v1,
    run_multi_market_v1,
)
from .prop_firm_rulebook_v1 import (
    FICTIONAL_PREFIX,
    NOT_IN_RULEBOOK,
    RULE_FIELDS_V1,
    DailyLossRuleV1,
    DailyReferenceV1,
    DrawdownKindV1,
    DrawdownLockV1,
    DrawdownRuleV1,
    LimitComparisonV1,
    MoneyBasisV1,
    ProfitTargetRuleV1,
    PropFirmRulebookError,
    PropFirmRulebookV1,
    RestrictionEffectV1,
    RulebookSourceKindV1,
    RulebookSourceV1,
)
from .prop_firm_simulation_v1 import (
    OUTCOMES_V1,
    PROP_FIRM_SIMULATION_VERSION_V1,
    TARGET,
    UNRESOLVED,
    AttemptV1,
    PropFirmSimulationRefused,
    PropFirmSimulationV1,
    ReadingV1,
    RunnerV1,
    simulate_prop_firm_v1,
)
from .rule_strategy_engine_v1 import (
    AccountBarV1,
    LineV1,
    RuleStrategyEngineError,
    parse_costs_v1,
    run_rule_strategy_v1,
)
from .rule_strategy_v1 import FeatureKeyV1, RuleStrategyRefused, parse_rule_strategy_v1
from .strategy_builder_v1 import (
    bars_from_candles_v1,
    before_the_holdout_v1,
    candles_hash_v1,
    data_notes_v1,
    price_ceiling_v1,
    read_test_candles_v1,
    shown_v1,
)
from .trade_planner_v1 import PlanReason, read_number

PROP_FIRM_TEST_VERSION_V1: Final = "prop-firm-test-v1"
MAX_DAYS_V1: Final = 1_000
MAX_CANDLE_RUNS_V1: Final = 150_000  # first days x candles of a window x markets; a few seconds of exact arithmetic
SYNTHETIC_TIER_V1: Final = "T0_SYNTHETIC"  # one generated market is enough to make a result about no market
_MAX_MARKETS: Final = 200
_ATTEMPTS_SHOWN: Final = 200
_FEW_WINDOWS: Final = 10  # below this the answer adds a note; nothing is decided by it

_Kind = TypeVar("_Kind", bound=StrEnum)

LABELS_V1: Final[Mapping[str, str]] = {
    "currency": "The currency of the account", "initial_balance": "The size of the account", "money_quantum": "The smallest unit of money",
    "time_zone": "The time zone of the firm", "daily_reset_local_time": "The time at which a new trading day begins",
    "limit_comparison": "Whether touching a limit already breaks it", "daily_loss": "The daily loss limit", "maximum_drawdown": "The total loss limit",
    "profit_target": "The profit target", "minimum_trading_days": "The minimum number of trading days", "allowed_instruments": "The markets you may trade",
    "maximum_leverage": "The highest leverage", "news_event_restriction": "The restriction around news", "weekend_restriction": "The restriction on weekends",
}
_PARTS: Final[Mapping[str, tuple[str, ...]]] = {
    "daily_loss": ("amount", "reference", "measured_on"), "profit_target": ("amount", "measured_on"),
    "maximum_drawdown": ("kind", "amount", "peak_basis", "measured_on", "lock"),
}
_PART_LABELS: Final[Mapping[str, str]] = {
    "amount": "the amount", "reference": "what it is counted from", "measured_on": "whether open gains and losses count",
    "kind": "whether it moves up with the account", "peak_basis": "which highest value it follows", "lock": "whether it stops at the starting balance",
}


class PropFirmTestRefused(ValueError):
    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__("; ".join(reason.code for reason in self.reasons))


def _refuse(code: str, field: str | None, message: str) -> PropFirmTestRefused:
    return PropFirmTestRefused([PlanReason(code, field, message)])


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


def _choice(kind: type[_Kind], raw: object, field: str, label: str, reasons: list[PlanReason]) -> _Kind | None:
    if raw is None or raw == "":
        reasons.append(PlanReason("missing_input", field, f"{label} is missing."))
    elif isinstance(raw, str) and raw in kind.__members__:
        return kind[raw]
    else:
        reasons.append(PlanReason("not_an_option", field, f"{label} is not one of the options."))
    return None


def _compound(name: str, raw: object, reasons: list[PlanReason]) -> DailyLossRuleV1 | DrawdownRuleV1 | ProfitTargetRuleV1 | None:
    if not isinstance(raw, Mapping) or set(raw) - set(_PARTS[name]):
        reasons.append(PlanReason("rule_malformed", name, f"{LABELS_V1[name]} is not readable."))
        return None
    before = len(reasons)

    def chosen(kind: type[_Kind], part: str) -> _Kind:
        return _choice(kind, raw.get(part), f"{name}.{part}", f"{LABELS_V1[name]}: {_PART_LABELS[part]}", reasons)  # type: ignore[return-value]

    amount = read_number(raw.get("amount"), f"{name}.amount", f"{LABELS_V1[name]}: {_PART_LABELS['amount']}", "positive", reasons)
    values: dict[str, Any] = {"amount": amount, "measured_on": chosen(MoneyBasisV1, "measured_on")}
    if name == "daily_loss":
        values["reference"] = chosen(DailyReferenceV1, "reference")
    elif name == "maximum_drawdown":
        values |= {"kind": chosen(DrawdownKindV1, "kind"), "peak_basis": chosen(MoneyBasisV1, "peak_basis"), "lock": chosen(DrawdownLockV1, "lock")}
        if values["kind"] is DrawdownKindV1.STATIC and values["lock"] is DrawdownLockV1.LOCK_AT_INITIAL_BALANCE:
            reasons.append(PlanReason("static_drawdown_cannot_lock", f"{name}.lock", "A total loss limit that never moves cannot stop moving."))
    if len(reasons) > before:
        return None
    return {"daily_loss": DailyLossRuleV1, "maximum_drawdown": DrawdownRuleV1, "profit_target": ProfitTargetRuleV1}[name](**values)


def _rule(name: str, raw: object, reasons: list[PlanReason]) -> object:
    label = LABELS_V1[name]
    if raw is None or raw == "":
        reasons.append(PlanReason("missing_input", name, f"{label} is missing."))
        return None
    if raw == NOT_IN_RULEBOOK:
        return raw  # the rulebook itself refuses this for the rules that every firm must have
    if name in _PARTS:
        return _compound(name, raw, reasons)
    if name in ("initial_balance", "money_quantum", "maximum_leverage"):
        return read_number(raw, name, label, "positive", reasons)
    if name == "limit_comparison":
        return _choice(LimitComparisonV1, raw, name, label, reasons)
    if name in ("news_event_restriction", "weekend_restriction"):
        return _choice(RestrictionEffectV1, raw, name, label, reasons)
    if name == "minimum_trading_days":
        text = str(raw).strip() if isinstance(raw, (str, int)) and not isinstance(raw, bool) else ""
        if text.isascii() and text.isdigit() and 1 <= int(text[:9]) <= MAX_DAYS_V1 and len(text) < 9:
            return int(text)
        reasons.append(PlanReason("not_a_whole_number", name, f"{label} must be a whole number from 1 to {MAX_DAYS_V1}."))
        return None
    if name == "daily_reset_local_time":
        try:
            if not isinstance(raw, str) or len(raw) != 5:
                raise ValueError
            return time.fromisoformat(raw)
        except ValueError:
            reasons.append(PlanReason("not_a_time", name, f"{label} must look like 17:00."))
            return None
    if name == "allowed_instruments":
        if isinstance(raw, list) and 0 < len(raw) <= _MAX_MARKETS and all(isinstance(item, str) and 0 < len(item.strip()) <= 64 for item in raw):
            return tuple(sorted({item.strip() for item in raw}))
        reasons.append(PlanReason("markets_not_readable", name, f"{label}: name at least one and at most {_MAX_MARKETS}."))
        return None
    if not isinstance(raw, str):
        reasons.append(PlanReason("text_required", name, f"{label} must be text."))
        return None
    return raw.strip()


def _source(raw: Mapping[str, Any], reader: str, today: date, reasons: list[PlanReason]) -> tuple[str, str, str, RulebookSourceV1] | None:
    kind = _choice(RulebookSourceKindV1, raw.get("kind"), "source.kind", "Where the rules come from", reasons)
    if kind is None:
        return None
    if kind is RulebookSourceKindV1.FICTIONAL_FIXTURE:
        return f"{FICTIONAL_PREFIX} rules", "Practice", "1", RulebookSourceV1(kind)
    before = len(reasons)

    def text(name: str, label: str) -> str:
        value = raw.get(name)
        if not isinstance(value, str) or not value.strip():
            reasons.append(PlanReason("missing_input", f"source.{name}", f"{label} is missing."))
            return ""
        return value.strip()

    firm, program = text("firm", "The name of the firm"), text("program", "The name of the program")
    url, version = text("document_url", "The address of the document"), text("document_version", "The version or date of the document")
    read_on = text("retrieved_on", "The day you read the document")
    if url and not url.startswith("https://"):
        reasons.append(PlanReason("https_required", "source.document_url", "The address of the document must begin with https://."))
    if firm.startswith(FICTIONAL_PREFIX):
        reasons.append(PlanReason("name_reserved", "source.firm", "This name is kept for invented rules."))
    retrieved = None
    if read_on:
        try:
            retrieved = date.fromisoformat(read_on)
        except ValueError:
            reasons.append(PlanReason("not_a_date", "source.retrieved_on", "The day you read the document is not a date."))
        # A day ahead of UTC is today in the east.
        if retrieved is not None and retrieved > today + timedelta(days=1):
            reasons.append(PlanReason("in_the_future", "source.retrieved_on", "The day you read the document is in the future."))
    if len(reasons) > before:
        return None
    return firm, program, version, RulebookSourceV1(kind, url, version, retrieved, reader, today)


#: What the rulebook refuses beyond the readers above.
_REFUSED_BY_THE_RULEBOOK: Final[Mapping[str, tuple[str, str]]] = {
    "currency_must_be_an_upper_case_code": ("currency", "The currency must be a code such as USD."),
    "time_zone_must_be_an_iana_key": ("time_zone", "The time zone must be a name such as America/New_York."),
    "time_zone_unknown_in_tzdata": ("time_zone", "This time zone is not known. Use a name such as America/New_York."),
    "money_quantum_must_be_a_power_of_ten": ("money_quantum", "The smallest unit of money must be 1, 0.1, 0.01 or so."),
}


def parse_rulebook_v1(rules: Mapping[str, Any], source: Mapping[str, Any], *, reader: str, today: date) -> PropFirmRulebookV1:
    """Typed rules as a rulebook with nothing missing. ``rules`` has the form of ``PropFirmRulebookV1.identity()["rules"]``."""
    reasons: list[PlanReason] = []
    unknown = sorted(set(rules) - set(RULE_FIELDS_V1))
    if unknown:
        reasons.append(PlanReason("rule_unknown", None, "The request names a rule that does not exist."))
    origin = _source(source, reader, today, reasons)
    read = {name: _rule(name, rules.get(name), reasons) for name in RULE_FIELDS_V1}
    if reasons or origin is None:
        raise PropFirmTestRefused(reasons)
    firm, program, version, cited = origin
    try:
        return PropFirmRulebookV1(firm, program, version, cited, read)
    except PropFirmRulebookError as error:
        code = str(error)
        if code in _REFUSED_BY_THE_RULEBOOK:
            raise _refuse(code, *_REFUSED_BY_THE_RULEBOOK[code]) from error
        if code.endswith("_not_on_money_quantum"):
            name = code.removesuffix("_not_on_money_quantum").removesuffix("_amount")
            raise _refuse(code, f"{name}.amount" if name in _PARTS else name, f"{LABELS_V1[name]} is finer than the smallest unit of money.") from error
        if code.endswith("_cannot_be_not_in_rulebook"):
            name = code.removesuffix("_cannot_be_not_in_rulebook")
            raise _refuse(code, name, f"{LABELS_V1[name]} is needed. Every program has it.") from error
        raise _refuse(code, None, "These rules do not fit together.") from error


# ---------------------------------------------------------------------------
# Answer
# ---------------------------------------------------------------------------


def _reading(reading: ReadingV1) -> dict[str, Any]:
    counts, tried = reading.counts(), len(reading.attempts)
    return {"counts": counts, "shares": {name: shown_v1(Decimal(count) / tried) for name, count in counts.items()},
            "typical_days": {name: reading.typical_days(name) for name in OUTCOMES_V1}}


def _attempt(attempt: AttemptV1) -> dict[str, Any]:
    return {"outcome": attempt.outcome, "days": attempt.days}


def _part(name: str, found: PropFirmSimulationV1, begin: datetime, end: datetime) -> dict[str, Any]:
    closes, inside = (found.readings[key].attempts for key in ("at_closes", "inside_candles"))
    pairs = list(zip(closes, inside, strict=True))
    return {
        "name": name, "from": begin.isoformat(), "to": end.isoformat(), "first_days": len(pairs), "separate_windows": found.separate_windows,
        "readings": {key: _reading(reading) for key, reading in found.readings.items()},
        "attempts": [{"started_at": a.started_at.isoformat(), "at_closes": _attempt(a), "inside_candles": _attempt(b)}
                     for a, b in pairs[-_ATTEMPTS_SHOWN:]],
    }


def _said(refused: PropFirmSimulationRefused, days: int) -> PropFirmTestRefused:
    if refused.code == "market_not_allowed":
        return _refuse(refused.code, "allowed_instruments", f"These rules do not allow every market of this test: {refused.detail.replace(',', ', ')}.")
    if refused.code == "candles_cross_the_daily_reset":
        return _refuse(refused.code, "daily_reset_local_time", (
            "A candle of this test runs across the time at which a new trading day begins, so its days cannot be told apart. "
            "Choose a saved test with shorter candles."))
    if refused.code == "no_whole_window":
        return _refuse(refused.code, "days", f"The first part of this test has no {days} whole trading days in a row. Use fewer days or a longer test.")
    return _refuse(refused.code, None, "This cannot be calculated.")


@dataclass(frozen=True, slots=True)
class _Tested:
    """What a saved test traded, ready to be run again from any candle."""

    markets: list[str]
    opens: Sequence[datetime]
    runner: RunnerV1
    identity: str
    notes: list[str]
    limitations: tuple[str, ...] = ()


def _one_market(view: ChartCandlesView, left_out: int, asked: Mapping[str, Any], result: Mapping[str, Any]) -> _Tested:
    bars, costs = bars_from_candles_v1(view), parse_costs_v1(asked["costs"])
    strategy, lines = parse_rule_strategy_v1(asked["strategy"]).resolve(result["chosen"]), dict[FeatureKeyV1, LineV1]()

    def runner(first: int, stop: int, capital: Decimal) -> list[AccountBarV1]:
        book: list[AccountBarV1] = []
        run_rule_strategy_v1(bars, strategy, costs, capital=capital, start=first, stop=stop, lines=lines, book=book)
        return book

    return _Tested([view.series.instrument or view.series.label], bars.open_at, runner, strategy.variant_hash,
                   data_notes_v1(sum(not c.complete for c in view.candles), bars.size, left_out))


def _several_markets(views: Sequence[tuple[ChartCandlesView, int]], asked: Mapping[str, Any]) -> _Tested:
    panel, costs = panel_from_candles_v1([view for view, _ in views]), parse_costs_v1(asked["costs"])
    strategy, lines = parse_multi_market_strategy_v1(asked["strategy"]), LinesV1()

    def runner(first: int, stop: int, capital: Decimal) -> list[AccountBarV1]:
        book: list[AccountBarV1] = []
        run_multi_market_v1(panel, strategy, costs, capital=capital, start=first, stop=stop, lines=lines, book=book)
        return book

    notes = [f"{view.series.instrument or view.series.label}: {note}" for view, left_out in views
             for note in data_notes_v1(sum(not c.complete for c in view.candles), len(view.candles), left_out)]
    return _Tested([item.name for item in panel.markets], panel.slots, runner, strategy.content_hash, notes, (SURVIVORS_V1,))


def prop_firm_test_v1(views: Sequence[ChartCandlesView], asked: Mapping[str, Any], result: Mapping[str, Any], rulebook: PropFirmRulebookV1, *,
                      days: int) -> dict[str, Any]:
    """The chosen version of a saved test (``asked`` and ``result`` as stored) from every possible first day of both parts."""
    known, data = [before_the_holdout_v1(view) for view in views], result["data"]
    several = "markets" in asked
    if (markets_hash_v1([view for view, _ in known]) if several else candles_hash_v1(known[0][0])) != data["candles_sha256"]:
        raise _refuse("candles_changed_since_the_test", "test_id", "The prices changed since this test was saved. Run it again in the builder and save it.")
    tested = _several_markets(known, asked) if several else _one_market(*known[0], asked, result)
    timeframe, tiers = known[0][0].timeframe, sorted({view.series.tier_ceiling for view in views})
    opens, step = tested.opens, timedelta(seconds=CHART_TIMEFRAMES_V1[timeframe])
    start, size = opens.index(datetime.fromisoformat(data["build_from"])), len(opens)
    cut = size if data["check_from"] is None else opens.index(datetime.fromisoformat(data["check_from"]))
    parts = [("build", start, cut), *([("check", cut, size)] if cut < size else [])]
    window = days * timedelta(days=1) // step
    starts = sum(max(0, stop - first - window) for _, first, stop in parts) * step // timedelta(days=1)
    every = max(1, -(-starts * window * len(views) // MAX_CANDLE_RUNS_V1))
    shown: list[dict[str, Any]] = []
    not_checked: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    notes: list[str] = []
    for name, first, stop in parts:
        try:
            found = simulate_prop_firm_v1(rulebook, opens, step, tested.runner, markets=tested.markets, days=days, first=first, stop=stop, every=every)
        except PropFirmSimulationRefused as refused:
            if name == "check" and refused.code == "no_whole_window":
                notes.append(f"The check part is too short for {days} trading days, so only the first part is shown.")
                continue
            raise _said(refused, days) from refused
        not_checked, limitations = found.not_checked, found.limitations
        shown.append(_part(name, found, opens[first], opens[stop - 1] + step))
    return {
        "version": PROP_FIRM_TEST_VERSION_V1, "simulation": PROP_FIRM_SIMULATION_VERSION_V1, "authority": "RESEARCH_ONLY",
        "rulebook": rulebook.payload(), "days": days, "every": every,
        "data": {"market": ", ".join(tested.markets), "timeframe": timeframe, 
                 "tier_ceiling": SYNTHETIC_TIER_V1 if SYNTHETIC_TIER_V1 in tiers else tiers[0], "candles_sha256": data["candles_sha256"]},
        "variant_hash": tested.identity, "parts": shown, "notes": [*_notes(shown, rulebook, every, not_checked), *notes, *tested.notes],
        "limitations": ["The rules of the strategy were chosen on the first part, so its result flatters them.", *tested.limitations, *limitations,
                        *dict.fromkeys(line for tier in tiers for line in price_ceiling_v1(tier))],
    }


def _notes(parts: Sequence[Mapping[str, Any]], rulebook: PropFirmRulebookV1, every: int, not_checked: Sequence[str]) -> list[str]:
    out = []
    fewest = min(part["separate_windows"] for part in parts)
    if fewest < _FEW_WINDOWS:
        out.append(f"Only {fewest} separate {'window fits' if fewest == 1 else 'windows fit'} into a part. So few can be luck, good or bad.")
    if every > 1:
        out.append(f"One of every {every} possible first days was tried, because all of them would take too long.")
    if rulebook.rules["profit_target"] == NOT_IN_RULEBOOK:
        out.append("These rules have no profit target, so no first day can reach one.")
    out += [f"{LABELS_V1[name]} was not checked. It could change these results." for name in not_checked]
    unresolved = sum(part["readings"]["at_closes"]["counts"][UNRESOLVED] for part in parts)
    if unresolved:
        out.append(f"{unresolved} first days are undecided, because the clocks change at the time a new trading day begins.")
    if all(reading["counts"][TARGET] == 0 for part in parts for reading in part["readings"].values()) and rulebook.rules["profit_target"] != NOT_IN_RULEBOOK:
        out.append("The target was never reached.")
    return out


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


class PropFirmTestRequest(BaseModel):
    """Every field may be absent so that it can be asked for by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    test_id: str | None = Field(default=None, max_length=36)
    days: str | None = Field(default=None, max_length=64)
    source: dict[str, Any] | None = None
    rules: dict[str, Any] | None = None


def prop_firm_refusal_v1(reasons: Sequence[PlanReason]) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "PROP_FIRM_TEST_REFUSED", "reasons": [reason.payload() for reason in reasons]})


def _days(raw: object, reasons: list[PlanReason]) -> int:
    value = read_number(raw, "days", "The number of trading days", "positive", reasons)
    if value is not None and (value != value.to_integral_value() or value > MAX_DAYS_V1):
        reasons.append(PlanReason("out_of_range", "days", f"The number of trading days must be a whole number up to {MAX_DAYS_V1}."))
        return 0
    return int(value or 0)


def prop_firm_test_router_v1(*, operator: Callable[..., Any], queries: Callable[..., Any], series_ref: Callable[[str, Any], ChartSeriesRefView],
                             research_root: Callable[[], Path | None], places: BoundedSemaphore,
                             saved: Callable[[Request, UUID], tuple[Mapping[str, Any], Mapping[str, Any]]]) -> APIRouter:
    """``saved`` gives request and result of a saved test; ``places`` are the few that all strategy tests share."""
    router = APIRouter()

    @router.post("/prop-firm/test")
    def test_rules(body: PropFirmTestRequest, request: Request, subject: str = Depends(operator), dashboard: Any = Depends(queries)) -> dict[str, Any]:
        reasons: list[PlanReason] = []
        test_id = None
        try:
            test_id = UUID(body.test_id or "")
        except ValueError:
            reasons.append(PlanReason("missing_input", "test_id", "Choose a saved test."))
        days, rulebook = _days(body.days, reasons), None
        try:
            rulebook = parse_rulebook_v1(body.rules or {}, body.source or {}, reader=subject, today=datetime.now(UTC).date())
        except PropFirmTestRefused as refused:
            reasons += refused.reasons
        if reasons or test_id is None or rulebook is None:
            raise prop_firm_refusal_v1(reasons)
        asked, result = saved(request, test_id)
        chosen, root = [series_ref(str(item), dashboard) for item in asked.get("markets") or [asked["series"]]], research_root()
        if root is None:
            raise HTTPException(status_code=503, detail="Research data plane is not configured.")
        if not places.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Other strategy tests are still running. Try again in a moment.")
        try:
            views = [read_test_candles_v1(series, root, str(asked["timeframe"])) for series in chosen]
            return prop_firm_test_v1(views, asked, result, rulebook, days=days)
        except (PropFirmTestRefused, RuleStrategyRefused) as refused:
            raise prop_firm_refusal_v1(refused.reasons) from refused
        except RuleStrategyEngineError as error:
            raise HTTPException(status_code=503, detail="The candles cannot be tested as recorded.") from error
        finally:
            places.release()

    return router


__all__ = [
    "MAX_CANDLE_RUNS_V1",
    "MAX_DAYS_V1",
    "PROP_FIRM_TEST_VERSION_V1",
    "PropFirmTestRefused",
    "PropFirmTestRequest",
    "parse_rulebook_v1",
    "prop_firm_refusal_v1",
    "prop_firm_test_router_v1",
    "prop_firm_test_v1",
]
