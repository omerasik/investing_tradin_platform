"""GET /operator-dashboard/opportunity-review is protected, read-only and typed (CI-only: needs fastapi)."""

from __future__ import annotations

import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from tests.test_opportunity_review_v1 import FORBIDDEN, NOW, _keys
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.opportunity_review_v1 import (
    OpportunityReviewPage,
    SourceRead,
    build_opportunity_review_v1,
)
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator

PATH = "/operator-dashboard/opportunity-review"


class OpportunityReviewApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.queries = Mock()
        self.queries.opportunity_review.return_value = build_opportunity_review_v1(
            as_of=NOW, limit=50, lifecycles=SourceRead([]), signals=SourceRead([]), watchlist=SourceRead(None),
            cycle=SourceRead(None, "SOURCE_READ_FAILED"))
        self.client = TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"),
            InMemoryRateLimiter(max_requests=100), operator_dashboard_queries=self.queries))
        self.headers = {"Authorization": "Bearer test-token"}

    def test_protected_get_only_typed_and_bounded(self) -> None:
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.assertEqual(self.client.get(PATH, headers={"Authorization": "Bearer bad"}).status_code, 401)
        self.assertEqual(self.client.post(PATH, headers=self.headers).status_code, 405)
        self.assertEqual(self.client.get(PATH + "?limit=101", headers=self.headers).status_code, 422)
        response = self.client.get(PATH, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        OpportunityReviewPage.model_validate(body)
        self.assertEqual(body["state"], "UNAVAILABLE")
        self.assertFalse(_keys(body) & FORBIDDEN)
