from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

from trade_platform.historical_acquisition import (
    AcquisitionStatus,
    SealedDatasetView,
    acquisition_fingerprint,
    expected_event_ats,
)
from trade_platform.historical_market_data import ObservationKind
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

_SPEC = importlib.util.spec_from_file_location(
    "phase1b_runner", Path(__file__).resolve().parents[1] / "deploy" / "cloudrun" / "acquire_phase1b.py"
)
assert _SPEC is not None and _SPEC.loader is not None
runner = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(runner)


class Phase1BRequestTests(unittest.TestCase):
    def test_window_is_the_approved_day_and_before_the_holdout(self) -> None:
        request = runner.build_request(uuid4())
        self.assertEqual(request.start, datetime(2026, 8, 1, tzinfo=UTC))
        self.assertEqual(request.end, datetime(2026, 8, 2, tzinfo=UTC))
        self.assertLessEqual(request.end, UNTOUCHED_HOLDOUT_BOUNDARY_V1)
        self.assertEqual(request.provider_symbol, "BTCUSDT")

    def test_kinds_exclude_funding_and_features_are_off(self) -> None:
        request = runner.build_request(uuid4())
        self.assertEqual(
            request.observation_kinds,
            {ObservationKind.OHLCV, ObservationKind.MARK_PRICE, ObservationKind.INDEX_PRICE,
             ObservationKind.OPEN_INTEREST},
        )
        self.assertFalse(request.materialize_features)

    def test_idempotency_key_binds_the_request(self) -> None:
        request = runner.build_request(uuid4())
        self.assertEqual(request.idempotency_key, acquisition_fingerprint(request))

    def test_window_reaching_the_holdout_is_refused(self) -> None:
        with mock.patch.object(runner, "WINDOW_END", UNTOUCHED_HOLDOUT_BOUNDARY_V1.replace(day=21)), \
                self.assertRaises(SystemExit):
            runner.build_request(uuid4())


class Phase1BGatingTests(unittest.TestCase):
    def _run(self, argv: list[str], dsn: str = "postgresql://owner@h/trade_terminal_lite?sslmode=require") -> str:
        with mock.patch.dict(os.environ, {"OWNER_DSN": dsn}), self.assertRaises(SystemExit) as raised:
            runner.main(argv)
        return str(raised.exception)

    def test_execute_requires_explicit_terms_acceptance(self) -> None:
        self.assertEqual(self._run(["--execute"]), "provider_terms_acceptance_required")

    def test_terms_flag_alone_does_not_acquire(self) -> None:
        self.assertEqual(self._run(["--accept-provider-terms"]), "accept_provider_terms_only_with_execute")

    def test_reader_and_non_tls_logins_are_refused(self) -> None:
        self.assertEqual(self._run([], "postgresql://lite_reader@h/trade_terminal_lite?sslmode=require"),
                         "owner_dsn_must_not_be_the_reader")
        self.assertEqual(self._run([], "postgresql://owner@h/trade_terminal_lite?sslmode=disable"),
                         "owner_dsn_must_name_trade_terminal_lite_with_sslmode_require")
        self.assertEqual(self._run([], "postgresql://owner@h/other?sslmode=require"),
                         "owner_dsn_must_name_trade_terminal_lite_with_sslmode_require")


