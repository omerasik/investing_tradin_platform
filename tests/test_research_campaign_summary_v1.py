"""Campaign summary: denominators carried, fail-closed UNAVAILABLE, no verdict-like keys."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from typing import Any

from trade_platform.research_campaign_summary_v1 import (
    STATUS_AVAILABLE,
    STATUS_UNAVAILABLE,
    CampaignStudyInputV1,
    build_research_campaign_summary_v1,
)
from trade_platform.research_parameter_robustness_v1 import parameter_robustness_v1
from trade_platform.strategy_lab_study_v1 import (
    ParameterDomainV1,
    ParameterSpaceV1,
    identity_hash_v1,
)
from trade_platform.strategy_lab_walk_forward_v1 import WalkForwardReportV1

BOUNDARY = datetime(2026, 8, 20, tzinfo=UTC)
FORBIDDEN = {"rank", "score", "p_value", "verdict", "sharpe_deflated", "expected_return", "fdr",
             "threshold"}
A, B = "a" * 64, "b" * 64


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="microseconds")


def _fold(k: int, trial: str | None, end: datetime, metric: str = "0.1234567890123456789") -> dict[str, Any]:
    return {
        "fold": k, "train_intervals": 100, "purged_intervals": 3 + k, "test_intervals": 50,
        "censored_intervals": 1, "eligible_trials": 4 if trial else 0, "ineligible_trials": 0 if trial else 4,
        "flags": [], "test_end_exclusive": _iso(end),
        "status": "SELECTED_ON_TRAIN" if trial else "EXCLUDED_NO_ELIGIBLE_TRIAL_ON_TRAIN",
        "selected": {"trial_content_hash": trial, "train_metric_value": metric,
                     "test_metrics": {"total_return": "9"}} if trial else None,
        **({"selection_tie": False} if trial else {}),
    }


def report(study: str, planned: int = 8, end: datetime = BOUNDARY - timedelta(days=2),
           trials: tuple[str | None, ...] = (A, A, B, None)) -> WalkForwardReportV1:
    identity = {
        "schema_version": "strategy-lab-walk-forward-v1", "study_id": study,
        "multiple_testing_trial_count": planned,
        "plan": {"evaluation_end_exclusive": _iso(end)},
        "folds": [_fold(k, t, end) for k, t in enumerate(trials)],
    }
    return WalkForwardReportV1(study, identity, identity_hash_v1(identity))


RERUN_OK = {"authoritative_selection": {"status": "ESTABLISHED"}}


def item(study: str = "s1", **over: Any) -> CampaignStudyInputV1:
    kwargs: dict[str, Any] = {"study_id": study, "walk_forward_report": report(study),
                              "authority_rerun_identity": RERUN_OK, **over}
    return CampaignStudyInputV1(**kwargs)


def keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


class CampaignSummaryTests(unittest.TestCase):
    def test_available_tables_and_denominator_sum(self) -> None:
        out = build_research_campaign_summary_v1([item("s2", walk_forward_report=report("s2", 5)), item("s1")])
        p = out.payload
        self.assertEqual(STATUS_AVAILABLE, out.status)
        self.assertEqual(13, p["planned_trial_denominator_sum"])
        self.assertTrue(p["planned_trial_denominator_complete"])
        self.assertEqual(["s1", "s2"], [s["study_id"] for s in p["studies"]])
        s1 = p["studies"][0]
        self.assertEqual({A: 2, B: 1}, s1["selection_stability"]["selection_count_by_trial_content_hash"])
        self.assertEqual(2, s1["selection_stability"]["distinct_selected_trials"])
        self.assertEqual(1, s1["interval_totals"]["excluded_folds"])
        self.assertEqual(3 + 4 + 5 + 6, s1["interval_totals"]["purged_intervals"])
        self.assertEqual(4, s1["interval_totals"]["censored_intervals"])
        self.assertIn("GROSS_NON_PROMOTABLE", p["labels"])
        self.assertIn("SEARCH_NON_AUTHORITATIVE", p["labels"])
        self.assertEqual("no profitability claim", p["claim_statement"])

    def test_deterministic_hash_and_order_independent(self) -> None:
        a = build_research_campaign_summary_v1([item("s1"), item("s2", walk_forward_report=report("s2"))])
        b = build_research_campaign_summary_v1([item("s2", walk_forward_report=report("s2")), item("s1")])
        self.assertEqual(a.content_hash, b.content_hash)
        self.assertEqual(64, len(a.content_hash))
        c = build_research_campaign_summary_v1([item("s1", walk_forward_report=report("s1", 9))])
        self.assertNotEqual(a.content_hash, c.content_hash)

    def test_decimal_quantized_before_hashing(self) -> None:
        out = build_research_campaign_summary_v1([item()])
        self.assertEqual("0.123456789012345679",
                         out.payload["studies"][0]["folds"][0]["train_selection_metric_value"])

    def _unavailable(self, study: CampaignStudyInputV1, code: str) -> dict[str, Any]:
        out = build_research_campaign_summary_v1([study])
        self.assertEqual(STATUS_UNAVAILABLE, out.status)
        self.assertEqual([code], out.payload["studies"][0]["reason_codes"])
        if code != "ROBUSTNESS_INPUT_INVALID":
            self.assertNotIn("folds", out.payload["studies"][0])
        return dict(out.payload)

    def test_missing_report(self) -> None:
        p = self._unavailable(item(walk_forward_report=None), "WALK_FORWARD_REPORT_MISSING")
        self.assertFalse(p["planned_trial_denominator_complete"])

    def test_missing_rerun(self) -> None:
        self._unavailable(item(authority_rerun_identity=None), "AUTHORITY_RERUN_MISSING")

    def test_selection_not_established(self) -> None:
        bad = {"authoritative_selection": {"status": "FAIL_CLOSED_AUTHORITY_NOT_ESTABLISHED"}}
        p = self._unavailable(item(authority_rerun_identity=bad), "DECIMAL_SELECTION_NOT_ESTABLISHED")
        self.assertEqual(8, p["planned_trial_denominator_sum"])  # still carried forward

    def test_malformed_rerun(self) -> None:
        self._unavailable(item(authority_rerun_identity={"x": 1}), "AUTHORITY_RERUN_MALFORMED")

    def test_evaluation_end_after_holdout_refused_and_boundary_inclusive_equal_allowed(self) -> None:
        late = report("s1", end=BOUNDARY + timedelta(microseconds=1))
        self._unavailable(item(walk_forward_report=late), "EVALUATION_END_AFTER_HOLDOUT_BOUNDARY")
        exact = report("s1", end=BOUNDARY)
        self.assertEqual(STATUS_AVAILABLE,
                         build_research_campaign_summary_v1([item(walk_forward_report=exact)]).status)

    def test_report_hash_mismatch_and_study_mismatch(self) -> None:
        good = report("s1")
        tampered = WalkForwardReportV1("s1", good.identity, "0" * 64)
        self._unavailable(item(walk_forward_report=tampered), "WALK_FORWARD_REPORT_HASH_MISMATCH")
        self._unavailable(item(walk_forward_report=report("other")), "WALK_FORWARD_REPORT_STUDY_MISMATCH")

    def test_exception_text_never_copied(self) -> None:
        out = build_research_campaign_summary_v1([item(authority_rerun_identity={"authoritative_selection": 1.5,
                                                                                   "secret-token": object()})])
        self.assertNotIn("secret-token", repr(out.payload))
        self.assertNotIn("object at", repr(out.payload))

    def test_no_studies_and_duplicates_fail_closed(self) -> None:
        self.assertEqual(STATUS_UNAVAILABLE, build_research_campaign_summary_v1([]).status)
        dup = build_research_campaign_summary_v1([item("s1"), item("s1")])
        self.assertEqual(STATUS_UNAVAILABLE, dup.status)

    def test_embeds_robustness_without_verdict(self) -> None:
        space = ParameterSpaceV1.of(ParameterDomainV1.integer_values("fast", [5, 10, 20]))
        rob = parameter_robustness_v1(space=space, metric_name="gross_total_return",
                                      metrics_by_space_index={0: "1", 1: "2", 2: "3"})
        out = build_research_campaign_summary_v1([item(robustness=rob)])
        embedded = out.payload["studies"][0]["parameter_robustness"]
        self.assertEqual(rob.identity_hash, embedded["identity_hash"])
        self.assertEqual(3, len(embedded["points"]))

    def test_invalid_robustness_input(self) -> None:
        bad: Any = {"points": []}
        self._unavailable(item(robustness=bad), "ROBUSTNESS_INPUT_INVALID")

    def test_forbidden_keys_absent(self) -> None:
        space = ParameterSpaceV1.of(ParameterDomainV1.integer_values("fast", [5, 10]))
        rob = parameter_robustness_v1(space=space, metric_name="m", metrics_by_space_index={0: "1"})
        for payload in (build_research_campaign_summary_v1([item(robustness=rob)]).payload,
                        build_research_campaign_summary_v1([item(walk_forward_report=None)]).payload):
            self.assertFalse(FORBIDDEN & keys(payload), FORBIDDEN & keys(payload))


if __name__ == "__main__":
    unittest.main()
