import random
import unittest
from decimal import Decimal as D

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.rebalance_planner_v1 import RebalanceRefused, calculate_rebalance
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole


def holding(name, quantity, price, target, whole=False):
    return {"name": name, "quantity": quantity, "price": price, "target_percent": target, "whole_units": whole}


# 600 in A and 200 in B, 200 of new money: 1000 in total, wanted half and half.
INPUTS = {"cash": "0", "new_money": "200", "cost_percent": "0", "cash_target_percent": "0",
          "holdings": [holding("A", "6", "100", "50"), holding("B", "4", "50", "50")]}


def trades(plan):
    return [(row["action"], D(row["units"])) for row in plan["rows"]]


class RebalancePlannerTests(unittest.TestCase):
    def refused(self, **change):
        with self.assertRaises(RebalanceRefused) as caught:
            calculate_rebalance({**INPUTS, **change})
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_hand_calculated_plans(self):
        result = calculate_rebalance(INPUTS)
        self.assertEqual((D(result["total_before"]), D(result["largest_gap_percent"])), (1000, 30))
        # Without sales all 200 goes to B: 600 and 400. With sales A gives up 100 and B receives 300.
        only, both = result["new_money_only"], result["buy_and_sell"]
        self.assertEqual(trades(only), [("NONE", 0), ("BUY", 4)])
        self.assertEqual([D(row["share_after_percent"]) for row in only["rows"]], [60, 40])
        self.assertEqual((D(only["cash_after"]), D(only["largest_gap_percent"])), (0, 10))
        self.assertEqual(trades(both), [("SELL", 1), ("BUY", 6)])
        self.assertEqual((D(both["cash_after"]), D(both["largest_gap_percent"]), both["trades"]), (0, 0, 2))

    def test_new_money_goes_to_what_is_furthest_below_first(self):
        # C is 0 of 300 wanted, B 100 of 300: 100 lifts C only; 300 lifts C to 200 and B to 200.
        rows = [holding("A", "8", "100", "40"), holding("B", "1", "100", "30"), holding("C", "0", "100", "30")]
        for money, expected in (("100", [0, 0, 1]), ("300", [0, 1, 2])):
            plan = calculate_rebalance({**INPUTS, "new_money": money, "holdings": rows})["new_money_only"]
            self.assertEqual([D(row["units"]) for row in plan["rows"]], expected)

    def test_cost_is_paid_from_the_money_moved(self):
        # Everything is in A. Selling x frees 0.99x, buying y costs 1.01y, and both must end equal: y = 0.99x / 1.01.
        result = calculate_rebalance({**INPUTS, "new_money": "0", "cost_percent": "1", "holdings": [
            holding("A", "1000", "1", "50"), holding("B", "0", "1", "50")]})["buy_and_sell"]
        sold, bought = (D(row["units"]) for row in result["rows"])
        self.assertAlmostEqual(sold, D(1000) / (1 + D("0.99") / D("1.01")), places=6)
        self.assertAlmostEqual(1000 - sold, bought, places=6)
        self.assertEqual(D(result["total_cost"]), (sold + bought) / 100)
        self.assertEqual(D(result["total_after"]) + D(result["total_cost"]), 1000)

    def test_whole_units_leave_the_rest_in_cash(self):
        rows = [holding("A", "6", "100", "50", True), holding("B", "4", "70", "50", True)]
        plan = calculate_rebalance({**INPUTS, "holdings": rows})
        # 200 buys two units of 70. With sales: 540 wanted in each, so one unit of A goes and three of B come.
        self.assertEqual((trades(plan["new_money_only"]), D(plan["new_money_only"]["cash_after"])), ([("NONE", 0), ("BUY", 2)], 60))
        self.assertEqual((trades(plan["buy_and_sell"]), D(plan["buy_and_sell"]["cash_after"])), ([("SELL", 1), ("BUY", 3)], 90))

    def test_cash_target_is_kept_and_a_zero_target_is_sold(self):
        result = calculate_rebalance({**INPUTS, "cash_target_percent": "20", "holdings": [
            holding("A", "6", "100", "80"), holding("B", "4", "50", "0")]})
        self.assertEqual(trades(result["buy_and_sell"]), [("BUY", 2), ("SELL", 4)])
        self.assertEqual(D(result["buy_and_sell"]["cash_after"]), 200)
        # 200 of free cash: A and cash rise to the same level, 0.8 L - 600 + 0.2 L = 200, so A takes 40.
        self.assertEqual(D(result["new_money_only"]["rows"][0]["amount"]), 40)

    def test_nothing_to_do(self):
        rows = [holding("A", "5", "100", "50"), holding("B", "10", "50", "50")]
        result = calculate_rebalance({**INPUTS, "new_money": "0", "holdings": rows})
        for plan in (result["new_money_only"], result["buy_and_sell"]):
            self.assertEqual((trades(plan), plan["trades"], D(plan["largest_gap_percent"])), ([("NONE", 0)] * 2, 0, 0))

    def test_properties_hold_for_random_portfolios(self):
        rng = random.Random(7)
        for _ in range(400):
            n = rng.randint(1, 6)
            cuts = sorted(rng.randint(0, 100) for _ in range(n))
            targets = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]  # the last one is cash
            whole = [rng.random() < 0.5 for _ in range(n)]
            rows = [holding(f"H{i}", str(rng.randint(0, 50) if whole[i] else D(rng.randint(0, 10**9)).scaleb(-8)),
                            str(D(rng.randint(1, 10**6)).scaleb(-2)), str(targets[i]), whole[i]) for i in range(n)]
            cost = D(rng.randint(0, 300)).scaleb(-2)
            raw = {"cash": str(rng.randint(0, 5000)), "new_money": str(rng.randint(1, 5000)), "cost_percent": str(cost),
                   "cash_target_percent": str(targets[-1]), "holdings": rows}
            result = calculate_rebalance(raw)
            for key in ("new_money_only", "buy_and_sell"):
                plan, spent = result[key], D(0)
                for row, given in zip(plan["rows"], rows, strict=True):
                    units = D(row["units"]) * (1 if row["action"] == "BUY" else -1)
                    if key == "new_money_only":
                        self.assertNotEqual(row["action"], "SELL")
                    self.assertGreaterEqual(D(row["quantity_after"]), 0)
                    self.assertEqual(D(given["quantity"]) + units, D(row["quantity_after"]))
                    if given["whole_units"]:
                        self.assertEqual(units, units.to_integral_value())
                    spent += units * D(given["price"]) + abs(units) * D(given["price"]) * cost / 100
                cash = D(raw["cash"]) + D(raw["new_money"]) - spent
                self.assertGreaterEqual(cash, 0)
                self.assertAlmostEqual(cash, D(plan["cash_after"]), places=6)
            # With sales every holding ends within two units of its target, and cash is never below its own.
            plan = result["buy_and_sell"]
            self.assertGreaterEqual(D(plan["cash_share_after_percent"]) + D("0.001"), targets[-1])
            for row, given, target in zip(plan["rows"], rows, targets, strict=False):
                room = 2 * n * max(D(r["price"]) if r["whole_units"] else D(0) for r in rows) + D("0.01")
                self.assertLessEqual(abs(D(row["value_after"]) - D(plan["total_after"]) * target / 100), room)

    def test_refusals_are_named(self):
        self.assertEqual(self.refused(cash="-5"), [("must_not_be_negative", "cash")])
        self.assertEqual(self.refused(cost_percent=None), [("missing_input", "cost_percent")])
        self.assertEqual(self.refused(cost_percent="100"), [("percent_out_of_range", "cost_percent")])
        self.assertEqual(self.refused(cash_target_percent="5"), [("targets_not_100", "holdings")])
        self.assertEqual(self.refused(holdings=[]), [("missing_input", "holdings")])
        self.assertEqual(self.refused(holdings=[holding("A", "1", "1", "2")] * 41), [("too_many_holdings", "holdings")])
        self.assertEqual(self.refused(holdings=[holding("A", "1", "1", "50"), holding("a", "1", "1", "50")]),
                         [("holding_names_repeat", "holdings")])
        self.assertEqual(self.refused(holdings=[holding("A", "1.5", "1", "100", True)]), [("fraction_held", "holdings.0.whole_units")])
        self.assertEqual(self.refused(holdings=[holding("A", "1", "0", "101", None)]), [
            ("must_be_positive", "holdings.0.price"), ("percent_out_of_range", "holdings.0.target_percent"),
            ("missing_input", "holdings.0.whole_units")])
        self.assertEqual(self.refused(new_money="0", holdings=[holding("A", "0", "1", "100")]), [("nothing_to_plan", "new_money")])


