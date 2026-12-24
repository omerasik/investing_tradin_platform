"""Phase 3A-1 prop firm rulebook: explicit rules, DST-correct resets, fail-closed evaluation (offline).

Every rulebook here is a FICTIONAL fixture. Its numbers are test values chosen for
arithmetic convenience; they are not any real firm's rules and not owner risk policy.
"""

from __future__ import annotations

import dataclasses
import importlib.resources
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import zoneinfo
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from trade_platform import prop_firm_rulebook_v1 as module
from trade_platform.opportunity_review_v1 import assert_no_forbidden_keys_v1
from trade_platform.prop_firm_rulebook_v1 import (
    NOT_IN_RULEBOOK,
    AccountSnapshotV1,
    AccountTimelineV1,
    DailyLossRuleV1,
    DailyReferenceV1,
    DrawdownKindV1,
    DrawdownLockV1,
    DrawdownRuleV1,
    EvaluationStatusV1,
    LimitComparisonV1,
    MoneyBasisV1,
    ProfitTargetRuleV1,
    ProgressStateV1,
    PropFirmRulebookError,
    PropFirmRulebookV1,
    RestrictionEffectV1,
    RestrictionWindowV1,
    RulebookSourceKindV1,
    RulebookSourceV1,
    RulebookStatusV1,
    RuleOutcomeV1,
    SnapshotKindV1,
    WindowKindV1,
    evaluate_prop_rules_v1,
    load_zone_v1,
    local_wall_time_to_utc_v1,
)

ROOT = Path(__file__).resolve().parents[1]
D = Decimal
FICTIONAL = RulebookSourceV1(RulebookSourceKindV1.FICTIONAL_FIXTURE)
NEW_YORK = "America/New_York"

#: FICTIONAL test values only (see the module docstring of this test file).
RULES: dict[str, object] = {
    "currency": "USD",
    "initial_balance": D("10000.00"),
    "money_quantum": D("0.01"),
    "time_zone": NEW_YORK,
    "daily_reset_local_time": time(17, 0),
    "limit_comparison": LimitComparisonV1.BREACH_AT_OR_BELOW_FLOOR,
    "daily_loss": DailyLossRuleV1(D("500"), DailyReferenceV1.START_OF_DAY_BALANCE, MoneyBasisV1.EQUITY),
    "maximum_drawdown": DrawdownRuleV1(DrawdownKindV1.STATIC, D("1000"), MoneyBasisV1.EQUITY,
                                       MoneyBasisV1.EQUITY, DrawdownLockV1.NO_LOCK),
    "profit_target": ProfitTargetRuleV1(D("800"), MoneyBasisV1.BALANCE),
    "minimum_trading_days": 2,
    "allowed_instruments": ("FICT-A", "FICT-B"),
    "maximum_leverage": D("5"),
    "news_event_restriction": RestrictionEffectV1.NO_FILLS_IN_WINDOW,
    "weekend_restriction": RestrictionEffectV1.NO_OPEN_POSITIONS_IN_WINDOW,
}
ALL_WINDOWS = frozenset(WindowKindV1)


def rulebook(**overrides: object) -> PropFirmRulebookV1:
    return PropFirmRulebookV1("FICTIONAL Example Prop", "fixture-program", "fixture-1", FICTIONAL,
                              {**RULES, **overrides})


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def start(when: str = "2026-03-02T15:00:00Z") -> AccountSnapshotV1:
    return AccountSnapshotV1(at(when), SnapshotKindV1.START, D("10000.00"), D("10000.00"), D("0"), 0)


def snap(when: str, kind: SnapshotKindV1, balance: str, equity: str | None = None, *, exposure: str = "0",
         positions: int = 0, instrument: str | None = None) -> AccountSnapshotV1:
    if kind is SnapshotKindV1.FILL and instrument is None:
        instrument = "FICT-A"
    return AccountSnapshotV1(at(when), kind, D(balance), D(balance if equity is None else equity), D(exposure),
                             positions, instrument)


def fill(when: str, balance: str, equity: str | None = None, **kwargs: object) -> AccountSnapshotV1:
    return snap(when, SnapshotKindV1.FILL, balance, equity, **kwargs)  # type: ignore[arg-type]


def mark(when: str, balance: str, equity: str, **kwargs: object) -> AccountSnapshotV1:
    return snap(when, SnapshotKindV1.MARK, balance, equity, **kwargs)  # type: ignore[arg-type]


