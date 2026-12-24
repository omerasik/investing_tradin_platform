"""Generated 1-minute price histories in the research store's own layout, so that the browser tests read it as the terminal does.

The prices are made up, for symbols that do not exist.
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
#: Symbol -> length of its slow wave in minutes. The others make a ranking of several markets possible.
MARKETS = {"ZZPERP": 1_400, "ZZALPHA": 1_900, "ZZBETA": 2_600, "ZZGAMMA": 3_300}


def _rows(wave: int):
    def price(minute: int) -> Decimal:
        # Slow waves on a slight rise: crossings of averages happen, and more than one kind of result.
        return Decimal(str(round(100 + minute / 6_000 + 6 * math.sin(minute / wave) + math.sin(minute / 37), 2)))

    for minute in range(DAYS * 1_440):
        opened, closed = price(minute), price(minute + 1)
        at = START + timedelta(minutes=minute)
        yield (at, at + timedelta(minutes=1), None, opened, max(opened, closed) + Decimal("0.05"), min(opened, closed) - Decimal("0.05"), closed,
               Decimal("1.5"), Decimal("150"), 3, 0, "false", "false", 0, f"t{minute}a", f"t{minute}z")


def write(root: Path) -> None:
    store = ResearchFrameStoreV1(root)
    for number, (symbol, wave) in enumerate(MARKETS.items(), 1):
        _write_market(store, symbol, wave, number)


def _write_market(store: ResearchFrameStoreV1, symbol: str, wave: int, number: int) -> None:
    manifest = store.write_frame(T2_ARCHIVE_OHLCV_1M_FRAME, _rows(wave), lineage={"test": f"strategy-builder-e2e-{symbol}"})
    end = START + timedelta(days=DAYS)
    identity = {
        "schema_version": "public-archive-bar-dataset-v1", "source_id": str(UUID(int=1)), "symbol": symbol,
        "first_utc_day": START.date().isoformat(), "last_utc_day": (end - timedelta(days=1)).date().isoformat(), "files": [], "not_published_days": [], "day_gaps": [],
        "bar_frame": {"logical_content_hash": manifest.logical_content_hash, "row_count": manifest.row_count},
        "last_bar_close_at": end.isoformat(),
    }
    folder = store.root / "datasets" / "public-archive-bars"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{symbol}.json").write_text(json.dumps({
        "identity": identity, "content_hash": identity_hash_v1(identity), "dataset_version_id": str(UUID(int=number + 1)), "bar_frame_manifest_hash": manifest.manifest_hash}))
