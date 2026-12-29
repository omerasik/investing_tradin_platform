"""One unchanged rule followed forward with virtual money on three markets.

``RESEARCH_ONLY``. No order, no broker, no account and no amount of money: every result is a part of the starting value.

What is followed
----------------
``momentum-28-both`` of ``fixed_rule_trial_v1`` on BTC, ETH and SOL, each with a third of the money. The rule was *rejected*
in its trial: it earned money on the second window, but luck does as well in 18 of 100 cases. Following it asks whether it goes
on, on prices that did not exist when everything here was fixed. :data:`DECLARATION_V1` is that promise; its hash is
its identity, and a change of anything in it is another tracking.

The first declaration (2026-12-24) named the engine that read ruin from traded prices. It was replaced on 2026-12-27, five
days before its first day and with no day read, by one that names the engine liquidating at the mark price (A-7); nothing
else changed.

Time
----
* Prices from 20 August 2026 are kept closed. This tracking neither reads nor needs them: it begins with its own first day,
  :data:`FIRST_DAY_V1`, and collects the 28 days that the rule looks back on before its first decision.
* The days it reads are used up. They can no longer serve as an unseen final test of another idea on these markets.
* The archive publishes a day after it ended, so a decision is worked out hours after the moment at which it would have been
  traded. Nothing can be fitted to the result, because the rule is fixed; but this is no proof that the trade was possible.

Missing data
------------
A day counts when both of its price files are there. Until then the tracking waits at the day before. A day that is still
missing when the third day after it is stored stays missing for good, so a late file never changes a result that was shown;
the engine closes a position before the gap and needs 28 new days. A stored file is never replaced.

The publisher gives funding payments by month. The days since the last such file are shown *before funding*, and only
the settled days are judged. The last value of the account includes the cost of closing today.

The judgement
-------------
Once, when :data:`JUDGED_AFTER_V1` is settled: :func:`judge_v1`, the test of the trial with one rule. If the rule is
as good as it was in its second window (a Sharpe ratio of 0.67), two years show it in only about 1 of 4 cases. "Not shown"
is therefore the likely answer and says little. There is no early alarm: the one of ``strategy_fade_v1``, with
the trades of the second window, would notice a rule that stopped earning in only 8 of 100 cases.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from fastapi import APIRouter, Depends, HTTPException, Request

from .binance_vision_um_history_v1 import (
    HISTORY_VERSION_V1,
    SYMBOLS_V1,
    ArchiveFileV1,
    BinanceHistoryError,
    FetchV1,
    bars_of_hours_v1,
    fetch_v1,
    hours_v1,
    payments_v1,
    require_terms_v1,
    store_file_v1,
)
from .funding_series_v1 import FundingSeriesV1, funding_series_v1
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    EXIT_END,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    buy_and_hold_v1,
    run_rule_strategy_v1,
)
from .strategy_lab_study_v1 import identity_hash_v1

if TYPE_CHECKING:
    from .research_registry_v1 import ResearchRegistryV1, StandingV1
    from .rule_strategy_v1 import ResolvedStrategyV1

TRACKING_VERSION_V1: Final = "forward-tracking-v1"
STORE_VARIABLE_V1: Final = "TRADE_PLATFORM_FORWARD_TRACKING"
REPORT_NAME_V1: Final = "forward-tracking.json"
FIRST_DAY_V1: Final = date(2027, 1, 1)
LOOK_BACK_V1: Final = 28
#: The first decision falls at the close of this day; its position begins with the next one.
FIRST_DECISION_V1: Final = FIRST_DAY_V1 + timedelta(days=LOOK_BACK_V1)
JUDGED_AFTER_V1: Final = FIRST_DECISION_V1 + timedelta(days=729)
#: A missing day is given up once a day this much later is stored.
PATIENCE_V1: Final = timedelta(days=3)
COSTS_V1: Final = CostAssumptionsV1(Decimal("0.02"), Decimal(0), Decimal("0.02"), Decimal(0), Decimal(0))
STRESS_V1: Final = Decimal(2)
DEAR_V1: Final = CostAssumptionsV1(COSTS_V1.fee_percent * STRESS_V1, COSTS_V1.half_spread_percent * STRESS_V1, COSTS_V1.slippage_percent * STRESS_V1,
                                   Decimal(0), Decimal(0))
DECLARATION_V1: Final[Mapping[str, Any]] = {
    "version": TRACKING_VERSION_V1, "declared_on": "2026-12-27", "authority": "RESEARCH_ONLY", "money": "VIRTUAL",
    # Replaces the declaration of 2026-12-24 (f598f963...) before its first day: positions are liquidated at the mark price (A-7).
    "rule": {"key": "momentum-28-both", "strategy_hash": "8674428d2e2919291bbe9603d6a25bddfa89c57ad44ac9e97cfb0b67dd4e21c2",  # pragma: allowlist secret
             "verdict_of_its_trial": "REJECTED"},
    "engine": ENGINE_VERSION_V1, "source": HISTORY_VERSION_V1, "markets": list(SYMBOLS_V1), "costs": COSTS_V1.payload(),
    "first_day": FIRST_DAY_V1.isoformat(), "first_decision": FIRST_DECISION_V1.isoformat(),
    "judgement": {"after": JUDGED_AFTER_V1.isoformat(), "looks": 1, "level": "0.05", "cost_stress": str(STRESS_V1), "seed": 1, "draws": 9999,
                  "chance_to_show_the_past_result": "0.24"},
}
_DAY: Final = timedelta(days=1)
_HOUR: Final = timedelta(hours=1)
_ONE: Final = Decimal(1)
_SHOWN: Final = Decimal("1E-8")
_MAX_REPORT: Final = 2_000_000


class ForwardTrackingError(ValueError):
    """``code`` is one word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def declaration_hash_v1() -> str:
    return identity_hash_v1(dict(DECLARATION_V1))


