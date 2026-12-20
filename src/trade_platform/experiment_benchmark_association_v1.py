"""Experiment -> benchmark association v1: explicit, immutable, verified on every read.

An association is a *declaration* by the operator that one sealed benchmark series (dataset version +
instrument) is the comparison for one experiment, with the currency, return convention, valuation frequency
and alignment rule it is declared under. It carries identity, never returns: benchmark returns are derived
on read from the sealed dataset's validated OHLCV members and are refused unless every check below passes.

Fail-closed rules (each has a stable reason; nothing is filled, interpolated, shifted or guessed)
-------------------------------------------------------------------------------------------------
* No automatic selection or population: the only writer is :meth:`PostgresBenchmarkAssociationStoreV1.associate`,
  called with every field explicit. One association per experiment; the same content is an idempotent no-op, a
  different one is a conflict and nothing is replaced (the table is also immutable at the database).
* The benchmark must be a SEALED historical dataset whose content hash equals its research ``dataset_versions``
  hash (the same identity binding used for the experiment's own bar times), validated OHLCV observations only.
* Currency: the declared ISO-4217 code must equal the instrument master's ``quote_currency`` of the benchmark
  instrument *and* of the strategy's instrument. An instrument missing from the master is a refusal, not a pass.
* Valuation convention: simple close-to-close return ``close[t] / close[t-1] - 1`` on the raw sealed closes;
  every observation must be a ``1d`` interval and the adjustment status must be one single, non-``LATEST_ADJUSTED``
  value (reported, because a price series and a total-return series are not interchangeable).
* Frequency + alignment: the benchmark's event times must equal the experiment's *verified recovered bar times*
  exactly -- same count, same instants, strictly increasing, no duplicate or revised bar -- and the experiment's
  grid must be proven gap-free DAILY. Return ``j`` of the benchmark is dated by the instant of bar ``j + 1`` and is
  paired with the strategy return of that very bar; the first benchmark return is never assumed to match the first
  strategy return, it matches only because the instants are equal.

Research evidence only; never a performance claim and never execution authority.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, InvalidOperation, localcontext
from typing import Any, Final
from uuid import NAMESPACE_URL, UUID, uuid5

from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION_V1: Final = "experiment-benchmark-association-v1"
RETURN_CONVENTION_V1: Final = "SIMPLE_CLOSE_TO_CLOSE"
VALUATION_FREQUENCY_V1: Final = "DAILY"
ALIGNMENT_V1: Final = "EXACT_TIMESTAMP_MATCH_NO_FILL"
RETURN_QUANTUM_V1: Final = Decimal("1E-18")
_CURRENCY: Final = re.compile(r"^[A-Z]{3}$")
_MAX_LABEL: Final = 120
_ARITH: Final = Context(prec=60, rounding=ROUND_HALF_EVEN)
_SQL_IDENTITY: Final = (
    "SELECT h.content_hash,dv.content_hash FROM dataset_versions dv "
    "LEFT JOIN historical_dataset_versions h ON h.dataset_version_id=dv.dataset_version_id AND h.status='SEALED' "
    "WHERE dv.dataset_version_id=%s"
)
_SQL_QUOTE_CURRENCY: Final = "SELECT instrument_id,quote_currency FROM professional_instruments WHERE instrument_id=ANY(%s)"
_SQL_BY_EXPERIMENT: Final = (
    "SELECT association_id,experiment_id,benchmark_dataset_version_id,benchmark_instrument_id,benchmark_label,"
    "currency,return_convention,valuation_frequency,alignment,schema_version,content_hash,created_at "
    "FROM experiment_benchmark_associations WHERE experiment_id=%s"
)
_SQL_INSERT: Final = (
    "INSERT INTO experiment_benchmark_associations (association_id,experiment_id,benchmark_dataset_version_id,"
    "benchmark_instrument_id,benchmark_label,currency,return_convention,valuation_frequency,alignment,"
    "schema_version,content_hash,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
    "ON CONFLICT DO NOTHING RETURNING association_id"
)
_SQL_OBSERVATIONS: Final = (
    "SELECT r.event_at,n.normalized_value->>'close',n.normalized_value->>'interval',r.adjustment_status,r.revision "
    "FROM historical_dataset_members m "
    "JOIN historical_dataset_versions d ON d.dataset_version_id=m.dataset_version_id "
    "JOIN historical_normalized_observations n ON n.normalized_observation_id=m.normalized_observation_id "
    "JOIN historical_raw_observations r ON r.raw_observation_id=n.raw_observation_id "
    "WHERE d.dataset_version_id=%s AND d.status='SEALED' AND n.instrument_id=%s "
    "AND n.quality_status='VALIDATED' AND r.observation_kind='OHLCV' "
    "ORDER BY r.event_at,r.revision LIMIT %s"
)


class BenchmarkAssociationError(ValueError):
    """Refused association request; the message is a stable code."""


@dataclass(frozen=True, slots=True)
class BenchmarkAssociationV1:
    experiment_id: UUID
    benchmark_dataset_version_id: UUID
    benchmark_instrument_id: str
    benchmark_label: str
    currency: str
    return_convention: str = RETURN_CONVENTION_V1
    valuation_frequency: str = VALUATION_FREQUENCY_V1
    alignment: str = ALIGNMENT_V1

    def __post_init__(self) -> None:
        if not isinstance(self.experiment_id, UUID) or not isinstance(self.benchmark_dataset_version_id, UUID):
            raise BenchmarkAssociationError("association_ids_must_be_uuids")
        for name, value in (("benchmark_instrument_id", self.benchmark_instrument_id),
                            ("benchmark_label", self.benchmark_label)):
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise BenchmarkAssociationError(f"{name}_must_be_non_empty_trimmed_text")
        if len(self.benchmark_label) > _MAX_LABEL:
            raise BenchmarkAssociationError("benchmark_label_too_long")
        if not isinstance(self.currency, str) or not _CURRENCY.fullmatch(self.currency):
            raise BenchmarkAssociationError("currency_must_be_three_uppercase_letters")
        if self.return_convention != RETURN_CONVENTION_V1:
            raise BenchmarkAssociationError("return_convention_unsupported")
        if self.valuation_frequency != VALUATION_FREQUENCY_V1:
            raise BenchmarkAssociationError("valuation_frequency_unsupported")
        if self.alignment != ALIGNMENT_V1:
            raise BenchmarkAssociationError("alignment_rule_unsupported")

    @property
    def content_hash(self) -> str:
        return identity_hash_v1({
            "kind": SCHEMA_VERSION_V1, "experiment_id": str(self.experiment_id),
            "benchmark_dataset_version_id": str(self.benchmark_dataset_version_id),
            "benchmark_instrument_id": self.benchmark_instrument_id, "benchmark_label": self.benchmark_label,
            "currency": self.currency, "return_convention": self.return_convention,
            "valuation_frequency": self.valuation_frequency, "alignment": self.alignment,
        })

    @property
    def association_id(self) -> UUID:
        return uuid5(NAMESPACE_URL, f"{SCHEMA_VERSION_V1}:{self.content_hash}")


@dataclass(frozen=True, slots=True)
class BenchmarkObservationV1:
    event_at: datetime
    close: str | None
    interval: str | None
    adjustment_status: str
    revision: int


@dataclass(frozen=True, slots=True)
class BenchmarkInputV1:
    """Everything read from the database for one experiment's benchmark; facts only, no judgement."""

    association: BenchmarkAssociationV1
    identity_reason: str | None
    benchmark_quote_currency: str | None
    strategy_quote_currency: str | None
    observations: tuple[BenchmarkObservationV1, ...]