def timeline(*snapshots: AccountSnapshotV1, complete: bool = True, windows: tuple[RestrictionWindowV1, ...] = (),
             windows_complete: frozenset[WindowKindV1] = ALL_WINDOWS) -> AccountTimelineV1:
    return AccountTimelineV1("fixture-account", "USD", snapshots, complete, windows, windows_complete)


def evaluate(book: PropFirmRulebookV1, line: AccountTimelineV1, as_of: str = "2026-12-01T00:00:00Z"):
    return evaluate_prop_rules_v1(book, line, as_of=at(as_of))


class RulebookContractTests(unittest.TestCase):
    def test_content_addressed_and_trailing_zeros_do_not_change_identity(self) -> None:
        first, second = rulebook(), rulebook(initial_balance=D("10000.0"))
        self.assertEqual(first.content_hash, rulebook().content_hash)
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertNotEqual(first.content_hash, rulebook(maximum_leverage=D("4")).content_hash)
        self.assertEqual(first.status, RulebookStatusV1.CONFIGURED)
        self.assertTrue(first.payload()["fictional"])
        self.assertEqual(first.payload()["rules"]["daily_reset_local_time"], "17:00")

    def test_a_missing_value_is_never_defaulted(self) -> None:
        book = rulebook(daily_loss=None, time_zone=None)
        self.assertEqual(book.status, RulebookStatusV1.UNCONFIGURED)
        self.assertEqual(book.missing, ("MISSING_OWNER_PROP_TIME_ZONE", "MISSING_OWNER_PROP_DAILY_LOSS"))
        absent = {key: value for key, value in RULES.items() if key != "weekend_restriction"}
        self.assertIn("MISSING_OWNER_PROP_WEEKEND_RESTRICTION",
                      PropFirmRulebookV1("FICTIONAL X", "p", "v", FICTIONAL, absent).missing)

    def test_unconfigured_rulebook_evaluates_nothing(self) -> None:
        result = evaluate(rulebook(daily_loss=None), timeline(start()))
        self.assertEqual(result.status, EvaluationStatusV1.UNRESOLVED)
        self.assertEqual(result.reasons, ("MISSING_OWNER_PROP_DAILY_LOSS",))
        self.assertTrue(all(item.outcome is RuleOutcomeV1.UNRESOLVED for item in result.rules))
        self.assertTrue(all(item.state is ProgressStateV1.UNRESOLVED for item in result.progress))

    def test_not_in_rulebook_is_explicit_and_limited_to_optional_rules(self) -> None:
        result = evaluate(rulebook(daily_loss=NOT_IN_RULEBOOK), timeline(start()))
        self.assertEqual(result.rule("daily_loss").outcome, RuleOutcomeV1.NOT_IN_RULEBOOK)
        for name in ("time_zone", "initial_balance", "limit_comparison", "currency"):
            with self.assertRaisesRegex(PropFirmRulebookError, f"{name}_cannot_be_not_in_rulebook"):
                rulebook(**{name: NOT_IN_RULEBOOK})

    def test_values_are_validated(self) -> None:
        cases = {
            "unknown_rule_field:bogus": {"bogus": 1},
            "time_zone_unknown_in_tzdata": {"time_zone": "Mars/Olympus"},
            "time_zone_must_be_an_iana_key": {"time_zone": "../etc/passwd"},
            "money_quantum_must_be_a_power_of_ten": {"money_quantum": D("0.05")},
            "initial_balance_not_on_money_quantum": {"initial_balance": D("10000.001")},
            "minimum_trading_days_must_be_positive": {"minimum_trading_days": 0},
            "minimum_trading_days_type": {"minimum_trading_days": True},
            "allowed_instruments_must_be_nonempty_and_distinct": {"allowed_instruments": ("A", "A")},
            "maximum_leverage_must_be_a_positive_decimal": {"maximum_leverage": D("0")},
            "daily_reset_local_time_must_be_naive_whole_minutes": {"daily_reset_local_time": time(17, 0, 30)},
            "currency_must_be_an_upper_case_code": {"currency": "usd"},
            "daily_loss_type": {"daily_loss": D("500")},
        }
        for code, override in cases.items():
            with self.subTest(code=code), self.assertRaisesRegex(PropFirmRulebookError, code):
                rulebook(**override)
        with self.assertRaisesRegex(PropFirmRulebookError, "static_drawdown_cannot_lock"):
            DrawdownRuleV1(DrawdownKindV1.STATIC, D("1"), MoneyBasisV1.EQUITY, MoneyBasisV1.EQUITY,
                           DrawdownLockV1.LOCK_AT_INITIAL_BALANCE)
        with self.assertRaisesRegex(PropFirmRulebookError, "daily_loss_amount_must_be_a_positive_decimal"):
            DailyLossRuleV1(D("-1"), DailyReferenceV1.START_OF_DAY_BALANCE, MoneyBasisV1.EQUITY)

    def test_real_values_need_a_published_document_and_the_owner_selection(self) -> None:
        with self.assertRaisesRegex(PropFirmRulebookError, "fictional_source_and_firm_name_prefix_must_agree"):
            PropFirmRulebookV1("Some Firm", "p", "v", FICTIONAL, RULES)
        with self.assertRaisesRegex(PropFirmRulebookError, "published_source_needs_an_https_document_url"):
            RulebookSourceV1(RulebookSourceKindV1.FIRM_PUBLISHED_DOCUMENT)
        with self.assertRaisesRegex(PropFirmRulebookError, "published_source_needs_retrieved_on_and_selected_on"):
            RulebookSourceV1(RulebookSourceKindV1.FIRM_PUBLISHED_DOCUMENT, "https://example.invalid/rules",
                             "doc-1", None, "owner", None)
        with self.assertRaisesRegex(PropFirmRulebookError, "fictional_source_must_not_cite_a_document"):
            RulebookSourceV1(RulebookSourceKindV1.FICTIONAL_FIXTURE, document_url="https://example.invalid")
        published = RulebookSourceV1(RulebookSourceKindV1.FIRM_PUBLISHED_DOCUMENT, "https://example.invalid/rules",
                                     "doc-1", date(2026, 12, 1), "owner", date(2026, 12, 2))
        with self.assertRaisesRegex(PropFirmRulebookError, "fictional_source_and_firm_name_prefix_must_agree"):
            PropFirmRulebookV1("FICTIONAL X", "p", "v", published, RULES)


