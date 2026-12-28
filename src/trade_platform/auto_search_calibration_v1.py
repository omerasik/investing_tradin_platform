"""How often the whole automatic search raises a false alarm, and how often it finds a planted edge (A-11).

``SYNTHETIC``, ``RESEARCH_ONLY``. The audit of 2026-12-26 found that the chance of luck of the automatic search was too small: the
search learns from its own results, and the test did not know it (8.6 % false alarms at 5 %, on 221 sets). The remedy in
``auto_search_v1`` is to judge the best of the list once on time that the search never read. This module measures that remedy
the only way it can be measured: it runs the **whole** learning search, every round with its mutations of the best so far, on
invented markets of declared kinds (``calibration_markets_v1``), then the confirmation, and counts.

The protocol is a file (``scripts/auto_search_calibration.json``) whose hash is recorded before its acceptance stage is run.
Development and acceptance draw their markets from different seeds, so what was tuned on the first cannot have been tuned on the
second. The intervals are exact (Clopper and Pearson).

For each set it also records the smallest chance of luck of the list itself, which is the procedure the audit measured, on the
same markets; the two are directly comparable.
"""

from __future__ import annotations

import json
import tempfile
import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from math import exp, lgamma, log
from pathlib import Path
from typing import Any, Final

import numpy as np

PROTOCOL_SCHEMA_V1: Final = "auto-search-calibration-protocol-v1"
#: v2 (A-11, second part): the corrected confirmation (``auto-search-plan-v5``), new seeds, every null kind gated alone, the power on
#: planted edges gated, and the counted statistic is the chance of the candidates that can pass (``judged_p``).
PROTOCOL_SCHEMA_V2: Final = "auto-search-calibration-protocol-v2"
RESULT_SCHEMA_V1: Final = "auto-search-calibration-result-v1"
_NOW: Final = datetime(2026, 12, 27, tzinfo=UTC)


class CalibrationError(ValueError):
    """The protocol cannot be used."""


# -- exact intervals ---------------------------------------------------------------------------------------------------


def _binomial_cdf(k: int, n: int, p: float) -> float:
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    logs = [lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1) + i * log(p) + (n - i) * log(1 - p) for i in range(k + 1)]
    top = max(logs)
    return min(1.0, exp(top) * sum(exp(value - top) for value in logs))


