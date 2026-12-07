"""Closed, fail-closed Bybit linear-perpetual instrument contract for the
three-symbol research universe: BTCUSDT, ETHUSDT, SOLUSDT.

This module is a PURE parser plus a closed lookup table. It performs no
database access and no network call, and it changes no admission state.

* **BTCUSDT** reuses the already-committed frozen capture hash from
  ``bybit_instrument_onboarding`` (imported, never redefined), so the BTC
  identity and hashes stay exactly as onboarded.
* **ETHUSDT / SOLUSDT** have NO owner-approved frozen capture yet. Their
  expected payload hash is ``None`` and parsing them fails closed with
  ``PAYLOAD_NOT_CAPTURED``. No hash, payload or default is invented here. Their
  admission is explicitly UNCHANGED by this module: admitting them remains
  behind the OR-2b owner gate, which requires an owner-approved capture first.

Validation mirrors the BTC onboarding parser (status ``Trading``, linear
perpetual, base/quote/settle coins, not pre-listing, no delivery time,
positive tick/step/min-quantity/min-notional) but is symbol-parametric. Decimal
values are quantized to the ``NUMERIC(38,18)`` column scale of
``crypto_venue_trading_rules`` before the terms hash is computed; a value that
cannot be represented exactly at that scale is refused rather than rounded.

No funding convention is produced (``instruments-info`` does not carry the
first-funding offset) and ``max_quantity`` stays ``None`` because Bybit's limit
and market maxima are order-type-specific. Provider data is untrusted input.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Final

from .bybit_instrument_onboarding import (
    CAPTURED_BTCUSDT_PAYLOAD_SHA256,
    canonical_payload_hash,
)

DECIMAL_SCALE: Final = 18
_QUANTUM: Final = Decimal(1).scaleb(-DECIMAL_SCALE)

ERR_SYMBOL_NOT_IN_UNIVERSE: Final = "SYMBOL_NOT_IN_UNIVERSE"
ERR_PAYLOAD_NOT_CAPTURED: Final = "PAYLOAD_NOT_CAPTURED"
ERR_PAYLOAD_HASH_MISMATCH: Final = "PAYLOAD_HASH_MISMATCH"
ERR_PAYLOAD_SHAPE: Final = "PAYLOAD_SHAPE_INVALID"
ERR_SYMBOL_MISMATCH: Final = "PAYLOAD_SYMBOL_MISMATCH"
ERR_BASE_COIN: Final = "BASE_COIN_MISMATCH"
ERR_QUOTE_COIN: Final = "QUOTE_COIN_MISMATCH"
ERR_SETTLE_COIN: Final = "SETTLE_COIN_MISMATCH"
ERR_CONTRACT_TYPE: Final = "CONTRACT_TYPE_NOT_LINEAR_PERPETUAL"
ERR_STATUS: Final = "STATUS_NOT_TRADING"
ERR_PRE_LISTING: Final = "CONTRACT_IS_PRE_LISTING"
ERR_DATED_CONTRACT: Final = "CONTRACT_IS_DATED"
ERR_NON_POSITIVE: Final = "NON_POSITIVE_VALUE"
ERR_INVALID_DECIMAL: Final = "INVALID_DECIMAL"


class BybitUniverseContractError(ValueError):
    """Fail-closed refusal carrying a stable machine-readable ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}:{detail}" if detail else code)


@dataclass(frozen=True, slots=True)
class BybitUniverseInstrumentEntry:
    symbol: str
    base_coin: str
    instrument_id: str
    #: ``None`` until an owner-approved frozen capture exists. Never a default.
    expected_payload_sha256: str | None


_QUOTE_COIN: Final = "USDT"
_SETTLE_COIN: Final = "USDT"
_CONTRACT_TYPE: Final = "LinearPerpetual"
_STATUS: Final = "Trading"

UNIVERSE_V1: Final[dict[str, BybitUniverseInstrumentEntry]] = {
    "BTCUSDT": BybitUniverseInstrumentEntry(
        "BTCUSDT", "BTC", "CRYPTO:BYBIT:BTCUSDT:PERP", CAPTURED_BTCUSDT_PAYLOAD_SHA256
    ),
    # ETH/SOL: no owner-approved capture exists. Admission unchanged (OR-2b).
    "ETHUSDT": BybitUniverseInstrumentEntry(
        "ETHUSDT", "ETH", "CRYPTO:BYBIT:ETHUSDT:PERP", None
    ),
    "SOLUSDT": BybitUniverseInstrumentEntry(
        "SOLUSDT", "SOL", "CRYPTO:BYBIT:SOLUSDT:PERP", None
    ),
}


@dataclass(frozen=True, slots=True)
class BybitUniverseInstrumentTermsV1:
    """Validated, quantized terms. No funding convention; max_quantity None."""

    symbol: str
    instrument_id: str
    base_coin: str
    quote_coin: str
    settle_coin: str
    tick_size: Decimal
    quantity_step: Decimal
    min_quantity: Decimal
    min_notional: Decimal
    max_quantity: None
    payload_sha256: str
    terms_sha256: str


