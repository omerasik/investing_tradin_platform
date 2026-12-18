"""Phase 3B-1 forward observation protocol: preregistration, mode identity and fail-closed verdicts.

Every protocol and checkpoint here is a FICTIONAL T0 fixture: no real candidate, threshold,
fee, fill model or market observation is encoded.
"""

import hashlib
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from trade_platform.forward_observation_protocol_v1 import (
    CLAIM_BY_MODE_V1,
    MISSING_PREFIX,
    PAUSED_AWAITING_OWNER,
    UNIT_RETURN,
    CheckOutcomeV1,
    EquityMarkBasisV1,
    ForwardObservationProtocolError,
    ForwardObservationProtocolV1,
    KillSwitchStateV1,
    ObservationCheckpointV1,
    ObservationThresholdsV1,
    OperatingModeV1,
    ProtocolSourceKindV1,
    ProtocolStatusV1,
    VerdictV1,
    evaluate_forward_observation_v1,
)

START = datetime(2026, 1, 5, tzinfo=UTC)
END = datetime(2026, 2, 5, tzinfo=UTC)
FILL_MODEL = hashlib.sha256(b"FICTIONAL fill model").hexdigest()
COST_POLICY = hashlib.sha256(b"FICTIONAL cost policy").hexdigest()
OTHER = hashlib.sha256(b"FICTIONAL other identity").hexdigest()


def thresholds(**changes: object) -> ObservationThresholdsV1:
    values: dict[str, object] = {
        "minimum_proven_coverage": Decimal("0.9"),
        "maximum_unproven_gap": timedelta(minutes=30),
        "maximum_market_data_age": timedelta(minutes=5),
        "equity_unit": UNIT_RETURN,
        "maximum_drawdown": Decimal("0.05"),
        "maximum_cost_per_side_bps": Decimal("7.5"),
        "maximum_unfilled_signals": 1,
        "maximum_chain_breaks": 0,
        "parity_settlement_window": timedelta(hours=2),
        "fill_model_hash": FILL_MODEL,
        "cost_policy_hash": COST_POLICY,
    }
    values.update(changes)
    return ObservationThresholdsV1(**values)  # type: ignore[arg-type]


def protocol(**changes: object) -> ForwardObservationProtocolV1:
    values: dict[str, object] = {
        "protocol_reference": "FICTIONAL-3B1-PROTOCOL",
        "source_kind": ProtocolSourceKindV1.FICTIONAL_FIXTURE,
        "operating_mode": OperatingModeV1.FORWARD_PAPER,
        "study_id": "fictional-study",
        "trial_id": "fictional-trial-1",
        "symbol": "FICTIONALUSDT",
        "observation_start": START,
        "observation_end": END,
        "declared_at": START - timedelta(days=2),
        "thresholds": thresholds(),
        "authorized_by": "FICTIONAL owner",
        "authorized_on": START - timedelta(days=1),
    }
    values.update(changes)
    return ForwardObservationProtocolV1(**values)  # type: ignore[arg-type]


def draft() -> ForwardObservationProtocolV1:
    return protocol(thresholds=ObservationThresholdsV1(), authorized_by=None, authorized_on=None)


def checkpoint(proto: ForwardObservationProtocolV1, *, as_of: datetime | None = None, sequence: int = 0,
               previous: ObservationCheckpointV1 | None = None, **changes: object) -> ObservationCheckpointV1:
    at = as_of or START + timedelta(days=1)
    elapsed = min(at, proto.observation_end) - proto.observation_start
    values: dict[str, object] = {
        "protocol_content_hash": proto.content_hash,
        "operating_mode": proto.operating_mode,
        "fictional": proto.fictional,
        "study_id": proto.study_id,
        "trial_id": proto.trial_id,
        "symbol": proto.symbol,
        "sequence": sequence,
        "previous_checkpoint_hash": None if previous is None else previous.content_hash,
        "as_of": at,
        "latest_evidence_at": at,
        "kill_switch_state": KillSwitchStateV1.INACTIVE,
        "proven_duration": elapsed,
        "longest_unproven_gap": timedelta(0),
        "latest_market_knowledge_at": at - timedelta(minutes=1),
        "equity_unit": UNIT_RETURN,
        "equity_mark_basis": EquityMarkBasisV1.PROVEN_BAR_MARK,
        "peak_equity": Decimal("0.02"),
        "current_equity": Decimal("0.01"),
        "closed_round_trips": 2,
        "observed_cost_per_side_bps": Decimal("5"),
        "unfilled_signals": 0,
        "chain_breaks": 0,
        "parity_assessed_through": at - timedelta(hours=1),
        "parity_pass": 4,
        "parity_fail": 0,
        "parity_incomplete": 0,
        "fill_model_hash": FILL_MODEL,
        "cost_policy_hash": COST_POLICY,
    }
    values.update(changes)
    return ObservationCheckpointV1(**values)  # type: ignore[arg-type]


