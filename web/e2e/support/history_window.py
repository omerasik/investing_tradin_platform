"""Invented price history in the published Binance Vision layout, for the history test page. Nothing is downloaded."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.test_binance_vision_um_history_v1 import store


def write(root: Path) -> None:
    for symbol in ("BTCUSDT", "ETHUSDT"):
        store(root, date(2026, 6, 1), date(2026, 7, 1), symbol)
    (root / "SYNTHETIC").write_text("invented test files\n", encoding="utf-8")