def _text(container: dict[str, object], key: str) -> str:
    value = container.get(key)
    if not isinstance(value, str) or not value.strip():
        raise BybitUniverseContractError(ERR_PAYLOAD_SHAPE, key)
    return value


def _mapping(container: dict[str, object], key: str) -> dict[str, object]:
    value = container.get(key)
    if not isinstance(value, dict):
        raise BybitUniverseContractError(ERR_PAYLOAD_SHAPE, key)
    return value


def _positive_quantized(container: dict[str, object], key: str) -> Decimal:
    text = _text(container, key)
    try:
        parsed = Decimal(text)
    except InvalidOperation as error:
        raise BybitUniverseContractError(ERR_INVALID_DECIMAL, key) from error
    if not parsed.is_finite():
        raise BybitUniverseContractError(ERR_INVALID_DECIMAL, key)
    try:
        quantized = parsed.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    except InvalidOperation as error:
        raise BybitUniverseContractError(ERR_INVALID_DECIMAL, key) from error
    if quantized != parsed:
        # Never silently round a provider value.
        raise BybitUniverseContractError(ERR_INVALID_DECIMAL, f"{key}:inexact")
    if quantized <= 0:
        raise BybitUniverseContractError(ERR_NON_POSITIVE, key)
    return quantized


def _require(actual: str, expected: str, code: str) -> None:
    if actual != expected:
        raise BybitUniverseContractError(code, f"{actual}!={expected}")


def parse_universe_instrument_payload_v1(
    symbol: str, payload: dict[str, object]
) -> BybitUniverseInstrumentTermsV1:
    """Validate one provider ``instruments-info`` list entry for ``symbol``."""
    entry = UNIVERSE_V1.get(symbol)
    if entry is None:
        raise BybitUniverseContractError(ERR_SYMBOL_NOT_IN_UNIVERSE, symbol)
    if entry.expected_payload_sha256 is None:
        raise BybitUniverseContractError(ERR_PAYLOAD_NOT_CAPTURED, symbol)
    if not isinstance(payload, dict):
        raise BybitUniverseContractError(ERR_PAYLOAD_SHAPE, "payload")

    try:
        payload_hash = canonical_payload_hash(payload)
    except ValueError as error:
        raise BybitUniverseContractError(ERR_PAYLOAD_SHAPE, "not_canonical_json") from error
    if payload_hash != entry.expected_payload_sha256:
        raise BybitUniverseContractError(
            ERR_PAYLOAD_HASH_MISMATCH, f"{payload_hash}!={entry.expected_payload_sha256}"
        )

    _require(_text(payload, "symbol"), entry.symbol, ERR_SYMBOL_MISMATCH)
    _require(_text(payload, "contractType"), _CONTRACT_TYPE, ERR_CONTRACT_TYPE)
    _require(_text(payload, "status"), _STATUS, ERR_STATUS)
    _require(_text(payload, "baseCoin"), entry.base_coin, ERR_BASE_COIN)
    _require(_text(payload, "quoteCoin"), _QUOTE_COIN, ERR_QUOTE_COIN)
    _require(_text(payload, "settleCoin"), _SETTLE_COIN, ERR_SETTLE_COIN)

    pre_listing = payload.get("isPreListing")
    if not isinstance(pre_listing, bool):
        raise BybitUniverseContractError(ERR_PAYLOAD_SHAPE, "isPreListing")
    if pre_listing:
        raise BybitUniverseContractError(ERR_PRE_LISTING, entry.symbol)
    delivery = _text(payload, "deliveryTime")
    if not delivery.isdigit() or int(delivery) != 0:
        raise BybitUniverseContractError(ERR_DATED_CONTRACT, delivery)

    price_filter = _mapping(payload, "priceFilter")
    lot_filter = _mapping(payload, "lotSizeFilter")
    tick_size = _positive_quantized(price_filter, "tickSize")
    quantity_step = _positive_quantized(lot_filter, "qtyStep")
    min_quantity = _positive_quantized(lot_filter, "minOrderQty")
    min_notional = _positive_quantized(lot_filter, "minNotionalValue")

    terms = {
        "instrument_id": entry.instrument_id,
        "base_coin": entry.base_coin,
        "quote_coin": _QUOTE_COIN,
        "settle_coin": _SETTLE_COIN,
        "tick_size": str(tick_size),
        "quantity_step": str(quantity_step),
        "min_quantity": str(min_quantity),
        "min_notional": str(min_notional),
        "payload_sha256": payload_hash,
    }
    terms_hash = hashlib.sha256(
        json.dumps(terms, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return BybitUniverseInstrumentTermsV1(
        symbol=entry.symbol,
        instrument_id=entry.instrument_id,
        base_coin=entry.base_coin,
        quote_coin=_QUOTE_COIN,
        settle_coin=_SETTLE_COIN,
        tick_size=tick_size,
        quantity_step=quantity_step,
        min_quantity=min_quantity,
        min_notional=min_notional,
        max_quantity=None,
        payload_sha256=payload_hash,
        terms_sha256=terms_hash,
    )