def evaluate_one(proto: ForwardObservationProtocolV1, **changes: object):
    return evaluate_forward_observation_v1(proto, [checkpoint(proto, **changes)])[0]


def outcome(evaluation, name: str) -> tuple[CheckOutcomeV1, str]:
    check = next(item for item in evaluation.checks if item.check == name)
    return check.outcome, check.reason


class ProtocolConstructionTests(unittest.TestCase):
    def test_authorized_protocol_is_deterministic_and_content_addressed(self) -> None:
        first, second = protocol(), protocol()
        self.assertEqual(first.status, ProtocolStatusV1.AUTHORIZED)
        self.assertEqual(first.content_hash, second.content_hash)
        self.assertEqual(first.protocol_id, second.protocol_id)
        self.assertTrue(first.identity()["fictional"])
        changed = protocol(thresholds=thresholds(maximum_chain_breaks=1))
        self.assertNotEqual(first.content_hash, changed.content_hash)

    def test_draft_lists_every_missing_owner_slot(self) -> None:
        proto = draft()
        self.assertEqual(proto.status, ProtocolStatusV1.DRAFT)
        self.assertEqual(len(proto.missing()), 11)
        self.assertIn(f"{MISSING_PREFIX}FILL_MODEL_HASH", proto.missing())
        self.assertIn(f"{MISSING_PREFIX}MINIMUM_PROVEN_COVERAGE", proto.missing())

    def test_threshold_without_authorization_is_refused(self) -> None:
        with self.assertRaisesRegex(ForwardObservationProtocolError, "threshold_without_owner_authorization"):
            protocol(thresholds=ObservationThresholdsV1(maximum_chain_breaks=0), authorized_by=None, authorized_on=None)

    def test_authorization_of_an_incomplete_set_is_refused(self) -> None:
        with self.assertRaisesRegex(ForwardObservationProtocolError,
                                    "authorization_with_missing_threshold:MISSING_OWNER_FORWARD_FILL_MODEL_HASH"):
            protocol(thresholds=thresholds(fill_model_hash=None))
        with self.assertRaisesRegex(ForwardObservationProtocolError, "authorization_requires_by_and_on"):
            protocol(authorized_on=None)

    def test_thresholds_must_be_fixed_before_observation_starts(self) -> None:
        with self.assertRaisesRegex(ForwardObservationProtocolError, "protocol_declared_after_observation_start"):
            protocol(declared_at=START + timedelta(seconds=1))
        with self.assertRaisesRegex(ForwardObservationProtocolError, "authorized_after_observation_start"):
            protocol(authorized_on=START + timedelta(microseconds=1))
        with self.assertRaisesRegex(ForwardObservationProtocolError, "authorized_before_declaration"):
            protocol(authorized_on=START - timedelta(days=3))
        with self.assertRaisesRegex(ForwardObservationProtocolError, "observation_end_must_follow_start"):
            protocol(observation_end=START)

    def test_fictional_source_and_reference_must_agree(self) -> None:
        with self.assertRaisesRegex(ForwardObservationProtocolError, "fictional_reference_must_match"):
            protocol(protocol_reference="REAL-PROTOCOL")
        with self.assertRaisesRegex(ForwardObservationProtocolError, "fictional_reference_must_match"):
            protocol(source_kind=ProtocolSourceKindV1.OWNER_PREREGISTRATION)

    def test_values_are_validated_never_rounded(self) -> None:
        cases = {
            "minimum_proven_coverage_off_quantum": {"minimum_proven_coverage": Decimal("0.9000000000001")},
            "minimum_proven_coverage_out_of_range": {"minimum_proven_coverage": Decimal("1.1")},
            "maximum_drawdown_out_of_range": {"maximum_drawdown": Decimal("0")},
            "maximum_chain_breaks_must_be_a_nonnegative_integer": {"maximum_chain_breaks": True},
            "maximum_unproven_gap_must_be_a_positive_duration": {"maximum_unproven_gap": timedelta(0)},
            "fill_model_hash_must_be_64_lowercase_hex": {"fill_model_hash": "ABC"},
            "equity_unit_must_be_unit_return_or_currency_code": {"equity_unit": "dollars"},
        }
        for code, change in cases.items():
            with self.subTest(code=code), self.assertRaisesRegex(ForwardObservationProtocolError, code):
                thresholds(**change)
        with self.assertRaisesRegex(ForwardObservationProtocolError, "observation_start_must_be_timezone_aware"):
            protocol(observation_start=datetime(2026, 1, 5))


