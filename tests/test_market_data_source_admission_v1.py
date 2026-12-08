"""Offline evidence for the candidate-source table and coverage plan (no network, no DB)."""

from __future__ import annotations

import unittest
from datetime import date

from trade_platform import market_data_source_admission_v1 as m
from trade_platform.bybit_public_archive_v1 import bybit_public_trade_archive_contract_v1
from trade_platform.evidence_tier_authority_v1 import authorized_timing_contracts_v1

AS_OF = date(2026, 12, 8)


def _plan() -> dict:
    return m.build_continuous_coverage_plan_v1(
        as_of=AS_OF, request_start=date(2020, 1, 1), request_end=date(2026, 12, 7)
    )


class AdmissionTests(unittest.TestCase):
    def test_plan_is_deterministic_and_hashed(self) -> None:
        a, b = _plan(), _plan()
        self.assertEqual(a, b)
        body = {k: v for k, v in a.items() if k != "content_sha256"}
        self.assertEqual(a["content_sha256"], m._sha(body))
        self.assertFalse(a["ready"])

    def test_btc_covered_by_bybit_only_from_stated_start_with_gap_before(self) -> None:
        btc = _plan()["symbols"]["BTCUSDT"]
        self.assertEqual(len(btc["segments"]), 1)
        seg = btc["segments"][0]
        self.assertEqual((seg["start"], seg["end"]), ("2020-03-25", "2026-12-07"))
        self.assertEqual(btc["gaps"], [{"start": "2020-01-01", "end": "2020-03-24"}])
        self.assertFalse(seg["ready"])
        self.assertEqual(seg["effective_tier_today"], "T1_RETROSPECTIVE")
        for blocker in (m.BLOCKER_PUBLICATION_LAG_UNSET, m.BLOCKER_RIGHTS_UNVERIFIED, m.BLOCKER_NO_CHECKSUM):
            self.assertIn(blocker, seg["blockers"])

    def test_eth_sol_have_no_coverage_and_capture_blocker(self) -> None:
        plan = _plan()
        for symbol in ("ETHUSDT", "SOLUSDT"):
            entry = plan["symbols"][symbol]
            self.assertEqual(entry["segments"], [])
            self.assertEqual(entry["gaps"], [{"start": "2020-01-01", "end": "2026-12-07"}])
            self.assertEqual(entry["uncovered_blocker"], m.BLOCKER_UNCOVERED)
            bybit = next(s for s in entry["sources_without_stated_coverage"] if s["venue"] == "BYBIT")
            self.assertIn(m.BLOCKER_INSTRUMENT_CAPTURE, bybit["blockers"])
            self.assertIn(m.BLOCKER_WINDOW_UNSTATED, bybit["blockers"])

    def test_tardis_prohibited_never_covers(self) -> None:
        row = next(r for r in m.candidate_sources_v1() if r.venue == "TARDIS")
        self.assertEqual(row.rights_status, m.RightsStatusV1.PROHIBITED_BY_OWNER_DECISION)
        self.assertFalse(row.zero_cost)
        from dataclasses import replace

        forged = replace(row, windows={"BTCUSDT": m.CoverageWindowV1(date(2019, 1, 1), None, True)})
        plan = m.build_continuous_coverage_plan_v1(
            as_of=AS_OF, request_start=date(2019, 1, 1), request_end=date(2019, 12, 31), sources=(forged,)
        )
        self.assertEqual(plan["symbols"]["BTCUSDT"]["segments"], [])

    def test_unverified_hosts_state_unknown_not_empty(self) -> None:
        rows = {r.venue: r for r in m.candidate_sources_v1()}
        for venue in ("COINBASE", "KRAKEN", "OKX", "BITSTAMP"):
            self.assertFalse(rows[venue].facts_verified)
            self.assertEqual(rows[venue].rights_status, m.RightsStatusV1.RIGHTS_UNVERIFIED)
            self.assertIsNone(rows[venue].windows["BTCUSDT"].start)
        self.assertEqual(rows["BINANCE"].rights_status, m.RightsStatusV1.OWNER_CONFIRMED_REQUIRED)

    def test_bybit_source_is_not_registered_for_a_tier(self) -> None:
        sid = str(bybit_public_trade_archive_contract_v1().source_id)
        self.assertNotIn(sid, {str(c.source_id) for c in authorized_timing_contracts_v1()})

    def test_refusals(self) -> None:
        with self.assertRaises(m.MarketDataAdmissionError):
            m.build_continuous_coverage_plan_v1(as_of=AS_OF, request_start=AS_OF, request_end=date(2020, 1, 1))
        with self.assertRaises(m.MarketDataAdmissionError):
            m.build_continuous_coverage_plan_v1(
                as_of=AS_OF, request_start=date(2020, 1, 1), request_end=AS_OF, symbols=("DOGEUSDT",)
            )
        rows = m.candidate_sources_v1()
        with self.assertRaises(m.MarketDataAdmissionError):
            m.build_continuous_coverage_plan_v1(
                as_of=AS_OF, request_start=date(2020, 1, 1), request_end=AS_OF, sources=(rows[0], rows[0])
            )

    def test_binance_listing_observations_do_not_unlock_coverage(self) -> None:
        row = {r.venue: r for r in m.candidate_sources_v1()}["BINANCE"]
        seen = {(o.market, o.symbol): o.first_monthly_file for o in row.listing_observations}
        self.assertEqual(
            {
                ("SPOT", "BTCUSDT"): "2017-08",
                ("SPOT", "ETHUSDT"): "2017-08",
                ("SPOT", "SOLUSDT"): "2020-08",
                ("USD_M_FUTURES", "BTCUSDT"): "2020-01",
                ("USD_M_FUTURES", "ETHUSDT"): "2020-01",
                ("USD_M_FUTURES", "SOLUSDT"): "2020-09",
            },
            seen,
        )
        # Observations are not publisher-stated windows and not rights clearance.
        self.assertTrue(all(w.start is None and not w.stated_by_publisher for w in row.windows.values()))
        self.assertIs(row.rights_status, m.RightsStatusV1.OWNER_CONFIRMED_REQUIRED)
        self.assertFalse(row.facts_verified)
        plan = m.build_continuous_coverage_plan_v1(
            as_of=AS_OF, request_start=date(2020, 1, 1), request_end=AS_OF
        )
        self.assertFalse(plan["ready"])


if __name__ == "__main__":
    unittest.main()
