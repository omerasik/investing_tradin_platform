"""Seeded synthetic bars and strategy documents for the rule strategy tests. Synthetic data proves mechanics only."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from trade_platform.funding_series_v1 import funding_series_v1
from trade_platform.rule_strategy_engine_v1 import (
    BarSeriesV1,
    CostAssumptionsV1,
    continuous_bars_v1,
    invented_marks_v1,
    with_funding_v1,
    with_marks_v1,
)

START = datetime(2024, 1, 1, tzinfo=UTC)
DAY = 86_400


def bar(index: int, opened: str, high: str, low: str, close: str, volume: str = "10", *, step: int = DAY) -> tuple[Any, ...]:
    return (START + timedelta(seconds=index * step), *(Decimal(v) for v in (opened, high, low, close, volume)))


def flat_bars(prices: list[str]) -> BarSeriesV1:
    """Each bar opens, trades and closes at one price."""
    return continuous_bars_v1([bar(i, p, p, p, p) for i, p in enumerate(prices)], step_seconds=DAY)


def random_bars(count: int, seed: int, *, step: int = DAY, volatility: float = 0.02, gaps: tuple[int, ...] = (),
                decimals: int = 2, start_price: float = 100.0) -> BarSeriesV1:
    """A random walk on a price grid, with holes after the bars named in ``gaps``."""
    rng = random.Random(seed)
    tick = Decimal(1).scaleb(-decimals)
    price, slot, rows = start_price, 0, []
    for index in range(count):
        opened = price * (1 + rng.gauss(0, volatility / 5))
        price = max(opened * (1 + rng.gauss(0, volatility)), float(tick) * 100)
        high = max(opened, price) * (1 + abs(rng.gauss(0, volatility / 2)))
        low = min(opened, price) * (1 - abs(rng.gauss(0, volatility / 2)))
        o, c = (Decimal(v).quantize(tick) for v in (opened, price))
        h, lo = max(Decimal(high).quantize(tick), o, c), min(Decimal(low).quantize(tick), o, c)
        rows.append((START + timedelta(seconds=slot * step), o, h, lo, c, Decimal(rng.randint(0, 500))))
        slot += 1 + (3 if index in gaps else 0)
    return continuous_bars_v1(rows, step_seconds=step)


def funded(bars: BarSeriesV1, seed: int = 1) -> BarSeriesV1:
    """The bars with an invented payment every eight hours from the first open on."""
    rng, count = random.Random(seed), int((bars.close_at[-1] - bars.open_at[0]) / timedelta(hours=8)) + 1
    return with_funding_v1(bars if bars.mark_source else invented_marks_v1(bars), funding_series_v1([
        (bars.open_at[0] + timedelta(hours=8 * i), Decimal(rng.randint(-30, 40)).scaleb(-5), Decimal(100), 8 * 3_600) for i in range(count)]))


def random_marks(bars: BarSeriesV1, seed: int, *, spread: float = 0.01, spikes: float = 0.0) -> BarSeriesV1:
    """The bars with an invented mark price near their traded one; ``spikes`` of the bars get a mark wick of up to 80 %."""
    rng, rows = random.Random(seed), []
    for at, o, h, lo, c in zip(bars.open_at, bars.open, bars.high, bars.low, bars.close, strict=True):
        mo, mc = (float(v) * (1 + rng.gauss(0, spread)) for v in (o, c))
        mh = max(mo, mc, float(h) * (1 + rng.gauss(0, spread))) * (1 + (rng.random() * 0.8 if rng.random() < spikes else 0.0))
        ml = min(mo, mc, float(lo) * (1 + rng.gauss(0, spread))) * (1 - (rng.random() * 0.6 if rng.random() < spikes else 0.0))
        rows.append((at, *(Decimal(repr(round(v, 6))) for v in (mo, max(mh, mo, mc), min(ml, mo, mc), mc))))
    return with_marks_v1(bars, rows)


def costs(per_side: str = "0", carry: str = "0") -> CostAssumptionsV1:
    return CostAssumptionsV1(Decimal(per_side), Decimal(0), Decimal(0), Decimal(carry), Decimal(carry))


NO_EXITS: dict[str, Any] = {"stop_loss_percent": None, "take_profit_percent": None, "trailing_stop_percent": None,
                            "max_holding_bars": None}


def document(**changes: Any) -> dict[str, Any]:
    """A complete long-only document: in while the close is above 100, unless changed."""
    base: dict[str, Any] = {
        "schema": "rule-strategy-v1", "name": "Test", "note": "", "features": {},
        "long_entry": {"left": "close", "op": ">", "right": "100"},
        "long_exit": {"left": "close", "op": "<", "right": "100"},
        "short_entry": None, "short_exit": None, "exits": dict(NO_EXITS), "cooldown_bars": "0",
        "sizing": {"kind": "fraction", "fraction": "1"}, "parameters": {}, "constraints": [],
    }
    exits = changes.pop("exits", {})
    base["exits"].update(exits)
    return {**base, **changes}
