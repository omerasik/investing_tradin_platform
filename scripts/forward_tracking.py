"""Follow one fixed rule forward with virtual money on BTC, ETH and SOL. No order is placed anywhere.

    python scripts/forward_tracking.py update
    python scripts/forward_tracking.py judge

``update`` fetches the days that the public Binance archive has published since the last time and writes the report that the
terminal shows. It may run at any time and as often as wanted: days that were missed are fetched later, and the same files
give the same result. ``judge`` answers once the declared time is over and refuses before. Both record the days they read
in the shared register of research (``research_registry_v1``) before reading them, and stop if it refuses. Files go to
``~/.trade_platform/forward-tracking`` unless ``--root`` names another folder. They are for personal use: do not pass them on.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trade_platform.binance_vision_um_history_v1 import BinanceHistoryError
from trade_platform.forward_tracking_v1 import (
    ForwardTrackingError,
    download_tracking_v1,
    judge_v1,
    register_tracking_v1,
    tracking_report_v1,
    write_report_v1,
)
from trade_platform.research_registry_v1 import RegistryError, default_registry_v1

DEFAULT_ROOT = Path.home() / ".trade_platform" / "forward-tracking"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("update", "judge"))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    now = datetime.now(UTC)
    try:
        if args.command == "judge":
            standings = register_tracking_v1(default_registry_v1(now), args.root, now, independent=True)
            print(json.dumps(judge_v1(args.root, now, standings)))
            return 0
        new = download_tracking_v1(args.root, now, pause=lambda: time.sleep(0.1))
        register_tracking_v1(default_registry_v1(now), args.root, now, independent=False)  # recorded before the days are read
        report = tracking_report_v1(args.root, now)
        write_report_v1(args.root, report)
        print(json.dumps({"new_files": new, **{key: report[key] for key in ("state", "through", "settled", "together")}}))
    except (BinanceHistoryError, ForwardTrackingError, RegistryError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
