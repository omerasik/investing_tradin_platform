"""Opportunity review queue: composed, deterministic, fail-closed, never a ranking or recommendation."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID

from trade_platform.opportunity_review_v1 import (
    HOLDOUT_UNOPENED,
    MISSING_ACCOUNT,
    MISSING_NET_COST_ASSUMPTIONS,
    MISSING_VALUATION,
    MISSING_WATCHLIST_APPROVAL,
    SourceRead,
    assert_no_forbidden_keys_v1,
    build_opportunity_review_v1,
    read_opportunity_review_v1,
)
from trade_platform.research_terminal_read_model_v1 import (
    NOT_LOADED_ACCOUNT_POLICY,
    CandidateLifecycleView,
    CandidateLinksView,
    CandidateReadinessSectionView,
    CycleView,
    ExitCriteriaSectionView,
    LiveSignalView,
)
from trade_platform.research_watchlist_v1 import ResearchWatchlistV1, WatchEntryV1

NOW = datetime(2026, 9, 3, tzinfo=UTC)
FORBIDDEN = {"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"}
S1, S2 = UUID(int=1), UUID(int=2)
T1, T2 = UUID(int=11), UUID(int=12)


def _cycle(state: str = "UNOPENED") -> CycleView:
    return CycleView(cycle_id="cycle-2026-08-20", holdout_start=NOW, holdout_state=state,  # type: ignore[arg-type]
                     holdout_end_exclusive=None, opened_at=None, preregistrations={}, validated=False)


def _lifecycle(study: UUID, trial: UUID, label: str = "study") -> CandidateLifecycleView:
    return CandidateLifecycleView(
        links=CandidateLinksView(study_id=study, study_label=label, trial_id=trial, cycle_id="c", rerun_hash=None,
                                 walk_forward=[], preregistration_hash=None, preregistration_status=None,
                                 holdout_opened_for_this_preregistration=False, validation_hash=None,
                                 criteria_hash=None),
        claim="DECIMAL_SELECTION_ESTABLISHED", economics="GROSS_NON_PROMOTABLE",
        readiness=CandidateReadinessSectionView(stage="DECIMAL_SELECTION_ESTABLISHED", canonical_state=None,
                                                blockers=[], owner_gates=["OR-7"], evidence={"score": 1},
                                                assessment_hash="0" * 64),
        exit_criteria=ExitCriteriaSectionView(status="NOT_RECORDED", criteria_hash=None, recorded_at=None,
                                              authorized_by=None, authorized_on=None, unresolved=[], thresholds={},
                                              stage="X", evidence_inputs={}, blockers=[], refusals=[],
                                              owner_gates=["OR-11"]),
        evidence_not_loaded=[NOT_LOADED_ACCOUNT_POLICY], as_of=NOW)


def _signal(symbol: str, study: UUID, trial: UUID, when: datetime = NOW) -> LiveSignalView:
    return LiveSignalView(signal_id=UUID(int=99), symbol=symbol, authority="RESEARCH_WATCH",
                          claim="NOT_VALIDATED_RESEARCH_WATCH", target_from=0, target_to=1, bar_open_at=when,
                          decided_at=when, study_id=study, trial_id=trial, explanation={"order": "x"})


def _watchlist() -> ResearchWatchlistV1:
    return ResearchWatchlistV1("watch-one", (WatchEntryV1(S1, "a" * 64, T1, "SOLUSDT"),),
                               approved_by="owner", approved_on="2026-09-01")


def _build(**overrides: object):  # type: ignore[no-untyped-def]
    args: dict[str, object] = {
        "as_of": NOW, "limit": 10,
        "lifecycles": SourceRead([_lifecycle(S2, T2), _lifecycle(S1, T1)]),
        "signals": SourceRead([_signal("SOLUSDT", S1, T1), _signal("ETHUSDT", S2, T2)]),
        "watchlist": SourceRead(_watchlist()), "cycle": SourceRead(_cycle())}
    args.update(overrides)
    return build_opportunity_review_v1(**args)  # type: ignore[arg-type]


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return {str(k).lower() for k in value} | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


class OpportunityReviewTests(unittest.TestCase):
    def test_items_state_missing_evidence_and_no_forbidden_key(self) -> None:
        page = _build()
        self.assertEqual(page.state, "AVAILABLE")
        self.assertEqual([i.instrument for i in page.items], ["ETHUSDT", "SOLUSDT"])
        eth, sol = page.items
        self.assertEqual(sol.watchlist_status, "APPROVED_ACTIVE")
        self.assertEqual(eth.missing_evidence[0], MISSING_WATCHLIST_APPROVAL)
        self.assertNotIn(MISSING_WATCHLIST_APPROVAL, sol.missing_evidence)
        for code in (MISSING_ACCOUNT, MISSING_NET_COST_ASSUMPTIONS, HOLDOUT_UNOPENED, MISSING_VALUATION):
            self.assertIn(code, sol.missing_evidence)
        self.assertEqual(sol.authority, "NOT_VALIDATED")
        self.assertEqual(sol.evidence_class, "UNAVAILABLE")
        self.assertIn("OR-9", eth.owner_gates)
        dumped = json.loads(page.model_dump_json())
        self.assertFalse(_keys(dumped) & FORBIDDEN)
        self.assertNotIn("target_to", json.dumps(dumped))

    def test_synthetic_marker_wins_evidence_class(self) -> None:
        page = _build(lifecycles=SourceRead([_lifecycle(S1, T1, "demo SYNTHETIC_DEMO_ENGINEERING_EVIDENCE")]))
        sol = next(i for i in page.items if i.instrument == "SOLUSDT")
        self.assertEqual(sol.evidence_class, "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")

    def test_opened_holdout_clears_only_that_gap(self) -> None:
        sol = next(i for i in _build(cycle=SourceRead(_cycle("OPENED"))).items if i.instrument == "SOLUSDT")
        self.assertNotIn(HOLDOUT_UNOPENED, sol.missing_evidence)
        self.assertIn(MISSING_VALUATION, sol.missing_evidence)

    def test_unreadable_cycle_fails_closed_as_holdout_unopened(self) -> None:
        page = _build(cycle=SourceRead(None, "SOURCE_READ_FAILED"))
        self.assertIn("CYCLE_UNAVAILABLE", page.reasons)
        self.assertTrue(all(HOLDOUT_UNOPENED in i.missing_evidence for i in page.items))

    def test_empty_and_unavailable_are_explicit(self) -> None:
        page = _build(lifecycles=SourceRead(None, "SOURCE_READ_FAILED"), signals=SourceRead([]),
                      watchlist=SourceRead(None), cycle=SourceRead(None, "SOURCE_READ_FAILED"))
        self.assertEqual(page.state, "UNAVAILABLE")
        self.assertEqual(page.items, [])
        self.assertEqual(set(page.reasons), {
            "CANDIDATE_LIFECYCLES_UNAVAILABLE", "CYCLE_UNAVAILABLE", "NO_ACTIVE_WATCHLIST",
            "NO_CANDIDATE_OR_SIGNAL_IN_THE_STORED_EVIDENCE"})

    def test_missing_lifecycle_is_reported_not_assumed(self) -> None:
        page = _build(lifecycles=SourceRead([]))
        for item in page.items:
            self.assertIn("CANDIDATE_LIFECYCLE_NOT_LOADED", item.reasons)
            self.assertIn(MISSING_ACCOUNT, item.missing_evidence)
            self.assertIsNone(item.lifecycle_stage)

    def test_bounded_and_deterministic(self) -> None:
        first, second = _build(limit=1), _build(limit=1)
        self.assertEqual(first.model_dump_json(), second.model_dump_json())
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertTrue(first.truncated)
        self.assertEqual(first.returned, 1)
        self.assertEqual(len(first.content_hash), 64)
        self.assertNotEqual(first.content_hash, _build(limit=2).content_hash)
        for bad in (0, 101):
            with self.assertRaises(ValueError):
                _build(limit=bad)
        with self.assertRaises(ValueError):
            _build(as_of=datetime(2026, 9, 3, tzinfo=None))  # noqa: DTZ001

    def test_forbidden_key_guard(self) -> None:
        with self.assertRaises(ValueError):
            assert_no_forbidden_keys_v1({"items": [{"Score": 1}]})

    def test_reader_never_copies_exception_text(self) -> None:
        cursor = Mock()
        cursor.execute.side_effect = RuntimeError("secret-dsn-password")
        page = read_opportunity_review_v1(cursor, limit=5, now=NOW)
        self.assertEqual(page.state, "UNAVAILABLE")
        self.assertNotIn("secret", page.model_dump_json())
        self.assertIn("LIVE_SIGNALS_UNAVAILABLE", page.reasons)


if __name__ == "__main__":
    unittest.main()
