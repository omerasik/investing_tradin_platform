"""Campaign comparison: deterministic, refuses mixed datasets / holdout, no winner keys."""

from __future__ import annotations

import unittest
from datetime import timedelta
from typing import Any

from tests.test_research_campaign_summary_v1 import (
    BOUNDARY,
    FORBIDDEN,
    RERUN_OK,
    A,
    B,
    keys,
    report,
)
from trade_platform.research_campaign_comparison_v1 import (
    COVERAGE_NOT_SUPPLIED,
    ComparedCampaignV1,
    StudyCoverageV1,
    build_research_campaign_comparison_v1,
)
from trade_platform.research_campaign_summary_v1 import (
    CampaignStudyInputV1,
    build_research_campaign_summary_v1,
)
from trade_platform.strategy_lab_study_v1 import identity_hash_v1
from trade_platform.strategy_lab_walk_forward_v1 import WalkForwardReportV1

NO_WINNER = FORBIDDEN | {"winner", "best", "worst", "ranking", "preferred", "better"}
D1, D2 = "d" * 64, "e" * 64


def rep(study: str, dataset: str = D1, planned: int = 8, trials: tuple[Any, ...] = (A, A, B, None),
        end: Any = None) -> WalkForwardReportV1:
    base = report(study, planned, trials=trials, **({"end": end} if end else {}))
    identity = {**base.identity, "dataset": {"dataset_version_id": "v", "content_hash": dataset},
                "study_content_hash": "c" * 64}
    return WalkForwardReportV1(study, identity, identity_hash_v1(identity))


def camp(label: str, studies: list[str], coverage: bool = False, **kw: Any) -> ComparedCampaignV1:
    inputs = [CampaignStudyInputV1(s, rep(s, **kw), RERUN_OK) for s in studies]
    cov = {s: StudyCoverageV1("BTCUSDT" if i == 0 else "ETHUSDT", "trend") for i, s in enumerate(studies)} \
        if coverage else None
    return ComparedCampaignV1(label, build_research_campaign_summary_v1(inputs), inputs, cov)


class ComparisonTests(unittest.TestCase):
    def test_available_deterministic_order_independent(self) -> None:
        x, y = camp("x", ["s1"]), camp("y", ["s2", "s3"], planned=5)
        one = build_research_campaign_comparison_v1([x, y])
        two = build_research_campaign_comparison_v1([y, x])
        self.assertEqual("AVAILABLE", one.status)
        self.assertEqual(one.content_hash, two.content_hash)
        pair = one.payload["pairs"][0]
        self.assertEqual(2, pair["planned_trial_denominator_difference_b_minus_a"])
        self.assertEqual(1, pair["study_count_difference_b_minus_a"])
        self.assertEqual(COVERAGE_NOT_SUPPLIED, pair["coverage_differences"]["symbols"])
        self.assertTrue(NO_WINNER.isdisjoint(keys(one.payload)))

    def test_coverage_differences(self) -> None:
        out = build_research_campaign_comparison_v1([camp("x", ["s1"], True), camp("y", ["s2", "s3"], True)])
        diff = out.payload["pairs"][0]["coverage_differences"]["symbols"]
        self.assertEqual(["BTCUSDT"], diff["shared"])
        self.assertEqual(["ETHUSDT"], diff["only_in_b"])

    def test_mixed_dataset_identities_refused(self) -> None:
        out = build_research_campaign_comparison_v1([camp("x", ["s1"]), camp("y", ["s2"], dataset=D2)])
        self.assertEqual("UNAVAILABLE", out.status)
        self.assertIn("MIXED_INCOMPATIBLE_DATASET_IDENTITIES", [r["code"] for r in out.payload["reason_codes"]])
        self.assertEqual([], out.payload["pairs"])

    def test_holdout_crossing_refused(self) -> None:
        late = camp("y", ["s2"], end=BOUNDARY + timedelta(days=1))
        out = build_research_campaign_comparison_v1([camp("x", ["s1"]), late])
        self.assertEqual("UNAVAILABLE", out.status)
        self.assertIn("WINDOW_CROSSES_PROTECTED_HOLDOUT", [r["code"] for r in out.payload["reason_codes"]])

    def test_single_duplicate_and_tampered_lineage_refused(self) -> None:
        x = camp("x", ["s1"])
        self.assertEqual("UNAVAILABLE", build_research_campaign_comparison_v1([x]).status)
        dup = build_research_campaign_comparison_v1([x, camp("x", ["s2"])])
        self.assertIn("DUPLICATE_CAMPAIGN_LABEL", [r["code"] for r in dup.payload["reason_codes"]])
        other = camp("y", ["s2"])
        forged = ComparedCampaignV1("y", other.summary, camp("y", ["s9"]).studies)
        out = build_research_campaign_comparison_v1([x, forged])
        self.assertIn("SUMMARY_NOT_DERIVED_FROM_SUPPLIED_STUDIES", [r["code"] for r in out.payload["reason_codes"]])

    def test_unavailable_campaign_and_bad_coverage_refused(self) -> None:
        bad_inputs = [CampaignStudyInputV1("s5", rep("s5"), None)]
        bad = ComparedCampaignV1("y", build_research_campaign_summary_v1(bad_inputs), bad_inputs)
        out = build_research_campaign_comparison_v1([camp("x", ["s1"]), bad])
        self.assertIn("CAMPAIGN_SUMMARY_UNAVAILABLE", [r["code"] for r in out.payload["reason_codes"]])
        x = camp("x", ["s1"])
        wrong = ComparedCampaignV1("x", x.summary, x.studies, {"zzz": StudyCoverageV1("B", "t")})
        out2 = build_research_campaign_comparison_v1([wrong, camp("y", ["s2"])])
        self.assertIn("COVERAGE_MAP_INVALID", [r["code"] for r in out2.payload["reason_codes"]])


if __name__ == "__main__":
    unittest.main()
