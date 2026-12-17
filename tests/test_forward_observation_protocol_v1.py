"""Tests for forward_observation_protocol_v1 (offline, FICTIONAL fixtures only)."""

from __future__ import annotations

import ast
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from trade_platform import forward_observation_protocol_v1 as m
from trade_platform.forward_observation_protocol_v1 import (
    CLAIM_V1,
    NOT_ACTIVATABLE_IN_THIS_MODULE,
    EvaluationStateV1,
    ForwardObservationProtocolError,
    ForwardObservationProtocolV1,
    GateEvidenceV1,
    MandatoryGateV1,
    ObservationModeV1,
    ObservationRecordV1,
    ObservedEventV1,
    ProtocolStatusV1,
    evaluate_observation_v1,
)

H = {k: c * 64 for k, c in (("s", "a"), ("d", "b"), ("r", "c"), ("x", "d"))}
T0 = datetime(2030, 1, 1, tzinfo=UTC)
MIN = timedelta(minutes=1)
SRC = Path(m.__file__).read_text(encoding="utf-8")


def protocol(**over: object) -> ForwardObservationProtocolV1:
    base: dict[str, object] = {
        "name": "FICTIONAL protocol", "protocol_version": "1",
        "mode": ObservationModeV1.FORWARD_SIGNAL_OBSERVATION,
        "strategy_ref": H["s"], "dataset_ref": H["d"], "risk_policy_ref": H["r"],
        "preregistered_at": T0 - timedelta(days=1), "window_start": T0, "window_end": T0 + 10 * MIN,
        "bar_interval_seconds": 60, "threshold_quantum": Decimal("0.01"),
        "minimum_coverage_ratio": Decimal("0.80"), "maximum_gap_run_bars": 2,
        "maximum_data_age_seconds": 120, "maximum_drawdown": Decimal("0.10"),
        "maximum_daily_loss": Decimal("0.05"),
    }
    base.update(over)
    return ForwardObservationProtocolV1(**base)  # type: ignore[arg-type]


def gates() -> tuple[GateEvidenceV1, ...]:
    return tuple(GateEvidenceV1(g, H["x"], "fictional-slice") for g in MandatoryGateV1)


def events(n: int = 10, skip: tuple[int, ...] = (), delay: timedelta = timedelta(seconds=5)) -> tuple[ObservedEventV1, ...]:
    return tuple(
        ObservedEventV1(f"e{k}", T0 + k * MIN, T0 + (k + 1) * MIN + delay) for k in range(n) if k not in skip
    )


def record(**over: object) -> ObservationRecordV1:
    base: dict[str, object] = {
        "mode": ObservationModeV1.FORWARD_SIGNAL_OBSERVATION, "strategy_ref": H["s"], "dataset_ref": H["d"],
        "risk_policy_ref": H["r"], "as_of": T0 + 10 * MIN + timedelta(seconds=30), "events": events(),
        "kill_switch_asserted": False, "observed_maximum_drawdown": Decimal("0.02"),
        "observed_maximum_daily_loss": Decimal("0.01"), "gate_evidence": gates(),
    }
    base.update(over)
    return ObservationRecordV1(**base)  # type: ignore[arg-type]


class IdentityTests(unittest.TestCase):
    def test_trailing_zeros_and_value_equal_decimals_hash_identically(self) -> None:
        a = protocol(maximum_drawdown=Decimal("0.10"), threshold_quantum=Decimal("0.01"))
        b = protocol(maximum_drawdown=Decimal("0.1"), threshold_quantum=Decimal("0.010"))
        self.assertEqual(a.content_hash, b.content_hash)
        self.assertEqual(a.protocol_id, b.protocol_id)

    def test_different_threshold_changes_identity(self) -> None:
        self.assertNotEqual(protocol().content_hash, protocol(maximum_drawdown=Decimal("0.11")).content_hash)

    def test_record_event_ordering_does_not_change_identity(self) -> None:
        ev = events()
        r1, r2 = record(events=ev), record(events=tuple(reversed(ev)))
        self.assertEqual(evaluate_observation_v1(protocol(), r1).evaluation_hash,
                         evaluate_observation_v1(protocol(), r2).evaluation_hash)

    def test_gate_evidence_ordering_does_not_change_identity(self) -> None:
        r1, r2 = record(gate_evidence=gates()), record(gate_evidence=tuple(reversed(gates())))
        self.assertEqual(r1.identity(), r2.identity())

    def test_identity_carries_gates_and_non_activation(self) -> None:
        ident = protocol().identity()
        self.assertEqual(ident["activation"], NOT_ACTIVATABLE_IN_THIS_MODULE)
        self.assertEqual(len(ident["required_gates"]), 3)


