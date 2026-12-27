"""Hourly prices and funding of BTC, ETH and SOL perpetual contracts from the public Binance Vision archive.

    python scripts/binance_history.py download --symbol BTCUSDT --first 2020-01 --last 2026-07
    python scripts/binance_history.py check --symbol BTCUSDT --first 2020-01 --last 2026-07

``download`` fetches only what is not there yet and only while the published terms are the ones the owner approved.
``check`` reads everything again and prints counts, never prices. Files go to ``~/.trade_platform/binance-vision``
unless ``--root`` names another folder. They are for personal use: do not pass them on.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, date, datetime
from datetime import time as time_of_day
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trade_platform.binance_vision_um_history_v1 import (
    SYMBOLS_V1,
    TIMEFRAMES_V1,
    BinanceHistoryError,
    download_v1,
    files_v1,
    market_history_v1,
)
from trade_platform.funding_series_v1 import FundingSeriesError
from trade_platform.research_registry_uses_v1 import acquired_uses_v1, register_uses_v1
from trade_platform.research_registry_v1 import RegistryError, default_registry_v1
from trade_platform.rule_strategy_engine_v1 import RuleStrategyEngineError

DEFAULT_ROOT = Path.home() / ".trade_platform" / "binance-vision"


def month(text: str) -> date:
    return date.fromisoformat(f"{text}-01")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("download", "check"))
    parser.add_argument("--symbol", choices=SYMBOLS_V1, required=True)
    parser.add_argument("--first", type=month, required=True, help="first month, for example 2020-01")
    parser.add_argument("--last", type=month, required=True, help="last month")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    try:
        if args.command == "download":
            now = datetime.now(UTC)
            following = date(args.last.year + args.last.month // 12, args.last.month % 12 + 1, 1)
            # Fetching is recorded as ACQUIRED (no research, allowed in reserved time) so the register knows the files exist.
            register_uses_v1(default_registry_v1(now), acquired_uses_v1("binance-vision-um-history", "data.binance.vision", [args.symbol],
                                                                         datetime.combine(args.first, time_of_day(), UTC),
                                                                         datetime.combine(following, time_of_day(), UTC)), now=now)
            new, known = download_v1(args.root, files_v1(args.symbol, args.first, args.last), pause=lambda: time.sleep(0.1))
            print(json.dumps({"symbol": args.symbol, "new_files": new, "files_already_there": known}))
            return 0
        for timeframe in TIMEFRAMES_V1:
            history = market_history_v1(args.root, args.symbol, args.first, args.last, timeframe=timeframe)
            print(json.dumps({
                "symbol": args.symbol, "timeframe": timeframe, "bars": history.bars.size, "first_open": history.bars.open_at[0].isoformat(),
                "last_close": history.bars.close_at[-1].isoformat(), "incomplete_bars": history.incomplete_bars, "missing_hours": history.missing_hours,
                "payments": len(history.funding.at), "odd_intervals": history.odd_intervals, "files_hash": history.files_hash}))
    except (BinanceHistoryError, FundingSeriesError, RuleStrategyEngineError, RegistryError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
