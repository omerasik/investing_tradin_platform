"""Unit evidence for the per-symbol quantity/liquidity contract (no DB, no network)."""

from __future__ import annotations

import copy
import unittest
from dataclasses import replace

from trade_platform import bybit_universe_quantity_liquidity_v1 as qlv
from trade_platform.bybit_instrument_onboarding import (
    CAPTURED_BTCUSDT_INSTRUMENT_PAYLOAD_V1,
)
from trade_platform.bybit_trade_bar_reconstruction_v1 import (
    BYBIT_BTCUSDT_LINEAR_PERPETUAL_V1,
)
from trade_platform.bybit_universe_instrument_contract_v1 import (
    UNIVERSE_V1,
    parse_universe_instrument_payload_v1,
)
from trade_platform.crypto_liquidity_capacity_v1 import (
    BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1,
)

_BTC_TERMS = parse_universe_instrument_payload_v1(
    "BTCUSDT", copy.deepcopy(CAPTURED_BTCUSDT_INSTRUMENT_PAYLOAD_V1)
)


class QuantityLiquidityTests(unittest.TestCase):
    def assertCode(self, code: str, symbol: str, snapshot: object) -> None:
        with self.assertRaises(qlv.QuantityLiquidityContractError) as ctx:
            qlv.resolve_quantity_liquidity_contract_v1(symbol, snapshot)
        self.assertEqual(ctx.exception.code, code)

    def test_table_is_closed_and_keyed_like_universe(self) -> None:
        self.assertEqual(set(qlv.QUANTITY_LIQUIDITY_UNIVERSE_V1), set(UNIVERSE_V1))
        for symbol, entry in qlv.QUANTITY_LIQUIDITY_UNIVERSE_V1.items():
            self.assertEqual(entry.instrument_id, UNIVERSE_V1[symbol].instrument_id)

    def test_btc_delegates_to_existing_definitions_with_identical_values(self) -> None:
        contract = qlv.resolve_quantity_liquidity_contract_v1("BTCUSDT", _BTC_TERMS)
        self.assertIs(contract.quantity_semantics, BYBIT_BTCUSDT_LINEAR_PERPETUAL_V1)
        self.assertIs(
            contract.liquidity_contract, BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1
        )
        self.assertEqual(
            contract.liquidity_contract.content_hash(),
            BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1.content_hash(),
        )
        self.assertEqual(contract.instrument_id, _BTC_TERMS.instrument_id)
        self.assertEqual(
            contract.liquidity_contract.instrument_id, contract.instrument_id
        )

    def test_btc_identity_is_stable_and_pinned(self) -> None:
        first = qlv.resolve_quantity_liquidity_contract_v1("BTCUSDT", _BTC_TERMS)
        second = qlv.resolve_quantity_liquidity_contract_v1("BTCUSDT", _BTC_TERMS)
        self.assertEqual(first.identity_sha256, second.identity_sha256)
        self.assertEqual(len(first.identity_sha256), 64)
        # Pin the liquidity-contract hash so any drift in the BTC definition is caught.
        self.assertEqual(
            first.liquidity_contract.content_hash(),
            BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1.content_hash(),
        )

    def test_eth_sol_unresolved_without_captured_payload(self) -> None:
        for symbol in ("ETHUSDT", "SOLUSDT"):
            self.assertIsNone(qlv.QUANTITY_LIQUIDITY_UNIVERSE_V1[symbol].quantity_semantics)
            self.assertIsNone(qlv.QUANTITY_LIQUIDITY_UNIVERSE_V1[symbol].liquidity_contract)
            self.assertCode(qlv.REASON_UNRESOLVED, symbol, None)
            self.assertCode(qlv.REASON_UNRESOLVED, symbol, _BTC_TERMS)

    def test_unknown_symbol_refused(self) -> None:
        self.assertCode(qlv.REASON_SYMBOL_NOT_IN_UNIVERSE, "XRPUSDT", _BTC_TERMS)

    def test_btc_bad_snapshot_refused(self) -> None:
        self.assertCode(qlv.REASON_SNAPSHOT_INVALID, "BTCUSDT", {"symbol": "BTCUSDT"})
        self.assertCode(qlv.REASON_SNAPSHOT_INVALID, "BTCUSDT", None)
        self.assertCode(
            qlv.REASON_SNAPSHOT_MISMATCH,
            "BTCUSDT",
            replace(_BTC_TERMS, payload_sha256="0" * 64),
        )
        self.assertCode(
            qlv.REASON_SNAPSHOT_MISMATCH,
            "BTCUSDT",
            replace(_BTC_TERMS, symbol="ETHUSDT"),
        )


if __name__ == "__main__":
    unittest.main()