def clopper_pearson_v1(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    """Exact two-sided interval for a share of ``k`` in ``n``."""
    if not 0 <= k <= n or n < 1 or not 0 < confidence < 1:
        raise CalibrationError("interval_out_of_range")
    tail = (1 - confidence) / 2

    def solve(target: float, kk: int) -> float:
        low, high = 0.0, 1.0
        for _ in range(100):
            middle = (low + high) / 2
            low, high = (middle, high) if _binomial_cdf(kk, n, middle) > target else (low, middle)
        return (low + high) / 2

    lower = 0.0 if k == 0 else solve(1 - tail, k - 1)
    upper = 1.0 if k == n else solve(tail, k)
    return lower, upper


# -- the protocol ------------------------------------------------------------------------------------------------------


def protocol_hash_v1(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def load_protocol_v1(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    protocol = json.loads(raw)
    if not isinstance(protocol, dict) or protocol.get("schema") not in (PROTOCOL_SCHEMA_V1, PROTOCOL_SCHEMA_V2):
        raise CalibrationError("protocol_unknown")
    if protocol["schema"] == PROTOCOL_SCHEMA_V2 and not protocol.get("seed_salt"):
        raise CalibrationError("protocol_without_its_own_seeds")
    if protocol["schema"] == PROTOCOL_SCHEMA_V2 and not (protocol.get("markets") and protocol.get("plan_identity")):
        raise CalibrationError("protocol_without_its_versions")
    from .calibration_markets_v1 import kind_v1

    for name, raw_kind in {**protocol["null_kinds"], **protocol["edge_kinds"]}.items():
        kind = kind_v1(raw_kind)
        if kind.null is not (name in protocol["null_kinds"]):
            raise CalibrationError("an_edge_kind_among_the_null_kinds")
    return protocol, protocol_hash_v1(raw)


def dataset_seed_v1(stage: str, kind: str, index: int, salt: str | None = None) -> int:
    """The seed of one invented set. A protocol with a ``seed_salt`` draws other markets than every earlier one."""
    text = f"{stage}|{kind}|{index}" if salt is None else f"{salt}|{stage}|{kind}|{index}"
    return int.from_bytes(sha256(text.encode()).digest()[:8], "big") >> 1


def tasks_v1(protocol: Mapping[str, Any], stage: str) -> list[tuple[str, str, int]]:
    terms = protocol["stages"][stage]
    return ([(stage, name, i) for name in protocol["null_kinds"] for i in range(terms["null_sets_per_kind"])]
            + [(stage, name, i) for name in protocol["edge_kinds"] for i in range(terms["edge_sets_per_kind"])])


# -- one set -----------------------------------------------------------------------------------------------------------


def run_one_v1(protocol: Mapping[str, Any], stage: str, kind_name: str, index: int) -> dict[str, Any]:
    """The whole search on one invented set, then its one confirmation."""
    from .auto_search_v1 import PLAN_IDENTITY_V2, AutoSearchV1, plan_v1
    from .calibration_markets_v1 import (
        CALIBRATION_MARKETS_VERSION_V1,
        calibration_markets_v1,
        kind_v1,
    )
    from .rule_strategy_engine_v1 import CostAssumptionsV1

    # A protocol names the markets and the search it was written for; others would give figures it never promised.
    if protocol.get("markets") != CALIBRATION_MARKETS_VERSION_V1:
        raise CalibrationError("markets_of_another_version")
    if protocol.get("plan_identity") != PLAN_IDENTITY_V2:
        raise CalibrationError("search_of_another_version")
    started, cpu = time.perf_counter(), time.process_time()
    terms, kinds = protocol["search"], {**protocol["null_kinds"], **protocol["edge_kinds"]}
    kind, seed = kind_v1(kinds[kind_name]), dataset_seed_v1(stage, kind_name, index, protocol.get("seed_salt"))
    markets = calibration_markets_v1(kind, seed=seed, bars=terms["bars"])
    bars = markets[0].bars
    (first, last), (confirm_first, confirm_last) = terms["search_bars"], terms["confirmation_bars"]
    costs = CostAssumptionsV1(*(Decimal(value) for value in terms["costs"]))
    plan = plan_v1(markets, synthetic=True, start=bars.open_at[first], stop=bars.close_at[last - 1], confirm_start=bars.open_at[confirm_first],
                   confirm_stop=bars.close_at[confirm_last - 1], confirm_after=terms["rounds"], candidates=terms["candidates"],
                   confirm_blocks=terms["confirmation_blocks"], alpha=Decimal(terms["alpha"]), costs=costs, cost_stress=Decimal(terms["cost_stress"]),
                   risk_percent=Decimal(terms["risk_percent"]), minimum_trades=terms["minimum_trades"], strategies=terms["strategies"],
                   settings=terms["settings"], seed=seed % 2_147_483_647, draws=terms["draws"])
    with tempfile.TemporaryDirectory() as folder:
        # Invented markets that nobody ever saw: this is the first use of their confirmation time.
        search = AutoSearchV1(plan, markets, Path(folder), details=0, open_confirmation=lambda _: 1)
        report: dict[str, Any] | None = None
        for _ in range(terms["rounds"]):
            report = search.round(lambda: _NOW) or report
        stored = sum(path.stat().st_size for path in Path(folder).iterdir())
    assert report is not None  # nosec B101 - at least one round ran
    confirmation = report["confirmation"]
    screening = min((row["chance_of_luck"] for row in report["board"]), default=1.0)
    best = min(confirmation["candidates"], key=lambda row: row["adjusted_p_value"], default=None)
    judged = [row["adjusted_p_value"] for row in confirmation["candidates"] if row.get("judgeable", True)]
    return {"schema": RESULT_SCHEMA_V1, "stage": stage, "kind": kind_name, "index": index, "null": kind.null, "seed": seed,
            "rounds": report["rounds"], "strategies": report["strategies"], "settings": report["settings"],
            "screening_min_p": screening, "family_p": confirmation["family_p_value"], "level": confirmation["level"],
            "verdict": confirmation["verdict"], "candidates": len(confirmation["candidates"]),
            "best_t": None if best is None else best["t_value"], "judged_p": min(judged, default=None), "judgeable": len(judged),
            "seconds": round(time.perf_counter() - started, 2), "cpu_seconds": round(time.process_time() - cpu, 2), "stored_bytes": stored,
            "peak_rss_mb": round(_peak_rss_mb(), 1)}


def _peak_rss_mb() -> float:
    try:
        import resource
    except ImportError:  # not on every system
        return float("nan")
    return float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1024


# -- the block test on its own -----------------------------------------------------------------------------------------


def strategy_returns_v1(kind: str, rng: np.random.Generator, bars: int) -> np.ndarray:
    """Returns of a position that is right on average zero: invented kinds of many small gains and rare large losses, and others."""
    if kind == "normal":
        return rng.standard_normal(bars)
    if kind == "t3":
        return np.asarray(rng.standard_t(3, bars) / np.sqrt(3))
    if kind.startswith("crash_"):  # a gain on most bars, a loss of 1 with the chance given
        chance = float(kind.split("_")[1])
        return np.where(rng.random(bars) < chance, -1.0, chance / (1 - chance))
    if kind.startswith("jackpot_"):
        chance = float(kind.split("_")[1])
        return np.where(rng.random(bars) < chance, 1.0, -chance / (1 - chance))
    if kind == "partly_invested_crash":  # in the market a third of the time, with rare large losses while in
        inside = rng.random(bars) < 0.3
        return np.where(inside, np.where(rng.random(bars) < 0.01, -1.0, 0.01 / 0.99), 0.0)
    raise CalibrationError("kind_unknown")


def block_test_v1(kind: str, *, sets: int, bars: int, blocks: int, draws: int, seed: int) -> dict[str, Any]:
    """False alarms of the old block test and of the studentized one on one candidate whose mean is zero, at 5 %."""
    from .search_statistics_v1 import MaxTestV1, StudentizedMaxTestV1, block_score_v1

    rng = np.random.default_rng(seed)
    sums = np.stack([strategy_returns_v1(kind, rng, bars)[: bars // blocks * blocks].reshape(blocks, -1).sum(axis=1) for _ in range(sets)], axis=1)
    old, new = MaxTestV1(seed=seed + 1, draws=draws, blocks=blocks), StudentizedMaxTestV1(seed=seed + 2, draws=draws, blocks=blocks)
    old_p = np.array([old.p_values(block_score_v1(sums[:, [j]]), old.maxima(sums[:, [j]]))[0] for j in range(sets)])
    new_p = np.array([new.adjusted_p_values(sums[:, [j]])[0] for j in range(sets)])
    out = {"kind": kind, "sets": sets, "bars": bars, "blocks": blocks, "draws": draws}
    for name, p in (("old", old_p), ("studentized", new_p)):
        k = int((p <= 0.05).sum())
        out[name] = {"false_alarms": k, "share": k / sets, "interval": clopper_pearson_v1(k, sets)}
    return out


# -- counting ----------------------------------------------------------------------------------------------------------


def _share(hits: int, n: int) -> dict[str, Any]:
    low, high = clopper_pearson_v1(hits, n) if n else (None, None)
    return {"hits": hits, "sets": n, "share": hits / n if n else None, "interval_95": [low, high]}


def summary_v1(protocol: Mapping[str, Any], results: Iterable[Mapping[str, Any]], stage: str) -> dict[str, Any]:
    """Counts at the nominal level; the acceptance asks the upper end of the interval of all null sets together."""
    nominal = float(protocol["nominal_level"])
    rows = [row for row in results if row.get("stage") == stage]
    wanted = set(tasks_v1(protocol, stage))
    seen = {(row["stage"], row["kind"], row["index"]) for row in rows}
    null = [row for row in rows if row["null"]]
    counted = protocol.get("statistic", "family_p")  # v2 counts the chance of the candidates that can pass

    def hit(row: Mapping[str, Any]) -> bool:
        return row[counted] is not None and row[counted] <= nominal

    out: dict[str, Any] = {"stage": stage, "complete": wanted <= seen, "missing": len(wanted - seen), "nominal_level": nominal,
                           "statistic": counted, "kinds": {}}
    for name in [*protocol["null_kinds"], *protocol["edge_kinds"]]:
        some = [row for row in rows if row["kind"] == name]
        out["kinds"][name] = {"null": name in protocol["null_kinds"],
                              "confirmation": _share(sum(hit(row) for row in some), len(some)),
                              "passed_with_profit": _share(sum(row["verdict"] == "PASSED_LEVEL" for row in some), len(some)),
                              "judgeable_candidates_mean": float(np.mean([row.get("judgeable", row.get("candidates", 0)) for row in some])) if some else None,
                              "screening_of_the_list": _share(sum(row["screening_min_p"] <= nominal for row in some), len(some))}
    hits = sum(hit(row) for row in null)
    out["null_together"] = {"confirmation": _share(hits, len(null)),
                            "screening_of_the_list": _share(sum(row["screening_min_p"] <= nominal for row in null), len(null))}
    accept = protocol["acceptance"]
    upper = out["null_together"]["confirmation"]["interval_95"][1]
    gates = {"together": bool(out["complete"] and len(null) >= accept["min_null_sets"] and upper is not None
                              and upper <= float(accept["upper_interval_at_most"]))}
    if "per_null_kind" in accept:  # every null kind alone (v2)
        alone = accept["per_null_kind"]
        for name in protocol["null_kinds"]:
            share = out["kinds"][name]["confirmation"]
            gates[f"null:{name}"] = bool(share["sets"] >= alone["min_sets"] and share["interval_95"][1] is not None
                                         and share["interval_95"][1] <= float(alone["upper_interval_at_most"]))
    for name, bound in accept.get("power", {}).items():  # a planted edge must be found: rejecting everything does not pass
        share = out["kinds"][name]["confirmation"]
        gates[f"power:{name}"] = bool(share["sets"] and share["interval_95"][0] >= float(bound))
    out["gates"], out["accepted"] = gates, all(gates.values())
    seconds = [row["seconds"] for row in rows]
    cpu = [row.get("cpu_seconds", row["seconds"]) for row in rows]
    out["cost"] = {"sets": len(rows), "seconds_mean": float(np.mean(seconds)) if seconds else None, "seconds_total": float(np.sum(seconds)),
                   "cpu_seconds_total": float(np.sum(cpu)), "peak_rss_mb": max((row.get("peak_rss_mb", 0.0) for row in rows), default=None),
                   "settings_mean": float(np.mean([row["settings"] for row in rows])) if rows else None,
                   "stored_bytes_mean": float(np.mean([row["stored_bytes"] for row in rows])) if rows else None}
    return out


def read_results_v1(path: Path, protocol_hash: str) -> list[dict[str, Any]]:
    """The results of a file, which must all belong to this protocol."""
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if rows and rows[0].get("protocol_hash") != protocol_hash:
        raise CalibrationError("results_of_another_protocol")
    return rows[1:]


def header_v1(protocol_hash: str) -> dict[str, Any]:
    return {"schema": RESULT_SCHEMA_V1, "protocol_hash": protocol_hash}


__all__ = [
    "PROTOCOL_SCHEMA_V1",
    "PROTOCOL_SCHEMA_V2",
    "RESULT_SCHEMA_V1",
    "CalibrationError",
    "block_test_v1",
    "clopper_pearson_v1",
    "dataset_seed_v1",
    "header_v1",
    "load_protocol_v1",
    "read_results_v1",
    "run_one_v1",
    "strategy_returns_v1",
    "summary_v1",
    "tasks_v1",
]