class RebalanceApiTests(unittest.TestCase):
    TOKEN, URL = "unit-test-token", "/rebalance-planner/plan"  # pragma: allowlist secret

    def setUp(self):
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(self.TOKEN, role=OperatorRole.VIEWER),
                        InMemoryRateLimiter(max_requests=1000))
        self.client = TestClient(app, headers={"Authorization": f"Bearer {self.TOKEN}"})

    def test_plans_for_a_reader_only_when_signed_in(self):
        response = self.client.post(self.URL, json=INPUTS)
        self.assertEqual((response.status_code, response.json()["buy_and_sell"]["trades"]), (200, 2))
        self.assertEqual(self.client.post(self.URL, json=INPUTS, headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_json_numbers_and_unknown_fields_are_rejected(self):
        for change in ({"cash": 1}, {"risk": "1"}, {"holdings": [{**INPUTS["holdings"][0], "whole_units": "yes"}]}):
            with self.subTest(change=change):
                self.assertEqual(self.client.post(self.URL, json={**INPUTS, **change}).status_code, 422)

    def test_refusals_are_named(self):
        detail = self.client.post(self.URL, json={**INPUTS, "cash_target_percent": "1"}).json()["detail"]
        self.assertEqual((detail["code"], detail["reasons"][0]["code"]), ("REBALANCE_REFUSED", "targets_not_100"))


if __name__ == "__main__":
    unittest.main()
