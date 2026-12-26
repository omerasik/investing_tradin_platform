"""Investment rules on annual reports and prices, tested with what was known on the day of every decision.

``RESEARCH_ONLY``. Pure: no I/O, no clock, no provider. Companies, filings, prices and corporate actions come from the
caller. The rules choose companies; ``multi_market_engine_v1`` trades them, with the same account, the same costs and the
same simple alternative (equal parts of every company) as every other strategy over several markets.

What was known
--------------
* A decision is made at the close of the last session of a month, a quarter or a year and filled at the next open.
* A report counts from the moment it became available to research (``research_available_at``), never from the end of its
  year. A correction counts from its own moment, so the test sees the figures that were later corrected.
* ``known_at`` is when this platform had learned the filings, which is long after the tested years. It decides what may be
  used at all, not what was known on the day of a decision. The result is therefore retrospective.
* The newest annual report (10-K) is used. One older than ``oldest_report_days``, counted from the end of its year, is not.

Figures
-------
* Margins, returns on capital, debt and growth are those of ``fundamentals_ratio_engine_v1`` with all of its refusals.
* A price is compared with a figure as "figure / market value". A loss gives a negative number and stays in its right place
  at the end of the list; "price / earnings" would have no value there.
* Market value is the price as it was traded times the shares of the report. A split after the report was filed multiplies
  the shares; one before it is already in the report.
* A company without one of the figures that the rules need is left out of that decision. Nothing is estimated. How many
  companies had all figures is part of the result.

Choosing
--------
Companies that fulfil every condition are ranked by every figure of ``rank_by``; the ranks are added, and equal figures
share a rank. The first ``count`` are held, each with the same part. Free places stay in cash. A company that is held stays
while it is within the first ``keep``.

Delisted companies
------------------
A list without companies that disappeared makes every result too good. The result counts the companies whose prices ended
and says so when there is none, whatever the list claims about itself.
"""

from __future__ import annotations

import random
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any, Final

from .corporate_actions import CorporateAction, CorporateActionType
from .fundamentals_ratio_engine_v1 import (
    DurationClassV1,
    LineItemV1,
    RatioStatusV1,
    compute_ratio_set_v1,
    resolve_line_items_v1,
)
from .multi_market_engine_v1 import (
    MAX_MARKETS_V1,
    MarketPanelV1,
    MarketV1,
    MultiMarketRunV1,
    ReaderV1,
    TargetsV1,
    market_panel_v1,
    trade_targets_v1,
)
from .multi_market_luck_v1 import MAX_RUNS_V1, MIN_RUNS_V1, LuckV1, luck_v1, measured_v1
from .pit_fundamentals import AvailableFilingFact
from .rule_strategy_engine_v1 import CostAssumptionsV1, RuleStrategyEngineError, feature_line_v1
from .rule_strategy_v1 import MAX_LENGTH_V1
from .session_bars_v1 import SessionCalendarV1, SessionPriceV1, session_bars_v1
from .strategy_lab_study_v1 import identity_hash_v1

INVESTMENT_STRATEGY_SCHEMA_V1: Final = "investment-strategy-v1"
INVESTMENT_ENGINE_VERSION_V1: Final = "investment-backtest-v1"
MAX_FIGURES_V1: Final = 5

#: Figures of a report alone, by the name of their ratio in ``fundamentals_ratio_engine_v1``.
REPORT_FIGURES_V1: Final[Mapping[str, str]] = {
    "revenue_growth": "revenue_growth_yoy", "profit_growth": "net_income_growth_yoy", "gross_margin": "gross_margin",
    "operating_margin": "operating_margin", "net_margin": "net_margin", "return_on_equity": "roe_annual_ending_equity",
    "return_on_capital": "roic_annual_ending_capital", "current_ratio": "current_ratio",
    "debt_to_equity": "long_term_debt_to_equity", "interest_coverage": "interest_coverage",
}
#: Figures of a report as a part of the market value.
VALUE_FIGURES_V1: Final[tuple[str, ...]] = ("earnings_yield", "book_to_price", "sales_to_price", "free_cash_flow_yield")
#: Figures of the price alone, over a stated number of sessions, in percent.
PRICE_FIGURES_V1: Final[Mapping[str, str]] = {"price_change": "return_percent", "price_swings": "volatility_percent"}

NONE_DISAPPEARED_V1: Final = (
    "No company in this list was delisted. Real lists always lose some, so the result is probably too good.")