@dataclass(frozen=True, slots=True)
class AlignedBenchmarkReturnsV1:
    """Dated benchmark simple returns, accepted only because every check passed."""

    dates: tuple[Any, ...]
    returns: tuple[Decimal, ...]
    closes_hash: str
    adjustment_status: str
    observations: int


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def align_benchmark_returns_v1(
    benchmark: BenchmarkInputV1, experiment_times: Sequence[datetime], strategy_dates: Sequence[Any],
) -> tuple[AlignedBenchmarkReturnsV1 | None, str]:
    """``(aligned returns, "VERIFIED")`` or ``(None, reason)``. ``experiment_times`` are the *verified* bar times.

    ``strategy_dates`` are the UTC dates the strategy's period returns are dated by (bar ``j + 1`` for return
    ``j``); the benchmark return of the same bar instant is dated identically.
    """
    declared = benchmark.association.currency
    if benchmark.identity_reason is not None:
        return None, benchmark.identity_reason
    if benchmark.benchmark_quote_currency is None:
        return None, "BENCHMARK_INSTRUMENT_NOT_IN_THE_INSTRUMENT_MASTER"
    if benchmark.benchmark_quote_currency != declared:
        return None, "BENCHMARK_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY"
    if benchmark.strategy_quote_currency is None:
        return None, "STRATEGY_INSTRUMENT_NOT_IN_THE_INSTRUMENT_MASTER"
    if benchmark.strategy_quote_currency != declared:
        return None, "STRATEGY_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY"
    observed = benchmark.observations
    if not observed:
        return None, "NO_SEALED_BENCHMARK_OBSERVATIONS"
    if any(item.event_at.tzinfo is None or item.event_at.utcoffset() is None for item in observed):
        return None, "BENCHMARK_BAR_TIME_NOT_TIMEZONE_AWARE"
    times = tuple(_utc(item.event_at) for item in observed)
    if any(later <= earlier for earlier, later in itertools.pairwise(times)):
        return None, "BENCHMARK_BAR_TIMES_DUPLICATED_OR_REVISED_OR_NOT_INCREASING"
    if len(times) != len(experiment_times):
        return None, "BENCHMARK_BAR_COUNT_DIFFERS_FROM_THE_EXPERIMENT"
    expected = tuple(_utc(item) for item in experiment_times)
    if times != expected:
        return None, "BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT"
    if any(item.interval != "1d" for item in observed):
        return None, "BENCHMARK_OBSERVATION_INTERVAL_NOT_DAILY"
    statuses = {item.adjustment_status for item in observed}
    if len(statuses) != 1 or "LATEST_ADJUSTED" in statuses:
        return None, "BENCHMARK_ADJUSTMENT_STATUS_MIXED_OR_LATEST_ADJUSTED"
    closes: list[Decimal] = []
    for item in observed:
        try:
            close = Decimal(item.close) if isinstance(item.close, str) else None
        except InvalidOperation:
            close = None
        if close is None or not close.is_finite() or close <= 0:
            return None, "BENCHMARK_CLOSE_MISSING_OR_NOT_POSITIVE"
        closes.append(close)
    returns: list[Decimal] = []
    with localcontext(_ARITH):
        for earlier, later in itertools.pairwise(closes):
            returns.append((later / earlier - 1).quantize(RETURN_QUANTUM_V1, rounding=ROUND_HALF_EVEN))
    if len(returns) != len(strategy_dates):
        return None, "BENCHMARK_RETURN_COUNT_DIFFERS_FROM_THE_STRATEGY_PERIOD_COUNT"
    digest = identity_hash_v1({
        "closes": [format(value.normalize(), "f") for value in closes],
        "times": [item.isoformat().replace("+00:00", "Z") for item in times],
    })
    return AlignedBenchmarkReturnsV1(tuple(strategy_dates), tuple(returns), digest, next(iter(statuses)), len(closes)), "VERIFIED"


