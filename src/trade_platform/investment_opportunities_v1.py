"""Companies worth a closer look, ordered by a rule anyone can redo by hand. ``RESEARCH_ONLY``; pure and never stored.

Seven questions are asked of every company. Six compare its figure with the middle (median) of all companies on file; one,
free cash flow, asks for a figure above zero. A figure on the better side speaks for the company, one on the worse side against
it, and one that nobody knows says nothing. The order is the number that speaks for a company minus the number against it; then
more answers first; companies that are still equal share a place. No question weighs more than another.

* The figures are those of the screener (``research_screener_v1``) and of the price chart (``share_price_chart_v1``). Nothing is
  calculated a second time here except the swings and the deepest fall of the last year, from the closes of that chart.
* A loss has no price to earnings and counts against the company; so do debts when the owners' equity is below zero.
* The middle needs ``MIN_COMPARED_V1`` companies. A place needs ``MIN_ANSWERS_V1`` answers, so that
  missing figures cannot carry a company to the top.
* A card expires when the next annual report is due: a year after the end of its fiscal year plus the 90 days that the SEC gives
  its smallest filers. After that day it has no place and is not part of the middle.
* What would turn an answer is the middle itself. It moves with the other companies and is calculated anew each time.
* The companies are those on file, across all industries. That is a short and chosen list, and what is usual differs by industry.

The order was never tested against what the shares did later. It says where to look first, not what to buy.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from itertools import pairwise
from statistics import median
from typing import Any, Final, Literal, NamedTuple

from pydantic import BaseModel

from .share_price_chart_v1 import SharePriceChartView

INVESTMENT_OPPORTUNITIES_VERSION_V1: Final = "investment-opportunities-v1"
MIN_COMPARED_V1: Final = 5
MIN_ANSWERS_V1: Final = 5
#: The due date of an annual report on form 10-K for the smallest filers; larger ones have 60 or 75 days.
REPORT_DAYS_V1: Final = 90
#: Days a newest close may be old. Longer than any holiday of the exchange.
PRICE_DAYS_V1: Final = 7
#: Changes from one session to the next that a year of swings needs; a full year has about 251.
MIN_CHANGES_V1: Final = 200
_SESSIONS_OF_A_YEAR: Final = 252
_STEP: Final = Decimal("1E-8")

R_NO_COMPANIES: Final = "NO_COMPANY_WITH_AN_ANNUAL_REPORT"
R_TOO_FEW: Final = "TOO_FEW_COMPANIES_TO_COMPARE"
R_PRICE_OLD: Final = "PRICE_TOO_OLD"
R_YEAR: Final = "LESS_THAN_A_YEAR_OF_PRICES"
R_LOSS: Final = "MADE_A_LOSS"
R_EQUITY: Final = "EQUITY_BELOW_ZERO"

Verdict = Literal["FOR", "AGAINST", "SAME", "UNKNOWN"]


class QuestionV1(NamedTuple):
    key: str
    #: The metric of the screener, or None for a figure of the price chart.
    metric: str | None
    higher_is_better: bool
    #: Compared with zero instead of the middle.
    against_zero: bool = False


QUESTIONS_V1: Final = (
    QuestionV1("price", "pe_annual", False),
    QuestionV1("profit", "roe_annual_ending_equity", True),
    QuestionV1("growth", "revenue_growth_yoy", True),
    QuestionV1("debt", "long_term_debt_to_equity", False),
    QuestionV1("cash", "free_cash_flow", True, True),
    QuestionV1("trend", None, True),
    QuestionV1("swings", None, False),
)
#: A ratio without a value because its denominator is zero or below; for these two that is itself the answer.
_BAD_DENOMINATOR: Final = {"price": R_LOSS, "debt": R_EQUITY}


class QuestionView(BaseModel):
    key: str
    higher_is_better: bool
    #: What the figure is compared with; None when too few companies have it.
    middle: str | None
    companies: int


class FigureView(BaseModel):
    key: str
    value: str | None
    verdict: Verdict
    reason: str | None
    #: The end of the fiscal year or the day of the close that the figure is from.
    day: date | None


class OpportunityView(BaseModel):
    instrument_id: str
    symbol: str
    status: Literal["RANKED", "TOO_LITTLE_KNOWN", "EXPIRED"]
    place: int | None
    speaks_for: int
    speaks_against: int
    unknown: int
    figures: list[FigureView]
    period_end: date
    expires_on: date
    currency: str | None
    close: str | None
    close_day: date | None
    deepest_fall: str | None


class InvestmentOpportunitiesView(BaseModel):
    version: str = INVESTMENT_OPPORTUNITIES_VERSION_V1
    state: Literal["AVAILABLE", "UNAVAILABLE"]
    reason: str | None = None
    as_of: datetime
    price_provider: str | None = None
    prices_invented: bool | None = None
    questions: list[QuestionView] = []
    companies: list[OpportunityView] = []
    #: Companies on file without an annual report.
    without_report: list[str] = []


class _Figure(NamedTuple):
    value: Decimal | None
    reason: str | None
    day: date | None


class _Prices(NamedTuple):
    trend: _Figure
    swings: _Figure
    fall: Decimal | None


def _rounded(value: Decimal) -> Decimal:
    return value.quantize(_STEP, rounding=ROUND_HALF_EVEN) + 0


def _text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def expires_on_v1(period_end: date) -> date:
    try:
        year_later = period_end.replace(year=period_end.year + 1)
    except ValueError:  # 29 February
        year_later = date(period_end.year + 1, 2, 28)
    return year_later + timedelta(days=REPORT_DAYS_V1)


def _prices(chart: SharePriceChartView | None, today: date) -> _Prices:
    def none(reason: str, day: date | None = None) -> _Prices:
        return _Prices(_Figure(None, reason, day), _Figure(None, reason, day), None)

    if chart is None or chart.state != "AVAILABLE":
        return none("NO_RECORDED_PRICE_OF_THIS_SHARE" if chart is None else chart.reason or "UNAVAILABLE")
    newest = chart.bars[-1].day
    if (today - newest).days > PRICE_DAYS_V1:
        return none(R_PRICE_OLD, newest)
    year = next((item for item in chart.ranges if item.name == "1Y"), None)
    if year is None:
        return none(R_YEAR, newest)
    closes = {bar.day: Decimal(bar.close) for bar in chart.bars if bar.day >= year.start}
    sessions = sorted({*closes, *(day for day in chart.missing if year.start <= day <= newest)})
    changes: list[Decimal] = []
    with localcontext(prec=50):
        for before, after in pairwise(sessions):
            if before in closes and after in closes:
                changes.append(closes[after] / closes[before] - 1)
        top, fall = Decimal(0), Decimal(0)
        for day in sorted(closes):
            top = max(top, closes[day])
            fall = min(fall, closes[day] / top - 1)
        swings = _Figure(None, R_YEAR, newest)
        if len(changes) >= MIN_CHANGES_V1:
            mean = sum(changes, Decimal(0)) / len(changes)
            variance = sum(((change - mean) ** 2 for change in changes), Decimal(0)) / (len(changes) - 1)
            swings = _Figure(_rounded((variance * _SESSIONS_OF_A_YEAR).sqrt()), None, newest)
    return _Prices(_Figure(_rounded(Decimal(year.change)), None, newest), swings, _rounded(fall))


def _figures(row: Mapping[str, Any], prices: _Prices, period_end: date, close_day: date | None) -> dict[str, _Figure]:
    found: dict[str, _Figure] = {"trend": prices.trend, "swings": prices.swings}
    for question in QUESTIONS_V1:
        if question.metric is None:
            continue
        cell = row["metrics"][question.metric]
        day = close_day if question.key == "price" and close_day is not None else period_end
        if cell["state"] == "AVAILABLE":
            found[question.key] = _Figure(Decimal(cell["value"]), None, day)
            continue
        reasons = [str(reason) for reason in cell["reasons"]] or ["UNAVAILABLE"]
        bad = _BAD_DENOMINATOR.get(question.key)
        found[question.key] = _Figure(None, bad if bad is not None and "NON_POSITIVE_DENOMINATOR" in reasons else reasons[0], day)
    return found


def _verdict(question: QuestionV1, figure: _Figure, middle: Decimal | None) -> tuple[Verdict, str | None]:
    if figure.value is None:
        return ("AGAINST" if figure.reason in _BAD_DENOMINATOR.values() else "UNKNOWN"), figure.reason
    if middle is None:
        return "UNKNOWN", R_TOO_FEW
    if figure.value == middle:
        return "SAME", None
    return ("FOR" if (figure.value > middle) == question.higher_is_better else "AGAINST"), None


def investment_opportunities_v1(
    rows: Sequence[Mapping[str, Any]], charts: Mapping[str, SharePriceChartView], *, as_of: datetime,
) -> InvestmentOpportunitiesView:
    """``rows`` are rows of the screener, ``charts`` the price charts by instrument. Demonstration companies are left out."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of_must_be_timezone_aware")
    today = as_of.astimezone(UTC).date()
    companies = [row for row in rows if row["asset_class"] == "EQUITY" and not row["synthetic_demo"]]
    without = sorted(str(row["symbol"]) for row in companies if row["state"] != "AVAILABLE")
    known = [row for row in companies if row["state"] == "AVAILABLE"]
    if not known:
        return InvestmentOpportunitiesView(state="UNAVAILABLE", reason=R_NO_COMPANIES, as_of=as_of, without_report=without)

    figures: dict[str, dict[str, _Figure]] = {}
    falls: dict[str, Decimal | None] = {}
    ends: dict[str, date] = {}
    for row in known:
        key = str(row["instrument_id"])
        chart = charts.get(key)
        prices = _prices(chart, today)
        ends[key] = date.fromisoformat(str(row["period"]["period_end"])[:10])
        falls[key] = prices.fall
        figures[key] = _figures(row, prices, ends[key], chart.bars[-1].day if chart is not None and chart.bars else None)
    current = [key for key in figures if expires_on_v1(ends[key]) >= today]

    middles: dict[str, Decimal | None] = {}
    questions: list[QuestionView] = []
    for question in QUESTIONS_V1:
        values = [value for key in current if (value := figures[key][question.key].value) is not None]
        middle = Decimal(0) if question.against_zero else _rounded(median(values)) if len(values) >= MIN_COMPARED_V1 else None
        middles[question.key] = middle
        questions.append(QuestionView(
            key=question.key, higher_is_better=question.higher_is_better, middle=_text(middle), companies=len(values)))

    cards: list[OpportunityView] = []
    for row in known:
        key = str(row["instrument_id"])
        views: list[FigureView] = []
        for question in QUESTIONS_V1:
            figure = figures[key][question.key]
            verdict, reason = _verdict(question, figure, middles[question.key])
            views.append(FigureView(key=question.key, value=_text(figure.value), verdict=verdict, reason=reason, day=figure.day))
        count = {name: sum(view.verdict == name for view in views) for name in ("FOR", "AGAINST", "UNKNOWN")}
        chart = charts.get(key)
        priced = chart is not None and chart.state == "AVAILABLE"
        cards.append(OpportunityView(
            instrument_id=key, symbol=str(row["symbol"]), place=None,
            status="EXPIRED" if key not in current else "RANKED" if len(views) - count["UNKNOWN"] >= MIN_ANSWERS_V1 else "TOO_LITTLE_KNOWN",
            speaks_for=count["FOR"], speaks_against=count["AGAINST"], unknown=count["UNKNOWN"], figures=views,
            period_end=ends[key], expires_on=expires_on_v1(ends[key]),
            currency=chart.currency if chart is not None and priced else None,
            close=chart.bars[-1].close if chart is not None and priced else None,
            close_day=chart.bars[-1].day if chart is not None and priced else None, deepest_fall=_text(falls[key])))

    def standing(card: OpportunityView) -> tuple[int, int]:
        return card.speaks_against - card.speaks_for, card.unknown

    ranked = sorted((card for card in cards if card.status == "RANKED"), key=lambda card: (standing(card), card.symbol))
    for card in ranked:
        card.place = 1 + sum(standing(other) < standing(card) for other in ranked)
    others = sorted((card for card in cards if card.status != "RANKED"), key=lambda card: (card.status == "EXPIRED", card.symbol))
    source = next((chart for chart in charts.values() if chart.state == "AVAILABLE"), None)
    return InvestmentOpportunitiesView(
        state="AVAILABLE", as_of=as_of, questions=questions, companies=ranked + others, without_report=without,
        price_provider=None if source is None else source.provider, prices_invented=None if source is None else source.invented)


__all__ = ["INVESTMENT_OPPORTUNITIES_VERSION_V1", "MIN_ANSWERS_V1", "MIN_COMPARED_V1", "QUESTIONS_V1", "InvestmentOpportunitiesView",
           "expires_on_v1", "investment_opportunities_v1"]
