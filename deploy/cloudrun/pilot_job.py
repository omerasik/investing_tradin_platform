"""The daily step of the 30-day pilot as a Cloud Run job (``pilot_hosting_v1``). RESEARCH_ONLY, virtual money, no order.

It needs no secret, no database and no key. ``PILOT_BUCKET`` names the bucket of the snapshots, or ``PILOT_DIR`` a folder.

    python deploy/cloudrun/pilot_job.py            take the daily step
    python deploy/cloudrun/pilot_job.py --verify   check every stored snapshot; no download, no write
    python deploy/cloudrun/pilot_job.py --check    before the first day: can the snapshots and the publisher's terms be read?
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from trade_platform.binance_vision_um_history_v1 import (
    BinanceHistoryError,
    fetch_v1,
    require_terms_v1,
)
from trade_platform.pilot_hosting_v1 import (
    DirectorySnapshotStoreV1,
    GcsSnapshotStoreV1,
    PilotHostingError,
    SnapshotStoreV1,
    run_pilot_job_v1,
    verify_chain_v1,
)


def store_from_environment() -> SnapshotStoreV1:
    bucket, folder = os.environ.get("PILOT_BUCKET"), os.environ.get("PILOT_DIR")
    if bool(bucket) == bool(folder):
        raise PilotHostingError("set_exactly_one_of_PILOT_BUCKET_and_PILOT_DIR")
    return GcsSnapshotStoreV1(bucket) if bucket else DirectorySnapshotStoreV1(Path(str(folder)))


def main(argv: list[str]) -> int:
    if argv not in ([], ["--verify"], ["--check"]):
        print("usage: pilot_job.py [--verify|--check]", file=sys.stderr)
        return 64
    try:
        store = store_from_environment()
        if argv == ["--check"]:
            require_terms_v1(fetch_v1)
            print(f"PILOT_CHECKED terms=unchanged snapshots={verify_chain_v1(store)}")
            return 0
        if argv:
            print(f"PILOT_VERIFIED snapshots={verify_chain_v1(store)}")
            return 0
        with tempfile.TemporaryDirectory() as work:
            outcome = run_pilot_job_v1(store, Path(work), datetime.now(UTC), pause=lambda: time.sleep(0.05))
    except (PilotHostingError, BinanceHistoryError, OSError, ValueError) as error:
        code = error.code if isinstance(error, PilotHostingError) else str(error) if isinstance(error, BinanceHistoryError) else type(error).__name__
        print(f"PILOT_FAILED {json.dumps({'problem': code})}", file=sys.stderr)
        return 1
    print(f"PILOT_RUN {json.dumps(outcome, sort_keys=True)}")
    return 1 if outcome["state"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
