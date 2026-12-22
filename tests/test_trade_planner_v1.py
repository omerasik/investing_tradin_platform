import random
import re
import unittest
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from trade_platform.trade_planner_v1 import TradePlanRefused, plan_trade

LONG = {
    "side": "LONG", "entry_price": "100", "stop_price": "95",
    "targets": [{"price": "110", "close_percent": "100"}],
    "equity": "10000", "risk_amount": "100", "entry_fee_percent": "0", "exit_fee_percent": "0", "slippage_percent": "0",
    "quantity_step": "0.001", "minimum_notional": "0", "contract_multiplier": "1",
}
SHORT = {**LONG, "side": "SHORT", "stop_price": "105", "targets": [{"price": "90", "close_percent": "100"}]}
COSTS = {"entry_fee_percent": "0.1", "exit_fee_percent": "0.2", "slippage_percent": "0.05"}


def reference(raw):
    """Independent exact-fraction reference: walks the fills in cash terms instead of using the module's formula."""
    f = {k: Fraction(v) for k, v in raw.items() if isinstance(v, str) and k != "side"}
    buy_first = raw["side"] == "LONG"
    slip, fee_in, fee_out = f["slippage_percent"] / 100, f["entry_fee_percent"] / 100, f["exit_fee_percent"] / 100
    mult = f["contract_multiplier"]

    def cash(price, buying, fee):  # signed cash of one fill of quantity 1, slippage and fee against the user
        filled = price * (1 + slip) if buying else price * (1 - slip)
        return (-filled * (1 + fee) if buying else filled * (1 - fee)) * mult

    def result(exit_price):
        return cash(f["entry_price"], buy_first, fee_in) + cash(exit_price, not buy_first, fee_out)

    risk = f.get("risk_amount")
    if risk is None:
        risk = Fraction((f["equity"] * f["risk_percent"] / 100) * 10**8 // 1, 10**8)
    unit = -result(f["stop_price"])
    quantity = (risk / unit / f["quantity_step"]).__floor__() * f["quantity_step"]
    targets = [(Fraction(t["price"]), Fraction(t["close_percent"])) for t in raw["targets"]]
    sizes = [(quantity * share / 100 / f["quantity_step"]).__floor__() * f["quantity_step"] for _, share in targets]
    nearest = min(range(len(targets)), key=lambda i: abs(targets[i][0] - f["entry_price"]))
    sizes[nearest] = quantity - sum(size for i, size in enumerate(sizes) if i != nearest)
    gain = sum(size * result(price) for (price, _), size in zip(targets, sizes, strict=True))
    gross_gain = sum(size * mult * abs(price - f["entry_price"]) for (price, _), size in zip(targets, sizes, strict=True))
    return {"risk": risk, "quantity": quantity, "loss": quantity * unit, "gain": gain, "gross_gain": gross_gain,
            "gross_loss": quantity * mult * abs(f["entry_price"] - f["stop_price"]), "sizes": sizes, "result": result}


def random_plan(rng, **over):
    long = rng.random() < 0.5
    entry = rng.randint(100, 5_000_000)
    distance = rng.randint(1, max(1, entry // 3))
    sign = 1 if long else -1
    count = rng.randint(1, 3)
    shares = {1: ["100"], 2: ["33.33", "66.67"], 3: ["50", "30.5", "19.5"]}[count]
    raw = {
        "side": "LONG" if long else "SHORT", "entry_price": str(Decimal(entry) / 100),
        "stop_price": str(Decimal(entry - sign * distance) / 100),
        "targets": [{"price": str(Decimal(entry + sign * rng.randint(1, entry // 2)) / 100), "close_percent": s} for s in shares],
        "equity": str(rng.randint(1_000, 10_000_000)), "risk_percent": str(Decimal(rng.randint(1, 500)) / 100),
        "entry_fee_percent": str(Decimal(rng.randint(0, 200)) / 1000), "exit_fee_percent": str(Decimal(rng.randint(0, 200)) / 1000),
        "slippage_percent": str(Decimal(rng.randint(0, 300)) / 1000), "quantity_step": rng.choice(["1", "0.1", "0.001", "0.00000001"]),
        "minimum_notional": "0", "contract_multiplier": rng.choice(["1", "10", "0.001", "50"]), "leverage": "1000000",
    }
    return {**raw, **over}


def plans(seed, count, **over):
    rng = random.Random(seed)
    produced = 0
    while produced < count:
        raw = random_plan(rng, **over)
        try:
            result = plan_trade(raw)
        except TradePlanRefused as refused:
            codes = {reason.code for reason in refused.reasons}
            assert codes <= {"size_below_quantity_step", "target_quantity_below_step", "capital_needed_above_equity"}, codes
            continue
        produced += 1
        yield raw, result


class TradePlannerTests(unittest.TestCase):
    def codes(self, raw):
        with self.assertRaises(TradePlanRefused) as caught:
            plan_trade(raw)
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_hand_calculated_plan_without_costs(self):
        plan = plan_trade(LONG)
        self.assertEqual(plan["quantity"], "20.00000000")
        self.assertEqual(plan["notional"], "2000.00000000")
        self.assertEqual(plan["margin"], "2000.00000000")
        self.assertEqual(plan["loss_at_stop"], "100.00000000")
        self.assertEqual(plan["gain_at_targets"], "200.00000000")
        self.assertEqual(plan["gross_reward_to_risk"], "2.0000")
        self.assertEqual(plan["net_reward_to_risk"], "2.0000")
        self.assertEqual(plan["break_even_win_rate_percent"], "33.3334")  # 1/3, rounded against the user
        self.assertEqual(plan["break_even_price"], "100.00000000")
        self.assertEqual(plan["warnings"], [])

    def test_hand_calculated_plan_with_costs(self):
        # entry fill 100.05, stop fill 94.9525: 5.0975 + fees 0.10005 + 0.189905 = 5.387455 per unit
        plan = plan_trade({**LONG, **COSTS})
        self.assertEqual(plan["quantity"], "18.56100000")
        self.assertEqual(plan["loss_at_stop"], "99.99655226")  # 18.561 * 5.387455 = 99.996552255
        self.assertEqual(plan["risk_unused"], "0.00344774")
        # target fill 109.945: 9.895 - 0.10005 - 0.21989 = 9.57506 per unit
        self.assertEqual(plan["gain_at_targets"], "177.72268866")
        self.assertEqual(plan["net_reward_to_risk"], "1.7772")
        self.assertEqual(plan["gross_reward_to_risk"], "2.0000")
        self.assertEqual(plan["costs_at_stop"], {
            "entry_fee": "1.85702805", "exit_fee": "3.52482671", "slippage": "1.80969750", "total": "7.19155226"})

    def test_matches_the_independent_reference(self):
        for raw, plan in plans(1, 400):
            ref = reference(raw)
            q8, q4 = Fraction(1, 10**8), Fraction(1, 10**4)
            self.assertEqual(Fraction(plan["quantity"]), ref["quantity"], raw)
            self.assertEqual(Fraction(plan["risk_amount"]), ref["risk"])
            self.assertEqual([Fraction(row["quantity"]) for row in plan["targets"]], ref["sizes"])
            for name, exact, unit, against_user in (
                ("loss_at_stop", ref["loss"], q8, 1), ("gross_loss_at_stop", ref["gross_loss"], q8, 1),
                ("gain_at_targets", ref["gain"], q8, -1), ("gross_gain_at_targets", ref["gross_gain"], q8, -1),
                ("net_reward_to_risk", ref["gain"] / ref["loss"], q4, -1),
                ("gross_reward_to_risk", ref["gross_gain"] / ref["gross_loss"], q4, -1),
            ):
                error = (Fraction(plan[name]) - exact) * against_user
                self.assertTrue(0 <= error < unit, (name, raw))
            if ref["gain"] > 0:
                error = Fraction(plan["break_even_win_rate_percent"]) - 100 * ref["loss"] / (ref["loss"] + ref["gain"])
                self.assertTrue(0 <= error < q4)
            else:
                self.assertIsNone(plan["break_even_win_rate_percent"])
                self.assertIn("no_net_gain_at_targets", [w["code"] for w in plan["warnings"]])
            # the reported break-even price is the first 1e-8 price that does not lose money
            price, step = Fraction(plan["break_even_price"]), q8 if raw["side"] == "LONG" else -q8
            self.assertGreaterEqual(ref["result"](price), 0)
            self.assertLess(ref["result"](price - step), 0)

    def test_costs_explain_the_difference_between_gross_and_net(self):
        for _, plan in plans(2, 100):
            tolerance = Decimal("5E-8")
            stop, target = plan["costs_at_stop"], plan["costs_at_targets"]
            self.assertLessEqual(abs(Decimal(plan["loss_at_stop"]) - Decimal(plan["gross_loss_at_stop"]) - Decimal(stop["total"])), tolerance)
            self.assertLessEqual(abs(Decimal(plan["gross_gain_at_targets"]) - Decimal(plan["gain_at_targets"]) - Decimal(target["total"])), tolerance)
            for costs in (stop, target):
                parts = sum(Decimal(costs[name]) for name in ("entry_fee", "exit_fee", "slippage"))
                self.assertLessEqual(abs(parts - Decimal(costs["total"])), tolerance)

    def test_loss_at_the_stop_never_exceeds_the_risk_and_one_more_step_would(self):
        for raw, plan in plans(3, 400):
            risk = Decimal(plan["risk_amount"])
            self.assertLessEqual(Decimal(plan["loss_at_stop"]), risk)
            self.assertLessEqual(risk, Decimal(raw["equity"]) * Decimal(raw["risk_percent"]) / 100)
            self.assertGreaterEqual(Decimal(plan["risk_unused"]), 0)
            ref = reference(raw)
            self.assertGreater(ref["loss"] + ref["loss"] / ref["quantity"] * Fraction(raw["quantity_step"]), ref["risk"])

    def test_higher_costs_never_increase_the_size(self):
        for raw, plan in plans(4, 150):
            for name in ("entry_fee_percent", "exit_fee_percent", "slippage_percent"):
                more = {**raw, name: str(Decimal(raw[name]) + Decimal("0.37"))}
                try:
                    dearer = Decimal(plan_trade(more)["quantity"])
                except TradePlanRefused:
                    continue
                self.assertLessEqual(dearer, Decimal(plan["quantity"]), (name, raw))

    def test_long_and_short_are_symmetric(self):
        # Mirrored around the entry the plans are identical when costs are zero.
        long, short = plan_trade(LONG), plan_trade(SHORT)
        same = [key for key in long if key not in ("side", "targets")]
        self.assertEqual({k: long[k] for k in same}, {k: short[k] for k in same})
        # With costs, a short from E to S has the fills of a long from S to E with the two fees exchanged.
        rng = random.Random(5)
        for _ in range(200):
            low, high = sorted(rng.sample(range(100, 100_000), 2))
            costs = {"slippage_percent": str(Decimal(rng.randint(0, 200)) / 1000)}
            fees = [str(Decimal(rng.randint(0, 200)) / 1000) for _ in range(2)]
            base = {**LONG, "equity": "1000000000", "risk_amount": "1000", "quantity_step": "0.00000001", "leverage": "1000", **costs}
            a = plan_trade({**base, "entry_price": str(high), "stop_price": str(low), "targets": [{"price": str(high + 1), "close_percent": "100"}],
                            "entry_fee_percent": fees[0], "exit_fee_percent": fees[1]})
            b = plan_trade({**base, "side": "SHORT", "entry_price": str(low), "stop_price": str(high),
                            "targets": [{"price": str(low - 1), "close_percent": "100"}],
                            "entry_fee_percent": fees[1], "exit_fee_percent": fees[0]})
            self.assertEqual((a["quantity"], a["loss_at_stop"]), (b["quantity"], b["loss_at_stop"]))

    def test_every_missing_input_is_asked_for_by_name(self):
        expected = [("missing_input", name) for name in (
            "side", "entry_price", "stop_price", "equity", "entry_fee_percent", "exit_fee_percent", "slippage_percent",
            "quantity_step", "minimum_notional", "contract_multiplier", "risk", "targets")]
        self.assertEqual(self.codes({}), expected)
        for name in LONG:
            field = "risk" if name == "risk_amount" else name
            for blank in ({k: v for k, v in LONG.items() if k != name}, {**LONG, name: [] if name == "targets" else ""}):
                self.assertEqual(self.codes(blank), [("missing_input", field)])
        self.assertEqual(self.codes({**LONG, "targets": [{"price": "110"}]}), [("missing_input", "targets.0.close_percent")])
        self.assertEqual(self.codes({**LONG, "targets": [{"close_percent": "100"}]}), [("missing_input", "targets.0.price")])

    def test_malformed_numbers_are_refused(self):
        for value, code in (
            ("NaN", "not_a_plain_decimal"), ("Infinity", "not_a_plain_decimal"), ("-Infinity", "not_a_plain_decimal"),
            ("1e3", "not_a_plain_decimal"), ("1,5", "not_a_plain_decimal"), ("1_000", "not_a_plain_decimal"),
            ("\u0661\u0662", "not_a_plain_decimal"), (100.5, "decimal_text_required"), (True, "decimal_text_required"),
            ("100.123456789", "too_many_decimals"), ("1000000000000001", "out_of_range"), ("9" * 50, "out_of_range"),
            ("0", "must_be_positive"), ("-1", "must_be_positive"),
        ):
            with self.subTest(value=value):
                self.assertEqual(self.codes({**LONG, "entry_price": value}), [(code, "entry_price")])
        for name in ("entry_fee_percent", "exit_fee_percent", "slippage_percent"):
            self.assertEqual(self.codes({**LONG, name: "-0.1"}), [("must_not_be_negative", name)])
            self.assertEqual(self.codes({**LONG, name: "100"}), [("percent_out_of_range", name)])
        self.assertEqual(self.codes({**LONG, "minimum_notional": "-1"}), [("must_not_be_negative", "minimum_notional")])

    def test_inconsistent_plans_are_refused(self):
        one = [{"price": "110", "close_percent": "100"}]
        for change, expected in (
            ({"side": "BUY"}, ("side_invalid", "side")),
            ({"stop_price": "101"}, ("stop_on_wrong_side", "stop_price")),
            ({"stop_price": "100"}, ("zero_risk_distance", "stop_price")),
            ({"targets": [{"price": "99", "close_percent": "100"}]}, ("target_on_wrong_side", "targets.0.price")),
            ({"targets": [{"price": "100", "close_percent": "100"}]}, ("target_on_wrong_side", "targets.0.price")),
            ({"targets": [{"price": "110", "close_percent": "99.99999999"}]}, ("target_shares_not_100_percent", "targets")),
            ({"targets": one * 2}, ("target_shares_not_100_percent", "targets")),
            ({"targets": one * 11}, ("too_many_targets", "targets")),
            ({"targets": "110"}, ("targets_invalid", "targets")),
            ({"risk_percent": "3"}, ("risk_given_twice", "risk")),
            ({"risk_amount": None, "risk_percent": "100.1"}, ("percent_out_of_range", "risk_percent")),
            ({"risk_amount": "10000.01"}, ("risk_amount_above_equity", "risk_amount")),
            ({"leverage": "0.5"}, ("leverage_below_one", "leverage")),
            ({"quantity_step": "21"}, ("size_below_quantity_step", "quantity_step")),
            ({"minimum_notional": "2000.01"}, ("notional_below_minimum", "minimum_notional")),
            ({"stop_price": "99.5"}, ("notional_above_equity_without_leverage", "leverage")),
            ({"quantity_step": "20", "targets": [{"price": "110", "close_percent": "50"}, {"price": "120", "close_percent": "50"}]},
             ("target_quantity_below_step", "targets.1.close_percent")),
        ):
            with self.subTest(change=change):
                self.assertEqual(self.codes({**LONG, **change}), [expected])
        self.assertEqual(self.codes({**SHORT, "stop_price": "99", "targets": [{"price": "101", "close_percent": "100"}]}),
                         [("stop_on_wrong_side", "stop_price"), ("target_on_wrong_side", "targets.0.price")])
        # Exactly at the limits is accepted.
        self.assertEqual(plan_trade({**LONG, "minimum_notional": "2000"})["quantity"], "20.00000000")
        self.assertEqual(plan_trade({**LONG, "stop_price": "99"})["notional"], "10000.00000000")

    def test_entry_costs_must_also_fit_the_equity(self):
        full = {**LONG, "stop_price": "99", "equity": "10000", "risk_amount": "300"}
        self.assertEqual(self.codes({**full, "entry_fee_percent": "2", "exit_fee_percent": "0"}),
                         [("capital_needed_above_equity", "equity")])

    def test_leverage_changes_the_margin_and_never_the_size(self):
        raw = {**LONG, "stop_price": "99.5"}
        plan = plan_trade({**raw, "leverage": "3"})
        self.assertEqual((plan["quantity"], plan["notional"], plan["margin"]), ("200.00000000", "20000.00000000", "6666.66666667"))
        self.assertEqual(plan_trade({**raw, "leverage": "50"})["quantity"], plan["quantity"])
        near = plan_trade({**raw, "leverage": "200"})
        self.assertEqual([w["code"] for w in near["warnings"]], ["loss_at_stop_reaches_margin"])

    def test_partial_targets_are_step_sized_and_the_rest_goes_to_the_closest(self):
        plan = plan_trade({**LONG, "quantity_step": "1", "minimum_notional": "800", "targets": [
            {"price": "120", "close_percent": "33"}, {"price": "105", "close_percent": "33"}, {"price": "110", "close_percent": "34"}]})
        self.assertEqual([row["quantity"] for row in plan["targets"]], ["6.00000000", "8.00000000", "6.00000000"])
        self.assertEqual(plan["gain_at_targets"], "220.00000000")
        self.assertEqual([w["field"] for w in plan["warnings"]], ["targets.0.close_percent", "targets.2.close_percent"])

    def test_extreme_inputs_stay_exact(self):
        tiny = "0.00000001"
        raw = {**LONG, "entry_price": "999999999999999.99999999", "stop_price": "999999999999999.99999998", "equity": "1000000000000000",
               "risk_amount": "999999999999999.99999999", "quantity_step": tiny, "contract_multiplier": "12345678.12345678",
               "targets": [{"price": "1000000000000000", "close_percent": "100"}], "leverage": "1000000000000000",
               "entry_fee_percent": tiny, "exit_fee_percent": "99.99999999", "slippage_percent": tiny}
        with self.assertRaises(TradePlanRefused):  # one step already loses more than the risk; refused, not rounded
            plan_trade({**raw, "risk_amount": tiny})
        with localcontext() as context:
            context.prec = 5  # the caller's context must not matter
            plan = plan_trade(raw)
        self.assertEqual(Fraction(plan["quantity"]), reference(raw)["quantity"])

    def test_states_what_it_does_not_cover_and_has_no_order_path(self):
        text = " ".join(plan_trade(LONG)["limitations"])
        self.assertIn("gap", text)
        self.assertIn("liquidation price is not calculated", text)
        self.assertIn("not a prediction", text)
        root = Path(__file__).resolve().parents[1] / "src" / "trade_platform"
        for name, allowed in (("trade_planner_v1.py", set()), ("trade_planner_api_v1.py", {".security", ".trade_planner_v1"})):
            source = (root / name).read_text(encoding="utf-8")
            self.assertEqual(set(re.findall(r"^\s*from (\.\w+) import", source, re.MULTILINE)), allowed)
            self.assertNotIn("trade_platform", source)


if __name__ == "__main__":
    unittest.main()
