"""Verified point-in-time equity price evidence: selection rules, fail-closed refusals, workspace binding.

Every price here is a labelled synthetic fixture. Reference values are computed independently with
``Decimal`` from the fixture's own inputs, never read back from the engine under test.
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from tests.test_fundamentals_ratio_engine_v1 import (
    AVAIL24,
    AVAIL25,
    END24,
    END25,
    INSTR,
    cap,
    full_year,
)
from tests.test_fundamentals_workspace_view_v1 import rows as filing_rows
from trade_platform.fundamentals_market_evidence_v1 import (
    R_CAPABILITY_BLOCKED,
    R_NO_BAR,
    R_NO_CAPABILITY,
    R_PAYLOAD,
    R_SEMANTICS,
    R_SPLIT_AFTER_PERIOD,
    R_SPLIT_COVERAGE,
    R_SPLIT_WINDOW,
    EquityPriceRowV1,
    canonical_payload_bytes_v1,
    period_binding_reason_v1,
    select_equity_close_v1,
)
from trade_platform.fundamentals_workspace_view_v1 import build_fundamentals_workspace_v1
from trade_platform.provider_capability_v1 import AdjustmentV1 as Adj
from trade_platform.provider_capability_v1 import (
    BillingV1,
    ProviderCapabilityRegistryV1,
    SemanticsOriginV1,
    SemanticsV1,
    TimestampConventionV1,
)

D = Decimal
AS_OF = AVAIL25 + timedelta(days=5)
DAY = timedelta(days=1)
PROVIDER, DATASET = "fictional-provider", "daily-bars"


def day(offset: int) -> datetime:
    """Midnight UTC of the day ``offset`` days before the as-of date."""
    base = datetime(AS_OF.year, AS_OF.month, AS_OF.day, tzinfo=UTC)
    return base - timedelta(days=offset)


def bar(event_at: datetime, close: str, *, revision=0, status="RAW", ingest_after=timedelta(hours=1),
        raw_close: str | None = None, sha: str | None = None, interval="1d", kind="OHLCV") -> EquityPriceRowV1:
    payload = {"open": close, "high": close, "low": close, "close": raw_close or close, "volume": "1000",
               "interval": interval}
    digest = sha or __import__("hashlib").sha256(canonical_payload_bytes_v1(payload)).hexdigest()
    return EquityPriceRowV1(
        kind=kind, event_at=event_at, effective_at=event_at + DAY + ingest_after, ingested_at=event_at + DAY + ingest_after,
        adjustment_status=status, revision=revision, raw_payload=payload, raw_payload_sha256=digest,
        normalized_value={"open": close, "high": close, "low": close, "close": close, "volume": "1000",
                          "interval": interval},
        provider=PROVIDER, dataset_name=DATASET, terms_version="terms-v1", authorization_reference="auth://fixture",
        dataset_version="ds-1", exchange="XNAS", provenance_uri="fixture://synthetic")


def registry(**over) -> ProviderCapabilityRegistryV1:
    return ProviderCapabilityRegistryV1.of([cap(**over)])


def select(rows, *, reg=None, as_of=AS_OF, attested=True, **kw):
    return select_equity_close_v1(
        rows, instrument_id=INSTR, capabilities=reg or registry(), as_of=as_of, split_coverage_attested=attested,
        window_start=as_of - timedelta(days=800), **kw)


class SelectionTests(unittest.TestCase):
    def test_latest_completed_raw_close_is_bound_to_its_payload(self) -> None:
        # BAR_CLOSE convention: the bar's own timestamp is its close; the newest completed bar wins.
        old, new = bar(day(2), "19"), bar(day(1), "20.5")
        evidence = select([old, new])
        self.assertTrue(evidence.available, evidence.reason)
        o = evidence.observation
        self.assertEqual((o.price, o.currency, o.adjustment), (D("20.5"), "USD", Adj.RAW))
        self.assertEqual(o.observed_at, day(1))
        self.assertEqual(o.content_sha256, o.expected_content_sha256())
        self.assertEqual(o.raw_payload_sha256, new.raw_payload_sha256)
        self.assertTrue(evidence.registry.verifies(new.raw_payload_sha256))

    def test_bar_open_convention_excludes_a_bar_that_has_not_closed(self) -> None:
        reg = registry(semantics=SemanticsV1(Adj.RAW, TimestampConventionV1.BAR_OPEN, "USD", "XNAS",
                                            SemanticsOriginV1.PUBLISHED))
        # as_of is midnight + 5d: the bar opened one day before as_of closes exactly at as_of (usable);
        # the bar opened at as_of itself has not completed.
        closed, open_bar = bar(day(1) , "20"), bar(day(0), "99")
        evidence = select([closed, open_bar], reg=reg)
        self.assertEqual(evidence.observation.price, D("20"))
        self.assertEqual(evidence.observation.observed_at, day(0))
        self.assertEqual(evidence.bar_open_at, day(1))

    def test_bar_ingested_before_it_closed_is_refused(self) -> None:
        early = replace(bar(day(1), "20"), ingested_at=day(1) - timedelta(hours=1),
                        effective_at=day(1) - timedelta(hours=1))
        self.assertEqual(select([early]).reason, R_NO_BAR)

    def test_future_bar_and_future_revision_are_invisible(self) -> None:
        rows = [bar(day(1), "20"), bar(day(1), "25", revision=1, ingest_after=timedelta(days=30)),
                bar(day(-1), "99")]
        evidence = select(rows)
        self.assertEqual(evidence.observation.price, D("20"))

    def test_visible_revision_supersedes_earlier_value(self) -> None:
        evidence = select([bar(day(1), "20"), bar(day(1), "21", revision=1)])
        self.assertEqual(evidence.observation.price, D("21"))

    def test_adjusted_or_non_daily_rows_are_never_used(self) -> None:
        for kw in ({"status": "LATEST_ADJUSTED"}, {"status": "POINT_IN_TIME_ADJUSTED"}, {"interval": "1m"}):
            self.assertEqual(select([bar(day(1), "20", **kw)]).reason, R_NO_BAR, kw)

    def test_payload_integrity_is_enforced(self) -> None:
        self.assertEqual(select([bar(day(1), "20", sha="e" * 64)]).reason, R_PAYLOAD)
        self.assertEqual(select([bar(day(1), "20", raw_close="21")]).reason, R_PAYLOAD)
        self.assertEqual(select([bar(day(1), "0")]).reason, R_PAYLOAD)

    def test_capability_gates_fail_closed(self) -> None:
        rows = [bar(day(1), "20")]
        self.assertEqual(select(rows, reg=ProviderCapabilityRegistryV1.of(())).reason, R_NO_CAPABILITY)
        self.assertEqual(select(rows, reg=registry(billing=BillingV1.UNKNOWN)).reason, R_CAPABILITY_BLOCKED)
        self.assertEqual(select(rows, reg=registry(quota=None)).reason, R_CAPABILITY_BLOCKED)
        adjusted = registry(semantics=SemanticsV1(Adj.SPLIT_ADJUSTED, TimestampConventionV1.BAR_CLOSE, "USD", "XNAS",
                                                 SemanticsOriginV1.PUBLISHED))
        self.assertEqual(select(rows, reg=adjusted).reason, R_SEMANTICS)
        self.assertEqual(select(rows, attested=False).reason, R_SPLIT_COVERAGE)
        self.assertEqual(select([]).reason, R_NO_CAPABILITY)

    def test_period_binding_refuses_splits_and_out_of_range_periods(self) -> None:
        split = bar(AVAIL25 + DAY, "2", kind="SPLIT")
        evidence = select([bar(day(1), "20"), split])
        self.assertEqual(period_binding_reason_v1(evidence, END25), R_SPLIT_AFTER_PERIOD)
        clean = select([bar(day(1), "20")])
        self.assertIsNone(period_binding_reason_v1(clean, END25))
        self.assertEqual(period_binding_reason_v1(clean, (AS_OF - timedelta(days=900)).date()), R_SPLIT_WINDOW)
        self.assertEqual(period_binding_reason_v1(clean, (AS_OF + timedelta(days=1)).date()),
                         "REPORTING_PERIOD_NOT_COVERED_BY_PRICE_DATE")


class WorkspaceBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.facts = full_year(END24, AVAIL24, scale=1, fid="F24") + full_year(END25, AVAIL25, scale=2, fid="F25")

    def build(self, market):
        return build_fundamentals_workspace_v1(
            instrument_id=INSTR, symbol="FICT", asset_class="EQUITY", synthetic_demo=False, as_of=AS_OF,
            filings=filing_rows(self.facts), facts=self.facts, market=market)

    @staticmethod
    def ratio(period, ratio_id):
        return next(r for r in period["ratios"] if r["ratio_id"] == ratio_id)

    def test_valuations_match_independent_reference_and_are_traceable(self) -> None:
        evidence = select([bar(day(1), "24")])
        view = self.build(evidence)
        self.assertEqual(view["market"]["state"], "AVAILABLE")
        latest = next(p for p in view["periods"]["annual"] if p["period_end"] == END25.isoformat())
        # Reference (scale 2 inputs): EPS 1.20, shares 100, revenue 2000, equity 1200.
        price, shares = D("24"), D("100")
        self.assertEqual(D(self.ratio(latest, "pe_annual")["value"]).quantize(D("1.00000000")),
                         (price / D("1.20")).quantize(D("1.00000000")))
        self.assertEqual(D(self.ratio(latest, "ps_annual")["value"]), price * shares / D("2000"))
        self.assertEqual(D(self.ratio(latest, "pb_annual")["value"]).quantize(D("1.00000000")),
                         (price * shares / D("1200")).quantize(D("1.00000000")))
        # EV = market cap + LTD 600 + ST borrowings 40 + finance lease 20 + minority 0 + preferred 0
        #      - cash 200 (documented formula: cash only) ; EBITDA = op income 400 + D&A 100.
        ev_value = price * shares + D("600") + D("40") + D("20") - D("200")
        self.assertEqual(D(self.ratio(latest, "ev_ebitda_annual")["value"]).quantize(D("1.00000000")),
                         (ev_value / D("500")).quantize(D("1.00000000")))
        self.assertEqual(latest["valuation_binding"], {"state": "BOUND", "reason": None})
        market = view["market"]
        for key in ("price", "currency", "observed_at", "ingested_at", "raw_payload_sha256", "content_sha256",
                    "assumptions", "source", "adjustment"):
            self.assertTrue(market[key], key)
        self.assertEqual((market["currency"], market["adjustment"], market["price"]), ("USD", "RAW", "24.000000000000"))

    def test_only_latest_period_is_valued_and_others_stay_unavailable_with_reason(self) -> None:
        view = self.build(select([bar(day(1), "24")]))
        older = next(p for p in view["periods"]["annual"] if p["period_end"] == END24.isoformat())
        self.assertEqual(older["valuation_binding"]["reason"], "VALUATION_PRICE_BOUND_TO_LATEST_PERIOD_ONLY")
        for rid in ("pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual"):
            self.assertEqual(self.ratio(older, rid)["state"], "UNAVAILABLE")
            self.assertIsNone(self.ratio(older, rid)["value"])

    def test_missing_or_refused_evidence_keeps_valuation_unavailable(self) -> None:
        refused = [select([]), select([bar(day(1), "20")], attested=False),
                   select([bar(day(1), "20"), bar(AVAIL25 + DAY, "2", kind="SPLIT")])]
        for evidence in refused:
            view = self.build(evidence)
            latest = next(p for p in view["periods"]["annual"] if p["period_end"] == END25.isoformat())
            if evidence.observation is None:
                self.assertEqual(view["market"]["state"], "UNAVAILABLE")
                self.assertTrue(view["market"]["reason"])
            for rid in ("pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual"):
                self.assertEqual(self.ratio(latest, rid)["state"], "UNAVAILABLE", rid)
        self.assertEqual(self.build(None)["market"]["reason"], "NO_VERIFIED_MARKET_EVIDENCE_WIRED_TO_THIS_VIEW")

    def test_stale_price_is_refused_by_the_engine(self) -> None:
        view = self.build(select([bar(day(30), "24")]))
        latest = next(p for p in view["periods"]["annual"] if p["period_end"] == END25.isoformat())
        pe = self.ratio(latest, "pe_annual")
        self.assertEqual(pe["state"], "UNAVAILABLE")
        self.assertIn("MARKET_INPUT_STALE", pe["reasons"])

    def test_view_is_deterministic(self) -> None:
        evidence = select([bar(day(1), "24")])
        self.assertEqual(self.build(evidence)["content_hash"], self.build(evidence)["content_hash"])
        self.assertNotEqual(self.build(evidence)["content_hash"],
                            self.build(select([bar(day(1), "25")]))["content_hash"])


if __name__ == "__main__":
    unittest.main()