def compound_series_v1(returns: Sequence[Decimal]) -> tuple[Decimal, ...]:
    """Cumulative growth of 1 after each period (``1`` first, then one value per return), full precision."""
    out = [Decimal(1)]
    with localcontext(_ARITH):
        for value in returns:
            out.append(out[-1] * (1 + value))
    return tuple(out)


def _association_from_row(row: Sequence[Any]) -> BenchmarkAssociationV1:
    association = BenchmarkAssociationV1(
        experiment_id=UUID(str(row[1])), benchmark_dataset_version_id=UUID(str(row[2])),
        benchmark_instrument_id=str(row[3]), benchmark_label=str(row[4]), currency=str(row[5]),
        return_convention=str(row[6]), valuation_frequency=str(row[7]), alignment=str(row[8]),
    )
    if (str(row[9]) != SCHEMA_VERSION_V1 or str(row[10]) != association.content_hash
            or UUID(str(row[0])) != association.association_id):
        raise BenchmarkAssociationError("stored_association_does_not_reproduce_its_hash")
    return association


def load_benchmark_input_v1(
    cursor: Any, *, experiment_id: UUID, strategy_instrument_id: str, experiment_bar_count: int,
) -> BenchmarkInputV1 | None:
    """The persisted association and the facts needed to verify it; ``None`` when none is declared (never inferred)."""
    cursor.execute(_SQL_BY_EXPERIMENT, (experiment_id,))
    row = cursor.fetchone()
    if row is None:
        return None
    association = _association_from_row(row)
    cursor.execute(_SQL_IDENTITY, (association.benchmark_dataset_version_id,))
    identity = cursor.fetchone()
    identity_reason: str | None = None
    if identity is None or identity[0] is None:
        identity_reason = "BENCHMARK_DATASET_NOT_SEALED"
    elif str(identity[0]) != str(identity[1]):
        identity_reason = "BENCHMARK_SEALED_DATASET_CONTENT_HASH_DIFFERS_FROM_ITS_RESEARCH_DATASET"
    cursor.execute(_SQL_QUOTE_CURRENCY, ([association.benchmark_instrument_id, strategy_instrument_id],))
    currencies = {str(item[0]): str(item[1]).strip() for item in cursor.fetchall()}
    observations: list[BenchmarkObservationV1] = []
    if identity_reason is None:
        # One more than the experiment has, so an over-long or duplicated series is visible and refused.
        cursor.execute(_SQL_OBSERVATIONS, (association.benchmark_dataset_version_id,
                                           association.benchmark_instrument_id, experiment_bar_count + 1))
        observations = [BenchmarkObservationV1(item[0], item[1], item[2], str(item[3]), int(item[4]))
                        for item in cursor.fetchall()]
    return BenchmarkInputV1(
        association=association, identity_reason=identity_reason,
        benchmark_quote_currency=currencies.get(association.benchmark_instrument_id),
        strategy_quote_currency=currencies.get(strategy_instrument_id), observations=tuple(observations),
    )


