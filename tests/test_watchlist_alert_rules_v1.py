from __future__ import annotations

import ast
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from trade_platform import watchlist_alert_rules_v1 as m
from trade_platform.research_watchlist_v1 import ResearchWatchlistV1, WatchEntryV1

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _watchlist(approved: bool = True) -> ResearchWatchlistV1:
    entry = WatchEntryV1(uuid4(), "a" * 64, uuid4(), "ETHUSDT")
    return ResearchWatchlistV1("core-watch", (entry,), "owner" if approved else None,
                               "2026-01-01" if approved else None)


def _decision(**kw: object) -> m.OwnerAlertDecisionV1:
    base: dict[str, object] = {
        "alerts_enabled": True, "delivery_channel": "owner-inbox", "decided_by": "owner",
        "decided_on": "2026-01-02", "rule_kinds": tuple(m.RULE_KINDS_V1),
        "thresholds": {"max_data_age_seconds": 3600}}
    base.update(kw)
    return m.OwnerAlertDecisionV1(**base)  # type: ignore[arg-type]


class PlanTests(unittest.TestCase):
    def test_no_approval_and_no_decision_fail_closed(self) -> None:
        plan = m.build_alert_plan_v1(None, None)
        self.assertEqual(plan.status, "DRAFT")
        self.assertEqual(plan.reasons, (m.REASON_NO_APPROVAL, m.REASON_NOT_AUTHORIZED))
        self.assertEqual(plan.identity()["delivery_channel"], m.UNSET)

    def test_unapproved_watchlist(self) -> None:
        plan = m.build_alert_plan_v1(_watchlist(False), _decision())
        self.assertIn(m.REASON_NO_APPROVAL, plan.reasons)
        self.assertEqual(plan.status, "DRAFT")

    def test_channel_never_defaulted_and_enabled_must_be_true(self) -> None:
        for decision in (_decision(delivery_channel=None), _decision(alerts_enabled=None),
                         _decision(alerts_enabled=False), _decision(rule_kinds=())):
            plan = m.build_alert_plan_v1(_watchlist(), decision)
            self.assertIn(m.REASON_NOT_AUTHORIZED, plan.reasons)
            self.assertEqual(plan.status, "DRAFT")

    def test_unset_threshold_stays_draft(self) -> None:
        plan = m.build_alert_plan_v1(_watchlist(), _decision(thresholds={}))
        self.assertEqual(plan.status, "DRAFT")
        self.assertIn(m.REASON_THRESHOLD_UNSET, plan.reasons)
        stale = next(r for r in plan.rules if r["rule_kind"] == m.DATA_STALE)
        self.assertEqual(stale["thresholds"]["max_data_age_seconds"], m.UNSET)

    def test_complete_plan_is_inert_only(self) -> None:
        plan = m.build_alert_plan_v1(_watchlist(), _decision())
        self.assertEqual(plan.status, "INERT")
        self.assertEqual(plan.reasons, ())
        self.assertEqual(plan.identity()["delivery"], m.DELIVERY_V1)

    def test_determinism_and_hash_sensitivity(self) -> None:
        wl = _watchlist()
        a = m.build_alert_plan_v1(wl, _decision())
        b = m.build_alert_plan_v1(wl, _decision(rule_kinds=tuple(reversed(tuple(m.RULE_KINDS_V1)))))
        self.assertEqual(a.content_hash, b.content_hash)
        c = m.build_alert_plan_v1(wl, _decision(delivery_channel="other-channel"))
        self.assertNotEqual(a.content_hash, c.content_hash)

    def test_malformed_decisions_rejected(self) -> None:
        for bad in ({"rule_kinds": ("PRICE_ABOVE",)}, {"thresholds": {"price_level": 1}},
                    {"thresholds": {"max_data_age_seconds": 0}}, {"delivery_channel": "Bad Channel"},
                    {"decided_on": "nope"}, {"alerts_enabled": "yes"}):
            with self.assertRaises(m.WatchlistAlertRulesError):
                _decision(**bad)

    def test_catalog_is_evidence_state_only(self) -> None:
        for kind in m.RULE_KINDS_V1:
            for word in ("PRICE", "RETURN", "SIGNAL", "BUY", "SELL"):
                self.assertNotIn(word, kind)

    def test_forbidden_keys_absent(self) -> None:
        plan = m.build_alert_plan_v1(_watchlist(), _decision())
        m.assert_no_forbidden_keys_v1(plan.identity())
        with self.assertRaises(m.WatchlistAlertRulesError):
            m.assert_no_forbidden_keys_v1({"a": [{"Score": 1}]})


class EvaluatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = m.build_alert_plan_v1(_watchlist(), _decision())
        self.prev = m.EvidenceSnapshotV1(T0, T0 - timedelta(seconds=10), {"g1": "OPEN", "g2": "OPEN"},
                                         "r1", "UNOPENED", "c1", "w1")

    def test_draft_plan_evaluates_nothing(self) -> None:
        draft = m.build_alert_plan_v1(None, None)
        out = m.evaluate_alert_events_v1(draft, self.prev, self.prev)
        self.assertEqual(out["events"], [])
        self.assertEqual(out["reasons"], [m.REASON_PLAN_NOT_INERT])

    def test_missing_snapshot_fails_closed(self) -> None:
        out = m.evaluate_alert_events_v1(self.plan, None, self.prev)
        self.assertEqual((out["events"], out["reasons"]), ([], [m.REASON_SNAPSHOT_MISSING]))

    def test_no_change_no_events(self) -> None:
        self.assertEqual(m.evaluate_alert_events_v1(self.plan, self.prev, self.prev)["events"], [])

    def test_all_changes_detected(self) -> None:
        cur = m.EvidenceSnapshotV1(T0 + timedelta(hours=5), T0, {"g1": "CLOSED", "g3": "OPEN"},
                                   "r2", "OPENED", "c2", "w2")
        out = m.evaluate_alert_events_v1(self.plan, self.prev, cur)
        kinds = [e["rule_kind"] for e in out["events"]]
        self.assertEqual(sorted(set(kinds)), sorted(m.RULE_KINDS_V1))
        self.assertEqual(kinds.count(m.EVIDENCE_GATE_CHANGED), 3)
        self.assertTrue(all(e["delivery"] == m.DELIVERY_V1 for e in out["events"]))
        m.assert_no_forbidden_keys_v1(out)
        again = m.evaluate_alert_events_v1(self.plan, self.prev, cur)
        self.assertEqual(out["content_hash"], again["content_hash"])

    def test_unknown_data_age_is_stale_and_naive_time_rejected(self) -> None:
        cur = m.EvidenceSnapshotV1(T0, None, dict(self.prev.gate_states), "r1", "UNOPENED", "c1", "w1")
        events = m.evaluate_alert_events_v1(self.plan, self.prev, cur)["events"]
        self.assertEqual([e["rule_kind"] for e in events], [m.DATA_STALE])
        with self.assertRaises(m.WatchlistAlertRulesError):
            m.EvidenceSnapshotV1(datetime.fromisoformat("2026-01-01T00:00:00"))  # naive on purpose


class InertModuleTests(unittest.TestCase):
    def test_no_io_network_thread_or_module_level_calls(self) -> None:
        tree = ast.parse(Path(m.__file__).read_text(encoding="utf-8"))
        banned = {"socket", "threading", "subprocess", "requests", "httpx", "urllib", "sched", "asyncio",
                  "smtplib", "os", "time", "psycopg"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.assertFalse({a.name.split(".")[0] for a in node.names} & banned)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], banned)
                self.assertNotIn(node.module, {"trade_platform.persistence", ".persistence"})
        for node in tree.body:
            if isinstance(node, ast.Expr):
                self.assertIsInstance(node.value, ast.Constant)  # only the docstring
            self.assertNotIsInstance(node, (ast.Assert, ast.With, ast.For, ast.While))


if __name__ == "__main__":
    unittest.main()
