"""Log of strategy tests: the same rules are recognised, and used prices are counted."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from tests.rule_strategy_fixtures import document
from trade_platform.personal_revision_log_v1 import Revision, RevisionError
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1
from trade_platform.strategy_log_v1 import (
    StrategyTestContent,
    earlier_tests_on_check,
    tried_rules_v1,
)


def rules(length: str = "5", feature: str = "m", **changes: Any) -> dict[str, Any]:
    return document(**{"features": {feature: {"kind": "sma", "length": length}}, "long_entry": {"left": "close", "op": ">", "right": feature},
                       "long_exit": {"left": "close", "op": "<", "right": feature}, **changes})


def tried(raw: dict[str, Any]) -> list[str]:
    return tried_rules_v1(parse_rule_strategy_v1(raw))


class FingerprintTests(unittest.TestCase):
    def test_the_same_rules_are_recognised(self) -> None:
        plain = tried(rules())
        self.assertEqual(plain, tried(rules(feature="other")))
        self.assertEqual(plain, tried(rules(name="Another name")))
        self.assertEqual(plain, tried(rules(sizing={"kind": "fraction", "fraction": "0.25"})))
        self.assertEqual(plain, tried(rules(long_entry={"all": [{"left": "close", "op": ">", "right": "m"}]})))
        swept = tried(rules("$n", parameters={"n": {"type": "integer", "values": ["3", "5", "8"]}}))
        self.assertEqual(len(swept), 3)
        self.assertLess(set(plain), set(swept))
        one, two = {"left": "close", "op": ">", "right": "m"}, {"left": "volume", "op": ">", "right": "1"}
        self.assertEqual(tried(rules(long_entry={"all": [one, two]})), tried(rules(long_entry={"all": [two, one]})))

    def test_other_rules_are_not(self) -> None:
        one, two = {"left": "close", "op": ">", "right": "m"}, {"left": "volume", "op": ">", "right": "1"}
        variants = [rules(), rules("6"), rules(cooldown_bars="3"), rules(long_entry={"left": "close", "op": ">=", "right": "m"}),
                    rules(long_entry={"all": [one, two]}), rules(long_entry={"any": [one, two]}), rules(long_entry={"not": one})]
        for name in ("stop_loss_percent", "take_profit_percent", "trailing_stop_percent", "max_holding_bars"):
            raw = rules()
            variants.append({**raw, "exits": {**raw["exits"], name: "4"}})
        self.assertEqual(len({tried(raw)[0] for raw in variants}), len(variants))

    def test_too_many_versions_have_no_fingerprint(self) -> None:
        self.assertEqual(tried(rules("$n", parameters={"n": {"type": "integer", "values": [str(n) for n in range(2, 60)]}})), [])


class UsedPricesTests(unittest.TestCase):
    START = datetime(2026, 1, 1, tzinfo=UTC)

    def saved(self, at: int, days: tuple[int, int, int], names: str, market: str = "BTC", check: bool = True) -> Revision[StrategyTestContent]:
        begin, cut, end = ((self.START + timedelta(days=day)).isoformat() for day in days)
        data = {"market": market, "build_from": begin, "build_to": cut, "check_from": cut if check else None, "check_to": end if check else None}
        content = StrategyTestContent("Test", {}, {"data": data, "tried": list(names)})
        return Revision(uuid4(), 1, "OPEN", content, None, self.START + timedelta(days=100 + at))

    def test_only_earlier_overlapping_tests_of_other_rules_count(self) -> None:
        test = self.saved(10, (0, 70, 100), "a")
        for other, counted in (
            (self.saved(1, (0, 70, 100), "b"), 1),
            (self.saved(1, (60, 90, 95), "b", check=False), 1),  # rules were chosen on these prices
            (self.saved(1, (0, 50, 60), "b"), 0),
            (self.saved(1, (0, 60, 70), "b"), 0),  # ends where the check begins
            (self.saved(11, (0, 70, 100), "b"), 0),
            (self.saved(1, (0, 70, 100), "b", market="ETH"), 0),
            (self.saved(1, (0, 70, 100), "a"), 0),
            (self.saved(1, (0, 70, 100), "ab"), 1),
        ):
            with self.subTest(other=other.content.result):
                self.assertEqual(earlier_tests_on_check(test, [other, test]), counted)
        self.assertIsNone(earlier_tests_on_check(self.saved(1, (0, 70, 100), "a", check=False), []))

    def test_a_decision_needs_its_reason(self) -> None:
        content = StrategyTestContent("Test", {}, {})
        self.assertFalse(content.closed)
        self.assertTrue(replace(content, verdict="REJECTED", reason="Lost to costs").closed)
        for change in ({"verdict": "KEPT"}, {"reason": "x"}, {"name": " "}):
            with self.subTest(change=change), self.assertRaises(RevisionError):
                replace(content, **change)


if __name__ == "__main__":
    unittest.main()
