"""Print the migration-0063 rollout requirements. Offline: never opens a database or runs a migration."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from trade_platform.strategy_lab_walk_forward_rollout_v1 import (
    check_walk_forward_rollout_v1,
    default_paths,
)


def main() -> int:
    migrations_dir, store_source = default_paths(ROOT)
    report = check_walk_forward_rollout_v1(migrations_dir=migrations_dir, store_source=store_source)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "REPOSITORY_REQUIREMENTS_SATISFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
