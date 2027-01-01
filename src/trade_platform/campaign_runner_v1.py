"""Run a large research campaign in the background (A-6.1): durable, bounded, resumable, with a result for every setting.

``RESEARCH_ONLY``. Every number here is a quick look of the fast kernel on the declared bars. No setting becomes a candidate,
however well it did: the campaign holds no luck test, and the best of many settings is high by chance alone.

Recorded prices (A-6.3)
-----------------------
A run first rebuilds the identity from the stored files (``campaign_data_v1``: protected time is refused there, before any
price), then records the search in the register of research, and only then reads prices. The plan as it was submitted is
kept in ``identity``, so that stored results are read again without opening the files. Funding and mark prices of the venue
are used by both engines; a screen compares with buying and holding the same perpetual, funding included.

A test against luck (``search_statistics_v1``) resamples the same blocks of time for every setting of every dataset. Its
value says how often the best of all settings of this campaign would reach a result without any edge. It is not calibrated
for these searches (A-11), and on time that was searched before it cannot confirm anything.

Store
-----
One SQLite file, a ``DiscoveryLedgerV1`` (declaration, opening of the window, one ``chunk`` per part, final report) with three
tables beside it: ``job`` (state and measurements), ``part`` (what each stored chunk counts) and ``event``. The evidence vault
keeps the file as a discovery ledger.

A *part* is up to ``CHUNK_SETTINGS_V1`` settings of one strategy on one dataset. Its result and its count are written in one
transaction, and a part is written once: a resumed run evaluates exactly the parts that are missing, so the completed count can
neither lose nor repeat work.

States
------
``QUEUED`` -> ``RUNNING`` -> ``COMPLETED``; ``PAUSED`` and ``FAILED`` can be run again; ``CANCELLED`` is final and keeps the
results it has. A ``RUNNING`` job whose process is gone, or silent for ``LEASE_SECONDS_V1``, is taken over by the next run.
"""

from __future__ import annotations

import io
import json
import os
import socket
import sqlite3
import subprocess  # nosec B404 - starts only this module, see spawn_v1
import sys
import threading
import time
import uuid
from collections.abc import Iterator, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from hashlib import sha256
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Final

import numpy as np

from .alpha_discovery_v1 import DiscoveryLedgerV1, market_mean_v1, neighbours_v1
from .campaign_data_v1 import DataRefused, HistoryV1, load_v1, recorded_from_v1
from .campaign_definition_v1 import (
    CHUNK_SETTINGS_V1,
    CampaignRefused,
    PlanV1,
    bars_v1,
    budget_v1,
    indices_v1,
    plan_v1,
)
from .funding_series_v1 import FundingSeriesV1
from .historical_backtest_v1 import HISTORY_ROOT_VARIABLE_V1
from .research_registry_uses_v1 import register_uses_v1
from .research_registry_v1 import (
    REGISTRY_VARIABLE_V1,
    RegistryError,
    UseV1,
    default_registry_v1,
)
from .rule_strategy_engine_v1 import (
    BarSeriesV1,
    CostAssumptionsV1,
    RuleRunV1,
    bar_returns_v1,
    buy_and_hold_v1,
    drawdowns_v1,
    measures_v1,
    parse_costs_v1,
    run_rule_strategy_v1,
)
from .rule_strategy_kernel_v1 import DEFAULT_BATCH_V1, KernelResultV1, RuleKernelV1
from .rule_strategy_v1 import variant_hash_v1
from .search_statistics_v1 import TEST_BLOCKS_V1, MaxTestV1, block_score_v1, timing_sums_v1
from .system_process_v1 import alive_v1, cpu_seconds_v1, memory_mb_v1, outlive_parent_v1

REPORT_SCHEMA_V1: Final = "research-campaign-report-v1"
SCHEMA_KIND_V1: Final = "research-campaign-v1"
STATES_V1: Final = ("QUEUED", "RUNNING", "PAUSED", "CANCELLED", "FAILED", "COMPLETED")
LEASE_SECONDS_V1: Final = 60.0
MOST_BARS_V1: Final = 200_000
EVIDENCE_CLASSES_V1: Final = ("SYNTHETIC", "EXPLORATORY", "FAST_SCREEN", "UNCALIBRATED", "NOT_VALIDATED")
RECORDED_CLASSES_V1: Final = ("HISTORICAL_REAL", "EXPLORATORY", "FAST_SCREEN", "UNCALIBRATED", "NOT_VALIDATED")
#: Stored for every setting on every dataset, in this order.
METRICS_V1: Final = ("net_return", "max_drawdown", "sharpe", "trades", "wins", "gains", "losses", "trading_cost", "carry", "turnover",
                     "bars_in_market")
SORTS_V1: Final = ("net_return", "max_drawdown", "sharpe", "return_over_drawdown", "trades", "win_rate", "luck")
REASONS_V1: Final = ("too_few_trades", "ruined", "liquidated", "no_gain_after_costs", "below_buy_and_hold")
ENGINE_DIFFERENCES_V1: Final = (
    "The fast engine calculates in float64, the exact engine in Decimal.",
    "The fast engine keeps no list of trades and does not count bars in which stop and target were both reachable.",
    "Win rates and gains per trade follow the same definitions; the exact engine quantizes its figures to the money scale.",
)
_LINE_CELLS: Final = 40_000_000
_TOLERANCE: Final = 1e-6
_NEARLY_LOST: Final = Decimal("0.0001")  # of a starting account of one


class CampaignError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def evidence_v1(plan: PlanV1) -> list[str]:
    return list(RECORDED_CLASSES_V1 if plan.data == "RECORDED" else EVIDENCE_CLASSES_V1)


def history_from_environment_v1() -> HistoryV1 | None:
    """The folder of ``TRADE_PLATFORM_HISTORY_ROOT`` and the register of research; ``None`` without a folder."""
    root = os.environ.get(HISTORY_ROOT_VARIABLE_V1)
    if not root:
        return None
    return HistoryV1(Path(root), default_registry_v1(datetime.now(UTC)).path)


@dataclass(frozen=True, slots=True)
class _Data:
    bars: BarSeriesV1
    start: int
    stop: int
    funding: FundingSeriesV1 | None
    missing_hours: int
    incomplete_bars: int


def _load(plan: PlanV1, dataset: int) -> _Data:
    """The bars of one dataset of a checked plan."""
    data = plan.datasets[dataset]
    if data.recorded is None:
        return _Data(bars_v1(data.source, data.timeframe), data.start, data.stop, None, 0, 0)
    assert plan.history is not None  # nosec B101 - a recorded plan is built with its history
    try:
        found = load_v1(plan.history, data.recorded, warm_up=plan.warm_up, most_bars=MOST_BARS_V1)
    except DataRefused as refused:
        raise CampaignError(refused.code) from refused
    if plan.luck is not None and found[2] - found[1] < 4 * TEST_BLOCKS_V1:
        raise CampaignError("window_too_short_for_the_luck_test")
    return _Data(*found)


def _holding(plan: PlanV1, data: _Data) -> float:
    """What buying and holding did with the same costs: on a perpetual also its funding and margin."""
    if data.funding is None:
        return holding_v1(data.bars, data.start, data.stop, plan)
    run = buy_and_hold_v1(data.bars, plan.costs, capital=Decimal(1), start=data.start, stop=data.stop, funding=data.funding,
                          margin=plan.maintenance)
    found = _measures(run, data.stop - data.start)["net_return"]
    assert isinstance(found, Decimal)  # nosec B101 - always defined
    return float(found)


