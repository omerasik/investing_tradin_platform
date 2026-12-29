"""A forward tracking over invented prices, made by the real calculation from files in the published layout."""
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.test_forward_tracking_v1 import TERMS, Archive  # noqa: E402

from trade_platform import binance_vision_um_history_v1 as bv  # noqa: E402
from trade_platform import forward_tracking_v1 as ft  # noqa: E402
from trade_platform import prospective_pilot_v1 as pp  # noqa: E402


def write(root: Path) -> None:
    now = datetime(2027, 3, 20, 9, tzinfo=UTC)
    with patch.dict(bv.TERMS_V1, {"sha256": sha256(TERMS).hexdigest()}):
        ft.download_tracking_v1(root, now, fetch=Archive().fetch)
    ft.write_report_v1(root, ft.tracking_report_v1(root, now))
    pp._write(root, pp.pilot_report_v1(root, now))
