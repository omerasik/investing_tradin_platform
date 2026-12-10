"""Build the SYNTHETIC (T0) evidence root the first hosted terminal serves. Engineering only.

Uses the same generator and subset builder as the Lite image qualification (three synthetic
BTC/ETH/SOL days, no studies). Nothing here is market data; the real acquired window replaces it
through scripts/terminal_lite.py prepare-window once a real source is admitted.

    python deploy/cloudrun/make_synthetic_evidence.py <empty-output-dir>
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]


def main() -> int:
    from scripts.terminal_lite import prepare_subset
    from tests.lite_fixtures import seed_lite_days
    from trade_platform.terminal_lite_evidence_v1 import verify_lite_subset

    out = Path(sys.argv[1])
    if out.exists() and any(out.iterdir()):
        raise SystemExit("output_dir_must_be_empty")
    out.mkdir(parents=True, exist_ok=True)
    day = date(2026, 7, 20)
    scratch = out / "_scratch"
    seed_lite_days(scratch, day, 1)
    prepare_subset(scratch / "archive", scratch / "source", out / "evidence", day)
    report = verify_lite_subset(out / "evidence")
    print(f"synthetic_evidence_ok root={out / 'evidence'} days={report.get('day_count', 1)} "
          f"files={sum(1 for p in (out / 'evidence').rglob('*') if p.is_file())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