class ConfigurationTests(unittest.TestCase):
    def test_every_missing_owner_field_is_unconfigured(self) -> None:
        for name in m.PROTOCOL_FIELDS_V1:
            with self.subTest(name=name):
                # a stated threshold with no quantum is refused outright (see below)
                extra = {"minimum_coverage_ratio": None, "maximum_drawdown": None, "maximum_daily_loss": None}
                p = protocol(**{name: None, **(extra if name == "threshold_quantum" else {})})
                self.assertIs(p.status, ProtocolStatusV1.UNCONFIGURED)
                self.assertIn(f"MISSING_OWNER_{name.upper()}", p.missing)
                result = evaluate_observation_v1(p, record())
                self.assertIs(result.state, EvaluationStateV1.UNCONFIGURED)
                self.assertEqual(result.missing_owner_fields, p.missing)

    def test_empty_protocol_is_unconfigured_with_all_fields_missing(self) -> None:
        p = ForwardObservationProtocolV1(name="FICTIONAL empty", protocol_version="1")
        self.assertEqual(len(p.missing), len(m.PROTOCOL_FIELDS_V1))

    def test_quantum_refusal_is_not_silent_rounding(self) -> None:
        for name in ("maximum_drawdown", "maximum_daily_loss", "minimum_coverage_ratio"):
            with self.subTest(name=name), self.assertRaisesRegex(ForwardObservationProtocolError, f"{name}_off_quantum"):
                protocol(**{name: Decimal("0.123")})

    def test_threshold_without_quantum_refused(self) -> None:
        with self.assertRaisesRegex(ForwardObservationProtocolError, "threshold_stated_without_a_quantum"):
            protocol(threshold_quantum=None)

    def test_bad_inputs_refused(self) -> None:
        cases = [
            {"strategy_ref": "nothex"}, {"mode": "FORWARD"}, {"window_start": datetime(2030, 1, 1)},
            {"window_end": T0}, {"bar_interval_seconds": 7}, {"bar_interval_seconds": 0},
            {"maximum_drawdown": Decimal("0")}, {"maximum_drawdown": 0.1},
            {"minimum_coverage_ratio": Decimal("1.50")}, {"maximum_gap_run_bars": True},
            {"preregistered_at": T0 + MIN}, {"name": " x"},
            {"window_end": T0 + 1000000 * MIN},
        ]
        for over in cases:
            with self.subTest(over=over), self.assertRaises(ForwardObservationProtocolError):
                protocol(**over)

    def test_no_mode_means_orders_activation_or_live(self) -> None:
        for mode in ObservationModeV1:
            for word in ("ORDER", "LIVE", "ACTIVAT", "EXECUT", "PAPER_RUN"):
                self.assertNotIn(word, mode.value)


