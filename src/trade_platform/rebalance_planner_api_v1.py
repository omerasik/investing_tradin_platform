"""HTTP route of the rebalance planner: one authenticated calculation that reads and writes nothing.

It needs only the read permission, because it changes no state. Numbers are decimal *strings*: a JSON float is rejected
(422) rather than silently rounded. A refused plan is a 422 whose ``detail`` lists every named reason.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .rebalance_planner_v1 import RebalanceRefused, calculate_rebalance
from .security import protected_operator


class RebalanceHoldingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str | None = Field(default=None, max_length=40)
    quantity: str | None = Field(default=None, max_length=64)
    price: str | None = Field(default=None, max_length=64)
    target_percent: str | None = Field(default=None, max_length=64)
    whole_units: bool | None = None


class RebalanceRequest(BaseModel):
    """Every field may be absent so that the plan can ask for it by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    cash: str | None = Field(default=None, max_length=64)
    new_money: str | None = Field(default=None, max_length=64)
    cost_percent: str | None = Field(default=None, max_length=64)
    cash_target_percent: str | None = Field(default=None, max_length=64)
    holdings: list[RebalanceHoldingRequest] | None = Field(default=None, max_length=100)


rebalance_planner_router = APIRouter()


@rebalance_planner_router.post("/rebalance-planner/plan")
def plan(request: RebalanceRequest, _: str = Depends(protected_operator)) -> dict[str, object]:
    try:
        return calculate_rebalance(request.model_dump())
    except RebalanceRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "REBALANCE_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
