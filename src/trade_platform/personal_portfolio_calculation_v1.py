"""What the calculations on a personal portfolio share: the refusal with named reasons, and its way into an HTTP answer."""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Final

from fastapi import HTTPException, Request

from .persistence import PersistenceError
from .personal_portfolio_ledger_v1 import LedgerError, PortfolioSnapshotV1
from .personal_portfolio_store_v1 import PortfolioNotFound, PostgresPersonalPortfolioStoreV1
from .trade_planner_v1 import PlanReason

_UNAVAILABLE: Final = "Personal portfolio authority unavailable."


class CalculationRefused(ValueError):
    def __init__(self, reasons: Sequence[PlanReason]) -> None:
        self.reasons = tuple(reasons)
        super().__init__(",".join(reason.code for reason in reasons))


def missing_prices(snapshot: PortfolioSnapshotV1, symbols: dict[str, str]) -> list[PlanReason]:
    """One reason that names every holding without a usable price, or nothing."""
    if not snapshot.unvalued_instruments:
        return []
    names = ", ".join(symbols.get(i, i) for i in snapshot.unvalued_instruments)
    return [PlanReason("missing_price", None, f"Enter a current price for {names} first.")]


def portfolio_store(request: Request) -> PostgresPersonalPortfolioStoreV1:
    store = request.app.state.personal_portfolio
    if store is None:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE)
    return store


@contextmanager
def calculation_errors(code: str) -> Iterator[None]:
    """Turns a refusal into 422 with ``code`` and its reasons, and the store's errors into 404, 422 and 503."""
    try:
        yield
    except CalculationRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": code, "reasons": [reason.payload() for reason in refused.reasons]}) from refused
    except PortfolioNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except LedgerError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except PersistenceError as error:
        raise HTTPException(status_code=503, detail=_UNAVAILABLE) from error