class VerdictTests(unittest.TestCase):
    def test_complete_evidence_within_limits_continues(self) -> None:
        proto = protocol()
        evaluation = evaluate_one(proto)
        self.assertEqual(evaluation.verdict, VerdictV1.CONTINUE)
        self.assertEqual(evaluation.reasons, ())
        self.assertTrue(all(check.outcome is CheckOutcomeV1.WITHIN for check in evaluation.checks))
        self.assertEqual(evaluation.claim, CLAIM_BY_MODE_V1[OperatingModeV1.FORWARD_PAPER])
        again = evaluate_one(protocol())
        self.assertEqual(evaluation.content_hash, again.content_hash)
        self.assertEqual(evaluation.evaluation_id, again.evaluation_id)

    def test_draft_protocol_is_incomplete_but_still_shows_breaches(self) -> None:
        proto = draft()
        evaluation = evaluate_one(proto)
        self.assertEqual(evaluation.verdict, VerdictV1.INCOMPLETE)
        self.assertTrue(set(proto.missing()) <= set(evaluation.reasons))
        paused = evaluate_one(proto, kill_switch_state=KillSwitchStateV1.ACTIVE)
        self.assertEqual(paused.verdict, VerdictV1.PAUSE)
        self.assertIn("KILL_SWITCH_ACTIVE", paused.reasons)
        failed = evaluate_one(proto, parity_fail=1)
        self.assertEqual(failed.verdict, VerdictV1.PAUSE)
        self.assertIn("LIVE_REPLAY_PARITY_FAILED", failed.reasons)

    def test_gate_g1_unknown_kill_switch_state_is_incomplete(self) -> None:
        evaluation = evaluate_one(protocol(), kill_switch_state=KillSwitchStateV1.UNKNOWN)
        self.assertEqual(evaluation.verdict, VerdictV1.INCOMPLETE)
        self.assertEqual(outcome(evaluation, "kill_switch"), (CheckOutcomeV1.MISSING_EVIDENCE, "KILL_SWITCH_STATE_UNKNOWN"))

    def test_gate_g2_fill_price_marks_cannot_show_drawdown_within_limit(self) -> None:
        proto = protocol()
        coarse = evaluate_one(proto, equity_mark_basis=EquityMarkBasisV1.FILL_PRICE_ONLY)
        self.assertEqual(coarse.verdict, VerdictV1.INCOMPLETE)
        self.assertEqual(outcome(coarse, "drawdown"), (CheckOutcomeV1.MISSING_EVIDENCE, "DRAWDOWN_NOT_MARKED_TO_MARKET"))
        shown = evaluate_one(proto, equity_mark_basis=EquityMarkBasisV1.FILL_PRICE_ONLY,
                             peak_equity=Decimal("0.1"), current_equity=Decimal("0.04"))
        self.assertEqual(shown.verdict, VerdictV1.PAUSE)
        self.assertEqual(outcome(shown, "drawdown")[1], "DRAWDOWN_ABOVE_MAXIMUM")
        at_limit = evaluate_one(proto, peak_equity=Decimal("0.1"), current_equity=Decimal("0.05"))
        self.assertEqual(at_limit.verdict, VerdictV1.CONTINUE)

    def test_gate_g3_fill_model_must_be_the_preregistered_one(self) -> None:
        proto = protocol()
        undeclared = evaluate_one(proto, fill_model_hash=None)
        self.assertEqual(undeclared.verdict, VerdictV1.INCOMPLETE)
        self.assertIn("FILL_MODEL_UNDECLARED", undeclared.reasons)
        changed = evaluate_one(proto, fill_model_hash=OTHER)
        self.assertEqual(changed.verdict, VerdictV1.PAUSE)
        self.assertIn("FILL_MODEL_CHANGED", changed.reasons)

    def test_parity_must_keep_up_with_settled_signals(self) -> None:
        proto = protocol()
        lagging = evaluate_one(proto, parity_assessed_through=START + timedelta(hours=21, minutes=59))
        self.assertEqual(outcome(lagging, "parity_settlement")[1], "PARITY_EVIDENCE_LAGGING")
        self.assertEqual(lagging.verdict, VerdictV1.INCOMPLETE)
        pending = evaluate_one(proto, parity_incomplete=1)
        self.assertEqual(pending.verdict, VerdictV1.INCOMPLETE)
        self.assertIn("PARITY_INCOMPLETE_FOR_SETTLED_SIGNALS", pending.reasons)
        missing = evaluate_one(proto, parity_assessed_through=None, parity_pass=None, parity_fail=None, parity_incomplete=None)
        self.assertEqual(missing.verdict, VerdictV1.INCOMPLETE)
        self.assertIn("PARITY_EVIDENCE_MISSING", missing.reasons)

    def test_coverage_is_compared_exactly(self) -> None:
        proto = protocol()
        elapsed = timedelta(days=1)
        exact = evaluate_one(proto, proven_duration=elapsed * 9 / 10)
        self.assertEqual(outcome(exact, "proven_coverage")[0], CheckOutcomeV1.WITHIN)
        short = evaluate_one(proto, proven_duration=elapsed * 9 / 10 - timedelta(microseconds=1))
        self.assertEqual(short.verdict, VerdictV1.PAUSE)
        self.assertIn("PROVEN_COVERAGE_BELOW_MINIMUM", short.reasons)
        absent = evaluate_one(proto, proven_duration=None)
        self.assertEqual(absent.verdict, VerdictV1.INCOMPLETE)

    def test_gaps_staleness_and_counts_pause(self) -> None:
        proto = protocol()
        cases = {
            "UNPROVEN_GAP_ABOVE_MAXIMUM": {"longest_unproven_gap": timedelta(minutes=31)},
            "MARKET_DATA_STALE": {"latest_market_knowledge_at": START + timedelta(days=1, minutes=-6)},
            "UNFILLED_SIGNALS_ABOVE_MAXIMUM": {"unfilled_signals": 2},
            "CHAIN_BREAKS_ABOVE_MAXIMUM": {"chain_breaks": 1},
        }
        for reason, change in cases.items():
            with self.subTest(reason=reason):
                evaluation = evaluate_one(proto, **change)
                self.assertEqual(evaluation.verdict, VerdictV1.PAUSE)
                self.assertIn(reason, evaluation.reasons)

    def test_costs_follow_the_preregistered_policy(self) -> None:
        proto = protocol()
        none_yet = evaluate_one(proto, closed_round_trips=0, observed_cost_per_side_bps=None)
        self.assertEqual(none_yet.verdict, VerdictV1.CONTINUE)
        self.assertEqual(outcome(none_yet, "cost_per_side")[1], "NO_CLOSED_ROUND_TRIP_YET")
        unobserved = evaluate_one(proto, observed_cost_per_side_bps=None)
        self.assertEqual(unobserved.verdict, VerdictV1.INCOMPLETE)
        self.assertIn("COST_NOT_OBSERVED", unobserved.reasons)
        above = evaluate_one(proto, observed_cost_per_side_bps=Decimal("7.500000000001"))
        self.assertEqual(above.verdict, VerdictV1.PAUSE)
        self.assertIn("COST_ABOVE_PREREGISTERED_MAXIMUM", above.reasons)
        changed = evaluate_one(proto, cost_policy_hash=OTHER)
        self.assertEqual(changed.verdict, VerdictV1.PAUSE)
        self.assertIn("COST_POLICY_CHANGED", changed.reasons)
        with self.assertRaisesRegex(ForwardObservationProtocolError, "observed_cost_without_closed_round_trip"):
            checkpoint(proto, closed_round_trips=0)

    def test_a_checkpoint_after_the_window_pauses(self) -> None:
        proto = protocol()
        evaluation = evaluate_one(proto, as_of=END + timedelta(minutes=1))
        self.assertEqual(evaluation.verdict, VerdictV1.PAUSE)
        self.assertIn("OBSERVATION_WINDOW_ENDED", evaluation.reasons)

    def test_pause_latches_for_the_rest_of_the_timeline(self) -> None:
        proto = protocol()
        first = checkpoint(proto)
        second = checkpoint(proto, as_of=START + timedelta(days=2), sequence=1, previous=first, chain_breaks=1)
        third = checkpoint(proto, as_of=START + timedelta(days=3), sequence=2, previous=second)
        evaluations = evaluate_forward_observation_v1(proto, [first, second, third])
        self.assertEqual([item.verdict for item in evaluations], [VerdictV1.CONTINUE, VerdictV1.PAUSE, VerdictV1.PAUSE])
        self.assertEqual(evaluations[2].paused_by_checkpoint_hash, second.content_hash)
        self.assertIn(PAUSED_AWAITING_OWNER, evaluations[2].reasons)
        self.assertNotIn(PAUSED_AWAITING_OWNER, evaluations[1].reasons)
        self.assertIsNone(evaluations[0].paused_by_checkpoint_hash)

    def test_every_mode_carries_its_own_claim(self) -> None:
        for mode in OperatingModeV1:
            with self.subTest(mode=mode):
                proto = protocol(operating_mode=mode)
                evaluation = evaluate_one(proto)
                self.assertEqual(evaluation.claim, CLAIM_BY_MODE_V1[mode])
                self.assertEqual(evaluation.identity()["operating_mode"], mode.value)
        self.assertNotEqual(protocol().content_hash, protocol(operating_mode=OperatingModeV1.HISTORICAL_REPLAY).content_hash)