class TimeTests(unittest.TestCase):
    def test_zones_come_from_the_pinned_tzdata_package_not_the_host(self) -> None:
        # A host zone directory whose "America/New_York" is really UTC must not be used.
        with tempfile.TemporaryDirectory() as host:
            target = Path(host, "America", "New_York")
            target.parent.mkdir()
            target.write_bytes(importlib.resources.files("tzdata.zoneinfo").joinpath("UTC").read_bytes())
            zoneinfo.reset_tzpath(to=[host])
            try:
                self.assertEqual(zoneinfo.ZoneInfo.no_cache(NEW_YORK).utcoffset(datetime(2026, 1, 5)), timedelta(0))
                zone = load_zone_v1(NEW_YORK)
            finally:
                zoneinfo.reset_tzpath()
        self.assertEqual(str(zone), NEW_YORK)
        self.assertEqual(zone.utcoffset(datetime(2026, 1, 5)), timedelta(hours=-5))
        self.assertRegex(module.tzdata_version_v1(), r"^\d{4}\.\d+$")

    def test_reset_instant_follows_daylight_saving(self) -> None:
        zone = load_zone_v1(NEW_YORK)
        self.assertEqual(local_wall_time_to_utc_v1(date(2026, 3, 6), time(17), zone), at("2026-03-06T22:00:00Z"))
        self.assertEqual(local_wall_time_to_utc_v1(date(2026, 3, 9), time(17), zone), at("2026-03-09T21:00:00Z"))
        self.assertEqual(local_wall_time_to_utc_v1(date(2026, 10, 30), time(17), zone), at("2026-10-30T21:00:00Z"))
        self.assertEqual(local_wall_time_to_utc_v1(date(2026, 11, 2), time(17), zone), at("2026-11-02T22:00:00Z"))

    def test_nonexistent_and_ambiguous_wall_times_are_not_guessed(self) -> None:
        zone = load_zone_v1(NEW_YORK)
        self.assertIsNone(local_wall_time_to_utc_v1(date(2026, 3, 8), time(2, 30), zone))
        self.assertIsNone(local_wall_time_to_utc_v1(date(2026, 11, 1), time(1, 30), zone))
        book = rulebook(daily_reset_local_time=time(2, 30))
        result = evaluate(book, timeline(start("2026-03-06T15:00:00Z"), fill("2026-03-08T16:00:00Z", "9990.00")))
        self.assertEqual(result.status, EvaluationStatusV1.UNRESOLVED)
        self.assertIn("DAILY_RESET_WALL_TIME_NONEXISTENT_OR_AMBIGUOUS", result.reasons)
        self.assertEqual(result.rule("daily_loss").outcome, RuleOutcomeV1.UNRESOLVED)
        self.assertEqual(result.progress_item("minimum_trading_days").state, ProgressStateV1.UNRESOLVED)

    def test_spring_forward_day_boundary_is_at_the_new_utc_offset(self) -> None:
        # Reset 17:00 New York is 21:00Z on 2026-03-09 (EDT). A loss at 21:30Z is a new trading day.
        line = timeline(start("2026-03-06T15:00:00Z"), fill("2026-03-09T20:30:00Z", "9600.00"),
                        fill("2026-03-09T21:30:00Z", "9200.00"))
        result = evaluate(rulebook(), line)
        self.assertEqual(result.rule("daily_loss").outcome, RuleOutcomeV1.NO_BREACH_OBSERVED)

    def test_fall_back_day_boundary_is_at_the_new_utc_offset(self) -> None:
        # Reset 17:00 New York is 22:00Z on 2026-11-02 (EST). A loss at 21:30Z is the same trading day.
        line = timeline(start("2026-10-30T15:00:00Z"), fill("2026-11-02T20:30:00Z", "9600.00"),
                        fill("2026-11-02T21:30:00Z", "9200.00"))
        result = evaluate(rulebook(), line)
        daily = result.rule("daily_loss")
        self.assertEqual(daily.outcome, RuleOutcomeV1.BREACH)
        self.assertEqual(daily.breach_observed_at, at("2026-11-02T21:30:00Z"))
        self.assertEqual(daily.limit, D("9500.00"))


