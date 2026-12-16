"""Binance Vision USD-M daily archive contract: synthetic archive files only, no network."""

from __future__ import annotations

import copy
import hashlib
import io
import tempfile
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from trade_platform import binance_vision_um_daily_bars_v1 as bv
from trade_platform import bybit_native_daily_bars_v1 as bybit
from trade_platform.research_data_plane_v1 import NATIVE_DAILY_OHLCV_FRAME, ResearchFrameStoreV1

RETRIEVED = datetime(2026, 12, 1, 12, tzinfo=UTC)
START, END = date(2025, 6, 26), date(2026, 8, 18)
FIXTURE = bv.ORIGIN_SYNTHETIC_FIXTURE
Error = bv.BinanceVisionDailyBarError


def _ms(day: date) -> int:
    return int(datetime.combine(day, datetime.min.time(), tzinfo=UTC).timestamp() * 1000)


def _row(day: date) -> list[str]:
    index = (day - START).days
    base = Decimal(60000) + Decimal(index * 37 % 2000)
    open_ms = _ms(day)
    return [str(open_ms), f"{base}.5", f"{base + 900}.25", f"{base - 800}.75", f"{base + 120}.0",
            f"{1000 + index}.123", str(open_ms + 86_399_999), f"{(1000 + index) * 61000}.5", str(500000 + index),
            f"{500 + index}.1", f"{(500 + index) * 61000}.2", "0"]


def _rows(first: date, last: date) -> list[list[str]]:
    return [_row(first + timedelta(days=i)) for i in range((last - first).days + 1)]


def _zip(rows, member: str, *, extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, "".join(",".join(row) + "\n" for row in rows))
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _checksum(zip_bytes: bytes, name: str) -> bytes:
    return f"{hashlib.sha256(zip_bytes).hexdigest()}  {name}\n".encode()


def _file(request, *, rows=None, zip_bytes=None, checksum=None, retrieved=RETRIEVED, sha=None):
    if zip_bytes is None:
        if rows is None:
            rows = _rows(date.fromisoformat(request["first_day"]), date.fromisoformat(request["last_day"]))
        zip_bytes = _zip(rows, request["csv_member"])
    if checksum is None:
        checksum = _checksum(zip_bytes, request["file_name"])
    return bv.ArchiveFileV1(sha or request["request_sha256"], retrieved, zip_bytes, checksum)


def _rehash(scope):
    body = {key: value for key, value in scope.items() if key != "scope_sha256"}
    return {**body, "scope_sha256": bv._sha(body)}


SCOPE = bv.build_acquisition_scope_v1()
MONTH = next(item for item in SCOPE["requests"] if item["period"] == "monthly")


def _parse(archive_file, request=MONTH):
    return bv.parse_archive_file_v1(archive_file, request=request)


