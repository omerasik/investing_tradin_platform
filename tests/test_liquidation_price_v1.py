"""Liquidation price: worked examples, an independent check of the definition, refusals and the HTTP boundary."""
from __future__ import annotations

import random
import unittest
from fractions import Fraction

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.liquidation_price_v1 import LiquidationRefused, calculate_liquidation
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole

INPUTS = {"side": "LONG", "entry_price": "100", "quantity": "2", "contract_multiplier": "1", "margin": "20",
          "maintenance_percent": "4", "maintenance_deduction": "0", "liquidation_fee_percent": "1", "stop_price": None}
STEP = Fraction(1, 10**8)


class LiquidationTests(unittest.TestCase):
    def codes(self, **change: object) -> list[tuple[str, str | None]]:
        with self.assertRaises(LiquidationRefused) as caught:
            calculate_liquidation({**INPUTS, **change})
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_long_by_hand(self):
        # 2 * 95 = 190 is worth 10 less, so 10 of the 20 are left; 5% of 190 is 9.5. (200 - 20) / (2 * 0.95) = 94.7368...
        result = calculate_liquidation(INPUTS)
        self.assertEqual(result["liquidation_price"], "94.73684211")
        self.assertEqual((result["distance_percent"], result["leverage"], result["position_value"], result["needed_at_entry"]),
                         ("5.2631", "10", "200", "10"))

    def test_short_by_hand(self):
        # (200 + 20) / (2 * 1.05) = 104.7619...
        self.assertEqual(calculate_liquidation({**INPUTS, "side": "SHORT"})["liquidation_price"], "104.76190476")

    def test_the_multiplier_scales_the_position(self):
        self.assertEqual(calculate_liquidation({**INPUTS, "quantity": "0.02", "contract_multiplier": "100"}), calculate_liquidation(INPUTS))

    def test_a_deduction_moves_the_price_away_until_the_margin_is_used_up(self):
        self.assertEqual(calculate_liquidation({**INPUTS, "maintenance_deduction": "1"})["liquidation_price"], "94.21052632")
        # At 90 the maintenance margin, 2 * 90 * 4% - 7.9, is below zero, and the 20 are used up.
        self.assertEqual(calculate_liquidation({**INPUTS, "liquidation_fee_percent": "0", "maintenance_deduction": "7.9"})["liquidation_price"], "90")

    def test_a_long_paid_in_full_has_no_liquidation_price(self):
        result = calculate_liquidation({**INPUTS, "margin": "200", "stop_price": "50"})
        self.assertEqual((result["liquidation_price"], result["distance_percent"]), (None, None))
        self.assertEqual((result["stop"]["before_liquidation"], result["stop"]["room_percent"]), (True, None))

    def test_the_stop_before_and_after_the_liquidation(self):
        self.assertEqual(calculate_liquidation({**INPUTS, "stop_price": "96"})["stop"],
                         {"price": "96", "before_liquidation": True, "room_percent": "1.3157", "margin_to_reach": "17.6"})
        self.assertEqual(calculate_liquidation({**INPUTS, "stop_price": "90"})["stop"],
                         {"price": "90", "before_liquidation": False, "room_percent": None, "margin_to_reach": "29"})
        # With exactly that margin the liquidation is at the stop.
        self.assertEqual(calculate_liquidation({**INPUTS, "margin": "29", "stop_price": "90"})["liquidation_price"], "90")

    def test_the_price_is_where_the_equity_stops_covering_the_need(self):
        """Independent of the formula: covered one step before the reported price, not covered one step behind it."""
        rng = random.Random(7)
        checked = 0
        while checked < 400:
            typed = {"side": rng.choice(["LONG", "SHORT"]), "entry_price": str(rng.choice(["0.00031", "7.5", "64250.1"])),
                     "quantity": str(rng.randint(1, 9000)), "contract_multiplier": rng.choice(["1", "0.001", "50"]),
                     "maintenance_percent": rng.choice(["0", "0.5", "2.5", "20"]), "liquidation_fee_percent": rng.choice(["0", "0.06"])}
            entry, size = Fraction(typed["entry_price"]), Fraction(typed["quantity"]) * Fraction(typed["contract_multiplier"])
            need = Fraction(typed["maintenance_percent"]) / 100
            typed["margin"] = f"{float(size * entry / rng.randint(1, 40)):.8f}"
            typed["maintenance_deduction"] = f"{float(size * entry * need * rng.choice([0, 0.3, 0.9])):.8f}"
            try:
                result = calculate_liquidation(typed)
            except LiquidationRefused:
                continue
            if result["liquidation_price"] is None:
                continue
            checked += 1
            d = 1 if typed["side"] == "LONG" else -1
            rate, margin, off = need + Fraction(typed["liquidation_fee_percent"]) / 100, Fraction(typed["margin"]), Fraction(typed["maintenance_deduction"])

            def left(price: Fraction, d: int = d, size: Fraction = size, entry: Fraction = entry, rate: Fraction = rate,
                     margin: Fraction = margin, off: Fraction = off) -> Fraction:
                return margin + d * size * (price - entry) - max(Fraction(0), size * price * rate - off)

            price = Fraction(result["liquidation_price"])
            self.assertGreater(left(price + d * STEP), 0, typed)
            self.assertLessEqual(left(price - d * STEP), 0, typed)

    def test_large_numbers_keep_every_digit(self):
        result = calculate_liquidation({**INPUTS, "entry_price": "999999999999999", "quantity": "999999999999999", "margin": "999999999999999",
                                        "contract_multiplier": "999999.12345678", "maintenance_percent": "0", "liquidation_fee_percent": "0"}
                                       | {"side": "SHORT"})
        self.assertEqual(Fraction(result["position_value"]), 999999999999999**2 * Fraction("999999.12345678"))

    def test_every_missing_number_is_asked_for_but_the_stop(self):
        with self.assertRaises(LiquidationRefused) as caught:
            calculate_liquidation({})
        self.assertEqual({(r.code, r.field) for r in caught.exception.reasons}, {("missing_input", name) for name in INPUTS if name != "stop_price"})

    def test_refusals(self):
        self.assertEqual(self.codes(side="BUY"), [("side_invalid", "side")])
        self.assertEqual(self.codes(margin="10"), [("margin_below_maintenance", "margin")])
        self.assertEqual(self.codes(stop_price="100"), [("stop_on_wrong_side", "stop_price")])
        self.assertEqual(self.codes(side="SHORT", stop_price="99"), [("stop_on_wrong_side", "stop_price")])
        self.assertEqual(self.codes(maintenance_deduction="8.1"), [("deduction_above_maintenance", "maintenance_deduction")])
        self.assertEqual(self.codes(maintenance_percent="99", margin="500")[0], ("rates_too_high", "maintenance_percent"))


class LiquidationApiTests(unittest.TestCase):
    TOKEN, URL = "unit-test-token", "/liquidation-price/calculate"  # pragma: allowlist secret

    def setUp(self):
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(self.TOKEN, role=OperatorRole.VIEWER),
                        InMemoryRateLimiter(max_requests=1000))
        self.client = TestClient(app, headers={"Authorization": f"Bearer {self.TOKEN}"})

    def test_calculates_for_a_reader_only_when_signed_in(self):
        self.assertEqual(self.client.post(self.URL, json=INPUTS).json(), calculate_liquidation(INPUTS))
        self.assertEqual(self.client.post(self.URL, json=INPUTS, headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_refuses_numbers_that_are_not_text_and_names_every_reason(self):
        for change in ({"margin": 20}, {"quantity": 1.0}, {"extra": "1"}):
            self.assertEqual(self.client.post(self.URL, json={**INPUTS, **change}).status_code, 422)
        detail = self.client.post(self.URL, json={}).json()["detail"]
        self.assertEqual((detail["code"], len(detail["reasons"])), ("LIQUIDATION_REFUSED", 8))


if __name__ == "__main__":
    unittest.main()
