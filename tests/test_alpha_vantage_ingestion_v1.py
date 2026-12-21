"""Provider-ingestion hardening: credential safety, bar timing, as-of chain. Synthetic keys and bytes only."""

import io
import json
import traceback
import unittest
from datetime import UTC, date, datetime, time, timedelta
from urllib.error import HTTPError, URLError

from tests.test_fundamentals_ratio_engine_v1 import cap
from trade_platform.alpha_vantage_ingestion_v1 import (
    AlphaVantageClientV1,
    FixtureSessionCalendarV1,
    IngestionRefusalError,
    ProviderThrottledError,
    parse_daily_response_v1,
    parse_splits_response_v1,
    time_bars_v1,
    verify_as_of_chain_v1,
)
from trade_platform.fundamentals_market_evidence_v1 import (
    R_NO_BAR,
    EquityPriceRowV1,
    select_equity_close_v1,
)
from trade_platform.provider_capability_v1 import EvidenceRefV1, ProviderCapabilityRegistryV1
from trade_platform.provider_redaction_v1 import SecretValue

KEY = "SYNTHETICKEY0123456789"  # pragma: allowlist secret
SECRET = SecretValue(KEY)
SYM = "ZZTEST"


def daily_body(days: dict[str, str], *, symbol: str = SYM, zone: str = "US/Eastern") -> bytes:
    series = {d: {"1. open": c, "2. high": c, "3. low": c, "4. close": c, "5. volume": "100"} for d, c in days.items()}
    return json.dumps({"Meta Data": {"2. Symbol": symbol, "3. Last Refreshed": max(days), "5. Time Zone": zone},
                       "Time Series (Daily)": series}).encode()


# 2026-11-26 Thanksgiving (holiday), 2026-11-27 early close 13:00 ET, 2026-12-04 a normal Friday.
CAL = FixtureSessionCalendarV1(holidays=frozenset({date(2026, 11, 26)}), early_closes={date(2026, 11, 27): time(13, 0)})
EARLY_CLOSE_UTC = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)  # 13:00 EST
REGULAR_CLOSE_UTC = datetime(2026, 11, 25, 21, 0, tzinfo=UTC)  # 16:00 EST


class ThrottleAndErrorRedactionTests(unittest.TestCase):
    def test_throttle_notice_echoing_the_key_is_classified_and_redacted(self) -> None:
        body = json.dumps({"Information": f"We have detected your API key as {KEY} and our standard API rate limit is 25 requests per day."}).encode()
        with self.assertRaises(ProviderThrottledError) as ctx:
            parse_daily_response_v1(body, symbol=SYM, secrets=(SECRET,))
        error = ctx.exception
        rendered = [str(error), repr(error), error.detail, "".join(traceback.format_exception(error))]
        for text in rendered:
            self.assertNotIn(KEY, text)
        self.assertEqual(error.code, "PROVIDER_THROTTLED")
        self.assertIn("25 requests per day", error.detail)

    def test_unregistered_echoed_key_is_masked_by_shape(self) -> None:
        body = json.dumps({"Information": "We have detected your API key as OTHERKEYABCDEF99 and our standard API rate limit is 25 requests per day."}).encode()
        with self.assertRaises(ProviderThrottledError) as ctx:
            parse_splits_response_v1(body, symbol=SYM)
        self.assertNotIn("OTHERKEYABCDEF99", str(ctx.exception))

    def test_other_provider_notices_are_rejections_and_redacted(self) -> None:
        for field in ("Error Message", "Note"):
            body = json.dumps({field: f"Invalid API call for apikey={KEY}"}).encode()
            with self.assertRaises(IngestionRefusalError) as ctx:
                parse_daily_response_v1(body, symbol=SYM, secrets=(SECRET,))
            self.assertNotIn(KEY, str(ctx.exception))

    def test_successful_body_that_contains_the_key_is_refused_unstored(self) -> None:
        body = daily_body({"2026-12-01": "10"}).replace(b'"100"', f'"{KEY}"'.encode())
        with self.assertRaises(IngestionRefusalError) as ctx:
            parse_daily_response_v1(body, symbol=SYM, secrets=(SECRET,))
        self.assertEqual(ctx.exception.code, "SECRET_ECHOED_IN_RESPONSE")
        self.assertNotIn(KEY, str(ctx.exception))