class ScopeTests(unittest.TestCase):
    def test_btc_scope_uses_whole_months_and_daily_files_at_both_edges(self) -> None:
        plan = [(item["period"], item["first_day"], item["last_day"]) for item in SCOPE["requests"]]
        self.assertEqual(plan[:5], [("daily", f"2025-06-{d}", f"2025-06-{d}") for d in range(26, 31)])
        monthly = [item for item in plan if item[0] == "monthly"]
        self.assertEqual((monthly[0][1], monthly[-1][2]), ("2025-07-01", "2026-07-31"))
        self.assertEqual(len(monthly), 13)
        self.assertEqual(plan[-18:], [("daily", f"2026-08-{d:02d}", f"2026-08-{d:02d}") for d in range(1, 19)])
        self.assertEqual((SCOPE["file_count"], SCOPE["http_get_count"]), (36, 72))
        self.assertEqual(sum(item["expected_rows"] for item in SCOPE["requests"]), 419)
        self.assertEqual(SCOPE["expected_rows_total"], 419)

    def test_no_requested_file_reaches_the_holdout(self) -> None:
        self.assertTrue(all(date.fromisoformat(item["last_day"]) <= bv.LAST_ADMISSIBLE_DAY_V1
                            for item in SCOPE["requests"]))
        self.assertNotIn("/data/futures/um/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2026-08.zip",
                         [item["path"] for item in SCOPE["requests"]])
        with self.assertRaisesRegex(Error, "window_reaches_untouched_holdout"):
            bv.build_acquisition_scope_v1(end_day=bv.LAST_ADMISSIBLE_DAY_V1 + timedelta(days=1))

    def test_paths_follow_the_publisher_layout(self) -> None:
        self.assertEqual(MONTH["path"], "/data/futures/um/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2025-07.zip")
        self.assertEqual(MONTH["checksum_path"], MONTH["path"] + ".CHECKSUM")
        self.assertEqual(MONTH["csv_member"], "BTCUSDT-1d-2025-07.csv")
        self.assertEqual(SCOPE["requests"][0]["path"],
                         "/data/futures/um/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2025-06-26.zip")
        self.assertTrue(all(item["host"] == "data.binance.vision" and item["method"] == "GET"
                            for item in SCOPE["requests"]))

    def test_scope_is_unauthorized_distinct_and_carries_the_rights_record(self) -> None:
        self.assertEqual(SCOPE["authorization"], "NOT_AUTHORIZED")
        self.assertEqual(SCOPE["source_contract"], "binance-vision-um-daily-kline-v1")
        self.assertNotEqual(SCOPE["scope_sha256"], bybit.build_acquisition_scope_v1()["scope_sha256"])
        rights = SCOPE["rights"]
        self.assertEqual(rights["status"], "OWNER_CONFIRMATION_REQUIRED")
        self.assertEqual((rights["terms_version"], rights["terms_last_updated"]), ("1.0", "2026-08-26"))
        self.assertIn("purely personal non-production research", rights["permitted_use_clause_4_1"])
        self.assertEqual(len(rights["owner_must_confirm"]), 3)
        self.assertTrue(rights["cloud_processing"].startswith("NOT_DETERMINED"))
        self.assertTrue(rights["retention"].startswith("NOT_DETERMINED"))
        self.assertIn("not a legal eligibility finding", rights["purpose_note"])
        self.assertEqual(SCOPE["actual_bytes"], "unknown until an authorized retrieval; the bound is not an estimate")
        rules = SCOPE["execution_rules"]
        self.assertEqual((rules["automatic_retries"], rules["follow_redirects"], rules["concurrency"]), (0, False, 1))

    def test_symbol_rules(self) -> None:
        with self.assertRaisesRegex(Error, "symbols_must_follow_btc_eth_sol_priority"):
            bv.build_acquisition_scope_v1(symbols=("ETHUSDT", "BTCUSDT"))
        with self.assertRaisesRegex(Error, "symbols_empty_or_duplicated"):
            bv.build_acquisition_scope_v1(symbols=())

    def test_forged_or_mutated_scopes_are_refused(self) -> None:
        for mutate in (
            lambda s: s["requests"][0].update(host="data.binance.vision.example"),
            lambda s: s["rights"].update(status="CONFIRMED"),
            lambda s: s.update(authorization="AUTHORIZED"),
            lambda s: s["requests"].append(copy.deepcopy(s["requests"][0])),
        ):
            forged = copy.deepcopy(SCOPE)
            mutate(forged)
            with self.subTest(), self.assertRaisesRegex(Error, "scope_not_canonical_or_tampered"):
                bv.verify_acquisition_scope_v1(_rehash(forged))
        with self.assertRaisesRegex(Error, "scope_malformed"):
            bv.verify_acquisition_scope_v1({})

    def test_mutating_a_built_scope_cannot_change_the_rights_constant(self) -> None:
        mutated = bv.build_acquisition_scope_v1()
        mutated["rights"]["owner_must_confirm"].clear()
        mutated["rights"]["excluded_uses"].append("forged")
        self.assertEqual(bv.build_acquisition_scope_v1(), SCOPE)
        self.assertEqual(len(bv.RIGHTS_V1["owner_must_confirm"]), 3)

    def test_authorization_request_lists_owner_statements_unfilled(self) -> None:
        request = bv.build_authorization_request_v1(SCOPE)
        self.assertEqual(request["status"], "AWAITING_OWNER_NOT_AUTHORIZED")
        self.assertEqual(request["scope_sha256"], SCOPE["scope_sha256"])
        self.assertEqual(len(request["files"]), 36)
        self.assertTrue(all(value.startswith("REQUIRED") for value in request["owner_must_state"].values()))
        self.assertEqual(request["terms"]["terms_text_sha256"], bv.RIGHTS_V1["terms_text_sha256"])
        self.assertEqual(request, bv.build_authorization_request_v1(copy.deepcopy(SCOPE)))
        forged = copy.deepcopy(SCOPE)
        forged["requests"][0]["path"] = "/data/spot/x.zip"
        with self.assertRaisesRegex(Error, "scope_not_canonical_or_tampered"):
            bv.build_authorization_request_v1(_rehash(forged))


