"""Campaign summary read + API: bounded, protected, fail closed, no verdict-like keys (API half needs fastapi)."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from typing import Any
from unittest.mock import Mock

from fastapi.testclient import TestClient

from tests.test_research_campaign_summary_v1 import RERUN_OK, keys, report
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.research_campaign_summary_read_v1 import (
    ResearchCampaignSummaryPage,
    read_research_campaign_summary_v1,
)
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator
from trade_platform.strategy_lab_study_v1 import identity_hash_v1

NOW = datetime(2026, 12, 1, tzinfo=UTC)
PATH = "/operator-dashboard/research-campaign-summary"
FORBIDDEN = {"rank", "score", "p_value", "verdict", "expected_return", "size", "order", "buy", "sell", "ready"}
S1 = "00000000-0000-0000-0000-000000000001"
S2 = "00000000-0000-0000-0000-000000000002"


class _Cursor:
    def __init__(self, reports: list[tuple[Any, ...]], reruns: list[tuple[Any, ...]], fail: bool = False) -> None:
        self._reports, self._reruns, self._fail = reports, reruns, fail
        self.statements: list[str] = []
        self._last: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: Any = None) -> None:
        self.statements.append(sql)
        if self._fail:
            raise RuntimeError("secret connection text")
        self._last = self._reports if "walk_forward_reports" in sql else self._reruns

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._last

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._last[0] if self._last else None


def _report_row(study: str, planned: int = 8) -> tuple[Any, ...]:
    r = report(study, planned)
    return (study, r.report_hash, json.dumps(dict(r.identity)))


def _rerun_row(study: str) -> tuple[Any, ...]:
    identity = {**RERUN_OK, "study_id": study}
    return (study, identity_hash_v1(identity), json.dumps(identity))


class CampaignSummaryReadTests(unittest.TestCase):
    def test_available_page_carries_gross_label_and_denominator(self) -> None:
        cursor = _Cursor([_report_row(S1, 5), _report_row(S2, 7)], [_rerun_row(S1), _rerun_row(S2)])
        page = read_research_campaign_summary_v1(cursor, limit=20, now=NOW)  # type: ignore[arg-type]
        self.assertEqual("AVAILABLE", page.state)
        self.assertIn("GROSS_NON_PROMOTABLE", page.labels)
        self.assertEqual(12, page.planned_trial_denominator_sum)
        self.assertFalse(page.truncated)
        self.assertFalse(keys(page.model_dump(mode="json")) & FORBIDDEN)

    def test_missing_rerun_and_tampered_rerun_fail_closed_with_codes(self) -> None:
        tampered = (S2, "f" * 64, json.dumps({**RERUN_OK, "study_id": S2}))
        cursor = _Cursor([_report_row(S1), _report_row(S2)], [tampered])
        page = read_research_campaign_summary_v1(cursor, limit=20, now=NOW)  # type: ignore[arg-type]
        self.assertEqual("UNAVAILABLE", page.state)
        codes = {(r.study_id, r.code) for r in page.reason_codes}
        self.assertIn((S1, "AUTHORITY_RERUN_MISSING"), codes)
        self.assertIn((S2, "AUTHORITY_RERUN_MALFORMED"), codes)

    def test_truncation_and_empty_and_read_failure(self) -> None:
        rows = [_report_row(S1), _report_row(S2)]
        page = read_research_campaign_summary_v1(_Cursor(rows, []), limit=1, now=NOW)  # type: ignore[arg-type]
        self.assertTrue(page.truncated)
        self.assertEqual(1, page.study_count)
        empty = read_research_campaign_summary_v1(_Cursor([], []), limit=5, now=NOW)  # type: ignore[arg-type]
        self.assertEqual("UNAVAILABLE", empty.state)
        self.assertEqual("NO_STUDIES_SUPPLIED", empty.reason_codes[0].code)
        failed = read_research_campaign_summary_v1(_Cursor([], [], fail=True), limit=5, now=NOW)  # type: ignore[arg-type]
        self.assertEqual("SOURCE_READ_FAILED", failed.reason_codes[0].code)
        self.assertNotIn("secret", failed.model_dump_json())

    def test_limit_bounds(self) -> None:
        with self.assertRaises(ValueError):
            read_research_campaign_summary_v1(_Cursor([], []), limit=51, now=NOW)  # type: ignore[arg-type]


class CampaignSummaryApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.queries = Mock()
        self.queries.research_campaign_summary.return_value = read_research_campaign_summary_v1(
            _Cursor([_report_row(S1)], [_rerun_row(S1)]), limit=20, now=NOW)  # type: ignore[arg-type]
        self.client = TestClient(build_app(
            PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator("test-token"),
            InMemoryRateLimiter(max_requests=100), operator_dashboard_queries=self.queries))
        self.headers = {"Authorization": "Bearer test-token"}

    def test_protected_get_only_typed_and_bounded(self) -> None:
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.assertEqual(self.client.post(PATH, headers=self.headers).status_code, 405)
        self.assertEqual(self.client.get(PATH + "?limit=51", headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get(PATH + "?limit=0", headers=self.headers).status_code, 422)
        response = self.client.get(PATH + "?limit=7", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        ResearchCampaignSummaryPage.model_validate(body)
        self.assertFalse(keys(body) & FORBIDDEN)
        self.assertEqual(7, self.queries.research_campaign_summary.call_args.kwargs["limit"])


if __name__ == "__main__":
    unittest.main()


class ReadModelConstantPinTests(unittest.TestCase):
    """The read module keeps numpy-free literals; they must equal the builder's published values."""

    def test_local_literals_equal_source_constants(self) -> None:
        from trade_platform import research_campaign_summary_read_v1 as read_module
        from trade_platform import research_campaign_summary_v1 as summary_module
        from trade_platform import strategy_lab_walk_forward_v1 as walk_forward_module

        self.assertEqual(read_module.SCHEMA_VERSION_V1, summary_module.SCHEMA_VERSION_V1)
        self.assertEqual(read_module.COST_MODE_V1, walk_forward_module.COST_MODE_V1)
        self.assertEqual(read_module.NUMERIC_TIER_V1, walk_forward_module.NUMERIC_TIER_V1)
