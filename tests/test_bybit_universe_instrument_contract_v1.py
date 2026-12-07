"""Unit evidence for the closed Bybit universe instrument contract (no DB, no network)."""

from __future__ import annotations

import copy
import unittest
from decimal import Decimal

from trade_platform import bybit_universe_instrument_contract_v1 as universe
from trade_platform.bybit_instrument_onboarding import (
    BYBIT_BTCUSDT_PERPETUAL_INSTRUMENT_ID,
    CAPTURED_BTCUSDT_INSTRUMENT_PAYLOAD_V1,
    CAPTURED_BTCUSDT_PAYLOAD_SHA256,
    captured_btcusdt_snapshot_v1,
)
from trade_platform.bybit_universe_instrument_contract_v1 import (
    BybitUniverseContractError,
    parse_universe_instrument_payload_v1,
)


def _btc() -> dict[str, object]:
    return copy.deepcopy(CAPTURED_BTCUSDT_INSTRUMENT_PAYLOAD_V1)


class UniverseContractTests(unittest.TestCase):
    def assertCode(self, code: str, symbol: str, payload: dict[str, object]) -> None:
        with self.assertRaises(BybitUniverseContractError) as ctx:
            parse_universe_instrument_payload_v1(symbol, payload)
        self.assertEqual(ctx.exception.code, code)

    def test_table_is_closed_and_canonical(self) -> None:
        self.assertEqual(set(universe.UNIVERSE_V1), {"BTCUSDT", "ETHUSDT", "SOLUSDT"})
        for sym, base in (("BTCUSDT", "BTC"), ("ETHUSDT", "ETH"), ("SOLUSDT", "SOL")):
            entry = universe.UNIVERSE_V1[sym]
            self.assertEqual(entry.base_coin, base)
            self.assertEqual(entry.instrument_id, f"CRYPTO:BYBIT:{sym}:PERP")
        self.assertEqual(
            universe.UNIVERSE_V1["BTCUSDT"].expected_payload_sha256,
            CAPTURED_BTCUSDT_PAYLOAD_SHA256,
        )
        self.assertIsNone(universe.UNIVERSE_V1["ETHUSDT"].expected_payload_sha256)
        self.assertIsNone(universe.UNIVERSE_V1["SOLUSDT"].expected_payload_sha256)

    def test_btc_parity_with_onboarding_snapshot(self) -> None:
        terms = parse_universe_instrument_payload_v1("BTCUSDT", _btc())
        snap = captured_btcusdt_snapshot_v1()
        self.assertEqual(terms.instrument_id, BYBIT_BTCUSDT_PERPETUAL_INSTRUMENT_ID)
        self.assertEqual(terms.payload_sha256, snap.canonical_payload_hash)
        self.assertEqual(terms.tick_size, snap.tick_size)
        self.assertEqual(terms.quantity_step, snap.qty_step)
        self.assertEqual(terms.min_quantity, snap.min_order_qty)
        self.assertEqual(terms.min_notional, snap.min_notional_value)
        self.assertEqual(terms.tick_size, Decimal("0.1"))
        self.assertIsNone(terms.max_quantity)
        self.assertFalse(hasattr(terms, "funding_convention"))

    def test_eth_sol_refused_without_captured_payload(self) -> None:
        for sym, base in (("ETHUSDT", "ETH"), ("SOLUSDT", "SOL")):
            payload = _btc()
            payload.update(symbol=sym, baseCoin=base)
            self.assertCode(universe.ERR_PAYLOAD_NOT_CAPTURED, sym, payload)

    def test_unknown_symbol_refused(self) -> None:
        self.assertCode(universe.ERR_SYMBOL_NOT_IN_UNIVERSE, "XRPUSDT", _btc())
        self.assertCode(universe.ERR_SYMBOL_NOT_IN_UNIVERSE, "btcusdt", _btc())

    def test_mutated_payload_refused(self) -> None:
        payload = _btc()
        payload["status"] = "Settling"
        self.assertCode(universe.ERR_PAYLOAD_HASH_MISMATCH, "BTCUSDT", payload)
        payload = _btc()
        payload["priceFilter"]["tickSize"] = "0.5"  # type: ignore[index]
        self.assertCode(universe.ERR_PAYLOAD_HASH_MISMATCH, "BTCUSDT", payload)

    def test_cross_symbol_payload_refused(self) -> None:
        for sym in ("ETHUSDT", "SOLUSDT"):
            self.assertCode(universe.ERR_PAYLOAD_NOT_CAPTURED, sym, _btc())

    def test_semantic_gates_fire_after_hash_check(self) -> None:
        # Pin a temporary expected hash to exercise the semantic gates.
        cases = [
            ("status", "PreLaunch", universe.ERR_STATUS),
            ("baseCoin", "ETH", universe.ERR_BASE_COIN),
            ("quoteCoin", "USDC", universe.ERR_QUOTE_COIN),
            ("settleCoin", "USDC", universe.ERR_SETTLE_COIN),
            ("contractType", "LinearFutures", universe.ERR_CONTRACT_TYPE),
            ("symbol", "ETHUSDT", universe.ERR_SYMBOL_MISMATCH),
            ("isPreListing", True, universe.ERR_PRE_LISTING),
            ("deliveryTime", "1789000000000", universe.ERR_DATED_CONTRACT),
        ]
        original = universe.UNIVERSE_V1["BTCUSDT"]
        try:
            for key, value, code in cases:
                payload = _btc()
                payload[key] = value
                universe.UNIVERSE_V1["BTCUSDT"] = universe.BybitUniverseInstrumentEntry(
                    "BTCUSDT",
                    "BTC",
                    original.instrument_id,
                    universe.canonical_payload_hash(payload),
                )
                self.assertCode(code, "BTCUSDT", payload)
            for path, key in (
                ("priceFilter", "tickSize"),
                ("lotSizeFilter", "qtyStep"),
                ("lotSizeFilter", "minOrderQty"),
                ("lotSizeFilter", "minNotionalValue"),
            ):
                for bad in ("0", "-1"):
                    payload = _btc()
                    payload[path][key] = bad  # type: ignore[index]
                    universe.UNIVERSE_V1["BTCUSDT"] = universe.BybitUniverseInstrumentEntry(
                        "BTCUSDT",
                        "BTC",
                        original.instrument_id,
                        universe.canonical_payload_hash(payload),
                    )
                    self.assertCode(universe.ERR_NON_POSITIVE, "BTCUSDT", payload)
        finally:
            universe.UNIVERSE_V1["BTCUSDT"] = original

    def test_deterministic(self) -> None:
        a = parse_universe_instrument_payload_v1("BTCUSDT", _btc())
        b = parse_universe_instrument_payload_v1("BTCUSDT", _btc())
        self.assertEqual(a, b)
        self.assertEqual(a.terms_sha256, b.terms_sha256)


if __name__ == "__main__":
    unittest.main()
