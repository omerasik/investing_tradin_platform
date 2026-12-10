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

from trade_platform.historical_acquisition import AcquisitionStatus, acquisition_fingerprint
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
            with self.assertRaises(FileExistsError):
                runner.write_manifest(Path(directory), request, result, accepted_at=when)


if __name__ == "__main__":
    unittest.main()