INVESTMENT_LIMITATIONS_V1: Final[tuple[str, ...]] = (
    "The moment at which a report became known is worked out from its filing time. The authority does not publish it.",
    "Only annual reports are used. A company can look unchanged for up to a year.",
)

_ZERO, _ONE = Decimal(0), Decimal(1)
_PRECISION: Final = 50
_PERIODS: Final = {"month": 1, "quarter": 3, "year": 12}
_ITEMS: Final = {"earnings_yield": LineItemV1.NET_INCOME, "book_to_price": LineItemV1.EQUITY, "sales_to_price": LineItemV1.REVENUE}

#: A figure and the number of sessions it needs; 0 for one that comes from a report.
FigureV1 = tuple[str, int]


# ---------------------------------------------------------------------------
# Companies
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompanyV1:
    """``instrument_id`` ties filings and corporate actions to the prices. ``listed_at`` as in :class:`MarketV1`."""

    name: str
    instrument_id: str
    listed_at: datetime
    prices: tuple[SessionPriceV1, ...] = field(repr=False)
    actions: tuple[CorporateAction, ...] = field(repr=False)
    facts: tuple[AvailableFilingFact, ...] = field(repr=False)
    confirmed_jumps: frozenset[datetime] = field(default=frozenset(), repr=False)


@dataclass(frozen=True, slots=True)
class CompanyPanelV1:
    """The companies in the order of the markets of ``panel``."""

    panel: MarketPanelV1
    companies: tuple[CompanyV1, ...]
    currency: str
    known_at: datetime
    closes: tuple[Mapping[datetime, Decimal], ...] = field(repr=False)  # as traded, by the opening time of the session


def company_panel_v1(calendar: SessionCalendarV1, companies: Sequence[CompanyV1], *, chosen: str, currency: str,
                     known_at: datetime) -> CompanyPanelV1:
    if known_at.tzinfo is None or known_at < calendar.sessions[-1][1]:
        raise RuleStrategyEngineError("known_before_the_last_session")
    markets, closes = {}, {}
    for company in companies:
        if any(item.instrument_id != company.instrument_id for item in company.actions) or any(
                item.filing.instrument_id != company.instrument_id for item in company.facts):
            raise RuleStrategyEngineError(f"records_of_another_company:{company.name}")
        try:
            bars = session_bars_v1(calendar, company.prices, company.actions, currency=currency, confirmed_jumps=company.confirmed_jumps)
        except RuleStrategyEngineError as error:
            raise RuleStrategyEngineError(f"{error}:{company.name}") from error
        markets[company.name] = MarketV1(company.name, bars, company.listed_at)
        closes[company.name] = {price.opened.astimezone(UTC): price.close for price in company.prices}
    if len(markets) != len(companies):
        raise RuleStrategyEngineError("market_named_twice")
    panel = market_panel_v1(list(markets.values()), chosen=chosen, calendar=calendar)
    by_name = {company.name: company for company in companies}
    names = [market.name for market in panel.markets]
    return CompanyPanelV1(panel, tuple(by_name[name] for name in names), currency, known_at, tuple(closes[name] for name in names))


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InvestmentStrategyV1:
    name: str
    note: str
    document: Mapping[str, Any] = field(repr=False)  # canonical, without name and note
    rank_by: tuple[tuple[FigureV1, bool], ...]  # True: the highest is the best
    conditions: tuple[tuple[FigureV1, str, Decimal], ...]
    count: int
    keep: int
    months: int
    oldest_report_days: int
    minimum_companies: int
    content_hash: str

    @property
    def figures(self) -> tuple[FigureV1, ...]:
        return tuple(sorted({*(figure for figure, _ in self.rank_by), *(figure for figure, _, _ in self.conditions)}))


_FIELDS: Final = frozenset({"schema", "name", "note", "rank_by", "conditions", "count", "keep", "decide_every", "oldest_report_days",
                            "minimum_companies"})