class LimitTests(unittest.TestCase):
    def test_breach_exactly_at_the_floor_follows_the_stated_comparison(self) -> None:
        line = timeline(start(), mark("2026-03-02T16:00:00Z", "10000.00", "9500.00", exposure="1000", positions=1))
        self.assertEqual(evaluate(rulebook(), line).rule("daily_loss").outcome, RuleOutcomeV1.BREACH)
        below = rulebook(limit_comparison=LimitComparisonV1.BREACH_BELOW_FLOOR)
        self.assertEqual(evaluate(below, line).rule("daily_loss").outcome, RuleOutcomeV1.NO_BREACH_OBSERVED)
        one_quantum = timeline(start(), mark("2026-03-02T16:00:00Z", "10000.00", "9499.99", exposure="1000",
                                             positions=1))
        self.assertEqual(evaluate(below, one_quantum).rule("daily_loss").outcome, RuleOutcomeV1.BREACH)

    def test_a_gap_through_the_limit_is_bounded_by_the_previous_snapshot(self) -> None:
        line = timeline(start(), mark("2026-03-02T16:00:00Z", "10000.00", "9800.00", exposure="900", positions=1),
                        mark("2026-03-02T16:05:00Z", "10000.00", "9300.00", exposure="900", positions=1))
        daily = evaluate(rulebook(), line).rule("daily_loss")
        self.assertEqual((daily.breach_after, daily.breach_observed_at),
                         (at("2026-03-02T16:00:00Z"), at("2026-03-02T16:05:00Z")))
        self.assertEqual((daily.observed, daily.limit), (D("9300.00"), D("9500.00")))

    def test_a_funding_debit_can_breach(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "9600.00", exposure="900", positions=1),
                        snap("2026-03-02T16:30:00Z", SnapshotKindV1.FUNDING, "9500.00", exposure="900", positions=1))
        daily = evaluate(rulebook(), line).rule("daily_loss")
        self.assertEqual(daily.outcome, RuleOutcomeV1.BREACH)
        self.assertEqual(daily.breach_observed_at, at("2026-03-02T16:30:00Z"))

    def test_daily_reference_resets_each_trading_day_from_the_balance(self) -> None:
        # Day 1 closes at 9700 (realized). Day 2 floor is 9200, so 9250 equity is no breach.
        line = timeline(start(), fill("2026-03-02T18:00:00Z", "9700.00"),
                        mark("2026-03-03T15:00:00Z", "9700.00", "9250.00", exposure="900", positions=1))
        self.assertEqual(evaluate(rulebook(), line).rule("daily_loss").outcome, RuleOutcomeV1.NO_BREACH_OBSERVED)

    def test_equity_based_daily_reference_needs_equity_at_the_reset(self) -> None:
        book = rulebook(daily_loss=DailyLossRuleV1(D("500"), DailyReferenceV1.START_OF_DAY_MAX_BALANCE_EQUITY,
                                                   MoneyBasisV1.EQUITY))
        unobserved = timeline(start(), mark("2026-03-03T15:00:00Z", "10000.00", "9900.00", exposure="900",
                                            positions=1))
        daily = evaluate(book, unobserved).rule("daily_loss")
        self.assertEqual(daily.outcome, RuleOutcomeV1.UNRESOLVED)
        self.assertIn("EQUITY_AT_DAILY_RESET_NOT_OBSERVED", daily.reasons)
        # A mark exactly at the 22:00Z reset: reference is max(10000, 10400) = 10400, floor 9900.
        observed = timeline(start(), mark("2026-03-02T22:00:00Z", "10000.00", "10400.00", exposure="900",
                                          positions=1),
                            mark("2026-03-03T15:00:00Z", "10000.00", "9900.00", exposure="900", positions=1))
        daily = evaluate(book, observed).rule("daily_loss")
        self.assertEqual((daily.outcome, daily.limit), (RuleOutcomeV1.BREACH, D("9900.00")))

    def test_static_drawdown(self) -> None:
        line = timeline(start(), fill("2026-03-02T18:00:00Z", "9600.00"), fill("2026-03-03T18:00:00Z", "9200.00"),
                        fill("2026-03-04T18:00:00Z", "9000.00"))
        drawdown = evaluate(rulebook(), line).rule("maximum_drawdown")
        self.assertEqual((drawdown.outcome, drawdown.limit), (RuleOutcomeV1.BREACH, D("9000.00")))
        self.assertEqual(drawdown.breach_observed_at, at("2026-03-04T18:00:00Z"))

    def test_trailing_intraday_drawdown_and_its_lock(self) -> None:
        trailing = DrawdownRuleV1(DrawdownKindV1.TRAILING_INTRADAY, D("1000"), MoneyBasisV1.EQUITY,
                                  MoneyBasisV1.EQUITY, DrawdownLockV1.NO_LOCK)
        locked = dataclasses.replace(trailing, lock=DrawdownLockV1.LOCK_AT_INITIAL_BALANCE)
        line = timeline(start(), mark("2026-03-02T16:00:00Z", "10000.00", "11500.00", exposure="900", positions=1),
                        mark("2026-03-03T16:00:00Z", "10000.00", "10400.00", exposure="900", positions=1))
        unlocked = evaluate(rulebook(maximum_drawdown=trailing, daily_loss=NOT_IN_RULEBOOK), line)
        self.assertEqual(unlocked.rule("maximum_drawdown").limit, D("10500.00"))
        self.assertEqual(unlocked.rule("maximum_drawdown").outcome, RuleOutcomeV1.BREACH)
        with_lock = evaluate(rulebook(maximum_drawdown=locked, daily_loss=NOT_IN_RULEBOOK), line)
        self.assertEqual(with_lock.rule("maximum_drawdown").outcome, RuleOutcomeV1.NO_BREACH_OBSERVED)

    def test_trailing_end_of_day_moves_only_at_the_reset(self) -> None:
        eod = DrawdownRuleV1(DrawdownKindV1.TRAILING_END_OF_DAY, D("1000"), MoneyBasisV1.EQUITY,
                             MoneyBasisV1.EQUITY, DrawdownLockV1.NO_LOCK)
        book = rulebook(maximum_drawdown=eod, daily_loss=NOT_IN_RULEBOOK)
        # Intraday spike to 11000 and fall to 9100 on the start day: the end-of-day peak is still 10000.
        same_day = timeline(start(), mark("2026-03-02T16:00:00Z", "10000.00", "11000.00", exposure="900",
                                          positions=1),
                            mark("2026-03-02T17:00:00Z", "10000.00", "9100.00", exposure="900", positions=1))
        self.assertEqual(evaluate(book, same_day).rule("maximum_drawdown").outcome, RuleOutcomeV1.NO_BREACH_OBSERVED)
        # Equity at the 22:00Z reset is 10800, so the next day's floor is 9800.
        next_day = timeline(start(), mark("2026-03-02T22:00:00Z", "10000.00", "10800.00", exposure="900",
                                          positions=1),
                            mark("2026-03-03T15:00:00Z", "10000.00", "9800.00", exposure="900", positions=1))
        result = evaluate(book, next_day).rule("maximum_drawdown")
        self.assertEqual((result.outcome, result.limit), (RuleOutcomeV1.BREACH, D("9800.00")))
        unobserved = timeline(start(), mark("2026-03-03T15:00:00Z", "10000.00", "9950.00", exposure="900",
                                            positions=1))
        result = evaluate(book, unobserved).rule("maximum_drawdown")
        self.assertEqual(result.outcome, RuleOutcomeV1.UNRESOLVED)
        self.assertIn("EQUITY_AT_DAILY_RESET_NOT_OBSERVED", result.reasons)