class EvaluationTests(unittest.TestCase):
    def test_clean_record_is_only_no_pause_condition_and_never_activation(self) -> None:
        r = evaluate_observation_v1(protocol(), record())
        self.assertIs(r.state, EvaluationStateV1.NO_PAUSE_CONDITION_OBSERVED)
        self.assertEqual((r.pause_reasons, r.incomplete_reasons), ((), ()))
        self.assertTrue(r.window_complete)
        self.assertEqual((r.expected_bar_count, r.due_bar_count, r.observed_due_bar_count), (10, 10, 10))
        self.assertEqual(r.claim, CLAIM_V1)
        self.assertEqual(r.activation, NOT_ACTIVATABLE_IN_THIS_MODULE)

    def test_determinism(self) -> None:
        a, b = evaluate_observation_v1(protocol(), record()), evaluate_observation_v1(protocol(), record())
        self.assertEqual(a, b)
        self.assertEqual(a.evaluation_id, b.evaluation_id)

    def test_every_missing_input_is_incomplete(self) -> None:
        fields = ("mode", "strategy_ref", "dataset_ref", "risk_policy_ref", "as_of", "events",
                  "kill_switch_asserted", "observed_maximum_drawdown", "observed_maximum_daily_loss",
                  "gate_evidence")
        for name in fields:
            with self.subTest(name=name):
                r = evaluate_observation_v1(protocol(), record(**{name: None}))
                self.assertIs(r.state, EvaluationStateV1.INCOMPLETE)
                self.assertIn(f"MISSING_INPUT_{name.upper()}", r.incomplete_reasons)

    def test_missing_each_gate_is_incomplete(self) -> None:
        for gate in MandatoryGateV1:
            with self.subTest(gate=gate):
                kept = tuple(g for g in gates() if g.gate is not gate)
                r = evaluate_observation_v1(protocol(), record(gate_evidence=kept))
                self.assertIs(r.state, EvaluationStateV1.INCOMPLETE)
                self.assertIn(f"MISSING_GATE_EVIDENCE_{gate.value[:2]}", r.incomplete_reasons)

    def test_kill_switch_pauses(self) -> None:
        r = evaluate_observation_v1(protocol(), record(kill_switch_asserted=True))
        self.assertIs(r.state, EvaluationStateV1.PAUSE)
        self.assertIn("KILL_SWITCH_ASSERTED", r.pause_reasons)

    def test_identity_and_mode_mismatch_pause(self) -> None:
        for name, value, code in (
            ("strategy_ref", "e" * 64, "STRATEGY_REF_MISMATCH"),
            ("dataset_ref", "e" * 64, "DATASET_REF_MISMATCH"),
            ("risk_policy_ref", "e" * 64, "RISK_POLICY_REF_MISMATCH"),
            ("mode", ObservationModeV1.HISTORICAL_REPLAY_OBSERVATION, "MODE_MISMATCH"),
        ):
            with self.subTest(name=name):
                r = evaluate_observation_v1(protocol(), record(**{name: value}))
                self.assertIs(r.state, EvaluationStateV1.PAUSE)
                self.assertIn(code, r.pause_reasons)

    def test_drawdown_and_daily_loss_above_limit_pause_equal_does_not(self) -> None:
        r = evaluate_observation_v1(protocol(), record(observed_maximum_drawdown=Decimal("0.11")))
        self.assertIn("DRAWDOWN_ABOVE_LIMIT", r.pause_reasons)
        r = evaluate_observation_v1(protocol(), record(observed_maximum_daily_loss=Decimal("0.06")))
        self.assertIn("DAILY_LOSS_ABOVE_LIMIT", r.pause_reasons)
        r = evaluate_observation_v1(protocol(), record(observed_maximum_drawdown=Decimal("0.10")))
        self.assertIs(r.state, EvaluationStateV1.NO_PAUSE_CONDITION_OBSERVED)

    def test_observed_value_off_quantum_refused(self) -> None:
        with self.assertRaisesRegex(ForwardObservationProtocolError, "observed_maximum_drawdown_off_quantum"):
            evaluate_observation_v1(protocol(), record(observed_maximum_drawdown=Decimal("0.021")))

    def test_gap_is_incomplete_and_never_bridged(self) -> None:
        r = evaluate_observation_v1(protocol(), record(events=events(skip=(4,))))
        self.assertIs(r.state, EvaluationStateV1.INCOMPLETE)
        self.assertIn("GAP_OBSERVED", r.incomplete_reasons)
        self.assertEqual(r.gap_runs, (("2030-01-01T00:04:00Z", 1),))
        self.assertEqual(r.observed_due_bar_count, 9)

    def test_gap_run_above_limit_pauses(self) -> None:
        r = evaluate_observation_v1(protocol(), record(events=events(skip=(3, 4, 5))))
        self.assertIn("GAP_RUN_ABOVE_LIMIT", r.pause_reasons)
        self.assertIn("COVERAGE_BELOW_MINIMUM", r.pause_reasons)

    def test_coverage_below_minimum_pauses(self) -> None:
        r = evaluate_observation_v1(protocol(maximum_gap_run_bars=5), record(events=events(skip=(1, 4, 7))))
        self.assertIn("COVERAGE_BELOW_MINIMUM", r.pause_reasons)
        self.assertNotIn("GAP_RUN_ABOVE_LIMIT", r.pause_reasons)

    def test_no_events_fails_closed(self) -> None:
        r = evaluate_observation_v1(protocol(), record(events=()))
        self.assertIs(r.state, EvaluationStateV1.PAUSE)
        self.assertIn("MISSING_INPUT_EVENTS", r.incomplete_reasons)

    def test_duplicate_event_id_and_duplicate_bar_pause(self) -> None:
        ev = events()
        same_id = ev + (ObservedEventV1("e3", T0 + 3 * MIN, T0 + 4 * MIN + timedelta(seconds=9)),)
        same_bar = ev + (ObservedEventV1("dup", T0 + 3 * MIN, T0 + 4 * MIN + timedelta(seconds=9)),)
        for evs in (same_id, same_bar):
            r = evaluate_observation_v1(protocol(), record(events=evs))
            self.assertIs(r.state, EvaluationStateV1.PAUSE)
            self.assertIn("DUPLICATE_EVENT", r.pause_reasons)

    def test_lookahead_refused(self) -> None:
        late = replace(events()[9], received_at=T0 + 20 * MIN)
        r = evaluate_observation_v1(protocol(), record(events=events()[:9] + (late,)))
        self.assertIn("LOOKAHEAD_VIOLATION", r.pause_reasons)
        before_close = events()[:9] + (ObservedEventV1("e9", T0 + 9 * MIN, T0 + 9 * MIN + timedelta(seconds=10)),)
        r = evaluate_observation_v1(protocol(), record(events=before_close))
        self.assertIn("LOOKAHEAD_VIOLATION", r.pause_reasons)
        self.assertIs(r.state, EvaluationStateV1.PAUSE)

    def test_as_of_before_preregistration_pauses(self) -> None:
        r = evaluate_observation_v1(protocol(), record(as_of=T0 - timedelta(days=2), events=()))
        self.assertIn("AS_OF_BEFORE_PREREGISTRATION", r.pause_reasons)

    def test_late_event_pauses(self) -> None:
        r = evaluate_observation_v1(protocol(), record(events=events(delay=timedelta(seconds=121))))
        self.assertIn("LATE_EVENT", r.pause_reasons)

    def test_stale_data_pauses_mid_window(self) -> None:
        as_of = T0 + 8 * MIN
        evs = tuple(e for e in events() if e.received_at <= as_of - timedelta(seconds=200))
        r = evaluate_observation_v1(protocol(), record(as_of=as_of, events=evs))
        self.assertIn("STALE_DATA", r.pause_reasons)

    def test_mid_window_is_not_complete_and_unaffected_by_future_bars(self) -> None:
        as_of = T0 + 5 * MIN + timedelta(seconds=30)
        evs = tuple(e for e in events() if e.received_at <= as_of)
        r = evaluate_observation_v1(protocol(), record(as_of=as_of, events=evs))
        self.assertIs(r.state, EvaluationStateV1.NO_PAUSE_CONDITION_OBSERVED)
        self.assertFalse(r.window_complete)
        self.assertEqual(r.due_bar_count, 5)

    def test_event_off_grid_or_outside_window_pauses(self) -> None:
        for bar in (T0 + timedelta(seconds=30), T0 + 50 * MIN):
            extra = ObservedEventV1("x", bar, T0 + 60 * MIN)
            r = evaluate_observation_v1(protocol(), record(events=events() + (extra,)))
            self.assertIn("EVENT_OFF_GRID_OR_OUTSIDE_WINDOW", r.pause_reasons)

    def test_pause_outranks_incomplete(self) -> None:
        r = evaluate_observation_v1(protocol(), record(kill_switch_asserted=True, gate_evidence=None))
        self.assertIs(r.state, EvaluationStateV1.PAUSE)
        self.assertTrue(r.incomplete_reasons)

    def test_bad_arguments_and_records_refused(self) -> None:
        with self.assertRaises(ForwardObservationProtocolError):
            evaluate_observation_v1(protocol(), object())  # type: ignore[arg-type]
        for over in ({"as_of": datetime(2030, 1, 1)}, {"kill_switch_asserted": "no"},
                     {"observed_maximum_drawdown": Decimal("-0.01")}, {"gate_evidence": gates() + gates()[:1]}):
            with self.subTest(over=over), self.assertRaises(ForwardObservationProtocolError):
                record(**over)
        with self.assertRaises(ForwardObservationProtocolError):
            ObservedEventV1("", T0, T0)
        with self.assertRaises(ForwardObservationProtocolError):
            GateEvidenceV1(MandatoryGateV1.G1_KILL_SWITCH_ENFORCEMENT, "bad", "x")


