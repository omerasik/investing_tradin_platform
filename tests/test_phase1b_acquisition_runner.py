from __future__ import annotations

import importlib.util
import io
import json
import os
import tempfile
import unittest
import urllib.error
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


class Phase2A0DailyWindowTests(unittest.TestCase):
    def test_day_selects_one_utc_day_with_its_own_identity(self) -> None:
        source = uuid4()
        first = runner.build_request(source)
        day = runner.build_request(source, runner.parse_day("2026-08-02"))
        self.assertEqual(day.start, datetime(2026, 8, 2, tzinfo=UTC))
        self.assertEqual(day.end, datetime(2026, 8, 3, tzinfo=UTC))
        self.assertEqual(day.dataset_version, "bybit-v5-linear-btcusdt-phase1b-20260802")
        self.assertNotEqual(day.idempotency_key, first.idempotency_key)
        # the accepted day keeps its identity whether selected by default or explicitly
        explicit = runner.build_request(source, runner.parse_day("2026-08-01"))
        self.assertEqual(explicit.dataset_version, first.dataset_version)
        self.assertEqual(explicit.idempotency_key, first.idempotency_key)

    def test_last_admissible_day_has_every_event_before_the_holdout(self) -> None:
        request = runner.build_request(uuid4(), runner.parse_day("2026-08-18"))
        for kind in request.observation_kinds:
            self.assertLess(max(expected_event_ats(kind, request.start, request.end)), UNTOUCHED_HOLDOUT_BOUNDARY_V1)

    def test_2026_08_19_is_refused_because_its_final_close_event_is_on_the_holdout(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            runner.parse_day("2026-08-19")
        self.assertIn("outside_admissible_range", str(raised.exception))
        # even bypassing the day range, the event-time check refuses the window (boundary not relaxed)
        with mock.patch.object(runner, "LAST_ADMISSIBLE_DAY", runner.date(2026, 8, 19)), \
                self.assertRaises(SystemExit) as raised:
            runner.build_request(uuid4(), runner.parse_day("2026-08-19"))
        self.assertEqual(str(raised.exception), "window_event_reaches_untouched_holdout")

    def test_days_outside_the_range_or_malformed_are_refused(self) -> None:
        for bad in ("2026-07-31", "2026-08-20", "2026-8-x", ""):
            with self.assertRaises(SystemExit):
                runner.parse_day(bad)

    def test_selection_is_oldest_first_bounded_and_defaults_to_the_original_day(self) -> None:
        self.assertEqual(runner.selected_days(None, None, 1), [None])
        self.assertEqual([d.day for d in runner.selected_days("2026-08-02", None, 1)], [2])
        self.assertEqual([d.day for d in runner.selected_days("2026-08-02", "2026-08-18", 3)], [2, 3, 4])
        self.assertEqual([d.day for d in runner.selected_days("2026-08-17", "2026-08-18", 5)], [17, 18])
        for args in (("2026-08-05", "2026-08-02", 1), (None, "2026-08-02", 1), ("2026-08-02", None, 0),
                     ("2026-08-02", None, 18)):
            with self.assertRaises(SystemExit):
                runner.selected_days(*args)


class Phase2A0StorageGuardTests(unittest.TestCase):
    def test_guard_refuses_when_size_plus_daily_estimate_passes_the_limit(self) -> None:
        mib = 1024 * 1024
        with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": "100", "ACQUISITION_ESTIMATE_MB_PER_DAY": "10"}):
            runner.check_storage_guard(90 * mib)  # exactly at the limit is allowed
            with self.assertRaises(SystemExit) as raised:
                runner.check_storage_guard(90 * mib + 1)
            self.assertIn("storage_guard_refused", str(raised.exception))

    def test_default_limit_is_below_the_free_tier_and_settings_are_bounded(self) -> None:
        self.assertEqual(runner.storage_limit_bytes(), 400 * 1024 * 1024)
        self.assertLess(runner.storage_limit_bytes(), 512 * 1024 * 1024)
        for value in ("512", "x", "0"):
            with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": value}), self.assertRaises(SystemExit):
                runner.storage_limit_bytes()
        with mock.patch.dict(os.environ, {"ACQUISITION_ESTIMATE_MB_PER_DAY": "0"}), self.assertRaises(SystemExit):
            runner.estimate_bytes_per_day()


class Phase2A0ResumeTests(unittest.TestCase):
    def _result(self, status: AcquisitionStatus) -> SimpleNamespace:
        return SimpleNamespace(
            status=status, already_completed=False, dataset_version_id=uuid4(), dataset_content_hash="ab" * 32,
            raw_counts={}, normalized_counts={}, rejected_count=0, failure_code=None,
            succeeded=status is AcquisitionStatus.SUCCEEDED,
        )

    def _run(self, days, verified, sizes, results, *, post_verify="OK", reported=None):
        calls: list[str] = []

        def acquire(request):
            calls.append(request.dataset_version[-8:])
            return results[len(calls) - 1]

        def post(_db, _store, _day=None):
            if post_verify != "OK":
                raise SystemExit(post_verify)
            return "VERIFIED"

        sizes_iter = iter(sizes)
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(runner, "already_verified",
                                  side_effect=lambda _db, _store, day: "OK" if day in verified else None), \
                mock.patch.object(runner, "verify_sealed_dataset", side_effect=post), \
                mock.patch.object(runner, "database_size_bytes", side_effect=lambda _db: next(sizes_iter)):
            code = runner.acquire_days(
                None, runner.DirectoryStore(Path(directory)), days, uuid4(), acquire,
                datetime(2026, 12, 13, tzinfo=UTC), reported,
            )
        return code, calls

    def test_verified_days_are_skipped_without_a_provider_call(self) -> None:
        d2, d3 = runner.parse_day("2026-08-02"), runner.parse_day("2026-08-03")
        ok = self._result(AcquisitionStatus.SUCCEEDED)
        code, calls = self._run([d2, d3], {d2}, [1, 2], [ok])
        self.assertEqual((code, calls), (0, ["20260803"]))

    def test_verified_day_skips_even_when_the_storage_guard_would_refuse_another_acquisition(self) -> None:
        d2 = runner.parse_day("2026-08-02")
        with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": "1", "ACQUISITION_ESTIMATE_MB_PER_DAY": "100"}):
            self.assertEqual(self._run([d2], {d2}, [], []), (0, []))  # database size is never even read

    def test_a_failed_day_stops_the_run_and_later_days_are_not_attempted(self) -> None:
        d2, d3 = runner.parse_day("2026-08-02"), runner.parse_day("2026-08-03")
        failed = self._result(AcquisitionStatus.COVERAGE_FAILED)
        code, calls = self._run([d2, d3], set(), [1, 2], [failed])
        self.assertEqual((code, calls), (1, ["20260802"]))

    def test_each_acquired_day_must_independently_verify_before_advancing(self) -> None:
        d2, d3 = runner.parse_day("2026-08-02"), runner.parse_day("2026-08-03")
        ok = self._result(AcquisitionStatus.SUCCEEDED)
        code, calls = self._run([d2, d3], set(), [1, 2, 3, 4], [ok, ok], post_verify="manifest_mismatch:dataset_content_hash")
        self.assertEqual((code, calls), (1, ["20260802"]))

    def test_measured_storage_over_the_budget_stops_further_acquisition(self) -> None:
        mib = 1024 * 1024
        d2, d3 = runner.parse_day("2026-08-02"), runner.parse_day("2026-08-03")
        ok = self._result(AcquisitionStatus.SUCCEEDED)
        with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": "100", "ACQUISITION_ESTIMATE_MB_PER_DAY": "5"}):
            code, calls = self._run([d2, d3], set(), [80 * mib, 101 * mib], [ok, ok])  # grew 21 MiB, not the 5 estimated
        self.assertEqual((code, calls), (1, ["20260802"]))

    def test_measured_growth_replaces_a_too_small_estimate_for_the_next_day(self) -> None:
        mib = 1024 * 1024
        d2, d3 = runner.parse_day("2026-08-02"), runner.parse_day("2026-08-03")
        ok = self._result(AcquisitionStatus.SUCCEEDED)
        with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": "100", "ACQUISITION_ESTIMATE_MB_PER_DAY": "5"}), \
                self.assertRaises(SystemExit) as raised:
            self._run([d2, d3], set(), [50 * mib, 70 * mib, 81 * mib], [ok, ok])  # day 1 grew 20; 81 + 20 > 100
        self.assertIn("storage_guard_refused", str(raised.exception))

    def test_reported_neon_project_storage_can_only_tighten_the_guard(self) -> None:
        mib = 1024 * 1024
        with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": "100", "ACQUISITION_ESTIMATE_MB_PER_DAY": "5"}):
            runner.check_storage_guard(10 * mib, 0, 95)
            with self.assertRaises(SystemExit):
                runner.check_storage_guard(10 * mib, 0, 96)
            runner.check_storage_guard(95 * mib, 0, 1)

    def test_storage_guard_blocks_the_day_before_any_provider_call(self) -> None:
        d2 = runner.parse_day("2026-08-02")
        with mock.patch.dict(os.environ, {"ACQUISITION_STORAGE_LIMIT_MB": "10", "ACQUISITION_ESTIMATE_MB_PER_DAY": "5"}), \
                self.assertRaises(SystemExit):
            self._run([d2], set(), [9 * 1024 * 1024], [])


class Phase2A0IntegrityTests(unittest.TestCase):
    def _probe(self, reason: str):
        with mock.patch.object(runner, "verify_sealed_dataset", side_effect=SystemExit(reason)):
            try:
                return runner.already_verified(None, None, None)
            except SystemExit as refusal:
                return str(refusal.code)

    def test_absent_dataset_and_missing_manifest_are_resumable(self) -> None:
        self.assertIsNone(self._probe("no_sealed_dataset_for_this_request"))
        self.assertIsNone(self._probe("manifest_missing"))

    def test_every_other_refusal_is_an_integrity_conflict_that_fails_closed(self) -> None:
        for reason in ("sealed_dataset_does_not_match_request_completeness_or_identity", "member_count_mismatch",
                       "sealed_dataset_reaches_untouched_holdout", "manifest_mismatch:dataset_content_hash"):
            self.assertEqual(self._probe(reason), f"integrity_conflict:{reason}")

    def test_verified_dataset_returns_the_proof(self) -> None:
        with mock.patch.object(runner, "verify_sealed_dataset", return_value="ACQUISITION_VERIFIED ..."):
            self.assertEqual(runner.already_verified(None, None, None), "ACQUISITION_VERIFIED ...")

    def test_execution_beyond_the_pilot_day_needs_the_neon_storage_reading(self) -> None:
        dsn = "postgresql://owner@h/trade_terminal_lite?sslmode=require"
        for argv in (["--execute", "--accept-provider-terms", "--day", "2026-08-03"],
                     ["--execute", "--accept-provider-terms", "--day", "2026-08-02", "--through", "2026-08-03",
                      "--max-days", "2"],
                     ["--execute", "--accept-provider-terms"]):
            with mock.patch.dict(os.environ, {"OWNER_DSN": dsn}), self.assertRaises(SystemExit) as raised:
                runner.main(argv)
            self.assertEqual(str(raised.exception), "beyond_pilot_requires_neon_project_storage_mb_reading")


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
            path = runner.write_manifest(runner.DirectoryStore(Path(directory)), request, result, accepted_at=when)
            text = (Path(directory) / path).read_text()
            self.assertIn(runner.TERMS_STATEMENT, text)
            self.assertIn("ab" * 32, text)
            self.assertIn('"untouched_holdout_excluded": true', text)
            self.assertEqual(runner.write_manifest(runner.DirectoryStore(Path(directory)), request, result, accepted_at=when), path)
            self.assertEqual((Path(directory) / path).read_text(), text)


    def test_rerun_of_the_same_sealed_result_is_safe_but_a_different_one_is_refused(self) -> None:
        request = runner.build_request(uuid4())
        make = lambda hash_: SimpleNamespace(
            status=AcquisitionStatus.SUCCEEDED, already_completed=True, dataset_version_id=uuid4(),
            dataset_content_hash=hash_, raw_counts={}, normalized_counts={}, rejected_count=0, failure_code=None,
        )
        with tempfile.TemporaryDirectory() as directory:
            first = runner.write_manifest(runner.DirectoryStore(Path(directory)), request, make("ab" * 32),
                                          accepted_at=datetime(2026, 12, 11, tzinfo=UTC))
            again = runner.write_manifest(runner.DirectoryStore(Path(directory)), request, make("ab" * 32),
                                          accepted_at=datetime(2026, 12, 12, tzinfo=UTC))
            self.assertEqual(first, again)
            self.assertIn("2026-12-11", (Path(directory) / first).read_text())  # original record untouched
            with self.assertRaises(SystemExit):
                runner.write_manifest(runner.DirectoryStore(Path(directory)), request, make("cd" * 32),
                                      accepted_at=datetime(2026, 12, 12, tzinfo=UTC))

    def test_failed_attempts_are_kept_as_separate_evidence(self) -> None:
        request = runner.build_request(uuid4())
        failed = SimpleNamespace(
            status=AcquisitionStatus.COVERAGE_FAILED, already_completed=False, dataset_version_id=None,
            dataset_content_hash=None, raw_counts={}, normalized_counts={}, rejected_count=0,
            failure_code="coverage_gap",
        )
        with tempfile.TemporaryDirectory() as directory:
            one = runner.write_manifest(runner.DirectoryStore(Path(directory)), request, failed, accepted_at=datetime(2026, 12, 11, 1, tzinfo=UTC))
            two = runner.write_manifest(runner.DirectoryStore(Path(directory)), request, failed, accepted_at=datetime(2026, 12, 11, 2, tzinfo=UTC))
            self.assertNotEqual(one, two)


class Phase1BVerifyTests(unittest.TestCase):
    def _sealed(self, request, *, drop: bool = False, extra_member: bool = False) -> SealedDatasetView:
        events = {
            kind: frozenset(expected_event_ats(kind, request.start, request.end)) for kind in request.ordered_kinds()
        }
        if drop:
            kind = ObservationKind.OHLCV
            events[kind] = frozenset(sorted(events[kind])[:-1])
        members = {kind: len(value) for kind, value in events.items()}
        if extra_member:
            members[ObservationKind.OHLCV] += 1
        return SealedDatasetView(
            dataset_version_id=uuid4(), content_hash="ef" * 32, normalization_version=request.normalization_version,
            valid_from=request.start, valid_until=request.end, created_at=request.end,
            instrument_ids=frozenset({request.instrument_id}),
            provider_identifiers=frozenset({request.provider_symbol}),
            provider_symbols=frozenset({request.provider_symbol}),
            event_ats_by_kind=events, member_count_by_kind=members,
        )

    def _manifest(self, request, sealed, **overrides) -> bytes:
        counts = {kind: len(expected_event_ats(kind, request.start, request.end)) for kind in request.ordered_kinds()}
        result = SimpleNamespace(
            status=AcquisitionStatus.SUCCEEDED, already_completed=False, dataset_version_id=sealed.dataset_version_id,
            dataset_content_hash=sealed.content_hash, raw_counts=counts, normalized_counts=counts,
            rejected_count=0, failure_code=None,
        )
        body = runner.manifest_body(request, result, accepted_at=datetime(2026, 12, 11, tzinfo=UTC))
        body.update(overrides)
        return json.dumps(body).encode()

    def _verify(self, *, manifest: str = "good", **flags) -> str:
        source = uuid4()
        request = runner.build_request(source)
        sealed = self._sealed(request, **flags)
        evidence = SimpleNamespace(existing_sealed_dataset=lambda *_: sealed)
        store = runner.DirectoryStore(Path(tempfile.mkdtemp()))
        if manifest != "absent":
            overrides = {"dataset_content_hash": "00" * 32} if manifest == "wrong_hash" else {}
            if manifest == "wrong_counts":
                overrides = {"normalized_counts": {"OHLCV": 1}}
            if manifest == "wrong_dataset_id":
                overrides = {"dataset_version_id": str(uuid4())}
            if manifest == "wrong_key":
                overrides = {"idempotency_key": "x" * 64}
            store.create(runner.manifest_name(request, "SUCCEEDED"), self._manifest(request, sealed, **overrides))
        with mock.patch.object(runner, "planned_source_id", return_value=source), \
                mock.patch.object(runner, "_evidence", return_value=evidence):
            return runner.verify_sealed_dataset(object(), store)

    def test_complete_sealed_dataset_with_matching_manifest_is_accepted(self) -> None:
        text = self._verify()
        self.assertIn("ACQUISITION_VERIFIED sealed=true", text)
        self.assertIn("holdout_excluded=true manifest=VERIFIED", text)

    def test_missing_manifest_is_not_accepted(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self._verify(manifest="absent")
        self.assertEqual(str(raised.exception), "manifest_missing")

    def test_manifest_disagreeing_on_hash_counts_dataset_or_key_is_not_accepted(self) -> None:
        for case, field in (("wrong_hash", "dataset_content_hash"), ("wrong_counts", "normalized_counts"),
                            ("wrong_dataset_id", "dataset_version_id"), ("wrong_key", "idempotency_key")):
            with self.subTest(case=case), self.assertRaises(SystemExit) as raised:
                self._verify(manifest=case)
            self.assertEqual(str(raised.exception), f"manifest_mismatch:{field}")

    def test_missing_event_or_duplicate_member_fails_closed(self) -> None:
        for flags in ({"drop": True}, {"extra_member": True}):
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                self._verify(**flags)

    def test_absent_dataset_fails_closed(self) -> None:
        source = uuid4()
        evidence = SimpleNamespace(existing_sealed_dataset=lambda *_: None)
        with mock.patch.object(runner, "planned_source_id", return_value=source), \
                mock.patch.object(runner, "_evidence", return_value=evidence), self.assertRaises(SystemExit):
            runner.verify_sealed_dataset(object(), runner.DirectoryStore(Path(tempfile.gettempdir())))


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Phase1BGcsStoreTests(unittest.TestCase):
    def _store(self, *, create_status: int | None = None, objects: dict[str, bytes] | None = None):
        calls: list[object] = []
        objects = objects if objects is not None else {}

        def opener(request, timeout=0):
            calls.append(request)
            url = request.full_url
            if "metadata.google.internal" in url:
                return _Response(json.dumps({"access_token": "tok"}).encode())
            if request.get_method() == "POST":
                if create_status is not None:
                    raise urllib.error.HTTPError(url, create_status, "x", {}, None)
                return _Response(b"{}")
            name = url.split("/o/")[1].split("?")[0]
            if name not in objects:
                raise urllib.error.HTTPError(url, 404, "nf", {}, None)
            return _Response(objects[name])

        return runner.GcsObjectStore("proj-acquisition", opener=opener), calls

    def test_create_uses_the_if_generation_match_zero_precondition_and_the_account_token(self) -> None:
        store, calls = self._store()
        self.assertTrue(store.create("manifest-ab-sealed.json", b"{}"))
        post = calls[-1]
        self.assertEqual(post.get_method(), "POST")
        self.assertIn("/upload/storage/v1/b/proj-acquisition/o?", post.full_url)
        self.assertIn("ifGenerationMatch=0", post.full_url)
        self.assertIn("name=manifest-ab-sealed.json", post.full_url)
        self.assertEqual(post.get_header("Authorization"), "Bearer tok")

    def test_existing_object_is_reported_not_overwritten(self) -> None:
        store, _ = self._store(create_status=412)
        self.assertFalse(store.create("manifest-ab-sealed.json", b"{}"))

    def test_other_http_errors_fail_closed_without_leaking_bodies(self) -> None:
        store, _ = self._store(create_status=403)
        with self.assertRaises(SystemExit) as raised:
            store.create("m.json", b"{}")
        self.assertEqual(str(raised.exception), "manifest_create_failed:http_403")

    def test_read_returns_bytes_or_none(self) -> None:
        store, _ = self._store(objects={"m.json": b"data"})
        self.assertEqual(store.read("m.json"), b"data")
        self.assertIsNone(store.read("absent.json"))

    def test_rerun_against_the_bucket_accepts_an_identical_manifest_only(self) -> None:
        request = runner.build_request(uuid4())
        result = SimpleNamespace(
            status=AcquisitionStatus.SUCCEEDED, already_completed=True, dataset_version_id=uuid4(),
            dataset_content_hash="ab" * 32, raw_counts={}, normalized_counts={}, rejected_count=0, failure_code=None,
        )
        when = datetime(2026, 12, 11, tzinfo=UTC)
        name = runner.manifest_name(request, "SUCCEEDED")
        original = json.dumps(runner.manifest_body(request, result, accepted_at=when)).encode()
        store, _ = self._store(create_status=412, objects={name: original})
        self.assertEqual(runner.write_manifest(store, request, result, accepted_at=when), name)
        different = json.dumps({**json.loads(original), "dataset_content_hash": "cd" * 32}).encode()
        store, _ = self._store(create_status=412, objects={name: different})
        with self.assertRaises(SystemExit):
            runner.write_manifest(store, request, result, accepted_at=when)

    def test_bucket_name_with_a_path_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            runner.GcsObjectStore("a/b")


class Phase1BPersistedStateTests(unittest.TestCase):
    def test_persisted_counts_line_is_read_only_counts(self) -> None:
        executed: list[str] = []

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, statement, params):
                executed.append(statement)

            def fetchall(self):
                if "historical_ingestion_checkpoints" in executed[-1]:
                    return [("HEALTHY", 4, 4608)]
                return [("MARK_PRICE", 1440, 1440), ("OHLCV", 1440, 12)]

        class Database:
            def transaction(self):
                class Context:
                    def __enter__(self):
                        return SimpleNamespace(cursor=lambda: Cursor())

                    def __exit__(self, *exc):
                        return False

                return Context()

        line = runner.persisted_counts_line(Database(), uuid4())
        self.assertEqual(
            line,
            "STATE_PERSISTED raw={'MARK_PRICE': 1440, 'OHLCV': 1440} normalized={'MARK_PRICE': 1440, 'OHLCV': 12} "
            "checkpoints={'HEALTHY': '4x/captured=4608'}",
        )
        self.assertTrue(all(statement.lstrip().upper().startswith("SELECT") for statement in executed))

    def test_normalize_worker_setting_is_bounded(self) -> None:
        for value in ("0", "17", "x", ""):
            with mock.patch.dict("os.environ", {"ACQUISITION_NORMALIZE_WORKERS": value}), \
                    self.assertRaises(SystemExit):
                runner.normalize_workers_from_environment()
        with mock.patch.dict("os.environ", {"ACQUISITION_NORMALIZE_WORKERS": "4"}):
            self.assertEqual(runner.normalize_workers_from_environment(), 4)


if __name__ == "__main__":
    unittest.main()
