"""Odds of a fall: worked out by hand, compared with every path of short runs, refusals and the HTTP boundary."""
from __future__ import annotations

import unittest
from collections.abc import Iterator
from decimal import Decimal as D
from fractions import Fraction as F
from itertools import product

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.drawdown_odds_v1 import (
    DrawdownOddsRefused,
    calculate_drawdown_odds,
    chance_of_fall_v1,
    chance_of_streak_v1,
    end_of_run_v1,
    usual_fall_v1,
    usual_streak_v1,
)
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole

INPUTS = {"win_rate_percent": "45", "gain_per_risk": "1.5", "risk_percent": "1", "trades": "200", "fall_percent": "20"}


def every_path(win_rate: str, gain: str, risk: str, trades: int) -> Iterator[tuple[F, F, F, int]]:
    """(chance, deepest fall, balance at the end, longest losing streak) of every order of wins and losses, in exact fractions."""
    p, up, down = F(win_rate), 1 + F(risk) * F(gain), 1 - F(risk)
    for path in product((True, False), repeat=trades):
        chance = balance = high = F(1)
        fall, streak, longest = F(0), 0, 0
        for won in path:
            chance *= p if won else 1 - p
            balance *= up if won else down
            high = max(high, balance)
            fall = max(fall, 1 - balance / high)
            streak = 0 if won else streak + 1
            longest = max(longest, streak)
        yield chance, fall, balance, longest