class ParserTests(unittest.TestCase):
    def test_good_monthly_file_parses_exactly(self) -> None:
        parsed = _parse(_file(MONTH))
        self.assertEqual(len(parsed.bars), 31)
        self.assertEqual(parsed.bars[0].utc_day, date(2025, 7, 1))
        self.assertEqual(parsed.bars[0].provider_turnover, Decimal(_row(date(2025, 7, 1))[7]))
        self.assertEqual(parsed.zip_sha256, hashlib.sha256(_file(MONTH).zip_bytes).hexdigest())

    def test_checksum_refusals(self) -> None:
        good = _file(MONTH)
        cases = {
            "checksum_mismatch": _checksum(b"other", MONTH["file_name"]),
            "checksum_names_another_file": _checksum(good.zip_bytes, "BTCUSDT-1d-2025-08.zip"),
            "checksum_malformed": b"not a checksum\n",
            "checksum_exceeds_byte_bound": b"0" * 600,
            "checksum_not_ascii": "é".encode(),
        }
        for reason, checksum in cases.items():
            with self.subTest(reason), self.assertRaisesRegex(Error, reason):
                _parse(_file(MONTH, zip_bytes=good.zip_bytes, checksum=checksum))

    def test_archive_refusals(self) -> None:
        rows = _rows(date(2025, 7, 1), date(2025, 7, 31))
        cases = {
            "zip_must_hold_exactly_the_named_csv_member": [
                _zip(rows, MONTH["csv_member"], extra={"other.csv": b"x"}),
                _zip(rows, "BTCUSDT-1d-2025-07-renamed.csv"),
            ],
            "not_a_zip_archive": [b"plain text"],
            "zip_exceeds_byte_bound": [b"0" * (bv.MAX_ZIP_BYTES_V1 + 1)],
        }
        for reason, payloads in cases.items():
            for payload in payloads:
                with self.subTest(reason), self.assertRaisesRegex(Error, reason):
                    _parse(_file(MONTH, zip_bytes=payload))

    def test_row_refusals(self) -> None:
        rows = _rows(date(2025, 7, 1), date(2025, 7, 31))
        first = rows[0]
        micro = [first[0] + "000", *first[1:6], first[6] + "999", *first[7:]]
        cases = {
            "header_or_non_numeric_open_time_refused": [["open_time", *first[1:]], *rows],
            "unexpected_csv_row_shape": [[*first, "extra"], *rows[1:]],
            "open_time_not_13_digit_milliseconds": [micro, *rows[1:]],
            "close_time_is_not_open_plus_one_day": [[*first[:6], str(int(first[6]) + 1), *first[7:]], *rows[1:]],
            "open_time_not_aligned_to_utc_midnight": [
                [str(int(first[0]) + 3_600_000), *first[1:6], str(int(first[6]) + 3_600_000), *first[7:]], *rows[1:]],
            "duplicate_utc_day": [first, *rows],
            "bar_outside_requested_file_window": [_row(date(2025, 8, 1)), *rows[1:]],
            "file_incomplete_missing_utc_days": rows[1:],
            "non_positive_price": [[first[0], first[1], first[2], first[3], "0", *first[5:]], *rows[1:]],
            "ohlc_bounds_inconsistent": [[first[0], first[1], "1", *first[3:]], *rows[1:]],
            "unparseable_open": [[first[0], "6E+4", *first[2:]], *rows[1:]],
            "unparseable_quote_asset_volume": [[*first[:7], " 1.0", *first[8:]], *rows[1:]],
            "negative_volume_or_quote_asset_volume": [[*first[:5], "-1", *first[6:]], *rows[1:]],
            "unparseable_number_of_trades": [[*first[:8], "1.5", *first[9:]], *rows[1:]],
            "negative_taker_buy_base_asset_volume": [[*first[:9], "-2", *first[10:]], *rows[1:]],
        }
        for reason, mutated in cases.items():
            with self.subTest(reason), self.assertRaisesRegex(Error, reason):
                _parse(_file(MONTH, rows=mutated))

    def test_retrieval_and_identity_refusals(self) -> None:
        with self.assertRaisesRegex(Error, "bar_not_closed_at_retrieval"):
            _parse(_file(MONTH, retrieved=datetime(2025, 7, 31, 12, tzinfo=UTC)))
        with self.assertRaisesRegex(Error, "retrieved_at_requires_timezone"):
            _parse(_file(MONTH, retrieved=RETRIEVED.replace(tzinfo=None)))
        with self.assertRaisesRegex(Error, "file_answers_another_request"):
            _parse(_file(MONTH, sha="0" * 64))
        with self.assertRaisesRegex(Error, "request_malformed"):
            _parse(_file(MONTH), request={"symbol": "BTCUSDT"})


class FramePathTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ResearchFrameStoreV1(Path(self._tmp.name))
        self.files = [_file(item) for item in SCOPE["requests"]]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, files, *, scope=SCOPE, symbol="BTCUSDT", origin=FIXTURE):
        return bv.write_daily_bar_frame_v1(self.store, files, scope=scope, symbol=symbol, origin=origin)

    def test_complete_fixture_scope_writes_a_t0_frame_readable_through_duckdb(self) -> None:
        manifest = self._write(self.files)
        self.store.verify(manifest)
        self.assertEqual((manifest.frame_kind, manifest.row_count), (NATIVE_DAILY_OHLCV_FRAME.kind, 419))
        lineage = manifest.lineage
        self.assertEqual((lineage["data_origin"], lineage["evidence_tier"]), ("SYNTHETIC_FIXTURE", "T0_SYNTHETIC"))
        self.assertEqual(lineage["source_contract"], "binance-vision-um-daily-kline-v1")
        self.assertEqual(lineage["acquisition_scope_sha256"], SCOPE["scope_sha256"])
        self.assertEqual(lineage["rights"]["terms_version"], "1.0")
        self.assertEqual(len(lineage["files"]), 36)
        rows = list(self.store.iter_rows(manifest))
        self.assertTrue(all(row[4] is None and row[12] == bv.SOURCE_CONTRACT_V1 for row in rows))
        queried = bybit.query_daily_bars_v1(self.store, manifest, start_day=date(2025, 8, 20), end_day=END)
        self.assertEqual(len(queried), 364)
        self.assertEqual(queried[-1][1], "2026-08-18")
        self.assertEqual(self._write(list(reversed(self.files))).manifest_hash, manifest.manifest_hash)

    def test_provider_origin_and_membership_refusals(self) -> None:
        with self.assertRaisesRegex(Error, "provider_origin_requires_reviewed_authorized_runner_not_built"):
            self._write(self.files, origin="RECORDED_PROVIDER_RESPONSE")
        for files in (self.files[:-1], [*self.files, self.files[0]]):
            with self.subTest(len(files)), self.assertRaisesRegex(Error, "files_do_not_match_scope_requests_exactly"):
                self._write(files)
        with self.assertRaisesRegex(Error, "symbol_not_in_scope"):
            self._write(self.files, symbol="ETHUSDT")
        forged = copy.deepcopy(SCOPE)
        forged["requests"][0]["host"] = "mirror.example"
        with self.assertRaisesRegex(Error, "scope_not_canonical_or_tampered"):
            self._write(self.files, scope=_rehash(forged))

    def test_realistic_quote_asset_volume_is_stored_exactly(self) -> None:
        rows = _rows(date(2025, 7, 1), date(2025, 7, 31))
        rows[0][7] = "25000000000.123456789012345678"
        files = [_file(MONTH, rows=rows) if item.request_sha256 == MONTH["request_sha256"] else item
                 for item in self.files]
        manifest = self._write(files)
        stored = {row[1]: row for row in self.store.iter_rows(manifest)}
        self.assertEqual(stored["2025-07-01"][11], Decimal("25000000000.123456789012345678"))


if __name__ == "__main__":
    unittest.main()