class ClaimAndSourceTests(unittest.TestCase):
    def test_vocabulary_never_says_passed_approved_or_activated(self) -> None:
        words = [s.value for e in (EvaluationStateV1, ObservationModeV1, MandatoryGateV1) for s in e]
        words += [CLAIM_V1, NOT_ACTIVATABLE_IN_THIS_MODULE]
        r = evaluate_observation_v1(protocol(), record(kill_switch_asserted=True, events=events(skip=(3, 4, 5))))
        words += list(r.pause_reasons) + list(r.incomplete_reasons)
        for text in words:
            for bad in ("PASSED", "APPROVED", "READY", "ACCEPTABLE", "ACTIVATED"):
                self.assertNotIn(bad, text)

    def test_gate_codes_are_g1_to_g3(self) -> None:
        self.assertEqual([g.value[:2] for g in m.REQUIRED_GATES_V1], ["G1", "G2", "G3"])

    def test_module_source_has_no_network_db_or_file_imports(self) -> None:
        tree = ast.parse(SRC)
        names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add(("." * node.level) + (node.module or ""))
        forbidden = {"socket", "http", "urllib", "requests", "httpx", "aiohttp", "ssl", "asyncio", "sqlalchemy",
                     "psycopg", "psycopg2", "sqlite3", "alembic", "subprocess", "os", "pathlib", "shutil", "io",
                     "ccxt", "websockets"}
        self.assertFalse(names & forbidden, names & forbidden)
        self.assertEqual({n for n in names if n.startswith(".")}, {".strategy_lab_study_v1"})
        self.assertNotIn("open(", SRC)
        self.assertNotIn("live_trading_enabled", SRC)
        self.assertNotIn("float(", SRC)


if __name__ == "__main__":
    unittest.main()