class DrawdownOddsTests(unittest.TestCase):
    def reasons(self, **change: str | None) -> list[str]:
        with self.assertRaises(DrawdownOddsRefused) as caught:
            calculate_drawdown_odds({**INPUTS, **change})
        return [reason.code for reason in caught.exception.reasons]

    def test_by_hand(self) -> None:
        # One coin flip: a loss of 10 % is a fall of 10 %. Two flips: three of four paths hold a loss.
        self.assertEqual(chance_of_fall_v1(D("0.5"), D(1), D("0.1"), 1, D("0.1")), D("0.5"))
        self.assertEqual(chance_of_fall_v1(D("0.5"), D(1), D("0.1"), 2, D("0.1")), D("0.75"))
        self.assertEqual(chance_of_fall_v1(D("0.5"), D(1), D("0.1"), 2, D("0.19")), D("0.25"))  # exactly two losses
        self.assertEqual(chance_of_fall_v1(D("0.5"), D(1), D("0.1"), 2, D("0.1901")), D(0))
        # 1.25 * 0.8 is 1 again: the third trade starts from a highest balance, so two losses in a row are needed.
        self.assertEqual(chance_of_fall_v1(D("0.5"), D("1.25"), D("0.2"), 3, D("0.36")), D("0.375"))

    def test_every_path_of_short_runs(self) -> None:
        for win_rate, gain, risk, trades in (("0.5", "1.25", "0.2", 10), ("0.45", "1.5", "0.05", 11), ("0.3", "3", "0.1", 9),
                                             ("0.7", "0.4", "0.15", 10), ("0.5", "1", "0.02", 1)):
            paths = list(every_path(win_rate, gain, risk, trades))
            typed = D(win_rate), D(gain), D(risk), trades
            for fall in ("0.01", "0.05", "0.1", "0.2", "0.36", "0.5"):
                expected = sum((chance for chance, deepest, _, _ in paths if deepest >= F(fall)), F(0))
                self.assertAlmostEqual(chance_of_fall_v1(*typed, D(fall)), D(expected.numerator) / expected.denominator, 25)
            for length in range(1, trades + 1):
                expected = sum((chance for chance, _, _, longest in paths if longest >= length), F(0))
                self.assertAlmostEqual(chance_of_streak_v1(D(win_rate), trades, length), D(expected.numerator) / expected.denominator, 25)
            usual = usual_fall_v1(*typed, D("0.3"))
            self.assertGreaterEqual(sum(chance for chance, deepest, _, _ in paths if deepest >= F(usual)), F("0.3"))
            self.assertLess(sum(chance for chance, deepest, _, _ in paths if deepest >= F(usual) + F("0.001")), F("0.3"))
            middle, below = end_of_run_v1(*typed)
            exact = sum((chance for chance, _, end, _ in paths if end < 1), F(0))
            self.assertAlmostEqual(below, D(exact.numerator) / exact.denominator, 25)
            self.assertGreaterEqual(sum(chance for chance, _, end, _ in paths if end >= F(middle) - F("1e-20")), F("0.5"))
            self.assertLess(sum(chance for chance, _, end, _ in paths if end > F(middle) + F("1e-20")), F("0.5"))

    def test_long_runs_that_return_exactly(self) -> None:
        # 1.25 * 0.8 is 1, so the balance walks up and down one ladder and the distance from the top is a whole number of steps.
        for win_rate, trades, steps in (("0.5", 120, 14), ("0.55", 200, 18), ("0.6", 80, 1)):
            p, below = F(win_rate), {0: F(1)}
            for _ in range(trades):
                following: dict[int, F] = {}
                for step, chance in below.items():
                    for after, part in ((max(0, step - 1), p), (step + 1, 1 - p)):
                        if after < steps:
                            following[after] = following.get(after, F(0)) + chance * part
                below = following
            expected = 1 - sum(below.values())
            found = chance_of_fall_v1(D(win_rate), D("1.25"), D("0.2"), trades, 1 - D("0.8") ** steps)
            self.assertAlmostEqual(found, D(expected.numerator) / expected.denominator, 25)

    def test_the_answer(self) -> None:
        body = calculate_drawdown_odds(INPUTS)
        self.assertEqual((body["fall_chance_percent"], body["average_trade_in_risks"], body["usual_losing_streak"]), ("7.0861", "0.125", 8))
        self.assertEqual([(row["risk_percent"], row["typed"]) for row in body["risks"]], [("0.25", False), ("0.5", False), ("1", True), ("2", False)])
        chances = [D(row["fall_chance_percent"]) for row in body["risks"]]
        self.assertEqual([(row["risk_percent"], row["fall_chance_percent"]) for row in body["risks"]][1:],
                         [("0.5", "0.0296"), ("1", "7.0861"), ("2", "64.3208")])
        self.assertEqual(chances, sorted(chances))
        by_rate = [D(row["fall_chance_percent"]) for row in body["win_rates"]]
        self.assertEqual(by_rate, sorted(set(by_rate), reverse=True))
        self.assertEqual([row["fall_chance_percent"] for row in body["win_rates"] if row["typed"]], ["7.0861"])
        self.assertLess(D(body["usual_fall_percent"]), D(body["bad_fall_percent"]))
        self.assertLess(D(body["bad_fall_percent"]), 20)  # less than one run in ten falls by 20 %

    def test_certain_ends(self) -> None:
        always = calculate_drawdown_odds({**INPUTS, "win_rate_percent": "100", "trades": "500"})
        self.assertEqual((always["fall_chance_percent"], always["usual_losing_streak"], always["risks"][2]["end_below_start_percent"]), ("0", 0, "0"))
        never = calculate_drawdown_odds({**INPUTS, "win_rate_percent": "0", "trades": "30", "risk_percent": "60"})
        self.assertEqual((never["fall_chance_percent"], never["usual_losing_streak"], never["win_rates"][0]["win_rate_percent"]), ("100", 30, "0"))
        self.assertEqual([row["risk_percent"] for row in never["risks"]], ["15", "30", "60"])  # twice the risk is more than everything
        self.assertEqual(usual_streak_v1(D("0.5"), 1), 1)

    def test_refusals_name_every_missing_value(self) -> None:
        self.assertEqual(self.reasons(**dict.fromkeys(INPUTS)), ["missing_input"] * 5)
        self.assertEqual(self.reasons(win_rate_percent="101", risk_percent="100", fall_percent="100"), ["percent_out_of_range"] * 3)
        self.assertEqual((self.reasons(trades="501"), self.reasons(trades="1.5"), self.reasons(gain_per_risk="1001")), (["not_a_count"], ["not_a_count"], ["out_of_range"]))
        self.assertEqual((self.reasons(risk_percent="0"), self.reasons(fall_percent="-1"), self.reasons(gain_per_risk="0")), (["must_be_positive"],) * 3)


class RouteTests(unittest.TestCase):
    TOKEN, URL = "unit-test-token", "/drawdown-odds/calculate"  # pragma: allowlist secret

    def test_a_reader_calculates_and_every_reason_is_named(self) -> None:
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(self.TOKEN, role=OperatorRole.VIEWER),
                        InMemoryRateLimiter(max_requests=1000))
        client = TestClient(app, headers={"Authorization": f"Bearer {self.TOKEN}"})
        self.assertEqual(client.post(self.URL, json=INPUTS).json(), calculate_drawdown_odds(INPUTS))
        self.assertEqual(client.post(self.URL, json=INPUTS, headers={"Authorization": "Bearer wrong"}).status_code, 401)
        for change in ({"trades": 2}, {"extra": "1"}):
            self.assertEqual(client.post(self.URL, json={**INPUTS, **change}).status_code, 422)
        detail = client.post(self.URL, json={}).json()["detail"]
        self.assertEqual((detail["code"], len(detail["reasons"])), ("DRAWDOWN_ODDS_REFUSED", len(INPUTS)))


if __name__ == "__main__":
    unittest.main()
