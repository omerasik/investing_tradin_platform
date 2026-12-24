"""The recorded close as valuation evidence. Every price and company is invented."""
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal as D

from trade_platform.fundamentals_market_evidence_v1 import period_binding_reason_v1
from trade_platform.fundamentals_ratio_engine_v1 import (
    DEFAULT_MARKET_POLICY,
    MarketAdmissionPolicyV1,
    ReasonV1,
    admit_market_observation_v1,
)
from trade_platform.massive_eod_v1 import SharePricesV1, ShareV1, SplitV1
from trade_platform.nyse_calendar_v1 import (
    NEW_YORK_V1,
    nyse_open_v1,
    nyse_session_days_v1,
)
from trade_platform.provider_capability_v1 import PurposeV1
from trade_platform.session_bars_v1 import SessionPriceV1
from trade_platform.share_price_evidence_v1 import (
    MASSIVE_CLOSES_V1,
    READ_WHEN_SHOWN_POLICY_V1,
    recorded_close_evidence_v1,
)
from trade_platform.share_prices_v1 import SharePriceSetV1

FIRST, LAST = date(2026, 12, 1), date(2026, 12, 24)
FETCHED = datetime(2026, 12, 24, 23, tzinfo=UTC)
SPLIT = SplitV1(date(2026, 12, 10), D(2), "s")


def price_set(*, symbol="ACME", first=FIRST, last=LAST, close=D("30.5"), splits=(), fetched=FETCHED, currency="USD", invented=True):
    days = nyse_session_days_v1(first, last)
    bars = tuple(SessionPriceV1(nyse_open_v1(day), close, close, close, close, D(10)) for day in days)
    share = SharePricesV1(ShareV1(symbol, "XNAS", "0000000042"), "BBG1", currency, first, last, bars, tuple(splits), (), (), fetched)
    return SharePriceSetV1("MASSIVE", invented, fetched, first, last, {(symbol, "XNAS"): share})


def evidence(prices=None, *, as_of=FETCHED, symbol="ACME"):
    return recorded_close_evidence_v1(prices or price_set(), instrument_id="US:XNAS:ACME", symbol=symbol, venue="XNAS", as_of=as_of)


def admit(found, policy, *, at=FETCHED):
    return admit_market_observation_v1(
        found.observation, found.capability, instrument_id="US:XNAS:ACME", asset_class="equity", registry=found.registry,
        effective_at=at, known_at=at, policy=policy)


class RecordedCloseEvidenceTests(unittest.TestCase):
    def refused(self, found, reason):
        self.assertEqual((found.available, found.reason), (False, reason))

    def test_the_newest_finished_session_is_bound_to_its_source(self):
        found = evidence()
        # 24 December closes at 13:00 in New York.
        closed = datetime.combine(LAST, time(13), NEW_YORK_V1).astimezone(UTC)
        self.assertEqual((found.observation.price, found.observation.observed_at, found.observation.ingested_at), (D("30.5"), closed, FETCHED))
        self.assertEqual((found.source["provider"], found.source["dataset_version"]), ("MASSIVE (invented)", "2026-12-24"))
        self.assertEqual(admit(found, found.policy).reasons, ())
        self.assertEqual(evidence(price_set(invented=False)).source["provider"], "MASSIVE")

    def test_the_price_is_admitted_for_showing_and_never_for_storing(self):
        found = evidence()
        self.assertEqual(admit(found, DEFAULT_MARKET_POLICY).reasons, (ReasonV1.MARKET_INPUT_NOT_ADMITTED,))
        self.assertNotEqual(READ_WHEN_SHOWN_POLICY_V1.identity(), DEFAULT_MARKET_POLICY.identity())
        self.assertNotIn("purpose", DEFAULT_MARKET_POLICY.identity())
        with self.assertRaisesRegex(ValueError, "market_policy_purpose_invalid"):
            MarketAdmissionPolicyV1(purpose=PurposeV1.ENGINEERING_FIXTURE)

    def test_nothing_is_used_before_it_was_here(self):
        self.refused(evidence(as_of=FETCHED - timedelta(seconds=1)), "NO_COMPLETED_RAW_DAILY_BAR_VISIBLE_AT_AS_OF")

    def test_a_session_that_is_not_over_is_not_used(self):
        fetched = nyse_open_v1(LAST) + timedelta(hours=1)
        found = evidence(price_set(fetched=fetched), as_of=fetched)
        self.assertEqual(found.observation.observed_at.date(), date(2026, 12, 23))

    def test_an_old_price_is_not_admitted(self):
        self.assertEqual(admit(evidence(), READ_WHEN_SHOWN_POLICY_V1, at=FETCHED + timedelta(days=8)).reasons, (ReasonV1.MARKET_INPUT_STALE,))

    def test_a_changed_price_is_not_admitted(self):
        found = evidence()
        changed = replace(found, observation=replace(found.observation, price=D(31)))
        self.assertEqual(admit(changed, found.policy).reasons, (ReasonV1.MARKET_DIGEST_INVALID,))

    def test_what_is_not_known_is_refused(self):
        self.refused(evidence(symbol="OTHER"), "NO_RECORDED_PRICE_OF_THIS_SHARE")
        self.refused(evidence(price_set(currency="EUR")), "PROVIDER_SEMANTICS_INCOMPATIBLE")

    def test_terms_that_were_read_long_ago_are_not_relied_on(self):
        later = MASSIVE_CLOSES_V1.evidence.retrieved_at + timedelta(days=91)
        found = evidence(price_set(fetched=later), as_of=later)
        self.refused(found, "PROVIDER_CAPABILITY_BLOCKED")
        self.assertEqual(found.detail, ("EVIDENCE_STALE",))

    def test_a_period_is_valued_only_without_a_split_in_between(self):
        found = evidence(price_set(splits=(SPLIT,)))
        self.assertEqual(period_binding_reason_v1(found, date(2026, 12, 9)), "SPLIT_BETWEEN_REPORTING_PERIOD_AND_PRICE_DATE")
        self.assertIsNone(period_binding_reason_v1(found, date(2026, 12, 10)))
        # Before the first recorded day a split could have happened that is not known here.
        self.assertEqual(period_binding_reason_v1(found, date(2026, 11, 30)), "REPORTING_PERIOD_OUTSIDE_CORPORATE_ACTION_WINDOW")


if __name__ == "__main__":
    unittest.main()
