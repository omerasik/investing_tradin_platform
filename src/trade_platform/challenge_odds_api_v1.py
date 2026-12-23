"""HTTP boundary of the challenge odds: one authenticated POST that calculates and stores nothing.

Numbers travel as decimal text in both directions. A refused calculation is a 422 whose ``detail`` lists every named reason.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .challenge_odds_v1 import ChallengeOddsRefused, calculate_challenge_odds
from .security import protected_operator


class ChallengeOddsRequest(BaseModel):
    """Every field may be absent so that the calculation can ask for it by name; none has a default value."""

    model_config = ConfigDict(extra="forbid", strict=True)

    target_percent: str | None = Field(default=None, max_length=64)
    total_loss_percent: str | None = Field(default=None, max_length=64)
    total_loss_kind: str | None = Field(default=None, max_length=20)
    daily_loss_kind: str | None = Field(default=None, max_length=20)
    daily_loss_percent: str | None = Field(default=None, max_length=64)
    days: str | None = Field(default=None, max_length=64)
    trades_per_day: str | None = Field(default=None, max_length=64)
    win_rate_percent: str | None = Field(default=None, max_length=64)
    gain_percent: str | None = Field(default=None, max_length=64)
    loss_percent: str | None = Field(default=None, max_length=64)


challenge_odds_router = APIRouter()


@challenge_odds_router.post("/challenge-odds/calculate")
def calculate(request: ChallengeOddsRequest, _: str = Depends(protected_operator)) -> dict[str, object]:
    try:
        return calculate_challenge_odds(request.model_dump())
    except ChallengeOddsRefused as refused:
        raise HTTPException(status_code=422, detail={
            "code": "CHALLENGE_ODDS_REFUSED", "reasons": [reason.payload() for reason in refused.reasons]}) from refused
