"""Native daily kline contract. Every response here is a synthetic fixture, never provider data."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from trade_platform import bybit_native_daily_bars_v1 as daily
from trade_platform.research_data_plane_v1 import (
    NATIVE_DAILY_OHLCV_FRAME,
    FrameSchemaV1,
    ResearchDataPlaneError,
    ResearchFrameStoreV1,
)
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

RETRIEVED = datetime(2026, 12, 1, 12, tzinfo=UTC)
START, END = date(2025, 6, 26), date(2026, 8, 18)
FIXTURE = daily.ORIGIN_SYNTHETIC_FIXTURE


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


def _scope(**kwargs):
    return daily.build_acquisition_scope_v1(**kwargs)


def _response(request, body=None, retrieved=RETRIEVED):
    if body is None:
        body = _body(_rows(date.fromisoformat(request["first_day"]), date.fromisoformat(request["last_day"])),
                     symbol=request["params"]["symbol"])
    return daily.RecordedResponseV1(request["request_sha256"], retrieved, body)


def _rehash(scope):
    body = {key: value for key, value in scope.items() if key != "scope_sha256"}
    return {**body, "scope_sha256": daily._sha(body)}


SMALL = _scope(start_day=START, end_day=START + timedelta(days=3))
SMALL_REQUEST = SMALL["requests"][0]


def _parse(body: bytes, *, request=SMALL_REQUEST, retrieved=RETRIEVED):
    return daily.parse_daily_kline_page_v1(body, request=request, retrieved_at=retrieved)


class ContractTests(unittest.TestCase):
    def test_holdout_margin_and_proposed_window(self) -> None:
        self.assertEqual(daily.LAST_ADMISSIBLE_DAY_V1, date(2026, 8, 18))
        self.assertLess(datetime.combine(daily.LAST_ADMISSIBLE_DAY_V1 + timedelta(days=1), datetime.min.time(),
                                         tzinfo=UTC), UNTOUCHED_HOLDOUT_BOUNDARY_V1)
        self.assertEqual((daily.PROPOSED_END_DAY_V1 - daily.PROPOSED_START_DAY_V1).days + 1, 419)

    def test_a_valid_reverse_sorted_page_parses_to_ascending_closed_days(self) -> None:
        request = _scope()["requests"][0]
        body = _body(_rows(START, END))
        page = _parse(body, request=request)
        self.assertEqual(len(page.bars), 419)
        self.assertEqual([bar.utc_day for bar in page.bars][:2], [START, START + timedelta(days=1)])
        self.assertEqual(page.bars[0].open, Decimal("60000.5"))
        self.assertEqual(page.bars[-1].bar_close_at, datetime(2026, 8, 19, tzinfo=UTC))
        self.assertEqual((page.raw_page_bytes, page.request_sha256), (len(body), request["request_sha256"]))

    def test_page_level_refusals(self) -> None:
        rows = _rows(START, START + timedelta(days=3))
        cases = {
            "provider_error_or_unexpected_shape": _body(rows, ret_code=10001),
            "category_or_symbol_mismatch": _body(rows, symbol="ETHUSDT"),
            "response_not_json": b"<html>",
            "response_exceeds_byte_bound": b" " * (daily.MAX_RESPONSE_BYTES_V1 + 1),
            "unexpected_result_shape": json.dumps({"retCode": 0, "result": {}}).encode(),
        }
        for reason, body in cases.items():
            with self.subTest(reason), self.assertRaisesRegex(daily.NativeDailyBarError, reason):
                _parse(body)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "category_or_symbol_mismatch"):
            _parse(_body(rows, category="inverse"))
        with self.assertRaisesRegex(daily.NativeDailyBarError, "request_malformed"):
            _parse(_body(rows), request={"params": {}})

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
        for index, text in enumerate((" 60000.5", "60_000.5", "6E+4", "NaN", "Infinity", "60000.", ".5", "+1",
                                      "\u0666\u0660\u0660\u0660\u0660")):
            mutations[f"unparseable_open#{index}"] = [[good[0][0], text, *good[0][2:]]]
        for index, text in enumerate(("\u00b2", "\u0661\u0667\u0665\u0660")):
            mutations[f"unparseable_start_time#{index}"] = [[text, *good[0][1:]]]
        for label, rows in mutations.items():
            reason = label.split("#")[0]
            with self.subTest(label), self.assertRaisesRegex(daily.NativeDailyBarError, reason):
                _parse(_body(rows))

    def test_unclosed_bar_and_naive_retrieval_are_refused(self) -> None:
        last = START + timedelta(days=3)
        retrieved = datetime.combine(last, datetime.min.time(), tzinfo=UTC) + timedelta(hours=5)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "bar_not_closed_at_retrieval"):
            _parse(_body(_rows(START, last)), retrieved=retrieved)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "retrieved_at_requires_timezone"):
            _parse(_body([]), retrieved=RETRIEVED.replace(tzinfo=None))


class ScopeTests(unittest.TestCase):
    def test_mutating_a_built_scope_cannot_change_the_canonical_scope(self) -> None:
        reference = _scope()
        mutated = _scope()
        mutated["host_eligibility"]["public_terms_reviewed_2026_12_15"].append("forged acceptance")
        mutated["host_eligibility"]["status"] = "RESOLVED"
        mutated["execution_rules"]["retain"].clear()
        mutated["requests"][0]["params"]["symbol"] = "ETHUSDT"
        self.assertEqual(_scope(), reference)
        self.assertEqual(daily.HOST_ELIGIBILITY_V1["status"], "UNRESOLVED")
        self.assertEqual(len(daily.HOST_ELIGIBILITY_V1["public_terms_reviewed_2026_12_15"]), 4)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "scope_not_canonical_or_tampered"):
            daily.verify_acquisition_scope_v1(_rehash(mutated))

    def test_btc_first_scope_is_one_exact_bounded_request_and_not_authorized(self) -> None:
        scope = _scope()
        self.assertEqual(scope["symbols"], ["BTCUSDT"])
        self.assertEqual(scope["request_count"], 1)
        request = scope["requests"][0]
        self.assertEqual((request["method"], request["host"], request["path"]), ("GET", "api.bybit.com", "/v5/market/kline"))
        self.assertEqual(request["params"], {"category": "linear", "symbol": "BTCUSDT", "interval": "D",
                                             "start": "1750896000000", "end": "1787097599999", "limit": "1000"})
        self.assertEqual(request["expected_rows"], 419)
        self.assertEqual(request["request_sha256"],
                         daily._sha({key: value for key, value in request.items() if key != "request_sha256"}))
        self.assertEqual(scope["max_total_response_bytes"], 262_144)
        self.assertEqual(scope["authorization"], "NOT_AUTHORIZED")
        self.assertIn("/v5/market/mark-price-kline", scope["excluded"])
        self.assertIn("/v5/market/funding/history", scope["excluded"])
        self.assertEqual(scope, _scope())
        self.assertEqual(daily.verify_acquisition_scope_v1(scope), scope)

    def test_runner_rules_and_unresolved_eea_eligibility_are_part_of_the_scope(self) -> None:
        scope = _scope()
        rules = scope["execution_rules"]
        self.assertEqual((rules["automatic_retries"], rules["follow_redirects"], rules["accept_status"]), (0, False, 200))
        self.assertEqual(rules["streamed_byte_cap"], daily.MAX_RESPONSE_BYTES_V1)
        self.assertIn("raw response bytes", rules["retain"])
        self.assertIn("403", rules["refuse"])
        self.assertEqual(scope["host_eligibility"]["status"], "UNRESOLVED")
        self.assertIn("api.bybit.eu", scope["host_eligibility"]["finding"])
        self.assertTrue(any("host eligibility" in item for item in scope["requires"]))

    def test_expansion_follows_btc_eth_sol_priority(self) -> None:
        scope = _scope(symbols=("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        self.assertEqual([item["params"]["symbol"] for item in scope["requests"]], ["BTCUSDT", "ETHUSDT", "SOLUSDT"])
        self.assertEqual(scope["expected_rows_total"], 3 * 419)
        self.assertNotEqual(scope["scope_sha256"], _scope()["scope_sha256"])
        for symbols, reason in ((("ETHUSDT", "BTCUSDT"), "priority"), ((), "empty"),
                                (("BTCUSDT", "BTCUSDT"), "duplicated"), (("DOGEUSDT",), "priority")):
            with self.subTest(symbols), self.assertRaisesRegex(daily.NativeDailyBarError, reason):
                _scope(symbols=symbols)

    def test_long_windows_split_into_bounded_pages_and_the_holdout_is_refused(self) -> None:
        scope = _scope(start_day=date(2023, 1, 1))
        self.assertEqual(scope["request_count"], 2)
        self.assertEqual([item["expected_rows"] for item in scope["requests"]], [1000, scope["days_per_symbol"] - 1000])
        self.assertEqual(scope["requests"][1]["first_day"], "2025-09-27")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "window_reaches_untouched_holdout"):
            _scope(end_day=date(2026, 8, 19))

    def test_forged_or_tampered_scopes_are_refused_even_with_recomputed_hashes(self) -> None:
        scope = _scope()
        eu_host = copy.deepcopy(scope)
        eu_host["requests"][0]["host"] = "api.bybit.eu"
        request = {key: value for key, value in eu_host["requests"][0].items() if key != "request_sha256"}
        eu_host["requests"][0]["request_sha256"] = daily._sha(request)
        widened = copy.deepcopy(scope)
        widened["requests"][0]["params"]["interval"] = "1"
        authorized = {**scope, "authorization": "AUTHORIZED"}
        eligible = {**scope, "host_eligibility": {**scope["host_eligibility"], "status": "RESOLVED"}}
        for name, forged in (("host", _rehash(eu_host)), ("interval", _rehash(widened)),
                             ("authorization", _rehash(authorized)), ("eligibility", _rehash(eligible)),
                             ("hash", {**scope, "scope_sha256": "0" * 64})):
            with self.subTest(name), self.assertRaisesRegex(daily.NativeDailyBarError, "scope_not_canonical_or_tampered"):
                daily.verify_acquisition_scope_v1(forged)
        with self.assertRaisesRegex(daily.NativeDailyBarError, "scope_malformed"):
            daily.verify_acquisition_scope_v1({"symbols": ["BTCUSDT"]})


class FramePathTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ResearchFrameStoreV1(Path(self._tmp.name))
        self.scope = _scope()
        self.request = self.scope["requests"][0]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, responses, *, scope=None, symbol="BTCUSDT", origin=FIXTURE):
        return daily.write_daily_bar_frame_v1(self.store, responses, scope=scope or self.scope, symbol=symbol,
                                              origin=origin)

    def test_complete_fixture_scope_writes_a_verified_t0_frame_readable_through_duckdb(self) -> None:
        manifest = self._write([_response(self.request)])
        self.store.verify(manifest)
        self.assertEqual(manifest.frame_kind, NATIVE_DAILY_OHLCV_FRAME.kind)
        self.assertEqual(manifest.row_count, 419)
        self.assertEqual(manifest.lineage["data_origin"], "SYNTHETIC_FIXTURE")
        self.assertEqual(manifest.lineage["evidence_tier"], "T0_SYNTHETIC")
        self.assertEqual(manifest.lineage["claim_ceiling"], "SYNTHETIC_FIXTURE_NO_MARKET_CLAIM")
        self.assertEqual(manifest.lineage["acquisition_scope_sha256"], self.scope["scope_sha256"])
        self.assertEqual([page["request_sha256"] for page in manifest.lineage["pages"]], [self.request["request_sha256"]])
        rows = list(self.store.iter_rows(manifest))
        self.assertTrue(all(row[4] is None and row[13] == "SYNTHETIC_FIXTURE" for row in rows))
        self.assertTrue(all(row[14] == self.request["request_sha256"] for row in rows))
        queried = daily.query_daily_bars_v1(self.store, manifest, start_day=date(2025, 8, 20), end_day=END)
        self.assertEqual(len(queried), 364)
        self.assertEqual(queried[0][1], "2025-08-20")
        expected = [(row[0], row[1], row[6], row[7], row[8], row[9], row[13]) for row in rows if row[1] >= "2025-08-20"]
        self.assertEqual(queried, expected)

    def test_realistic_turnover_magnitude_is_stored_exactly_and_overflow_is_refused(self) -> None:
        # A BTCUSDT daily turnover above 1e10 USDT needs more than the default 28-digit decimal
        # context at scale 18; the frame column holds up to 20 integer digits.
        rows = _rows(START, START + timedelta(days=3))
        rows[0][6] = "25000000000.123456789012345678"
        manifest = daily.write_daily_bar_frame_v1(self.store, [_response(SMALL_REQUEST, _body(rows))],
                                                  scope=SMALL, symbol="BTCUSDT", origin=FIXTURE)
        stored = next(iter(self.store.iter_rows(manifest)))
        self.assertEqual(stored[11], Decimal("25000000000.123456789012345678"))
        rows[0][6] = "123456789012345678901.5"
        with self.assertRaisesRegex(ResearchDataPlaneError, "provider_turnover_exceeds_frame_precision"):
            daily.write_daily_bar_frame_v1(self.store, [_response(SMALL_REQUEST, _body(rows))],
                                           scope=SMALL, symbol="BTCUSDT", origin=FIXTURE)
        rows[0][6] = "1.1234567890123456789"
        with self.assertRaisesRegex(ResearchDataPlaneError, "provider_turnover_exceeds_frame_scale"):
            daily.write_daily_bar_frame_v1(self.store, [_response(SMALL_REQUEST, _body(rows))],
                                           scope=SMALL, symbol="BTCUSDT", origin=FIXTURE)

    def test_rewriting_identical_responses_gives_the_identical_frame(self) -> None:
        first = self._write([_response(self.request)])
        second = self._write([_response(self.request)])
        self.assertEqual((first.manifest_hash, first.logical_content_hash),
                         (second.manifest_hash, second.logical_content_hash))

    def test_measured_fixture_frame_is_small(self) -> None:
        manifest = self._write([_response(self.request)])
        self.assertLess(manifest.total_bytes, 64 * 1024)  # 419 symbol-days, measured well under 64 KiB

    def test_multi_request_scope_needs_exactly_its_own_pages(self) -> None:
        scope = _scope(start_day=date(2023, 1, 1))
        first, second = (_response(request) for request in scope["requests"])
        manifest = self._write([second, first], scope=scope)
        self.assertEqual(manifest.row_count, scope["days_per_symbol"])
        for responses in ([first], [first, first, second], [first, second, _response(self.request)]):
            with self.subTest(len(responses)), self.assertRaisesRegex(
                    daily.NativeDailyBarError, "responses_do_not_match_scope_requests_exactly"):
                self._write(responses, scope=scope)

    def test_responses_bound_to_another_scope_or_window_are_refused(self) -> None:
        other_window = _scope(start_day=date(2025, 7, 1))["requests"][0]
        with self.assertRaisesRegex(daily.NativeDailyBarError, "responses_do_not_match_scope_requests_exactly"):
            self._write([_response(other_window)])
        forged = daily.RecordedResponseV1("f" * 64, RETRIEVED, _body(_rows(START, END)))
        with self.assertRaisesRegex(daily.NativeDailyBarError, "responses_do_not_match_scope_requests_exactly"):
            self._write([forged])

    def test_body_is_re_parsed_against_its_request_at_the_writer(self) -> None:
        eth_body = _body(_rows(START, END), symbol="ETHUSDT")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "category_or_symbol_mismatch"):
            self._write([_response(self.request, body=eth_body)])
        gap = [row for index, row in enumerate(_rows(START, END)) if index != 10]
        with self.assertRaisesRegex(daily.NativeDailyBarError, "scope_incomplete_missing_utc_days"):
            self._write([_response(self.request, body=_body(gap))])

    def test_symbol_scope_and_origin_are_enforced(self) -> None:
        with self.assertRaisesRegex(daily.NativeDailyBarError, "symbol_not_in_scope"):
            self._write([_response(self.request)], symbol="ETHUSDT")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "scope_not_canonical_or_tampered"):
            self._write([_response(self.request)], scope={**self.scope, "authorization": "AUTHORIZED"})
        for origin in (daily.ORIGIN_RECORDED_PROVIDER_RESPONSE, "anything"):
            with self.subTest(origin), self.assertRaisesRegex(
                    daily.NativeDailyBarError, "provider_origin_requires_reviewed_authorized_runner_not_built"):
                self._write([_response(self.request)], origin=origin)
        three = _scope(symbols=("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        eth_request = three["requests"][1]
        manifest = self._write([_response(eth_request)], scope=three, symbol="ETHUSDT")
        self.assertEqual(manifest.lineage["symbol"], "ETHUSDT")
        with self.assertRaisesRegex(daily.NativeDailyBarError, "responses_do_not_match_scope_requests_exactly"):
            self._write([_response(eth_request)], scope=three, symbol="BTCUSDT")

    def test_query_refuses_the_holdout_and_other_frame_kinds(self) -> None:
        manifest = self._write([_response(self.request)])
        with self.assertRaisesRegex(daily.NativeDailyBarError, "query_window_invalid_or_reaches_holdout"):
            daily.query_daily_bars_v1(self.store, manifest, start_day=START, end_day=date(2026, 8, 19))
        other = self.store.write_frame(
            FrameSchemaV1("OTHER", "1", NATIVE_DAILY_OHLCV_FRAME.schema, NATIVE_DAILY_OHLCV_FRAME.sort_key), [],
            lineage={})
        with self.assertRaisesRegex(daily.NativeDailyBarError, "manifest_is_not_a_native_daily_frame"):
            daily.query_daily_bars_v1(self.store, other, start_day=START, end_day=END)


class AuthorizationRequestTests(unittest.TestCase):
    def test_request_binds_the_verified_scope_and_leaves_every_owner_field_unfilled(self) -> None:
        scope = _scope()
        record = daily.build_authorization_request_v1(scope)
        self.assertEqual(record["scope_sha256"], scope["scope_sha256"])
        self.assertEqual([item["request_sha256"] for item in record["requests"]],
                         [item["request_sha256"] for item in scope["requests"]])
        self.assertEqual(record["status"], "AWAITING_OWNER_NOT_AUTHORIZED")
        self.assertTrue(all(value.startswith("REQUIRED") for value in record["owner_must_state"].values()))
        self.assertIn("host_eligibility_determination", record["owner_must_state"])
        self.assertEqual(record, daily.build_authorization_request_v1(scope))
        self.assertEqual(scope["host_eligibility"]["status"], "UNRESOLVED")
        self.assertEqual(len(scope["host_eligibility"]["public_terms_reviewed_2026_12_15"]), 4)

    def test_tampered_scope_gets_no_authorization_request(self) -> None:
        with self.assertRaisesRegex(daily.NativeDailyBarError, "scope_not_canonical_or_tampered"):
            daily.build_authorization_request_v1({**_scope(), "authorization": "AUTHORIZED"})


if __name__ == "__main__":
    unittest.main()