def parse_investment_strategy_v1(raw: Mapping[str, Any]) -> InvestmentStrategyV1:
    """Check a declaration completely; raises ``RuleStrategyRefused`` with the reasons. Nothing is assumed.

    ``rank_by`` is a list of ``{"figure", "sessions", "prefer"}`` and ``conditions`` one of ``{"figure", "sessions", "op",
    "value"}``. ``sessions`` is a number for a figure of the price and ``None`` for every other one.
    """
    read = ReaderV1()
    if not isinstance(raw, Mapping) or raw.get("schema") != INVESTMENT_STRATEGY_SCHEMA_V1:
        read.refuse("schema_unknown", "schema", f"The schema must be {INVESTMENT_STRATEGY_SCHEMA_V1}.")
        read.stop()
    if set(raw) != _FIELDS:
        read.refuse("fields_do_not_match", "schema", "Missing or unknown: " + ", ".join(sorted(map(str, set(raw) ^ _FIELDS))) + ".")
        read.stop()
    name, note = raw["name"], raw["note"]
    if not isinstance(name, str) or len(name) > 120 or not isinstance(note, str) or len(note) > 2_000:
        read.refuse("text_too_long", "name", "The name can have 120 characters and the note 2,000.")
    ranks, conditions = raw["rank_by"], raw["conditions"]
    if not isinstance(ranks, list) or not 1 <= len(ranks) <= MAX_FIGURES_V1:
        read.refuse("out_of_range", "rank_by", f"Rank by 1 to {MAX_FIGURES_V1} figures.")
        ranks = []
    if not isinstance(conditions, list) or len(conditions) > MAX_FIGURES_V1:
        read.refuse("out_of_range", "conditions", f"At most {MAX_FIGURES_V1} conditions.")
        conditions = []

    rank_by: list[tuple[FigureV1, bool]] = []
    for index, item in enumerate(ranks):
        where = f"rank_by.{index}"
        item = read.table(item, where, {"figure", "sessions", "prefer"})
        if item["prefer"] not in ("highest", "lowest"):
            read.refuse("choice_unknown", f"{where}.prefer", "Say whether the highest or the lowest figure is preferred.")
        rank_by.append((_figure(read, item, where), item["prefer"] == "highest"))
    if len({figure for figure, _ in rank_by}) != len(rank_by):
        read.refuse("named_twice", "rank_by", "A figure can be used once in the ranking.")
    checked: list[tuple[FigureV1, str, Decimal]] = []
    for index, item in enumerate(conditions):
        where = f"conditions.{index}"
        item = read.table(item, where, {"figure", "sessions", "op", "value"})
        if item["op"] not in (">", "<"):
            read.refuse("choice_unknown", f"{where}.op", "A condition is > or <.")
        checked.append((_figure(read, item, where), str(item["op"]),
                        read.number(item["value"], f"{where}.value", "The limit", low=-1_000_000, high=1_000_000)))
    count = read.whole(raw["count"], "count", "The number of companies", low=1, high=MAX_MARKETS_V1)
    keep = read.whole(raw["keep"], "keep", "The rank down to which a company is kept", low=1, high=MAX_MARKETS_V1)
    if keep < count:
        read.refuse("out_of_range", "keep", "The rank to keep must not be smaller than the number of companies.")
    if raw["decide_every"] not in _PERIODS:
        read.refuse("choice_unknown", "decide_every", "Decide every month, quarter or year.")
    oldest = read.whole(raw["oldest_report_days"], "oldest_report_days", "The oldest usable report in days", low=1, high=3_650)
    minimum = read.whole(raw["minimum_companies"], "minimum_companies", "The smallest number of companies with all figures", low=2,
                         high=MAX_MARKETS_V1)
    read.stop()

    def words(figure: FigureV1) -> dict[str, Any]:
        return {"figure": figure[0], "sessions": str(figure[1]) if figure[1] else None}

    checked.sort(key=lambda item: (item[0], item[1], item[2]))  # neither order changes the meaning
    rank_by.sort()
    document = {
        "schema": INVESTMENT_STRATEGY_SCHEMA_V1, "rank_by": [{**words(f), "prefer": "highest" if up else "lowest"} for f, up in rank_by],
        "conditions": [{**words(f), "op": op, "value": format(value.normalize(), "f")} for f, op, value in checked],
        "count": str(count), "keep": str(keep), "decide_every": raw["decide_every"], "oldest_report_days": str(oldest),
        "minimum_companies": str(minimum)}
    return InvestmentStrategyV1(name, note, document, tuple(rank_by), tuple(checked), count, keep, _PERIODS[raw["decide_every"]], oldest,
                                minimum, identity_hash_v1(document))


