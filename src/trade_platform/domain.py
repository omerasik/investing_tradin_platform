"""Canonical, dependency-free contracts shared by research, risk and paper execution."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AssetClass(str, Enum):
    EQUITY = "EQUITY"
    ETF = "ETF"
    FOREX = "FOREX"
    COMMODITY = "COMMODITY"
    CRYPTO = "CRYPTO"


class SignalStatus(str, Enum):
    CANDIDATE = "CANDIDATE"
    VALIDATED = "VALIDATED"
    BLOCKED_BY_RISK = "BLOCKED_BY_RISK"
    BLOCKED_BY_DATA = "BLOCKED_BY_DATA"
    EXPIRED = "EXPIRED"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(str, Enum):
    PROPOSED = "PROPOSED"
    RISK_PENDING = "RISK_PENDING"
    RISK_REJECTED = "RISK_REJECTED"
    APPROVED = "APPROVED"
    SUBMISSION_PENDING = "SUBMISSION_PENDING"
    SUBMITTED = "SUBMITTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCEL_PENDING = "CANCEL_PENDING"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    UNKNOWN = "UNKNOWN"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


class RiskDecisionType(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class DataProcessingStatus(str, Enum):
    RAW = "RAW"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"


@dataclass(frozen=True, slots=True)
class Instrument:
    instrument_id: str
    symbol: str
    venue: str
    asset_class: AssetClass
    quote_currency: str
    tick_size: Decimal
    lot_size: Decimal
    delisted_at: datetime | None = None
    # False for a contract that stands for more or less than one unit of what its price quotes (a multiplier or a
    # contract size other than 1): quantity times price is then not its value, and order risk refuses it.
    priced_per_unit: bool = True


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    instrument_id: str
    observed_at: datetime
    bid: Decimal
    ask: Decimal
    last: Decimal
    data_quality_score: Decimal

    @property
    def spread_fraction(self) -> Decimal:
        if self.bid <= 0 or self.ask < self.bid:
            return Decimal("Infinity")
        return (self.ask - self.bid) / self.ask


@dataclass(frozen=True, slots=True)
class OHLCVBar:
    instrument_id: str
    interval: str
    event_at: datetime
    effective_at: datetime
    ingested_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    provider: str
    source_identifier: str
    original_timezone: str
    revision: int = 0
    data_version: str = ""
    quality_score: Decimal = Decimal("0")
    processing_status: DataProcessingStatus = DataProcessingStatus.RAW


@dataclass(frozen=True, slots=True)
class Signal:
    signal_id: UUID
    instrument_id: str
    strategy_version: str
    status: SignalStatus
    created_at: datetime
    expires_at: datetime
    data_quality_score: Decimal
    direction: OrderSide
    explanation: str
    entry_low: Decimal | None = None
    entry_high: Decimal | None = None
    stop_level: Decimal | None = None

    @property
    def is_expired(self) -> bool:
        return self.expires_at <= utc_now()


@dataclass(frozen=True, slots=True)
class OrderIntent:
    intent_id: UUID
    signal_id: UUID
    instrument_id: str
    account_id: str
    side: OrderSide
    quantity: Decimal
    limit_price: Decimal
    created_at: datetime = field(default_factory=utc_now)

    @property
    def notional(self) -> Decimal:
        """Value before fees, for an instrument priced per unit; order risk refuses every other one."""
        return self.quantity * self.limit_price


class RiskPolicyError(ValueError):
    """A risk policy without an explicit, usable value for every limit."""


@dataclass(frozen=True, slots=True, kw_only=True)
class RiskPolicy:
    """Pre-trade limits. The owner sets them, so no field has a default: every caller states every limit.

    The last three fields form the per-trade stop control. ``None`` states that a policy has none; it is
    never assumed on behalf of a caller that left the field out.
    """

    minimum_data_quality: Decimal
    maximum_spread_fraction: Decimal
    maximum_order_notional: Decimal
    maximum_position_notional: Decimal
    maximum_daily_order_notional: Decimal
    maximum_event_risk: Decimal
    maximum_expected_slippage_fraction: Decimal
    max_market_age_seconds: int
    maximum_per_trade_loss: Decimal | None
    maximum_stop_distance_fraction: Decimal | None
    stop_gap_buffer_fraction: Decimal | None

    def __post_init__(self) -> None:
        for name in (
            "minimum_data_quality", "maximum_spread_fraction", "maximum_order_notional",
            "maximum_position_notional", "maximum_daily_order_notional", "maximum_event_risk",
            "maximum_expected_slippage_fraction",
        ):
            value = getattr(self, name)
            if value is None:
                raise RiskPolicyError(f"risk_policy_field_missing:{name}")
            # An infinite limit is no limit, and a float limit is not exact.
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise RiskPolicyError(f"risk_policy_field_invalid:{name}")
        age = self.max_market_age_seconds
        if age is None:
            raise RiskPolicyError("risk_policy_field_missing:max_market_age_seconds")
        if not isinstance(age, int) or isinstance(age, bool) or age < 0:
            raise RiskPolicyError("risk_policy_field_invalid:max_market_age_seconds")

    @property
    def per_trade_controls_configured(self) -> bool:
        return all(
            value is not None
            for value in (
                self.maximum_per_trade_loss,
                self.maximum_stop_distance_fraction,
                self.stop_gap_buffer_fraction,
            )
        )


@dataclass(frozen=True, slots=True)
class PortfolioState:
    account_id: str
    position_notionals: Mapping[str, Decimal]
    reconciliation_complete: bool
    risk_increase_allowed: bool = True

    def position_notional(self, instrument_id: str) -> Decimal:
        return self.position_notionals.get(instrument_id, Decimal("0"))


@dataclass(frozen=True, slots=True)
class RiskDecision:
    decision_id: UUID
    intent_id: UUID
    decision: RiskDecisionType
    reasons: tuple[str, ...]
    decided_at: datetime = field(default_factory=utc_now)

    @classmethod
    def create(cls, intent_id: UUID, decision: RiskDecisionType, reasons: list[str]) -> "RiskDecision":
        return cls(decision_id=uuid4(), intent_id=intent_id, decision=decision, reasons=tuple(reasons))
