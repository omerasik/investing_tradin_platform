from __future__ import annotations

import unittest
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.operator_dashboard import DashboardObjectNotFound
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator
from trade_platform.strategy_lab_read_model_v1 import (
    StrategyLabEvidenceIdentityView,
    StrategyLabParameterRobustnessView,
)


class StrategyLabRobustnessApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.queries = Mock()
        self.study_id = uuid4()
        evidence = StrategyLabEvidenceIdentityView(
            study_id=self.study_id, study_content_hash="a" * 64, manifest_hash=None, results_digest="b" * 64,
            result_count=0, trial_count=0)
        self.queries.strategy_lab_parameter_robustness.return_value = StrategyLabParameterRobustnessView(
            state="UNAVAILABLE", evidence=evidence, metric="total_return", reasons=["RECORDED_PARAMETER_SPACE_UNUSABLE"])
        self.client = TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"),
            InMemoryRateLimiter(max_requests=100), operator_dashboard_queries=self.queries,
        ))
        self.headers = {"Authorization": "Bearer test-token"}
        self.path = f"/operator-dashboard/strategy-lab/studies/{self.study_id}/robustness"

    def test_robustness_is_protected_get_only_and_gross_without_verdict(self) -> None:
        path = f"{self.path}?metric=total_return"
        self.assertEqual(self.client.get(path).status_code, 401)
        response = self.client.get(path, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["state"], "UNAVAILABLE")
        self.assertEqual(body["numeric_tier"], "SEARCH_NON_AUTHORITATIVE")
        self.assertEqual(body["economics"], "GROSS_NON_PROMOTABLE")
        self.assertEqual(body["verdict"], "NONE_NO_THRESHOLD_APPROVED")
        self.assertEqual(body["net_profitability"], "UNAVAILABLE")
        self.assertEqual(body["holdout_data"], "NOT_READ")
        self.queries.strategy_lab_parameter_robustness.assert_called_with(self.study_id, metric="total_return")
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(self.path, headers=self.headers).status_code, 405)

    def test_metric_is_optional_but_validated_and_unknown_study_is_404(self) -> None:
        self.assertEqual(self.client.get(self.path, headers=self.headers).status_code, 200)
        self.queries.strategy_lab_parameter_robustness.assert_called_with(self.study_id, metric=None)
        for bad in ("?metric=Total", "?metric=a;b", "?metric=", "?metric=" + "a" * 65):
            with self.subTest(bad=bad):
                self.assertEqual(self.client.get(f"{self.path}{bad}", headers=self.headers).status_code, 422)
        self.queries.strategy_lab_parameter_robustness.side_effect = DashboardObjectNotFound("x")
        self.assertEqual(self.client.get(f"{self.path}?metric=trades", headers=self.headers).status_code, 404)

    def test_fail_closed_markers_cannot_be_overridden(self) -> None:
        view = self.queries.strategy_lab_parameter_robustness.return_value
        for field, value in (("economics", "NET"), ("verdict", "PASS"), ("net_profitability", "AVAILABLE"),
                             ("holdout_data", "READ"), ("numeric_tier", "DECIMAL")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                type(view)(**{**view.model_dump(), field: value})


if __name__ == "__main__":
    unittest.main()
