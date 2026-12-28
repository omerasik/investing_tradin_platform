"""Discovery campaigns: search many hypotheses on one window, and let very few of them see the next one.

``RESEARCH_ONLY``. The outcome of a campaign is a report. ``CANDIDATE`` means "worth a person's review", nothing more:
no strategy is admitted, promoted, sized or traded from here, and no default gate exists -- every threshold is declared.

Order of events
---------------
1. *Declare.* :class:`CampaignV1` fixes hypotheses, windows, costs, seed and gates before the first result. Its hash is the
   identity of the campaign.
2. *Search.* Every hypothesis is searched over its parameter ranges, or over a random sample of them when there are more
   than the budget. All variants are evaluated completely and net of costs. Dropping weak ones halfway would be faster,
   but then nobody could say how many were tried.
3. *Judge the search.* The best variant of each hypothesis must beat what the best of the *whole* campaign reaches without
   an edge (``search_statistics_v1``), and pass the other gates below. Return that the market gave to everybody is removed.
4. *Open the validation window*, once, for the survivors only. If nothing survives, it stays closed and unspent.
5. *Keep everything.* Rejections stay in the ledger with their reasons and numbers, and lead to the next questions.

Asking again costs something
----------------------------
The ledger counts how often a window of a market was searched or opened. The k-th campaign on overlapping time gets the
level ``alpha / (k (k + 1))``, so that all campaigns ever run on it together stay below ``alpha``. The same campaign run
again is a replay: it returns the same report and spends nothing. The ledger recognises the market by the name the caller
gives, without regard to case and spaces, so the name must be the market, not the file.

Time that one campaign searched can never validate another: a person has seen what worked there, and no level corrects
for a rule that was chosen because of it. Windows that do not overlap each get the full ``alpha``. Many short windows
therefore give many chances, and every report states how many campaigns its market has seen.

What is not evidence
--------------------
* Income from holding. A negative holding cost would earn the result by assumption, so a campaign refuses it. Published
  funding is not an assumption and may earn money. What it gave to everybody who held the market is removed with the
  market's own return, so a strategy that only collects it does not pass as timing.
* A gate that cannot be calculated. It counts as failed, unless the gate was declared to let everything pass.
* A test too coarse for its level. With ``draws`` random draws no p-value is below ``1 / (draws + 1)``.

Interruption
------------
Work is cut into chunks that are stored as they finish. A chunk holds sums, never single results, so a million variants
need a few megabytes. A stopped campaign continues at the first missing chunk and ends with the same report.
"""

from __future__ import annotations

import io
import json
import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from math import ceil, isfinite, sqrt
from multiprocessing import get_context
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Protocol

import numpy as np

from .alpha_hypotheses_v1 import LIBRARY_VERSION_V1, HypothesisV1
from .funding_series_v1 import FundingSeriesV1
from .rule_strategy_engine_v1 import (
    ENGINE_VERSION_V1,
    EXIT_GAP,
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    bar_returns_v1,
    buy_and_hold_v1,
    check_funding_v1,
    measures_v1,
    run_rule_strategy_v1,
    yearly_returns_v1,
)
from .rule_strategy_kernel_v1 import (
    DEFAULT_BATCH_V1,
    KERNEL_VERSION_V1,
    KernelResultV1,
    RuleKernelV1,
    admissible_indices_v1,
)
from .rule_strategy_v1 import variant_hash_v1
from .search_statistics_v1 import (
    STATISTICS_VERSION_V1,
    TEST_BLOCKS_V1,
    MaxTestV1,
    WalkForwardV1,
    block_score_v1,
    expected_maximum_sharpe_v1,
    holm_v1,
    merge_blocks_v1,
    overfit_probability_v1,
    probabilistic_sharpe_v1,
    timing_sums_v1,
)
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

if TYPE_CHECKING:
    from .research_registry_v1 import ResearchRegistryV1

DISCOVERY_VERSION_V1: Final = "alpha-discovery-v1"
CHUNK_V1: Final = 8_192
_LINE_CELLS: Final = 100_000_000  # variants x bars of one kernel batch, a bound on memory
_SHUFFLED: Final = 2_000_000  # spaces up to this size are sampled from their admissible points
_OVERFIT_SAMPLE: Final = 512
_OVERFIT_GROUPS: Final = 16
_MOST_DRAWS: Final = 300_000  # of the validation test; 32 numbers each
_CAPITAL: Final = Decimal(1)

Array = np.ndarray


class AlphaDiscoveryError(ValueError):
    """The campaign cannot be run as declared."""


# ---------------------------------------------------------------------------
# Declaration
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GatesV1:
    """What a result must reach. None of these numbers has a default."""

    alpha: float  # chance of one false discovery over all campaigns on this window
    minimum_trades: int  # variants with fewer trades are not judged
    maximum_overfit: float  # highest probability of backtest overfitting
    minimum_neighbours: float  # part of the neighbouring parameter points that must also earn more than the market
    cost_stress: Decimal  # the result must stay positive with this multiple of all costs

    def __post_init__(self) -> None:
        if not 0 < self.alpha < 1 or self.minimum_trades < 2 or not 0 <= self.maximum_overfit <= 1:
            raise AlphaDiscoveryError("gate_out_of_range")
        if not 0 <= self.minimum_neighbours <= 1 or self.cost_stress < 1:
            raise AlphaDiscoveryError("gate_out_of_range")

    def payload(self) -> dict[str, Any]:
        return {"alpha": repr(self.alpha), "minimum_trades": self.minimum_trades, "maximum_overfit": repr(self.maximum_overfit),
                "minimum_neighbours": repr(self.minimum_neighbours), "cost_stress": str(self.cost_stress)}


