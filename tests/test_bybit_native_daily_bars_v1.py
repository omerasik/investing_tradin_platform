"""Native daily kline contract. Every response here is a synthetic fixture, never provider data."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from trade_platform import bybit_native_daily_bars_v1 as daily
from trade_platform.research_data_plane_v1 import T1_NATIVE_DAILY_OHLCV_FRAME, ResearchFrameStoreV1
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

RETRIEVED = datetime(2026, 12, 1, 12, tzinfo=UTC)
START, END = date(2025, 6, 26), date(2026, 8, 18)


def _millis(day: date) -> str:
    return str(int(datetime.combine(day, datetime.min.time(), tzinfo=UTC).timestamp() * 1000))


def _row(day: date, index: int) -> list[str]:
    base = Decimal(60000) + Decimal(index * 37 % 2000)
    return [_millis(day), f"{base}.5", f"{base + 900}.25", f"{base - 800}.75", f"{base + 120}.0",
            f"{1000 + index}.123", f"{(1000 + index) * 61000}.5"]


def _rows(start: date, end: date) -> list[list[str]]:
    return [_row(start + timedelta(days=i), i) for i in range((end - start).days + 1)]


def _body(rows, *, symbol="BTCUSDT", category="linear", ret_code=0) -> bytes:
    payload = {"retCode": ret_code, "retMsg": "OK",
               "result": {"category": category, "symbol": symbol, "list": list(reversed(rows))},
               "retExtInfo": {}, "time": 1764590400000}
    return json.dumps(payload, separators=(",", ":")).encode()


def _parse(body: bytes, *, start=START, end=END, retrieved=RETRIEVED, symbol="BTCUSDT"):
    return daily.parse_daily_kline_page_v1(body, symbol=symbol, start_day=start, end_day=end, retrieved_at=retrieved)


class ContractTests(unittest.TestCase):
    def test_holdout_margin_and_proposed_window(self) -> None:
        self.assertEqual(daily.LAST_ADMISSIBLE_DAY_V1, date(2026, 8, 18))
        self.assertLess(datetime.combine(daily.LAST_ADMISSIBLE_DAY_V1 + timedelta(days=1), datetime.min.time(),
                                         tzinfo=UTC), UNTOUCHED_HOLDOUT_BOUNDARY_V1)
        self.assertEqual((daily.PROPOSED_END_DAY_V1 - daily.PROPOSED_START_DAY_V1).days + 1, 419)

    def test_a_valid_reverse_sorted_page_parses_to_ascending_closed_days(self) -> None:
        body = _body(_rows(START, END))
        page = _parse(body)
        self.assertEqual(len(page.bars), 419)
        self.assertEqual([bar.utc_day for bar in page.bars][:2], [START, START + timedelta(days=1)])
        self.assertEqual(page.bars[0].open, Decimal("60000.5"))
        self.assertEqual(page.bars[-1].bar_close_at, datetime(2026, 8, 19, tzinfo=UTC))
        self.assertEqual(page.raw_page_bytes, len(body))
        self.assertEqual(len(page.raw_page_sha256), 64)

    def test_page_level_refusals(self) -> None:
        rows = _rows(START, START + timedelta(days=3))
        cases = {
            "provider_error_or_unexpected_shape": _body(rows, ret_code=10001),
            "category_or_symbol_mismatch": _body(rows, symbol="ETHUSDT"),
            "response_not_json": b"<html>",
            "response_exceeds_byte_bound": b" " * (daily.MAX_RESPONSE_BYTES_V1 + 1),
        }
        cases["unexpected_result_shape"] = json.dumps({"retCode": 0, "result": {}}).encode()
        for reason, body in cases.items():
            with self.subTest(reason), self.assertRaisesRegex(daily.NativeDailyBarError, reason):
                _parse(body)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "category_or_symbol_mismatch"):
            _parse(_body(rows, category="inverse"))

    def test_row_level_refusals(self) -> None:
        good = _rows(START, START + timedelta(days=2))
        unaligned = [str(int(good[0][0]) + 3_600_000), *good[0][1:]]
        mutations = {
            "unexpected_kline_row_shape": [[*good[0], "extra"]],
            "unparseable_start_time": [["x", *good[0][1:]]],
            "start_time_not_aligned_to_utc_midnight": [unaligned],
            "duplicate_utc_day": [good[0], good[0]],
            "bar_outside_requested_window": [_row(START - timedelta(days=1), 0)],
            "non_positive_or_non_finite_close": [[*good[0][:4], "0", *good[0][5:]]],
            "negative_or_non_finite_volume": [[*good[0][:5], "-1", good[0][6]]],
            "ohlc_bounds_inconsistent": [[good[0][0], good[0][1], "1", *good[0][3:]]],
            "unparseable_turnover": [[*good[0][:6], "NaNx"]],
        }
        for reason, rows in mutations.items():
            with self.subTest(reason), self.assertRaisesRegex(daily.NativeDailyBarError, reason):
                _parse(_body(rows))

    def test_unclosed_bar_is_refused(self) -> None:
        last = START + timedelta(days=2)
        retrieved = datetime.combine(last, datetime.min.time(), tzinfo=UTC) + timedelta(hours=5)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "bar_not_closed_at_retrieval"):
            _parse(_body(_rows(START, last)), end=last, retrieved=retrieved)

    def test_windows_reaching_the_holdout_and_foreign_symbols_are_refused(self) -> None:
        with self.assertRaisesRegex(daily.NativeDailyBarError, "window_reaches_untouched_holdout"):
            _parse(_body([]), end=date(2026, 8, 19))
        with self.assertRaisesRegex(daily.NativeDailyBarError, "symbol_outside_closed_universe"):
            _parse(_body([], symbol="DOGEUSDT"), symbol="DOGEUSDT")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "retrieved_at_requires_timezone"):
            _parse(_body([]), retrieved=RETRIEVED.replace(tzinfo=None))


class FramePathTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ResearchFrameStoreV1(Path(self._tmp.name))
        self.scope = daily.build_acquisition_scope_v1()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, pages, start=START, end=END):
        return daily.write_daily_bar_frame_v1(self.store, pages, symbol="BTCUSDT", start_day=start, end_day=end,
                                              scope_sha256=self.scope["scope_sha256"])

    def test_complete_scope_writes_a_verified_t1_frame_readable_through_duckdb(self) -> None:
        page = _parse(_body(_rows(START, END)))
        manifest = self._write([page])
        self.store.verify(manifest)
        self.assertEqual(manifest.frame_kind, T1_NATIVE_DAILY_OHLCV_FRAME.kind)
        self.assertEqual(manifest.row_count, 419)
        self.assertEqual(manifest.lineage["evidence_tier"], "T1_RETROSPECTIVE")
        self.assertEqual(manifest.lineage["claim_ceiling"], "DESCRIPTIVE_ONLY_NO_PERFORMANCE_CLAIM")
        self.assertEqual(manifest.lineage["acquisition_scope_sha256"], self.scope["scope_sha256"])
        rows = list(self.store.iter_rows(manifest))
        self.assertTrue(all(row[4] is None for row in rows))  # market_knowledge_at
        queried = daily.query_daily_bars_v1(self.store, manifest, start_day=date(2025, 8, 20), end_day=END)
        self.assertEqual(len(queried), 364)
        self.assertEqual(queried[0][1], "2025-08-20")
        expected = [(row[0], row[1], row[6], row[7], row[8], row[9]) for row in rows if row[1] >= "2025-08-20"]
        self.assertEqual(queried, expected)

    def test_rewriting_identical_pages_gives_the_identical_frame(self) -> None:
        body = _body(_rows(START, END))
        first, second = self._write([_parse(body)]), self._write([_parse(body)])
        self.assertEqual(first.manifest_hash, second.manifest_hash)
        self.assertEqual(first.logical_content_hash, second.logical_content_hash)

    def test_measured_fixture_frame_is_small(self) -> None:
        manifest = self._write([_parse(_body(_rows(START, END)))])
        self.assertLess(manifest.total_bytes, 64 * 1024)  # 419 symbol-days, measured well under 64 KiB

    def test_incomplete_duplicated_or_foreign_pages_are_refused(self) -> None:
        gap = [row for index, row in enumerate(_rows(START, END)) if index != 10]
        with self.assertRaisesRegex(daily.NativeDailyBarError, "scope_incomplete_missing_utc_days"):
            self._write([_parse(_body(gap))])
        self.assertEqual(daily.missing_days_v1([_parse(_body(gap))], start_day=START, end_day=END),
                         [START + timedelta(days=10)])
        half = START + timedelta(days=200)
        first = _parse(_body(_rows(START, half)), end=half)
        overlap = _parse(_body(_rows(half, END)), start=half)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "duplicate_utc_day_across_pages"):
            self._write([first, overlap])
        eth = _parse(_body(_rows(START, END), symbol="ETHUSDT"), symbol="ETHUSDT")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "pages_missing_or_for_another_symbol"):
            self._write([eth])
        with self.assertRaisesRegex(daily.NativeDailyBarError, "pages_missing_or_for_another_symbol"):
            self._write([])

    def test_query_refuses_the_holdout_and_other_frame_kinds(self) -> None:
        manifest = self._write([_parse(_body(_rows(START, END)))])
        with self.assertRaisesRegex(daily.NativeDailyBarError, "query_window_invalid_or_reaches_holdout"):
            daily.query_daily_bars_v1(self.store, manifest, start_day=START, end_day=date(2026, 8, 19))
        other = self.store.write_frame(
            T1_NATIVE_DAILY_OHLCV_FRAME.__class__("OTHER", "1", T1_NATIVE_DAILY_OHLCV_FRAME.schema,
                                                  T1_NATIVE_DAILY_OHLCV_FRAME.sort_key), [], lineage={})
        with self.assertRaisesRegex(daily.NativeDailyBarError, "manifest_is_not_a_native_daily_frame"):
            daily.query_daily_bars_v1(self.store, other, start_day=START, end_day=END)


class AcquisitionScopeTests(unittest.TestCase):
    def test_btc_first_scope_is_one_exact_bounded_request_and_not_authorized(self) -> None:
        scope = daily.build_acquisition_scope_v1()
        self.assertEqual(scope["symbols"], ["BTCUSDT"])
        self.assertEqual(scope["request_count"], 1)
        request = scope["requests"][0]
        self.assertEqual((request["method"], request["host"], request["path"]), ("GET", "api.bybit.com", "/v5/market/kline"))
        self.assertEqual(request["params"], {
            "category": "linear", "symbol": "BTCUSDT", "interval": "D",
            "start": "1750896000000", "end": "1787097599999", "limit": "1000"})
        self.assertEqual(request["expected_rows"], 419)
        self.assertEqual(scope["max_total_response_bytes"], 262_144)
        self.assertEqual(scope["authorization"], "NOT_AUTHORIZED")
        self.assertEqual(scope["execution_rules"]["automatic_retries"], 0)
        self.assertIn("/v5/market/mark-price-kline", scope["excluded"])
        self.assertIn("/v5/market/funding/history", scope["excluded"])
        self.assertEqual(scope, daily.build_acquisition_scope_v1())

    def test_expansion_follows_btc_eth_sol_priority(self) -> None:
        scope = daily.build_acquisition_scope_v1(symbols=("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        self.assertEqual([item["params"]["symbol"] for item in scope["requests"]], ["BTCUSDT", "ETHUSDT", "SOLUSDT"])
        self.assertEqual(scope["expected_rows_total"], 3 * 419)
        self.assertNotEqual(scope["scope_sha256"], daily.build_acquisition_scope_v1()["scope_sha256"])
        for symbols, reason in ((("ETHUSDT", "BTCUSDT"), "priority"), ((), "empty"),
                                (("BTCUSDT", "BTCUSDT"), "duplicated"), (("DOGEUSDT",), "priority")):
            with self.subTest(symbols), self.assertRaisesRegex(daily.NativeDailyBarError, reason):
                daily.build_acquisition_scope_v1(symbols=symbols)

    def test_long_windows_split_into_bounded_pages_and_the_holdout_is_refused(self) -> None:
        scope = daily.build_acquisition_scope_v1(start_day=date(2023, 1, 1))
        self.assertEqual(scope["request_count"], 2)
        self.assertEqual([item["expected_rows"] for item in scope["requests"]], [1000, scope["days_per_symbol"] - 1000])
        self.assertEqual(scope["requests"][1]["first_day"], "2025-09-27")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "window_reaches_untouched_holdout"):
            daily.build_acquisition_scope_v1(end_day=date(2026, 8, 19))


if __name__ == "__main__":
    unittest.main()
