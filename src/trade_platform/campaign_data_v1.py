"""The datasets of a research campaign: invented markets, or the recorded Binance history of a connected folder (A-6.3).

``RESEARCH_ONLY``. No second reader and no second identity of files: recorded bars come from
``binance_vision_um_history_v1`` and the identity of their files from ``historical_backtest_v1``.

Order of the protection of reserved time, before any file of a recorded dataset is opened
---------------------------------------------------------------------------------------
1. The declared window must end before the month of the untouched holdout (:data:`PROTECTED_FROM_V1`). Everything after it,
   the days of the forward tracking included, cannot be named at all.
2. The register of research must hold no reservation on the months that would be read, warm-up included.
3. Only then are the names of the stored files listed, and their bytes hashed. No price is parsed to make the identity.
4. Prices are parsed only by :func:`load_v1`, which the runner calls after it has recorded the search in the register.

Every window here is time that research can only explore: a campaign records it as ``SEARCHED``, and nothing found in it
can ever be confirmed on it.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from .binance_vision_um_history_v1 import (
    HISTORY_VERSION_V1,
    SYMBOLS_V1,
    TIMEFRAMES_V1,
    BinanceHistoryError,
    market_history_v1,
)
from .funding_series_v1 import FundingSeriesError, FundingSeriesV1
from .historical_backtest_v1 import (
    SYNTHETIC_MARKER_V1,
    BacktestRefused,
    files_identity_v1,
    history_status_v1,
    stored_months_v1,
)
from .research_registry_v1 import (
    RegistryError,
    ResearchRegistryV1,
    StandingV1,
    record_documented_v1,
)
from .rule_strategy_engine_v1 import BarSeriesV1, RuleStrategyEngineError, with_funding_v1
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

RECORDED_KIND_V1: Final = "binance-vision-um"
RECORDED_VERSION_V1: Final = "campaign-recorded-1"
#: The first instant no recorded window may reach: the start of the month that holds the untouched holdout.
PROTECTED_FROM_V1: Final = UNTOUCHED_HOLDOUT_BOUNDARY_V1.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
#: The archive holds no futures month before this one.
_EARLIEST: Final = datetime(2019, 9, 1, tzinfo=UTC)
_DAY: Final = timedelta(days=1)


class DataRefused(ValueError):
    """``code`` says why a dataset cannot be used."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class HistoryV1:
    """The connected folder of recorded files and the register of research. Both are places, not data: they can be handed to
    another process."""

    root: Path
    registry_path: Path

    @property
    def synthetic(self) -> bool:
        """The folder holds invented test files. Their results are not about any market and are not recorded."""
        return (self.root / SYNTHETIC_MARKER_V1).is_file()

    def registry(self) -> ResearchRegistryV1:
        now = datetime.now(UTC)
        registry = ResearchRegistryV1(self.registry_path, now=now)
        record_documented_v1(registry, now=now)  # a register that does not know the used and reserved time protects nothing
        return registry


@dataclass(frozen=True, slots=True)
class RecordedV1:
    """One recorded dataset as it was declared: which months are read, the window judged, and the identity of the files."""

    symbol: str
    timeframe: str
    start_at: datetime
    stop_at: datetime
    first_month: date
    last_month: date
    identity: str

    @property
    def read_from(self) -> datetime:
        return datetime(self.first_month.year, self.first_month.month, 1, tzinfo=UTC)

    @property
    def read_to(self) -> datetime:
        return datetime.combine(_next_month(self.last_month), datetime.min.time(), UTC)

    @property
    def estimated_bars(self) -> int:
        return int((self.stop_at - self.start_at) / timedelta(hours=TIMEFRAMES_V1[self.timeframe]))

    def payload(self) -> dict[str, Any]:
        return {"symbol": self.symbol, "timeframe": self.timeframe, "start": self.start_at.isoformat(), "stop": self.stop_at.isoformat(),
                "first_month": self.first_month.isoformat(), "last_month": self.last_month.isoformat(), "identity": self.identity}


def recorded_from_v1(payload: Mapping[str, Any]) -> RecordedV1:
    """A dataset as it was stored with its campaign; nothing is read."""
    return RecordedV1(payload["symbol"], payload["timeframe"], datetime.fromisoformat(payload["start"]), datetime.fromisoformat(payload["stop"]),
                      date.fromisoformat(payload["first_month"]), date.fromisoformat(payload["last_month"]), payload["identity"])


def _next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def _month_of(at: datetime) -> date:
    return at.date().replace(day=1)


