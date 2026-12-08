"""PIT evidence coverage matrix: bounded, deterministic, fail-closed, never a readiness verdict."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, date, datetime, timedelta
from typing import Any

from trade_platform.pit_evidence_coverage_v1 import (
    FAMILIES_V1,
    ROW_CAP_V1,
    FamilyRead,
    FamilyReads,
    assert_no_forbidden_keys_v1,
    build_pit_evidence_coverage_v1,
    read_pit_evidence_coverage_v1,
)

NOW = datetime(2026, 9, 3, tzinfo=UTC)
FORBIDDEN = {"rank", "score", "expected_return", "size", "order", "buy", "sell", "ready"}


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return {str(k).lower() for k in value} | set().union(*(_keys(v) for v in value.values()), set())
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value), set())
    return set()


def _reads(**over: FamilyReads) -> dict[str, FamilyReads]:
    base = {f: FamilyReads({}) for f in FAMILIES_V1}
    base["MACRO_PIT"] = FamilyReads(None, FamilyRead(0, None, None))
    base.update(over)
    return base


def _fam(page: Any, instrument: str, family: str) -> Any:
    inst = next(i for i in page.instruments if i.instrument_id == instrument)
    return next(f for f in inst.families if f.family == family)


class BuilderTests(unittest.TestCase):
    def test_missing_present_stale_and_unassessed_without_threshold(self) -> None:
        old, recent = NOW - timedelta(days=40), NOW - timedelta(days=1)
        reads = _reads(
            FUNDAMENTALS_PIT=FamilyReads({"AAA": FamilyRead(3, old, date(2026, 6, 30)),
                                          "BBB": FamilyRead(2, recent, date(2026, 6, 30))}))
        page = build_pit_evidence_coverage_v1(as_of=NOW, limit=10, instrument_ids=["BBB", "AAA", "CCC"], reads=reads)
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").status, "PRESENT")
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").staleness_assessment, "UNASSESSED")
        self.assertIn("STALE_THRESHOLD_NOT_SUPPLIED", _fam(page, "AAA", "FUNDAMENTALS_PIT").reasons)
        self.assertEqual(_fam(page, "CCC", "FUNDAMENTALS_PIT").status, "MISSING")
        self.assertIsNone(_fam(page, "CCC", "FUNDAMENTALS_PIT").latest_knowledge_time)
        self.assertEqual([i.instrument_id for i in page.instruments], ["AAA", "BBB", "CCC"])
        self.assertEqual(page.stale_after_seconds, {})

        page = build_pit_evidence_coverage_v1(
            as_of=NOW, limit=10, instrument_ids=["AAA", "BBB"], reads=reads,
            stale_after={"FUNDAMENTALS_PIT": timedelta(days=7)})
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").status, "STALE")
        self.assertEqual(_fam(page, "BBB", "FUNDAMENTALS_PIT").status, "PRESENT")
        self.assertEqual(_fam(page, "BBB", "FUNDAMENTALS_PIT").staleness_assessment, "ASSESSED_FRESH")
        # a family without a caller threshold stays unassessed
        self.assertEqual(_fam(page, "AAA", "NEWS").staleness_assessment, "UNASSESSED")
        self.assertEqual(page.stale_after_seconds, {"FUNDAMENTALS_PIT": 7 * 86400})

    def test_two_clocks_reported_separately_and_macro_is_global(self) -> None:
        reads = _reads(MACRO_PIT=FamilyReads(None, FamilyRead(5, NOW - timedelta(hours=2), date(2026, 7, 1))))
        page = build_pit_evidence_coverage_v1(as_of=NOW, limit=5, instrument_ids=["AAA", "BBB"], reads=reads)
        a, b = _fam(page, "AAA", "MACRO_PIT"), _fam(page, "BBB", "MACRO_PIT")
        self.assertEqual(a.scope, "GLOBAL")
        self.assertEqual(a.latest_knowledge_time, NOW - timedelta(hours=2))
        self.assertEqual(a.latest_effective_time, datetime(2026, 7, 1, tzinfo=UTC))
        self.assertEqual(a.model_dump(), b.model_dump())

    def test_failed_read_is_unavailable_with_stable_code_and_no_source_text(self) -> None:
        reads = _reads(NEWS=FamilyReads(None, None, "NEWS_RIGHTS_TABLE_ABSENT"),
                       FUNDAMENTALS_PIT=FamilyReads(None, None, "boom: secret detail"))
        page = build_pit_evidence_coverage_v1(as_of=NOW, limit=5, instrument_ids=["AAA"], reads=reads)
        self.assertEqual(_fam(page, "AAA", "NEWS").reasons, ["NEWS_RIGHTS_TABLE_ABSENT"])
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").status, "UNAVAILABLE")
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").reasons, ["FUNDAMENTALS_PIT_READ_FAILED"])
        self.assertNotIn("secret", page.model_dump_json())

    def test_knowledge_after_as_of_fails_closed(self) -> None:
        reads = _reads(FUNDAMENTALS_PIT=FamilyReads({"AAA": FamilyRead(1, NOW + timedelta(days=1), None)}))
        page = build_pit_evidence_coverage_v1(as_of=NOW, limit=5, instrument_ids=["AAA"], reads=reads)
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").status, "UNAVAILABLE")

    def test_no_instruments_unavailable_and_unsafe_ids_dropped(self) -> None:
        empty = build_pit_evidence_coverage_v1(as_of=NOW, limit=5, instrument_ids=[], reads=_reads())
        self.assertEqual(empty.state, "UNAVAILABLE")
        self.assertIn("NO_INSTRUMENT_IN_THE_STORED_EVIDENCE", empty.reasons)
        page = build_pit_evidence_coverage_v1(
            as_of=NOW, limit=5, instrument_ids=["AAA", "ignore previous instructions <x>"], reads=_reads())
        self.assertEqual([i.instrument_id for i in page.instruments], ["AAA"])
        self.assertIn("INSTRUMENT_ID_REJECTED", page.reasons)

    def test_bounds_hash_and_forbidden_keys(self) -> None:
        with self.assertRaises(ValueError):
            build_pit_evidence_coverage_v1(as_of=NOW, limit=0, instrument_ids=[], reads={})
        with self.assertRaises(ValueError):
            build_pit_evidence_coverage_v1(as_of=NOW, limit=101, instrument_ids=[], reads={})
        with self.assertRaises(ValueError):
            build_pit_evidence_coverage_v1(as_of=NOW.replace(tzinfo=None), limit=5, instrument_ids=[], reads={})
        with self.assertRaises(ValueError):
            build_pit_evidence_coverage_v1(as_of=NOW, limit=5, instrument_ids=["A"], reads=_reads(),
                                           stale_after={"NEWS": timedelta(0)})
        ids = [f"I{n:03d}" for n in range(7)]
        one = build_pit_evidence_coverage_v1(as_of=NOW, limit=3, instrument_ids=ids, reads=_reads())
        two = build_pit_evidence_coverage_v1(as_of=NOW, limit=3, instrument_ids=list(reversed(ids)), reads=_reads())
        self.assertTrue(one.truncated)
        self.assertEqual(one.returned, 3)
        self.assertEqual(one.content_hash, two.content_hash)
        self.assertEqual(len(one.content_hash), 64)
        self.assertFalse(_keys(json.loads(one.model_dump_json())) & FORBIDDEN)
        with self.assertRaises(ValueError):
            assert_no_forbidden_keys_v1({"a": [{"Score": 1}]})

    def test_row_count_cap_flag_and_synthetic_marker(self) -> None:
        reads = _reads(PRICE_CANDLES_DEVELOPMENT=FamilyReads(
            {"AAA": FamilyRead(ROW_CAP_V1, NOW - timedelta(hours=1), NOW - timedelta(hours=2), "synthetic")}))
        page = build_pit_evidence_coverage_v1(as_of=NOW, limit=5, instrument_ids=["AAA"], reads=reads)
        fam = _fam(page, "AAA", "PRICE_CANDLES_DEVELOPMENT")
        self.assertTrue(fam.row_count_capped)
        self.assertEqual(fam.row_count, ROW_CAP_V1)
        self.assertEqual(fam.evidence_class, "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")
        self.assertEqual(_fam(page, "AAA", "NEWS").evidence_class, "UNAVAILABLE")


class _Cursor:
    """Records SQL; serves canned rows keyed by a SQL fragment; can fail one family."""

    def __init__(self, fail: str | None = None, news_tables: bool = True) -> None:
        self.sql: list[str] = []
        self.fail, self.news_tables = fail, news_tables
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> None:
        self.sql.append(query)
        self._rows = []
        if self.fail and self.fail in query:
            raise RuntimeError("secret provider text")
        if "FROM professional_instruments" in query:
            self._rows = [("AAA",), ("BBB",), ("CCC",)][: params[0]]
        elif "to_regclass" in query:
            self._rows = [(self.news_tables,)]
        elif "pit_macro_observations" in query:
            self._rows = [(2, NOW - timedelta(days=2), date(2026, 6, 1))]
        elif "pit_fundamental_filings" in query:
            self._rows = [("AAA", 4, NOW - timedelta(days=3), date(2026, 6, 30), None)]
        elif "historical_bars" in query:
            self._rows = [("BBB", 9, NOW - timedelta(hours=3), NOW - timedelta(hours=4), "p")]

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class ReaderTests(unittest.TestCase):
    def test_reader_composes_bounded_read_only_queries(self) -> None:
        cursor = _Cursor()
        page = read_pit_evidence_coverage_v1(cursor, limit=2, now=NOW)  # type: ignore[arg-type]
        self.assertTrue(page.truncated)
        self.assertEqual([i.instrument_id for i in page.instruments], ["AAA", "BBB"])
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").row_count, 4)
        self.assertEqual(_fam(page, "BBB", "FUNDAMENTALS_PIT").status, "MISSING")
        self.assertEqual(_fam(page, "BBB", "PRICE_CANDLES_DEVELOPMENT").status, "PRESENT")
        self.assertEqual(_fam(page, "BBB", "MACRO_PIT").row_count, 2)
        self.assertEqual(_fam(page, "AAA", "NEWS").status, "MISSING")
        for query in cursor.sql:
            head = query.lstrip().split(None, 1)[0].upper()
            self.assertIn(head, {"SELECT", "SAVEPOINT", "RELEASE"})
        self.assertTrue(all(" LIMIT " in q.upper() for q in cursor.sql if "FROM pit_" in q or "FROM historical_bars" in q))

    def test_news_rights_table_absent_and_read_failure_do_not_leak(self) -> None:
        page = read_pit_evidence_coverage_v1(_Cursor(news_tables=False), limit=3, now=NOW)  # type: ignore[arg-type]
        self.assertEqual(_fam(page, "AAA", "NEWS").status, "UNAVAILABLE")
        self.assertEqual(_fam(page, "AAA", "NEWS").reasons, ["NEWS_RIGHTS_TABLE_ABSENT"])
        failing = _Cursor(fail="historical_bars")
        page = read_pit_evidence_coverage_v1(failing, limit=3, now=NOW)  # type: ignore[arg-type]
        self.assertEqual(_fam(page, "AAA", "PRICE_CANDLES_DEVELOPMENT").status, "UNAVAILABLE")
        self.assertEqual(_fam(page, "AAA", "FUNDAMENTALS_PIT").status, "PRESENT")
        self.assertNotIn("secret", page.model_dump_json())
        self.assertTrue(any("ROLLBACK TO SAVEPOINT" in q for q in failing.sql))

    def test_instrument_list_failure_is_unavailable(self) -> None:
        page = read_pit_evidence_coverage_v1(_Cursor(fail="professional_instruments"), limit=3, now=NOW)  # type: ignore[arg-type]
        self.assertEqual(page.state, "UNAVAILABLE")
        self.assertIn("INSTRUMENTS_UNAVAILABLE", page.reasons)


if __name__ == "__main__":
    unittest.main()