@dataclass(frozen=True, slots=True)
class CampaignV1:
    """``[search_start, search_stop)`` and ``[validation_start, validation_stop)`` are bar positions."""

    market: str
    synthetic: bool
    bars_hash: str
    hypotheses: tuple[HypothesisV1, ...]
    costs: CostAssumptionsV1
    gates: GatesV1
    search_start: int
    search_stop: int
    validation_start: int
    validation_stop: int
    variants_per_hypothesis: int
    seed: int
    draws: int
    folds: int
    incomplete_bars: int  # bars whose own data has holes, as the source reports them
    funding_hash: str | None = None  # published funding, in place of a flat holding cost

    def payload(self) -> dict[str, Any]:
        funding = {} if self.funding_hash is None else {"funding": self.funding_hash}  # older campaigns keep their identity
        return {
            "versions": [DISCOVERY_VERSION_V1, KERNEL_VERSION_V1, ENGINE_VERSION_V1, STATISTICS_VERSION_V1, LIBRARY_VERSION_V1],
            "market": self.market, "synthetic": self.synthetic, "bars": self.bars_hash,
            "hypotheses": [[item.key, item.strategy.content_hash] for item in self.hypotheses],
            "costs": self.costs.payload(), "gates": self.gates.payload(),
            "search": [self.search_start, self.search_stop], "validation": [self.validation_start, self.validation_stop],
            "variants_per_hypothesis": self.variants_per_hypothesis, "seed": self.seed, "draws": self.draws,
            "folds": self.folds, "chunk": CHUNK_V1, "incomplete_bars": self.incomplete_bars, **funding,
        }

    @property
    def campaign_hash(self) -> str:
        return identity_hash_v1(self.payload())


def bars_hash_v1(bars: BarSeriesV1) -> str:
    digest = sha256()
    for at, *values in zip(bars.open_at, bars.open, bars.high, bars.low, bars.close, bars.volume, strict=True):
        digest.update(f"{at.isoformat()}|{'|'.join(format(v.normalize(), 'f') for v in values)}\n".encode())
    return digest.hexdigest()


def warm_up_v1(hypotheses: Sequence[HypothesisV1]) -> int:
    """Bars before the first one on which every variant of every hypothesis has all its features."""
    longest = 1
    for item in hypotheses:
        document = item.strategy.document
        for use in document["features"].values():
            for name, length in use.items():
                if name != "kind":
                    values = document["parameters"][length[1:]]["values"] if str(length).startswith("$") else [length]
                    longest = max(longest, *(int(value) for value in values))
    return longest + 1


def _check(bars: BarSeriesV1, campaign: CampaignV1, funding: FundingSeriesV1 | None) -> None:
    if campaign.bars_hash != bars_hash_v1(bars):
        raise AlphaDiscoveryError("bars_are_not_the_declared_ones")
    if campaign.funding_hash != (None if funding is None else funding.content_hash):
        raise AlphaDiscoveryError("funding_is_not_the_declared_one")
    if not campaign.market.strip() or not campaign.hypotheses or campaign.variants_per_hypothesis < 1:
        raise AlphaDiscoveryError("campaign_incomplete")
    if min(campaign.costs.long_carry_percent_per_year, campaign.costs.short_carry_percent_per_year) < 0:
        raise AlphaDiscoveryError("holding_income_is_not_evidence")
    if len({item.key for item in campaign.hypotheses}) != len(campaign.hypotheses):
        raise AlphaDiscoveryError("hypothesis_listed_twice")
    if not (0 < campaign.search_start < campaign.search_stop <= campaign.validation_start
            < campaign.validation_stop <= bars.size):
        raise AlphaDiscoveryError("windows_overlap_or_leave_the_bars")
    if min(campaign.search_stop - campaign.search_start, campaign.validation_stop - campaign.validation_start) < 4 * TEST_BLOCKS_V1:
        raise AlphaDiscoveryError("window_too_short_for_the_test")
    if bars.close_at[campaign.validation_stop - 1] > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise AlphaDiscoveryError("window_reaches_into_the_untouched_holdout")
    if funding is not None:
        if funding.at[-1] > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
            raise AlphaDiscoveryError("funding_reaches_into_the_untouched_holdout")
        check_funding_v1(bars, campaign.costs, funding, campaign.search_start, campaign.validation_stop)


def variant_indices_v1(campaign: CampaignV1, hypothesis: HypothesisV1) -> Array:
    """The admissible points that this campaign evaluates, in random order. A part of them is a random sample.

    Very large spaces are sampled before the inadmissible points are left out, so fewer than the budget may remain.
    """
    size = hypothesis.strategy.cardinality
    seed = int.from_bytes(sha256(f"{campaign.seed}|{hypothesis.strategy.content_hash}".encode()).digest()[:8], "big")
    rng = np.random.default_rng(seed)
    budget = campaign.variants_per_hypothesis
    picked: Array = rng.permutation(size) if size <= max(budget, _SHUFFLED) else rng.choice(size, budget, replace=False)
    return admissible_indices_v1(hypothesis.strategy, picked.astype(np.int64))[:budget]


# ---------------------------------------------------------------------------
# Work
# ---------------------------------------------------------------------------

_CHUNK_FIELDS: Final = ("maxima", "wf_score", "wf_index", "wf_blocks", "best", "sample_sums", "sample_squares", "counts",
                        "sharpe_moments")


