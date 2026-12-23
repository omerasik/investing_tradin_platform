"""HTTP route of the valuation calculator: one authenticated calculation that reads and writes nothing.

It needs only the read permission, because it changes no state. Numbers are decimal *strings*: a JSON float is rejected
(422) rather than silently rounded. A refused calculation is a 422 whose ``detail`` lists every named reason.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .security import protected_operator
from .valuation_calculator_v1 import ValuationRefused, calculate_valuation


class ValuationScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str | None = Field(default=None, max_length=40)
    growth_percent: str | None = Field(default=None, max_length=64)
    terminal_growth_percent: str | None = Field(default=None, max_length=64)
    required_return_percent: str | None = Field(default=None, max_length=64)


class ValuationRequest(BaseModel):
    """Every field may be absent so that the calculation can ask for it by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    free_cash_flow: str | None = Field(default=None, max_length=64)
    shares_outstanding: str | None = Field(default=None, max_length=64)
    forecast_years: str | None = Field(default=None, max_length=64)
    price: str | None = Field(default=None, max_length=64)
    scenarios: list[ValuationScenarioRequest] | None = Field(default=None, max_length=20)


valuation_calculator_router = APIRouter()


@valuation_calculator_router.post("/valuation/calculate")
def calculate(request: ValuationRequest, _: str = Depends(protected_operator)) -> dict[str, object]:
    try:
        return calculate_valuation(request.model_dump())
    except ValuationRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "VALUATION_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
