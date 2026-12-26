"""Let the automatic search work for a while on BTC, ETH and SOL. No order is placed anywhere.

    python scripts/auto_search.py --minutes 10

It makes new strategies, tests them and keeps the best (``trade_platform.auto_search_v1`` says how). The first run fetches the hourly
prices and funding of the three markets from the public Binance archive, about 500 files. Your own terminal starts it by itself.
From 2027 on it fixes the best strategy of each month and follows it on new days with virtual money (``trade_platform.auto_follow_v1``).
Only one can run in a folder at a time; it can be stopped at any moment and goes on where it was. Files go to
``~/.trade_platform/auto-search`` unless ``--root`` names another folder. They are for personal use: do not pass them on.

The terms of the search are fixed below. A change of any of them starts a new search with a new count of tries.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import sys
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trade_platform.auto_follow_v1 import (
    AutoFollowStoreV1,
    choose_v1,
    follow_v1,
    read_follow_report_v1,
)
from trade_platform.auto_search_v1 import (
    AutoSearchError,
    AutoSearchV1,
    plan_v1,
    write_run_v1,
)
from trade_platform.binance_vision_um_history_v1 import (
    BinanceHistoryError,
    download_v1,
    files_v1,
    market_history_v1,
)
from trade_platform.fixed_rule_trial_v1 import TrialMarketV1
from trade_platform.forward_tracking_v1 import ForwardTrackingError, hourly_prices_v1
from trade_platform.prop_firm_test_v1 import parse_rulebook_v1
from trade_platform.rule_strategy_engine_v1 import CostAssumptionsV1
from trade_platform.single_instance_lock_v1 import (
    InstanceLockHeldError,
    exclusive_instance_lock_v1,
)

DEFAULT_ROOT = Path.home() / ".trade_platform" / "auto-search"
#: First month with hourly prices that every rule may look back on. The owner chose these three markets.
MARKETS = (("BTCUSDT", date(2020, 1, 1)), ("ETHUSDT", date(2020, 1, 1)), ("SOLUSDT", date(2020, 9, 1)))
LAST_MONTH = date(2024, 8, 1)
TERMS = {
    "synthetic": False,
    # The time that earlier campaigns searched already. The months from 2024-11 to 2026-07 were used by
    # other studies too; this search never reads them, so it adds no use, and its files end before them.
    "start": datetime(2020, 12, 1, tzinfo=UTC), "stop": datetime(2024, 8, 22, tzinfo=UTC),
    # Taker fee of a normal account and slippage, for each side of a trade; funding is the published one.
    "costs": CostAssumptionsV1(Decimal("0.05"), Decimal(0), Decimal("0.02"), Decimal(0), Decimal(0)), "cost_stress": Decimal(2),
    "risk_percent": Decimal(1),  # of the account on each trade, set by the owner
    "minimum_trades": 50, "strategies": 16, "settings": 96, "seed": 20261224, "draws": 1999,
}


def prices(root: Path, note) -> list[TrialMarketV1]:
    folder, done = root / "prices", root / "prices-complete.json"
    wanted = [[symbol, first.isoformat(), LAST_MONTH.isoformat()] for symbol, first in MARKETS]
    if not done.exists() or json.loads(done.read_text(encoding="utf-8")) != wanted:
        note(prices="started")
        new = 0
        for symbol, first in MARKETS:
            new += download_v1(folder, files_v1(symbol, first, LAST_MONTH), pause=lambda: time.sleep(0.05))[0]
        done.write_text(json.dumps(wanted), encoding="utf-8")
        note(prices="complete", new_files=new)
    histories = [market_history_v1(folder, symbol, first, LAST_MONTH, timeframe="1h") for symbol, first in MARKETS]
    return [TrialMarketV1(history.symbol, history.bars, history.funding) for history in histories]


def follow(root: Path, tracking: Path, search: AutoSearchV1, now: datetime, note) -> None:
    """Fix the best strategy of the month and look at the new days of those that are followed."""
    store = AutoFollowStoreV1(root)
    chosen, before = choose_v1(store, search.plan, search.store.state()[1], now), read_follow_report_v1(root)
    if chosen is not None:
        note(followed=chosen["strategy_hash"], starts=chosen["starts_on"])
    elif before is not None and (not before["followed"] or before["through"] == (now.date() - timedelta(days=1)).isoformat() and before["made_at"][:10] == now.date().isoformat()):
        return  # nothing is followed, or everything published was read today
    report = follow_v1(store, hourly_prices_v1(tracking, now) if store.rows() else None, now)
    note(following=len(report["followed"]), through=report["through"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--tracking", type=Path, help="folder of the forward tracking; the best is followed on its days")
    parser.add_argument("--minutes", type=float, required=True, help="no new round begins after this time")
    args = parser.parse_args(argv)

    def now() -> datetime:
        return datetime.now(UTC)

    def note(**what: object) -> None:
        print(json.dumps({"at": now().isoformat(timespec="seconds"), **what}), flush=True)

    if hasattr(os, "nice"):
        os.nice(10)
    def terminated(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminated)
    until, state = now() + timedelta(minutes=args.minutes), "BUDGET_USED"
    try:
        with exclusive_instance_lock_v1(args.root, "auto-search"):
            write_run_v1(args.root, "WORKING", now())
            asked = json.loads((Path(__file__).parent / "ftmo_programs.json").read_text(encoding="utf-8"))
            rulebooks = [parse_rulebook_v1(item["rules"], item["source"], reader="auto search", today=now().date()) for item in asked]
            markets = prices(args.root, note)
            search = AutoSearchV1(plan_v1(markets, **TERMS), markets, args.root, rulebooks=rulebooks)
            while now() < until:
                report = search.round(now)
                if report is None:
                    state = "EXHAUSTED"
                    note(search="every combination was tried")
                    break
                write_run_v1(args.root, "WORKING", now())
                note(round=report["rounds"], strategies=report["strategies"], settings=report["settings"], listed=len(report["board"]))
            if args.tracking:
                follow(args.root, args.tracking, search, now(), note)
            write_run_v1(args.root, state, now())
    except InstanceLockHeldError:
        note(search="is already running")  # that one says what it is doing
    except KeyboardInterrupt:
        write_run_v1(args.root, "STOPPED", now())
        note(search="was stopped and goes on at the next start")
    except (AutoSearchError, BinanceHistoryError, ForwardTrackingError, OSError, ValueError, sqlite3.Error) as error:
        problem = f"{type(error).__name__}: {str(error)[:200]}"
        note(problem=problem)
        write_run_v1(args.root, "FAILED", now(), problem=type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
