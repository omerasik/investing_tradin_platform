"""What drives the ups and downs of a personal portfolio: today's holdings on their recorded past. Pure and ``Decimal``.

``RESEARCH_ONLY``. The split of the volatility comes from ``risk_contribution_v1``; this module prepares its input and
adds how closely two holdings moved together and the worst day.

* **What is measured.** The holdings on the newest recorded session, at their value of that day and with cash as a holding
  that does not move, over the sessions of the last :data:`WINDOW_DAYS` days. It is not what the portfolio did, because it
  held other things then.
* **Which sessions count.** One on which every holding has a close, as on the session before. The others are left out and
  counted. The holding with the shortest record sets the start.
* **No figure** without a price of every holding on the newest session, or from fewer than :data:`MIN_SESSIONS` sessions. With
  that many, the figure for the swings is already uncertain by about a tenth, and by more when large days are rare.
* **A year** has as many sessions as the exchange held in the 365 days before the newest one.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from itertools import combinations, pairwise
from typing import Final

from .personal_portfolio_ledger_v1 import quantize
from .risk_contribution_v1 import AssetSeriesV1, compute_risk_contribution_v1

RISK_VERSION: Final = "personal-portfolio-risk-v1"
WINDOW_DAYS: Final = 365
MIN_SESSIONS: Final = 60

_ZERO = Decimal(0)
_ARITH = Context(prec=50, rounding=ROUND_HALF_EVEN)
_FINE = Decimal("1E-18")
_CASH = "cash"


@dataclass(frozen=True, slots=True)
class RiskHoldingV1:
    """``growth`` is what one unit of money became by each session, dividends and splits included, at any level."""

    symbol: str
    value: Decimal
    growth: Mapping[date, Decimal]


@dataclass(frozen=True, slots=True)
class RiskProblemV1:
    code: str
    symbol: str | None = None


@dataclass(frozen=True, slots=True)
class RiskRowV1:
    symbol: str | None  # None is cash
    weight: Decimal
    volatility: Decimal
    part: Decimal  # of the volatility of the whole; negative when it softens the ups and downs


@dataclass(frozen=True, slots=True)
class PairV1:
    first: str
    second: str
    correlation: Decimal


@dataclass(frozen=True, slots=True)
class PortfolioRiskV1:
    problem: RiskProblemV1 | None
    first: date | None = None
    last: date | None = None
    sessions: int = 0
    left_out: int = 0
    volatility: Decimal | None = None
    rows: tuple[RiskRowV1, ...] = ()
    closest: PairV1 | None = None
    worst_day: date | None = None
    worst_return: Decimal | None = None
    calculation_version: str = RISK_VERSION


def _correlation(left: Sequence[Decimal], right: Sequence[Decimal]) -> Decimal | None:
    """Pearson's, or None when one of the two never moved."""
    count = Decimal(len(left))
    middle, other = sum(left, _ZERO) / count, sum(right, _ZERO) / count
    a, b = [x - middle for x in left], [x - other for x in right]
    spread = sum((x * x for x in a), _ZERO) * sum((x * x for x in b), _ZERO)
    if spread <= _ZERO:
        return None
    return quantize(max(Decimal(-1), min(Decimal(1), sum((x * y for x, y in zip(a, b, strict=True)), _ZERO) / spread.sqrt())))


def portfolio_risk_v1(cash: Decimal, holdings: Sequence[RiskHoldingV1], sessions: Sequence[date], *, sessions_a_year: int) -> PortfolioRiskV1:
    """``sessions`` are the trading days, oldest first; the newest one gives the values. The records of growth set the start."""
    if not holdings:
        return PortfolioRiskV1(RiskProblemV1("NOTHING_HELD"))
    if not sessions:
        return PortfolioRiskV1(RiskProblemV1("NO_SESSIONS"))
    ordered = sorted(holdings, key=lambda item: item.symbol)
    for item in ordered:
        if sessions[-1] not in item.growth:
            return PortfolioRiskV1(RiskProblemV1("NO_PRICE", item.symbol))
    youngest = max(ordered, key=lambda item: min(item.growth))
    window = [day for day in sessions if day >= min(youngest.growth)]
    steps = [(before, day) for before, day in pairwise(window) if all(before in item.growth and day in item.growth for item in ordered)]
    if len(steps) < MIN_SESSIONS:
        return PortfolioRiskV1(RiskProblemV1("TOO_FEW_SESSIONS", youngest.symbol), sessions=len(steps))
    with localcontext(_ARITH):
        total = cash + sum((item.value for item in ordered), _ZERO)
        if total <= _ZERO:
            return PortfolioRiskV1(RiskProblemV1("NO_VALUE"))
        returns = [[(item.growth[day] / item.growth[before] - 1).quantize(_FINE) for before, day in steps] for item in ordered]
        weights = [(value / total).quantize(_FINE) for value in (*(item.value for item in ordered), cash)]
        returns.append([_ZERO] * len(steps))
        days = [day for _, day in steps]
        result = compute_risk_contribution_v1(
            [AssetSeriesV1(_CASH if index == len(ordered) else f"holding-{index}", weight, tuple(zip(days, series, strict=True)))
             for index, (weight, series) in enumerate(zip(weights, returns, strict=True))], periods_per_year=sessions_a_year)
        if result.portfolio_volatility_annualized is None:
            return PortfolioRiskV1(RiskProblemV1("NO_MOVEMENT"))
        found = {asset.asset_id: asset for asset in result.assets}
        rows = []
        for index, name in enumerate([*(item.symbol for item in ordered), None]):
            asset = found[_CASH if name is None else f"holding-{index}"]
            if name is not None or cash > _ZERO:
                rows.append(RiskRowV1(name, asset.weight, asset.standalone_volatility_annualized, asset.percentage_contribution))
        pairs = [PairV1(ordered[i].symbol, ordered[j].symbol, value) for i, j in combinations(range(len(ordered)), 2)
                 if (value := _correlation(returns[i], returns[j])) is not None]
        whole = [sum((weight * series[at] for weight, series in zip(weights, returns, strict=True)), _ZERO) for at in range(len(steps))]
        worst = min(range(len(steps)), key=lambda at: (whole[at], at))
        return PortfolioRiskV1(
            None, steps[0][0], days[-1], len(steps), len(window) - 1 - len(steps), result.portfolio_volatility_annualized,
            tuple(sorted(rows, key=lambda row: (-row.part, row.symbol or ""))), max(pairs, key=lambda pair: pair.correlation, default=None),
            days[worst], quantize(whole[worst]))


__all__ = ["MIN_SESSIONS", "RISK_VERSION", "WINDOW_DAYS", "PairV1", "PortfolioRiskV1", "RiskHoldingV1", "RiskProblemV1", "RiskRowV1", "portfolio_risk_v1"]