class RefusalTests(unittest.TestCase):
    def test_checkpoint_must_belong_to_its_protocol(self) -> None:
        proto = protocol()
        replay = protocol(operating_mode=OperatingModeV1.HISTORICAL_REPLAY)
        cases = {
            "checkpoint_names_another_protocol": checkpoint(proto, protocol_content_hash=OTHER),
            "operating_mode_mismatch": checkpoint(replay, protocol_content_hash=proto.content_hash),
            "fictional_flag_mismatch": checkpoint(proto, fictional=False),
            "checkpoint_subject_mismatch": checkpoint(proto, symbol="FICTIONALOTHER"),
            "checkpoint_before_observation_start": checkpoint(proto, as_of=START - timedelta(seconds=1),
                                                              proven_duration=None, longest_unproven_gap=None),
            "proven_duration_exceeds_elapsed_observation": checkpoint(proto, proven_duration=timedelta(days=2)),
        }
        for code, point in cases.items():
            with self.subTest(code=code), self.assertRaisesRegex(ForwardObservationProtocolError, code):
                evaluate_forward_observation_v1(proto, [point])
        with self.assertRaisesRegex(ForwardObservationProtocolError, "equity_unit_mismatch"):
            evaluate_one(proto, equity_unit="EUR")
        with self.assertRaisesRegex(ForwardObservationProtocolError, "checkpoint_timeline_empty"):
            evaluate_forward_observation_v1(proto, [])

    def test_the_timeline_is_a_contiguous_hash_chain(self) -> None:
        proto = protocol()
        first = checkpoint(proto)
        second = checkpoint(proto, as_of=START + timedelta(days=2), sequence=1, previous=first)
        with self.assertRaisesRegex(ForwardObservationProtocolError, "checkpoint_sequence_not_contiguous"):
            evaluate_forward_observation_v1(proto, [second])
        forged = replace(first, chain_breaks=3)
        with self.assertRaisesRegex(ForwardObservationProtocolError, "checkpoint_chain_broken"):
            evaluate_forward_observation_v1(proto, [forged, second])
        same_time = checkpoint(proto, sequence=1, previous=first)
        with self.assertRaisesRegex(ForwardObservationProtocolError, "checkpoint_as_of_not_increasing"):
            evaluate_forward_observation_v1(proto, [first, same_time])
        with self.assertRaisesRegex(ForwardObservationProtocolError, "previous_checkpoint_hash_iff_sequence_after_zero"):
            checkpoint(proto, sequence=1)

    def test_look_ahead_and_inconsistent_evidence_are_refused(self) -> None:
        proto = protocol()
        at = START + timedelta(days=1)
        cases = {
            "evidence_known_after_as_of": {"latest_evidence_at": at + timedelta(microseconds=1)},
            "latest_market_knowledge_at_after_as_of": {"latest_market_knowledge_at": at + timedelta(seconds=1)},
            "parity_assessed_through_after_as_of": {"parity_assessed_through": at + timedelta(seconds=1)},
            "current_equity_above_peak": {"current_equity": Decimal("0.03")},
            "equity_evidence_must_be_complete_or_absent": {"peak_equity": None},
            "parity_evidence_must_be_complete_or_absent": {"parity_fail": None},
            "peak_equity_off_quantum": {"peak_equity": Decimal("0.0200000000001")},
            "unfilled_signals_must_be_a_nonnegative_integer": {"unfilled_signals": -1},
            "kill_switch_state_invalid": {"kill_switch_state": "INACTIVE"},
        }
        for code, change in cases.items():
            with self.subTest(code=code), self.assertRaisesRegex(ForwardObservationProtocolError, code):
                checkpoint(proto, **change)


if __name__ == "__main__":
    unittest.main()