def market_mean_v1(kernel: RuleKernelV1, costs: CostAssumptionsV1, funding: FundingSeriesV1 | None, start: int, stop: int) -> float:
    """What holding the market gave per bar, from the first open to the last close: its move, less the funding."""
    close, opened = kernel.fields["close"], kernel.fields["open"]
    before = np.where(kernel.first[start:stop], opened[start:stop], np.roll(close, 1)[start:stop])
    before[0] = opened[start]
    given = float(np.mean(close[start:stop] / before - 1.0))
    if funding is not None:
        lines = kernel.funding_lines(funding, costs, start, stop)
        given -= float(np.mean((lines[0] + lines[1])[start:stop] / before))
    return given


def market_moves_v1(kernel: RuleKernelV1, costs: CostAssumptionsV1, funding: FundingSeriesV1 | None, start: int, stop: int) -> np.ndarray:
    """What holding the market gave in each bar of ``[start, stop)``, its move less the funding; their mean is ``market_mean_v1``."""
    close, opened = kernel.fields["close"], kernel.fields["open"]
    before = np.where(kernel.first[start:stop], opened[start:stop], np.roll(close, 1)[start:stop])
    before[0] = opened[start]
    moves = close[start:stop] / before - 1.0
    if funding is not None:
        lines = kernel.funding_lines(funding, costs, start, stop)
        moves = moves - (lines[0] + lines[1])[start:stop] / before
    return np.asarray(moves)