class EvidenceStateTests(unittest.TestCase):
    def test_equal_timestamps_are_unresolved_never_reordered(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "9900.00", exposure="900", positions=1),
                        snap("2026-03-02T16:00:00Z", SnapshotKindV1.FUNDING, "9890.00", exposure="900", positions=1))
        result = evaluate(rulebook(), line)
        self.assertEqual(result.status, EvaluationStatusV1.UNRESOLVED)
        self.assertIn("EQUAL_TIMESTAMP_ORDERING_UNRESOLVED", result.reasons)
        self.assertIn("EQUAL_TIMESTAMP_ORDERING_UNRESOLVED", result.rule("daily_loss").reasons)

    def test_an_incomplete_timeline_never_reports_no_breach_but_still_reports_a_breach(self) -> None:
        quiet = evaluate(rulebook(), timeline(start(), fill("2026-03-02T16:00:00Z", "9990.00"), complete=False))
        self.assertEqual(quiet.status, EvaluationStatusV1.UNRESOLVED)
        self.assertEqual(quiet.rule("maximum_drawdown").reasons, ("TIMELINE_NOT_DECLARED_COMPLETE",))
        breached = evaluate(rulebook(), timeline(start(), fill("2026-03-02T16:00:00Z", "9400.00"), complete=False))
        self.assertEqual(breached.status, EvaluationStatusV1.BREACH)
        self.assertEqual(breached.rule("daily_loss").outcome, RuleOutcomeV1.BREACH)

    def test_clean_complete_timeline(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "10000.00", exposure="5000", positions=1),
                        fill("2026-03-02T19:00:00Z", "10300.00"), fill("2026-03-03T16:00:00Z", "10300.00",
                                                                        exposure="5000", positions=1),
                        fill("2026-03-03T18:00:00Z", "10850.00"))
        result = evaluate(rulebook(), line)
        self.assertEqual(result.status, EvaluationStatusV1.NO_BREACH_OBSERVED)
        target = result.progress_item("profit_target")
        self.assertEqual((target.state, target.observed, target.reached_at),
                         (ProgressStateV1.REACHED, "850", at("2026-03-03T18:00:00Z")))
        days = result.progress_item("minimum_trading_days")
        self.assertEqual((days.state, days.observed), (ProgressStateV1.REACHED, "2"))
        self.assertNotIn("PASS", str(result.payload()))

    def test_trading_days_follow_the_firm_reset_not_the_calendar_date(self) -> None:
        # 23:00Z and 01:00Z next calendar day are both before the 17:00 New York reset: one trading day.
        line = timeline(start(), fill("2026-03-02T23:00:00Z", "10000.00", exposure="900", positions=1),
                        fill("2026-03-03T01:00:00Z", "10010.00"))
        days = evaluate(rulebook(), line).progress_item("minimum_trading_days")
        self.assertEqual((days.state, days.observed), (ProgressStateV1.NOT_REACHED, "1"))

    def test_target_reached_after_a_breach_is_flagged(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "9400.00"), fill("2026-03-05T16:00:00Z", "10900.00"))
        target = evaluate(rulebook(), line).progress_item("profit_target")
        self.assertEqual(target.state, ProgressStateV1.REACHED)
        self.assertEqual(target.reasons, ("RULE_BREACHED_BEFORE_OR_AT_TARGET",))


