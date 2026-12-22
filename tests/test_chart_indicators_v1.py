"""P1-7: the chart's indicator route: same candles as the chart, provenance, lead-in and fail-closed reads."""

from __future__ import annotations

import tempfile
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from tests import test_instrument_chart_v1 as chart_fixtures
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.instrument_chart_v1 import ChartSeriesRefView, read_chart_candles_v1
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

HEADERS = {"Authorization": "Bearer test-token"}
START, _row = chart_fixtures.START, chart_fixtures._row
#: The chart tests' own frame writer (module-qualified so its test class is not collected twice).
make_series = chart_fixtures.ChartCandleTests._series


class ChartIndicatorRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)
        minutes = [*range(40), *range(45, 90)]
        self.series = make_series(self, [_row(START + timedelta(minutes=m), step) for step, m in enumerate(minutes)])

    def _get(self, query: str, *, series: ChartSeriesRefView | None = None, root: Path | None = None,
             headers: dict[str, str] | None = None, configured: bool = True):
        chosen = series or self.series
        queries = Mock()
        queries.chart_series_ref.return_value = chosen
        client = TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"), InMemoryRateLimiter(max_requests=100),
            operator_dashboard_queries=queries, research_data_root=(root or self.root) if configured else None,
        ))
        return client.get(f"/operator-dashboard/chart-series/{chosen.manifest_hash}/indicators?{query}",
                          headers=HEADERS if headers is None else headers)

    def test_page_matches_the_chart_and_names_its_source(self) -> None:
        body = self._get("timeframe=1m&limit=60&indicator=sma:5&indicator=macd:3,6,4&indicator=vwap").json()
        chart = read_chart_candles_v1(self.series, research_root=self.root, timeframe="1m", limit=60)
        self.assertEqual([c.model_dump(mode="json")["open_at"] for c in chart.candles], body["open_at"])
        self.assertEqual(("CALCULATED", "technical-indicators-v1", 12, "ROUND_HALF_EVEN"),
                         (body["provenance"], body["indicator_version"], body["value_scale"], body["rounding"]))
        self.assertEqual((self.series.manifest_hash, str(self.series.dataset_version_id), self.series.tier_ceiling),
                         tuple(body["series"][k] for k in ("manifest_hash", "dataset_version_id", "tier_ceiling")))
        self.assertEqual(["sma:5", "macd:3,6,4", "vwap"], [item["key"] for item in body["indicators"]])
        self.assertEqual({"fast": "3", "slow": "6", "signal": "4"}, body["indicators"][1]["parameters"])
        self.assertEqual((85, True, 1, "UTC_DAY"), tuple(
            body["calculation"][k] for k in ("candles", "starts_at_series_start", "gaps", "session")))
        self.assertRegex(body["calculation"]["candles_sha256"], r"^[0-9a-f]{64}$")
        for item in body["indicators"]:
            for line in item["lines"]:
                self.assertEqual(60, len(line["values"]))
                self.assertEqual(line["values"].count(None), sum(r["candles"] for r in line["unavailable"]))
        sma = body["indicators"][0]["lines"][0]
        # Lead-in: the page starts inside the series, so its first candle already has a value.
        closes = [Decimal(c.close) for c in read_chart_candles_v1(self.series, research_root=self.root, timeframe="1m").candles]
        self.assertEqual(sum(closes[21:26]) / 5, Decimal(sma["values"][0]))
        self.assertEqual([{"first_open_at": "2026-08-01T00:45:00Z", "last_open_at": "2026-08-01T00:48:00Z", "candles": 4,
                           "reason": "WARM_UP_AFTER_GAP"}], sma["unavailable"])
        self.assertEqual(["SESSION_HAS_GAP"], [r["reason"] for r in body["indicators"][2]["lines"][0]["unavailable"]])

    def test_a_page_shows_the_same_values_whatever_its_length(self) -> None:
        long = self._get("timeframe=1m&indicator=ema:5&indicator=rsi:5").json()
        short = self._get("timeframe=1m&limit=7&indicator=ema:5&indicator=rsi:5").json()
        for a, b in zip(long["indicators"], short["indicators"], strict=True):
            self.assertEqual(a["lines"][0]["values"][-7:], b["lines"][0]["values"])
        self.assertEqual(long["calculation"], short["calculation"])

    def test_a_cut_lead_in_is_declared(self) -> None:
        with patch("trade_platform.chart_indicators_v1.INDICATOR_LEAD_IN_CANDLES_V1", 10):
            body = self._get("timeframe=1m&limit=20&indicator=ema:5").json()
        self.assertEqual((30, False), (body["calculation"]["candles"], body["calculation"]["starts_at_series_start"]))

    def test_partial_candles_are_counted_and_daily_vwap_is_unavailable(self) -> None:
        body = self._get("timeframe=1h&indicator=sma:2&indicator=atr:14").json()
        self.assertEqual(2, body["calculation"]["partial_candles_used"])
        self.assertEqual(["AVAILABLE", "UNAVAILABLE"], [item["state"] for item in body["indicators"]])
        daily = self._get("timeframe=1d&indicator=vwap").json()["indicators"][0]
        self.assertEqual(("UNAVAILABLE", [None], "INTRADAY_BARS_REQUIRED"),
                         (daily["state"], daily["lines"][0]["values"], daily["lines"][0]["unavailable"][0]["reason"]))

    def test_holdout_bars_are_never_used(self) -> None:
        boundary = UNTOUCHED_HOLDOUT_BOUNDARY_V1
        rows = [_row(boundary + timedelta(minutes=m), abs(m)) for m in range(-30, 30)]
        body = self._get("timeframe=1m&indicator=sma:5", series=make_series(self, rows)).json()
        self.assertEqual((30, "2026-08-19T23:59:00Z"),
                         (body["calculation"]["candles"], body["calculation"]["last_candle_open_at"]))

    def test_route_is_protected_bounded_and_fails_closed(self) -> None:
        good = "timeframe=1m&indicator=sma:5"
        self.assertEqual(401, self._get(good, headers={}).status_code)
        for bad in ("timeframe=1m", "indicator=sma:5", "timeframe=5m&indicator=sma:5", "timeframe=1m&indicator=sma",
                    "timeframe=1m&indicator=sma:201", f"{good}&limit=2001", f"{good}&limit=0", f"{good}&indicator=sma:5",
                    f"{good}&end=2026-08-01T00:10:00", "timeframe=1m&" + "&".join(f"indicator=sma:{n}" for n in range(2, 11))):
            self.assertEqual(422, self._get(bad).status_code, bad)
        self.assertEqual(503, self._get(good, configured=False).status_code)
        self.assertEqual(503, self._get(good, root=self.root / "elsewhere").status_code)
        undeclared = self.series.model_copy(update={"frame_kind": "OHLCV", "timeframes": []})
        self.assertEqual(404, self._get(good, series=undeclared).status_code)


if __name__ == "__main__":
    unittest.main()
