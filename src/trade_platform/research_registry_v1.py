"""One register of which prices of which markets research has already used, meant to be shared by every engine (A-3).

``RESEARCH_ONLY``. Before this register each ledger file counted for itself: a new file began at one, and the automatic
search, the studies on Bybit prices, the campaigns and the trials did not see each other. One file now holds every use, and a
new use gets its standing from all of them.

Who writes to it today: the campaigns and fixed-rule trials of ``alpha_discovery_v1`` (through their ledger, which also copies
in the openings it holds from before) and the automatic search (its search and its one confirmation). The forward tracking, the
Bybit studies of the Strategy Lab and the investment trial are present only through their documented past
(:data:`DOCUMENTED_V1`); a new use by them is not yet recorded here, so for their markets the register is a lower bound.

What is recorded
----------------
A *use* is one experiment (by its identity hash) looking at one market over one period for one purpose:

* ``ACQUIRED``: the prices were fetched. That is not research and never counts as a look.
* ``INSPECTED``: a person or a page looked at them without a declared test.
* ``SEARCHED``: a search or a first window learned from them. Time that one experiment searched can never confirm another.
* ``EVALUATED``: a declared test looked at them once.
* ``CONFIRMED``: a confirmation of candidates chosen elsewhere looked at them once.
* ``TRACKED``: forward tracking judges a fixed rule on them.

Markets are recorded by their *economic* instrument, so that the perpetual BTCUSDT of Binance and that of Bybit are one:
an alias that the register does not know is refused, never guessed. Periods are half-open, ``[start, stop)``, in UTC; any
overlap counts, also a partial one, and the report says how large it is.

What it answers
---------------
:meth:`ResearchRegistryV1.standing` says for a market and a period, leaving out the asking experiment itself:

* ``RESERVED``: the time is kept back, for example the untouched holdout; no use there is counted as research, none gets a level.
* ``UNKNOWN``: part of the period lies before the time from which this register knows every use (``complete_since``) and is not
  attested as untouched. Nobody can say it was unused, so no claim of independence is possible there, and no level.
* ``SEARCHED``: another experiment searched or inspected overlapping time. It cannot confirm anything there.
* ``USED``: other experiments tested overlapping time; the next one is the ``ordinal``-th and gets ``alpha / (k (k + 1))``, the
  rule of ``alpha_discovery_v1``.
* ``UNUSED``: nothing overlaps, and the time is known: the first use.

A test that claims independence records its use with ``independent=True``: the standing is then checked inside the same
transaction that records it, so time that another process searched a moment before is refused, never tested.

Uses recorded from documents of the past (``DOCUMENTED``) are lower bounds: they make a period used, never complete.

Integrity
---------
Every change is one SQLite transaction (``BEGIN IMMEDIATE``, write-ahead log), so processes that write at the same time
cannot lose a record and an interrupted write leaves nothing behind. A use is identified by the hash of what it is; recording
it again changes nothing, and recording something else under the same identity is refused and kept in ``conflict`` for a
person. Counts of evaluations are added step by step (for example a round of a search) and each step only once. Nothing is
ever deleted. :func:`export_registry_v1` writes everything as one checked document, and :func:`import_registry_v1` brings it
into another register with the same rules, so a recovery never doubles a use and never forgets one. Every imported row is
checked again as if it were recorded here (known purpose, a known instrument, its identity, no look at reserved time). The hash
of an export proves that it was not damaged, not who made it: import only exports of your own. A register that already has
uses keeps the *later* of the two times from which a register knew every use, so a merge never makes unknown time known.
The reserved holdout of :data:`RESERVED_V1` is part of every register from its first opening.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Final

REGISTRY_VERSION_V1: Final = "research-registry-v1"
EXPORT_SCHEMA_V1: Final = "research-registry-export-v1"
REGISTRY_VARIABLE_V1: Final = "TRADE_PLATFORM_RESEARCH_REGISTRY"
PURPOSES_V1: Final[Mapping[str, str]] = {
    "ACQUIRED": "The prices were fetched; no research.",
    "INSPECTED": "Looked at without a declared test.",
    "SEARCHED": "A search or a first window learned from them.",
    "EVALUATED": "A declared test looked at them once.",
    "CONFIRMED": "A confirmation of candidates chosen elsewhere looked at them once.",
    "TRACKED": "Forward tracking judges a fixed rule on them.",
}
#: Purposes after which the time cannot confirm anything for another experiment.
LEARNED_FROM_V1: Final = frozenset({"INSPECTED", "SEARCHED"})
PROVENANCES_V1: Final = frozenset({"RECORDED", "DOCUMENTED", "IMPORTED"})
STANDINGS_V1: Final[Mapping[str, str]] = {
    "RESERVED": "This time is kept back (a holdout); only its owner's separate decision opens it.",
    "UNKNOWN": "Part of this time lies before the register knew every use, and nobody attested that it was untouched.",
    "SEARCHED": "Another experiment searched or inspected overlapping time; it cannot confirm anything here.",
    "USED": "Other experiments tested overlapping time; the level is stricter.",
    "UNUSED": "No use overlaps, and the time is known.",
}
#: Aliases of the economic instruments that research here has used. Other names are refused until they are added.
INSTRUMENTS_V1: Final[Mapping[str, str]] = {
    **{alias: f"crypto-perpetual:{coin}-USDT" for coin in ("BTC", "ETH", "SOL")
       for alias in (f"{coin}USDT", f"binance-um:{coin}USDT", f"bybit-linear:{coin}USDT", f"{coin}-USDT-PERP", f"{coin}USDT perpetual, Binance")},
    **{f"us-equity:{symbol}": f"us-equity:{symbol}" for symbol in (
        "AAPL", "ABBV", "ABNB", "AMZN", "CSCO", "GOOGL", "JNJ", "JPM", "KO", "MA", "META", "MSFT", "NFLX", "NVDA", "PG", "PYPL", "TSLA",
        "UBER", "V", "XOM", "SPY")},
}


class RegistryError(ValueError):
    """``code`` is one word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _alias(name: str) -> str:
    return "".join(name.split()).casefold()


