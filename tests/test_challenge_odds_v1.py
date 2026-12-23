"""Challenge odds: hand-computed cases, every path enumerated on small random challenges, refusals and the HTTP boundary."""
import itertools
import random
import time
import unittest
from decimal import Decimal
from fractions import Fraction

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.challenge_odds_v1 import (
    LOSS_LIMIT_KINDS,
    ChallengeOddsRefused,
    ChallengeV1,
    calculate_challenge_odds,
    challenge_outcomes_v1,
)
from trade_platform.config import PlatformConfig
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole

INPUTS = {"target_percent": "2", "total_loss_percent": "2", "total_loss_kind": "FIXED", "daily_loss_kind": "NONE", "days": "2",
          "trades_per_day": "1", "win_rate_percent": "50", "gain_percent": "1", "loss_percent": "1"}


def follow(c: ChallengeV1, wins: tuple[bool, ...]) -> str:
    """One path, trade by trade, exactly as the rules read."""
    balance = high = 0
    trades = iter(wins)
    for _ in range(c.days):
        start = balance
        for _ in range(c.trades_per_day):
            balance += c.gain if next(trades) else -c.loss
            if balance >= c.target:
                return "target"
            if balance <= (0 if c.kind == "FIXED" else high) - c.total_limit:
                return "total"
            if c.daily_limit is not None and balance <= start - c.daily_limit:
                return "daily"
            if c.kind == "TRAILING_TRADE":
                high = max(high, balance)
        if c.kind == "TRAILING_DAY":
            high = max(high, balance)
    return "open"


