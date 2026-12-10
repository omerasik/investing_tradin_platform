"""Concurrent normalization keeps the serial decisions, order and fail-closed behaviour."""

from __future__ import annotations

import threading
import time
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid5

from trade_platform.historical_acquisition import (
    AcquisitionStatus,
    HistoricalAcquisitionError,
    HistoricalAcquisitionService,
    NormalizedObservationView,
    _Abort,
)
from trade_platform.historical_market_data import (
    HistoricalDataQualityError,
    NormalizedHistoricalObservation,
    ObservationKind,
    QualityStatus,
)

INSTRUMENT = "CRYPTO:BYBIT:BTCUSDT:PERP"
VERSION = "v1"
NOW = datetime(2026, 12, 11, tzinfo=UTC)


def _raw(index: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"raw-{index}")


class StubPipeline:
    def __init__(self, fail: dict[UUID, str] | None = None, delay: dict[UUID, float] | None = None) -> None:
        self.fail = fail or {}
        self.delay = delay or {}
        self.calls: list[UUID] = []
        self.threads: set[int] = set()

    def normalize(self, raw_id: UUID, version: str, at: datetime) -> NormalizedHistoricalObservation:
        self.calls.append(raw_id)
        self.threads.add(threading.get_ident())
        time.sleep(self.delay.get(raw_id, 0))
        if raw_id in self.fail:
            raise HistoricalDataQualityError(self.fail[raw_id])
        return NormalizedHistoricalObservation(
            uuid5(NAMESPACE_URL, f"norm-{raw_id}"), raw_id, INSTRUMENT, version, {}, QualityStatus.VALIDATED, (), at,
        )


class StubEvidence:
    def __init__(self, existing: dict[UUID, NormalizedObservationView] | None = None, batch: bool = True) -> None:
        self.existing = existing or {}
        self.single_calls = 0
        self.batch_calls = 0
        if batch:
            self.normalized_observations_for_raws = self._batch

    def _batch(self, raw_ids: tuple[UUID, ...]) -> dict[UUID, NormalizedObservationView]:
        self.batch_calls += 1
        return {raw: view for raw, view in self.existing.items() if raw in raw_ids}

    def normalized_observation_for_raw(self, raw_id: UUID) -> NormalizedObservationView | None:
        self.single_calls += 1
        return self.existing.get(raw_id)


def _service(evidence, pipeline, *, workers=1, factory=None, progress=None) -> HistoricalAcquisitionService:
    return HistoricalAcquisitionService(
        evidence=evidence, pipeline=pipeline, checkpoint_store=SimpleNamespace(),  # type: ignore[arg-type]
        feature_materializer=SimpleNamespace(),  # type: ignore[arg-type]
        normalize_workers=workers, worker_pipeline_factory=factory, progress=progress,
    )


def _request() -> SimpleNamespace:
    return SimpleNamespace(
        normalization_version=VERSION, instrument_id=INSTRUMENT,
        ordered_kinds=lambda: (ObservationKind.OHLCV,),
    )


def _run(service: HistoricalAcquisitionService, raws: list[UUID]):
    counts: dict[ObservationKind, int] = {}
    ids = service._normalize(_request(), {ObservationKind.OHLCV: tuple(raws)}, counts)  # type: ignore[arg-type]
    return ids, counts


class NormalizationWorkerTests(unittest.TestCase):
    def test_parallel_matches_serial_members_and_order(self) -> None:
        raws = [_raw(i) for i in range(40)]
        serial_ids, serial_counts = _run(_service(StubEvidence(), StubPipeline()), raws)
        pipelines: list[StubPipeline] = []
        closed: list[int] = []

        def factory():
            # Late rows finish first, so completion order differs from input order.
            pipeline = StubPipeline(delay={raw: 0.002 * (40 - i) for i, raw in enumerate(raws)})
            pipelines.append(pipeline)
            return pipeline, lambda: closed.append(1)

        ids, counts = _run(_service(StubEvidence(), StubPipeline(), workers=4, factory=factory), raws)
        self.assertEqual(ids, serial_ids)
        self.assertEqual(counts, serial_counts)
        self.assertEqual(sum(len(p.calls) for p in pipelines), 40)
        self.assertLessEqual(len(pipelines), 4)
        self.assertEqual(len(closed), len(pipelines))

    def test_first_failing_row_in_input_order_decides_the_abort(self) -> None:
        raws = [_raw(i) for i in range(12)]
        fail = {raws[3]: "first_bad", raws[9]: "later_bad"}

        def factory():
            return StubPipeline(fail=fail, delay={raws[3]: 0.05}), lambda: None

        with self.assertRaises(_Abort) as raised:
            _run(_service(StubEvidence(), StubPipeline(), workers=4, factory=factory), raws)
        self.assertIs(raised.exception.status, AcquisitionStatus.QUALITY_FAILED)
        self.assertEqual(raised.exception.code, "first_bad")

    def test_serial_path_stays_lazy_and_stops_at_the_first_failure(self) -> None:
        raws = [_raw(i) for i in range(6)]
        pipeline = StubPipeline(fail={raws[2]: "bad"})
        with self.assertRaises(_Abort):
            _run(_service(StubEvidence(), pipeline), raws)
        self.assertEqual(pipeline.calls, raws[:3])

    def test_existing_rows_use_one_batch_query_and_are_not_renormalized(self) -> None:
        raws = [_raw(i) for i in range(10)]
        existing = {
            raw: NormalizedObservationView(
                uuid5(NAMESPACE_URL, f"old-{raw}"), raw, INSTRUMENT, VERSION, QualityStatus.VALIDATED, ()
            )
            for raw in raws[:7]
        }
        evidence = StubEvidence(existing)
        pipeline = StubPipeline()
        ids, counts = _run(_service(evidence, pipeline), raws)
        self.assertEqual((evidence.batch_calls, evidence.single_calls), (1, 0))
        self.assertEqual(pipeline.calls, raws[7:])
        self.assertEqual(counts[ObservationKind.OHLCV], 10)
        self.assertEqual(ids[:7], tuple(existing[raw].normalized_observation_id for raw in raws[:7]))

    def test_evidence_without_the_batch_method_falls_back_to_single_lookups(self) -> None:
        evidence = StubEvidence(batch=False)
        _run(_service(evidence, StubPipeline()), [_raw(i) for i in range(5)])
        self.assertEqual(evidence.single_calls, 5)

    def test_progress_lines_carry_counts_only(self) -> None:
        lines: list[str] = []
        raws = [_raw(i) for i in range(30)]
        _run(_service(StubEvidence(), StubPipeline(), workers=3,
                      factory=lambda: (StubPipeline(), lambda: None), progress=lines.append), raws)
        self.assertTrue(lines)
        for line in lines:
            self.assertTrue(line.startswith("PROGRESS stage="), line)
            self.assertNotIn("postgres", line.lower())
            self.assertNotIn("://", line)
        self.assertTrue(any("done=30/30" in line for line in lines))

    def test_worker_configuration_is_validated(self) -> None:
        for workers in (0, 33):
            with self.assertRaises(HistoricalAcquisitionError):
                _service(StubEvidence(), StubPipeline(), workers=workers, factory=lambda: (StubPipeline(), lambda: None))
        with self.assertRaises(HistoricalAcquisitionError):
            _service(StubEvidence(), StubPipeline(), workers=2)


if __name__ == "__main__":
    unittest.main()
