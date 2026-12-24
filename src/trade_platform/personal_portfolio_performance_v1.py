"""A personal portfolio on the recorded share prices: "How it went" and "What drives the ups and downs".

``RESEARCH_ONLY``; it stores nothing. Joins the ledger (``personal_portfolio_store_v1``), the recorded prices
(``share_prices_v1``) and the calculations (``personal_portfolio_history_v1``, ``personal_portfolio_risk_v1``). An instrument belongs to recorded prices when its symbol and its exchange are the same.
A missing source, an unreadable one and a refused calculation are answers with a reason, never an empty result.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from .nyse_calendar_v1 import nyse_session_days_v1
from .personal_portfolio_calculation_v1 import calculation_errors, portfolio_store
from .personal_portfolio_history_v1 import (
    HISTORY_VERSION,
    PortfolioHistoryV1,
    portfolio_history_v1,
)
from .personal_portfolio_ledger_v1 import (
    LedgerTransactionV1,
    canonical,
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


def _risk(currency: str, transactions: Sequence[LedgerTransactionV1], listed: Mapping[str, tuple[str, str]], prices: SharePriceSetV1,
          history: PortfolioHistoryV1) -> dict[str, Any]:
    """The holdings of the newest recorded session. A split that only one side knows makes their quantity wrong."""
    held = replay_ledger_v1(currency, [tx for tx in transactions if tx.trade_date <= prices.last])
    start = prices.last - timedelta(days=WINDOW_DAYS)
    split = history.problem if history.problem is not None and history.problem.code.startswith("SPLIT_") else None
    holdings = []
    for position in held.positions:
        if position.quantity <= 0:
            continue
        symbol, venue = listed[position.instrument_id]
        known = prices.instrument(symbol, venue)
        close = known.closes.get(prices.last) if known is not None and known.currency == currency else None
        holdings.append(RiskHoldingV1(symbol, position.quantity * (close or 0), prices.growth(symbol, venue, start) if close is not None else {}))
    if split is not None:
        found = PortfolioRiskV1(RiskProblemV1(split.code, split.symbol))
    else:
        found = portfolio_risk_v1(held.cash, holdings, prices.sessions,
                                  sessions_a_year=len(nyse_session_days_v1(start + timedelta(days=1), prices.last)))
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
        return {**body, "performance": _view(history, prices), "risk": _risk(currency, transactions, listed, prices, history)}


__all__ = ["PERFORMANCE_SCHEMA_V1", "personal_portfolio_performance_router"]
