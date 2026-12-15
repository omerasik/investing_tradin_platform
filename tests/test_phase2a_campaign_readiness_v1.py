from __future__ import annotations

import json
import unittest
from datetime import date

from trade_platform import phase2a_campaign_readiness_v1 as readiness
from trade_platform.research_account_fee_evidence_v1 import AccountFeeAssessmentV1
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

AS_OF = date(2026, 12, 14)
DISPLAYED = 51_770_000  # owner-reported Neon console reading (51.77 MB)


def _report(**kwargs):
    return readiness.build_campaign_readiness_v1(as_of=AS_OF, displayed_storage_bytes=DISPLAYED, **kwargs)


class CampaignDefinitionTests(unittest.TestCase):
    def test_development_span_stays_before_the_holdout_with_the_sdk_margin(self) -> None:
        campaign = readiness.campaign_definition_v1()
        self.assertEqual(campaign["development_span"], {"start": "2025-08-20", "end_inclusive": "2026-08-18"})
        self.assertLess(readiness.DEVELOPMENT_END_INCLUSIVE_V1, UNTOUCHED_HOLDOUT_BOUNDARY_V1.date())
        self.assertEqual(campaign["holdout_policy"], "UNTOUCHED_NOT_OPENED_EVALUATED_OR_SUMMARIZED")

    def test_campaign_has_an_independent_benchmark_and_a_null_control(self) -> None:
        roles = {item["role"] for item in readiness.campaign_definition_v1()["benchmarks"]}
        self.assertEqual(roles, {"independent baseline", "null control"})

    def test_campaign_definition_carries_no_numeric_parameter_default(self) -> None:
        text = json.dumps(readiness.campaign_definition_v1())
        for key in ("entry_bars", "exit_bars", "fee", "slippage_bps", "lookback"):
            self.assertNotIn(f'"{key}"', text)