class Phase1BManifestTests(unittest.TestCase):
    def test_manifest_is_immutable_and_carries_terms_and_hash(self) -> None:
        request = runner.build_request(uuid4())
        result = SimpleNamespace(
            status=AcquisitionStatus.SUCCEEDED, already_completed=False, dataset_version_id=uuid4(),
            dataset_content_hash="ab" * 32, raw_counts={ObservationKind.OHLCV: 1440},
            normalized_counts={ObservationKind.OHLCV: 1440}, rejected_count=0, failure_code=None,
        )
        with tempfile.TemporaryDirectory() as directory:
            when = datetime(2026, 12, 11, tzinfo=UTC)
            path = runner.write_manifest(Path(directory), request, result, accepted_at=when)
            text = path.read_text()
            self.assertIn(runner.TERMS_STATEMENT, text)
            self.assertIn("ab" * 32, text)
            self.assertIn('"untouched_holdout_excluded": true', text)
            self.assertEqual(runner.write_manifest(Path(directory), request, result, accepted_at=when), path)
            self.assertEqual(path.read_text(), text)


    def test_rerun_of_the_same_sealed_result_is_safe_but_a_different_one_is_refused(self) -> None:
        request = runner.build_request(uuid4())
        make = lambda hash_: SimpleNamespace(
            status=AcquisitionStatus.SUCCEEDED, already_completed=True, dataset_version_id=uuid4(),
            dataset_content_hash=hash_, raw_counts={}, normalized_counts={}, rejected_count=0, failure_code=None,
        )
        with tempfile.TemporaryDirectory() as directory:
            first = runner.write_manifest(Path(directory), request, make("ab" * 32),
                                          accepted_at=datetime(2026, 12, 11, tzinfo=UTC))
            again = runner.write_manifest(Path(directory), request, make("ab" * 32),
                                          accepted_at=datetime(2026, 12, 12, tzinfo=UTC))
            self.assertEqual(first, again)
            self.assertIn("2026-12-11", first.read_text())  # the original record is untouched
            with self.assertRaises(SystemExit):
                runner.write_manifest(Path(directory), request, make("cd" * 32),
                                      accepted_at=datetime(2026, 12, 12, tzinfo=UTC))

    def test_failed_attempts_are_kept_as_separate_evidence(self) -> None:
        request = runner.build_request(uuid4())
        failed = SimpleNamespace(
            status=AcquisitionStatus.COVERAGE_FAILED, already_completed=False, dataset_version_id=None,
            dataset_content_hash=None, raw_counts={}, normalized_counts={}, rejected_count=0,
            failure_code="coverage_gap",
        )
        with tempfile.TemporaryDirectory() as directory:
            one = runner.write_manifest(Path(directory), request, failed, accepted_at=datetime(2026, 12, 11, 1, tzinfo=UTC))
            two = runner.write_manifest(Path(directory), request, failed, accepted_at=datetime(2026, 12, 11, 2, tzinfo=UTC))
            self.assertNotEqual(one, two)


class Phase1BVerifyTests(unittest.TestCase):
    def _sealed(self, request, *, drop: bool = False, extra_member: bool = False) -> SealedDatasetView:
        events = {kind: frozenset(expected_event_ats(kind, request.start, request.end)) for kind in request.ordered_kinds()}
        if drop:
            kind = ObservationKind.OHLCV
            events[kind] = frozenset(sorted(events[kind])[:-1])
        members = {kind: len(value) for kind, value in events.items()}
        if extra_member:
            members[ObservationKind.OHLCV] += 1
        return SealedDatasetView(
            dataset_version_id=uuid4(), content_hash="ef" * 32, normalization_version=request.normalization_version,
            valid_from=request.start, valid_until=request.end, created_at=request.end,
            instrument_ids=frozenset({request.instrument_id}), provider_identifiers=frozenset({request.provider_symbol}),
            provider_symbols=frozenset({request.provider_symbol}), event_ats_by_kind=events, member_count_by_kind=members,
        )

    def _verify(self, **flags) -> str:
        source = uuid4()
        request = runner.build_request(source)
        evidence = SimpleNamespace(existing_sealed_dataset=lambda *_: self._sealed(request, **flags))
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(runner, "planned_source_id", return_value=source), \
                mock.patch.object(runner, "_evidence", return_value=evidence):
            return runner.verify_sealed_dataset(object(), Path(directory))

    def test_complete_sealed_dataset_verifies(self) -> None:
        text = self._verify()
        self.assertIn("VERIFIED sealed=true", text)
        self.assertIn("holdout_excluded=true", text)

    def test_missing_event_or_duplicate_member_fails_closed(self) -> None:
        for flags in ({"drop": True}, {"extra_member": True}):
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                self._verify(**flags)

    def test_absent_dataset_fails_closed(self) -> None:
        source = uuid4()
        evidence = SimpleNamespace(existing_sealed_dataset=lambda *_: None)
        with mock.patch.object(runner, "planned_source_id", return_value=source), \
                mock.patch.object(runner, "_evidence", return_value=evidence), self.assertRaises(SystemExit):
            runner.verify_sealed_dataset(object(), Path(tempfile.gettempdir()))


if __name__ == "__main__":
    unittest.main()
