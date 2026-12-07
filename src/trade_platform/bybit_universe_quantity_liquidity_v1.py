"""Per-symbol quantity-semantics and liquidity-contract identity for the closed
Bybit research universe (BTCUSDT, ETHUSDT, SOLUSDT), keyed by ``instrument_id``.

ADDITIVE and PURE: no network, no database write, no admission change. The
existing BTC definitions in ``bybit_trade_bar_reconstruction_v1`` and
``crypto_liquidity_capacity_v1`` are neither edited nor re-hashed; BTC delegates
to them (the very same objects) so their identity and hash values cannot drift.

* **BTCUSDT**: RESOLVED, delegating to ``BYBIT_BTCUSDT_LINEAR_PERPETUAL_V1`` and
  ``BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1``.
* **ETHUSDT / SOLUSDT**: ``UNRESOLVED_REQUIRES_CAPTURED_INSTRUMENT_PAYLOAD``.
  No tick size, quantity step, minimum notional or contract size is invented.
  ``resolve_quantity_liquidity_contract_v1`` refuses them with the stable reason
  ``UNRESOLVED_REQUIRES_CAPTURED_INSTRUMENT_PAYLOAD`` unless the validated
  instrument terms from ``bybit_universe_instrument_contract_v1`` carry a
  captured payload hash for that symbol. Even then this module declares no
  economics of its own: a symbol with a captured payload but no registered
  definition here still fails closed.

ETH/SOL research-bar readiness is blocked on BOTH:
  (a) an owner-approved capture of Bybit ``instruments-info`` (OR-2b), and
  (b) the OR-5 publication lag decision.
Neither is resolved by this module.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Final

from .bybit_trade_bar_reconstruction_v1 import (
    BYBIT_BTCUSDT_LINEAR_PERPETUAL_V1,
    LinearContractQuantitySemanticsV1,
)
from .bybit_universe_instrument_contract_v1 import (
    UNIVERSE_V1,
    BybitUniverseInstrumentTermsV1,
)
from .crypto_liquidity_capacity_v1 import (
    BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1,
    AuthorizedInstrumentLiquidityContractV1,
)

REASON_UNRESOLVED: Final = "UNRESOLVED_REQUIRES_CAPTURED_INSTRUMENT_PAYLOAD"
REASON_SYMBOL_NOT_IN_UNIVERSE: Final = "SYMBOL_NOT_IN_UNIVERSE"
REASON_SNAPSHOT_INVALID: Final = "INSTRUMENT_SNAPSHOT_INVALID"
REASON_SNAPSHOT_MISMATCH: Final = "INSTRUMENT_SNAPSHOT_MISMATCH"


class QuantityLiquidityContractError(ValueError):
    """Fail-closed refusal carrying a stable machine-readable ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}:{detail}" if detail else code)


@dataclass(frozen=True, slots=True)
class UniverseQuantityLiquidityEntryV1:
    """One closed-table row. ``None`` definitions mean UNRESOLVED, never a default."""

    symbol: str
    instrument_id: str
    quantity_semantics: LinearContractQuantitySemanticsV1 | None
    liquidity_contract: AuthorizedInstrumentLiquidityContractV1 | None

    @property
    def resolved(self) -> bool:
        return self.quantity_semantics is not None and self.liquidity_contract is not None


@dataclass(frozen=True, slots=True)
class QuantityLiquidityContractV1:
    symbol: str
    instrument_id: str
    quantity_semantics: LinearContractQuantitySemanticsV1
    liquidity_contract: AuthorizedInstrumentLiquidityContractV1
    #: Hash of the identity of both definitions plus the liquidity contract's own hash.
    identity_sha256: str


def quantity_semantics_identity_sha256_v1(
    instrument_id: str, semantics: LinearContractQuantitySemanticsV1
) -> str:
    payload = {
        "instrument_id": instrument_id,
        "base_asset": semantics.base_asset,
        "quote_asset": semantics.quote_asset,
        "quantity_is_base_asset": semantics.quantity_is_base_asset,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _identity(entry: UniverseQuantityLiquidityEntryV1) -> str:
    if entry.quantity_semantics is None or entry.liquidity_contract is None:
        raise QuantityLiquidityContractError(REASON_UNRESOLVED, entry.instrument_id)
    payload = {
        "instrument_id": entry.instrument_id,
        "quantity_semantics_sha256": quantity_semantics_identity_sha256_v1(
            entry.instrument_id, entry.quantity_semantics
        ),
        "liquidity_contract_sha256": entry.liquidity_contract.content_hash(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


QUANTITY_LIQUIDITY_UNIVERSE_V1: Final[dict[str, UniverseQuantityLiquidityEntryV1]] = {
    "BTCUSDT": UniverseQuantityLiquidityEntryV1(
        "BTCUSDT",
        UNIVERSE_V1["BTCUSDT"].instrument_id,
        BYBIT_BTCUSDT_LINEAR_PERPETUAL_V1,
        BYBIT_BTCUSDT_PERPETUAL_LIQUIDITY_CONTRACT_V1,
    ),
    # ETH/SOL: UNRESOLVED_REQUIRES_CAPTURED_INSTRUMENT_PAYLOAD. Nothing invented.
    "ETHUSDT": UniverseQuantityLiquidityEntryV1(
        "ETHUSDT", UNIVERSE_V1["ETHUSDT"].instrument_id, None, None
    ),
    "SOLUSDT": UniverseQuantityLiquidityEntryV1(
        "SOLUSDT", UNIVERSE_V1["SOLUSDT"].instrument_id, None, None
    ),
}


def resolve_quantity_liquidity_contract_v1(
    symbol: str, instrument_contract_snapshot: object
) -> QuantityLiquidityContractV1:
    """Return the contract only for a symbol whose validated instrument terms
    carry the captured payload hash; otherwise refuse with a stable code."""
    entry = QUANTITY_LIQUIDITY_UNIVERSE_V1.get(symbol)
    universe_entry = UNIVERSE_V1.get(symbol)
    if entry is None or universe_entry is None:
        raise QuantityLiquidityContractError(REASON_SYMBOL_NOT_IN_UNIVERSE, str(symbol))
    if universe_entry.expected_payload_sha256 is None:
        raise QuantityLiquidityContractError(REASON_UNRESOLVED, symbol)
    snapshot = instrument_contract_snapshot
    if not isinstance(snapshot, BybitUniverseInstrumentTermsV1):
        raise QuantityLiquidityContractError(REASON_SNAPSHOT_INVALID, "type")
    if (
        snapshot.symbol != symbol
        or snapshot.instrument_id != entry.instrument_id
        or snapshot.payload_sha256 != universe_entry.expected_payload_sha256
    ):
        raise QuantityLiquidityContractError(REASON_SNAPSHOT_MISMATCH, symbol)
    if not entry.resolved:
        raise QuantityLiquidityContractError(REASON_UNRESOLVED, symbol)
    if entry.quantity_semantics is None or entry.liquidity_contract is None:
        raise QuantityLiquidityContractError(REASON_UNRESOLVED, symbol)
    return QuantityLiquidityContractV1(
        symbol=symbol,
        instrument_id=entry.instrument_id,
        quantity_semantics=entry.quantity_semantics,
        liquidity_contract=entry.liquidity_contract,
        identity_sha256=_identity(entry),
    )
