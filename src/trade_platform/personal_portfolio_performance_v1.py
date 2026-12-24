"""The page "How it went": a personal portfolio on the recorded share prices. ``RESEARCH_ONLY``; it stores nothing.

Joins the ledger (``personal_portfolio_store_v1``), the recorded prices (``share_prices_v1``) and the calculation
(``personal_portfolio_history_v1``). An instrument belongs to recorded prices when its symbol and its exchange are the same.
A missing source, an unreadable one and a refused calculation are answers with a reason, never an empty result.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from .personal_portfolio_calculation_v1 import calculation_errors, portfolio_store
from .personal_portfolio_history_v1 import (
    HISTORY_VERSION,
    PortfolioHistoryV1,
    portfolio_history_v1,
)
from .personal_portfolio_ledger_v1 import canonical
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


personal_portfolio_performance_router = APIRouter()


@personal_portfolio_performance_router.get("/personal-portfolios/{portfolio_id}/performance")
def read_performance(
    portfolio_id: UUID, request: Request, _: str = Depends(data_steward_operator),
    store: PostgresPersonalPortfolioStoreV1 = Depends(portfolio_store),
) -> dict[str, Any]:
    """Values and return of one portfolio on the recorded prices."""
    shelf: SharePriceShelfV1 = request.app.state.share_prices
    with calculation_errors("PERFORMANCE_REFUSED"):
        currency, transactions, listed = store.history_inputs(portfolio_id)
        body: dict[str, Any] = {"schema_version": PERFORMANCE_SCHEMA_V1, "calculation_version": HISTORY_VERSION,
                                "portfolio_id": str(portfolio_id), "currency": currency, "unavailable_reason": None, "performance": None}
        try:
            prices = shelf.read()
        except SharePricesUnavailable as error:
            return {**body, "unavailable_reason": error.code}
        known = {key: found for key, (symbol, venue) in listed.items() if (found := prices.instrument(symbol, venue)) is not None}
        history = portfolio_history_v1(currency, transactions, prices.sessions, known, symbols={key: symbol for key, (symbol, _) in listed.items()})
        return {**body, "performance": _view(history, prices)}


__all__ = ["PERFORMANCE_SCHEMA_V1", "personal_portfolio_performance_router"]
