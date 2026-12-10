from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "cloudrun_probe", Path(__file__).resolve().parents[1] / "deploy" / "cloudrun" / "probe_providers.py"
)
assert _SPEC is not None and _SPEC.loader is not None
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


def _payload(**overrides: object) -> str:
    rows = [
        [str(probe.WINDOW_START_MS + i * probe.STEP_MS), "100", "101", "99", "100.5", "1.5", "150"]
        for i in reversed(range(probe.CANDLES))
    ]
    result = {"category": "linear", "symbol": "BTCUSDT", "list": rows}
    payload = {"retCode": 0, "retMsg": "OK", "result": result}
    payload.update(overrides)
    return json.dumps(payload)


class ProbeValidationTest(unittest.TestCase):
    def test_window_is_the_approved_utc_day_start(self) -> None:
        self.assertEqual(probe.WINDOW_START_MS, 1785542400000)

    def test_valid_window_passes(self) -> None:
        self.assertIsNone(probe.validate_kline(_payload()))

    def test_http_ok_with_error_code_is_rejected(self) -> None:
        self.assertEqual(probe.validate_kline(json.dumps({"retCode": 10001, "result": {}})), "retCode=10001")

    def test_wrong_symbol_rejected(self) -> None:
        bad = json.loads(_payload())
        bad["result"]["symbol"] = "ETHUSDT"
        self.assertIsNotNone(probe.validate_kline(json.dumps(bad)))

    def test_timestamps_outside_window_rejected(self) -> None:
        bad = json.loads(_payload())
        bad["result"]["list"][0][0] = str(probe.WINDOW_START_MS + 10 * probe.STEP_MS)
        self.assertIsNotNone(probe.validate_kline(json.dumps(bad)))

    def test_inconsistent_ohlc_rejected(self) -> None:
        bad = json.loads(_payload())
        bad["result"]["list"][0][2] = "50"
        self.assertEqual(probe.validate_kline(json.dumps(bad)), "OHLC inconsistent")

    def test_short_or_malformed_rejected(self) -> None:
        bad = json.loads(_payload())
        bad["result"]["list"] = bad["result"]["list"][:2]
        self.assertIsNotNone(probe.validate_kline(json.dumps(bad)))
        self.assertEqual(probe.validate_kline("not json"), "malformed kline response")
        self.assertIsNotNone(probe.validate_kline("{}"))

    def test_geo_block_detection(self) -> None:
        self.assertTrue(probe.is_geo_blocked(403, "configured to block access from your country"))
        self.assertFalse(probe.is_geo_blocked(403, "forbidden"))
        self.assertFalse(probe.is_geo_blocked(200, "block access from your country"))

    def test_time_validation(self) -> None:
        good = json.dumps({"retCode": 0, "result": {"timeSecond": "1780000000"}})
        self.assertIsNone(probe.validate_time(good))
        self.assertIsNotNone(probe.validate_time(json.dumps({"retCode": 0, "result": {}})))


if __name__ == "__main__":
    unittest.main()