def _at(value: datetime) -> str:
    if value.tzinfo is None:
        raise RegistryError("time_without_zone")
    return value.astimezone(UTC).isoformat()


def _hash(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class UseV1:
    experiment: str  # the identity hash of the experiment, or a documented name for one of the past
    kind: str  # the engine, e.g. alpha-discovery-v1
    instrument: str  # an alias; stored as its economic instrument
    start: datetime
    stop: datetime
    purpose: str
    provenance: str = "RECORDED"
    dataset: str | None = None  # the hash of the prices, where known
    note: str = ""


@dataclass(frozen=True, slots=True)
class StandingV1:
    instrument: str
    start: datetime
    stop: datetime
    standing: str
    ordinal: int | None  # which use the asker would be; None where it cannot be known
    experiments: int  # other experiments with overlapping uses
    evaluations: int  # their counted evaluations, a lower bound
    uses: tuple[dict[str, Any], ...]

    def level(self, alpha: float) -> float | None:
        """What a test may spend here; ``None`` where the time cannot give a claim."""
        if self.ordinal is None or self.standing in {"RESERVED", "UNKNOWN", "SEARCHED"}:
            return None
        return alpha / (self.ordinal * (self.ordinal + 1))

    def payload(self) -> dict[str, Any]:
        return {"instrument": self.instrument, "window": [_at(self.start), _at(self.stop)], "standing": self.standing, "ordinal": self.ordinal,
                "experiments": self.experiments, "evaluations": self.evaluations, "uses": list(self.uses)}


class ResearchRegistryV1:
    def __init__(self, path: Path, *, now: datetime) -> None:
        """A new file knows every use only from ``now`` on; one that exists keeps the time it was begun with."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(self.path, timeout=120, isolation_level=None)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS alias (alias TEXT PRIMARY KEY, instrument TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS use (
                    use_id TEXT PRIMARY KEY, experiment TEXT NOT NULL, kind TEXT NOT NULL, instrument TEXT NOT NULL,
                    start_at TEXT NOT NULL, stop_at TEXT NOT NULL, purpose TEXT NOT NULL, provenance TEXT NOT NULL,
                    dataset TEXT, note TEXT NOT NULL, recorded_at TEXT NOT NULL, standing TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS use_by_instrument ON use (instrument, start_at, stop_at);
                CREATE TABLE IF NOT EXISTS count (
                    use_id TEXT NOT NULL REFERENCES use(use_id), step TEXT NOT NULL, evaluations INTEGER NOT NULL CHECK (evaluations >= 0),
                    PRIMARY KEY (use_id, step));
                CREATE TABLE IF NOT EXISTS attestation (
                    attestation_id TEXT PRIMARY KEY, instrument TEXT NOT NULL, start_at TEXT NOT NULL, stop_at TEXT NOT NULL,
                    statement TEXT NOT NULL, source TEXT NOT NULL, recorded_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reservation (
                    reservation_id TEXT PRIMARY KEY, instrument TEXT NOT NULL, start_at TEXT NOT NULL, stop_at TEXT NOT NULL,
                    statement TEXT NOT NULL, source TEXT NOT NULL, recorded_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS conflict (id INTEGER PRIMARY KEY AUTOINCREMENT, what TEXT NOT NULL, existing TEXT, offered TEXT NOT NULL,
                    found_at TEXT NOT NULL);
            """)
        with self._open() as db:
            db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('version', ?)", (REGISTRY_VERSION_V1,))
            if db.execute("SELECT value FROM meta WHERE key = 'version'").fetchone()[0] != REGISTRY_VERSION_V1:
                raise RegistryError("register_of_another_version")
            db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('complete_since', ?)", (_at(now),))
            db.executemany("INSERT OR IGNORE INTO alias (alias, instrument) VALUES (?, ?)", [(_alias(a), i) for a, i in INSTRUMENTS_V1.items()])
        for item in RESERVED_V1:  # the holdout is kept back in every register, not only in one that was given the documented past
            self.reserve(item["instrument"], _day(item["start"]), _day(item["stop"]), statement=item["statement"], source=item["source"], now=now)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """One transaction: everything inside is stored together, or nothing."""
        with closing(sqlite3.connect(self.path, timeout=120, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    @property
    def complete_since(self) -> datetime:
        with self._open() as db:
            return datetime.fromisoformat(db.execute("SELECT value FROM meta WHERE key = 'complete_since'").fetchone()[0])

    # -- names -------------------------------------------------------------------------------------------------------

    def add_alias(self, alias: str, instrument: str) -> None:
        """Another name for an instrument. A name that already means another instrument is refused."""
        with self._open() as db:
            row = db.execute("SELECT instrument FROM alias WHERE alias = ?", (_alias(alias),)).fetchone()
            if row is not None and row[0] != instrument:
                raise RegistryError("alias_names_another_instrument")
            if db.execute("SELECT 1 FROM alias WHERE instrument = ?", (instrument,)).fetchone() is None:
                raise RegistryError("instrument_unknown")  # a new name for a market the register knows; never a market without a past
            db.execute("INSERT OR IGNORE INTO alias (alias, instrument) VALUES (?, ?)", (_alias(alias), instrument))

    @staticmethod
    def _instrument(db: sqlite3.Connection, alias: str) -> str:
        row = db.execute("SELECT instrument FROM alias WHERE alias = ?", (_alias(alias),)).fetchone()
        if row is None:
            raise RegistryError("instrument_unknown")
        return str(row[0])

    def instrument(self, alias: str) -> str:
        with self._open() as db:
            return self._instrument(db, alias)

    # -- standing ----------------------------------------------------------------------------------------------------

    def standing(self, alias: str, start: datetime, stop: datetime, *, experiment: str | None = None) -> StandingV1:
        with self._open() as db:
            return self._standing(db, alias, start, stop, experiment)

    def _standing(self, db: sqlite3.Connection, alias: str, start: datetime, stop: datetime, experiment: str | None) -> StandingV1:
        if start >= stop:
            raise RegistryError("window_is_empty")
        instrument, first, last = self._instrument(db, alias), _at(start), _at(stop)
        rows = db.execute(
            "SELECT u.use_id, u.experiment, u.kind, u.start_at, u.stop_at, u.purpose, u.provenance, (SELECT SUM(evaluations) FROM count c WHERE c.use_id = u.use_id) "
            "FROM use u WHERE u.instrument = ? AND u.purpose <> 'ACQUIRED' AND u.start_at < ? AND u.stop_at > ? AND (? IS NULL OR u.experiment <> ?) "
            "ORDER BY u.start_at, u.use_id", (instrument, last, first, experiment, experiment)).fetchall()
        uses = []
        for _, other, kind, a, b, purpose, provenance, evaluations in rows:
            overlap = (min(stop, datetime.fromisoformat(b)) - max(start, datetime.fromisoformat(a))) / (stop - start)
            uses.append({"experiment": other, "kind": kind, "window": [a, b], "purpose": purpose, "provenance": provenance,
                         "evaluations": None if evaluations is None else int(evaluations), "overlap": round(overlap, 6)})
        since = datetime.fromisoformat(db.execute("SELECT value FROM meta WHERE key = 'complete_since'").fetchone()[0])
        unknown = start < since and not self._attested(db, instrument, start, min(stop, since))
        tested = {use["experiment"] for use in uses}
        reserved = db.execute("SELECT COUNT(*) FROM reservation WHERE instrument = ? AND start_at < ? AND stop_at > ?", (instrument, last, first)).fetchone()[0]
        if reserved:
            standing, ordinal = "RESERVED", None
        elif unknown:
            standing, ordinal = "UNKNOWN", None
        elif any(use["purpose"] in LEARNED_FROM_V1 for use in uses):
            standing, ordinal = "SEARCHED", None
        else:
            standing, ordinal = ("USED" if tested else "UNUSED"), len(tested) + 1
        return StandingV1(instrument, start, stop, standing, ordinal, len(tested), sum(use["evaluations"] or 0 for use in uses), tuple(uses))

    @staticmethod
    def _attested(db: sqlite3.Connection, instrument: str, start: datetime, stop: datetime) -> bool:
        """Whether attestations of untouched time cover ``[start, stop)`` without a gap."""
        covered = start
        for a, b in db.execute("SELECT start_at, stop_at FROM attestation WHERE instrument = ? AND stop_at > ? ORDER BY start_at",
                               (instrument, _at(start))).fetchall():
            if datetime.fromisoformat(a) > covered:
                break
            covered = max(covered, datetime.fromisoformat(b))
            if covered >= stop:
                return True
        return covered >= stop

    # -- recording ---------------------------------------------------------------------------------------------------

    def record(self, use: UseV1, *, now: datetime, independent: bool = False) -> StandingV1:
        """Record a use and return the standing the time had for it before it was recorded. Recording it again returns the
        standing it had the first time and changes nothing. With ``independent`` the use is refused, and not recorded, unless
        that standing is ``USED`` or ``UNUSED``: checked and recorded in one transaction."""
        with self._open() as db:
            return self._record(db, use, now, independent)

    def _record(self, db: sqlite3.Connection, use: UseV1, now: datetime, independent: bool = False) -> StandingV1:
        if use.purpose not in PURPOSES_V1 or use.provenance not in PROVENANCES_V1 or not use.experiment or not use.kind:
            raise RegistryError("use_unknown")
        instrument = self._instrument(db, use.instrument)
        if use.start >= use.stop:
            raise RegistryError("window_is_empty")
        key = {"experiment": use.experiment, "instrument": instrument, "window": [_at(use.start), _at(use.stop)], "purpose": use.purpose}
        use_id = _hash(key)
        offered = {**key, "kind": use.kind, "dataset": use.dataset}
        row = db.execute("SELECT kind, dataset, standing FROM use WHERE use_id = ?", (use_id,)).fetchone()
        if row is not None:
            if [row[0], row[1]] != [use.kind, use.dataset]:
                self._conflict(db, "use", {**key, "kind": row[0], "dataset": row[1]}, offered, now)
            first = _standing_from(json.loads(row[2]))
            _independent(first, independent)
            return first
        standing = self._standing(db, use.instrument, use.start, use.stop, use.experiment)
        if standing.standing == "RESERVED" and use.purpose != "ACQUIRED":
            raise RegistryError("time_is_reserved")  # fetching kept-back prices is allowed; looking at them is not
        _independent(standing, independent)
        stored = {**standing.payload(), "start": _at(standing.start), "stop": _at(standing.stop)}
        stored.pop("window")
        db.execute("INSERT INTO use (use_id, experiment, kind, instrument, start_at, stop_at, purpose, provenance, dataset, note, recorded_at, standing) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (use_id, use.experiment, use.kind, instrument, _at(use.start), _at(use.stop), use.purpose, use.provenance, use.dataset, use.note,
                    _at(now), json.dumps(stored, sort_keys=True)))
        return standing

    def recorded(self, use: UseV1) -> StandingV1 | None:
        """The standing a recorded use had when it was first recorded, or ``None``."""
        with self._open() as db:
            instrument = self._instrument(db, use.instrument)
            key = {"experiment": use.experiment, "instrument": instrument, "window": [_at(use.start), _at(use.stop)], "purpose": use.purpose}
            row = db.execute("SELECT standing FROM use WHERE use_id = ?", (_hash(key),)).fetchone()
        return None if row is None else _standing_from(json.loads(row[0]))

    def count(self, use: UseV1, step: str, evaluations: int, *, now: datetime) -> None:
        """Add the evaluations of one step (for example a round) to a recorded use; the same step twice is counted once."""
        if evaluations < 0:
            raise RegistryError("count_out_of_range")
        with self._open() as db:
            self._count(db, use, step, evaluations, now)

    def _count(self, db: sqlite3.Connection, use: UseV1, step: str, evaluations: int, now: datetime) -> None:
        instrument = self._instrument(db, use.instrument)
        use_id = _hash({"experiment": use.experiment, "instrument": instrument, "window": [_at(use.start), _at(use.stop)], "purpose": use.purpose})
        if db.execute("SELECT 1 FROM use WHERE use_id = ?", (use_id,)).fetchone() is None:
            raise RegistryError("use_not_recorded")
        row = db.execute("SELECT evaluations FROM count WHERE use_id = ? AND step = ?", (use_id, step)).fetchone()
        if row is not None:
            if int(row[0]) != evaluations:
                self._conflict(db, "count", {"use_id": use_id, "step": step, "evaluations": int(row[0])}, {"use_id": use_id, "step": step, "evaluations": evaluations}, now)
            return
        db.execute("INSERT INTO count (use_id, step, evaluations) VALUES (?, ?, ?)", (use_id, step, evaluations))

    def attest_untouched(self, alias: str, start: datetime, stop: datetime, *, statement: str, source: str, now: datetime) -> None:
        """Record that nobody used this time, with who says so. It only ever lets a period before ``complete_since`` be known."""
        if not statement or not source or start >= stop:
            raise RegistryError("attestation_incomplete")
        with self._open() as db:
            instrument = self._instrument(db, alias)
            used = db.execute("SELECT COUNT(*) FROM use WHERE instrument = ? AND purpose <> 'ACQUIRED' AND start_at < ? AND stop_at > ?",
                              (instrument, _at(stop), _at(start))).fetchone()[0]
            if used:
                raise RegistryError("time_with_uses_cannot_be_untouched")
            key = {"instrument": instrument, "window": [_at(start), _at(stop)], "statement": statement, "source": source}
            db.execute("INSERT OR IGNORE INTO attestation (attestation_id, instrument, start_at, stop_at, statement, source, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (_hash(key), instrument, _at(start), _at(stop), statement, source, _at(now)))

    def reserve(self, alias: str, start: datetime, stop: datetime, *, statement: str, source: str, now: datetime) -> None:
        """Keep time back. A reservation is never lifted here; that is the owner's separate decision."""
        if not statement or not source or start >= stop:
            raise RegistryError("reservation_incomplete")
        with self._open() as db:
            instrument = self._instrument(db, alias)
            key = {"instrument": instrument, "window": [_at(start), _at(stop)], "statement": statement, "source": source}
            db.execute("INSERT OR IGNORE INTO reservation (reservation_id, instrument, start_at, stop_at, statement, source, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (_hash(key), instrument, _at(start), _at(stop), statement, source, _at(now)))

    def reservations(self) -> list[dict[str, Any]]:
        with self._open() as db:
            return [dict(zip(("instrument", "start", "stop", "statement", "source"), row, strict=True))
                    for row in db.execute("SELECT instrument, start_at, stop_at, statement, source FROM reservation ORDER BY instrument, start_at")]

    def _conflict(self, db: sqlite3.Connection, what: str, existing: Mapping[str, Any], offered: Mapping[str, Any], now: datetime) -> None:
        db.execute("INSERT INTO conflict (what, existing, offered, found_at) VALUES (?, ?, ?, ?)",
                   (what, json.dumps(dict(existing), sort_keys=True), json.dumps(dict(offered), sort_keys=True), _at(now)))
        db.execute("COMMIT")  # the conflict stays recorded for a person, the offered record does not
        db.execute("BEGIN IMMEDIATE")
        raise RegistryError(f"{what}_conflicts_with_the_record")

    # -- reading -----------------------------------------------------------------------------------------------------

    def uses(self) -> list[dict[str, Any]]:
        with self._open() as db:
            rows = db.execute("SELECT u.experiment, u.kind, u.instrument, u.start_at, u.stop_at, u.purpose, u.provenance, u.dataset, u.note, u.recorded_at, "
                              "(SELECT SUM(evaluations) FROM count c WHERE c.use_id = u.use_id), (SELECT COUNT(*) FROM count c WHERE c.use_id = u.use_id) "
                              "FROM use u ORDER BY u.instrument, u.start_at, u.experiment, u.purpose").fetchall()
        names = ("experiment", "kind", "instrument", "start", "stop", "purpose", "provenance", "dataset", "note", "recorded_at", "evaluations", "steps")
        return [dict(zip(names, row, strict=True)) for row in rows]

    def conflicts(self) -> list[dict[str, Any]]:
        with self._open() as db:
            return [{"what": what, "existing": json.loads(existing) if existing else None, "offered": json.loads(offered), "found_at": found}
                    for what, existing, offered, found in db.execute("SELECT what, existing, offered, found_at FROM conflict ORDER BY id")]


def _standing_from(stored: Mapping[str, Any]) -> StandingV1:
    return StandingV1(stored["instrument"], datetime.fromisoformat(stored["start"]), datetime.fromisoformat(stored["stop"]), stored["standing"],
                      stored["ordinal"], stored["experiments"], stored["evaluations"], tuple(stored["uses"]))


# -- documents of the past ---------------------------------------------------------------------------------------------


def _day(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


#: Uses that MASTER_ROADMAP.md records from before this register. Lower bounds: what was not written down is not here.
DOCUMENTED_V1: Final[tuple[dict[str, Any], ...]] = (
    *({"experiment": hash_, "kind": "alpha-discovery-v1", "instrument": coin, "start": "2020-01-01" if coin != "SOLUSDT" else "2020-09-01",
       "stop": "2024-08-22" if coin != "SOLUSDT" else "2024-11-07", "purpose": "SEARCHED", "evaluations": 407_856,
       "note": "P3-4 first campaign on 4-hour bars (search start = first archive month, as P3-4 reads it); validation window not opened."}
      for coin, hash_ in (("BTCUSDT", "6dbe9822e30e711f37d12a15cc3d0a32c70488edfcb6121177545f8381f1c32d"),  # pragma: allowlist secret
                          ("ETHUSDT", "b2cd7318a829e64b261a87cd89dfd84b2a499aff4d36cddaccd81b35eaafc977"),  # pragma: allowlist secret
                          ("SOLUSDT", "b9dbe950effe6b3a52882ef5c3f418a807c7077979cdb3e789541cda03386c7a"))),  # pragma: allowlist secret
    *({"experiment": "90bc7d53b50cb2ce27e2bd0e9e88399bc96caed43926d773431fd840d252999a", "kind": "fixed-rule-trial-v1", "instrument": coin,  # pragma: allowlist secret
       "start": start, "stop": stop, "purpose": purpose, "evaluations": rules, "note": note}
      for coin in ("BTCUSDT", "ETHUSDT", "SOLUSDT")
      for start, stop, purpose, rules, note in (("2020-12-01", "2024-08-22", "SEARCHED", 5, "P3-4 second attempt, first window: five fixed rules."),
                                                 ("2024-11-08", "2026-07-31", "EVALUATED", 1, "P3-4 second attempt, second window: opened once for the momentum rule."))),
    *({"experiment": "dfca53174ac302cc6b4fb0f232543675c13791f6cf8c72e71ab7e261f26f5144", "kind": "fixed-rule-trial-v1", "instrument": coin,  # pragma: allowlist secret
       "start": "2020-12-01", "stop": "2024-08-22", "purpose": "SEARCHED", "evaluations": 4,
       "note": "P3-4 third attempt (1 % risk, FTMO): four rules on the first window; the second window stayed closed."}
      for coin in ("BTCUSDT", "ETHUSDT", "SOLUSDT")),
    *({"experiment": "auto-search-plan-v1:owner-file", "kind": "auto-search-v1", "instrument": coin, "start": "2020-12-01", "stop": "2024-08-22",
       "purpose": "SEARCHED", "evaluations": 43_008,
       "note": "P4-1 automatic search under its first plan identity: 28 rounds, 448 strategies, 43,008 settings over all three markets together; "
               "the plan hash is in the owner's file only."}
      for coin in ("BTCUSDT", "ETHUSDT", "SOLUSDT")),
    *({"experiment": "bybit-development-studies:DEVELOPMENT_COST_FRAGILITY", "kind": "strategy-lab-study", "instrument": f"bybit-linear:{coin}",
       "start": start, "stop": "2026-08-18", "purpose": "SEARCHED", "evaluations": None,
       "note": "Nine recorded studies, 90 candidates, on the inaccessible research host; counts per market not recorded here."}
      for coin, start in (("BTCUSDT", "2025-11-28"), ("ETHUSDT", "2025-08-20"), ("SOLUSDT", "2025-08-20"))),
    *({"experiment": "e6c8e85427839c74c6905f0c5f3997f1aadf989f2fecef0fbb71d8147c475a46", "kind": "investment-trial-engine-v1", "instrument": f"us-equity:{symbol}",  # pragma: allowlist secret
       "start": "2024-12-26", "stop": "2026-12-24", "purpose": "EVALUATED", "evaluations": 1,
       "note": "P2-5 first investment trial, good and cheap, run once and rejected; these two years are a second look for this kind of rule."}
      for symbol in ("AAPL", "ABBV", "ABNB", "AMZN", "CSCO", "GOOGL", "JNJ", "JPM", "KO", "MA", "META", "MSFT", "NFLX", "NVDA", "PG", "PYPL", "TSLA",
                     "UBER", "V", "XOM", "SPY")),
    *({"experiment": "p2-5-reader-check-2026-12-24", "kind": "investment-trial-reader-check", "instrument": f"us-equity:{symbol}",
       "start": "2024-12-26", "stop": "2026-12-24", "purpose": "INSPECTED", "evaluations": None,
       "note": "The same share prices were read on 2026-12-24 to test the reader and the pages (scripts/investment_trial.json)."}
      for symbol in ("AAPL", "ABBV", "ABNB", "AMZN", "CSCO", "GOOGL", "JNJ", "JPM", "KO", "MA", "META", "MSFT", "NFLX", "NVDA", "PG", "PYPL", "TSLA",
                     "UBER", "V", "XOM", "SPY")),
    {"experiment": "phase1b-replay:bybit-v5-linear-btcusdt-phase1b-20260801", "kind": "phase1b-replay", "instrument": "bybit-linear:BTCUSDT",
     "start": "2026-08-01", "stop": "2026-08-03", "purpose": "INSPECTED", "evaluations": None,
     "note": "Phase 1B and 2A-0: two UTC days of BTCUSDT shown descriptively in the terminal (T1); no strategy was tested on them."},
    *({"experiment": "forward-tracking-v1:momentum-28-both", "kind": "forward-tracking-v1", "instrument": coin, "start": "2027-01-01", "stop": "2029-01-28",
       "purpose": "TRACKED", "evaluations": 1, "note": "The rejected momentum rule, unchanged, followed with virtual money and judged once after two years."}
      for coin in ("BTCUSDT", "ETHUSDT", "SOLUSDT")),
    *({"experiment": "1342e4d893c6e49f6768eb47e09fece6e8a11b4ba3bc31d81ad0a090c92ec066", "kind": "research-campaign-v1", "instrument": coin,  # pragma: allowlist secret
       "start": start, "stop": stop, "purpose": purpose, "evaluations": evaluations, "note": note}
      for coin in ("BTCUSDT", "ETHUSDT", "SOLUSDT")
      for start, stop, purpose, evaluations, note in (
          ("2021-06-01", "2024-08-22", "SEARCHED", 11_676, "A-6.3 acceptance campaign of 2027-01-01: 5,838 settings on 4h and 1d; exploratory only."),
          ("2020-09-01", "2021-06-01", "INSPECTED", None, "Read as warm-up of the A-6.3 acceptance campaign, not tested."))),
)


#: Time kept back by the project's safety gates (docs/current-phase.yaml): the untouched crypto holdout, up to the first day of forward tracking.
RESERVED_V1: Final[tuple[dict[str, str], ...]] = tuple(
    {"instrument": coin, "start": "2026-08-20", "stop": "2027-01-01", "statement": "Untouched holdout: not opened, evaluated or summarized.",
     "source": "docs/current-phase.yaml safety_gates"} for coin in ("BTCUSDT", "ETHUSDT", "SOLUSDT"))


def record_documented_v1(registry: ResearchRegistryV1, *, now: datetime) -> int:
    """Bring the documented uses and the reserved time into a register; again changes nothing. Returns how many uses there are."""
    for item in RESERVED_V1:
        registry.reserve(item["instrument"], _day(item["start"]), _day(item["stop"]), statement=item["statement"], source=item["source"], now=now)
    for item in DOCUMENTED_V1:
        use = UseV1(item["experiment"], item["kind"], item["instrument"], _day(item["start"]), _day(item["stop"]), item["purpose"], "DOCUMENTED",
                    note=item["note"])
        registry.record(use, now=now)
        if item["evaluations"] is not None:
            registry.count(use, "documented", int(item["evaluations"]), now=now)
    return len(DOCUMENTED_V1)


def default_registry_v1(now: datetime) -> ResearchRegistryV1:
    """The owner's register: ``TRADE_PLATFORM_RESEARCH_REGISTRY`` or ``~/.trade_platform/research-registry.sqlite``, with the documented uses."""
    path = Path(os.environ.get(REGISTRY_VARIABLE_V1) or Path.home() / ".trade_platform" / "research-registry.sqlite")
    registry = ResearchRegistryV1(path, now=now)
    record_documented_v1(registry, now=now)
    return registry


# -- moving a register -------------------------------------------------------------------------------------------------


_COLUMNS: Final[Mapping[str, tuple[str, ...]]] = {
    "meta": ("key", "value"),
    "alias": ("alias", "instrument"),
    "use": ("use_id", "experiment", "kind", "instrument", "start_at", "stop_at", "purpose", "provenance", "dataset", "note", "recorded_at", "standing"),
    "count": ("use_id", "step", "evaluations"),
    "attestation": ("attestation_id", "instrument", "start_at", "stop_at", "statement", "source", "recorded_at"),
    "reservation": ("reservation_id", "instrument", "start_at", "stop_at", "statement", "source", "recorded_at"),
}
_IDENTITY: Final[Mapping[str, int]] = {"alias": 1, "use": 1, "count": 2, "attestation": 1, "reservation": 1}  # leading key columns
_COMPARED: Final[Mapping[str, int]] = {"alias": 2, "use": 9, "count": 3, "attestation": 6, "reservation": 6}  # columns that must agree


def export_registry_v1(registry: ResearchRegistryV1) -> dict[str, Any]:
    """Everything in the register as one document that carries its own hash."""
    with registry._open() as db:
        tables = {name: [list(row) for row in db.execute(f"SELECT {', '.join(columns)} FROM {name} ORDER BY {', '.join(columns[:2])}")]  # nosec B608 - fixed names
                  for name, columns in _COLUMNS.items()}
    body = {"schema": EXPORT_SCHEMA_V1, "version": REGISTRY_VERSION_V1, "columns": {name: list(columns) for name, columns in _COLUMNS.items()}, "tables": tables}
    return {**body, "content_hash": _hash(body)}


def _independent(standing: StandingV1, independent: bool) -> None:
    if independent and standing.standing == "SEARCHED":
        raise RegistryError("time_was_searched")
    if independent and standing.standing in ("UNKNOWN", "RESERVED"):
        raise RegistryError("time_history_unknown" if standing.standing == "UNKNOWN" else "time_is_reserved")


def _checked_use(db: sqlite3.Connection, row: Sequence[Any]) -> None:
    """An imported use must be one that could have been recorded here."""
    one = dict(zip(_COLUMNS["use"], row, strict=True))
    try:
        start, stop = datetime.fromisoformat(one["start_at"]), datetime.fromisoformat(one["stop_at"])
    except (TypeError, ValueError) as error:
        raise RegistryError("export_use_invalid") from error
    known = db.execute("SELECT 1 FROM alias WHERE instrument = ?", (one["instrument"],)).fetchone() is not None
    key = {"experiment": one["experiment"], "instrument": one["instrument"], "window": [one["start_at"], one["stop_at"]], "purpose": one["purpose"]}
    if (one["purpose"] not in PURPOSES_V1 or one["provenance"] not in PROVENANCES_V1 or not known or start.tzinfo is None or start >= stop
            or _at(start) != one["start_at"] or _at(stop) != one["stop_at"] or _hash(key) != one["use_id"] or not one["experiment"] or not one["kind"]):
        raise RegistryError("export_use_invalid")


def import_registry_v1(registry: ResearchRegistryV1, document: Mapping[str, Any], *, now: datetime) -> dict[str, int]:
    """Bring an exported register in, all of it or nothing. Equal records change nothing; a different record under the same
    identity is refused before anything is added, and kept in ``conflict``. An empty register takes the time from which the
    exported one knew every use."""
    body = {key: value for key, value in document.items() if key != "content_hash"}
    if document.get("schema") != EXPORT_SCHEMA_V1 or document.get("content_hash") != _hash(body):
        raise RegistryError("export_damaged")
    if document.get("version") != REGISTRY_VERSION_V1 or document.get("columns") != {name: list(columns) for name, columns in _COLUMNS.items()}:
        raise RegistryError("export_of_another_version")
    tables = document["tables"]
    added = {name: 0 for name in _IDENTITY}
    with registry._open() as db:
        db.executemany("INSERT OR IGNORE INTO alias (alias, instrument) VALUES (?, ?)",
                       [row for row in tables["alias"] if db.execute("SELECT 1 FROM alias WHERE instrument = ?", (row[1],)).fetchone() is not None])
        for row in tables["use"]:
            _checked_use(db, row)
        new: dict[str, list[list[Any]]] = {name: [] for name in _IDENTITY}
        for name, keys in _IDENTITY.items():
            columns = _COLUMNS[name]
            where = " AND ".join(f"{column} = ?" for column in columns[:keys])
            for row in tables[name]:
                existing = db.execute(f"SELECT {', '.join(columns)} FROM {name} WHERE {where}", row[:keys]).fetchone()  # nosec B608 - fixed names
                if existing is None:
                    new[name].append(row)
                elif list(existing[:_COMPARED[name]]) != list(row[:_COMPARED[name]]):
                    registry._conflict(db, name, dict(zip(columns, existing, strict=True)), dict(zip(columns, row, strict=True)), now)
        since = dict(tables["meta"]).get("complete_since")
        try:
            theirs = datetime.fromisoformat(str(since))
        except (TypeError, ValueError) as error:
            raise RegistryError("export_damaged") from error
        ours = datetime.fromisoformat(db.execute("SELECT value FROM meta WHERE key = 'complete_since'").fetchone()[0])
        # An empty register takes the exported time; one that has uses keeps the later of the two, so no unknown time becomes known.
        if db.execute("SELECT COUNT(*) FROM use").fetchone()[0] == 0 or theirs > ours:
            db.execute("UPDATE meta SET value = ? WHERE key = 'complete_since'", (_at(theirs),))
        for name, rows in new.items():
            columns = _COLUMNS[name]
            db.executemany(f"INSERT INTO {name} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", rows)  # nosec B608 - fixed names
            added[name] = len(rows)
        if db.execute("SELECT 1 FROM use u JOIN reservation r ON r.instrument = u.instrument "
                      "WHERE u.purpose <> 'ACQUIRED' AND u.start_at < r.stop_at AND u.stop_at > r.start_at").fetchone() is not None:
            raise RegistryError("export_uses_reserved_time")  # rolled back with everything it brought

    return {"uses": added["use"], "counts": added["count"], "attestations": added["attestation"], "reservations": added["reservation"],
            "aliases": added["alias"]}


def standings_v1(registry: ResearchRegistryV1, aliases: Sequence[str], start: datetime, stop: datetime, *, experiment: str | None = None) -> list[StandingV1]:
    return [registry.standing(alias, start, stop, experiment=experiment) for alias in aliases]


def strictest_v1(standings: Iterable[StandingV1]) -> StandingV1 | None:
    """Over several markets used together: the one that allows least."""
    order = {"RESERVED": -1, "UNKNOWN": 0, "SEARCHED": 1, "USED": 2, "UNUSED": 3}
    found = list(standings)
    return min(found, key=lambda one: (order[one.standing], -(one.ordinal or 0))) if found else None


__all__ = [
    "DOCUMENTED_V1",
    "EXPORT_SCHEMA_V1",
    "INSTRUMENTS_V1",
    "LEARNED_FROM_V1",
    "PURPOSES_V1",
    "REGISTRY_VARIABLE_V1",
    "REGISTRY_VERSION_V1",
    "RESERVED_V1",
    "STANDINGS_V1",
    "RegistryError",
    "ResearchRegistryV1",
    "StandingV1",
    "UseV1",
    "default_registry_v1",
    "export_registry_v1",
    "import_registry_v1",
    "record_documented_v1",
    "standings_v1",
    "strictest_v1",
]