def _figure(read: ReaderV1, item: Mapping[str, Any], where: str) -> FigureV1:
    name = item["figure"]
    if name in PRICE_FIGURES_V1:
        low = 2 if name == "price_swings" else 1
        return name, read.whole(item["sessions"], f"{where}.sessions", "The number of sessions", low=low, high=MAX_LENGTH_V1)
    if name not in REPORT_FIGURES_V1 and name not in VALUE_FIGURES_V1:
        read.refuse("choice_unknown", f"{where}.figure", "This figure does not exist.")
        return "", 0
    if item["sessions"] is not None:
        read.refuse("fields_do_not_match", f"{where}.sessions", "Only a figure of the price has a number of sessions.")
    return str(name), 0


# ---------------------------------------------------------------------------
# What was known
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Report:
    """The figures of the newest annual report at some moment. ``per_value``: amounts to divide by the market value."""

    year_end: datetime
    figures: Mapping[str, Decimal]
    per_value: Mapping[str, Decimal]
    shares: Decimal | None
    shares_filed_at: datetime


class _Company:
    """One company and what was known about it. A report is read once for every moment at which something new was filed."""

    def __init__(self, where: CompanyPanelV1, market: int) -> None:
        self.company, self.known_at, self.currency = where.companies[market], where.known_at, where.currency
        self.facts = [fact for fact in self.company.facts if fact.filing.ingested_at <= where.known_at]
        self.news = sorted({fact.filing.research_available_at for fact in self.facts})
        self.read: dict[int, _Report | None] = {}

    def report(self, at: datetime) -> _Report | None:
        number = bisect_right(self.news, at)
        if number not in self.read:
            self.read[number] = self._read(self.news[number - 1]) if number else None
        return self.read[number]

    def _read(self, at: datetime) -> _Report | None:
        ends = [fact.filing.reporting_period_end for fact in self.facts
                if fact.filing.research_available_at <= at and fact.filing.form_type.removesuffix("/A") == "10-K"
                and 350 <= (fact.filing.reporting_period_end - fact.filing.reporting_period_start).days + 1 <= 380]
        if not ends:
            return None
        end, asked = max(ends), self.company.instrument_id
        ratios = compute_ratio_set_v1(self.facts, instrument_id=asked, period_end=end, duration_class=DurationClassV1.ANNUAL,
                                      effective_at=at, known_at=self.known_at)
        lines = {line.line_item: line.resolved for line in resolve_line_items_v1(
            self.facts, instrument_id=asked, period_end=end, duration_class=DurationClassV1.ANNUAL, effective_at=at, known_at=self.known_at)}
        values = {result.ratio_id: result for result in ratios.results if result.status is RatioStatusV1.AVAILABLE and result.value is not None}
        figures = {name: value for name, ratio in REPORT_FIGURES_V1.items()
                   if ratio in values and (value := values[ratio].value) is not None}
        amounts = {name: line.value for name, item in _ITEMS.items()
                   if (line := lines[item]) is not None and line.currency == self.currency}
        free = values.get("free_cash_flow")
        if free is not None and free.value is not None and {part.currency for part in free.inputs} == {self.currency}:
            amounts["free_cash_flow_yield"] = free.value
        shares = lines[LineItemV1.SHARES_OUTSTANDING]
        return _Report(datetime(end.year, end.month, end.day, tzinfo=UTC), figures, amounts, None if shares is None else shares.value,
                       at if shares is None else shares.accepted_at)

    def market_value(self, report: _Report, price: Decimal, at: datetime) -> Decimal | None:
        if report.shares is None:
            return None
        value = report.shares * price
        for action in self.company.actions:
            if action.action_type is CorporateActionType.SPLIT and report.shares_filed_at < action.effective_at <= at:
                assert action.ratio is not None  # nosec B101 - validated with the prices
                value *= action.ratio
        return value


# ---------------------------------------------------------------------------
# Deciding
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DecisionV1:
    """Companies by their number in the panel. ``measured``: listed, with every figure that the rules need."""

    listed: tuple[int, ...]
    measured: tuple[int, ...]
    held: tuple[int, ...]
    #: What was known of every listed company, for the record. ``held`` follows from it.
    figures: Mapping[int, Mapping[FigureV1, Decimal]] = field(default_factory=dict, repr=False, compare=False)


DecisionsV1 = dict[int, DecisionV1]