class ClientRedactionTests(unittest.TestCase):
    @staticmethod
    def _client(opener, **kw) -> AlphaVantageClientV1:
        return AlphaVantageClientV1(SECRET, opener=opener, sleep=lambda s: None,
                                    clock=lambda: datetime(2026, 12, 1, 15, tzinfo=UTC), **kw)

    def test_request_carries_the_key_but_nothing_returned_or_raised_does(self) -> None:
        seen: list[str] = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(request, timeout):
            seen.append(request.full_url)
            return Resp(b"{}")

        fetched = self._client(opener).fetch("TIME_SERIES_DAILY", SYM, outputsize="compact")
        self.assertIn(f"apikey={KEY}", seen[0])
        self.assertNotIn(KEY, fetched.request_url_redacted)
        self.assertIn("function=TIME_SERIES_DAILY", fetched.request_url_redacted)
        self.assertNotIn(KEY, repr(fetched))

    def test_transport_and_http_errors_do_not_leak_the_url(self) -> None:
        for raised in (
            HTTPError(f"https://www.alphavantage.co/query?apikey={KEY}", 500, f"oops {KEY}", {}, None),  # type: ignore[arg-type]
            URLError(f"cannot reach https://www.alphavantage.co/query?apikey={KEY}"),
            TimeoutError(f"timed out apikey={KEY}"),
        ):
            def opener(request, timeout, raised=raised):
                raise raised

            with self.assertRaises(IngestionRefusalError) as ctx:
                self._client(opener).fetch("SPLITS", SYM)
            error = ctx.exception
            for text in (str(error), repr(error), "".join(traceback.format_exception(error))):
                self.assertNotIn(KEY, text, type(raised).__name__)

    def test_request_budget_spacing_and_function_allow_list(self) -> None:
        slept: list[float] = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        client = AlphaVantageClientV1(SECRET, max_requests=1, min_interval_seconds=15, opener=lambda r, timeout: Resp(b"{}"),
                                      sleep=slept.append)
        client.fetch("SPLITS", SYM)
        with self.assertRaises(IngestionRefusalError) as ctx:
            client.fetch("SPLITS", SYM)
        self.assertEqual(ctx.exception.code, "REQUEST_BUDGET_EXHAUSTED")
        with self.assertRaises(IngestionRefusalError) as ctx:
            self._client(lambda r, timeout: Resp(b"{}")).fetch("OVERVIEW", SYM)
        self.assertEqual(ctx.exception.code, "PROVIDER_REJECTED_REQUEST")
        two = AlphaVantageClientV1(SECRET, max_requests=2, min_interval_seconds=15, opener=lambda r, timeout: Resp(b"{}"), sleep=slept.append)
        two.fetch("SPLITS", SYM)
        two.fetch("SPLITS", SYM)
        self.assertTrue(slept and 0 < slept[0] <= 15)


class ParsingTests(unittest.TestCase):
    def test_symbol_zone_and_shape_are_enforced(self) -> None:
        with self.assertRaises(IngestionRefusalError):
            parse_daily_response_v1(daily_body({"2026-12-01": "10"}, symbol="OTHER"), symbol=SYM)
        with self.assertRaises(IngestionRefusalError):
            parse_daily_response_v1(daily_body({"2026-12-01": "10"}, zone="UTC"), symbol=SYM)
        with self.assertRaises(IngestionRefusalError):
            parse_daily_response_v1(daily_body({"2026-12-01": "-1"}), symbol=SYM)
        with self.assertRaises(IngestionRefusalError):
            parse_splits_response_v1(json.dumps({"symbol": SYM, "data": [{"effective_date": "2020-08-31", "split_factor": "0"}]}).encode(), symbol=SYM)


