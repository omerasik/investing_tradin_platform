"""The best of the automatic search, followed on new prices with virtual money.

``RESEARCH_ONLY``. No order and no broker; the money is invented. A list made from past prices proves nothing, because the search
has seen them again and again. What a strategy does on days that did not exist when it was found is the only new evidence.

Once a month
------------
The first strategy of the list whose past account never fell by :data:`DRAWDOWN_LIMIT_V1` or more is fixed: its rules, its costs,
the day it begins and the day it is judged are stored and never change. A strategy that is nearly the same as one that is being
followed is passed over. At most :data:`PLACES_V1` are followed at once. If none qualifies, none is taken that month.

How one ends
------------
- Its virtual account falls by the limit from its high, at the close of any hour: it is ended and its place is free again. The
  limit is the owner's own (at most 10 % drawdown), so a strategy that breaks it is of no use whatever it earns later.
- Two years are over: it is judged once, against luck, at the level ``0.05 / (k (k + 1))`` for the k-th strategy that was ever
  followed. The levels of all of them together stay below 5 %, so following many does not make a lucky one look real.

The days are those of ``forward_tracking_v1`` (from 2027-01-01) and are read as hourly bars. Rules that look far back must wait
until enough of them exist; the months between the search and 2027 are not read to shorten that wait. Funding is published by
month, so rules that read it are followed as far as the last finished month.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from .auto_search_v1 import AutoSearchError, alike_v1, read_checked_v1, shown_v1, write_checked_v1
from .forward_tracking_v1 import FIRST_DAY_V1, TrackedPricesV1
from .rule_strategy_engine_v1 import (
    EXIT_END,
    CostAssumptionsV1,
    buy_and_hold_v1,
    run_rule_strategy_v1,
    with_funding_v1,
)
from .rule_strategy_v1 import FEATURES_V1, parse_rule_strategy_v1

if TYPE_CHECKING:
    from .auto_search_v1 import SearchPlanV1
    from .research_registry_v1 import ResearchRegistryV1, StandingV1

AUTO_FOLLOW_VERSION_V1: Final = "auto-follow-v1"
FOLLOW_REPORT_V1: Final = "auto-follow.json"
PLACES_V1: Final = 5
DRAWDOWN_LIMIT_V1: Final = Decimal("0.10")
LENGTH_V1: Final = timedelta(days=730)
_LEVEL: Final = Decimal("0.05")
_DRAWS: Final = 99_999  # the smallest p-value is 0.00001, which the level reaches only after 70 strategies, so after five years
_DAY: Final = timedelta(days=1)
_ONE: Final = Decimal(1)
_ENDED: Final = ("LIMIT_BROKEN", "SHOWN_FORWARD", "NOT_SHOWN")
_MAX_REPORT: Final = 8_000_000


def _at(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


class AutoFollowStoreV1:
    """What was fixed is only ever added. ``final`` is written once, when a strategy ends."""

    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root, self.path = root, root / "followed.sqlite"
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS followed (number INTEGER PRIMARY KEY, month TEXT NOT NULL UNIQUE, strategy_hash TEXT NOT NULL UNIQUE, "
                       "declaration TEXT NOT NULL, declaration_hash TEXT NOT NULL, final TEXT)")

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=60)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def rows(self) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
        with self._open() as db:
            found = db.execute("SELECT declaration, declaration_hash, final FROM followed ORDER BY number").fetchall()
        for text, digest, _ in found:
            if sha256(text.encode()).hexdigest() != digest:
                raise AutoSearchError("a_fixed_strategy_was_altered")
        return [(json.loads(text), None if final is None else json.loads(final)) for text, _, final in found]

    def add(self, declaration: Mapping[str, Any]) -> None:
        text = json.dumps(declaration, sort_keys=True)
        with self._open() as db:
            db.execute("INSERT INTO followed (number, month, strategy_hash, declaration, declaration_hash) VALUES (?, ?, ?, ?, ?)",
                       (declaration["number"], declaration["chosen_on"][:7], declaration["strategy_hash"], text, sha256(text.encode()).hexdigest()))

    def end(self, number: int, final: Mapping[str, Any]) -> None:
        with self._open() as db:
            db.execute("UPDATE followed SET final = ? WHERE number = ? AND final IS NULL", (json.dumps(final, sort_keys=True), number))


def choose_v1(store: AutoFollowStoreV1, plan: SearchPlanV1, board: Sequence[Mapping[str, Any]], now: datetime) -> dict[str, Any] | None:
    """Fix the best strategy of this month, if none was fixed yet and one qualifies."""
    today, rows = now.astimezone(UTC).date(), store.rows()
    active = [declared for declared, final in rows if final is None]
    if today < FIRST_DAY_V1 or len(active) >= PLACES_V1 or (rows and rows[-1][0]["chosen_on"][:7] >= today.isoformat()[:7]):
        return None
    before = {declared["strategy_hash"] for declared, _ in rows}
    for row in board:
        if row["result"] is None:
            return None  # a better one is still being calculated; the next round asks again
        if row["strategy_hash"] in before or Decimal(row["result"]["max_drawdown"]) >= DRAWDOWN_LIMIT_V1 or any(alike_v1(row["line"], one["line"]) for one in active):
            continue
        document = parse_rule_strategy_v1(row["document"])
        longest = max(length for _, lengths in document.resolve({}).features() for length in (*lengths, 1))
        starts = max(today + _DAY, FIRST_DAY_V1 + timedelta(days=(longest + 2) // 24 + 1))
        number = len(rows) + 1
        declaration = {
            "version": AUTO_FOLLOW_VERSION_V1, "number": number, "chosen_on": today.isoformat(), "strategy_hash": row["strategy_hash"], "document": row["document"],
            "rules": row["rules"], "exits": row["exits"], "reason_to_expect_it": row["reason_to_expect_it"], "past": row["result"], "line": row["line"],
            "plan_hash": plan.plan_hash, "synthetic": plan.synthetic, "costs": plan.costs.payload(), "cost_stress": str(plan.cost_stress),
            "starts_on": starts.isoformat(), "judged_after": (starts + LENGTH_V1 - _DAY).isoformat(),
            "level": format(_LEVEL / (number * (number + 1)), "f"), "drawdown_limit": str(DRAWDOWN_LIMIT_V1)}
        store.add(declaration)
        return declaration
    return None


# -- the figures -------------------------------------------------------------------------------------------------------


def _figures(declared: Mapping[str, Any], prices: TrackedPricesV1, standings: Sequence[StandingV1] | None = None) -> dict[str, Any]:
    from .alpha_discovery_v1 import scaled_costs_v1

    starts, last = date.fromisoformat(declared["starts_on"]), date.fromisoformat(declared["judged_after"])
    plan = parse_rule_strategy_v1(declared["document"]).resolve({})
    reads_funding = any(FEATURES_V1[kind].needs == "funding" for kind, _ in plan.features())
    # A rule that reads the funding can only be followed as far as the funding is published.
    through = prices.settled if reads_funding else prices.through
    if through is None or through < starts:
        return {"state": "WAITING", "through": None}
    begin, end = _at(starts), min(_at(through), _at(last)) + _DAY
    costs = CostAssumptionsV1(**{name: Decimal(value) for name, value in declared["costs"].items()})
    dear = scaled_costs_v1(costs, Decimal(declared["cost_stress"]))
    hours = [begin + timedelta(hours=n + 1) for n in range(int((end - begin) / timedelta(hours=1)))]
    lines: dict[str, list[list[Decimal]]] = {"own": [], "dear": [], "hold": []}
    markets, parts = [], []
    for market in prices.markets:
        bars = with_funding_v1(market.bars, market.funding) if reads_funding else market.bars
        start = next((i for i, at in enumerate(bars.open_at) if at >= begin), bars.size)
        stop = next((i for i in range(bars.size, 0, -1) if bars.close_at[i - 1] <= end), 0)
        if stop - start < 2:
            return {"state": "WAITING", "through": None}
        run, stressed = (run_rule_strategy_v1(bars, plan, one, capital=_ONE, start=start, stop=stop, funding=market.funding) for one in (costs, dear))
        hold = buy_and_hold_v1(bars, costs, capital=_ONE, start=start, stop=stop, funding=market.funding)
        for name, one in (("own", run), ("dear", stressed), ("hold", hold)):
            known, value, line = dict(zip(one.times, one.equity, strict=True)), _ONE, []
            for at in hours:  # stands still in a missing hour, and at zero once it is used up
                value = known.get(at, Decimal(0) if one.ruined and at > one.times[-1] else value)
                line.append(value)
            lines[name].append(line)
        trade = run.trades[-1] if run.trades and run.trades[-1].exit_reason == EXIT_END else None
        markets.append({"market": market.symbol, "position": "FLAT" if trade is None else "LONG" if trade.direction > 0 else "SHORT",
                        "trades": len(run.trades) - (trade is not None), "net_return": shown_v1(lines["own"][-1][-1] - 1)})
        parts.append((market, run, start, stop))
    with localcontext(prec=50):
        own, stressed_line, hold_line = ([sum(values, Decimal(0)) / len(markets) for values in zip(*lines[name], strict=True)] for name in ("own", "dear", "hold"))
        best, fall, broken = _ONE, Decimal(0), None
        for at, value in zip(hours, own, strict=True):
            best = max(best, value)
            fall = max(fall, 1 - value / best)
            # The newest value holds the cost of closing, which is not paid if the position stays. So it counts from the next day on.
            if fall >= Decimal(declared["drawdown_limit"]) and (at < hours[-1] or end > _at(last)):
                broken = at
                break
        stop_at = len(hours) if broken is None else hours.index(broken) + 1
        ends = [n for n in range(23, stop_at, 24)]
        if broken is not None and stop_at % 24:
            ends.append(stop_at - 1)
        curve = [{"at": (hours[n] - timedelta(seconds=1)).isoformat(), "own": shown_v1(own[n]), "holding": shown_v1(hold_line[n])} for n in ends]
        found = {"state": "RUNNING" if broken is None else "LIMIT_BROKEN", "through": (hours[stop_at - 1] - timedelta(seconds=1)).date().isoformat(),
                 "net_return": shown_v1(own[stop_at - 1] - 1), "with_higher_costs": shown_v1(stressed_line[stop_at - 1] - 1), "holding": shown_v1(hold_line[stop_at - 1] - 1),
                 "max_drawdown": shown_v1(fall), "markets": markets, "curve": curve}
    if broken is not None:
        found["markets"] = []  # their figures would reach past the end
    elif prices.settled is not None and prices.settled >= last:
        found |= _judged(declared, parts, begin, end, float(plan.fraction), own[-1], stressed_line[-1], costs, standings)
    return found


def _judged(declared: Mapping[str, Any], parts: Sequence[Any], begin: datetime, end: datetime, fraction: float, own: Decimal, dear: Decimal,
            costs: CostAssumptionsV1, standings: Sequence[StandingV1] | None = None) -> dict[str, Any]:
    """The one judgement: better than what the market gave to everybody, beyond luck, and with a profit at higher costs.

    ``standings`` are what the shared register said of the judged days when they were recorded. The level is the declared one or
    the register's stricter one; time that was searched or is not known gives no level. Without them nothing is shown forward.
    """
    import numpy as np

    from .alpha_discovery_v1 import market_mean_v1
    from .rule_strategy_kernel_v1 import RuleKernelV1
    from .search_statistics_v1 import TEST_BLOCKS_V1, MaxTestV1, block_score_v1

    sums = []
    for market, run, start, stop in parts:
        given = market_mean_v1(RuleKernelV1(market.bars), costs, market.funding, start, stop)
        blocks, before = np.zeros(TEST_BLOCKS_V1), 1.0
        for close, value, held in zip(run.times, run.equity, run.held, strict=True):
            block = int((close - begin - timedelta(seconds=1)) / (end - begin) * TEST_BLOCKS_V1)
            blocks[block] += float(value) / before - 1 - given * fraction * held
            before = float(value)
        sums.append(blocks)
    column = np.mean(sums, axis=0)[:, None]
    test = MaxTestV1(seed=declared["number"], draws=_DRAWS)
    p = float(test.p_values(block_score_v1(column), test.maxima(column))[0])
    level = min([float(declared["level"]), *((item.level(float(declared["level"])) or 0.0) for item in standings or ())])
    reasons = [name for name, failed in (("NOT_BETTER_THAN_LUCK", p > level), ("NO_PROFIT_AFTER_COSTS", own <= 1),
                                         ("FAILS_WITH_HIGHER_COSTS", dear <= 1), ("NOT_RECORDED_IN_THE_REGISTER", not standings),
                                         ("WINDOW_NOT_INDEPENDENT", any(item.level(0.05) is None for item in standings or ()))) if failed]
    return {"state": "NOT_SHOWN" if reasons else "SHOWN_FORWARD", "p_value": round(p, 6), "level": level, "reasons": reasons}


def follow_v1(store: AutoFollowStoreV1, prices: TrackedPricesV1 | None, now: datetime,
              registry: ResearchRegistryV1 | None = None) -> dict[str, Any]:
    """Everything calculated again for the strategies that are still followed; writes and returns the report.

    With a ``registry`` the days each followed strategy reads are recorded there (``TRACKED``) before they are read. Reserved
    time is refused; the report stays ``RESEARCH_ONLY`` and never promotable, whatever the register says.
    """
    out, standings = [], {}
    if registry is not None and prices is not None:
        from .forward_tracking_v1 import SYMBOLS_V1
        from .research_registry_uses_v1 import followed_uses_v1, register_uses_v1

        for declared, final in store.rows():
            starts = date.fromisoformat(declared["starts_on"])
            last = min(prices.through, date.fromisoformat(declared["judged_after"]))
            if final is None and last >= starts:
                experiment = sha256(json.dumps(declared, sort_keys=True).encode()).hexdigest()
                standings[declared["number"]] = register_uses_v1(registry, followed_uses_v1(experiment, SYMBOLS_V1, _at(starts), _at(last) + _DAY), now=now)
    for declared, final in store.rows():
        found = (final if final is not None else {"state": "WAITING", "through": None} if prices is None
                 else _figures(declared, prices, standings.get(declared["number"])))
        # Funding is published after the end of its month and can still move the past, so an end is final only once it is known.
        if final is None and found["state"] in _ENDED and prices is not None and prices.settled is not None and str(found["through"]) <= prices.settled.isoformat():
            store.end(declared["number"], found)
        out.append({**{name: value for name, value in declared.items() if name not in ("line", "document", "version")}, **found})
    report: dict[str, Any] = {"schema": AUTO_FOLLOW_VERSION_V1, "authority": "RESEARCH_ONLY", "promotable": False, "money": "VIRTUAL",
                              "made_at": now.astimezone(UTC).isoformat(timespec="seconds"), "through": None if prices is None else prices.through.isoformat(),
                              "files_hash": None if prices is None else prices.files_hash, "places": PLACES_V1, "first_day": FIRST_DAY_V1.isoformat(),
                              "drawdown_limit": str(DRAWDOWN_LIMIT_V1), "followed": out}
    return write_checked_v1(store.root / FOLLOW_REPORT_V1, report)


def read_follow_report_v1(root: Path) -> dict[str, Any] | None:
    """The last report, or None before the first one. A changed or foreign file is refused."""
    return read_checked_v1(root / FOLLOW_REPORT_V1, AUTO_FOLLOW_VERSION_V1, _MAX_REPORT)


__all__ = ["AUTO_FOLLOW_VERSION_V1", "DRAWDOWN_LIMIT_V1", "FOLLOW_REPORT_V1", "PLACES_V1", "AutoFollowStoreV1", "choose_v1", "follow_v1", "read_follow_report_v1"]
