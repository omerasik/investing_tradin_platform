"""The uses the engines without a ledger record in the shared register, against a register in a temporary folder."""
import tempfile
import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

from trade_platform import research_registry_uses_v1 as ru
from trade_platform.research_registry_v1 import (
    RegistryError,
    ResearchRegistryV1,
    UseV1,
    record_documented_v1,
)

BEGUN = datetime(2026, 12, 27, tzinfo=UTC)
NOW = datetime(2026, 12, 28, tzinfo=UTC)


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def study(content_hash="a" * 64):
    return SimpleNamespace(content_hash=content_hash, label="trend_ma_cross on BTCUSDT")


def window(first="2027-02-01", last="2027-03-01T00:00:00+00:00", symbol="BTCUSDT", content_hash="b" * 64):
    return SimpleNamespace(identity={"first_utc_day": first}, last_bar_close_at=datetime.fromisoformat(last), symbol=symbol, content_hash=content_hash)


def trial(identity="c" * 64, first=date(2024, 12, 26), last=date(2026, 12, 23)):
    return SimpleNamespace(identity=identity, first=first, last=last)


class UsesTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.registry = ResearchRegistryV1(Path(self.folder.name) / "registry.sqlite", now=BEGUN)

    def tearDown(self):
        self.folder.cleanup()

    def test_a_study_is_a_search_of_its_whole_window_on_the_bybit_instrument(self):
        (one,) = ru.study_uses_v1(study(), window())
        self.assertEqual((one.purpose, one.kind, one.instrument, one.start, one.stop, one.dataset),
                         ("SEARCHED", "strategy-lab-study", "bybit-linear:BTCUSDT", at("2027-02-01"), at("2027-03-01"), "b" * 64))
        ru.register_uses_v1(self.registry, [one], now=NOW)
        # The same economic instrument on Binance can no longer confirm anything over that month ...
        later = UseV1("confirm", "fixed-rule-trial-v1", "binance-um:BTCUSDT", at("2027-02-15"), at("2027-04-01"), "EVALUATED")
        with self.assertRaisesRegex(RegistryError, "time_was_searched"):
            ru.register_uses_v1(self.registry, [later], now=NOW, independent=True)
        # ... and a refused independent use is not recorded.
        self.assertEqual([u["experiment"] for u in self.registry.uses()], ["a" * 64])

    def test_reserved_time_is_refused_and_fetching_it_is_not(self):
        held = ru.study_uses_v1(study(), window(first="2026-12-01", last="2027-01-15T00:00:00+00:00"))
        with self.assertRaisesRegex(RegistryError, "time_is_reserved"):
            ru.register_uses_v1(self.registry, held, now=NOW)
        fetched = ru.acquired_uses_v1("binance-vision-um-history", "data.binance.vision", ["BTCUSDT"], at("2026-08-01"), at("2027-01-01"))
        self.assertEqual(ru.register_uses_v1(self.registry, fetched, now=NOW)[0].standing, "RESERVED")
        self.assertEqual(self.registry.standing("ETHUSDT", at("2027-01-01"), at("2027-02-01")).standing, "UNUSED")  # fetching is no look

    def test_unknown_history_is_never_attested_as_unused(self):
        (old,) = ru.study_uses_v1(study(), window(first="2025-08-20", last="2026-08-18T00:00:00+00:00"))
        found = ru.register_uses_v1(self.registry, [old], now=NOW)[0]
        self.assertEqual((found.standing, found.ordinal, found.level(0.05)), ("UNKNOWN", None, None))
        with self.assertRaisesRegex(RegistryError, "time_history_unknown"):
            ru.register_uses_v1(self.registry, ru.investment_trial_uses_v1(trial(), ["AAPL"]), now=NOW, independent=True)

    def test_a_job_started_again_records_nothing_twice(self):
        uses = ru.tracking_uses_v1("d" * 64, ("BTCUSDT", "ETHUSDT", "SOLUSDT"), date(2027, 1, 1), date(2027, 1, 31))
        first = ru.register_uses_v1(self.registry, uses, now=NOW)
        again = ru.register_uses_v1(self.registry, uses, now=datetime(2027, 2, 1, tzinfo=UTC))
        self.assertEqual(first, again)
        self.assertEqual(len(self.registry.uses()), 3)
        self.assertEqual(ru.tracking_uses_v1("d" * 64, ("BTCUSDT",), date(2027, 1, 1), date(2026, 12, 31)), [])

    def test_a_job_that_stops_halfway_keeps_what_it_recorded_and_reads_nothing(self):
        good = ru.study_uses_v1(study(), window())
        held = ru.study_uses_v1(study("e" * 64), window(first="2026-12-01", last="2027-01-15T00:00:00+00:00", symbol="ETHUSDT"))
        with self.assertRaisesRegex(RegistryError, "time_is_reserved"):
            ru.register_uses_v1(self.registry, [*good, *held], now=NOW)
        self.assertEqual([u["experiment"] for u in self.registry.uses()], ["a" * 64])  # more looks counted, never fewer
        self.assertEqual(ru.register_uses_v1(self.registry, good, now=NOW)[0].standing, "UNUSED")

    def test_an_identity_recorded_differently_is_kept_for_a_person_and_refused(self):
        ru.register_uses_v1(self.registry, ru.study_uses_v1(study(), window()), now=NOW)
        with self.assertRaisesRegex(RegistryError, "use_conflicts_with_the_record"):
            ru.register_uses_v1(self.registry, ru.study_uses_v1(study(), window(content_hash="f" * 64)), now=NOW)
        (conflict,) = self.registry.conflicts()
        self.assertEqual((conflict["existing"]["dataset"], conflict["offered"]["dataset"]), ("b" * 64, "f" * 64))

    def test_the_investment_trial_after_a_change_of_engine_is_a_second_look(self):
        record_documented_v1(self.registry, now=NOW)
        uses = ru.investment_trial_uses_v1(trial(), ["SPY", "AAPL", "AAPL"])
        self.assertEqual([(u.instrument, u.purpose, u.start, u.stop) for u in uses],
                         [("us-equity:AAPL", "EVALUATED", at("2024-12-26"), at("2026-12-24")), ("us-equity:SPY", "EVALUATED", at("2024-12-26"), at("2026-12-24"))])
        # The documented first trial and the reader check used the same days: a new identity cannot claim them.
        with self.assertRaisesRegex(RegistryError, "time_history_unknown"):
            ru.register_uses_v1(self.registry, uses, now=NOW, independent=True)

    def test_followed_strategies_and_the_fixed_rule_see_each_other(self):
        ru.register_uses_v1(self.registry, ru.tracking_uses_v1("d" * 64, ("BTCUSDT",), date(2027, 1, 1), date(2027, 3, 31)), now=NOW)
        (seen,) = ru.register_uses_v1(self.registry, ru.followed_uses_v1("g" * 64, ("BTCUSDT",), at("2027-02-01"), at("2027-03-01")), now=NOW,
                                      independent=True)
        self.assertEqual((seen.standing, seen.ordinal), ("USED", 2))  # tracking is no search, but it is counted


if __name__ == "__main__":
    unittest.main()
