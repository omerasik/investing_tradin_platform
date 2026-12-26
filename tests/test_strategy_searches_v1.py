"""Reports of strategy searches: what a file must be, prices nobody counted, rules in words, storage and access."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from trade_platform.alpha_hypotheses_v1 import library_v1
from trade_platform.api import build_app
from trade_platform.audit import SQLiteAuditStore
from trade_platform.config import PlatformConfig
from trade_platform.persistence import PersistenceError, PostgresDatabase
from trade_platform.rule_strategy_engine_v1 import CostAssumptionsV1
from trade_platform.security import InMemoryRateLimiter, OperatorAuthenticator, OperatorRole
from trade_platform.strategy_lab_study_v1 import identity_hash_v1
from trade_platform.strategy_searches_v1 import (
    MAX_REPORT_CHARS,
    REPORT_SCHEMA,
    PostgresStrategySearchesV1,
    ReportRefused,
    overview_v1,
    parse_report_v1,
    rules_v1,
    share_prices_v1,
    uncounted_v1,
)

DSN = os.environ.get("POSTGRES_TEST_DSN")
TOKEN = "unit-test-token"  # pragma: allowlist secret
URL = "/strategy-searches"
HAS_ANALYTICS = importlib.util.find_spec("numba") is not None and importlib.util.find_spec("numpy") is not None


def real_report(persistence: float) -> dict[str, Any]:
    """A report as the search itself writes it, on an invented market with or without an effect."""
    from trade_platform.alpha_discovery_v1 import (
        CampaignV1,
        DiscoveryLedgerV1,
        GatesV1,
        bars_hash_v1,
        run_campaign_v1,
    )
    from trade_platform.synthetic_markets_v1 import synthetic_market_v1

    bars = synthetic_market_v1(seed=3, bars=2_400, persistence=persistence)
    campaign = CampaignV1(
        market="SYNTHETIC-1", synthetic=True, bars_hash=bars_hash_v1(bars),
        hypotheses=library_v1(["trend", "momentum", "reversion"], ["always"], ["signal"], ["long", "both"]),
        costs=CostAssumptionsV1(*map(Decimal, ("0.05", "0.01", "0.02", "0", "0"))),
        gates=GatesV1(alpha=0.1, minimum_trades=20, maximum_overfit=0.5, minimum_neighbours=0.5, cost_stress=Decimal(2)),
        search_start=260, search_stop=1_700, validation_start=1_700, validation_stop=2_400, variants_per_hypothesis=200,
        seed=1, draws=199, folds=3, incomplete_bars=0)
    with tempfile.TemporaryDirectory() as folder:
        report = run_campaign_v1(bars, campaign, DiscoveryLedgerV1(Path(folder) / "l.sqlite"), now=datetime(2026, 6, 1, tzinfo=UTC))
    assert report is not None
    return report


def sealed(report: dict[str, Any], change: Callable[[dict[str, Any]], Any] | None = None) -> str:
    """The report after a change, with both hashes calculated again: a file somebody wrote on purpose."""
    made = deepcopy(report)
    if change:
        change(made)
    made["campaign_hash"] = identity_hash_v1(made["declaration"])
    del made["content_hash"]
    made["content_hash"] = sha256(json.dumps(made, sort_keys=True).encode()).hexdigest()
    return json.dumps(made, indent=1)


def renamed(report: dict[str, Any], market: str, seed: int = 1) -> str:
    def change(made: dict[str, Any]) -> None:
        made["market"] = made["declaration"]["market"] = market
        made["declaration"]["seed"] = seed

    return sealed(report, change)


@unittest.skipUnless(HAS_ANALYTICS, "analytics extra not installed")
class ReportTests(unittest.TestCase):
    found: dict[str, Any]
    silent: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.found, cls.silent = real_report(0.35), real_report(0)

    def test_what_the_search_writes_is_accepted_as_it_is(self) -> None:
        from trade_platform.alpha_discovery_v1 import DISCOVERY_VERSION_V1

        self.assertEqual(REPORT_SCHEMA, DISCOVERY_VERSION_V1)
        for report in (self.found, self.silent):
            for text in (json.dumps(report), json.dumps(report, indent=1), sealed(report)):
                self.assertEqual(parse_report_v1(text), report)
        self.assertGreater(self.found["candidates"], 0)
        self.assertEqual((self.silent["candidates"], self.silent["validation"]), (0, {"opened": False}))

    def test_an_altered_file_is_refused(self) -> None:
        text = json.dumps(self.found)
        twice = text.replace('"candidates":', '"candidates": 0, "candidates":', 1)
        better = json.dumps({**self.found, "candidates": 6})
        for given, code in ((better, "report_was_altered"), (twice, "report_is_not_json"), ("{", "report_is_not_json"), ("[]", "not_a_search_report"),
                            (text.replace('"draws": 199', '"draws": NaN', 1), "report_is_not_json"), ('{"schema": "other"}', "not_a_search_report"), ('{"schema": "fixed-rule-trial-v1"}', "report_of_a_trial"),
                            (json.dumps({"schema": "\0"}), "report_is_not_json"), (json.dumps({"schema": "\ud800"}), "report_is_not_json"),
                            ("[" * 100_000, "report_is_not_json"), (" " * (MAX_REPORT_CHARS + 1), "report_is_too_large")):
            with self.subTest(code=code), self.assertRaisesRegex(ReportRefused, code):
                parse_report_v1(given)

    def test_a_file_with_new_hashes_must_still_agree_with_itself(self) -> None:
        def first(made: dict[str, Any]) -> dict[str, Any]:
            return next(item for item in made["results"] if item["verdict"] == "CANDIDATE")

        contradictions: dict[str, Callable[[dict[str, Any]], Any]] = {
            "a hidden rejection": lambda r: r["results"].pop(),
            "a rejection called a candidate": lambda r: (r["results"][-1].update(verdict="CANDIDATE"), r.update(candidates=r["candidates"] + 1)),
            "a candidate nobody checked": lambda r: first(r).pop("validation"),
            "fewer tries": lambda r: r["search"].update(variants_tried=1),
            "another market": lambda r: r.update(market="OTHER"),
            "generated prices called recorded": lambda r: r.update(data="RECORDED"),
            "a check inside the search": lambda r: r["validation"].update({"from": r["search"]["from"]}),
            "a closed window with candidates": lambda r: r.update(validation={"opened": False}),
            "a time without a zone": lambda r: r["search"].update({"from": "2010-01-01T00:00:00"}),
        }
        for name, change in contradictions.items():
            with self.subTest(name), self.assertRaisesRegex(ReportRefused, "report_contradicts_itself"):
                parse_report_v1(sealed(self.found, change))
        unknown: dict[str, Callable[[dict[str, Any]], Any]] = {
            "a claim of authority": lambda r: r.update(authority="LIVE"), "promotable": lambda r: r.update(promotable=True),
            "an extra field": lambda r: r.update(note="x"), "a missing field": lambda r: r["search"].pop("level"),
        }
        for name, change in unknown.items():
            with self.subTest(name), self.assertRaisesRegex(ReportRefused, "unknown_or_missing"):
                parse_report_v1(sealed(self.found, change))
        with self.assertRaisesRegex(ReportRefused, "untouched_holdout"):
            parse_report_v1(sealed(self.found, lambda r: r["validation"].update({"to": "2026-08-21T00:00:00+00:00"})))

    def test_two_first_uses_of_the_same_prices_are_noticed(self) -> None:
        def item(market: str = "A", use: int = 1, check: tuple[str, str] | None = None, days: tuple[str, str] = ("2020-01-01", "2020-06-01")) -> dict[str, Any]:
            def window(span: tuple[str, str], count: int) -> dict[str, Any]:
                return {"from": f"{span[0]}T00:00:00+00:00", "to": f"{span[1]}T00:00:00+00:00", "use_of_this_window": count}

            return {"market": market, "search": window(days, use), "validation": {"opened": True, **window(check, 1)} if check else {"opened": False}}

        self.assertTrue(uncounted_v1(item(), item(" a ")))
        self.assertFalse(uncounted_v1(item(), item("B")))
        self.assertFalse(uncounted_v1(item(), item(use=2)))  # the second counted the first
        self.assertTrue(share_prices_v1(item(), item(use=2)))
        later = item(days=("2020-06-01", "2020-12-01"))
        self.assertFalse(share_prices_v1(item(), later))  # they only touch
        self.assertTrue(uncounted_v1(item(check=("2020-06-01", "2020-09-01")), later))  # searched where another one checked
        self.assertEqual({key for key in overview_v1(self.found)}, {"campaign_hash", "content_hash", "market", "data", "candidates", "search", "validation", "hypotheses"})

    def test_rules_are_shown_only_for_the_strategy_that_was_searched(self) -> None:
        for result in self.found["results"]:
            rules = rules_v1(result)
            assert rules is not None
            self.assertNotIn("$", json.dumps(rules))
        trend = next(item for item in self.found["results"] if item["hypothesis"] == "trend.always.signal.long")
        fast, slow = trend["parameters"]["fast_length"], trend["parameters"]["slow_length"]
        rules = rules_v1(trend)
        assert rules is not None
        self.assertEqual(rules, {"words": {"long_entry": f"sma({fast}) is above sma({slow})", "long_exit": f"sma({fast}) is below sma({slow})",
                                           "short_entry": "never", "short_exit": "never"}, "exits": {}})
        for change in ({"strategy_hash": "0" * 64}, {"hypothesis": "trend.always.signal.sideways"}, {"hypothesis": "a.b.c.d"}, {"hypothesis": "a"},
                       {"parameters": None}, {"parameters": {"fast_length": "4"}}):
            self.assertIsNone(rules_v1({**trend, **change}), change)

    @unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
    def test_stored_once_unchanged_and_read_back(self) -> None:
        api, market = self.client(), f"T{uuid4().hex[:12]}"
        self.assertEqual(api.post(URL, json={"report": "{}"}).json()["detail"], "not_a_search_report")
        text = renamed(self.found, market)
        added = api.post(URL, json={"report": text})
        self.assertEqual((added.status_code, added.json()["added"]), (200, True), added.text)
        key = added.json()["campaign_hash"]
        self.assertEqual(api.post(URL, json={"report": text}).json(), {**added.json(), "added": False})
        # The same declaration with another outcome is a contradiction, never a second version.
        other = sealed(json.loads(text), lambda r: r["results"][0].update(score=9.9))
        refused = api.post(URL, json={"report": other})
        self.assertEqual((refused.status_code, refused.json()["detail"]), (409, "another_report_of_this_search_is_stored"))

        second = api.post(URL, json={"report": renamed(self.found, market, seed=2)}).json()["campaign_hash"]
        rows = {row["campaign_hash"]: row for row in api.get(URL).json()["searches"]}
        self.assertEqual([(rows[k]["same_prices"], rows[k]["uncounted"]) for k in (key, second)], [(1, 1), (1, 1)])
        one = api.get(f"{URL}/{key}").json()
        self.assertEqual((one["authority"], one["evidence_classification"]), ("RESEARCH_ONLY", "USER_PROVIDED_UNVERIFIED"))
        self.assertEqual([(item["campaign_hash"], item["uncounted"]) for item in one["related"]], [(second, True)])
        self.assertEqual((len(one["candidates"]), one["rejected"]["total"]), (self.found["candidates"], 6 - self.found["candidates"]))
        self.assertTrue(all(item["rules"] for item in one["candidates"]))
        self.assertIsNone(one["settings"]["funding"])
        funded = sealed(self.found, lambda r: (r.update(market=market), r["declaration"].update(market=market, funding="ab" * 32)))
        with_funding = api.post(URL, json={"report": funded}).json()["campaign_hash"]
        self.assertEqual(api.get(f"{URL}/{with_funding}").json()["settings"]["funding"], "ab" * 32)
        reason, count = next(iter(one["reasons"].items()))
        narrowed = api.get(f"{URL}/{key}", params={"reason": reason, "limit": 1}).json()["rejected"]
        self.assertEqual((narrowed["total"], len(narrowed["results"])), (count, 1))
        self.assertIn(reason, narrowed["results"][0]["reasons"])

        db = PostgresDatabase(DSN or "")
        self.addCleanup(db.close)
        for statement in ("UPDATE strategy_search_reports SET recorded_by='x' WHERE campaign_hash=%s", "DELETE FROM strategy_search_reports WHERE campaign_hash=%s"):
            with self.assertRaises(PersistenceError), db.transaction() as connection:
                connection.execute(statement, (key,))

    @unittest.skipUnless(DSN, "POSTGRES_TEST_DSN required")
    def test_access(self) -> None:
        api, unknown = self.client(), f"{URL}/{'0' * 64}"
        self.assertEqual((api.get(unknown).status_code, api.get(f"{URL}/x").status_code), (404, 422))
        body = {"report": renamed(self.silent, f"T{uuid4().hex[:12]}")}
        viewer = self.client(OperatorRole.VIEWER)
        self.assertEqual((viewer.get(URL).status_code, viewer.post(URL, json=body).status_code), (200, 403))
        bare = TestClient(api.app)
        self.assertEqual({bare.get(URL).status_code, bare.get(unknown).status_code, bare.post(URL, json=body).status_code}, {401})
        missing = self.client(configured=False)
        self.assertEqual({missing.get(URL).status_code, missing.post(URL, json=body).status_code}, {503})

    def client(self, role: OperatorRole = OperatorRole.OPERATOR, *, configured: bool = True) -> TestClient:
        db = PostgresDatabase(DSN or "")
        self.addCleanup(db.close)
        app = build_app(PlatformConfig(), SQLiteAuditStore(), OperatorAuthenticator(TOKEN, role=role), InMemoryRateLimiter(max_requests=500),
                        strategy_searches=PostgresStrategySearchesV1(db) if configured else None)
        return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})


if __name__ == "__main__":
    unittest.main()
