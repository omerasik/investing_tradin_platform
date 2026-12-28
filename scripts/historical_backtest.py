"""A bounded backtest on the recorded history, from a request file, with the same function the terminal uses (A-5).

    python scripts/historical_backtest.py run --request request.json
    python scripts/historical_backtest.py status

``request.json`` holds what the page sends: ``markets``, ``timeframe``, ``start``, ``end``, ``capital``, ``costs``,
``strategy`` and, if wanted, ``maintenance``. The report is kept in the vault of evidence and recorded in the register of
research, exactly as a run from the terminal is. ``RESEARCH_ONLY``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trade_platform.historical_backtest_v1 import (
    HISTORY_ROOT_VARIABLE_V1,
    BacktestRefused,
    history_status_v1,
    run_historical_backtest_v1,
)
from trade_platform.research_registry_v1 import RegistryError, default_registry_v1
from trade_platform.research_results_v1 import VAULT_VARIABLE_V1, keep_report_v1

HOME = Path.home() / ".trade_platform"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "status"))
    parser.add_argument("--request", type=Path)
    parser.add_argument("--root", type=Path, default=Path(os.environ.get(HISTORY_ROOT_VARIABLE_V1) or HOME / "binance-vision"))
    parser.add_argument("--vault", type=Path, default=Path(os.environ.get(VAULT_VARIABLE_V1) or HOME / "my-terminal" / "evidence"))
    args = parser.parse_args(argv)
    if args.command == "status":
        print(json.dumps(history_status_v1(args.root), indent=1))
        return 0
    if args.request is None:
        parser.error("--request is needed")
    now = datetime.now(UTC)
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        report, usage = run_historical_backtest_v1(request, history_root=args.root, registry=default_registry_v1(now), now=now)
        kept = keep_report_v1(args.vault, report, now=now)
    except (BacktestRefused, RegistryError, OSError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    rows = report["markets"]
    print(json.dumps({"authority": "RESEARCH_ONLY", "id": kept, "experiment": report["experiment"], "content_hash": report["content_hash"],
                      **usage, "markets": [{"symbol": row["symbol"], "net_return": row["measures"]["net_return"],
                                            "max_drawdown": row["measures"]["max_drawdown"], "trades": row["measures"]["trades"]} for row in rows],
                      "together": None if report["together"] is None else report["together"]["measures"]["net_return"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