class ChallengeOddsTests(unittest.TestCase):
    def codes(self, **change: object) -> list[tuple[str, str | None]]:
        with self.assertRaises(ChallengeOddsRefused) as caught:
            calculate_challenge_odds({**INPUTS, **change})
        return [(reason.code, reason.field) for reason in caught.exception.reasons]

    def test_two_coin_flips(self):
        result = calculate_challenge_odds(INPUTS)
        self.assertEqual([result[k] for k in ("target_reached_percent", "total_loss_percent", "daily_loss_percent", "open_percent")],
                         ["25", "25", "0", "50"])
        self.assertEqual((result["average_trade_percent"], result["break_even_win_rate_percent"], result["half_of_targets_by_day"]), ("0", "50", 2))
        # 60% twice is 36%, and 40% twice is 16%.
        self.assertEqual(result["win_rates"][-1], {"win_rate_percent": "60", "target_percent": "36", "loss_percent": "16", "typed": False})
        self.assertEqual([row["win_rate_percent"] for row in result["win_rates"] if row["typed"]], ["50"])

    def test_a_long_fair_game_is_the_ruin_of_the_gambler(self):
        # Fair steps of 1 between -10 and +5: the target comes first with 10 / 15.
        result = calculate_challenge_odds({**INPUTS, "target_percent": "5", "total_loss_percent": "10", "days": "365", "trades_per_day": "10"})
        self.assertEqual((result["target_reached_percent"], result["total_loss_percent"], result["open_percent"]), ("66.6667", "33.3333", "0"))

    def test_the_floor_that_trails_and_the_daily_limit(self):
        # Up 1, then down 2 in one day: the trailing floor is 1 - 2, so only the trailing rule breaks.
        c = {"target_percent": "9", "days": "1", "trades_per_day": "2", "gain_percent": "1", "loss_percent": "2"}
        self.assertEqual(calculate_challenge_odds({**INPUTS, **c})["total_loss_percent"], "50")  # a loss first
        self.assertEqual(calculate_challenge_odds({**INPUTS, **c, "total_loss_kind": "TRAILING_TRADE"})["total_loss_percent"], "75")
        self.assertEqual(calculate_challenge_odds({**INPUTS, **c, "total_loss_kind": "TRAILING_DAY"})["total_loss_percent"], "50")
        daily = calculate_challenge_odds({**INPUTS, **c, "total_loss_percent": "5", "daily_loss_kind": "PERCENT", "daily_loss_percent": "2"})
        self.assertEqual((daily["daily_loss_percent"], daily["total_loss_percent"]), ("50", "0"))

    def test_every_path_of_small_challenges(self):
        random_ = random.Random(20260107)
        for _ in range(250):
            days, trades = random_.choice([(1, 8), (2, 4), (3, 3), (4, 2), (8, 1)])
            c = ChallengeV1(random_.randint(1, 9), random_.randint(1, 9), random_.randint(1, 30), random_.randint(1, 30),
                            random_.choice(LOSS_LIMIT_KINDS), random_.choice([None, random_.randint(1, 20)]), trades, days)
            rates = [Decimal(random_.randint(0, 100)) / 100 for _ in range(2)]
            for rate, outcome in zip(rates, challenge_outcomes_v1(c, rates), strict=True):
                expected = dict.fromkeys(("target", "total", "daily", "open"), Fraction(0))
                for path in itertools.product((True, False), repeat=days * trades):
                    won = sum(path)
                    expected[follow(c, path)] += Fraction(rate) ** won * (1 - Fraction(rate)) ** (len(path) - won)
                for name, value in (("target", outcome.target), ("total", outcome.total_loss), ("daily", outcome.daily_loss), ("open", outcome.open)):
                    self.assertLess(abs(Fraction(value) - expected[name]), Fraction(1, 10**30), (c, rate, name))
                self.assertLess(abs(sum(outcome.target_by_day) - outcome.target), Decimal("1E-30"))

    def test_certain_results(self):
        self.assertEqual(calculate_challenge_odds({**INPUTS, "win_rate_percent": "100"})["target_reached_percent"], "100")
        never = calculate_challenge_odds({**INPUTS, "win_rate_percent": "0"})
        self.assertEqual((never["total_loss_percent"], never["half_of_targets_by_day"]), ("100", None))
        self.assertEqual([row["win_rate_percent"] for row in never["win_rates"]], ["0", "5", "10"])

    def test_every_missing_number_is_asked_for(self):
        with self.assertRaises(ChallengeOddsRefused) as caught:
            calculate_challenge_odds({})
        self.assertEqual({reason.code for reason in caught.exception.reasons}, {"missing_input"})
        self.assertEqual({reason.field for reason in caught.exception.reasons}, set(INPUTS))
        self.assertEqual(self.codes(daily_loss_kind="PERCENT"), [("missing_input", "daily_loss_percent")])

    def test_refusals(self):
        self.assertEqual(self.codes(total_loss_kind="OTHER"), [("unknown_choice", "total_loss_kind")])
        self.assertEqual(self.codes(days="1.5"), [("not_a_count", "days")])
        self.assertEqual(self.codes(days="366", trades_per_day="21"), [("not_a_count", "days"), ("not_a_count", "trades_per_day")])
        self.assertEqual(self.codes(win_rate_percent="101"), [("percent_out_of_range", "win_rate_percent")])
        self.assertEqual(self.codes(loss_percent="0", gain_percent="-1"), [("must_be_positive", "gain_percent"), ("must_be_positive", "loss_percent")])

    def test_the_largest_request_ends_soon(self):
        started = time.perf_counter()
        self.assertEqual(self.codes(target_percent="50", total_loss_percent="50", total_loss_kind="TRAILING_TRADE", days="365", trades_per_day="20",
                                    gain_percent="0.13", loss_percent="0.1", daily_loss_kind="PERCENT", daily_loss_percent="1"), [("too_many_steps", None)])
        self.assertLess(time.perf_counter() - started, 20)


class ChallengeOddsApiTests(unittest.TestCase):
    TOKEN, URL = "unit-test-token", "/challenge-odds/calculate"  # pragma: allowlist secret

    def setUp(self):
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(self.TOKEN, role=OperatorRole.VIEWER),
                        InMemoryRateLimiter(max_requests=1000))
        self.client = TestClient(app, headers={"Authorization": f"Bearer {self.TOKEN}"})

    def test_calculates_for_a_reader_only_when_signed_in(self):
        self.assertEqual(self.client.post(self.URL, json=INPUTS).json(), calculate_challenge_odds(INPUTS))
        self.assertEqual(self.client.post(self.URL, json=INPUTS, headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_refuses_numbers_that_are_not_text_and_names_every_reason(self):
        for change in ({"days": 2}, {"gain_percent": 1.0}, {"extra": "1"}):
            self.assertEqual(self.client.post(self.URL, json={**INPUTS, **change}).status_code, 422)
        detail = self.client.post(self.URL, json={}).json()["detail"]
        self.assertEqual((detail["code"], len(detail["reasons"])), ("CHALLENGE_ODDS_REFUSED", len(INPUTS)))


if __name__ == "__main__":
    unittest.main()