class RestrictionTests(unittest.TestCase):
    def test_fill_in_an_instrument_outside_the_rulebook(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "10000.00", instrument="FICT-C", exposure="900",
                                      positions=1))
        rule = evaluate(rulebook(), line).rule("allowed_instruments")
        self.assertEqual((rule.outcome, rule.reasons), (RuleOutcomeV1.BREACH, ("FILL_IN_INSTRUMENT_NOT_ALLOWED",)))

    def test_leverage(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "10000.00", exposure="50000.00", positions=1))
        self.assertEqual(evaluate(rulebook(), line).rule("maximum_leverage").outcome,
                         RuleOutcomeV1.NO_BREACH_OBSERVED)
        over = timeline(start(), fill("2026-03-02T16:00:00Z", "10000.00", exposure="50000.01", positions=1))
        self.assertEqual(evaluate(rulebook(), over).rule("maximum_leverage").outcome, RuleOutcomeV1.BREACH)
        wiped = timeline(start(), mark("2026-03-02T16:00:00Z", "10000.00", "0", exposure="10.00", positions=1))
        rule = evaluate(rulebook(), wiped).rule("maximum_leverage")
        self.assertEqual(rule.reasons, ("EQUITY_NOT_POSITIVE_WITH_OPEN_EXPOSURE",))

    def test_news_window_forbids_fills(self) -> None:
        window = RestrictionWindowV1(WindowKindV1.NEWS_EVENT, at("2026-03-02T17:58:00Z"), at("2026-03-02T18:02:00Z"),
                                     "fixture-calendar:1")
        line = timeline(start(), fill("2026-03-02T18:00:00Z", "10000.00", exposure="900", positions=1),
                        windows=(window,))
        rule = evaluate(rulebook(), line).rule("news_event_restriction")
        self.assertEqual((rule.outcome, rule.breach_observed_at), (RuleOutcomeV1.BREACH, at("2026-03-02T18:00:00Z")))
        outside = timeline(start(), fill("2026-03-02T18:02:00Z", "10000.00", exposure="900", positions=1),
                           windows=(window,))
        self.assertEqual(evaluate(rulebook(), outside).rule("news_event_restriction").outcome,
                         RuleOutcomeV1.NO_BREACH_OBSERVED)

    def test_weekend_holding_uses_the_position_in_force_at_window_start(self) -> None:
        weekend = RestrictionWindowV1(WindowKindV1.WEEKEND, at("2026-03-06T22:00:00Z"), at("2026-03-08T22:00:00Z"),
                                      "fixture-calendar:weekend")
        held = timeline(start(), fill("2026-03-06T20:00:00Z", "10000.00", exposure="900", positions=1),
                        fill("2026-03-09T15:00:00Z", "10010.00"), windows=(weekend,))
        rule = evaluate(rulebook(), held).rule("weekend_restriction")
        self.assertEqual((rule.outcome, rule.breach_observed_at), (RuleOutcomeV1.BREACH, at("2026-03-06T22:00:00Z")))
        flat = timeline(start(), fill("2026-03-06T20:00:00Z", "10000.00", exposure="900", positions=1),
                        fill("2026-03-06T21:59:00Z", "10010.00"), windows=(weekend,))
        self.assertEqual(evaluate(rulebook(), flat).rule("weekend_restriction").outcome,
                         RuleOutcomeV1.NO_BREACH_OBSERVED)

    def test_undeclared_window_coverage_is_unresolved(self) -> None:
        line = timeline(start(), windows_complete=frozenset({WindowKindV1.WEEKEND}))
        rule = evaluate(rulebook(), line).rule("news_event_restriction")
        self.assertEqual((rule.outcome, rule.reasons),
                         (RuleOutcomeV1.UNRESOLVED, ("RESTRICTION_WINDOWS_NOT_DECLARED_COMPLETE",)))