class BarTimingTests(unittest.TestCase):
    def batch(self, days, ingested_at):
        series = parse_daily_response_v1(daily_body(days), symbol=SYM)
        return time_bars_v1(series, session_close=CAL.close_at, ingested_at=ingested_at)

    def test_regular_and_early_close_instants(self) -> None:
        out = self.batch({"2026-11-25": "10", "2026-11-27": "11"}, datetime(2026, 11, 30, 15, tzinfo=UTC))
        by_date = {t.bar.trading_date: t for t in out.accepted}
        self.assertEqual(by_date[date(2026, 11, 25)].close_at, REGULAR_CLOSE_UTC)
        self.assertEqual(by_date[date(2026, 11, 27)].close_at, EARLY_CLOSE_UTC)
        self.assertTrue(by_date[date(2026, 11, 27)].early_close)
        self.assertFalse(by_date[date(2026, 11, 25)].early_close)

    def test_early_close_bar_is_acceptable_right_at_its_true_close_but_not_a_second_before(self) -> None:
        days = {"2026-11-25": "10", "2026-11-27": "11"}
        at = self.batch(days, EARLY_CLOSE_UTC)
        self.assertIn(date(2026, 11, 27), {t.bar.trading_date for t in at.accepted})
        before = self.batch(days, EARLY_CLOSE_UTC - timedelta(seconds=1))
        self.assertEqual(before.withheld_incomplete, (date(2026, 11, 27),))
        self.assertNotIn(date(2026, 11, 27), {t.bar.trading_date for t in before.accepted})

    def test_partial_current_session_bar_is_withheld_not_stored(self) -> None:
        out = self.batch({"2026-12-03": "10", "2026-12-04": "11"}, datetime(2026, 12, 4, 17, 0, tzinfo=UTC))  # 12:00 EST, session open
        self.assertEqual([t.bar.trading_date for t in out.accepted], [date(2026, 12, 3)])
        self.assertEqual(out.withheld_incomplete, (date(2026, 12, 4),))

    def test_future_dated_bar_fails_the_whole_batch(self) -> None:
        with self.assertRaises(IngestionRefusalError) as ctx:
            self.batch({"2026-12-03": "10", "2026-12-07": "11"}, datetime(2026, 12, 4, 22, 0, tzinfo=UTC))
        self.assertEqual(ctx.exception.code, "FUTURE_OBSERVATION")

    def test_weekend_and_holiday_bars_fail_closed(self) -> None:
        for day in ("2026-11-28", "2026-11-26"):
            with self.assertRaises(IngestionRefusalError) as ctx:
                self.batch({day: "10"}, datetime(2026, 12, 4, 22, 0, tzinfo=UTC))
            self.assertEqual(ctx.exception.code, "OBSERVATION_ON_NON_SESSION_DAY")

    def test_ingestion_date_is_judged_in_new_york_not_utc(self) -> None:
        # 2026-12-04 23:30 EST == 2026-12-05 04:30 UTC: a bar dated 12-04 is not future, 12-05 is.
        late = datetime(2026, 12, 5, 4, 30, tzinfo=UTC)
        self.assertEqual(len(self.batch({"2026-12-04": "10"}, late).accepted), 1)


class AsOfChainTests(unittest.TestCase):
    T = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    def chain(self, **over):
        base = {"close_at": self.T, "ingested_at": self.T + timedelta(minutes=1), "as_of": self.T + timedelta(minutes=5),
                "evidence_retrieved_at": self.T - timedelta(minutes=1), "normalized_at": self.T + timedelta(minutes=2),
                "sealed_at": self.T + timedelta(minutes=3)}
        base.update(over)
        return verify_as_of_chain_v1(**base)

    def test_exact_equalities_are_allowed(self) -> None:
        self.chain(ingested_at=self.T, normalized_at=self.T, sealed_at=self.T, as_of=self.T, evidence_retrieved_at=self.T)

    def test_each_violation_is_refused(self) -> None:
        for over, code in (
            ({"ingested_at": self.T - timedelta(seconds=1), "evidence_retrieved_at": self.T - timedelta(minutes=2)}, "AS_OF_ORDER_VIOLATED"),
            ({"as_of": self.T + timedelta(minutes=2, seconds=59)}, "AS_OF_ORDER_VIOLATED"),
            ({"normalized_at": self.T}, "AS_OF_ORDER_VIOLATED"),
            ({"evidence_retrieved_at": self.T + timedelta(minutes=1, seconds=1)}, "EVIDENCE_RETRIEVED_AFTER_INGESTION"),
        ):
            with self.assertRaises(IngestionRefusalError) as ctx:
                self.chain(**over)
            self.assertEqual(ctx.exception.code, code, over)

    def test_naive_timestamps_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.chain(as_of=datetime(2026, 12, 1, 13, 0))  # noqa: DTZ001 - naive on purpose


