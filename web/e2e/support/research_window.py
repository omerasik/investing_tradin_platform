"""One generated 1-minute price history in the research store's own layout, so that the browser tests read it as the terminal does.

The prices are made up, for a symbol that does not exist.
"""
import json
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from trade_platform.research_data_plane_v1 import T2_ARCHIVE_OHLCV_1M_FRAME, ResearchFrameStoreV1
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

DAYS = 40
START = datetime(2026, 6, 1, tzinfo=UTC)


def _rows():
    def price(minute: int) -> Decimal:
        # Slow waves on a slight rise: crossings of averages happen, and more than one kind of result.
        return Decimal(str(round(100 + minute / 6_000 + 6 * math.sin(minute / 1_400) + math.sin(minute / 37), 2)))

    for minute in range(DAYS * 1_440):
        opened, closed = price(minute), price(minute + 1)
        at = START + timedelta(minutes=minute)
        yield (at, at + timedelta(minutes=1), None, opened, max(opened, closed) + Decimal("0.05"), min(opened, closed) - Decimal("0.05"), closed,
               Decimal("1.5"), Decimal("150"), 3, 0, "false", "false", 0, f"t{minute}a", f"t{minute}z")


def write(root: Path) -> None:
    store = ResearchFrameStoreV1(root)
    manifest = store.write_frame(T2_ARCHIVE_OHLCV_1M_FRAME, _rows(), lineage={"test": "strategy-builder-e2e"})
    end = START + timedelta(days=DAYS)
    identity = {
        "schema_version": "public-archive-bar-dataset-v1", "source_id": str(UUID(int=1)), "symbol": "ZZPERP",
        "first_utc_day": START.date().isoformat(), "last_utc_day": (end - timedelta(days=1)).date().isoformat(), "files": [], "not_published_days": [], "day_gaps": [],
        "bar_frame": {"logical_content_hash": manifest.logical_content_hash, "row_count": manifest.row_count},
        "last_bar_close_at": end.isoformat(),
    }
    folder = store.root / "datasets" / "public-archive-bars"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "e2e.json").write_text(json.dumps({
        "identity": identity, "content_hash": identity_hash_v1(identity), "dataset_version_id": str(UUID(int=2)), "bar_frame_manifest_hash": manifest.manifest_hash}))
