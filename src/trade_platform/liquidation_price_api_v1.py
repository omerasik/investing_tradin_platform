"""HTTP boundary of the liquidation price: one authenticated POST that calculates and stores nothing.

Numbers travel as decimal text in both directions. A refused calculation is a 422 whose ``detail`` lists every named reason.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .liquidation_price_v1 import LiquidationRefused, calculate_liquidation
from .security import protected_operator


class LiquidationRequest(BaseModel):
    """Every field may be absent so that the calculation can ask for it by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    side: str | None = Field(default=None, max_length=10)
    entry_price: str | None = Field(default=None, max_length=64)
    quantity: str | None = Field(default=None, max_length=64)
    contract_multiplier: str | None = Field(default=None, max_length=64)
    margin: str | None = Field(default=None, max_length=64)
    maintenance_percent: str | None = Field(default=None, max_length=64)
    maintenance_deduction: str | None = Field(default=None, max_length=64)
    liquidation_fee_percent: str | None = Field(default=None, max_length=64)
    stop_price: str | None = Field(default=None, max_length=64)


liquidation_price_router = APIRouter()


@liquidation_price_router.post("/liquidation-price/calculate")
def calculate(request: LiquidationRequest, _: str = Depends(protected_operator)) -> dict[str, object]:
    try:
        return calculate_liquidation(request.model_dump())
    except LiquidationRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "LIQUIDATION_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
