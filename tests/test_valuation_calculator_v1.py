import time
import unittest
from decimal import Decimal, localcontext

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole
from trade_platform.valuation_calculator_v1 import ValuationRefused, calculate_valuation

BASE = {"name": "Base", "growth_percent": "10", "terminal_growth_percent": "0", "required_return_percent": "10"}
# With growth equal to the required return every year is worth 100 today: 3 * 100, then 100 / 0.10 = 1000 after them.
INPUTS = {"free_cash_flow": "100", "shares_outstanding": "10", "forecast_years": "3", "scenarios": [BASE]}


def scenario(**change):
    return {**INPUTS, "scenarios": [{**BASE, **change}]}


def independent(flow, shares, years, growth, terminal, required):
    """The textbook loop in 60-digit decimals: another route to the same figure."""
    with localcontext() as context:
        context.prec = 60
        g, t, r = (Decimal(value) / 100 for value in (growth, terminal, required))
        total = sum((Decimal(flow) * (1 + g) ** k / (1 + r) ** k for k in range(1, years + 1)), Decimal(0))
        total += Decimal(flow) * (1 + g) ** years * (1 + t) / (r - t) / (1 + r) ** years
        return total / Decimal(shares)


class ValuationTests(unittest.TestCase):
    def codes(self, raw):
        with self.assertRaises(ValuationRefused) as caught:
            calculate_valuation(raw)
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_hand_calculated_value(self):
        answer = calculate_valuation(INPUTS)
        result = answer["scenarios"][0]
        self.assertEqual(result["value_per_share"], "130.00000000")
        self.assertEqual(result["total_value"], "1300.00000000")
        self.assertEqual(result["forecast_value"], "300.00000000")
        self.assertEqual(result["value_after_forecast"], "1000.00000000")
        self.assertEqual(result["after_forecast_percent"], "76.9231")
        self.assertEqual([row["cash_flow"] for row in result["years"]], ["110.00000000", "121.00000000", "133.10000000"])
        self.assertEqual({row["present_value"] for row in result["years"]}, {"100.00000000"})
        self.assertIsNone(result["value_above_price_percent"])
        self.assertIsNone(result["growth_assumed_by_price_percent"])
        self.assertIsNone(result["growth_assumed_reason"])
        self.assertTrue(answer["limitations"])

    def test_no_growth_is_a_perpetuity(self):
        for years in ("1", "7", "50"):
            answer = calculate_valuation({**scenario(growth_percent="0", required_return_percent="8"), "forecast_years": years})
            self.assertEqual(answer["scenarios"][0]["value_per_share"], "125.00000000")  # 100 / 0.08 / 10

    def test_matches_an_independent_calculation(self):
        for flow, shares, years, g, t, r in (("98767000000", "14776353000", 10, "6.5", "2.5", "9.25"), ("1.5", "3", 1, "-20", "-1", "12"),
                                             ("7", "0.3", 50, "0.01", "3", "3.5")):
            answer = calculate_valuation({"free_cash_flow": flow, "shares_outstanding": shares, "forecast_years": str(years), "scenarios": [
                {"name": "x", "growth_percent": g, "terminal_growth_percent": t, "required_return_percent": r}]})
            expected = independent(flow, shares, years, g, t, r).quantize(Decimal("1E-8"))
            self.assertEqual(answer["scenarios"][0]["value_per_share"], format(expected, "f"))

    def test_growth_a_price_assumes_reproduces_the_scenario(self):
        for growth in ("10", "-35.5", "0", "0.0001", "250"):
            value = calculate_valuation(scenario(growth_percent=growth))["scenarios"][0]["value_per_share"]
            result = calculate_valuation({**scenario(growth_percent="5"), "price": value})["scenarios"][0]
            self.assertLessEqual(abs(Decimal(result["growth_assumed_by_price_percent"]) - Decimal(growth)), Decimal("0.0001"))

    def test_growth_a_price_assumes_is_the_largest_step_not_above_the_price(self):
        price = Decimal("77.77")
        implied = calculate_valuation({**INPUTS, "price": str(price)})["scenarios"][0]["growth_assumed_by_price_percent"]
        self.assertLessEqual(independent("100", "10", 3, implied, "0", "10"), price)
        self.assertGreater(independent("100", "10", 3, Decimal(implied) + Decimal("0.0001"), "0", "10"), price)

    def test_a_price_no_growth_explains_is_named(self):
        for price, reason in (("0.00000001", "PRICE_BELOW_ANY_GROWTH"), ("1000000000", "PRICE_ABOVE_ANY_GROWTH")):
            result = calculate_valuation({**INPUTS, "price": price})["scenarios"][0]
            self.assertIsNone(result["growth_assumed_by_price_percent"])
            self.assertEqual(result["growth_assumed_reason"], reason)

    def test_value_against_the_price(self):
        for price, expected in (("100", "30.0000"), ("130", "0.0000"), ("260", "-50.0000")):
            self.assertEqual(calculate_valuation({**INPUTS, "price": price})["scenarios"][0]["value_above_price_percent"], expected)

    def test_every_missing_input_is_asked_for_at_once(self):
        self.assertEqual(self.codes({}), [("missing_input", field) for field in (
            "free_cash_flow", "shares_outstanding", "forecast_years", "scenarios")])
        self.assertEqual(self.codes({**INPUTS, "scenarios": [{}]}), [("missing_input", f"scenarios.0.{field}") for field in (
            "name", "growth_percent", "terminal_growth_percent", "required_return_percent")])

    def test_refusals(self):
        for raw, expected in (
            ({**INPUTS, "free_cash_flow": "0"}, ("cash_flow_not_positive", "free_cash_flow")),
            ({**INPUTS, "free_cash_flow": "-5"}, ("cash_flow_not_positive", "free_cash_flow")),
            ({**INPUTS, "free_cash_flow": 100.0}, ("decimal_text_required", "free_cash_flow")),
            ({**INPUTS, "free_cash_flow": "NaN"}, ("not_a_plain_decimal", "free_cash_flow")),
            ({**INPUTS, "shares_outstanding": "0"}, ("must_be_positive", "shares_outstanding")),
            ({**INPUTS, "forecast_years": "2.5"}, ("years_invalid", "forecast_years")),
            ({**INPUTS, "forecast_years": "51"}, ("years_invalid", "forecast_years")),
            ({**INPUTS, "price": "0"}, ("must_be_positive", "price")),
            (scenario(required_return_percent="3", terminal_growth_percent="3"),
             ("return_not_above_terminal_growth", "scenarios.0.required_return_percent")),
            (scenario(required_return_percent="0"), ("must_be_positive", "scenarios.0.required_return_percent")),
            (scenario(growth_percent="-100"), ("percent_out_of_range", "scenarios.0.growth_percent")),
            (scenario(growth_percent="1000.1"), ("percent_out_of_range", "scenarios.0.growth_percent")),
            ({**INPUTS, "scenarios": [BASE, {**BASE, "name": " base "}]}, ("scenario_names_repeat", "scenarios")),
            ({**INPUTS, "scenarios": [BASE] * 6}, ("too_many_scenarios", "scenarios")),
            ({**INPUTS, "scenarios": ["x"]}, ("scenarios_invalid", "scenarios")),
        ):
            with self.subTest(expected=expected, raw=raw):
                self.assertEqual(self.codes(raw), [expected])

    def test_the_largest_request_stays_fast(self):
        rows = [{"name": str(i), "growth_percent": f"{i}.12345678", "terminal_growth_percent": "2.12345678",
                 "required_return_percent": "9.87654321"} for i in range(5)]
        started = time.perf_counter()
        calculate_valuation({"free_cash_flow": "123456789.12345678", "shares_outstanding": "98765432.1", "forecast_years": "50",
                             "price": "31.41", "scenarios": rows})
        self.assertLess(time.perf_counter() - started, 2)


