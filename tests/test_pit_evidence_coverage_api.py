"""GET /operator-dashboard/pit-evidence-coverage is protected, read-only and typed (CI-only: needs fastapi)."""

from __future__ import annotations

import unittest
from datetime import timedelta
from unittest.mock import Mock

from fastapi.testclient import TestClient

from tests.test_pit_evidence_coverage_v1 import FORBIDDEN, NOW, _keys, _reads
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.pit_evidence_coverage_v1 import (
    PitEvidenceCoveragePage,
    build_pit_evidence_coverage_v1,
)
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

PATH = "/operator-dashboard/pit-evidence-coverage"


class PitEvidenceCoverageApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.queries = Mock()
        self.queries.pit_evidence_coverage.return_value = build_pit_evidence_coverage_v1(
            as_of=NOW, limit=50, instrument_ids=["AAA"], reads=_reads())
        self.client = TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"),
            InMemoryRateLimiter(max_requests=100), operator_dashboard_queries=self.queries))
        self.headers = {"Authorization": "Bearer test-token"}

    def test_protected_get_only_typed_and_bounded(self) -> None:
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.assertEqual(self.client.post(PATH, headers=self.headers).status_code, 405)
        self.assertEqual(self.client.get(PATH + "?limit=101", headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get(PATH + "?stale_after_hours=0", headers=self.headers).status_code, 422)
        response = self.client.get(PATH, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        PitEvidenceCoveragePage.model_validate(body)
        self.assertFalse(_keys(body) & FORBIDDEN)
        self.assertIsNone(self.queries.pit_evidence_coverage.call_args.kwargs["stale_after"])

    def test_threshold_is_forwarded_only_when_supplied(self) -> None:
        self.assertEqual(self.client.get(PATH + "?stale_after_hours=24&limit=5", headers=self.headers).status_code, 200)
        kwargs = self.queries.pit_evidence_coverage.call_args.kwargs
        self.assertEqual(kwargs["limit"], 5)
        self.assertEqual(set(kwargs["stale_after"].values()), {timedelta(hours=24)})


if __name__ == "__main__":
    unittest.main()