class PostgresBenchmarkAssociationStoreV1:
    """The only writer. Explicit, validated, idempotent; a conflicting association is refused, never replaced."""

    def __init__(self, database: Any) -> None:
        self._database = database

    def associate(self, association: BenchmarkAssociationV1, *, created_at: datetime) -> BenchmarkAssociationV1:
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise BenchmarkAssociationError("created_at_must_be_timezone_aware")
        try:
            with self._database.transaction() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM research_experiments WHERE experiment_id=%s", (association.experiment_id,))
                if cursor.fetchone() is None:
                    raise BenchmarkAssociationError("experiment_not_found")
                cursor.execute(_SQL_IDENTITY, (association.benchmark_dataset_version_id,))
                identity = cursor.fetchone()
                if identity is None:
                    raise BenchmarkAssociationError("benchmark_dataset_version_not_found")
                if identity[0] is None:
                    raise BenchmarkAssociationError("benchmark_dataset_not_sealed")
                if str(identity[0]) != str(identity[1]):
                    raise BenchmarkAssociationError("benchmark_sealed_dataset_hash_differs_from_its_research_dataset")
                cursor.execute(_SQL_QUOTE_CURRENCY, ([association.benchmark_instrument_id],))
                instrument = cursor.fetchone()
                if instrument is None:
                    raise BenchmarkAssociationError("benchmark_instrument_not_in_the_instrument_master")
                if str(instrument[1]).strip() != association.currency:
                    raise BenchmarkAssociationError("benchmark_quote_currency_differs_from_the_declared_currency")
                cursor.execute(
                    "SELECT 1 FROM historical_dataset_members m "
                    "JOIN historical_normalized_observations n ON n.normalized_observation_id=m.normalized_observation_id "
                    "WHERE m.dataset_version_id=%s AND n.instrument_id=%s LIMIT 1",
                    (association.benchmark_dataset_version_id, association.benchmark_instrument_id),
                )
                if cursor.fetchone() is None:
                    raise BenchmarkAssociationError("benchmark_instrument_has_no_member_in_the_benchmark_dataset")
                cursor.execute(
                    _SQL_INSERT,
                    (association.association_id, association.experiment_id, association.benchmark_dataset_version_id,
                     association.benchmark_instrument_id, association.benchmark_label, association.currency,
                     association.return_convention, association.valuation_frequency, association.alignment,
                     SCHEMA_VERSION_V1, association.content_hash, created_at),
                )
                cursor.fetchone()  # inserted or already present; the stored row below decides which
                cursor.execute(_SQL_BY_EXPERIMENT, (association.experiment_id,))
                row = cursor.fetchone()
                stored = None if row is None else _association_from_row(row)
        except BenchmarkAssociationError:
            raise
        except Exception as error:
            raise BenchmarkAssociationError("benchmark_association_persistence_failed") from error
        if stored is None or stored.content_hash != association.content_hash:
            raise BenchmarkAssociationError("benchmark_association_conflicts_with_the_stored_association")
        return stored

    def get_for_experiment(self, experiment_id: UUID) -> BenchmarkAssociationV1 | None:
        with self._database.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(_SQL_BY_EXPERIMENT, (experiment_id,))
            row = cursor.fetchone()
            return None if row is None else _association_from_row(row)