class FeasibilityTests(unittest.TestCase):
    def test_rest_one_minute_database_path_does_not_fit_the_dev_span(self) -> None:
        storage = readiness.storage_feasibility_v1(displayed_storage_bytes=DISPLAYED)
        self.assertEqual(storage["days"], 364)
        per_day = 7_012_352 + 32_768
        self.assertEqual(storage["estimated_bytes"], per_day * 364 * 3)
        self.assertEqual(storage["headroom_bytes"], 400 * 1024 * 1024 - DISPLAYED)
        self.assertEqual(storage["affordable_symbol_days"], (400 * 1024 * 1024 - DISPLAYED) // per_day)
        self.assertFalse(storage["feasible"])

    def test_storage_inputs_are_validated_and_headroom_never_negative(self) -> None:
        with self.assertRaises(readiness.CampaignReadinessError):
            readiness.storage_feasibility_v1(displayed_storage_bytes=-1)
        full = readiness.storage_feasibility_v1(displayed_storage_bytes=10**12)
        self.assertEqual((full["headroom_bytes"], full["affordable_symbol_days"]), (0, 0))

    def test_daily_lookbacks_exceed_the_sdk_exact_window_on_minute_bars(self) -> None:
        windows = readiness.sdk_window_feasibility_v1([20, 10, 55])
        self.assertEqual(windows["sdk_exact_window_bars"], 8192)
        self.assertEqual(windows["max_lookback_days_on_1m_bars"], 5)
        self.assertEqual(windows["lookback_bars_on_1m"], {"10": 14400, "20": 28800, "55": 79200})
        self.assertFalse(windows["feasible_on_1m_bars"])
        self.assertTrue(readiness.sdk_window_feasibility_v1([5])["feasible_on_1m_bars"])
        with self.assertRaises(readiness.CampaignReadinessError):
            readiness.sdk_window_feasibility_v1([])


class ReadinessTests(unittest.TestCase):
    def test_report_is_deterministic_and_content_hashed(self) -> None:
        first, second = _report(), _report()
        self.assertEqual(first, second)
        body = {key: value for key, value in first.items() if key != "content_sha256"}
        self.assertEqual(first["content_sha256"], readiness._sha(body))

    def test_nothing_is_ready_and_every_stage_names_its_blockers(self) -> None:
        report = _report()
        self.assertFalse(report["ready"])
        for stage in report["stages"].values():
            self.assertFalse(stage["ready"])
            self.assertTrue(stage["blockers"])
        t1 = report["stages"][readiness.STAGE_DESCRIPTIVE_T1]["blockers"]
        self.assertIn(readiness.BLOCKER_ROLLING_STORAGE_INFEASIBLE, t1)
        self.assertIn(readiness.BLOCKER_DAILY_BARS_MISSING, t1)
        self.assertIn(readiness.BLOCKER_SCOPED_WRITER, t1)

    def test_costs_block_conditional_and_professional_stages_until_verified(self) -> None:
        report = _report()
        for stage in (readiness.STAGE_CONDITIONAL_T2, readiness.STAGE_PROFESSIONAL_T4):
            blockers = report["stages"][stage]["blockers"]
            self.assertIn(readiness.BLOCKER_FEES_UNVERIFIED, blockers)
            self.assertIn(readiness.BLOCKER_SLIPPAGE_UNAPPROVED, blockers)
            self.assertIn(readiness.BLOCKER_FUNDING_UNMODELLED, blockers)
        self.assertEqual(report["fees"], {"status": "UNAVAILABLE", "owner_approval": "NOT_ASSERTED"})

    def test_a_fee_status_alone_cannot_make_the_campaign_ready(self) -> None:
        report = _report(fee_assessment=AccountFeeAssessmentV1(status="AVAILABLE"))
        self.assertNotIn(readiness.BLOCKER_FEES_UNVERIFIED,
                         report["stages"][readiness.STAGE_CONDITIONAL_T2]["blockers"])
        self.assertFalse(report["ready"])

    def test_archive_source_blockers_are_carried_per_symbol(self) -> None:
        t2 = _report()["stages"][readiness.STAGE_CONDITIONAL_T2]["blockers"]
        for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
            self.assertTrue(any(item.startswith(f"{symbol}:") for item in t2), symbol)
        self.assertIn("BTCUSDT:OR-5_PUBLICATION_LAG_UNSET", t2)
        self.assertIn("BTCUSDT:RIGHTS_UNVERIFIED_OWNER_CONFIRMATION_REQUIRED", t2)

    def test_professional_stage_carries_every_preregistration_gap(self) -> None:
        t4 = _report()["stages"][readiness.STAGE_PROFESSIONAL_T4]["blockers"]
        for reason in ("MISSING_AUTHORIZED_STRATEGY_DEFINITION", "MISSING_AUTHORIZED_COST_MODEL",
                       "MISSING_AUTHORIZED_WALK_FORWARD_PROTOCOL", "UNPROVEN_DISTINCT_FEATURE_DECISION_TIMES",
                       readiness.BLOCKER_FORWARD_HOST):
            self.assertIn(reason, t4)

    def test_claim_ceilings_never_allow_a_performance_claim_before_t4(self) -> None:
        stages = _report()["stages"]
        self.assertEqual(stages[readiness.STAGE_DESCRIPTIVE_T1]["claim_ceiling"], "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM")
        self.assertIn("NO_PROFESSIONAL_VERDICT", stages[readiness.STAGE_CONDITIONAL_T2]["claim_ceiling"])

    def test_every_numeric_value_is_an_owner_proposal_not_a_default(self) -> None:
        decisions = {item["decision_id"]: item for item in _report()["owner_decisions"]}
        self.assertEqual(set(decisions), {"RIGHTS-ARCHIVE", "OR-5", "TIMING-CONTRACT", "DAILY-BARS", "OR-6-FEES",
                                          "OR-6-SLIPPAGE", "FUNDING", "PREREGISTRATION", "FORWARD-CAPTURE",
                                          "SCOPED-WRITER"})
        self.assertIn("20/55", decisions["PREREGISTRATION"]["proposal"])


if __name__ == "__main__":
    unittest.main()