class _Searcher:
    """One process's view of a campaign: the kernel with its feature lines, and the bootstrap draws."""

    def __init__(self, bars: BarSeriesV1, campaign: CampaignV1, funding: FundingSeriesV1 | None = None) -> None:
        self.campaign, self.kernel, self.funding = campaign, RuleKernelV1(bars), funding
        self.test = MaxTestV1(seed=campaign.seed, draws=campaign.draws)
        self.batch = max(64, min(DEFAULT_BATCH_V1, _LINE_CELLS // bars.size))
        self._indices: dict[int, Array] = {}

    def market_mean(self, start: int, stop: int) -> float:
        return market_mean_v1(self.kernel, self.campaign.costs, self.funding, start, stop)

    def evaluate(self, position: int, indices: Array, start: int, stop: int, costs: CostAssumptionsV1) -> KernelResultV1:
        return self.kernel.evaluate_points(self.campaign.hypotheses[position].strategy, indices, costs, start=start, stop=stop,
                                           blocks=TEST_BLOCKS_V1, batch=self.batch, funding=self.funding)

    def timing(self, result: KernelResultV1, start: int, stop: int) -> Array:
        return timing_sums_v1(result.block_sums, result.block_exposure, self.market_mean(start, stop))

    def indices(self, position: int) -> Array:
        if position not in self._indices:
            self._indices = {position: variant_indices_v1(self.campaign, self.campaign.hypotheses[position])}
        return self._indices[position]

    def chunk(self, position: int, number: int) -> bytes:
        c = self.campaign
        indices = self.indices(position)[number * CHUNK_V1:(number + 1) * CHUNK_V1]
        if indices.size == 0:  # chunks are planned before the inadmissible points are known
            return _pack({
                "maxima": np.full(c.draws, -np.inf), "best": np.array([-np.inf, -1.0]), "counts": np.zeros(3, dtype=np.int64),
                "sharpe_moments": np.zeros(2), "sample_sums": np.zeros((TEST_BLOCKS_V1, 0)), "sample_squares": np.zeros((TEST_BLOCKS_V1, 0)),
                **_walk_arrays(WalkForwardV1.empty(blocks=TEST_BLOCKS_V1, folds=c.folds))})
        result = self.evaluate(position, indices, c.search_start, c.search_stop, c.costs)
        fit = (result.trades >= c.gates.minimum_trades) & ~result.ruined
        sums, kept = self.timing(result, c.search_start, c.search_stop)[:, fit], indices[fit]
        walk = WalkForwardV1.empty(blocks=TEST_BLOCKS_V1, folds=c.folds)
        walk.add(sums, kept)
        best: Array = np.array([-np.inf, -1.0])
        if kept.size:
            scores = block_score_v1(sums)
            at = np.lexsort((kept, -scores))[0]
            best = np.array([scores[at], float(kept[at])])
        sample = slice(0, _OVERFIT_SAMPLE if number == 0 else 0)
        # The squares are those of the whole return. Without the market's average move they differ by less than 1 in 1,000.
        sharpe = result.mean[fit] / np.where(result.deviation[fit] > 0, result.deviation[fit], np.inf)
        return _pack({
            "maxima": self.test.maxima(sums), **_walk_arrays(walk), "best": best, "sample_sums": sums[:, sample], "sample_squares": result.block_squares[:, fit][:, sample],
            "counts": np.array([indices.size, kept.size, int((result.net_return[fit] > 0).sum())]),
            "sharpe_moments": np.array([sharpe.sum(), (sharpe ** 2).sum()]),
        })


def _walk_arrays(walk: WalkForwardV1) -> dict[str, Array]:
    return {"wf_score": walk.score, "wf_index": walk.index, "wf_blocks": walk.result_blocks}


def _pack(arrays: Mapping[str, Array]) -> bytes:
    buffer = io.BytesIO()
    np.savez_compressed(buffer, **{name: arrays[name] for name in _CHUNK_FIELDS})  # type: ignore[arg-type]
    return buffer.getvalue()


_WORKER: _Searcher | None = None


def _start_worker(bars: BarSeriesV1, campaign: CampaignV1, funding: FundingSeriesV1 | None) -> None:
    global _WORKER
    _WORKER = _Searcher(bars, campaign, funding)


def _work(task: tuple[int, int]) -> tuple[int, int, bytes]:
    assert _WORKER is not None  # nosec B101 - set by the pool's initializer
    return (*task, _WORKER.chunk(*task))


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WindowUseV1:
    ordinal: int  # how many campaigns, this one included, have used overlapping time of the market in any role
    campaigns: int  # how many campaigns, this one included, the market has seen at all
    searched: bool  # another campaign has searched overlapping time


def _market_key(name: str) -> str:
    return " ".join(name.split()).casefold()


class LedgerEntryV1(Protocol):
    """What the ledger needs to know about whoever looks at a market."""

    @property
    def market(self) -> str: ...
    @property
    def campaign_hash(self) -> str: ...
    def payload(self) -> dict[str, Any]: ...


class DiscoveryLedgerV1:
    """Every campaign, its finished chunks, its report, and every opening of a window. Nothing is ever deleted.

    With a ``registry`` (``research_registry_v1``) every window is also counted against the uses of every other engine there,
    and recorded there before it is opened: the stricter of both counts holds. Time that is kept back is then never opened, and
    time whose history the register does not know is never opened for a validation; a search may learn there, its count of
    earlier uses being a lower bound.
    """

    def __init__(self, path: Path, *, registry: ResearchRegistryV1 | None = None, kind: str = "alpha-discovery-v1") -> None:
        self.path, self.registry, self.kind = path, registry, kind
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS campaign (
                    campaign_hash TEXT PRIMARY KEY, document TEXT NOT NULL, declared_at TEXT NOT NULL, report TEXT);
                CREATE TABLE IF NOT EXISTS chunk (
                    campaign_hash TEXT NOT NULL REFERENCES campaign(campaign_hash), hypothesis TEXT NOT NULL,
                    number INTEGER NOT NULL, payload BLOB NOT NULL, PRIMARY KEY (campaign_hash, hypothesis, number));
                CREATE TABLE IF NOT EXISTS opening (
                    campaign_hash TEXT NOT NULL REFERENCES campaign(campaign_hash), role TEXT NOT NULL,
                    market TEXT NOT NULL, start_at TEXT NOT NULL, stop_at TEXT NOT NULL, ordinal INTEGER NOT NULL,
                    campaigns INTEGER NOT NULL, opened_at TEXT NOT NULL, PRIMARY KEY (campaign_hash, role));
            """)
        if registry is not None:
            self._copy_openings()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=60, isolation_level=None)

    def declare(self, campaign: LedgerEntryV1, now: datetime) -> None:
        with closing(self._connect()) as db:
            db.execute("INSERT OR IGNORE INTO campaign (campaign_hash, document, declared_at) VALUES (?, ?, ?)",
                       (campaign.campaign_hash, json.dumps(campaign.payload(), sort_keys=True), now.isoformat()))

    def report(self, campaign: LedgerEntryV1) -> dict[str, Any] | None:
        """The report of a finished campaign."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT report FROM campaign WHERE campaign_hash = ?", (campaign.campaign_hash,)).fetchone()
        report: dict[str, Any] | None = None if row is None or row[0] is None else json.loads(row[0])
        return report

    def use_of_window(self, campaign: LedgerEntryV1, role: str, start_at: datetime, stop_at: datetime) -> WindowUseV1:
        """What opening this window would mean now, or meant when this campaign opened it. Records nothing."""
        with closing(self._connect()) as db:
            return self._shared(self._use(db, campaign, role, start_at, stop_at), campaign, role, start_at, stop_at, None,
                                self._others(db, campaign, start_at, stop_at))

    def _shared(self, use: WindowUseV1, campaign: LedgerEntryV1, role: str, start_at: datetime, stop_at: datetime, now: datetime | None,
                ledger_others: Iterable[str] = ()) -> WindowUseV1:
        if self.registry is None:
            return use
        from .research_registry_v1 import RegistryError, UseV1

        shared = UseV1(campaign.campaign_hash, self.kind, campaign.market, start_at, stop_at, "SEARCHED" if role == "SEARCH" else "EVALUATED")
        found = self.registry.recorded(shared) or self.registry.standing(shared.instrument, start_at, stop_at, experiment=shared.experiment)
        if found.standing == "RESERVED":
            raise AlphaDiscoveryError("window_is_reserved")
        if found.standing == "UNKNOWN" and role != "SEARCH":  # a search claims nothing by itself; a validation would claim independence
            raise AlphaDiscoveryError("window_history_unknown")
        if now is not None:
            try:  # a validation is checked again where it is recorded: another process may have searched this time meanwhile
                found = self.registry.record(shared, now=now, independent=role != "SEARCH")
            except RegistryError as error:
                raise AlphaDiscoveryError({"time_was_searched": "window_searched", "time_history_unknown": "window_history_unknown",
                                           "time_is_reserved": "window_is_reserved"}.get(error.code, error.code)) from error
        # Every experiment counts once, whether the ledger or the register (or both) knows it.
        others = {str(one["experiment"]) for one in found.uses} | set(ledger_others)
        return WindowUseV1(max(use.ordinal, len(others) + 1), use.campaigns, use.searched or found.standing == "SEARCHED")

    @staticmethod
    def _others(db: sqlite3.Connection, campaign: LedgerEntryV1, start_at: datetime, stop_at: datetime) -> set[str]:
        return {str(key) for (key,) in db.execute(
            "SELECT DISTINCT campaign_hash FROM opening WHERE market = ? AND campaign_hash <> ? AND start_at < ? AND stop_at > ?",
            (_market_key(campaign.market), campaign.campaign_hash, stop_at.isoformat(), start_at.isoformat()))}

    def _copy_openings(self) -> None:
        """Openings this ledger holds from before it had a register are written into the register, so other engines see them."""
        from .research_registry_v1 import UseV1

        assert self.registry is not None  # nosec B101 - called only with a register
        with closing(self._connect()) as db:
            rows = db.execute("SELECT o.campaign_hash, o.role, o.start_at, o.stop_at, o.opened_at, c.document FROM opening o "
                              "JOIN campaign c ON c.campaign_hash = o.campaign_hash ORDER BY o.opened_at, o.campaign_hash, o.role").fetchall()
        for key, role, first, last, opened, document in rows:
            start, stop, at = (datetime.fromisoformat(value) for value in (first, last, opened))
            if start.tzinfo is None or stop.tzinfo is None:
                raise AlphaDiscoveryError("ledger_time_without_zone")
            market = json.loads(document).get("market")
            if not isinstance(market, str):
                raise AlphaDiscoveryError("ledger_market_unknown")
            self.registry.record(UseV1(str(key), self.kind, market, start, stop, "SEARCHED" if role == "SEARCH" else "EVALUATED",
                                       note="copied from a ledger"), now=at if at.tzinfo else start)

    @staticmethod
    def _use(db: sqlite3.Connection, campaign: LedgerEntryV1, role: str, start_at: datetime, stop_at: datetime) -> WindowUseV1:
        market, own = _market_key(campaign.market), campaign.campaign_hash
        others = db.execute("SELECT campaign_hash, role FROM opening WHERE market = ? AND campaign_hash <> ? AND start_at < ? AND stop_at > ?",
                            (market, own, stop_at.isoformat(), start_at.isoformat())).fetchall()
        searched = any(used == "SEARCH" for _, used in others)
        row = db.execute("SELECT ordinal, campaigns FROM opening WHERE campaign_hash = ? AND role = ?", (own, role)).fetchone()
        if row is not None:
            return WindowUseV1(int(row[0]), int(row[1]), searched)
        seen = db.execute("SELECT COUNT(DISTINCT campaign_hash) FROM opening WHERE market = ? AND campaign_hash <> ?", (market, own)).fetchone()[0]
        return WindowUseV1(len({key for key, _ in others}) + 1, int(seen) + 1, searched)

    def open_window(self, campaign: LedgerEntryV1, role: str, start_at: datetime, stop_at: datetime, now: datetime) -> WindowUseV1:
        """Record that this campaign looks at the window. Opening it again changes nothing."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                use = self._shared(self._use(db, campaign, role, start_at, stop_at), campaign, role, start_at, stop_at, now,
                                   self._others(db, campaign, start_at, stop_at))
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("INSERT OR IGNORE INTO opening (campaign_hash, role, market, start_at, stop_at, ordinal, campaigns, opened_at) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (campaign.campaign_hash, role, _market_key(campaign.market), start_at.isoformat(), stop_at.isoformat(),
                        use.ordinal, use.campaigns, now.isoformat()))
            db.execute("COMMIT")
            return use

    def finished_chunks(self, campaign: LedgerEntryV1) -> set[tuple[str, int]]:
        with closing(self._connect()) as db:
            return {(str(key), int(number)) for key, number in db.execute(
                "SELECT hypothesis, number FROM chunk WHERE campaign_hash = ?", (campaign.campaign_hash,))}

    def add_chunk(self, campaign: LedgerEntryV1, hypothesis: str, number: int, payload: bytes) -> None:
        with closing(self._connect()) as db:
            db.execute("INSERT OR IGNORE INTO chunk (campaign_hash, hypothesis, number, payload) VALUES (?, ?, ?, ?)",
                       (campaign.campaign_hash, hypothesis, number, payload))

    def chunks(self, campaign: LedgerEntryV1, hypothesis: str) -> Iterator[dict[str, Array]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT payload FROM chunk WHERE campaign_hash = ? AND hypothesis = ? ORDER BY number",
                              (campaign.campaign_hash, hypothesis)).fetchall()
        for (payload,) in rows:
            with np.load(io.BytesIO(payload), allow_pickle=False) as stored:
                yield {name: stored[name] for name in _CHUNK_FIELDS}

    def finish(self, campaign: LedgerEntryV1, report: Mapping[str, Any]) -> None:
        with closing(self._connect()) as db:
            db.execute("UPDATE campaign SET report = ? WHERE campaign_hash = ? AND report IS NULL",
                       (json.dumps(report, sort_keys=True), campaign.campaign_hash))

    def reports(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT report FROM campaign WHERE report IS NOT NULL ORDER BY declared_at, campaign_hash")]


def level_v1(alpha: float, ordinal: int) -> float:
    """What the ``ordinal``-th use of a window may spend; the sum over all uses is ``alpha``."""
    return alpha / (ordinal * (ordinal + 1))


# ---------------------------------------------------------------------------
# The campaign
# ---------------------------------------------------------------------------


def run_campaign_v1(bars: BarSeriesV1, campaign: CampaignV1, ledger: DiscoveryLedgerV1, *, now: datetime, workers: int = 1,
                    stop_after_chunks: int | None = None, funding: FundingSeriesV1 | None = None) -> dict[str, Any] | None:
    """Run or continue a campaign. ``None`` means that ``stop_after_chunks`` ended it before the search was complete."""
    _check(bars, campaign, funding)
    search = (bars.open_at[campaign.search_start], bars.close_at[campaign.search_stop - 1])
    known = ledger.report(campaign)
    if known is not None:
        return known
    if ledger.use_of_window(campaign, "VALIDATION", bars.open_at[campaign.validation_start],
                            bars.close_at[campaign.validation_stop - 1]).searched:
        raise AlphaDiscoveryError("validation_window_was_searched_by_another_campaign")
    if 1 / (campaign.draws + 1) > level_v1(campaign.gates.alpha, ledger.use_of_window(campaign, "SEARCH", *search).ordinal):
        raise AlphaDiscoveryError("too_few_draws_for_the_level_of_this_window")
    ledger.declare(campaign, now)
    use = ledger.open_window(campaign, "SEARCH", *search, now)
    done = ledger.finished_chunks(campaign)
    tasks = []
    for position, item in enumerate(campaign.hypotheses):
        chunks = -(-min(item.strategy.cardinality, campaign.variants_per_hypothesis) // CHUNK_V1)
        tasks += [(position, number) for number in range(chunks) if (item.key, number) not in done]
    complete = stop_after_chunks is None or len(tasks) <= stop_after_chunks
    tasks = tasks if complete else tasks[:stop_after_chunks]
    searcher = _Searcher(bars, campaign, funding)
    if workers <= 1 or len(tasks) < 2:
        for position, number in tasks:
            ledger.add_chunk(campaign, campaign.hypotheses[position].key, number, searcher.chunk(position, number))
    else:
        # Spawned, not forked: the caller may have threads, and Windows has nothing else.
        with ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_start_worker, initargs=(bars, campaign, funding)) as pool:
            for position, number, payload in pool.map(_work, tasks):
                ledger.add_chunk(campaign, campaign.hypotheses[position].key, number, payload)
    if not complete:
        return None
    report = _judge(bars, campaign, ledger, searcher, use, now)
    ledger.finish(campaign, report)
    return report


def _judge(bars: BarSeriesV1, campaign: CampaignV1, ledger: DiscoveryLedgerV1, searcher: _Searcher, use: WindowUseV1,
           now: datetime) -> dict[str, Any]:
    gates, start, stop = campaign.gates, campaign.search_start, campaign.search_stop
    maxima: Array = np.full(campaign.draws, -np.inf)
    moments = np.zeros(2)
    tried = judged = 0
    merged = []
    for item in campaign.hypotheses:
        walk = WalkForwardV1.empty(blocks=TEST_BLOCKS_V1, folds=campaign.folds)
        counts: Array = np.zeros(3, dtype=np.int64)
        best, samples = (-np.inf, -1), []
        for chunk in ledger.chunks(campaign, item.key):
            maxima = np.maximum(maxima, chunk["maxima"])
            moments += chunk["sharpe_moments"]
            counts += chunk["counts"]
            walk.merge(WalkForwardV1(walk.folds, walk.first, walk.size, chunk["wf_score"], chunk["wf_index"],
                                     chunk["wf_blocks"].sum(axis=1), chunk["wf_blocks"]))
            score, index = float(chunk["best"][0]), int(chunk["best"][1])
            if index >= 0 and (score > best[0] or (score == best[0] and index < best[1])):
                best = (score, index)
            if chunk["sample_sums"].shape[1]:
                samples.append((chunk["sample_sums"], chunk["sample_squares"]))
        tried, judged = tried + int(counts[0]), judged + int(counts[1])
        merged.append((item, best, counts, walk, samples))

    level = level_v1(gates.alpha, use.ordinal)
    ceiling = None
    if judged > 1:
        average = float(moments[0]) / judged
        ceiling = expected_maximum_sharpe_v1(average, sqrt(max(0.0, float(moments[1]) / judged - average ** 2)), judged)
    results = [_judge_one(campaign, searcher, position, *entry, maxima, level, ceiling) for position, entry in enumerate(merged)]
    survivors = [result for result in results if not result["reasons"]]
    validation: dict[str, Any] = {"opened": False}
    if survivors:
        validation = _validate(bars, campaign, ledger, searcher, survivors, now)
    for result in results:
        result["verdict"] = "REJECTED" if result["reasons"] else "CANDIDATE"
        result["next"] = _next_questions(campaign, result)
    results.sort(key=lambda result: (result["verdict"] != "CANDIDATE", result.get("p_search", 1.0), result["hypothesis"]))
    report: dict[str, Any] = {
        "schema": DISCOVERY_VERSION_V1, "campaign_hash": campaign.campaign_hash, "authority": "RESEARCH_ONLY", "promotable": False,
        "market": campaign.market, "data": "SYNTHETIC" if campaign.synthetic else "RECORDED", "declaration": campaign.payload(),
        "bars": bars.size, "incomplete_bars": campaign.incomplete_bars,
        "search": {"from": bars.open_at[start].isoformat(), "to": bars.close_at[stop - 1].isoformat(), "bars": stop - start,
                   "holes": _holes(bars, start, stop), "use_of_this_window": use.ordinal, "campaigns_on_this_market": use.campaigns,
                   "level": level, "variants_tried": tried, "variants_judged": judged,
                   "smallest_p": min((result.get("p_search", 1.0) for result in results), default=1.0)},
        "validation": validation,
        "candidates": sum(result["verdict"] == "CANDIDATE" for result in results), "results": results,
    }
    report["content_hash"] = sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    return report


def _judge_one(campaign: CampaignV1, searcher: _Searcher, position: int, item: HypothesisV1, best: tuple[float, int], counts: Array,
               walk: WalkForwardV1, samples: list[tuple[Array, Array]], maxima: Array, level: float,
               ceiling: float | None) -> dict[str, Any]:
    gates, start, stop = campaign.gates, campaign.search_start, campaign.search_stop
    out: dict[str, Any] = {
        "hypothesis": item.key, "reason_to_expect_it": item.reason, "strategy_hash": item.strategy.content_hash,
        "variants_tried": int(counts[0]), "variants_judged": int(counts[1]), "variants_with_a_profit": int(counts[2]),
        "reasons": [],
    }
    reasons: list[str] = out["reasons"]
    if best[1] < 0:
        reasons.append("TOO_FEW_TRADES")
        return out
    index = np.array([best[1]])
    p = float(searcher.test.p_values(np.array([best[0]]), maxima)[0])
    point = item.strategy.point_at(best[1])
    result = searcher.evaluate(position, index, start, stop, campaign.costs)
    sharpe = float(result.mean[0] / result.deviation[0])
    out.update(
        parameters=point, variant_hash=variant_hash_v1(item.strategy.content_hash, point), score=round(best[0], 6), p_search=round(p, 6),
        net_return=_number(result.net_return[0]), above_the_market=_number(searcher.timing(result, start, stop).sum()),
        max_drawdown=_number(result.max_drawdown[0]), sharpe=_number(result.sharpe[0]), trades=int(result.trades[0]),
        trading_cost=_number(result.trading_cost[0]), walk_forward=_number(walk.result.sum()),
        deflated_sharpe=None if ceiling is None else _number(probabilistic_sharpe_v1(
            sharpe, ceiling, skewness=float(result.skewness[0]), kurtosis=float(result.kurtosis[0]), bars=stop - start)),
        at_the_edge=_edges(item, point))
    if p > level:
        reasons.append("NOT_BETTER_THAN_LUCK")
    if result.net_return[0] <= 0:
        reasons.append("NO_PROFIT_AFTER_COSTS")
    if walk.result.sum() <= 0:
        reasons.append("FAILS_WALKING_FORWARD")
    if reasons:
        return out  # the checks below cost time and cannot rescue it
    stressed = scaled_costs_v1(campaign.costs, gates.cost_stress)
    if float(searcher.evaluate(position, index, start, stop, stressed).net_return[0]) <= 0:
        reasons.append("FAILS_WITH_HIGHER_COSTS")
    near = neighbours_v1(item, best[1])
    if near.size:
        around = searcher.timing(searcher.evaluate(position, near, start, stop, campaign.costs), start, stop).sum(axis=0)
        out["neighbours_above_the_market"] = _number((around > 0).mean())
        if (around > 0).mean() < gates.minimum_neighbours:
            reasons.append("NEIGHBOURS_FAIL")
    elif gates.minimum_neighbours > 0:
        reasons.append("NEIGHBOURS_NOT_TESTABLE")
    sums, squares = (np.concatenate([sample[part] for sample in samples], axis=1) for part in (0, 1))
    overfit = overfit_probability_v1(merge_blocks_v1(sums, _OVERFIT_GROUPS), merge_blocks_v1(squares, _OVERFIT_GROUPS),
                                     merge_blocks_v1(result.block_bars, _OVERFIT_GROUPS))
    out["overfit_probability"] = None if overfit is None else _number(overfit.probability)
    if overfit is None and gates.maximum_overfit < 1:
        reasons.append("OVERFITTING_NOT_TESTABLE")
    if overfit is not None and overfit.probability > gates.maximum_overfit:
        reasons.append("OVERFITTED")
    return out


def _validate(bars: BarSeriesV1, campaign: CampaignV1, ledger: DiscoveryLedgerV1, searcher: _Searcher,
              survivors: Sequence[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """The survivors once more in the exact engine: first the search window, then the window nobody has seen."""
    by_key = {item.key: (position, item) for position, item in enumerate(campaign.hypotheses)}
    lines: dict[Any, Any] = {}
    ready = []
    for result in survivors:
        variant = by_key[result["hypothesis"]][1].strategy.resolve(result["parameters"])
        exact = run_rule_strategy_v1(bars, variant, campaign.costs, capital=_CAPITAL, start=campaign.search_start,
                                     stop=campaign.search_stop, lines=lines, funding=searcher.funding)
        net = measures_v1(exact)["net_return"]
        if net is None or abs(float(net) - result["net_return"]) > 1e-8 or len(exact.trades) != result["trades"]:
            result["reasons"].append("ENGINES_DISAGREE")
            continue
        result["ambiguous_bars"] = exact.ambiguous_bars
        result["exits_at_holes"] = sum(trade.exit_reason == EXIT_GAP for trade in exact.trades)
        ready.append((result, variant))
    if not ready:
        return {"opened": False}
    start, stop = campaign.validation_start, campaign.validation_stop
    window = (bars.open_at[start], bars.close_at[stop - 1])
    if ledger.use_of_window(campaign, "VALIDATION", *window).searched:  # since this campaign began
        for result, _ in ready:
            result["reasons"].append("VALIDATION_WINDOW_WAS_SEARCHED")
        return {"opened": False}
    use = ledger.open_window(campaign, "VALIDATION", *window, now)
    level = level_v1(campaign.gates.alpha, use.ordinal)
    # Enough draws that a clear effect can pass Holm's strictest step at this level.
    draws = min(_MOST_DRAWS, max(campaign.draws, ceil(10 * len(ready) / level)))
    market, test = searcher.market_mean(start, stop), MaxTestV1(seed=campaign.seed + 1, draws=draws)
    p_values = []
    for result, variant in ready:
        run = run_rule_strategy_v1(bars, variant, campaign.costs, capital=_CAPITAL, start=start, stop=stop, lines=lines,
                                   funding=searcher.funding)
        sums = exact_timing_v1(run, float(variant.fraction), market, stop - start)[:, None]
        p_values.append(float(test.p_values(block_score_v1(sums), test.maxima(sums))[0]))
        measures = measures_v1(run)
        result["validation"] = {
            **{name: _number(measures[name]) for name in ("net_return", "max_drawdown", "sharpe", "trading_cost", "win_rate")},
            "trades": measures["trades"], "above_the_market": _number(sums.sum()),
            "years": [[year, _number(value)] for year, value in yearly_returns_v1(run)]}
    for (result, _), adjusted in zip(ready, holm_v1(p_values), strict=True):
        result["validation"]["p_value"] = round(adjusted, 6)
        if result["validation"]["net_return"] <= 0:
            result["reasons"].append("VALIDATION_WITHOUT_PROFIT")
        if adjusted > level:
            result["reasons"].append("VALIDATION_NOT_BETTER_THAN_LUCK")
    passive = measures_v1(buy_and_hold_v1(bars, campaign.costs, capital=_CAPITAL, start=start, stop=stop, funding=searcher.funding))
    return {"opened": True, "from": bars.open_at[start].isoformat(), "to": bars.close_at[stop - 1].isoformat(), "bars": stop - start,
            "holes": _holes(bars, start, stop), "use_of_this_window": use.ordinal, "level": level, "draws": draws, "finalists": len(ready),
            "buy_and_hold": {name: _number(passive[name]) for name in ("net_return", "max_drawdown", "sharpe")}}


def _holes(bars: BarSeriesV1, start: int, stop: int) -> int:
    return sum(bars.run_start[i] == i for i in range(start + 1, stop))


def exact_timing_v1(run: RuleRunV1, fraction: float, market: float, bars: int) -> Array:
    """Block sums of an exact run without what its position earned from the market's average move."""
    returns, held = np.zeros(bars), np.zeros(bars)
    values = [float(value) for value in bar_returns_v1(run)] if not run.ruined else [-1.0]
    returns[:len(values)] = values
    held[:len(run.held)] = run.held
    owner: Array = (np.arange(bars) * TEST_BLOCKS_V1) // bars
    return np.asarray(np.bincount(owner, returns - market * fraction * held, minlength=TEST_BLOCKS_V1))


def neighbours_v1(item: HypothesisV1, index: int) -> Array:
    """The admissible points one step away in a single parameter."""
    space = item.strategy.space
    if space is None:
        return np.zeros(0, dtype=np.int64)
    point, found = space.point_at(index), []
    for domain in space.domains:
        at = domain.values.index(point[domain.name])
        for other in (at - 1, at + 1):
            if 0 <= other < len(domain.values):
                moved = {**point, domain.name: domain.values[other]}
                if item.strategy.admissible(moved):
                    found.append(space.index_of(moved))
    return np.array(sorted(found), dtype=np.int64)


def _edges(item: HypothesisV1, point: Mapping[str, str]) -> list[str]:
    domains = item.strategy.space.domains if item.strategy.space is not None else ()
    return [d.name for d in domains if len(d.values) > 2 and point[d.name] in (d.values[0], d.values[-1])]


def scaled_costs_v1(costs: CostAssumptionsV1, times: Decimal) -> CostAssumptionsV1:
    """All assumed costs, multiplied. Published funding is a record and stays as it is."""
    return CostAssumptionsV1(costs.fee_percent * times, costs.half_spread_percent * times, costs.slippage_percent * times,
                             costs.long_carry_percent_per_year * times, costs.short_carry_percent_per_year * times)


def _next_questions(campaign: CampaignV1, result: Mapping[str, Any]) -> list[str]:
    """What this outcome suggests to look at next. Each would be a new campaign, and would count as one."""
    reasons = set(result["reasons"])
    if not reasons:
        return ["REPEAT_ON_ANOTHER_MARKET", "OBSERVE_ON_NEW_DATA"]
    out = []
    if "TOO_FEW_TRADES" in reasons:
        out.append("NEEDS_MORE_DATA_OR_SHORTER_BARS")
    if "NO_PROFIT_AFTER_COSTS" in reasons and result["net_return"] + result["trading_cost"] > 0:
        out.append("PROFIT_LOST_TO_COSTS_TRY_LONGER_BARS")
    if result.get("p_search", 1.0) <= 3 * campaign.gates.alpha and result.get("at_the_edge"):
        out.append("BEST_VALUE_AT_THE_EDGE_WIDEN_THE_RANGE")
    if any(reason.startswith("VALIDATION") for reason in reasons):
        out.append("EFFECT_FADED_COMPARE_THE_PERIODS")
    return out


def _number(value: Any) -> float | None:
    if value is None or not isfinite(float(value)):
        return None
    return round(float(value), 10)


__all__ = [
    "CHUNK_V1",
    "DISCOVERY_VERSION_V1",
    "AlphaDiscoveryError",
    "CampaignV1",
    "DiscoveryLedgerV1",
    "GatesV1",
    "LedgerEntryV1",
    "WindowUseV1",
    "bars_hash_v1",
    "exact_timing_v1",
    "level_v1",
    "market_mean_v1",
    "market_moves_v1",
    "neighbours_v1",
    "run_campaign_v1",
    "scaled_costs_v1",
    "variant_indices_v1",
    "warm_up_v1",
]
