"""Phase 2A.1 offline blocker inventory. Fee fixtures are synthetic, never real evidence."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace
from datetime import date

from trade_platform import phase2a_campaign_readiness_v1 as readiness
from trade_platform.research_account_fee_evidence_v1 import DevelopmentFeeBindingV1
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

AS_OF = date(2026, 12, 14)
DISPLAYED = 51_770_000  # owner-displayed Neon console reading (51.77 MB); not verified capacity
COMPARISON = readiness.FeeComparisonContextV1("study-hash", "candidate-set-hash", ("dataset-a", "dataset-b"))


def _evidence(**changes):
    evidence = {
        "schema_version": "actual-account-fee-evidence-v1", "account_id": "fixture-account",
        "verification_status": "VERIFIED", "verification_source": "ACTUAL_ACCOUNT_FEE_STATEMENT",
        "valid_from": "2025-01-01T00:00:00Z", "valid_until_exclusive": "2026-09-01T00:00:00Z",
        "fee_schedule": {"venue": "BYBIT", "product": "USDT_PERPETUAL", "tier": "fixture-tier",
                         "maker_fee_bps": "1", "taker_fee_bps": "3", "verified_by": "fixture-verifier",
                         "verified_on": "2026-10-01", "source_reference": "fixture-only:sha256:example"},
    }
    return {**evidence, **changes}


def _binding(evidence=None, **changes):
    evidence = evidence if evidence is not None else _evidence()
    binding = DevelopmentFeeBindingV1(
        "fixture-account", "BYBIT", "USDT_PERPETUAL", "fixture-tier", "study-hash", "candidate-set-hash",
        ("dataset-b", "dataset-a"), "2025-08-20T00:00:00Z", "2026-08-19T00:00:00Z", "2026-10-23T00:00:00Z",
        identity_hash_v1(evidence), evidence)
    return replace(binding, **changes)


def _report(**kwargs):
    return readiness.build_campaign_blocker_inventory_v1(as_of=AS_OF, displayed_storage_bytes=DISPLAYED, **kwargs)


def _blockers(report, stage):
    return report["stages"][stage]["blockers"]


class CampaignDefinitionTests(unittest.TestCase):
    def test_development_span_stays_before_the_holdout_with_the_sdk_margin(self) -> None:
        campaign = readiness.campaign_definition_v1()
        self.assertEqual(campaign["development_span"], {"start": "2025-08-20", "end_inclusive": "2026-08-18"})
        self.assertLess(readiness.DEVELOPMENT_END_INCLUSIVE_V1, UNTOUCHED_HOLDOUT_BOUNDARY_V1.date())
        self.assertLess(readiness.EVALUATION_END_EXCLUSIVE_V1, UNTOUCHED_HOLDOUT_BOUNDARY_V1)
        self.assertEqual(campaign["holdout_policy"], "UNTOUCHED_NOT_OPENED_EVALUATED_OR_SUMMARIZED")

    def test_campaign_has_an_independent_benchmark_and_a_null_control(self) -> None:
        roles = {item["role"] for item in readiness.campaign_definition_v1()["benchmarks"]}
        self.assertEqual(roles, {"independent baseline", "null control"})

    def test_campaign_definition_carries_no_numeric_parameter_default(self) -> None:
        text = json.dumps(readiness.campaign_definition_v1())
        for key in ("entry_bars", "exit_bars", "fee", "slippage_bps", "lookback"):
            self.assertNotIn(f'"{key}"', text)


class StorageTests(unittest.TestCase):
    def test_estimate_is_per_symbol_and_for_all_three_symbols(self) -> None:
        storage = readiness.storage_feasibility_v1(displayed_storage_bytes=DISPLAYED)
        per_day = 7_012_352 + 32_768
        self.assertEqual(storage["days"], 364)
        self.assertEqual(storage["symbols"], 3)
        self.assertEqual(storage["estimated_bytes_per_symbol"], per_day * 364)  # ~2.56 GB
        self.assertEqual(storage["estimated_bytes_per_symbol"], 2_564_423_680)
        self.assertEqual(storage["estimated_bytes_all_symbols"], 7_693_271_040)  # ~7.69 GB, three symbols
        self.assertFalse(storage["fits_displayed_headroom"])

    def test_displayed_reading_is_labelled_unverified_and_symbol_days_illustrative(self) -> None:
        storage = readiness.storage_feasibility_v1(displayed_storage_bytes=DISPLAYED)
        self.assertEqual(storage["displayed_storage_status"], readiness.DISPLAYED_STORAGE_STATUS_V1)
        self.assertIn("NOT_VERIFIED_CAPACITY", storage["displayed_storage_status"])
        self.assertEqual(storage["headroom_bytes_against_displayed_reading"], 400 * 1024 * 1024 - DISPLAYED)
        self.assertEqual(storage["illustrative_affordable_symbol_days"], 52)
        self.assertNotIn("affordable_symbol_days", storage)

    def test_storage_inputs_are_validated_and_headroom_never_negative(self) -> None:
        with self.assertRaises(readiness.CampaignReadinessError):
            readiness.storage_feasibility_v1(displayed_storage_bytes=-1)
        full = readiness.storage_feasibility_v1(displayed_storage_bytes=10**12)
        self.assertEqual((full["headroom_bytes_against_displayed_reading"],
                          full["illustrative_affordable_symbol_days"]), (0, 0))

    def test_infeasible_one_minute_path_is_a_rejected_path_not_a_stage_gate(self) -> None:
        report = _report()
        self.assertEqual(report["rejected_paths"], [readiness.BLOCKER_ROLLING_STORAGE_INFEASIBLE])


class SdkWindowTests(unittest.TestCase):
    def test_candidate_grid_exceeds_the_sdk_exact_window_on_minute_bars(self) -> None:
        windows = readiness.sdk_window_feasibility_v1()
        self.assertEqual(windows["sdk_exact_window_bars"], 8192)
        self.assertEqual(windows["max_lookback_days_on_1m_bars"], 5)
        self.assertEqual(windows["lookback_bars_on_1m"], {"10": 14400, "20": 28800, "55": 79200})
        self.assertFalse(windows["feasible_on_1m_bars"])

    def test_no_caller_can_shorten_lookbacks_to_drop_the_daily_bar_prerequisite(self) -> None:
        with self.assertRaises(TypeError):
            readiness.build_campaign_blocker_inventory_v1(  # type: ignore[call-arg]
                as_of=AS_OF, displayed_storage_bytes=DISPLAYED, proposed_lookback_days=(5,))
        with self.assertRaises(TypeError):
            readiness.sdk_window_feasibility_v1([5])  # type: ignore[call-arg]
        self.assertIn(readiness.BLOCKER_DAILY_BARS_MISSING,
                      _blockers(_report(), readiness.STAGE_DESCRIPTIVE_T1))


class FeeEvidenceTests(unittest.TestCase):
    def test_canonical_verified_assessment_bound_to_the_campaign_clears_only_the_fee_blocker(self) -> None:
        fees = readiness.fee_evidence_for_campaign_v1(_binding(), COMPARISON, as_of=AS_OF)
        self.assertEqual(fees, {"assessment_status": "VERIFIED", "assessment_reasons": [],
                                "campaign_binding_reasons": [], "verified": True})
        report = _report(fee_binding=_binding(), fee_comparison=COMPARISON)
        for stage in (readiness.STAGE_CONDITIONAL_T2, readiness.STAGE_PROFESSIONAL_T4):
            blockers = _blockers(report, stage)
            self.assertNotIn(readiness.BLOCKER_FEES_UNVERIFIED, blockers)
            self.assertIn(readiness.BLOCKER_SLIPPAGE_UNAPPROVED, blockers)
            self.assertIn(readiness.BLOCKER_FUNDING_UNMODELLED, blockers)
            self.assertTrue(blockers)

    def test_missing_evidence_or_missing_study_context_keeps_the_blocker(self) -> None:
        for binding, comparison, reason in (
            (None, COMPARISON, "MISSING_VERIFIED_ACTUAL_ACCOUNT_FEE_EVIDENCE"),
            (_binding(), None, "MISSING_STUDY_COMPARISON_CONTEXT"),
        ):
            fees = readiness.fee_evidence_for_campaign_v1(binding, comparison, as_of=AS_OF)
            self.assertFalse(fees["verified"])
            self.assertEqual(fees["assessment_status"], "UNAVAILABLE")
            self.assertIn(reason, fees["assessment_reasons"])
            report = _report(fee_binding=binding, fee_comparison=comparison)
            self.assertIn(readiness.BLOCKER_FEES_UNVERIFIED, _blockers(report, readiness.STAGE_CONDITIONAL_T2))

    def test_canonical_assessment_mismatches_keep_the_blocker(self) -> None:
        cases = {
            "study": (_binding(), readiness.FeeComparisonContextV1("other-study", "candidate-set-hash",
                                                                   ("dataset-a", "dataset-b"))),
            "datasets": (_binding(), readiness.FeeComparisonContextV1("study-hash", "candidate-set-hash",
                                                                      ("dataset-a",))),
            "tampered_evidence": (replace(_binding(), evidence=_evidence(account_id="someone-else")), COMPARISON),
            "unverified_source": (_binding(_evidence(verification_status="SELF_REPORTED")), COMPARISON),
            "validity_too_short": (_binding(_evidence(valid_until_exclusive="2026-06-01T00:00:00Z")), COMPARISON),
        }
        for name, (binding, comparison) in cases.items():
            with self.subTest(name):
                fees = readiness.fee_evidence_for_campaign_v1(binding, comparison, as_of=AS_OF)
                self.assertEqual(fees["assessment_status"], "UNAVAILABLE")
                self.assertTrue(fees["assessment_reasons"])
                self.assertFalse(fees["verified"])

    def test_verified_evidence_for_another_period_product_or_future_assessment_keeps_the_blocker(self) -> None:
        cases = {
            "period_start": (_binding(observation_start="2026-01-01T00:00:00Z"),
                             "FEE_BINDING_PERIOD_IS_NOT_THE_CAMPAIGN_DEVELOPMENT_PERIOD"),
            "assessed_after_as_of": (_binding(assessed_at="2026-12-20T00:00:00Z"),
                                     "FEE_ASSESSED_AFTER_INVENTORY_AS_OF"),
        }
        spot = _evidence(fee_schedule={**_evidence()["fee_schedule"], "product": "SPOT"})
        cases["product"] = (_binding(spot, product="SPOT"), "FEE_BINDING_NOT_THIS_CAMPAIGN_VENUE_OR_PRODUCT")
        for name, (binding, reason) in cases.items():
            with self.subTest(name):
                fees = readiness.fee_evidence_for_campaign_v1(binding, COMPARISON, as_of=AS_OF)
                self.assertEqual(fees["assessment_status"], "VERIFIED")  # canonically valid on its own terms
                self.assertIn(reason, fees["campaign_binding_reasons"])
                self.assertFalse(fees["verified"])

    def test_owner_approval_field_is_never_consulted(self) -> None:
        self.assertNotIn("owner_approval", json.dumps(_report()["fees"]))


class InventoryTests(unittest.TestCase):
    def test_report_is_deterministic_and_content_hashed(self) -> None:
        first, second = _report(), _report()
        self.assertEqual(first, second)
        body = {key: value for key, value in first.items() if key != "content_sha256"}
        self.assertEqual(first["content_sha256"], readiness._sha(body))

    def test_inventory_is_not_an_execution_gate(self) -> None:
        report = _report(fee_binding=_binding(), fee_comparison=COMPARISON)
        self.assertEqual(report["report_kind"], "OFFLINE_BLOCKER_INVENTORY")
        self.assertEqual(report["execution_authority"], "NONE_NOT_A_READINESS_GATE")
        self.assertNotIn('"ready"', json.dumps(report))
        for stage in report["stages"].values():
            self.assertTrue(stage["blockers"])

    def test_each_stage_requires_the_previous_one(self) -> None:
        stages = _report()["stages"]
        self.assertIsNone(stages[readiness.STAGE_DESCRIPTIVE_T1]["prerequisite_stage"])
        self.assertIn("PREREQUISITE_STAGE_NOT_CLEAR:DESCRIPTIVE_T1", stages[readiness.STAGE_CONDITIONAL_T2]["blockers"])
        self.assertIn("PREREQUISITE_STAGE_NOT_CLEAR:CONDITIONAL_T2", stages[readiness.STAGE_PROFESSIONAL_T4]["blockers"])

    def test_descriptive_stage_needs_no_forward_capture_host(self) -> None:
        t1 = _blockers(_report(), readiness.STAGE_DESCRIPTIVE_T1)
        self.assertNotIn(readiness.BLOCKER_FORWARD_HOST, t1)
        self.assertEqual(set(t1), {readiness.BLOCKER_DAILY_BARS_MISSING, readiness.BLOCKER_PUBLIC_REST_SCOPE,
                                   readiness.BLOCKER_SCOPED_WRITER})

    def test_archive_source_blockers_are_carried_per_symbol(self) -> None:
        t2 = _blockers(_report(), readiness.STAGE_CONDITIONAL_T2)
        for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
            self.assertTrue(any(item.startswith(f"{symbol}:") for item in t2), symbol)
        self.assertIn("BTCUSDT:OR-5_PUBLICATION_LAG_UNSET", t2)
        self.assertIn("BTCUSDT:RIGHTS_UNVERIFIED_OWNER_CONFIRMATION_REQUIRED", t2)
        self.assertIn(readiness.BLOCKER_DAILY_EXECUTION_TIMING, t2)

    def test_professional_stage_carries_every_preregistration_gap(self) -> None:
        t4 = _blockers(_report(), readiness.STAGE_PROFESSIONAL_T4)
        for reason in ("MISSING_AUTHORIZED_STRATEGY_DEFINITION", "MISSING_AUTHORIZED_COST_MODEL",
                       "MISSING_AUTHORIZED_WALK_FORWARD_PROTOCOL", "UNPROVEN_DISTINCT_FEATURE_DECISION_TIMES",
                       readiness.BLOCKER_FORWARD_HOST):
            self.assertIn(reason, t4)

    def test_claim_ceilings_never_allow_a_performance_claim_before_t4(self) -> None:
        stages = _report()["stages"]
        self.assertEqual(stages[readiness.STAGE_DESCRIPTIVE_T1]["claim_ceiling"], "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM")
        self.assertIn("NO_PROFESSIONAL_VERDICT", stages[readiness.STAGE_CONDITIONAL_T2]["claim_ceiling"])


class DecisionPacketTests(unittest.TestCase):
    def test_every_decision_has_a_recommendation_provenance_and_timing(self) -> None:
        decisions = {item["decision_id"]: item for item in _report()["owner_decisions"]}
        self.assertEqual(set(decisions), {
            "DAILY-BARS", "PUBLIC-REST-SCOPE", "DAILY-EXECUTION-TIMING", "OR-5", "OR-6-FEES", "OR-6-SLIPPAGE",
            "FUNDING", "PREREGISTRATION", "RIGHTS-ARCHIVE", "TIMING-CONTRACT", "FORWARD-CAPTURE", "SCOPED-WRITER"})
        for item in decisions.values():
            self.assertTrue(item["recommendation"] and item["provenance"], item["decision_id"])
            self.assertIn(item["timing"], {readiness.DECISION_NEXT_SLICE, readiness.DECISION_DEFERRED})

    def test_archive_rights_timing_contract_and_forward_host_are_deferred(self) -> None:
        decisions = {item["decision_id"]: item for item in _report()["owner_decisions"]}
        for decision_id in ("RIGHTS-ARCHIVE", "TIMING-CONTRACT", "FORWARD-CAPTURE", "OR-5"):
            self.assertEqual(decisions[decision_id]["timing"], readiness.DECISION_DEFERRED, decision_id)

    def test_preregistration_grid_excludes_invalid_pairs_and_folds_end_before_the_holdout(self) -> None:
        text = {item["decision_id"]: item for item in _report()["owner_decisions"]}["PREREGISTRATION"]["recommendation"]
        self.assertIn("20/10, 55/10, 55/20 (20/20 excluded)", text)
        self.assertIn("8 folds from 2025-12-18 to 2026-08-15", text)
        self.assertEqual(readiness.CANDIDATE_ENTRY_DAYS_V1, (20, 55))
        self.assertEqual(readiness.CANDIDATE_EXIT_DAYS_V1, (10, 20))

    def test_daily_timing_never_fills_at_an_elapsed_open(self) -> None:
        text = {item["decision_id"]: item for item in _report()["owner_decisions"]}["DAILY-EXECUTION-TIMING"]
        self.assertIn("strictly later than close plus the declared lag", text["recommendation"])
        self.assertIn("Never fill at the next-day 00:00 open", text["recommendation"])


if __name__ == "__main__":
    unittest.main()