def _at(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


# -- files -------------------------------------------------------------------------------------------------------------


def _day_files(symbol: str, day: date) -> tuple[ArchiveFileV1, ArchiveFileV1]:
    if day < FIRST_DAY_V1:
        raise ForwardTrackingError("day_before_the_tracking")
    month = day.replace(day=1)
    return ArchiveFileV1("klines", symbol, month, day), ArchiveFileV1("markPriceKlines", symbol, month, day)


def _stored(root: Path, symbol: str, day: date) -> bool:
    return all((root / file.path).exists() for file in _day_files(symbol, day))


def _funding_files(symbol: str, before: date) -> list[ArchiveFileV1]:
    """The files of the months that ended before ``before``."""
    out, month = [], FIRST_DAY_V1
    while (following := (month + timedelta(days=31)).replace(day=1)) <= before:
        out.append(ArchiveFileV1("fundingRate", symbol, month))
        month = following
    return out


def download_tracking_v1(root: Path, now: datetime, *, fetch: FetchV1 = fetch_v1, pause: Callable[[], None] = lambda: None) -> int:
    """Fetch what is published and not stored yet; returns the number of new files."""
    today = now.astimezone(UTC).date()
    if today <= FIRST_DAY_V1:
        return 0
    wanted: list[ArchiveFileV1] = []
    for symbol in SYMBOLS_V1:
        days = [FIRST_DAY_V1 + n * _DAY for n in range((today - FIRST_DAY_V1).days)]
        stored = [day for day in days if _stored(root, symbol, day)]
        wanted += [file for day in days if day not in stored and not (stored and stored[-1] >= day + PATIENCE_V1) for file in _day_files(symbol, day)]
        wanted += [file for file in _funding_files(symbol, today) if not (root / file.path).exists()]
    if not wanted:
        return 0
    require_terms_v1(fetch)
    new = 0
    for file in wanted:
        if store_file_v1(root, file, fetch):
            new += 1
            pause()
    return new


# -- one market --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Market:
    symbol: str
    bars: BarSeriesV1
    funding: FundingSeriesV1
    missing: tuple[date, ...]
    #: Days up to and including this one have all their funding payments.
    settled: date | None
    files: tuple[ArchiveFileV1, ...]


def _through(root: Path, symbol: str, today: date) -> tuple[date | None, tuple[date, ...]]:
    """The last stored day that no earlier day can still change, and the days that were given up before it."""
    days = [FIRST_DAY_V1 + n * _DAY for n in range(max(0, (today - FIRST_DAY_V1).days))]
    stored = {day for day in days if _stored(root, symbol, day)}
    last: date | None = None
    missing: list[date] = []
    waiting: list[date] = []
    for day in days:
        if day in stored:
            last, missing, waiting = day, missing + waiting, []
        elif max(stored, default=day) >= day + PATIENCE_V1:
            waiting.append(day)
        else:
            break
    return last, tuple(missing)


def _market(root: Path, symbol: str, through: date, missing: Sequence[date], hours_in_a_bar: int = 24) -> _Market:
    days = [FIRST_DAY_V1 + n * _DAY for n in range((through - FIRST_DAY_V1).days + 1)]
    pairs = [_day_files(symbol, day) for day in days if day not in missing]
    traded, marked = [pair[0] for pair in pairs], [pair[1] for pair in pairs]
    hours, mark_hours = hours_v1(root, traded), hours_v1(root, marked)
    bars, _ = bars_of_hours_v1(hours, hours_in_a_bar, mark_hours)
    paid = []
    for file in _funding_files(symbol, through + _DAY):
        if not (root / file.path).exists():
            break
        paid.append(file)
    # A payment in a missing hour has no mark price; the last traded price before it stands in.
    price, last, mark = {hour[0]: hour[4] for hour in hours}, hours[0][1], {hour[0]: hour[1] for hour in mark_hours}
    at = _at(FIRST_DAY_V1)
    while at <= _at(through + _DAY):
        mark.setdefault(at, last)
        last, at = price.get(at, last), at + _HOUR
    rows: list[tuple[datetime, Decimal, Decimal, int]] = []
    if paid:
        known, _ = payments_v1(root, paid, mark, _at(FIRST_DAY_V1))
        rows = list(zip(known.at, known.rate, known.price, known.interval_seconds, strict=True))
    settled = next((close.date() - _DAY for close in reversed(bars.close_at) if rows and close <= rows[-1][0]), None)
    step = timedelta(hours=8)
    at = rows[-1][0] + step if rows else _at(FIRST_DAY_V1)
    while at <= bars.close_at[-1] + step:  # not known yet: they count as nothing, and the days are not settled
        rows.append((at, Decimal(0), _ONE, 28_800))
        at += step
    return _Market(symbol, bars, funding_series_v1(rows), tuple(missing), settled, (*traded, *marked, *paid))


@dataclass(frozen=True, slots=True)
class TrackedPricesV1:
    """The stored days of all markets as hourly bars."""

    markets: tuple[_Market, ...]
    through: date
    settled: date | None
    files_hash: str


def hourly_prices_v1(root: Path, now: datetime) -> TrackedPricesV1 | None:
    """What the tracking has stored so far, for other rules that are followed on the same days. None before two days are complete."""
    return prices_v1(root, now, 1)


def prices_v1(root: Path, now: datetime, hours_in_a_bar: int) -> TrackedPricesV1 | None:
    """The stored days of all markets as bars of ``hours_in_a_bar`` hours. None before two days are complete."""
    found = {symbol: _through(root, symbol, now.astimezone(UTC).date()) for symbol in SYMBOLS_V1}
    ends = [last for last, _ in found.values() if last is not None]
    if len(ends) < len(found) or min(ends) < FIRST_DAY_V1 + _DAY:
        return None
    through = min(ends)
    try:
        markets = tuple(_market(root, symbol, through, [day for day in missing if day <= through], hours_in_a_bar) for symbol, (_, missing) in found.items())
    except ValueError as error:
        raise ForwardTrackingError("stored_files_unusable") from error
    settled = None if any(market.settled is None for market in markets) else min(market.settled for market in markets if market.settled is not None)
    return TrackedPricesV1(markets, through, settled, _files_hash(root, markets))


def _files_hash(root: Path, markets: Sequence[_Market]) -> str:
    digest = sha256(TRACKING_VERSION_V1.encode())
    for market in markets:
        for file in market.files:
            digest.update(f"\n{file.path} {sha256((root / file.path).read_bytes()).hexdigest()}".encode())
    return digest.hexdigest()


def _rule() -> ResolvedStrategyV1:
    from .fixed_rule_trial_v1 import published_trend_rules_v1

    declared = DECLARATION_V1["rule"]
    for rule in published_trend_rules_v1():
        if rule.key == declared["key"] and rule.strategy.content_hash == declared["strategy_hash"]:
            return rule.strategy.resolve({})
    raise ForwardTrackingError("rule_is_not_the_declared_one")


def _first(bars: BarSeriesV1) -> int:
    """The bar from which the account runs. The rule can decide at its close if no day was missing."""
    return next((i for i, at in enumerate(bars.open_at) if at.date() >= FIRST_DECISION_V1), bars.size)


def _by_day(run: RuleRunV1) -> dict[date, Decimal]:
    return {close.date() - _DAY: value for close, value in zip(run.times, run.equity, strict=True)}


def _next_position(bars: BarSeriesV1, through: date) -> str:
    if through < FIRST_DECISION_V1 or bars.open_at[-1].date() != through or bars.size - bars.run_start[-1] <= LOOK_BACK_V1:
        return "FLAT"
    now, before = bars.close[-1], bars.close[-1 - LOOK_BACK_V1]
    return "LONG" if now > before else "SHORT" if now < before else "UNCHANGED"


def _drawdown(values: Sequence[Decimal]) -> Decimal:
    best, worst = _ONE, Decimal(0)
    for value in values:
        best = max(best, value)
        worst = max(worst, 1 - value / best)
    return worst


def _shown(value: Decimal) -> str:
    return format(value.quantize(_SHOWN), "f")


def _line(run: RuleRunV1, days: Sequence[date]) -> list[Decimal]:
    """The account at the end of every calendar day. It stands still on a missing day and stays at zero once it is used up."""
    known, value, out = _by_day(run), _ONE, []
    for day in days:
        value = known.get(day, Decimal(0) if run.ruined else value)
        out.append(value)
    return out


# -- the report --------------------------------------------------------------------------------------------------------


def tracked_through_v1(root: Path, now: datetime) -> date | None:
    """The last day that a report made now would read on every market, or ``None`` before there is one."""
    ends = [_through(root, symbol, now.astimezone(UTC).date())[0] for symbol in SYMBOLS_V1]
    return None if any(end is None for end in ends) else min(end for end in ends if end is not None)


def register_tracking_v1(registry: ResearchRegistryV1, root: Path, now: datetime, *, independent: bool) -> list[StandingV1]:
    """Record the days a report made now reads in the shared register (A-3), *before* it reads them.

    The days are ``TRACKED`` from the first day of the tracking on; recording them again changes nothing, so a crashed update
    records the same days again. Reserved time is always refused. With ``independent`` (the judgement) time that another
    experiment searched, or that is not known, is refused too; the daily report only records, so that someone else's look
    at the same days is counted against the judgement instead of stopping the report.
    """
    from .research_registry_uses_v1 import register_uses_v1, tracking_uses_v1

    through = tracked_through_v1(root, now)
    if through is None:
        return []
    return register_uses_v1(registry, tracking_uses_v1(declaration_hash_v1(), SYMBOLS_V1, FIRST_DAY_V1, through), now=now, independent=independent)


def tracking_report_v1(root: Path, now: datetime) -> dict[str, Any]:
    """Everything calculated again from the stored files. The same files give the same report, apart from ``made_at``."""
    today = now.astimezone(UTC).date()
    found = {symbol: _through(root, symbol, today) for symbol in SYMBOLS_V1}
    ends = [last for last, _ in found.values()]
    report: dict[str, Any] = {"schema": TRACKING_VERSION_V1, "declaration_hash": declaration_hash_v1(), "made_at": now.astimezone(UTC).isoformat(timespec="seconds"),
                              "state": "COLLECTING", "through": None, "settled": None, "files_hash": None, "markets": [], "together": None, "curve": []}
    through = None if any(end is None for end in ends) else min(end for end in ends if end is not None)
    if through is not None and (through - FIRST_DAY_V1).days >= 1:
        report |= _figures(root, through, {symbol: [day for day in missing if day <= through] for symbol, (_, missing) in found.items()})
    report["content_hash"] = sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    return report


def _figures(root: Path, through: date, missing: Mapping[str, Sequence[date]]) -> dict[str, Any]:
    plan = _rule()
    try:
        markets = [_market(root, symbol, through, missing[symbol]) for symbol in SYMBOLS_V1]
    except ValueError as error:
        raise ForwardTrackingError("stored_files_unusable") from error
    settled = None if any(market.settled is None for market in markets) else min(market.settled for market in markets if market.settled is not None)
    rows: list[dict[str, Any]] = [{"symbol": m.symbol, "next_position": _next_position(m.bars, through), "missing_days": [day.isoformat() for day in m.missing]} for m in markets]
    out: dict[str, Any] = {"through": through.isoformat(), "settled": None if settled is None else settled.isoformat(), "files_hash": _files_hash(root, markets), "markets": rows}
    days = [FIRST_DECISION_V1 + n * _DAY for n in range((through - FIRST_DECISION_V1).days + 1)]
    if len(days) < 2 or any(m.bars.size - _first(m.bars) < 2 for m in markets):
        return out
    lines: dict[str, list[list[Decimal]]] = {"rule": [], "dear": [], "hold": []}
    for market, row in zip(markets, rows, strict=True):
        start = _first(market.bars)
        run, stressed = (run_rule_strategy_v1(market.bars, plan, costs, capital=_ONE, start=start, funding=market.funding) for costs in (COSTS_V1, DEAR_V1))
        hold = buy_and_hold_v1(market.bars, COSTS_V1, capital=_ONE, start=start, funding=market.funding)
        for name, one in (("rule", run), ("dear", stressed), ("hold", hold)):
            lines[name].append(_line(one, days))
        value = lines["rule"][-1]
        still_open = bool(run.trades) and run.trades[-1].exit_reason == EXIT_END
        trade = run.trades[-1] if still_open else None
        row |= {"position": "FLAT" if trade is None else "LONG" if trade.direction > 0 else "SHORT",
                "since": None if trade is None else trade.opened_at.date().isoformat(), "closed_trades": len(run.trades) - still_open,
                "net_return": _shown(value[-1] - 1), "max_drawdown": _shown(_drawdown(value)), "holding": _shown(lines["hold"][-1][-1] - 1)}
    with localcontext(prec=50):
        rule, stressed_line, holding = ([sum(values, Decimal(0)) / len(markets) for values in zip(*lines[name], strict=True)] for name in ("rule", "dear", "hold"))
        together = {"net_return": _shown(rule[-1] - 1), "with_double_costs": _shown(stressed_line[-1] - 1), "max_drawdown": _shown(_drawdown(rule)),
                    "holding": _shown(holding[-1] - 1),
                    "settled_net_return": None if settled is None or settled < days[0] else _shown(rule[(settled - days[0]).days] - 1)}
    return {**out, "state": "RUNNING", "together": together,
            "curve": [{"day": day.isoformat(), "rule": _shown(one), "holding": _shown(other)} for day, one, other in zip(days, rule, holding, strict=True)]}


def write_report_v1(root: Path, report: Mapping[str, Any]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    target = root / REPORT_NAME_V1
    part = target.with_name(f"{target.name}.part")
    part.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(part, target)
    return target


def read_report_v1(root: Path) -> dict[str, Any] | None:
    """The last report, or None before the first one. A changed or foreign file is refused."""
    try:
        with (root / REPORT_NAME_V1).open("rb") as file:
            raw = file.read(_MAX_REPORT + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ForwardTrackingError("report_unreadable") from error
    try:
        report = json.loads(raw) if len(raw) <= _MAX_REPORT else None
    except ValueError as error:
        raise ForwardTrackingError("report_unreadable") from error
    if not isinstance(report, dict) or report.get("schema") != TRACKING_VERSION_V1:
        raise ForwardTrackingError("report_unreadable")
    body = {key: value for key, value in report.items() if key != "content_hash"}
    if report.get("content_hash") != sha256(json.dumps(body, sort_keys=True).encode()).hexdigest():
        raise ForwardTrackingError("report_was_altered")
    if report["declaration_hash"] != declaration_hash_v1():
        raise ForwardTrackingError("report_of_another_declaration")
    return report


# -- the judgement -----------------------------------------------------------------------------------------------------


def judge_v1(root: Path, now: datetime, standings: Sequence[StandingV1] | None = None) -> dict[str, Any]:
    """The one judgement. Refused until every day of its window is settled; the same files always give the same answer.

    ``standings`` are what the shared register said when the judged days were recorded (``register_tracking_v1`` with
    ``independent``). The level spent is the declared one or the register's stricter one, where other experiments tested the
    same days. Without them the verdict cannot be ``SHOWN_FORWARD``: an unrecorded judgement is no independent evidence.
    """
    report = tracking_report_v1(root, now)
    if report["settled"] is None or date.fromisoformat(report["settled"]) < JUDGED_AFTER_V1:
        raise ForwardTrackingError("too_early_to_judge")
    import numpy as np

    from .alpha_discovery_v1 import market_mean_v1
    from .rule_strategy_kernel_v1 import RuleKernelV1
    from .search_statistics_v1 import TEST_BLOCKS_V1, MaxTestV1, block_score_v1

    plan, terms, today = _rule(), DECLARATION_V1["judgement"], now.astimezone(UTC).date()
    sums: list[Any] = []
    ends: list[tuple[Decimal, Decimal]] = []
    length = (JUDGED_AFTER_V1 - FIRST_DECISION_V1).days + 1
    for symbol in SYMBOLS_V1:
        _, missing = _through(root, symbol, today)
        market = _market(root, symbol, date.fromisoformat(report["through"]), [day for day in missing if day.isoformat() <= report["through"]])
        bars, start = market.bars, _first(market.bars)
        stop = next(i for i in range(bars.size, 0, -1) if bars.open_at[i - 1].date() <= JUDGED_AFTER_V1)
        run, stressed = (run_rule_strategy_v1(bars, plan, costs, capital=_ONE, start=start, stop=stop, funding=market.funding) for costs in (COSTS_V1, DEAR_V1))
        given = market_mean_v1(RuleKernelV1(bars), COSTS_V1, market.funding, start, stop)
        blocks, before = np.zeros(TEST_BLOCKS_V1), 1.0
        for close, value, held in zip(run.times, run.equity, run.held, strict=True):
            block = ((close.date() - _DAY - FIRST_DECISION_V1).days * TEST_BLOCKS_V1) // length
            blocks[block] += float(value) / before - 1 - given * float(plan.fraction) * held
            before = float(value)
        sums.append(blocks)
        ends.append((run.equity[-1], stressed.equity[-1]))
    column = np.mean(sums, axis=0)[:, None]
    test = MaxTestV1(seed=terms["seed"], draws=terms["draws"])
    p = float(test.p_values(block_score_v1(column), test.maxima(column))[0])
    levels = [float(terms["level"])] + ([] if standings is None else [item.level(float(terms["level"])) or 0.0 for item in standings])
    level = min(levels)
    net, dear_net = (sum((end[i] for end in ends), Decimal(0)) / len(ends) - 1 for i in (0, 1))
    reasons = [name for name, failed in (("NOT_BETTER_THAN_LUCK", p > level), ("NO_PROFIT_AFTER_COSTS", net <= 0),
                                         ("FAILS_WITH_HIGHER_COSTS", dear_net <= 0), ("NOT_RECORDED_IN_THE_REGISTER", not standings)) if failed]
    return {"schema": TRACKING_VERSION_V1, "declaration_hash": declaration_hash_v1(), "files_hash": report["files_hash"], "p_value": round(p, 6),
            "level": level, "register": None if standings is None else [item.standing for item in standings], "net_return": _shown(net), "with_double_costs": _shown(dear_net), "reasons": reasons, "verdict": "NOT_SHOWN" if reasons else "SHOWN_FORWARD",
            "authority": "RESEARCH_ONLY", "promotable": False}


# -- the route ---------------------------------------------------------------------------------------------------------


def forward_tracking_router_v1(*, operator: Callable[..., Any]) -> APIRouter:
    router = APIRouter()

    @router.get("/forward-tracking")
    def read(request: Request, _: None = Depends(operator)) -> dict[str, Any]:
        root: Path | None = request.app.state.forward_tracking_root
        hosted: dict[str, Any] | None = None
        snapshots = getattr(request.app.state, "pilot_snapshot_root", None)
        if snapshots is not None:  # a hosted terminal: the daily job of pilot_hosting_v1 wrote what is shown
            from .pilot_hosting_v1 import (
                DirectorySnapshotStoreV1,
                PilotHostingError,
                publication_v1,
            )

            try:
                root, hosted = publication_v1(DirectorySnapshotStoreV1(snapshots), Path(tempfile.gettempdir()) / "pilot-view", datetime.now(UTC))
            except PilotHostingError as error:
                raise HTTPException(status_code=503, detail=error.code) from error
            except OSError as error:
                raise HTTPException(status_code=503, detail="snapshots_unreadable") from error
        try:
            report = None if root is None else read_report_v1(root)
        except ForwardTrackingError as error:
            raise HTTPException(status_code=503, detail=error.code) from error
        from .prospective_pilot_v1 import pilot_view_v1  # it is built on this module

        return {"version": TRACKING_VERSION_V1, "authority": "RESEARCH_ONLY", "connected": root is not None,
                "declaration": {**DECLARATION_V1, "hash": declaration_hash_v1()}, "report": report,
                "pilot": pilot_view_v1(root, datetime.now(UTC)), "hosted": hosted}

    return router


__all__ = [
    "DECLARATION_V1", "FIRST_DAY_V1", "FIRST_DECISION_V1", "JUDGED_AFTER_V1", "REPORT_NAME_V1", "STORE_VARIABLE_V1", "TRACKING_VERSION_V1",
    "BinanceHistoryError", "ForwardTrackingError", "TrackedPricesV1", "declaration_hash_v1", "download_tracking_v1", "forward_tracking_router_v1",
    "hourly_prices_v1", "judge_v1", "prices_v1", "read_report_v1", "tracking_report_v1", "write_report_v1",
]
