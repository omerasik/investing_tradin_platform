"""Log of strategy tests: the same rules are recognised, and used prices are counted."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from tests.rule_strategy_fixtures import document
from tests.test_multi_market_engine_v1 import pair, rotation
from trade_platform.personal_revision_log_v1 import Revision, RevisionError
from trade_platform.rule_strategy_v1 import parse_rule_strategy_v1
from trade_platform.strategy_log_v1 import (
    StrategyTestContent,
    earlier_tests_on_check,
    luck_with_tries_v1,
    tried_document_v1,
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
                    rules(long_entry={"all": [one, two]}), rules(long_entry={"any": [one, two]}), rules(long_entry={"not": one}),
                    rules(long_entry={"left": "close", "op": ">", "right": {"of": "m", "times": "1.01"}})]
        for name in ("stop_loss_percent", "take_profit_percent", "trailing_stop_percent", "max_holding_bars"):
            raw = rules()
            variants.append({**raw, "exits": {**raw["exits"], name: "4"}})
        self.assertEqual(len({tried(raw)[0] for raw in variants}), len(variants))

    def test_too_many_versions_have_no_fingerprint(self) -> None:
        self.assertEqual(tried(rules("$n", parameters={"n": {"type": "integer", "values": [str(n) for n in range(2, 60)]}})), [])


class MarketsFingerprintTests(unittest.TestCase):
    def test_names_and_sizes_do_not_matter(self) -> None:
        plain = tried_document_v1(rotation())
        same = rotation(name="Other", note="x", invested="0.5", score={"feature": "s", "prefer": "highest"},
                        features={"s": {"kind": "return_percent", "length": "1"}})
        self.assertEqual(tried_document_v1(same), plain)
        self.assertEqual(tried_document_v1(pair(invested="0.2", enter_at="1.50")), tried_document_v1(pair()))
        self.assertEqual(tried_document_v1(rules()), tried(rules()))
        one, two = {"left": "close", "op": ">", "right": "1"}, {"left": "volume", "op": ">", "right": "1"}
        gates = [tried_document_v1(rotation(long={"count": "1", "keep": "1", "only_if": {"all": both}})) for both in ([one, two], [two, one])]
        self.assertEqual(gates[0], gates[1])

    def test_every_rule_matters(self) -> None:
        side = {"count": "1", "keep": "1", "only_if": None}
        changes: list[dict[str, Any]] = [
            {}, {"features": {"move": {"kind": "return_percent", "length": "2"}}}, {"features": {"move": {"kind": "rsi", "length": "2"}}},
            {"score": {"feature": "move", "prefer": "lowest"}}, {"long": {**side, "count": "2", "keep": "2"}, "minimum_markets": "3"}, {"minimum_markets": "3"},
            {"long": {**side, "keep": "2"}}, {"long": {**side, "only_if": {"left": "close", "op": ">", "right": "1"}}}, {"short": side}, {"long": None, "short": side},
            {"weighting": {"kind": "inverse_volatility", "length": "5"}}, {"rebalance": {"every_bars": "2", "offset_bars": "0"}},
            {"rebalance": {"every_bars": "2", "offset_bars": "1"}}]
        pairs = [{}, {"length": "5"}, {"enter_at": "2"}, {"leave_at": "0"}, {"give_up_at": "4"}, {"max_holding_bars": "4"}]
        found = [tried_document_v1(rotation(**change))[0] for change in changes] + [tried_document_v1(pair(**change))[0] for change in pairs]
        self.assertEqual(len(set(found)), len(changes) + len(pairs))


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

    def rotated(self, at: int, days: tuple[int, int, int], names: str, markets: str, chance: str | None = "0.02") -> Revision[StrategyTestContent]:
        plain = self.saved(at, days, names)
        result = {**plain.content.result, "markets": [{"name": name} for name in markets.split()], "luck": None if chance is None else {"chance": chance}}
        del result["data"]["market"]
        return replace(plain, content=replace(plain.content, result=result))

    def test_one_shared_market_is_enough_to_use_its_prices(self) -> None:
        test, single = self.rotated(10, (0, 70, 100), "a", "BTC ETH"), self.saved(12, (0, 70, 100), "c", market="ETH")
        for other, counted in ((self.rotated(1, (0, 70, 100), "b", "ETH SOL"), 1), (self.rotated(1, (0, 70, 100), "b", "SOL XRP"), 0),
                               (self.saved(1, (0, 70, 100), "b", market="ETH"), 1), (self.saved(1, (0, 70, 100), "b", market="SOL"), 0)):
            self.assertEqual(earlier_tests_on_check(test, [other, test]), counted)
        self.assertEqual(earlier_tests_on_check(single, [test, single]), 1)

    def test_the_luck_test_counts_every_different_rotation_on_these_prices(self) -> None:
        test = self.rotated(10, (0, 70, 100), "a", "BTC ETH")
        others = [
            self.rotated(1, (0, 70, 100), "b", "BTC ETH"), self.rotated(20, (0, 70, 100), "c", "ETH SOL"),  # a later one was a choice too
            self.rotated(2, (0, 50, 90), "b", "BTC ETH"),  # the same rules again
            self.rotated(3, (70, 90, 100), "d", "BTC ETH"),  # begins where the first part ends
            self.rotated(4, (0, 70, 100), "e", "SOL XRP"), self.rotated(5, (0, 70, 100), "f", "BTC ETH", chance=None), self.saved(6, (0, 70, 100), "g")]
        self.assertEqual(luck_with_tries_v1(test, [test, *others]), {"tries": 3, "chance": "0.06"})
        self.assertEqual(luck_with_tries_v1(test, [test]), {"tries": 1, "chance": "0.02"})
        self.assertEqual(luck_with_tries_v1(self.rotated(1, (0, 70, 100), "a", "BTC ETH", chance="0.6"), [test, *others]), {"tries": 3, "chance": "1"})
        for without in (self.saved(1, (0, 70, 100), "a"), self.rotated(1, (0, 70, 100), "a", "BTC ETH", chance=None)):
            self.assertIsNone(luck_with_tries_v1(without, others))

    def test_a_decision_needs_its_reason(self) -> None:
        content = StrategyTestContent("Test", {}, {})
        self.assertFalse(content.closed)
        self.assertTrue(replace(content, verdict="REJECTED", reason="Lost to costs").closed)
        for change in ({"verdict": "KEPT"}, {"reason": "x"}, {"name": " "}):
            with self.subTest(change=change), self.assertRaises(RevisionError):
                replace(content, **change)


if __name__ == "__main__":
    unittest.main()
