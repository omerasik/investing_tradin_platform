"""The command line of the discovery engine: reads every page of a recorded window, and knows no cost or gate by itself."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from tests import test_instrument_chart_v1 as chart_fixtures
from trade_platform.research_data_plane_v1 import ResearchFrameStoreV1

HAS_ANALYTICS = importlib.util.find_spec("numba") is not None
if HAS_ANALYTICS:
    from scripts import alpha_discovery

ASSUMPTIONS = ["--validation-percent", "30", "--fee-percent", "0.05", "--half-spread-percent", "0.01", "--slippage-percent", "0.02",
               "--long-carry", "0", "--short-carry", "0", "--alpha", "0.1", "--minimum-trades", "10", "--maximum-overfit", "0.5",
               "--minimum-neighbours", "0.5", "--cost-stress", "2"]


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class ScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        rows = [chart_fixtures._row(chart_fixtures.START + timedelta(minutes=m), (m * 7) % 11) for m in range(900)]
        self.series = chart_fixtures._write_window(
            ResearchFrameStoreV1(self.root), "BTCUSDT", "2026-08-01", "2026-08-01", rows)["bar_frame_manifest_hash"]

    def test_all_pages_are_read_once_and_in_order(self) -> None:
        with patch.object(alpha_discovery, "MAX_CHART_CANDLES_V1", 70):
            bars, market, incomplete = alpha_discovery.read_bars(self.root, self.series, "1m")
        self.assertEqual(incomplete, 0)
        self.assertEqual((bars.size, market, bars.open_at[0]), (900, "BTCUSDT", chart_fixtures.START))
        self.assertEqual(bars.open[:3], (Decimal(100), Decimal(107), Decimal(103)))

    def test_a_campaign_on_a_recorded_window(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            alpha_discovery.main(["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m", "--ledger",
                                  str(self.root / "l.sqlite"), "--variants", "2", "--workers", "1", *ASSUMPTIONS])
        report = json.loads(output.getvalue())
        self.assertEqual((report["data"], report["authority"], report["market"]), ("RECORDED", "RESEARCH_ONLY", "BTCUSDT"))

    def test_a_negative_fee_is_refused(self) -> None:
        wrong = [{"0.05": "-0.05"}.get(value, value) for value in ASSUMPTIONS]
        with self.assertRaisesRegex(SystemExit, "Fee must not be negative"):
            alpha_discovery.main(["run", "--research-root", str(self.root), "--series", self.series, "--timeframe", "1m",
                                  "--ledger", str(self.root / "l.sqlite"), *wrong])

    def test_costs_and_gates_are_required(self) -> None:
        for name in ("--fee-percent", "--alpha", "--cost-stress"):
            at = ASSUMPTIONS.index(name)
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as error:
                alpha_discovery.main(["run", "--research-root", ".", "--series", "x", "--timeframe", "1h", "--ledger", "l",
                                      *ASSUMPTIONS[:at], *ASSUMPTIONS[at + 2:]])
            self.assertIn(name, error.getvalue())


if __name__ == "__main__":
    unittest.main()