class SelectionAgainstTimingRegressionTests(unittest.TestCase):
    """The existing selector, fed by true session closes: future and early-close behaviour."""

    @staticmethod
    def row(event_at, ingested_at, close="30"):
        import hashlib

        from trade_platform.fundamentals_market_evidence_v1 import canonical_payload_bytes_v1
        payload = {"interval": "1d", "open": close, "high": close, "low": close, "close": close, "volume": "1"}
        return EquityPriceRowV1(
            kind="OHLCV", event_at=event_at, effective_at=event_at, ingested_at=ingested_at, adjustment_status="RAW", revision=0,
            raw_payload=payload, raw_payload_sha256=hashlib.sha256(canonical_payload_bytes_v1(payload)).hexdigest(),
            normalized_value=payload, provider="fictional-provider", dataset_name="daily-bars", terms_version="t", authorization_reference="a",
            dataset_version="v", exchange="XNAS", provenance_uri="fixture://x")

    def select(self, rows, as_of):
        return select_equity_close_v1(rows, instrument_id="X", capabilities=ProviderCapabilityRegistryV1.of([cap(evidence=EvidenceRefV1("https://fictional.example/terms", datetime(2026, 11, 1, tzinfo=UTC), "a" * 64))]),
                                      as_of=as_of, split_coverage_attested=True)

    def test_early_close_bar_is_selected_after_its_true_close(self) -> None:
        r = self.row(EARLY_CLOSE_UTC, EARLY_CLOSE_UTC + timedelta(minutes=1))
        got = self.select([r], EARLY_CLOSE_UTC + timedelta(minutes=30))
        self.assertTrue(got.available, got.reason)
        self.assertEqual(got.bar_close_at, EARLY_CLOSE_UTC)

    def test_a_naive_16_00_stamp_would_hide_what_the_true_close_releases(self) -> None:
        mid = datetime(2026, 11, 27, 19, 0, tzinfo=UTC)  # 14:00 EST on the early-close day
        true_stamp = self.row(EARLY_CLOSE_UTC, EARLY_CLOSE_UTC + timedelta(minutes=1))
        naive_stamp = self.row(datetime(2026, 11, 27, 21, 0, tzinfo=UTC), datetime(2026, 11, 27, 21, 1, tzinfo=UTC))
        self.assertTrue(self.select([true_stamp], mid).available)
        self.assertEqual(self.select([naive_stamp], mid).reason, R_NO_BAR)

    def test_future_observation_is_never_selected(self) -> None:
        future = EARLY_CLOSE_UTC + timedelta(days=3)
        r = self.row(future, future + timedelta(minutes=1))
        self.assertEqual(self.select([r], EARLY_CLOSE_UTC + timedelta(hours=1)).reason, R_NO_BAR)

    def test_bar_ingested_before_its_own_close_is_never_selected(self) -> None:
        r = self.row(EARLY_CLOSE_UTC, EARLY_CLOSE_UTC - timedelta(hours=1))
        self.assertEqual(self.select([r], EARLY_CLOSE_UTC + timedelta(hours=2)).reason, R_NO_BAR)

    def test_bar_is_not_visible_before_the_true_close(self) -> None:
        r = self.row(EARLY_CLOSE_UTC, EARLY_CLOSE_UTC + timedelta(minutes=1))
        self.assertEqual(self.select([r], EARLY_CLOSE_UTC - timedelta(seconds=1)).reason, R_NO_BAR)


if __name__ == "__main__":
    unittest.main()