def _iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _compact(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _alive(pid: int | None, host: str | None) -> bool:
    if not pid or host != socket.gethostname():
        return bool(pid)  # a process on another host is judged by its heartbeat alone
    return alive_v1(pid)


# ---------------------------------------------------------------------------
# Work
# ---------------------------------------------------------------------------


class _Evaluator:
    """One process's view of a campaign: the bars and feature lines of the datasets it has touched."""

    def __init__(self, plan: PlanV1) -> None:
        self.plan = plan
        self.test = None if plan.luck is None else MaxTestV1(seed=plan.seed, draws=plan.luck[0])
        self._kernels: dict[int, tuple[RuleKernelV1, _Data, float, float]] = {}
        self._indices: dict[int, np.ndarray] = {}

    def _dataset(self, dataset: int) -> tuple[RuleKernelV1, _Data, float, float]:
        """Kernel, bars, what holding gave, and the market's average move per bar."""
        found = self._kernels.get(dataset)
        if found is None:
            data = _load(self.plan, dataset)
            kernel = RuleKernelV1(data.bars)
            mean = 0.0 if self.test is None else market_mean_v1(kernel, self.plan.costs, data.funding, data.start, data.stop)
            found = self._kernels[dataset] = (kernel, data, _holding(self.plan, data), mean)
        return found

    def part(self, dataset: int, strategy: int, number: int) -> tuple[bytes, int, int, float]:
        """The stored result of one part, how many settings it holds, how many pass the screen, and the seconds it took."""
        began, plan = time.perf_counter(), self.plan
        kernel, data, holding, mean = self._dataset(dataset)
        points = self._indices.get(strategy)
        if points is None:
            points = self._indices[strategy] = indices_v1(plan.strategies[strategy].item, plan.seed, plan.sample)
        index = points[number * CHUNK_SETTINGS_V1:(number + 1) * CHUNK_SETTINGS_V1]
        batch = max(64, min(DEFAULT_BATCH_V1, _LINE_CELLS // kernel.bars.size))
        result = kernel.evaluate_points(plan.strategies[strategy].item.strategy, index, plan.costs, start=data.start, stop=data.stop,
                                        blocks=2 if self.test is None else TEST_BLOCKS_V1, batch=batch, funding=data.funding,
                                        margin=plan.maintenance)
        metrics, reasons = _rows(result, plan.minimum_trades, holding)
        arrays = {"index": index, "metrics": metrics, "reasons": reasons}
        if self.test is not None:
            # Only the choice of when to be invested is tested: what the market gave to everybody is taken away.
            fit = (result.trades >= plan.minimum_trades) & ~result.ruined
            sums = timing_sums_v1(result.block_sums, result.block_exposure, mean)
            score: np.ndarray = np.full(index.size, -np.inf)
            score[fit] = block_score_v1(sums[:, fit])
            arrays |= {"score": score, "maxima": self.test.maxima(sums[:, fit])}
        buffer = io.BytesIO()
        np.savez_compressed(buffer, **arrays)  # type: ignore[arg-type]
        return buffer.getvalue(), int(index.size), int((reasons == 0).sum()), time.perf_counter() - began


def holding_v1(bars: BarSeriesV1, start: int, stop: int, plan: PlanV1) -> float:
    """Buying at the first open and selling at the last close of the window, with the costs of both sides and of holding."""
    move = float(bars.close[stop - 1] / bars.open[start]) - 1.0
    years = (bars.close_at[stop - 1] - bars.open_at[start]).total_seconds() / (365.25 * 86_400)
    return move - 2 * float(plan.costs.per_side) - float(plan.costs.carry(1)) * years


def _rows(result: KernelResultV1, minimum_trades: int, holding: float) -> tuple[np.ndarray, np.ndarray]:
    values = {
        "net_return": result.net_return, "max_drawdown": result.max_drawdown, "sharpe": result.sharpe, "trades": result.trades,
        "wins": result.wins, "gains": result.gains, "losses": result.losses, "trading_cost": result.trading_cost,
        "carry": result.carry, "turnover": result.turnover, "bars_in_market": result.bars_in_market,
    }
    metrics = np.column_stack([np.asarray(values[name], dtype=np.float64) for name in METRICS_V1])
    flags = (result.trades < minimum_trades, result.ruined, result.liquidated, ~(result.net_return > 0), ~(result.net_return > holding))
    reasons: np.ndarray = np.zeros(result.trades.size, dtype=np.uint8)
    for bit, flag in enumerate(flags):
        reasons |= np.asarray(flag, dtype=np.uint8) << bit
    return metrics, reasons


_WORKER: _Evaluator | None = None


def _start_worker(plan: PlanV1) -> None:
    global _WORKER
    outlive_parent_v1()  # a runner that was killed must not leave its workers behind
    _WORKER = _Evaluator(plan)


def _work(task: tuple[int, int, int]) -> tuple[tuple[int, int, int], bytes, int, int, float]:
    assert _WORKER is not None  # nosec B101 - set by the pool's initializer
    return (task, *_WORKER.part(*task))


def _partition(plan: PlanV1, dataset: int, strategy: int) -> str:
    return f"{plan.datasets[dataset].key}|{plan.strategies[strategy].item.strategy.content_hash}"


def tasks_v1(plan: PlanV1) -> list[tuple[int, int, int]]:
    """Every part of a campaign as ``(dataset, strategy, number)``, always in the same order."""
    return [(d, s, n) for d in range(len(plan.datasets)) for s, item in enumerate(plan.strategies)
            for n in range(-(-item.settings // CHUNK_SETTINGS_V1))]


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


class CampaignStoreV1:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.ledger = DiscoveryLedgerV1(path, kind=SCHEMA_KIND_V1)
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS job (
                    campaign_hash TEXT PRIMARY KEY, name TEXT NOT NULL, declaration TEXT NOT NULL, settings INTEGER NOT NULL,
                    evaluations INTEGER NOT NULL, state TEXT NOT NULL, requested TEXT, reason TEXT, owner TEXT, pid INTEGER,
                    host TEXT, heartbeat REAL, active_seconds REAL NOT NULL DEFAULT 0, cpu_seconds REAL NOT NULL DEFAULT 0,
                    peak_memory_mb REAL NOT NULL DEFAULT 0, workers INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS part (
                    campaign_hash TEXT NOT NULL, partition TEXT NOT NULL, number INTEGER NOT NULL, settings INTEGER NOT NULL,
                    passed INTEGER NOT NULL, seconds REAL NOT NULL, PRIMARY KEY (campaign_hash, partition, number));
                CREATE TABLE IF NOT EXISTS event (
                    id INTEGER PRIMARY KEY, campaign_hash TEXT NOT NULL, at TEXT NOT NULL, what TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS summary (campaign_hash TEXT PRIMARY KEY, counts TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS identity (campaign_hash TEXT PRIMARY KEY, datasets TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS register (campaign_hash TEXT PRIMARY KEY, standings TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS luck (campaign_hash TEXT PRIMARY KEY, maxima BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS verification (
                    campaign_hash TEXT NOT NULL, setting_id TEXT NOT NULL, market TEXT NOT NULL, timeframe TEXT NOT NULL,
                    at TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY (campaign_hash, setting_id, market, timeframe));
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=60, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _event(db: sqlite3.Connection, campaign_hash: str, what: str) -> None:
        db.execute("INSERT INTO event (campaign_hash, at, what) VALUES (?, ?, ?)", (campaign_hash, _iso(), what))

    def _job(self, db: sqlite3.Connection, campaign_hash: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM job WHERE campaign_hash = ?", (campaign_hash,)).fetchone()
        if row is None:
            raise CampaignError("campaign_unknown")
        found: sqlite3.Row = row
        return found

    def job(self, campaign_hash: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            return dict(self._job(db, campaign_hash))

    def declaration(self, campaign_hash: str) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.job(campaign_hash)["declaration"])
        return found

    def events(self, campaign_hash: str) -> list[str]:
        with closing(self._connect()) as db:
            return [str(row["what"]) for row in db.execute("SELECT what FROM event WHERE campaign_hash = ? ORDER BY id", (campaign_hash,))]

    def submit(self, plan: PlanV1) -> str:
        """Queue a campaign and return its identity. Submitting it again keeps its state and results; a job that is not running
        takes the name and budget of the new declaration, so that a run paused by a budget can be given more."""
        key = plan.campaign_hash
        recorded = _compact([d.recorded.payload() for d in plan.datasets if d.recorded is not None])
        summary = _compact({**plan.counts(), "data": plan.data, "luck": plan.luck is not None, "families": sorted({s.family for s in plan.strategies}),
                            "market_names": sorted({d.market for d in plan.datasets}),
                            "timeframe_names": sorted({d.timeframe for d in plan.datasets}), "exact_checks": plan.exact_checks})
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO summary (campaign_hash, counts) VALUES (?, ?)", (key, summary))
            db.execute("INSERT OR IGNORE INTO identity (campaign_hash, datasets) VALUES (?, ?)", (key, recorded))
            added = db.execute(
                "INSERT OR IGNORE INTO job (campaign_hash, name, declaration, settings, evaluations, state, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'QUEUED', ?, ?)",
                (key, plan.declaration["name"], _compact(plan.declaration), plan.settings, plan.evaluations, _iso(), _iso())).rowcount
            if added:
                self._event(db, key, "QUEUED")
            else:
                job = self._job(db, key)
                if job["declaration"] != _compact(plan.declaration) and not (job["state"] == "RUNNING" and self._held(job)):
                    db.execute("UPDATE job SET name = ?, declaration = ?, updated_at = ? WHERE campaign_hash = ?",
                               (plan.declaration["name"], _compact(plan.declaration), _iso(), key))
                    self._event(db, key, "DECLARATION_UPDATED")
            db.execute("COMMIT")
        return key

    def summary(self, campaign_hash: str) -> dict[str, Any]:
        """The counts of the declaration as they were submitted."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT counts FROM summary WHERE campaign_hash = ?", (campaign_hash,)).fetchone()
        found: dict[str, Any] = {} if row is None else json.loads(row[0])
        return found

    def pinned(self, campaign_hash: str) -> dict[str, Any]:
        """The recorded datasets as they were submitted, by ``market|timeframe``; empty for invented markets."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT datasets FROM identity WHERE campaign_hash = ?", (campaign_hash,)).fetchone()
        found = [] if row is None else [recorded_from_v1(one) for one in json.loads(row[0])]
        return {f"{one.symbol}|{one.timeframe}": one for one in found}

    def keep_standings(self, campaign_hash: str, standings: list[dict[str, Any]]) -> None:
        """How the register knew the time when this campaign first recorded its search. Later uses do not change it."""
        with closing(self._connect()) as db:
            db.execute("INSERT OR IGNORE INTO register (campaign_hash, standings) VALUES (?, ?)", (campaign_hash, _compact(standings)))

    def standings(self, campaign_hash: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            row = db.execute("SELECT standings FROM register WHERE campaign_hash = ?", (campaign_hash,)).fetchone()
        found: list[dict[str, Any]] = [] if row is None else json.loads(row[0])
        return found

    def keep_maxima(self, campaign_hash: str, maxima: np.ndarray) -> None:
        with closing(self._connect()) as db:
            db.execute("INSERT OR REPLACE INTO luck (campaign_hash, maxima) VALUES (?, ?)", (campaign_hash, maxima.astype("<f8").tobytes()))

    def maxima(self, campaign_hash: str) -> np.ndarray | None:
        """The largest score of every draw over all settings, ordered; only a complete campaign has it."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT maxima FROM luck WHERE campaign_hash = ?", (campaign_hash,)).fetchone()
        return None if row is None else np.sort(np.frombuffer(row[0], dtype="<f8"))

    def keep_verification(self, campaign_hash: str, result: Mapping[str, Any]) -> None:
        """The comparison of one setting with the exact engine. The exact engine is deterministic, so a repeat replaces it."""
        with closing(self._connect()) as db:
            db.execute("INSERT OR REPLACE INTO verification (campaign_hash, setting_id, market, timeframe, at, result) VALUES (?, ?, ?, ?, ?, ?)",
                       (campaign_hash, result["setting_id"], result["market"], result["timeframe"], _iso(), _compact(result)))

    def verifications(self, campaign_hash: str, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT at, result FROM verification WHERE campaign_hash = ? ORDER BY at DESC, setting_id LIMIT ?",
                              (campaign_hash, limit)).fetchall()
        return [{"at": row["at"], **json.loads(row["result"])} for row in rows]

    def status(self, campaign_hash: str) -> dict[str, Any]:
        """Where a campaign stands, with counts from the stored parts alone."""
        job = self.job(campaign_hash)
        with closing(self._connect()) as db:
            row = db.execute("SELECT COUNT(*) AS parts, COALESCE(SUM(settings), 0) AS done, COALESCE(SUM(passed), 0) AS passed "
                             "FROM part WHERE campaign_hash = ?", (campaign_hash,)).fetchone()
        done, total, spent = int(row["done"]), int(job["evaluations"]), float(job["active_seconds"])
        rate = done / spent if spent > 0 and done else None
        state = str(job["state"])
        if state == "RUNNING" and not self._held(job):
            state = "INTERRUPTED"  # shown, never stored: the next run takes the job over
        return {
            "campaign_hash": campaign_hash, "name": job["name"], "state": state, "requested": job["requested"],
            "reason": job["reason"], "settings": job["settings"], "evaluations": total, "completed": done, "remaining": total - done,
            "progress": done / total, "parts_completed": int(row["parts"]), "passed_screen": int(row["passed"]),
            "active_seconds": round(spent, 3), "evaluations_per_second": None if rate is None else round(rate, 1),
            "seconds_remaining": None if rate is None else round((total - done) / rate, 1),
            "cpu_seconds": round(float(job["cpu_seconds"]), 3), "peak_memory_mb": round(float(job["peak_memory_mb"]), 1),
            "workers": job["workers"], "storage_mb": round(self.storage_mb(), 3), "created_at": job["created_at"],
            "updated_at": job["updated_at"],
        }

    def listing(self, text: str | None = None) -> list[dict[str, Any]]:
        """Every campaign of this store, newest first; ``text`` searches name and identity."""
        with closing(self._connect()) as db:
            keys = [str(row[0]) for row in db.execute("SELECT campaign_hash FROM job ORDER BY created_at DESC, campaign_hash")]
        found = [self.status(key) for key in keys]
        return [one for one in found if not text or text.casefold() in f"{one['name']} {one['campaign_hash']}".casefold()]

    def storage_mb(self) -> float:
        return sum(p.stat().st_size for p in (self.path, Path(f"{self.path}-wal")) if p.exists()) / 1_048_576

    @staticmethod
    def _held(job: sqlite3.Row | Mapping[str, Any]) -> bool:
        return (job["owner"] is not None and time.time() - float(job["heartbeat"] or 0) < LEASE_SECONDS_V1
                and _alive(job["pid"], job["host"]))

    def request(self, campaign_hash: str, action: str) -> str:
        """Ask for ``PAUSE`` or ``CANCEL``. A running job obeys after the parts in hand; another changes at once."""
        state = {"PAUSE": "PAUSED", "CANCEL": "CANCELLED"}.get(action)
        if state is None:
            raise CampaignError("action_unknown")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            job = self._job(db, campaign_hash)
            if job["state"] in ("COMPLETED", "CANCELLED"):
                db.execute("ROLLBACK")
                raise CampaignError(f"campaign_is_{job['state'].lower()}")
            if job["state"] == "RUNNING" and self._held(job):
                db.execute("UPDATE job SET requested = ?, updated_at = ? WHERE campaign_hash = ?", (action, _iso(), campaign_hash))
                self._event(db, campaign_hash, f"{action}_REQUESTED")
                state = "RUNNING"
            else:
                db.execute("UPDATE job SET state = ?, requested = NULL, owner = NULL, updated_at = ? WHERE campaign_hash = ?",
                           (state, _iso(), campaign_hash))
                self._event(db, campaign_hash, state)
            db.execute("COMMIT")
        return state

    def claim(self, campaign_hash: str, workers: int) -> str:
        owner = uuid.uuid4().hex
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            job = self._job(db, campaign_hash)
            if job["state"] == "CANCELLED":
                db.execute("ROLLBACK")
                raise CampaignError("campaign_is_cancelled")
            if job["state"] == "RUNNING" and self._held(job):
                db.execute("ROLLBACK")
                raise CampaignError("campaign_is_running")
            if job["state"] == "RUNNING":
                self._event(db, campaign_hash, "RECOVERED_AFTER_INTERRUPTION")
            db.execute("UPDATE job SET state = 'RUNNING', requested = NULL, reason = NULL, owner = ?, pid = ?, host = ?, heartbeat = ?, "
                       "workers = ?, updated_at = ? WHERE campaign_hash = ?",
                       (owner, os.getpid(), socket.gethostname(), time.time(), workers, _iso(), campaign_hash))
            self._event(db, campaign_hash, f"RUNNING workers={workers}")
            db.execute("COMMIT")
        return owner

    def done_parts(self, campaign_hash: str) -> set[tuple[str, int]]:
        with closing(self._connect()) as db:
            return {(str(r["partition"]), int(r["number"])) for r in db.execute(
                "SELECT partition, number FROM part WHERE campaign_hash = ?", (campaign_hash,))}

    def beat(self, campaign_hash: str, owner: str, *, results: list[tuple[str, int, bytes, int, int, float]], seconds: float,
             cpu: float, memory: float) -> str | None:
        """Store finished parts and measurements in one transaction; returns what was asked of the run."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            job = self._job(db, campaign_hash)
            if job["owner"] != owner:
                db.execute("ROLLBACK")
                raise CampaignError("another_run_took_over")
            for partition, number, payload, settings, passed, spent in results:
                db.execute("INSERT OR IGNORE INTO chunk (campaign_hash, hypothesis, number, payload) VALUES (?, ?, ?, ?)",
                           (campaign_hash, partition, number, payload))
                db.execute("INSERT OR IGNORE INTO part (campaign_hash, partition, number, settings, passed, seconds) VALUES (?, ?, ?, ?, ?, ?)",
                           (campaign_hash, partition, number, settings, passed, spent))
            db.execute("UPDATE job SET heartbeat = ?, active_seconds = active_seconds + ?, cpu_seconds = cpu_seconds + ?, "
                       "peak_memory_mb = MAX(peak_memory_mb, ?), updated_at = ? WHERE campaign_hash = ?",
                       (time.time(), seconds, cpu, memory, _iso(), campaign_hash))
            db.execute("COMMIT")
            asked: str | None = job["requested"]
        return asked

    def release(self, campaign_hash: str, owner: str, state: str, reason: str | None = None) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("UPDATE job SET state = ?, reason = ?, requested = NULL, owner = NULL, updated_at = ? "
                                 "WHERE campaign_hash = ? AND owner = ?", (state, reason, _iso(), campaign_hash, owner)).rowcount
            if changed:
                self._event(db, campaign_hash, state if reason is None else f"{state} {reason}")
            db.execute("COMMIT")

    def parts(self, campaign_hash: str, partition: str) -> Iterator[dict[str, np.ndarray]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT c.payload FROM chunk c JOIN part p ON p.campaign_hash = c.campaign_hash AND "
                              "p.partition = c.hypothesis AND p.number = c.number WHERE c.campaign_hash = ? AND c.hypothesis = ? "
                              "ORDER BY c.number", (campaign_hash, partition)).fetchall()
        for row in rows:
            with np.load(io.BytesIO(row[0]), allow_pickle=False) as stored:
                yield {name: stored[name] for name in ("index", "metrics", "reasons", "score", "maxima") if name in stored.files}


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


def run_v1(store: CampaignStoreV1, campaign_hash: str, *, workers: int | None = None, stop_after_parts: int | None = None,
           stop: threading.Event | None = None, history: HistoryV1 | None = None) -> dict[str, Any]:
    """Run or continue a queued campaign in this process until it ends, pauses or fails. Returns its status.

    ``workers`` is bounded by the declared budget and by the processors of this machine. ``stop_after_parts`` and ``stop``
    pause the run; both leave every finished part stored.
    """
    declaration = store.declaration(campaign_hash)
    budget = budget_v1(declaration)
    workers = min(workers or int(budget["workers"] or 1), int(budget["workers"] or 1), os.cpu_count() or 1)
    if store.job(campaign_hash)["state"] == "COMPLETED":
        return store.status(campaign_hash)
    owner = store.claim(campaign_hash, workers)
    try:
        if store.pinned(campaign_hash) and history is None:
            history = history_from_environment_v1()
        # A stored campaign keeps the months it was declared with: importing older ones later must not make it another one.
        # ``load_v1`` refuses a file that changed or time reserved since, before it reads a price.
        plan = plan_v1(declaration, history, pinned=store.pinned(campaign_hash) or None)
        if plan.campaign_hash != campaign_hash:
            raise CampaignError("declaration_is_not_the_stored_identity")  # the engine, the library or a file changed since
        if plan.recorded:
            first = min(d.recorded.start_at for d in plan.datasets if d.recorded is not None)
            last = max(d.recorded.stop_at for d in plan.datasets if d.recorded is not None)
        else:
            first = min(bars_v1(d.source, d.timeframe).open_at[d.start] for d in plan.datasets)
            last = max(bars_v1(d.source, d.timeframe).close_at[d.stop - 1] for d in plan.datasets)
        now = datetime.now(UTC)
        _register(store, plan, now)  # before any price of a recorded dataset is read
        store.ledger.declare(plan, now)
        store.ledger.open_window(plan, "SEARCH", first, last, now)
        done = store.done_parts(campaign_hash)
        tasks = [t for t in tasks_v1(plan) if (_partition(plan, t[0], t[1]), t[2]) not in done]
        reason = _execute(store, plan, owner, tasks, workers, budget, stop_after_parts, stop)
        if reason is None:
            with _heartbeat(store, campaign_hash, owner):
                store.ledger.finish(plan, report_v1(store, plan))
            store.release(campaign_hash, owner, "COMPLETED")
        elif reason == "cancel_requested":
            store.release(campaign_hash, owner, "CANCELLED")
        else:
            store.release(campaign_hash, owner, "PAUSED", reason)
    except KeyboardInterrupt:
        store.release(campaign_hash, owner, "PAUSED", "interrupted")
        raise
    except Exception as error:
        store.release(campaign_hash, owner, "FAILED", f"{type(error).__name__}:{getattr(error, 'code', '')}".rstrip(":"))
        raise
    return store.status(campaign_hash)


def _register(store: CampaignStoreV1, plan: PlanV1, now: datetime) -> None:
    """Record the search of recorded time in the register of research. Recording it again changes nothing."""
    if plan.data != "RECORDED":
        return  # the register holds real markets only
    assert plan.history is not None  # nosec B101 - a recorded plan is built with its history
    registry = plan.history.registry()
    sets = [d.recorded for d in plan.datasets if d.recorded is not None]
    kind, key = SCHEMA_KIND_V1, plan.campaign_hash
    try:
        standings = []
        for symbol, start, end in sorted({(d.symbol, d.start_at, d.stop_at) for d in sets}):
            use = UseV1(key, kind, symbol, start, end, "SEARCHED", note="A research campaign over many settings.")
            mine = sum(d.symbol == symbol for d in sets)
            [standing] = register_uses_v1(registry, [use], now=now, evaluations=plan.settings * mine)
            standings.append({"market": symbol, "start": start.isoformat(), "stop": end.isoformat(), "standing": standing.standing,
                              "experiments": standing.experiments})
        around = {(d.symbol, begin, until) for d in sets for begin, until in ((d.read_from, d.start_at), (d.stop_at, d.read_to))
                  if begin < until}
        register_uses_v1(registry, [UseV1(key, kind, symbol, begin, until, "INSPECTED", note="Read with the files of a campaign, not tested.")
                                    for symbol, begin, until in sorted(around)], now=now)
    except RegistryError as error:
        raise CampaignError(error.code) from error
    store.keep_standings(key, standings)


@contextmanager
def _heartbeat(store: CampaignStoreV1, key: str, owner: str) -> Iterator[None]:
    """Keep the lease while the report is written, and count that time as work of the campaign."""
    over = threading.Event()

    def beat() -> None:
        last = time.monotonic()
        while True:
            ended = over.wait(LEASE_SECONDS_V1 / 6)
            now = time.monotonic()
            store.beat(key, owner, results=[], seconds=now - last, cpu=0.0, memory=memory_mb_v1([]))
            last = now
            if ended:
                return

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        over.set()
        thread.join()


def _execute(store: CampaignStoreV1, plan: PlanV1, owner: str, tasks: list[tuple[int, int, int]], workers: int,
             budget: Mapping[str, int | None], stop_after_parts: int | None, stop: threading.Event | None) -> str | None:
    """Evaluate the parts, at most two waiting per worker. ``None`` when all are stored, else why the run stopped."""
    key, waiting, finished, reason = plan.campaign_hash, list(reversed(tasks)), 0, None
    last, cpu = time.monotonic(), cpu_seconds_v1()
    pool = None if workers <= 1 else ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_start_worker,
                                                         initargs=(plan,))
    local = _Evaluator(plan) if pool is None else None
    running: set[Future[tuple[tuple[int, int, int], bytes, int, int, float]]] = set()

    def stored(task: tuple[int, int, int], payload: bytes, settings: int, passed: int, seconds: float) -> tuple[str, int, bytes, int, int, float]:
        return _partition(plan, task[0], task[1]), task[2], payload, settings, passed, seconds

    try:
        while waiting or running:
            results = []
            may_send = reason is None
            if local is not None:
                if may_send and waiting:
                    task = waiting.pop()
                    results.append(stored(task, *local.part(*task)))
            else:
                assert pool is not None  # nosec B101 - one of the two is set
                while may_send and waiting and len(running) < 2 * workers:
                    running.add(pool.submit(_work, waiting.pop()))
                if running:
                    done, running = wait(running, timeout=0.5, return_when=FIRST_COMPLETED)
                    results = [stored(*future.result()) for future in done]
            finished += len(results)
            children = [] if pool is None else list(getattr(pool, "_processes", {}) or {})
            memory, now, used = memory_mb_v1(children), time.monotonic(), cpu_seconds_v1()
            # The CPU time of workers reaches this process when they end; it is added after the pool has closed.
            asked = store.beat(key, owner, results=results, seconds=now - last, cpu=used - cpu, memory=memory)
            last, cpu = now, used
            if reason is None:
                reason = _stop_reason(store, key, asked, budget, memory, finished, stop_after_parts, stop)
            if reason is not None and not running:
                break
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)
        store.beat(key, owner, results=[], seconds=time.monotonic() - last, cpu=cpu_seconds_v1() - cpu, memory=0.0)
    return reason if waiting or running else None


def _stop_reason(store: CampaignStoreV1, key: str, asked: str | None, budget: Mapping[str, int | None], memory: float, finished: int,
                 stop_after_parts: int | None, stop: threading.Event | None) -> str | None:
    if asked == "CANCEL":
        return "cancel_requested"
    if asked == "PAUSE":
        return "pause_requested"
    if stop is not None and stop.is_set():
        return "interrupted"
    if memory > float(budget["max_memory_mb"] or 0):
        return "memory_budget"
    if store.storage_mb() > float(budget["max_storage_mb"] or 0):
        return "storage_budget"
    if budget["max_seconds"] is not None and float(store.job(key)["active_seconds"]) > float(budget["max_seconds"]):
        return "time_budget"
    if stop_after_parts is not None and finished >= stop_after_parts:
        return "stopped_after_parts"
    return None


def spawn_v1(store: CampaignStoreV1, campaign_hash: str, log: Path, *, history: HistoryV1 | None = None) -> int:
    """Start ``run`` in a process of its own that outlives this one; returns its process id."""
    store.job(campaign_hash)
    source = str(Path(__file__).resolve().parents[1])  # the started process finds the package the way this one did
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in (source, os.environ.get("PYTHONPATH")) if p)}
    if history is not None:
        env |= {HISTORY_ROOT_VARIABLE_V1: str(history.root.resolve()), REGISTRY_VARIABLE_V1: str(history.registry_path.resolve())}
    with log.open("ab") as out:
        return subprocess.Popen(  # nosec B603 - our own module, arguments are a path and a checked identity
            [sys.executable, "-m", "trade_platform.campaign_runner_v1", str(store.path.resolve()), campaign_hash],
            stdout=out, stderr=out, stdin=subprocess.DEVNULL, start_new_session=True, env=env).pid


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


def _matches(plan: PlanV1, dataset: int, strategy: int, family: str | None, market: str | None, timeframe: str | None) -> bool:
    data, item = plan.datasets[dataset], plan.strategies[strategy]
    return ((family is None or item.family == family) and (market is None or data.market == market)
            and (timeframe is None or data.timeframe == timeframe))


def _sort_values(metrics: np.ndarray, sort: str) -> np.ndarray:
    """One number per row, larger is better; rows where it is not defined come last."""
    column = {name: metrics[:, i] for i, name in enumerate(METRICS_V1)}
    with np.errstate(divide="ignore", invalid="ignore"):
        if sort == "max_drawdown":
            values = -column["max_drawdown"]
        elif sort == "return_over_drawdown":
            values = np.where(column["max_drawdown"] > 0, column["net_return"] / column["max_drawdown"], np.nan)
        elif sort == "win_rate":
            values = np.where(column["trades"] > 0, column["wins"] / column["trades"], np.nan)
        else:
            values = column[sort]
    return np.where(np.isfinite(values), values, -np.inf)


def _setting(plan: PlanV1, dataset: int, strategy: int, index: int, metrics: np.ndarray, reasons: int, score: float = -np.inf,
             maxima: np.ndarray | None = None) -> dict[str, Any]:
    item, data = plan.strategies[strategy], plan.datasets[dataset]
    point = item.item.strategy.point_at(index)
    found: dict[str, Any] = {name: (None if not np.isfinite(value) else float(value)) for name, value in zip(METRICS_V1, metrics, strict=True)}
    for name in ("trades", "wins", "bars_in_market"):
        found[name] = int(found[name])
    chance = None
    if plan.luck is not None and maxima is not None and np.isfinite(score):
        chance = float((1 + maxima.size - np.searchsorted(maxima, score, side="left")) / (1 + maxima.size))
    # "BEYOND_LUCK" is a screen on searched time with an uncalibrated test, never an acceptance.
    luck = "NOT_TESTED" if chance is None or plan.luck is None else "BEYOND_LUCK" if chance <= float(plan.luck[1]) else "NOT_BEYOND_LUCK"
    return {
        "setting_id": variant_hash_v1(item.item.strategy.content_hash, point), "strategy_hash": item.item.strategy.content_hash,
        "strategy": item.item.key, "family": item.family, "market": data.market, "timeframe": data.timeframe, "index": index,
        "parameters": point, **found,
        "outcome": "PASSED_SCREEN" if reasons == 0 else "REJECTED", "luck": luck, "luck_chance": chance,
        "rejections": [name for bit, name in enumerate(REASONS_V1) if reasons & (1 << bit)],
    }


def _scan(store: CampaignStoreV1, plan: PlanV1, family: str | None = None, market: str | None = None,
          timeframe: str | None = None) -> Iterator[tuple[int, int, dict[str, np.ndarray]]]:
    for d in range(len(plan.datasets)):
        for s in range(len(plan.strategies)):
            if _matches(plan, d, s, family, market, timeframe):
                for part in store.parts(plan.campaign_hash, _partition(plan, d, s)):
                    yield d, s, part


def ranked_v1(store: CampaignStoreV1, plan: PlanV1, *, sort: str, family: str | None = None, market: str | None = None,
              timeframe: str | None = None, outcome: str | None = None, offset: int = 0, limit: int | None = 20) -> dict[str, Any]:
    """Evaluated settings in order of one figure. ``limit=None`` ranks every one of them. Equal values keep a fixed order."""
    if sort not in SORTS_V1:
        raise CampaignError("sort_unknown")
    if outcome not in (None, "PASSED_SCREEN", "REJECTED") or offset < 0 or (limit is not None and limit < 1):
        raise CampaignError("filter_unreadable")
    keep = None if limit is None else offset + limit
    if sort == "luck" and plan.luck is None:
        raise CampaignError("sort_unknown")
    maxima = store.maxima(plan.campaign_hash)
    values: np.ndarray = np.zeros(0)
    scores: np.ndarray = np.zeros(0)
    places: np.ndarray = np.zeros((0, 4), dtype=np.int64)  # dataset, strategy, parameter index, reasons
    figures = np.zeros((0, len(METRICS_V1)))
    matched = 0
    for d, s, part in _scan(store, plan, family, market, timeframe):
        rows = np.arange(part["index"].size)
        if outcome is not None:
            rows = rows[(part["reasons"] == 0) == (outcome == "PASSED_SCREEN")]
        matched += rows.size
        if not rows.size:
            continue
        score = part["score"][rows] if "score" in part else np.full(rows.size, -np.inf)
        values = np.concatenate([values, score if sort == "luck" else _sort_values(part["metrics"][rows], sort)])
        scores = np.concatenate([scores, score])
        places = np.concatenate([places, np.column_stack([np.full(rows.size, d), np.full(rows.size, s), part["index"][rows], part["reasons"][rows]])])
        figures = np.concatenate([figures, part["metrics"][rows]])
        if keep is not None and values.size > 4 * keep + CHUNK_SETTINGS_V1:
            best = np.sort(np.lexsort((np.arange(values.size), -values))[:keep])  # sorted: ties keep the scan order
            values, places, figures, scores = values[best], places[best], figures[best], scores[best]
    out = []
    for at in np.lexsort((np.arange(values.size), -values))[offset:keep]:
        d, s, index, reasons = (int(v) for v in places[at])
        out.append(_setting(plan, d, s, index, figures[at], reasons, float(scores[at]), maxima))
    return {"campaign_hash": plan.campaign_hash, "sort": sort, "matched": matched, "offset": offset, "rows": out,
            "evidence": evidence_v1(plan)}


def setting_v1(store: CampaignStoreV1, plan: PlanV1, *, market: str, timeframe: str, strategy_hash: str, index: int) -> dict[str, Any]:
    """One evaluated setting, found by the dataset, strategy and parameter point it came from."""
    d = next((i for i, x in enumerate(plan.datasets) if (x.market, x.timeframe) == (market, timeframe)), None)
    s = next((i for i, x in enumerate(plan.strategies) if x.item.strategy.content_hash == strategy_hash), None)
    if d is not None and s is not None:
        for part in store.parts(plan.campaign_hash, _partition(plan, d, s)):
            found = np.flatnonzero(part["index"] == index)
            if found.size:
                score = float(part["score"][found[0]]) if "score" in part else -np.inf
                return _setting(plan, d, s, index, part["metrics"][found[0]], int(part["reasons"][found[0]]), score,
                                store.maxima(plan.campaign_hash))
    raise CampaignError("no_such_setting")


def compare_v1(store: CampaignStoreV1, plan: PlanV1, *, by: str) -> list[dict[str, Any]]:
    """Returns and drawdowns of all evaluated settings, grouped by ``family``, ``market``, ``timeframe`` or ``strategy``."""
    if by not in ("family", "market", "timeframe", "strategy"):
        raise CampaignError("group_unknown")
    groups: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    wanted = [METRICS_V1.index(name) for name in ("net_return", "max_drawdown", "sharpe")]
    for d, s, part in _scan(store, plan):
        name = {"family": plan.strategies[s].family, "market": plan.datasets[d].market, "timeframe": plan.datasets[d].timeframe,
                "strategy": plan.strategies[s].item.key}[by]
        groups.setdefault(name, []).append((part["metrics"][:, wanted], part["reasons"]))  # only what is summed up
    out = []
    for name, found in sorted(groups.items()):
        metrics, reasons = np.concatenate([m for m, _ in found]), np.concatenate([r for _, r in found])
        net, drawdown, sharpe = metrics[:, 0], metrics[:, 1], metrics[:, 2][np.isfinite(metrics[:, 2])]
        out.append({"group": name, "evaluations": int(reasons.size), "passed_screen": int((reasons == 0).sum()),
                    "median_net_return": float(np.median(net)), "best_net_return": float(net.max()),
                    "median_max_drawdown": float(np.median(drawdown)),
                    "median_sharpe": float(np.median(sharpe)) if sharpe.size else None,
                    "positive_share": float(np.mean(net > 0))})
    return out


def neighbourhood_v1(store: CampaignStoreV1, plan: PlanV1, setting: Mapping[str, Any]) -> dict[str, Any]:
    """The stored results one step away in a single parameter, on the same dataset."""
    d = next(i for i, x in enumerate(plan.datasets) if (x.market, x.timeframe) == (setting["market"], setting["timeframe"]))
    s = next(i for i, x in enumerate(plan.strategies) if x.item.strategy.content_hash == setting["strategy_hash"])
    near = neighbours_v1(plan.strategies[s].item, int(setting["index"]))
    nets = [float(value) for part in store.parts(plan.campaign_hash, _partition(plan, d, s))
            for value in part["metrics"][np.isin(part["index"], near), METRICS_V1.index("net_return")]]
    return {"neighbours": int(near.size), "evaluated": len(nets), "positive": sum(v > 0 for v in nets),
            "median_net_return": float(np.median(nets)) if nets else None}


def _doubled(costs: CostAssumptionsV1) -> CostAssumptionsV1:
    return parse_costs_v1({name: str(Decimal(value) * 2) for name, value in costs.payload().items()})


def exact_v1(plan: PlanV1, setting: Mapping[str, Any], *, detail: bool = False, loaded_of: dict[int, _Data] | None = None) -> dict[str, Any]:
    """The same setting in the exact engine, and how far the stored fast figures are from it."""
    d = next(i for i, x in enumerate(plan.datasets) if (x.market, x.timeframe) == (setting["market"], setting["timeframe"]))
    item = next(x for x in plan.strategies if x.item.strategy.content_hash == setting["strategy_hash"]).item
    loaded = _kept(plan, d, loaded_of)
    resolved = item.strategy.resolve(item.strategy.point_at(int(setting["index"])))

    def calculate(costs: CostAssumptionsV1) -> Any:
        return run_rule_strategy_v1(loaded.bars, resolved, costs, capital=Decimal(1), start=loaded.start, stop=loaded.stop,
                                    funding=loaded.funding, margin=plan.maintenance)

    run = calculate(plan.costs)
    window = loaded.stop - loaded.start
    exact = _measures(run, window)
    wins = sum(1 for trade in run.trades if trade.net > 0)
    # In parts of one while a figure is below one, and in parts of the figure above it: float64 carries about 16 digits,
    # so a fixed distance would call two equal calculations of a very large figure different.
    gaps = {name: abs(float(exact[name] or 0) - float(setting[name] or 0)) / max(1.0, abs(float(exact[name] or 0)))
            for name in ("net_return", "max_drawdown", "sharpe")}
    # The exact engine keeps money to eight places. An account of one that is almost gone has too few of them left for a
    # ratio of bar returns, so the Sharpe ratio is then shown but not compared.
    nearly_lost = min(run.equity) < _NEARLY_LOST
    if nearly_lost:
        del gaps["sharpe"]
    decisions = {"trades": len(run.trades) == setting["trades"], "wins": wins == setting["wins"],
                 "bars_in_market": sum(1 for held in run.held if held) == setting["bars_in_market"]}
    found = {
        "setting_id": setting["setting_id"], "market": setting["market"], "timeframe": setting["timeframe"],
        "fast": {name: setting[name] for name in ("net_return", "max_drawdown", "sharpe", "trades")},
        "exact": {name: (None if exact[name] is None else float(exact[name] or 0)) for name in ("net_return", "max_drawdown", "sharpe", "trades")},
        "largest_gap": max(gaps.values()), "same_decisions": all(decisions.values()), "decisions": decisions,
        "ambiguous_bars": run.ambiguous_bars, "nearly_lost": nearly_lost,
        "agrees": all(decisions.values()) and max(gaps.values()) <= _TOLERANCE,
    }
    if plan.recorded:
        found |= {"liquidated": run.liquidated, "lowest_margin_ratio": None if run.lowest_margin_ratio is None else float(run.lowest_margin_ratio),
                  "ambiguous_liquidations": run.ambiguous_liquidations}
    if detail:
        doubled = _measures(calculate(_doubled(plan.costs)), window)["net_return"]
        found["breakdown"] = {
            "trading_cost": float(sum((trade.trading_cost for trade in run.trades), Decimal(0))),
            "funding": float(sum((trade.carry for trade in run.trades), Decimal(0))),
            "net_return_at_double_costs": None if doubled is None else float(doubled),
            "holding_net_return": _holding(plan, loaded),
        }
        found["trades"] = [{name: str(getattr(trade, name)) for name in trade.__dataclass_fields__} for trade in run.trades]
        found["equity"] = [[at.isoformat(), str(value)] for at, value in zip(run.times, run.equity, strict=True)]
    return found


def _measures(run: RuleRunV1, bars: int) -> dict[str, Any]:
    """The measures of the exact engine, also for an account that was lost before the window ended.

    ``measures_v1`` divides by the worth of the bar before, which is zero from the bar after such a loss. Those bars are
    given a return of zero, up to the end of the window of ``bars`` candles, as in the fast engine; the lost bar stays -1.
    """
    if len(run.equity) == bars and all(value > 0 for value in run.equity):
        return measures_v1(run)
    lost = next(i for i, value in enumerate(run.equity) if value <= 0)  # a run shorter than the window ends in one
    returns = bar_returns_v1(replace(run, equity=run.equity[:lost + 1])) + [Decimal(0)] * (bars - lost - 1)
    count = len(returns)
    with localcontext(prec=28, rounding=ROUND_HALF_EVEN):
        average = sum(returns, Decimal(0)) / count
        deviation = (sum(((value - average) ** 2 for value in returns), Decimal(0)) / count).sqrt()
        return {"net_return": run.equity[-1] / run.capital - 1, "max_drawdown": max(drawdowns_v1(run)),
                "sharpe": average / deviation * run.bars_per_year.sqrt() if deviation > 0 else None, "trades": len(run.trades)}


def _kept(plan: PlanV1, dataset: int, loaded_of: dict[int, _Data] | None) -> _Data:
    """A dataset read once for one report or request, not once for every row."""
    if loaded_of is None:
        return _load(plan, dataset)
    found = loaded_of.get(dataset)
    if found is None:
        found = loaded_of[dataset] = _load(plan, dataset)
    return found


def _dataset_record(plan: PlanV1, dataset: int, loaded_of: dict[int, _Data]) -> dict[str, Any]:
    """What was read: the identity of the dataset, the candles judged and, for recorded ones, their provenance."""
    data, loaded = plan.datasets[dataset], _kept(plan, dataset, loaded_of)
    found: dict[str, Any] = {"market": data.market, "timeframe": data.timeframe, "bars_hash": data.bars_hash,
                             "window_bars": loaded.stop - loaded.start, "buy_and_hold": _holding(plan, loaded)}
    if data.recorded is not None:
        found |= {"source": data.source["kind"], "from": loaded.bars.open_at[loaded.start].isoformat(),
                  "to": loaded.bars.close_at[loaded.stop - 1].isoformat(), "read_from_month": data.recorded.first_month.isoformat()[:7],
                  "read_to_month": data.recorded.last_month.isoformat()[:7], "missing_hours": loaded.missing_hours,
                  "incomplete_candles": loaded.incomplete_bars}
    return found


def report_v1(store: CampaignStoreV1, plan: PlanV1) -> dict[str, Any]:
    """The report of a complete campaign. It holds no time of day and no measurement: the same campaign gives the same bytes."""
    key = plan.campaign_hash
    rejected = dict.fromkeys(REASONS_V1, 0)
    completed = passed = distinct = 0
    group: tuple[int, int] | None = None
    prints: list[np.ndarray] = []
    columns = [METRICS_V1.index(name) for name in ("trades", "wins", "net_return", "max_drawdown", "bars_in_market")]
    maxima: np.ndarray | None = None
    reached: list[np.ndarray] = []
    for d, s, part in _scan(store, plan):
        if "maxima" in part:
            maxima = part["maxima"] if maxima is None else np.maximum(maxima, part["maxima"])
            reached.append(part["score"][np.isfinite(part["score"])])
        completed += part["index"].size
        passed += int((part["reasons"] == 0).sum())
        for bit, name in enumerate(REASONS_V1):
            rejected[name] += int(((part["reasons"] >> bit) & 1).sum())
        if group != (d, s) and prints:  # one strategy on one dataset at a time, so memory stays bounded
            distinct += len(np.unique(np.concatenate(prints), axis=0))
            prints = []
        group = (d, s)
        prints.append(np.round(part["metrics"][:, columns], 12))
    if prints:
        distinct += len(np.unique(np.concatenate(prints), axis=0))
    if completed != plan.evaluations:
        raise CampaignError("campaign_is_not_complete")
    luck = None
    if plan.luck is not None:
        assert maxima is not None  # nosec B101 - every part of such a campaign has them
        store.keep_maxima(key, maxima)
        ordered, scores = np.sort(maxima), np.concatenate(reached)
        chances = (1 + ordered.size - np.searchsorted(ordered, scores, side="left")) / (1 + ordered.size)
        luck = {"draws": plan.luck[0], "level": float(plan.luck[1]), "tested": int(scores.size),
                "beyond_luck": int((chances <= float(plan.luck[1])).sum()),
                "smallest_chance": float(chances.min()) if chances.size else None, "calibrated": False}
    best = ranked_v1(store, plan, sort="net_return", limit=20)["rows"]
    steady = ranked_v1(store, plan, sort="return_over_drawdown", outcome="PASSED_SCREEN", limit=20)["rows"]
    # Settings for the exact engine: the best, and a fixed spread over all datasets and strategies.
    checked = {(row["setting_id"], row["market"], row["timeframe"]): row for row in best[:plan.exact_checks // 2]}
    total = plan.exact_checks - len(checked)
    for i in range(total):
        d, s = i % len(plan.datasets), (i * len(plan.strategies)) // max(total, 1) % len(plan.strategies)
        part = next(iter(store.parts(key, _partition(plan, d, s))))
        row = int.from_bytes(sha256(f"{plan.seed}|{i}".encode()).digest()[:8], "big") % part["index"].size
        found = _setting(plan, d, s, int(part["index"][row]), part["metrics"][row], int(part["reasons"][row]),
                         float(part["score"][row]) if "score" in part else -np.inf, store.maxima(key))
        checked[(found["setting_id"], found["market"], found["timeframe"])] = found
    loaded_of: dict[int, _Data] = {}
    exact = [exact_v1(plan, row, loaded_of=loaded_of) for row in checked.values()]
    body = {
        "schema": REPORT_SCHEMA_V1, "campaign_hash": key, "name": plan.declaration["name"], "data": plan.data,
        "synthetic": plan.data != "RECORDED", "authority": "RESEARCH_ONLY", "promotable": False, "evidence": evidence_v1(plan),
        "counts": {**plan.counts(), "evaluations_completed": completed, "distinct_outcomes": distinct, "passed_screen": passed,
                   "rejected": completed - passed, "statistically_accepted": 0},
        "rejections": rejected, "luck": luck,
        "datasets": [_dataset_record(plan, i, loaded_of) for i in range(len(plan.datasets))],
        "costs": plan.costs.payload(), "best_net_return": best, "best_return_over_drawdown": steady,
        "families": compare_v1(store, plan, by="family"),
        "exact_checks": {"checked": len(exact), "agree": sum(one["agrees"] for one in exact),
                         "largest_gap": max((one["largest_gap"] for one in exact), default=0.0),
                         "tolerance": _TOLERANCE, "differences": list(ENGINE_DIFFERENCES_V1),
                         "disagreements": [one for one in exact if not one["agrees"]]},
    }
    if plan.recorded:
        body["maintenance"] = None if plan.maintenance is None else plan.maintenance.payload()
    return {**body, "content_hash": sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}


def load_plan_v1(store: CampaignStoreV1, campaign_hash: str, history: HistoryV1 | None = None) -> PlanV1:
    """The plan of a stored campaign. No file of a recorded dataset is opened: reading its results needs none."""
    pinned = store.pinned(campaign_hash)
    if pinned and history is None:
        history = history_from_environment_v1()
    plan = plan_v1(store.declaration(campaign_hash), history, pinned=pinned or None)
    if plan.campaign_hash != campaign_hash:
        raise CampaignError("declaration_is_not_the_stored_identity")
    return plan


def export_v1(store: CampaignStoreV1, plan: PlanV1, target: Path, *, sort: str = "net_return") -> int:
    """Every evaluated setting, ranked, as one JSON line each. Returns how many."""
    ranked = ranked_v1(store, plan, sort=sort, limit=None)
    with target.open("x", encoding="utf-8") as out:
        out.write(_compact({"schema": "research-campaign-settings-v1", "campaign_hash": plan.campaign_hash, "sort": sort,
                            "evidence": evidence_v1(plan), "rows": ranked["matched"]}) + "\n")
        for row in ranked["rows"]:
            out.write(_compact(row) + "\n")
    return int(ranked["matched"])


def export_lines_v1(store: CampaignStoreV1, plan: PlanV1) -> Iterator[str]:
    """Every evaluated setting as one JSON line each, in the order of the parts, not ranked. One part is held at a time, so
    millions of settings need no more memory than a few thousand."""
    rows = store.status(plan.campaign_hash)["completed"]
    yield _compact({"schema": "research-campaign-settings-v1", "campaign_hash": plan.campaign_hash, "sort": None,
                    "evidence": evidence_v1(plan), "rows": rows}) + "\n"
    maxima = store.maxima(plan.campaign_hash)
    for d, s, part in _scan(store, plan):
        scores = part["score"] if "score" in part else np.full(part["index"].size, -np.inf)
        yield "".join(_compact(_setting(plan, d, s, int(index), metrics, int(reasons), float(score), maxima)) + "\n"
                      for index, metrics, reasons, score in zip(part["index"], part["metrics"], part["reasons"], scores, strict=True))


def main(argv: list[str]) -> int:
    """The background process of :func:`spawn_v1`: ``STORE CAMPAIGN_HASH``. SIGTERM pauses the campaign."""
    import signal

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        status = run_v1(CampaignStoreV1(Path(argv[0])), argv[1], stop=stop)
    except (CampaignError, CampaignRefused) as error:
        print(error.code, file=sys.stderr)
        return 1
    print(_compact(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
