"""Run one provider ingestion from a JSON config (plan by default; see provider_ingestion_runner_v1)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from trade_platform.provider_ingestion_runner_v1 import (
    IngestionConfigError,
    IngestionConfigV1,
    run_ingestion_v1,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="write to the local database (config 'execute' must also allow it)")
    args = parser.parse_args(argv)
    try:
        config = IngestionConfigV1.load(args.config)
    except IngestionConfigError as error:
        print(json.dumps({"status": "REFUSED", "error": str(error)}))
        return 2
    if args.execute:
        config = IngestionConfigV1({**config.raw, "execute": True}, config.base_dir)
    elif config.raw.get("execute"):
        config = IngestionConfigV1({**config.raw, "execute": False}, config.base_dir)  # a flag on the command line is required
    receipt = run_ingestion_v1(config, environ=os.environ)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if receipt["status"] in {"PLANNED", "PLANNED_BLOCKED_RIGHTS", "PERSISTED"} else 1


if __name__ == "__main__":
    sys.exit(main())
