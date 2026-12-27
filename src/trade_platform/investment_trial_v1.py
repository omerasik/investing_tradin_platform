"""One investment rule on real companies, declared before its result, next to simple alternatives. ``RESEARCH_ONLY``.

Pure: no I/O, no clock, no provider. ``investment_backtest_v1`` chooses and ``multi_market_engine_v1`` trades; this module fixes what
is asked before anybody looks, holds all accounts to the same days, money and costs, and writes down what every decision knew.

The declaration
---------------
Rule, period, splits, money, cost scenarios, number of wrong runs and level belong to one document. Its hash, together with the versions of
the engines, is the identity of the trial. Every scenario and every alternative is reported, whatever it shows. Costs are scenarios
and nobody's real costs: the declaration has to name them, and the first must be free of costs so that gross and net stay apart.

The accounts
------------
* ``strategy``: the declared rule.
* ``eligible_equal``: equal parts of the companies that had every figure on the day of the decision, on the same days. The difference
  to it is what *choosing* did; the difference between it and the fund is what the list did.
* ``all_equal``: equal parts of every company of the list, on the same days.
* ``fund``: the benchmark bought once and kept.

All start with the same money at the close of the first decision, buy at the next open and sell at the last close. Cash earns nothing,
because no admissible rate is on file. Ratios therefore use a rate of zero and are not those of a textbook.

The verdict
-----------
``NOT_SHOWN`` unless the choice beats the wrong runs at the declared level *and* the account beats ``eligible_equal`` and the fund in
every cost scenario. Even then it is only ``WORTH_NEW_EVIDENCE``. A list made today of companies that are large today can never show
more, so no result of this module is a validation.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from itertools import pairwise
from typing import Any, Final

from .corporate_actions import CorporateActionType
from .fundamentals_ratio_engine_v1 import (
    CONCEPT_MAP_VERSION,
    DurationClassV1,
    LineItemV1,
    resolve_line_items_v1,
)
from .investment_backtest_v1 import (
    INVESTMENT_ENGINE_VERSION_V1,
    CompanyPanelV1,
    CompanyV1,
    DecisionV1,
    InvestmentRunV1,
    InvestmentStrategyV1,
    choosing_luck_v1,
    company_panel_v1,
    decide_investments_v1,
    parse_investment_strategy_v1,
    run_investment_v1,
)
from .multi_market_engine_v1 import (
    CHOSEN_LATER,
    MULTI_MARKET_ENGINE_VERSION_V1,
    MultiMarketRunV1,
    trade_targets_v1,
)
from .multi_market_luck_v1 import MAX_RUNS_V1, MIN_RUNS_V1
from .nyse_calendar_v1 import NEW_YORK_V1
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    RuleStrategyEngineError,
    buy_and_hold_v1,
    measures_v1,
    parse_costs_v1,
)
from .session_bars_v1 import SessionCalendarV1
from .strategy_lab_study_v1 import identity_hash_v1

TRIAL_SCHEMA_V1: Final = "investment-trial-v1"
REPORT_SCHEMA_V1: Final = "investment-trial-report-v1"
#: Raise it when anything in this module or in ``session_bars_v1`` can change a result.
TRIAL_VERSION_V1: Final = "investment-trial-engine-v1"
#: A yearly number of shares that moves further than this without a recorded split means that a split is missing.
SHARE_JUMP_V1: Final = Decimal("1.5")
NOT_SHOWN: Final = "NOT_SHOWN"
WORTH_NEW_EVIDENCE: Final = "WORTH_NEW_EVIDENCE"
TRIAL_LIMITATIONS_V1: Final[tuple[str, ...]] = (
    "The companies were chosen today because they are large and known today. Whoever chooses that way has already seen who won.",
    "Two years and a handful of decisions cannot tell skill from luck, however good or bad the result looks.",
    "The costs are invented scenarios, not the costs of a broker. Taxes, currency changes and the interest on cash are missing.",
    "Every order is filled at the opening price of the next session, in parts of shares, without moving the price.",
    "The provider does not say whether its daily opening price is that of the exchange's opening auction.",
    "The figures of the companies are rounded to two digits, because exact ones would give away the provider's prices.",
)

_FIELDS: Final = frozenset({"schema", "strategy", "why", "known_beforehand", "company_list_sha256", "fund", "first", "last", "splits_from",
                            "capital",
                                                       "costs", "wrong_runs", "seed", "level"})
_ZERO, _ONE = Decimal(0), Decimal(1)
_PLACES: Final = Decimal("0.0000000001")


@dataclass(frozen=True, slots=True)
class InvestmentTrialV1:
    document: Mapping[str, Any]
    strategy: InvestmentStrategyV1
    first: date
    last: date
    splits_from: date
    capital: Decimal
    costs: tuple[tuple[str, CostAssumptionsV1], ...]
    wrong_runs: int
    seed: int
    level: Decimal
    identity: str


def parse_investment_trial_v1(raw: Mapping[str, Any]) -> InvestmentTrialV1:
    """Check a declaration completely. Nothing has a default."""
    if not isinstance(raw, Mapping) or raw.get("schema") != TRIAL_SCHEMA_V1 or set(raw) != _FIELDS:
        raise RuleStrategyEngineError("trial_fields_do_not_match")
    strategy = parse_investment_strategy_v1(raw["strategy"])
    try:
        first, last = date.fromisoformat(raw["first"]), date.fromisoformat(raw["last"])
        splits_from = date.fromisoformat(raw["splits_from"])
        capital, level = Decimal(raw["capital"]), Decimal(raw["level"])
        runs, seed = int(raw["wrong_runs"]), int(raw["seed"])
        costs = tuple((str(item["name"]), parse_costs_v1({**item, "long_carry_percent_per_year": "0", "short_carry_percent_per_year": "0"}))
                      for item in raw["costs"])
    except (ValueError, TypeError, KeyError, ArithmeticError) as error:
        raise RuleStrategyEngineError("trial_unreadable") from error
    if not splits_from <= first < last or not capital.is_finite() or capital <= 0 or not 0 < level <= Decimal("0.05") or not MIN_RUNS_V1 <= runs <= MAX_RUNS_V1:
        raise RuleStrategyEngineError("trial_out_of_range")
    if len(costs) < 2 or costs[0][1].per_side != 0 or any(a[1].per_side >= b[1].per_side for a, b in pairwise(costs)):
        raise RuleStrategyEngineError("costs_must_start_at_zero_and_rise")
    identity = identity_hash_v1({"trial": dict(raw), "strategy": strategy.content_hash, "versions": [
        TRIAL_VERSION_V1, INVESTMENT_ENGINE_VERSION_V1, MULTI_MARKET_ENGINE_VERSION_V1, ENGINE_VERSION_V1, CONCEPT_MAP_VERSION]})
    return InvestmentTrialV1(raw, strategy, first, last, splits_from, capital, costs, runs, seed, level, identity)


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------


def _periods(run: RuleRunV1, name: str) -> list[list[str]]:
    """Net return of every month (``%Y-%m``) or year (``%Y``), by the days of New York."""
    ends: dict[str, Decimal] = {}
    for at, value in zip(run.times, run.equity, strict=True):
        ends[at.astimezone(NEW_YORK_V1).strftime(name)] = value
    out, before = [], run.capital
    for period, value in ends.items():
        out.append([period, _text(value / before - 1)])
        before = value
    return out


def _text(value: Decimal) -> str:
    return format(value.quantize(_PLACES, rounding=ROUND_HALF_EVEN), "f")


def _rough(value: Decimal) -> str:
    """Two digits: profit and shares are public, so an exact earnings yield is an exact price."""
    return format(value.quantize(Decimal(1).scaleb(value.adjusted() - 1)), "f")


def _fall(run: RuleRunV1) -> dict[str, Any]:
    """The deepest fall by closes: from which day, to which, and when it was made good (None: not until the end)."""
    peak, peak_at = run.capital, run.started_at
    deepest, found = _ZERO, (run.started_at, run.started_at)
    for at, value in zip(run.times, run.equity, strict=True):
        if value >= peak:
            peak, peak_at = value, at
        elif 1 - value / peak > deepest:
            deepest, found = 1 - value / peak, (peak_at, at)
    top = next((value for at, value in zip(run.times, run.equity, strict=True) if at == found[0]), run.capital)
    back = next((at for at, value in zip(run.times, run.equity, strict=True) if at > found[1] and value >= top), None)
    return {"part": _text(deepest), "from": _day(found[0]), "lowest": _day(found[1]), "made_good": None if back is None else _day(back),
            "days_until_made_good": None if back is None else (back - found[0]).days}


def _day(at: datetime) -> str:
    return at.astimezone(NEW_YORK_V1).date().isoformat()


def account_view_v1(run: RuleRunV1, *, every_day: bool) -> dict[str, Any]:
    """What a person wants to know about an account. ``every_day`` False keeps the value at the end of every month only.

    ``turnover_per_year``: everything bought and everything sold, the first purchase and the last sale included, by the money at the start."""
    with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
        found = measures_v1(run)
        daily = [value / before - 1 for before, value in zip((run.capital, *run.equity), run.equity, strict=False)]
        average = sum(daily, _ZERO) / len(daily)
        swings = (sum(((item - average) ** 2 for item in daily), _ZERO) / len(daily)).sqrt() * run.bars_per_year.sqrt()
        years = Decimal((run.times[-1] - run.started_at).total_seconds()) / (365 * 86_400)
        months = _periods(run, "%Y-%m")
        ordered = sorted(months[1:] or months, key=lambda item: Decimal(item[1]))  # the first one is only the day of the start
        points = [[_day(at), _text(value)] for at, value in zip(run.times, run.equity, strict=True)]
        if not every_day:
            points = [point for point, after in zip(points, [*points[1:], ["", ""]], strict=True) if point[0][:7] != after[0][:7]]
        return {
            "start_value": _text(run.capital), "end_value": _text(run.equity[-1]), "net_return": str(found["net_return"]),
            "yearly_return": _maybe(found["yearly_return"]), "swings_per_year": _text(swings), "sharpe": _maybe(found["sharpe"]),
            "sortino": _maybe(found["sortino"]), "calmar": _maybe(found["calmar"]), "deepest_fall": _fall(run),
            "trading_cost": str(found["trading_cost"]), "turnover_per_year": _text(run.turnover / run.capital / years),
            "months": months, "years": _periods(run, "%Y"), "worst_month": ordered[0], "best_month": ordered[-1], "values": points}


def _maybe(value: Decimal | int | None) -> str | None:
    return None if value is None else str(value)


# ---------------------------------------------------------------------------
# The trial
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TrialDataV1:
    """``companies`` and ``fund`` must end at the last day of the declaration. ``evidence`` names what was read, by its hashes."""

    calendar: SessionCalendarV1
    companies: tuple[CompanyV1, ...]
    industries: Mapping[str, str]
    fund_name: str
    fund: BarSeriesV1
    known_at: datetime
    evidence: Mapping[str, Any]


def trial_symbols_v1(data: TrialDataV1) -> list[str]:
    """Every share whose prices the trial reads, and the fund it is measured against (for the shared register)."""
    return sorted({*(company.name for company in data.companies), data.fund_name})


def run_investment_trial_v1(trial: InvestmentTrialV1, data: TrialDataV1) -> dict[str, Any]:
    """Every account in every cost scenario, the record of the decisions, and the verdict that was declared."""
    days = [opened.astimezone(NEW_YORK_V1).date() for opened, _ in data.calendar.sessions]
    if days[0] != trial.first or days[-1] != trial.last:
        raise RuleStrategyEngineError("calendar_is_not_the_declared_period")
    if data.fund.open_at != tuple(opened.astimezone(UTC) for opened, _ in data.calendar.sessions):
        raise RuleStrategyEngineError("fund_does_not_have_every_session")
    _refuse_unknown_splits(trial, data)
    where = company_panel_v1(data.calendar, data.companies, chosen=CHOSEN_LATER, currency="USD", known_at=data.known_at)
    decided = decide_investments_v1(where, trial.strategy)
    start = next((slot for slot in sorted(decided) if decided[slot].held), None)
    if start is None:
        raise RuleStrategyEngineError("no_decision_with_enough_companies")

    scenarios = []
    main: InvestmentRunV1 | None = None
    beaten = True
    for name, costs in trial.costs:
        found = run_investment_v1(where, trial.strategy, costs, capital=trial.capital, start=start)
        with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
            eligible = {slot: dict.fromkeys(item.measured, _ONE / len(item.measured)) if item.measured else {}
                        for slot, item in found.decisions.items()}
        equal = trade_targets_v1(where.panel, eligible, costs, capital=trial.capital, identity="every-eligible-company", start=start)
        fund = _fund(data.fund, costs, trial.capital, start)
        if not found.run.account.times == equal.account.times == found.everyone.account.times == fund.times:
            raise RuleStrategyEngineError("accounts_do_not_share_their_days")
        beaten = beaten and found.run.account.equity[-1] > max(equal.account.equity[-1], fund.equity[-1])
        scenarios.append({"name": name, "costs": costs.payload(), "per_side": str(costs.per_side), "accounts": {
            "strategy": account_view_v1(found.run.account, every_day=True), "eligible_equal": account_view_v1(equal.account, every_day=True),
            "all_equal": account_view_v1(found.everyone.account, every_day=True), "fund": account_view_v1(fund, every_day=False)}})
        main = found if main is None or name == trial.costs[1][0] else main
    assert main is not None  # nosec B101 - at least two scenarios were declared
    luck = choosing_luck_v1(where, trial.strategy, trial.costs[1][1], capital=trial.capital, runs=trial.wrong_runs, seed=trial.seed, start=start)
    reasons = [reason for reason, true in (("CHOICE_NOT_BETTER_THAN_LUCK", luck.chance > trial.level),
                                           ("NOT_BETTER_THAN_THE_SIMPLE_ACCOUNTS", not beaten)) if true]
    result = {
        "schema": REPORT_SCHEMA_V1, "authority": "RESEARCH_ONLY", "kind": "RETROSPECTIVE_AND_EXPLORATORY", "trial": trial.identity,
        "declaration": dict(trial.document), "evidence": dict(data.evidence), "from": _day(where.panel.closes[start]), "to": str(trial.last),
        "fund": data.fund_name, "scenarios": scenarios, "main_scenario": trial.costs[1][0],
        "luck": {"runs": luck.runs, "as_good": luck.as_good, "chance": str(luck.chance), "typical_net_return": _text(luck.typical_net_return)},
        "verdict": NOT_SHOWN if reasons else WORTH_NEW_EVIDENCE, "reasons": reasons, "with_every_figure": _maybe(main.with_figures),
        "disappeared": main.disappeared, "contributions": _contributions(main.run, data.industries, trial.capital),
        "decisions": _record(where, trial.strategy, main.decisions), "limitations": [*TRIAL_LIMITATIONS_V1, *main.limitations]}
    return {**result, "content_hash": identity_hash_v1(result)}


def _refuse_unknown_splits(trial: InvestmentTrialV1, data: TrialDataV1) -> None:
    """A price after a split times a number of shares before it is wrong by the whole ratio, and the company looks cheap or dear.

    So splits must reach back to the oldest report that can be used, and no yearly number of shares may jump without one. The second
    looks at later reports, but only to refuse the data, never to decide."""
    since = datetime(trial.splits_from.year, trial.splits_from.month, trial.splits_from.day, tzinfo=NEW_YORK_V1)
    oldest = trial.first - timedelta(days=trial.strategy.oldest_report_days)
    if trial.splits_from > oldest:
        raise RuleStrategyEngineError("splits_do_not_reach_back_to_the_oldest_report")
    for company in data.companies:
        before = None
        for end in sorted({fact.filing.reporting_period_end for fact in company.facts if fact.filing.form_type.removesuffix("/A") == "10-K"}):
            line = next(item.resolved for item in resolve_line_items_v1(
                company.facts, instrument_id=company.instrument_id, period_end=end, duration_class=DurationClassV1.ANNUAL,
                effective_at=data.known_at, known_at=data.known_at) if item.line_item is LineItemV1.SHARES_OUTSTANDING)
            if line is None or line.accepted_at < since or line.value <= 0:
                continue
            if before is not None:
                expected = before.value
                for action in company.actions:
                    if action.action_type is CorporateActionType.SPLIT and before.accepted_at < action.effective_at <= line.accepted_at:
                        assert action.ratio is not None  # nosec B101 - validated with the prices
                        expected *= action.ratio
                if max(line.value / expected, expected / line.value) >= SHARE_JUMP_V1:
                    raise RuleStrategyEngineError(f"number_of_shares_jumps_without_a_split:{company.name}")
            before = line


def _fund(bars: BarSeriesV1, costs: CostAssumptionsV1, capital: Decimal, start: int) -> RuleRunV1:
    """Bought at the open after the first decision. The day of that decision is in it as for the others: with the money in cash."""
    run = buy_and_hold_v1(bars, costs, capital=capital, start=start + 1)
    return replace(run, times=(bars.close_at[start], *run.times), equity=(capital, *run.equity), held=(0, *run.held), started_at=bars.open_at[start])


def _contributions(run: MultiMarketRunV1, industries: Mapping[str, str], capital: Decimal) -> dict[str, list[list[str]]]:
    """Net gain by company and by industry, as a part of the money at the start. They add up to the net return."""
    names: dict[str, Decimal] = defaultdict(Decimal)
    for name, trade in zip(run.markets, run.account.trades, strict=True):
        names[name] += trade.net / capital
    kinds: dict[str, Decimal] = defaultdict(Decimal)
    for name, part in names.items():
        kinds[industries.get(name) or "not named"] += part

    def ordered(found: Mapping[str, Decimal]) -> list[list[str]]:
        return [[name, _text(part)] for name, part in sorted(found.items(), key=lambda item: (-item[1], item[0]))]

    return {"companies": ordered(names), "industries": ordered(kinds)}


def _record(where: CompanyPanelV1, strategy: InvestmentStrategyV1, decisions: Mapping[int, DecisionV1]) -> list[dict[str, Any]]:
    """Every decision with the report and the figures it knew, and why a company could not take part."""
    names = [company.name for company in where.companies]
    out = []
    order = sorted(decisions)
    before: Sequence[int] = ()
    for number, slot in enumerate(order):
        item, at = decisions[slot], where.panel.closes[slot]
        until = order[number + 1] if number + 1 < len(order) else where.panel.size - 1
        rows = []
        for market in item.listed:
            known = item.figures.get(market, {})
            seen = [fact.filing for fact in where.companies[market].facts
                    if fact.filing.research_available_at <= at and fact.filing.form_type.removesuffix("/A") == "10-K"]
            newest = max(seen, key=lambda filing: (filing.reporting_period_end, filing.accepted_at), default=None)
            rows.append({
                "company": names[market], "held": market in item.held,
                "figures": {name if not sessions else f"{name}:{sessions}": _rough(value) for (name, sessions), value in sorted(known.items())},
                "missing": [name for name, sessions in strategy.figures if (name, sessions) not in known],
                "report": None if newest is None else {
                    "accession": newest.filing_id, "form": newest.form_type, "year_end": str(newest.reporting_period_end),
                    "accepted_at": newest.accepted_at.astimezone(UTC).isoformat(), "usable_from": newest.research_available_at.astimezone(UTC).isoformat()}})
        out.append({
            "decided_at": at.astimezone(UTC).isoformat(), "filled_at": where.panel.slots[slot + 1].astimezone(UTC).isoformat(),
            "held": [names[market] for market in item.held], "bought": [names[market] for market in item.held if market not in before],
            "sold": [names[market] for market in before if market not in item.held], "part_each": _text(_ONE / strategy.count),
            "parts_before_the_next": _parts(where, item.held, strategy.count, slot + 1, until), "companies": rows})
        before = item.held
    return out


def _parts(where: CompanyPanelV1, held: Sequence[int], count: int, bought: int, until: int) -> dict[str, str]:
    """How the parts have moved apart at the close of slot ``until``, from the prices alone. Free places stay in cash."""
    worth = {}
    for market in held:
        bars = where.panel.markets[market].bars
        first, last = where.panel.at[market][bought], where.panel.at[market][until]
        if first is None or last is None:
            continue
        worth[where.companies[market].name] = bars.close[last] / bars.open[first] / count
    total = sum(worth.values(), Decimal(count - len(worth)) / count)
    return {name: format(value / total, ".3f") for name, value in worth.items()}


__all__ = ["NOT_SHOWN", "REPORT_SCHEMA_V1", "TRIAL_LIMITATIONS_V1", "TRIAL_SCHEMA_V1", "WORTH_NEW_EVIDENCE", "InvestmentTrialV1",
           "TrialDataV1", "account_view_v1", "parse_investment_trial_v1", "run_investment_trial_v1"]
