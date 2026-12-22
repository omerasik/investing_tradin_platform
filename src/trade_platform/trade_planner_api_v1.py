"""HTTP route of the trade planner: one authenticated calculation that reads and writes nothing.

It needs only the read permission, because it changes no state. Numbers are decimal *strings*: a JSON float is rejected
(422) rather than silently rounded. A refused plan is a 422 whose ``detail`` lists every named reason.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .security import protected_operator
from .trade_planner_v1 import TradePlanRefused, plan_trade


class TradePlanTargetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    price: str | None = Field(default=None, max_length=64)
    close_percent: str | None = Field(default=None, max_length=64)


class TradePlanRequest(BaseModel):
    """Every field may be absent so that the calculation can ask for it by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    side: str | None = Field(default=None, max_length=8)
    entry_price: str | None = Field(default=None, max_length=64)
    stop_price: str | None = Field(default=None, max_length=64)
    targets: list[TradePlanTargetRequest] | None = Field(default=None, max_length=50)
    equity: str | None = Field(default=None, max_length=64)
    risk_percent: str | None = Field(default=None, max_length=64)
    risk_amount: str | None = Field(default=None, max_length=64)
    entry_fee_percent: str | None = Field(default=None, max_length=64)
    exit_fee_percent: str | None = Field(default=None, max_length=64)
    slippage_percent: str | None = Field(default=None, max_length=64)
    quantity_step: str | None = Field(default=None, max_length=64)
    minimum_notional: str | None = Field(default=None, max_length=64)
    contract_multiplier: str | None = Field(default=None, max_length=64)
    leverage: str | None = Field(default=None, max_length=64)


trade_planner_router = APIRouter()


@trade_planner_router.post("/trade-planner/calculate")
def calculate_trade_plan(request: TradePlanRequest, _: str = Depends(protected_operator)) -> dict[str, object]:
    try:
        return plan_trade(request.model_dump())
    except TradePlanRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "TRADE_PLAN_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