class ValuationApiTests(unittest.TestCase):
    TOKEN, URL = "unit-test-token", "/valuation/calculate"  # pragma: allowlist secret

    def setUp(self):
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(self.TOKEN, role=OperatorRole.VIEWER),
                        InMemoryRateLimiter(max_requests=1000))
        self.client = TestClient(app, headers={"Authorization": f"Bearer {self.TOKEN}"})

    def test_calculates_for_a_reader_only_when_signed_in(self):
        response = self.client.post(self.URL, json=INPUTS)
        self.assertEqual((response.status_code, response.json()["scenarios"][0]["value_per_share"]), (200, "130.00000000"))
        self.assertEqual(self.client.post(self.URL, json=INPUTS, headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_json_numbers_and_unknown_fields_are_rejected(self):
        for change in ({"free_cash_flow": 100}, {"forecast_years": 3}, {"discount": "1"}, {"scenarios": [{**BASE, "weight": "1"}]}):
            with self.subTest(change=change):
                self.assertEqual(self.client.post(self.URL, json={**INPUTS, **change}).status_code, 422)

    def test_refusals_are_named(self):
        detail = self.client.post(self.URL, json={**INPUTS, "free_cash_flow": "-1"}).json()["detail"]
        self.assertEqual(detail["code"], "VALUATION_REFUSED")
        self.assertEqual([reason["code"] for reason in detail["reasons"]], ["cash_flow_not_positive"])


if __name__ == "__main__":
    unittest.main()
