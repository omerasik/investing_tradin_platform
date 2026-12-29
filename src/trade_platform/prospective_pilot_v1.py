"""A 30-day pilot: the forward tracking watched day by day. ``RESEARCH_ONLY``, virtual money, no order.

What it is
----------
A window over ``forward_tracking_v1`` and nothing else: the same rule, markets, costs, files and first day. The tracking's
declaration, its one judgement and its frozen rule are not touched. The pilot adds what a person needs to watch it run: every
virtual purchase and sale with the prices that caused it, the account after every day, its risk, and whether it is running.

It is an observation of *operation*. Thirty days of one rejected rule show nothing about profit, nothing here is paper trading
(no strategy is admitted), and nothing that is seen may change a rule, a cost or a limit (:data:`PILOT_DECLARATION_V1`).

Time
----
* Warm-up: from :data:`~trade_platform.forward_tracking_v1.FIRST_DAY_V1` to the close of
  :data:`~trade_platform.forward_tracking_v1.FIRST_DECISION_V1`, when the first decision falls.
* Active: the :data:`ACTIVE_DAYS_V1` days that follow. The account of the last one includes the cost of closing and does not
  change when later days arrive. Funding can still move it until the month's payments are published.

Restart and missing data
------------------------
:func:`update_pilot_v1` is the one daily step. It may run at any time and as often as wanted: missed days are fetched later,
the days are recorded in the register of research before they are read, every file is written in one piece, and the same
stored files give the same report. A step that fails keeps the last figures and says why; nothing is filled in.

Seen in time or fetched later
-----------------------------
The first run that finds all files of a day writes down when that was (:data:`OBSERVATIONS_V1`), once and for good. A day
first seen on the calendar day after it is ``CONTEMPORANEOUS``; a later one is ``RECOVERED``: its figures are the same, but
nobody saw them at the time. Even a day seen in time was published after its decision would have been traded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, Final

from .auto_search_v1 import AutoSearchError, read_checked_v1, write_checked_v1
from .binance_vision_um_history_v1 import BinanceHistoryError, FetchV1, fetch_v1
from .forward_tracking_v1 import (
    COSTS_V1,
    FIRST_DAY_V1,
    FIRST_DECISION_V1,
    LOOK_BACK_V1,
    PATIENCE_V1,
    SYMBOLS_V1,
    ForwardTrackingError,
    _by_day,
    _drawdown,
    _first,
    _line,
    _rule,
    _shown,
    _stored,
    declaration_hash_v1,
    download_tracking_v1,
    prices_v1,
    register_tracking_v1,
    tracking_report_v1,
    write_report_v1,
)
from .research_registry_v1 import RegistryError, ResearchRegistryV1
from .rule_strategy_engine_v1 import (
    EXIT_END,
    EXIT_SIGNAL,
    BarSeriesV1,
    RuleRunV1,
    run_rule_strategy_v1,
)
from .strategy_lab_study_v1 import identity_hash_v1

PILOT_VERSION_V1: Final = "prospective-pilot-v1"
PILOT_REPORT_V1: Final = "prospective-pilot.json"
OBSERVATIONS_V1: Final = "pilot-observations.json"
OBSERVATIONS_VERSION_V1: Final = "pilot-observations-v1"
ACTIVE_DAYS_V1: Final = 30
ACTIVE_FIRST_V1: Final = FIRST_DECISION_V1 + timedelta(days=1)
ACTIVE_LAST_V1: Final = FIRST_DECISION_V1 + timedelta(days=ACTIVE_DAYS_V1)
#: The owner's limit of 2026-12-24. Crossing it is shown; it changes nothing in the followed rule.
DRAWDOWN_LIMIT_V1: Final = Decimal("0.10")
PILOT_DECLARATION_V1: Final[Mapping[str, Any]] = {
    "version": PILOT_VERSION_V1, "declared_on": "2026-12-29", "authority": "RESEARCH_ONLY", "money": "VIRTUAL",
    "purpose": "OPERATIONAL_OBSERVATION", "changes_from_results": "NONE",
    "tracking_declaration_hash": declaration_hash_v1(),
    "warm_up_first_day": FIRST_DAY_V1.isoformat(), "first_decision": FIRST_DECISION_V1.isoformat(),
    "active_first_day": ACTIVE_FIRST_V1.isoformat(), "active_last_day": ACTIVE_LAST_V1.isoformat(),
    "drawdown_limit": str(DRAWDOWN_LIMIT_V1), "stale_after_days": PATIENCE_V1.days,
}
#: The other accounts that were asked for. Each needs values that only the owner can give.
NOT_STARTED_V1: Final = (
    {"account": "INVESTMENT", "needs": "OWNER_CAPITAL_AND_RULE"},
    {"account": "PROP_FIRM", "needs": "OWNER_PROGRAM_AND_ACCOUNT_SIZE"},
)
_MAX_REPORT: Final = 500_000


def pilot_hash_v1() -> str:
    return identity_hash_v1(dict(PILOT_DECLARATION_V1))


# -- the report --------------------------------------------------------------------------------------------------------


def _events(symbol: str, bars: BarSeriesV1, run: RuleRunV1) -> list[dict[str, Any]]:
    at = {opened: index for index, opened in enumerate(bars.open_at)}
    out: list[dict[str, Any]] = []
    for trade in run.trades:
        decided = at[trade.opened_at] - 1
        side = "LONG" if trade.direction > 0 else "SHORT"
        out.append({"day": trade.opened_at.date().isoformat(), "market": symbol, "action": "OPEN", "side": side, "price": format(trade.entry_price, "f"),
                    "reason": "PRICE_HIGHER_THAN_BEFORE" if side == "LONG" else "PRICE_LOWER_THAN_BEFORE",
                    "evidence": {"decided_on": bars.open_at[decided].date().isoformat(), "close": format(bars.close[decided], "f"),
                                 "compared_on": bars.open_at[decided - LOOK_BACK_V1].date().isoformat(), "compared_close": format(bars.close[decided - LOOK_BACK_V1], "f")}})
        if trade.exit_reason == EXIT_END:
            continue  # still open: the account values it, nothing was sold
        # A turn is filled at the open of its day; every other exit belongs to the day that it happened in.
        day = trade.closed_at if trade.exit_reason == EXIT_SIGNAL else trade.closed_at - timedelta(microseconds=1)
        out.append({"day": day.date().isoformat(), "market": symbol, "action": "CLOSE", "side": side, "price": format(trade.exit_price, "f"),
                    "reason": "RULE_TURNED" if trade.exit_reason == EXIT_SIGNAL else trade.exit_reason,
                    "result": _shown(trade.net), "trading_cost": _shown(trade.trading_cost), "funding": _shown(trade.carry)})
    return out


def pilot_report_v1(root: Path, now: datetime) -> dict[str, Any]:
    """Everything calculated again from the stored files of the tracking."""
    report: dict[str, Any] = {"schema": PILOT_VERSION_V1, "declaration_hash": pilot_hash_v1(), "made_at": now.astimezone(UTC).isoformat(timespec="seconds"),
                              "problem": None, "data_through": None, "settled": None, "files_hash": None, "account": None, "markets": [], "days": [], "events": []}
    prices = prices_v1(root, now, 24)
    if prices is None:
        return report
    report |= {"data_through": prices.through.isoformat(), "settled": None if prices.settled is None else prices.settled.isoformat(), "files_hash": prices.files_hash}
    through = min(prices.through, ACTIVE_LAST_V1)
    if through < ACTIVE_FIRST_V1:
        return report
    days = [FIRST_DECISION_V1 + timedelta(days=n) for n in range((through - FIRST_DECISION_V1).days + 1)]
    plan = _rule()
    lines: list[list[Decimal]] = []
    held: list[dict[date, int]] = []
    events: list[dict[str, Any]] = []
    markets: list[dict[str, Any]] = []
    for market in prices.markets:
        start = _first(market.bars)
        stop = next((i for i in range(market.bars.size, 0, -1) if market.bars.open_at[i - 1].date() <= through), 0)
        if stop - start < 2:
            return report
        run = run_rule_strategy_v1(market.bars, plan, COSTS_V1, capital=Decimal(1), start=start, stop=stop, funding=market.funding)
        lines.append(_line(run, days))
        held.append({day: side for day, side in zip(_by_day(run), run.held, strict=True)})
        events += _events(market.symbol, market.bars, run)
        trade = run.trades[-1] if run.trades and run.trades[-1].exit_reason == EXIT_END else None
        markets.append({"market": market.symbol, "position": "FLAT" if trade is None else "LONG" if trade.direction > 0 else "SHORT",
                        "opened_on": None if trade is None else trade.opened_at.date().isoformat(), "net_return": _shown(lines[-1][-1] - 1),
                        "missing_days": [day.isoformat() for day in market.missing if day <= through]})
    with localcontext(prec=50):
        value = [sum(values, Decimal(0)) / len(lines) for values in zip(*lines, strict=True)]
        rows, before = [], Decimal(1)
        for index, (day, now_value) in enumerate(zip(days, value, strict=True)):
            rows.append({"day": day.isoformat(), "change": _shown(now_value / before - 1) if before else _shown(Decimal(0)), "total": _shown(now_value - 1),
                         "drawdown": _shown(_drawdown(value[: index + 1])), "open_positions": sum(1 for one in held if one.get(day)),
                         "actions": sum(1 for event in events if event["day"] == day.isoformat())})
            before = now_value
        deepest = _drawdown(value)
    open_positions = sum(1 for row in markets if row["position"] != "FLAT")
    report["account"] = {"net_return": _shown(value[-1] - 1), "max_drawdown": _shown(deepest), "drawdown_limit_crossed": deepest >= DRAWDOWN_LIMIT_V1,
                         "open_positions": open_positions, "places": len(markets)}
    report |= {"markets": markets, "days": rows, "events": sorted(events, key=lambda event: (event["day"], event["market"], event["action"]))}
    return report


def read_pilot_report_v1(root: Path) -> dict[str, Any] | None:
    """The last report, or None before the first one. A changed or foreign file is refused."""
    report = read_checked_v1(root / PILOT_REPORT_V1, PILOT_VERSION_V1, _MAX_REPORT)
    if report is not None and report.get("declaration_hash") != pilot_hash_v1():
        raise AutoSearchError("report_of_another_declaration")
    return report


def _write(root: Path, report: Mapping[str, Any]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    write_checked_v1(root / PILOT_REPORT_V1, report)


# -- when a day was first seen ------------------------------------------------------------------------------------------


def read_observations_v1(root: Path) -> dict[str, str]:
    """Day to the time it was first seen whole. A changed file is refused."""
    stored = read_checked_v1(root / OBSERVATIONS_V1, OBSERVATIONS_VERSION_V1, _MAX_REPORT)
    return {} if stored is None else dict(stored["days"])


def _observe(root: Path, now: datetime) -> None:
    seen, today = read_observations_v1(root), now.astimezone(UTC).date()
    new = {}
    day = FIRST_DAY_V1
    while day < today:
        if day.isoformat() not in seen and all(_stored(root, symbol, day) for symbol in SYMBOLS_V1):
            new[day.isoformat()] = now.astimezone(UTC).isoformat(timespec="seconds")
        day += timedelta(days=1)
    if new:
        root.mkdir(parents=True, exist_ok=True)
        write_checked_v1(root / OBSERVATIONS_V1, {"schema": OBSERVATIONS_VERSION_V1, "days": {**seen, **new}})


def observation_kinds_v1(observations: Mapping[str, str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"contemporaneous": [], "recovered": []}
    for day, at in sorted(observations.items()):
        in_time = datetime.fromisoformat(at).date() <= date.fromisoformat(day) + timedelta(days=1)
        out["contemporaneous" if in_time else "recovered"].append(day)
    return out


# -- the daily step ----------------------------------------------------------------------------------------------------


def update_pilot_v1(root: Path, registry: Callable[[datetime], ResearchRegistryV1], now: datetime, *, fetch: FetchV1 = fetch_v1,
                    pause: Callable[[], None] = lambda: None) -> tuple[int, dict[str, Any]]:
    """Fetch, record, calculate and store; returns the number of new files and the report of the tracking."""
    try:
        new = download_tracking_v1(root, now, fetch=fetch, pause=pause)
        _observe(root, now)
        register_tracking_v1(registry(now), root, now, independent=False)  # recorded before the days are read
        tracking = tracking_report_v1(root, now)
        write_report_v1(root, tracking)
        _write(root, pilot_report_v1(root, now))
    except (BinanceHistoryError, ForwardTrackingError, RegistryError, AutoSearchError, OSError) as error:
        mark_blocked_v1(root, now, type(error).__name__ if isinstance(error, OSError) else str(error)[:200])
        raise
    return new, tracking


def mark_blocked_v1(root: Path, now: datetime, problem: str) -> None:
    """Keep the last figures and add why the step failed. A full disk must not hide the failure that is being reported."""
    try:
        try:
            last = read_pilot_report_v1(root)
        except AutoSearchError:
            last = None
        empty: dict[str, Any] = {"schema": PILOT_VERSION_V1, "declaration_hash": pilot_hash_v1(), "data_through": None, "settled": None, "files_hash": None,
                 "account": None, "markets": [], "days": [], "events": []}
        _write(root, {**(last or empty), "made_at": now.astimezone(UTC).isoformat(timespec="seconds"), "problem": problem})
    except OSError:
        pass


# -- what the terminal shows -------------------------------------------------------------------------------------------


def pilot_status_v1(report: Mapping[str, Any] | None, now: datetime) -> str:
    """One word, judged at the moment of reading, so that a terminal that stopped running does not look as if it were."""
    today = now.astimezone(UTC).date()
    if report is not None and report["problem"] is not None:
        return "BLOCKED"
    through = None if report is None or report["data_through"] is None else date.fromisoformat(report["data_through"])
    if through is None:
        return "NOT_STARTED" if today <= FIRST_DAY_V1 + timedelta(days=PATIENCE_V1.days) else "WAITING_FOR_DATA"
    if through >= ACTIVE_LAST_V1:
        return "COMPLETE"
    if today - through > PATIENCE_V1:
        return "WAITING_FOR_DATA"
    return "WARMING_UP" if through < ACTIVE_FIRST_V1 else "RUNNING"


def pilot_view_v1(root: Path | None, now: datetime) -> dict[str, Any]:
    report, status = None, "NOT_CONNECTED"
    observations = observation_kinds_v1({})
    if root is not None:
        try:
            report = read_pilot_report_v1(root)
            status = pilot_status_v1(report, now)
            observations = observation_kinds_v1(read_observations_v1(root))
        except AutoSearchError:
            status = "BLOCKED"
    return {"version": PILOT_VERSION_V1, "status": status, "declaration": {**PILOT_DECLARATION_V1, "hash": pilot_hash_v1()},
            "not_started": [dict(one) for one in NOT_STARTED_V1], "report": report, "observations": observations}


__all__ = [
    "ACTIVE_DAYS_V1", "ACTIVE_FIRST_V1", "ACTIVE_LAST_V1", "DRAWDOWN_LIMIT_V1", "OBSERVATIONS_V1", "OBSERVATIONS_VERSION_V1", "PILOT_DECLARATION_V1",
    "PILOT_REPORT_V1", "PILOT_VERSION_V1",
    "mark_blocked_v1", "observation_kinds_v1", "pilot_hash_v1", "pilot_report_v1", "pilot_status_v1", "pilot_view_v1", "read_observations_v1",
    "read_pilot_report_v1", "update_pilot_v1",
]