class BestDayTests(unittest.TestCase):
    def test_a_rulebook_that_does_not_state_it_keeps_its_identity(self) -> None:
        # Written before the rule existed: saved rulebooks must stay what they were.
        self.assertEqual(rulebook().content_hash, "8b670add0ecd9dfe88309b7eddcb98d27cb4f3c12801c9732339546e3736fd51")  # pragma: allowlist secret
        self.assertEqual(rulebook(best_day_share_percent=None).content_hash, rulebook().content_hash)
        self.assertEqual(len({rulebook(best_day_share_percent=value).content_hash for value in (None, "NOT_IN_RULEBOOK", D(50), D(30))}), 4)
        self.assertEqual(rulebook(best_day_share_percent=D("50.0")).payload()["rules"]["best_day_share_percent"], "50")

    def test_wrong_values_are_refused_and_the_evaluator_says_that_it_does_not_judge_it(self) -> None:
        for value, code in ((50, "_type"), (D(0), ""), (D(101), "_above_100")):
            with self.subTest(value=value), self.assertRaisesRegex(PropFirmRulebookError, f"best_day_share_percent{code}"):
                rulebook(best_day_share_percent=value)
        item = evaluate(rulebook(best_day_share_percent=D(50)), timeline(start())).progress_item("best_day_share_percent")
        self.assertEqual((item.state, item.reasons), (ProgressStateV1.UNRESOLVED, ("BEST_DAY_SHARE_NOT_EVALUATED",)))