def decision_slots_v1(panel: MarketPanelV1, months: int, *, start: int = 0, stop: int | None = None) -> list[int]:
    """The last session of every period of ``months`` calendar months, by the dates of the calendar itself."""
    if panel.calendar is None:
        raise RuleStrategyEngineError("companies_need_a_calendar")
    end = panel.size if stop is None else stop
    if not 0 <= start < end <= panel.size or end - start < 2:
        raise RuleStrategyEngineError("window_outside_the_bars")
    days = [opened for opened, _ in panel.calendar.sessions]
    periods = [(day.year * 12 + day.month - 1) // months for day in days]
    return [slot for slot in range(start, end - 1)
            if (place := panel.places[slot]) + 1 < len(periods) and periods[place] != periods[place + 1]]


def decide_investments_v1(where: CompanyPanelV1, strategy: InvestmentStrategyV1, *, start: int = 0, stop: int | None = None) -> DecisionsV1:
    """What the rules hold after every decision. No decision depends on anything that came after its close."""
    panel = where.panel
    companies = [_Company(where, market) for market in range(len(panel.markets))]
    lines = {(market, figure): feature_line_v1(panel.markets[market].bars, (PRICE_FIGURES_V1[figure[0]], (figure[1],)))
             for figure in strategy.figures if figure[1] for market in range(len(companies))}
    out: DecisionsV1 = {}
    held: tuple[int, ...] = ()
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        for slot in decision_slots_v1(panel, strategy.months, start=start, stop=stop):
            at = panel.closes[slot]
            found: dict[int, dict[FigureV1, Decimal]] = {}
            known: dict[int, dict[FigureV1, Decimal]] = {}
            listed = []
            for market, company in enumerate(companies):
                bar, price = panel.at[market][slot], where.closes[market].get(panel.slots[slot])
                if bar is None or price is None:  # without a price of its own, the bar is the payment at the end
                    continue
                listed.append(market)
                figures = {figure: value for figure in strategy.figures if figure[1] and (value := lines[market, figure][bar]) is not None}
                figures.update(_report_figures(company, strategy, price, at))
                known[market] = figures
                if len(figures) == len(strategy.figures):
                    found[market] = figures
            held = _choose(strategy, found, held) if len(found) >= strategy.minimum_companies else ()
            out[slot] = DecisionV1(tuple(listed), tuple(found), held, known)
    return out


def _report_figures(company: _Company, strategy: InvestmentStrategyV1, price: Decimal, at: datetime) -> dict[FigureV1, Decimal]:
    asked = [name for name, sessions in strategy.figures if not sessions]
    report = company.report(at) if asked else None
    if report is None or (at - report.year_end).days > strategy.oldest_report_days:
        return {}
    out = {(name, 0): report.figures[name] for name in asked if name in report.figures}
    value = company.market_value(report, price, at)
    if value is not None:
        out.update({(name, 0): report.per_value[name] / value for name in asked if name in report.per_value})
    return out


def _choose(strategy: InvestmentStrategyV1, found: Mapping[int, Mapping[FigureV1, Decimal]], held: Sequence[int]) -> tuple[int, ...]:
    able = [market for market, figures in found.items()
            if all(figures[figure] > limit if op == ">" else figures[figure] < limit for figure, op, limit in strategy.conditions)]
    ranks = dict.fromkeys(able, 0)
    for figure, highest in strategy.rank_by:
        values = sorted(found[market][figure] for market in able)
        for market in able:
            below = bisect_right(values, found[market][figure])
            equal = values.count(found[market][figure])
            # Twice the middle place of all equal figures, counted from the best one.
            ranks[market] += 2 * (len(able) - below) + equal if highest else 2 * (below - equal) + equal
    order = sorted(able, key=lambda market: (ranks[market], market))
    kept = [market for market in order[:strategy.keep] if market in held]
    return tuple((kept + [market for market in order if market not in kept])[:strategy.count])


# ---------------------------------------------------------------------------
# Trading and comparing
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InvestmentRunV1:
    run: MultiMarketRunV1
    everyone: MultiMarketRunV1  # equal parts of every company listed at the time, on the same days and with the same costs
    decisions: DecisionsV1 = field(repr=False)
    disappeared: int  # companies whose prices ended within the window
    with_figures: Decimal | None  # the average part of the listed companies that had every figure
    limitations: tuple[str, ...]


def targets_v1(decisions: DecisionsV1, count: int, swap: Sequence[int] | None = None) -> TargetsV1:
    """Equal parts of the companies held. ``swap`` puts every company that had all figures in the place of another one."""
    part = _ONE / count
    out: dict[int, dict[int, Decimal]] = {}
    for slot, decision in decisions.items():
        taken = {}
        for market in decision.held:
            other = market if swap is None else swap[market]
            while other not in decision.measured:
                assert swap is not None  # nosec B101 - a company that is held was measured
                other = swap[other]
            taken[other] = part
        out[slot] = taken
    return out


def run_investment_v1(where: CompanyPanelV1, strategy: InvestmentStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
                      start: int = 0, stop: int | None = None) -> InvestmentRunV1:
    panel = where.panel
    decisions = decide_investments_v1(where, strategy, start=start, stop=stop)
    if not decisions:
        raise RuleStrategyEngineError("window_without_a_decision")
    with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
        targets = targets_v1(decisions, strategy.count)
        everyone = {slot: dict.fromkeys(item.listed, _ONE / len(item.listed)) if item.listed else {} for slot, item in decisions.items()}
        shares = [Decimal(len(item.measured)) / len(item.listed) for item in decisions.values() if item.listed]
        average = (sum(shares, _ZERO) / len(shares)).quantize(Decimal("0.0001")) if shares else None
    run = trade_targets_v1(panel, targets, costs, capital=capital, identity=strategy.content_hash, start=start, stop=stop)
    simple = trade_targets_v1(panel, everyone, costs, capital=capital, identity="every-company", start=start, stop=stop)
    end = panel.closes[(panel.size if stop is None else stop) - 1]
    gone = sum(any(action.action_type is CorporateActionType.DELISTING for action in company.actions)
               and panel.slots[start] < market.bars.close_at[-1] <= end
               for company, market in zip(where.companies, panel.markets, strict=True))
    return InvestmentRunV1(run, simple, decisions, gone, average,
                           (*run.limitations, *INVESTMENT_LIMITATIONS_V1, *(() if gone else (NONE_DISAPPEARED_V1,))))


def choosing_luck_v1(where: CompanyPanelV1, strategy: InvestmentStrategyV1, costs: CostAssumptionsV1, *, capital: Decimal,
                     runs: int, seed: int, start: int = 0, stop: int | None = None) -> LuckV1:
    """The same choices with the figures handed to the wrong companies, as ``ranking_luck_v1`` does with scores.

    One random exchange per run, kept for the whole window and only among companies that had all figures at the time, so
    neither the number of changes nor the preference for companies with complete reports makes the difference.

    Measured on invented companies without any link between report and price (12 companies, two years of monthly decisions, 19
    wrong runs, 1,000 sets each): 5.1 % reached a chance of 5 % when all prices were alike, and 5.9 % when they differed in risk,
    drift, listing and delisting. Of 200 sets with a real but weak link only 19 % did. Few companies over few years prove little.
    """
    if not MIN_RUNS_V1 <= runs <= MAX_RUNS_V1:
        raise RuleStrategyEngineError("number_of_runs_out_of_range")
    decisions = decide_investments_v1(where, strategy, start=start, stop=stop)
    source = random.Random(seed)  # nosec B311 - a reproducible shuffle, not a secret

    def run(swap: Sequence[int] | None) -> tuple[Decimal, Decimal | None]:
        with localcontext(prec=_PRECISION, rounding=ROUND_HALF_EVEN):
            targets = targets_v1(decisions, strategy.count, swap)
        return measured_v1(trade_targets_v1(where.panel, targets, costs, capital=capital, identity=strategy.content_hash, start=start, stop=stop))

    found = []
    for _ in range(runs):
        swap = list(range(len(where.companies)))
        source.shuffle(swap)
        found.append(run(swap))
    return luck_v1(run(None)[1], found)


__all__ = [
    "INVESTMENT_ENGINE_VERSION_V1", "INVESTMENT_LIMITATIONS_V1", "INVESTMENT_STRATEGY_SCHEMA_V1", "NONE_DISAPPEARED_V1", "PRICE_FIGURES_V1",
    "REPORT_FIGURES_V1", "VALUE_FIGURES_V1", "CompanyPanelV1", "CompanyV1", "DecisionV1", "InvestmentRunV1", "InvestmentStrategyV1",
    "choosing_luck_v1", "company_panel_v1", "decide_investments_v1", "decision_slots_v1", "parse_investment_strategy_v1", "run_investment_v1", "targets_v1",
]
