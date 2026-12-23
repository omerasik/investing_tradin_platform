"""Rule strategy specification: what it accepts, what it refuses and why, identity and parameter ranges."""

from __future__ import annotations

import json
import unittest
from decimal import Decimal
from typing import Any

from tests.rule_strategy_fixtures import document
from trade_platform.rule_strategy_v1 import (
    FEATURES_V1,
    NEEDS_OTHER_DATA_V1,
    RuleStrategyRefused,
    describe_rule_v1,
    parse_rule_strategy_v1,
)
from trade_platform.strategy_lab_study_v1 import StrategyLabStudyError

CROSS: dict[str, Any] = {
    "features": {"f": {"kind": "sma", "length": "$fast"}, "s": {"kind": "sma", "length": "$slow"}},
    "long_entry": {"left": "f", "op": "crosses_above", "right": "s"},
    "long_exit": {"left": "f", "op": "crosses_below", "right": "s"},
    "parameters": {"fast": {"type": "integer", "values": ["5", "10"]}, "slow": {"type": "integer", "values": ["10", "20", "30"]}},
    "constraints": [["fast", "<", "slow"]],
}


class SpecificationTests(unittest.TestCase):
    def codes(self, **changes: Any) -> set[str]:
        with self.assertRaises(RuleStrategyRefused) as caught:
            parse_rule_strategy_v1(document(**changes))
        return {reason.code for reason in caught.exception.reasons}

    def test_a_canonical_document_parses_to_the_same_strategy(self) -> None:
        first = parse_rule_strategy_v1(document(**CROSS))
        again = parse_rule_strategy_v1(json.loads(json.dumps(first.canonical_document())))
        self.assertEqual(first.content_hash, again.content_hash)
        self.assertEqual(first.canonical_document(), again.canonical_document())

    def test_identity_covers_what_changes_a_result_and_nothing_else(self) -> None:
        base = parse_rule_strategy_v1(document()).content_hash
        self.assertEqual(base, parse_rule_strategy_v1(document(name="Other", note="words")).content_hash)
        self.assertEqual(base, parse_rule_strategy_v1(
            document(long_entry={"left": "close", "op": ">", "right": "100.00"})).content_hash)
        for change in ({"cooldown_bars": "1"}, {"exits": {"stop_loss_percent": "2"}},
                       {"sizing": {"kind": "fraction", "fraction": "0.5"}},
                       {"long_entry": {"left": "close", "op": ">=", "right": "100"}}):
            self.assertNotEqual(base, parse_rule_strategy_v1(document(**change)).content_hash, change)

    def test_points_and_constraints(self) -> None:
        strategy = parse_rule_strategy_v1(document(**CROSS))
        self.assertEqual(strategy.cardinality, 6)
        points = [strategy.point_at(index) for index in range(6)]
        self.assertEqual(len({tuple(sorted(p.items())) for p in points}), 6)
        inadmissible = [p for p in points if not strategy.admissible(p)]
        self.assertEqual(inadmissible, [{"fast": "10", "slow": "10"}])
        with self.assertRaises(StrategyLabStudyError):
            strategy.resolve(inadmissible[0])
        with self.assertRaises(StrategyLabStudyError):
            strategy.resolve({"fast": "7", "slow": "20"})  # not a declared value
        resolved = strategy.resolve({"fast": "5", "slow": "20"})
        self.assertEqual(set(resolved.features()), {("sma", (5,)), ("sma", (20,))})
        hashes = {strategy.resolve(p).variant_hash for p in points if strategy.admissible(p)}
        self.assertEqual(len(hashes), 5)

    def test_nothing_economic_is_assumed(self) -> None:
        for missing in ("exits", "cooldown_bars", "sizing", "long_exit", "short_entry", "parameters", "constraints", "features"):
            raw = document()
            del raw[missing]
            with self.assertRaises(RuleStrategyRefused, msg=missing):
                parse_rule_strategy_v1(raw)
        raw = document()
        del raw["exits"]["stop_loss_percent"]
        with self.assertRaises(RuleStrategyRefused):
            parse_rule_strategy_v1(raw)

    def test_refusals(self) -> None:
        above = {"left": "close", "op": ">", "right": "100"}
        self.assertIn("no_entry", self.codes(long_entry=None, long_exit=None))
        self.assertIn("exit_without_entry", self.codes(long_entry=None, short_entry=above))
        self.assertIn("no_exit", self.codes(long_exit=None))
        self.assertIn("risk_sizing_needs_a_stop", self.codes(sizing={"kind": "risk", "risk_percent": "1", "max_fraction": "1"}))
        self.assertIn("out_of_range", self.codes(sizing={"kind": "fraction", "fraction": "1.01"}))  # leverage
        self.assertIn("out_of_range", self.codes(sizing={"kind": "fraction", "fraction": "0"}))
        self.assertIn("not_a_plain_decimal", self.codes(sizing={"kind": "fraction", "fraction": 0.5}))
        self.assertIn("not_a_plain_decimal", self.codes(cooldown_bars=True))
        self.assertIn("whole_number_required", self.codes(cooldown_bars="1.5"))
        self.assertIn("operator_unknown", self.codes(long_entry={"left": "close", "op": "==", "right": "100"}))
        self.assertIn("feature_not_declared", self.codes(long_entry={"left": "closes", "op": ">", "right": "100"}))
        self.assertIn("parameter_not_declared", self.codes(cooldown_bars="$wait"))
        self.assertIn("parameter_not_used", self.codes(parameters={"x": {"type": "integer", "values": ["1"]}}))
        self.assertIn("feature_not_used", self.codes(features={"x": {"kind": "sma", "length": "3"}}))
        self.assertIn("feature_arguments", self.codes(features={"x": {"kind": "sma"}}))
        self.assertIn("name_invalid", self.codes(features={"close": {"kind": "sma", "length": "3"}}))
        self.assertIn("rule_invalid", self.codes(long_entry={"all": []}))
        deep: Any = above
        for _ in range(7):
            deep = {"not": deep}
        self.assertIn("rule_too_deep", self.codes(long_entry=deep))
        self.assertIn("too_many", self.codes(long_entry={"all": [above] * 40}))
        raw = document()
        raw["leverage"] = "5"
        with self.assertRaises(RuleStrategyRefused) as caught:
            parse_rule_strategy_v1(raw)
        self.assertEqual(caught.exception.reasons[0].code, "unknown_field")

    def test_every_reason_is_reported_at_once(self) -> None:
        self.assertLessEqual({"no_exit", "whole_number_required", "out_of_range"}, self.codes(
            long_exit=None, cooldown_bars="0.5", sizing={"kind": "fraction", "fraction": "2"}))

    def test_order_flow_is_refused_with_the_data_it_needs(self) -> None:
        for kind in NEEDS_OTHER_DATA_V1:
            self.assertNotIn(kind, FEATURES_V1)
            self.assertIn("feature_needs_other_data", self.codes(features={"x": {"kind": kind, "length": "5"}}))

    def test_volatility_ratio_needs_ordered_lengths(self) -> None:
        def strategy(constraints: list[list[str]]) -> dict[str, Any]:
            return {"features": {"v": {"kind": "volatility_ratio", "length": "$a", "long_length": "$b"}},
                    "long_entry": {"left": "v", "op": "<", "right": "1"},
                    "parameters": {"a": {"type": "integer", "values": ["5", "20"]}, "b": {"type": "integer", "values": ["10", "40"]}},
                    "constraints": constraints}

        self.assertIn("lengths_not_ordered", self.codes(**strategy([])))
        self.assertEqual(parse_rule_strategy_v1(document(**strategy([["a", "<", "b"]]))).cardinality, 4)

    def test_risk_sizing_is_capped(self) -> None:
        def fraction(stop: str) -> Decimal:
            return parse_rule_strategy_v1(document(
                exits={"stop_loss_percent": stop}, sizing={"kind": "risk", "risk_percent": "1", "max_fraction": "0.8"},
            )).resolve({}).fraction

        self.assertEqual(fraction("4"), Decimal("0.25"))
        self.assertEqual(fraction("0.5"), Decimal("0.8"))

    def test_words(self) -> None:
        strategy = parse_rule_strategy_v1(document(**CROSS))
        self.assertEqual(describe_rule_v1(strategy.document, strategy.document["long_entry"]), "sma($fast) crosses above sma($slow)")
        rule = {"all": [{"left": "close", "op": ">", "right": "1"}, {"any": [
            {"left": "low", "op": "<", "right": {"of": "high", "times": "2"}}, {"left": "volume", "op": ">", "right": "5"}]}]}
        self.assertEqual(describe_rule_v1(strategy.document, rule),
                         "close is above 1 and (low is below high times 2 or volume is above 5)")
        self.assertEqual(describe_rule_v1(strategy.document, None), "never")


if __name__ == "__main__":
    unittest.main()
