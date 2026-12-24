"""A personal portfolio on the recorded share prices: "How it went" and "What drives the ups and downs".

``RESEARCH_ONLY``; it stores nothing. Joins the ledger (``personal_portfolio_store_v1``), the recorded prices
(``share_prices_v1``) and the calculations (``personal_portfolio_history_v1``, ``personal_portfolio_risk_v1``). An instrument belongs to recorded prices when its symbol and its exchange are the same.
A missing source, an unreadable one and a refused calculation are answers with a reason, never an empty result.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from .nyse_calendar_v1 import nyse_session_days_v1
from .personal_portfolio_calculation_v1 import calculation_errors, portfolio_store
from .personal_portfolio_history_v1 import (
    HISTORY_VERSION,
    HistoryProblemV1,
    PortfolioHistoryV1,
    portfolio_history_v1,
)
from .personal_portfolio_ledger_v1 import (
    LedgerStateV1,
    canonical,
    quantize,
    replay_ledger_v1,
)
from .personal_portfolio_risk_v1 import (
    MIN_SESSIONS,
    RISK_VERSION,
    WINDOW_DAYS,
    PortfolioRiskV1,
    RiskHoldingV1,
    RiskProblemV1,
    portfolio_risk_v1,
)
from .personal_portfolio_store_v1 import PostgresPersonalPortfolioStoreV1
from .security import data_steward_operator
from .share_prices_v1 import (
    SharePriceSetV1,
    SharePriceShelfV1,
    SharePricesUnavailable,
)

PERFORMANCE_SCHEMA_V1: Final = "personal-portfolio-performance-v1"


def _view(history: PortfolioHistoryV1, prices: SharePriceSetV1) -> dict[str, Any]:
    problem = history.problem
    funds: dict[str, Decimal | None] = {}
    if history.period_return is not None and history.start is not None and history.end is not None:
        funds = prices.fund_returns(history.start, history.end, whole_first_day=history.from_first_entry)
    return {
        "source": {"provider": prices.provider, "invented": prices.invented, "fetched_at": prices.fetched_at.isoformat(),
                   "first": prices.first.isoformat(), "last": prices.last.isoformat()},
        "problem": None if problem is None else {
            "code": problem.code, "symbol": problem.symbol, "day": problem.day.isoformat() if problem.day else None,
            "ratio": canonical(problem.ratio)},
        "days": [{"day": item.day.isoformat(), "value": canonical(item.value), "growth": canonical(item.growth)} for item in history.days],
        "start": history.start.isoformat() if history.start else None, "from_first_entry": history.from_first_entry,
        "end": history.end.isoformat() if history.end else None,
        "period_return": canonical(history.period_return), "annual_return": canonical(history.annual_return),
        "deepest_fall": canonical(history.deepest_fall),
        "funds": [{"symbol": symbol, "period_return": canonical(value)} for symbol, value in funds.items()],
        "entries_after_the_end": history.entries_after_the_end,
        "dividends_entered": canonical(history.dividends_entered), "dividends_listed": canonical(history.dividends_listed),
    }


@dataclass(frozen=True, slots=True)
class _Held:
    symbol: str
    venue: str
    quantity: Decimal
    cost: Decimal
    close: Decimal | None  # of the newest recorded session, in the currency of the portfolio
    value: Decimal | None


def _held(state: LedgerStateV1, listed: Mapping[str, tuple[str, str]], prices: SharePriceSetV1) -> list[_Held]:
    rows = []
    for position in state.positions:
        if position.quantity <= 0:
            continue
        symbol, venue = listed[position.instrument_id]
        known = prices.instrument(symbol, venue)
        close = known.closes.get(prices.last) if known is not None and known.currency == state.base_currency else None
        rows.append(_Held(symbol, venue, position.quantity, position.cost_basis, close, None if close is None else quantize(position.quantity * close)))
    return sorted(rows, key=lambda row: (row.value is None, -(row.value or 0), row.symbol))


def _holdings(held: Sequence[_Held]) -> list[dict[str, Any]]:
    return [{"symbol": row.symbol, "quantity": canonical(row.quantity), "cost": canonical(row.cost), "close": canonical(row.close),
             "value": canonical(row.value), "gain": None if row.value is None else canonical(row.value - row.cost)} for row in held]


def _risk(cash: Decimal, held: Sequence[_Held], split: HistoryProblemV1 | None, prices: SharePriceSetV1) -> dict[str, Any]:
    if split is not None:
        found = PortfolioRiskV1(RiskProblemV1(split.code, split.symbol))
    else:
        start = prices.last - timedelta(days=WINDOW_DAYS)
        found = portfolio_risk_v1(
            cash, [RiskHoldingV1(row.symbol, row.value or Decimal(0), {} if row.value is None else prices.growth(row.symbol, row.venue, start))
                   for row in held],
            prices.sessions, sessions_a_year=len(nyse_session_days_v1(start + timedelta(days=1), prices.last)))
    return {
        "problem": None if found.problem is None else {"code": found.problem.code, "symbol": found.problem.symbol},
        "first": found.first.isoformat() if found.first else None, "last": found.last.isoformat() if found.last else None,
        "sessions": found.sessions, "sessions_needed": MIN_SESSIONS, "left_out": found.left_out, "volatility": canonical(found.volatility),
        "rows": [{"symbol": row.symbol, "weight": canonical(row.weight), "volatility": canonical(row.volatility), "part": canonical(row.part)}
                 for row in found.rows],
        "closest": None if found.closest is None else {
            "symbols": [found.closest.first, found.closest.second], "correlation": canonical(found.closest.correlation)},
        "worst_day": found.worst_day.isoformat() if found.worst_day else None, "worst_return": canonical(found.worst_return),
    }


personal_portfolio_performance_router = APIRouter()


@personal_portfolio_performance_router.get("/personal-portfolios/{portfolio_id}/performance")
def read_performance(
    portfolio_id: UUID, request: Request, _: str = Depends(data_steward_operator),
    store: PostgresPersonalPortfolioStoreV1 = Depends(portfolio_store),
) -> dict[str, Any]:
    """Values, return and risk of one portfolio on the recorded prices."""
    shelf: SharePriceShelfV1 = request.app.state.share_prices
    with calculation_errors("PERFORMANCE_REFUSED"):
        currency, transactions, listed = store.history_inputs(portfolio_id)
        body: dict[str, Any] = {"schema_version": PERFORMANCE_SCHEMA_V1, "calculation_version": HISTORY_VERSION, "risk_version": RISK_VERSION,
                                "portfolio_id": str(portfolio_id), "currency": currency, "unavailable_reason": None, "performance": None, "risk": None}
        try:
            prices = shelf.read()
        except SharePricesUnavailable as error:
            return {**body, "unavailable_reason": error.code}
        known = {key: found for key, (symbol, venue) in listed.items() if (found := prices.instrument(symbol, venue)) is not None}
        history = portfolio_history_v1(currency, transactions, prices.sessions, known, symbols={key: symbol for key, (symbol, _) in listed.items()})
        # The holdings of the newest recorded session. A split that only one side knows makes their quantity wrong.
        split = history.problem if history.problem is not None and history.problem.code.startswith("SPLIT_") else None
        state = replay_ledger_v1(currency, [tx for tx in transactions if tx.trade_date <= prices.last])
        held = _held(state, listed, prices)
        return {**body, "performance": {**_view(history, prices), "holdings": [] if split is not None else _holdings(held)},
                "risk": _risk(state.cash, held, split, prices)}


__all__ = ["PERFORMANCE_SCHEMA_V1", "personal_portfolio_performance_router"]