class InputSafetyTests(unittest.TestCase):
    def test_look_ahead_and_malformed_inputs_are_refused(self) -> None:
        with self.assertRaisesRegex(PropFirmRulebookError, "snapshot_after_as_of_look_ahead"):
            evaluate(rulebook(), timeline(start(), fill("2026-03-02T16:00:00Z", "10000.00")),
                     as_of="2026-03-02T15:30:00Z")
        cases = {
            "snapshot_balance_not_on_money_quantum": timeline(start(), fill("2026-03-02T16:00:00Z", "9999.999")),
            "start_snapshot_must_equal_the_initial_balance": timeline(
                AccountSnapshotV1(at("2026-03-02T15:00:00Z"), SnapshotKindV1.START, D("9000"), D("9000"), D("0"), 0)),
        }
        for code, line in cases.items():
            with self.subTest(code=code), self.assertRaisesRegex(PropFirmRulebookError, code):
                evaluate(rulebook(), line)
        with self.assertRaisesRegex(PropFirmRulebookError, "timeline_currency_differs_from_rulebook"):
            evaluate(rulebook(), AccountTimelineV1("a", "EUR", (start(),), True))
        with self.assertRaisesRegex(PropFirmRulebookError, "timeline_must_begin_with_its_start_snapshot"):
            timeline(fill("2026-03-02T16:00:00Z", "10000.00"))
        with self.assertRaisesRegex(PropFirmRulebookError, "timeline_snapshots_must_be_in_time_order"):
            timeline(start(), fill("2026-03-02T16:00:00Z", "1.00"), fill("2026-03-02T15:30:00Z", "1.00"))
        with self.assertRaisesRegex(PropFirmRulebookError, "snapshot_at_must_be_timezone_aware"):
            AccountSnapshotV1(datetime(2026, 3, 2), SnapshotKindV1.MARK, D("1"), D("1"), D("0"), 0)
        with self.assertRaisesRegex(PropFirmRulebookError, "snapshot_instrument_only_and_always_on_a_fill"):
            AccountSnapshotV1(at("2026-03-02T16:00:00Z"), SnapshotKindV1.FILL, D("1"), D("1"), D("0"), 0)

    def test_deterministic_identity_bound_to_the_tzdata_version(self) -> None:
        line = timeline(start(), fill("2026-03-02T16:00:00Z", "9990.00"))
        first, second = evaluate(rulebook(), line), evaluate(rulebook(), line)
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertEqual(first.evaluation_id, second.evaluation_id)
        self.assertEqual(first.identity()["tzdata_version"], module.tzdata_version_v1())
        with mock.patch.object(module, "tzdata_version_v1", return_value="1999.1"):
            self.assertNotEqual(evaluate(rulebook(), line).content_hash, first.content_hash)

    def test_output_has_no_order_size_rank_or_ready_key(self) -> None:
        payload = evaluate(rulebook(), timeline(start(), fill("2026-03-02T16:00:00Z", "9990.00"))).payload()
        assert_no_forbidden_keys_v1(payload)
        self.assertTrue(payload["fictional"])

    def test_evaluation_opens_no_socket(self) -> None:
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network")):
            evaluate(rulebook(), timeline(start(), fill("2026-03-02T16:00:00Z", "9990.00")))

    def test_module_is_import_light(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        code = ("import sys, trade_platform.prop_firm_rulebook_v1; "
                "print(sorted(m for m in ('numpy', 'pyarrow', 'psycopg', 'pydantic', 'fastapi') if m in sys.modules))")
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True,
                                timeout=60)
        self.assertEqual(result.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