def identify_v1(history: HistoryV1, symbol: str, timeframe: str, start_at: datetime, stop_at: datetime, *, warm_up: int,
                settle: int) -> RecordedV1:
    """Check one declared window and name its files, in the order of the module docstring. ``warm_up`` is the number of
    candles the rules need before the window; ``settle`` times as many are read where they are stored."""
    if symbol not in SYMBOLS_V1:
        raise DataRefused("market_not_available")
    if timeframe not in TIMEFRAMES_V1:
        raise DataRefused("timeframe_unknown")
    if stop_at > PROTECTED_FROM_V1:
        raise DataRefused("window_reaches_a_protected_period")
    if not _EARLIEST <= start_at < stop_at:
        raise DataRefused("window_outside_the_history")
    candle = timedelta(hours=TIMEFRAMES_V1[timeframe])
    needed_from = _month_of(start_at - candle * warm_up)
    # A spare month before the candles the rules need covers hours that are missing.
    warm_from = _month_of(datetime.combine(_month_of(start_at - candle * warm_up * settle), datetime.min.time(), UTC) - _DAY)
    first, last = _month_of(start_at), _month_of(stop_at - timedelta(microseconds=1))
    if not history.synthetic:
        _refuse_reserved(history.registry(), symbol, datetime.combine(warm_from, datetime.min.time(), UTC),
                         datetime.combine(_next_month(last), datetime.min.time(), UTC))
    if not history.root.is_dir():
        raise DataRefused("history_not_connected")
    stored = set(stored_months_v1(history.root, symbol))
    month = first
    while month <= last:
        if month not in stored:
            raise DataRefused("month_not_stored")
        month = _next_month(month)
    while first > warm_from and (before := _month_of(datetime.combine(first, datetime.min.time(), UTC) - _DAY)) in stored:
        first = before
    if first > needed_from:
        raise DataRefused("window_without_warm_up")
    identity = identity_hash_v1({"source": HISTORY_VERSION_V1, "recorded": RECORDED_VERSION_V1, "symbol": symbol, "timeframe": timeframe,
                                 "files": _identity_of_files(history.root, symbol, first, last)})
    return RecordedV1(symbol, timeframe, start_at, stop_at, first, last, identity)


def _refuse_reserved(registry: ResearchRegistryV1, symbol: str, start: datetime, stop: datetime) -> None:
    try:
        standing = registry.standing(symbol, start, stop)
    except RegistryError as error:
        raise DataRefused(error.code) from error
    if standing.standing == "RESERVED":
        raise DataRefused("window_reaches_a_protected_period")


def _identity_of_files(root: Path, symbol: str, first: date, last: date) -> str:
    try:
        return files_identity_v1(root, symbol, first, last)
    except BacktestRefused as refused:
        raise DataRefused(refused.code) from refused


def load_v1(history: HistoryV1, data: RecordedV1, *, warm_up: int, most_bars: int) -> tuple[BarSeriesV1, int, int, FundingSeriesV1, int, int]:
    """Parse the prices of one declared dataset: ``(bars, start, stop, funding, missing_hours, incomplete_bars)``.

    The files must still be the declared ones, before and after they are read, and the time read must still not be reserved:
    a reservation made after a campaign was declared protects it too. The candles must reach both ends of the window."""
    if not history.synthetic:
        _refuse_reserved(history.registry(), data.symbol, data.read_from, data.read_to)
    if _identity_now(history, data) != data.identity:
        raise DataRefused("files_changed_since_the_declaration")
    try:
        found = market_history_v1(history.root, data.symbol, data.first_month, data.last_month, timeframe=data.timeframe)
        bars = with_funding_v1(found.bars, found.funding)
    except (BinanceHistoryError, FundingSeriesError, RuleStrategyEngineError) as error:
        raise DataRefused(getattr(error, "code", None) or "files_refused") from error
    if _identity_now(history, data) != data.identity:
        raise DataRefused("files_changed_since_the_declaration")
    if bars.size > most_bars:
        raise DataRefused("too_many_candles")
    start, stop = bisect_left(bars.open_at, data.start_at), bisect_right(bars.close_at, data.stop_at)
    if start < warm_up:
        raise DataRefused("window_without_warm_up")
    if stop - start < 2:
        raise DataRefused("window_outside_the_history")
    candle = timedelta(hours=TIMEFRAMES_V1[data.timeframe])
    # At the end of the stored history the last candle is left out, because the payment after it is in the next file.
    if bars.open_at[start] - data.start_at >= candle or data.stop_at - bars.close_at[stop - 1] > candle:
        raise DataRefused("window_not_covered")
    return bars, start, stop, found.funding, found.missing_hours, found.incomplete_bars


def _identity_now(history: HistoryV1, data: RecordedV1) -> str:
    return identity_hash_v1({"source": HISTORY_VERSION_V1, "recorded": RECORDED_VERSION_V1, "symbol": data.symbol, "timeframe": data.timeframe,
                             "files": _identity_of_files(history.root, data.symbol, data.first_month, data.last_month)})


def standings_v1(history: HistoryV1, datasets: list[RecordedV1]) -> list[dict[str, Any]]:
    """How the register knows the declared time of every market. Records nothing."""
    if history.synthetic:
        return []
    registry = history.registry()
    found: dict[tuple[str, datetime, datetime], StandingV1] = {}
    for data in datasets:
        found.setdefault((data.symbol, data.start_at, data.stop_at), registry.standing(data.symbol, data.start_at, data.stop_at))
    return [{"market": symbol, "start": start.isoformat(), "stop": stop.isoformat(), "standing": one.standing, "experiments": one.experiments}
            for (symbol, start, stop), one in sorted(found.items())]


def coverage_v1(root: Path | None) -> dict[str, Any]:
    """What a person can choose from: the stored months of every market, and where the protected time begins."""
    status = history_status_v1(root)
    return {**status, "timeframes": list(TIMEFRAMES_V1), "protected_from": PROTECTED_FROM_V1.isoformat()}


__all__ = [
    "PROTECTED_FROM_V1", "RECORDED_KIND_V1", "RECORDED_VERSION_V1", "DataRefused", "HistoryV1", "RecordedV1", "coverage_v1",
    "identify_v1", "load_v1", "recorded_from_v1", "standings_v1",
]
