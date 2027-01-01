"""Routes of the research campaigns (A-6.2): declare, preview, run, watch and read the results of a large campaign.

``RESEARCH_ONLY``; invented markets, or the recorded history of the connected folder (``TRADE_PLATFORM_HISTORY_ROOT``), whose
protected time ``campaign_data_v1`` refuses before any price is read. There is no second engine and no second identity: a declaration is the document of
``campaign_definition_v1`` and is handed on unchanged, so the terminal and ``scripts/research_campaign.py`` give the same
declaration the same identity and can share one store. A future research assistant or scheduler submits and watches campaigns
through these same routes.

A campaign runs in a process of its own (``campaign_runner_v1.spawn_v1``), one at a time, and goes on when a request or a
restart of the server ends. Reading needs the operator; starting, stopping and calculating need the writer.

The store is ``campaigns.sqlite`` in the folder of ``TRADE_PLATFORM_CAMPAIGNS``; without that folder, or without the analytics
extra, the routes say that they are not connected.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse

CAMPAIGN_FOLDER_VARIABLE_V1: Final = "TRADE_PLATFORM_CAMPAIGNS"
STORE_NAME_V1: Final = "campaigns.sqlite"
LOG_NAME_V1: Final = "campaigns.log"
#: A declaration names strategies and ranges; anything larger is not one.
MAX_DECLARATION_V1: Final = 262_144
PAGE_LIMIT_V1: Final = 100
TRADES_SHOWN_V1: Final = 200
CURVE_POINTS_V1: Final = 400

#: The invented markets the terminal offers: name and the seed that fixes its prices. None has an edge (``persistence`` 0), so
#: every good result on them is luck by construction.
TEST_MARKETS_V1: Final = tuple((f"SYN-{letter}", number) for number, letter in enumerate("ABCDEFGH", start=1))
HISTORY_BARS_V1: Final = (2_000, 5_000)
#: Bars before the declared window, for the rules to settle.
WARM_UP_BARS_V1: Final = 600


def _datasets() -> list[dict[str, Any]]:
    from .campaign_definition_v1 import TIMEFRAMES_V1
    from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1
    from .synthetic_markets_v1 import SYNTHETIC_START_V1

    found = []
    for timeframe, seconds in TIMEFRAMES_V1.items():
        for bars in HISTORY_BARS_V1:
            start = SYNTHETIC_START_V1 + timedelta(seconds=seconds * WARM_UP_BARS_V1)
            stop = min(SYNTHETIC_START_V1 + timedelta(seconds=seconds * bars), UNTOUCHED_HOLDOUT_BOUNDARY_V1)
            found.append({"timeframe": timeframe, "bars": bars, "start": start.isoformat(), "stop": stop.isoformat()})
    return found


def options_v1() -> dict[str, Any]:
    """What a campaign can be declared from, read from the library itself."""
    from .alpha_hypotheses_v1 import CONDITIONS_V1, DIRECTIONS_V1, EXITS_V1, SIGNALS_V1
    from .campaign_runner_v1 import EVIDENCE_CLASSES_V1, REASONS_V1, SORTS_V1
    from .system_process_v1 import MEASURES_V1

    def parts(library: Any) -> list[dict[str, Any]]:
        return [{"key": key, "reason": part.reason,
                 "parameters": [{"name": name, "type": use["type"], "values": list(use["values"])} for name, use in part.parameters.items()]}
                for key, part in library.items()]

    return {
        "data": "SYNTHETIC", "authority": "RESEARCH_ONLY", "processors": os.cpu_count() or 1, "measures": dict(MEASURES_V1),
        "markets": [{"market": name, "seed": seed, "persistence": "0"} for name, seed in TEST_MARKETS_V1], "datasets": _datasets(),
        "signals": parts(SIGNALS_V1), "conditions": parts(CONDITIONS_V1), "exits": parts(EXITS_V1), "directions": list(DIRECTIONS_V1),
        "sorts": list(SORTS_V1), "rejections": list(REASONS_V1), "evidence": list(EVIDENCE_CLASSES_V1),
    }


def _curve(equity: list[list[str]]) -> list[dict[str, Any]]:
    """The exact equity and its fall below the highest value so far, thinned to what a chart can show. The deepest fall of
    every stretch is kept, so thinning cannot hide one."""
    peak = 0.0
    points: list[dict[str, Any]] = []
    for at, value in equity:
        worth = float(value)
        peak = max(peak, worth)
        points.append({"at": at, "equity": worth, "drawdown": 0.0 if peak <= 0 else 1 - worth / peak})
    step = max(1, -(-len(points) // CURVE_POINTS_V1))
    out = []
    for at_start in range(0, len(points), step):
        stretch = points[at_start:at_start + step]
        out.append({**stretch[-1], "drawdown": max(p["drawdown"] for p in stretch)})
    return out


def _refusal(status: int, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": ""})


class CampaignWorkspaceV1:
    """The store of one folder, the plans already read from it and the processes started from here."""

    def __init__(self, root: Path, history_root: Path | None = None, registry_path: Path | None = None) -> None:
        from .campaign_runner_v1 import CampaignStoreV1

        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.history_root, self.registry_path = history_root, registry_path
        self.store = CampaignStoreV1(root / STORE_NAME_V1)
        self._plans: dict[str, Any] = {}
        self._started: dict[str, tuple[int, int]] = {}  # identity -> process and the runs it had then
        self.launch_lock = threading.Lock()
        self.exact_lock = threading.Lock()

    def history(self) -> Any:
        """The connected history and the register of research; ``None`` without a history folder."""
        if self.history_root is None:
            return None
        from .campaign_data_v1 import HistoryV1
        from .research_registry_v1 import default_registry_v1

        return HistoryV1(self.history_root, self.registry_path or default_registry_v1(datetime.now(UTC)).path)

    def plan(self, key: str) -> Any:
        from .campaign_runner_v1 import load_plan_v1

        found = self._plans.get(key)
        if found is None:
            found = load_plan_v1(self.store, key, self.history())
            while len(self._plans) >= 4:
                self._plans.pop(next(iter(self._plans)))
            self._plans[key] = found
        return found

    def _runs(self, key: str) -> int:
        return sum(event.startswith("RUNNING ") for event in self.store.events(key))

    def status(self, key: str) -> dict[str, Any]:
        from .system_process_v1 import alive_v1

        found = self.store.status(key)
        found["counts"] = self.store.summary(key)
        found["register"] = self.store.standings(key)
        found["problem"] = None
        started = self._started.get(key)
        if started is not None and found["state"] not in ("RUNNING", "CANCELLED", "COMPLETED") and self._runs(key) == started[1]:
            if alive_v1(started[0]):
                found["state"] = "STARTING"
            else:
                found["problem"] = "did_not_start"
        return found

    def listing(self) -> list[dict[str, Any]]:
        return [self.status(item["campaign_hash"]) for item in self.store.listing()]

    def busy(self, other_than: str | None = None) -> bool:
        return any(item["state"] in ("RUNNING", "STARTING") and item["campaign_hash"] != other_than for item in self.listing())

    def start(self, key: str) -> dict[str, Any]:
        """Run or continue ``key`` in a process of its own. Asking again while it runs changes nothing."""
        from .campaign_runner_v1 import CampaignError, spawn_v1

        found = self.status(key)
        if found["state"] in ("RUNNING", "STARTING", "COMPLETED"):
            return found
        if found["state"] == "CANCELLED":
            raise CampaignError("campaign_is_cancelled")
        if self.busy(other_than=key):
            raise CampaignError("another_campaign_is_running")
        runs = self._runs(key)
        history = self.history() if self.store.pinned(key) else None
        self._started[key] = (spawn_v1(self.store, key, self.root / LOG_NAME_V1, history=history), runs)
        return self.status(key)

    def rate(self) -> dict[str, Any] | None:
        """Bars evaluated per second in the last campaign that finished here; ``None`` before there is one."""
        for item in self.listing():
            counts = item["counts"]
            if item["state"] == "COMPLETED" and counts.get("datasets") and item["active_seconds"] > 0:
                per_second = item["completed"] * (counts["bars"] / counts["datasets"]) / item["active_seconds"]
                return {"bars_per_second": per_second, "campaign_hash": item["campaign_hash"], "name": item["name"],
                        "evaluations": item["completed"], "workers": item["workers"]}
        return None


def campaign_router_v1(*, operator: Callable[..., Any], writer: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    workspaces: dict[Path, CampaignWorkspaceV1] = {}

    def workspace(request: Request) -> CampaignWorkspaceV1:
        root = request.app.state.campaign_root
        if root is None:
            raise _refusal(503, "campaigns_not_connected")
        try:
            found = workspaces.get(root)
            if found is None:
                history_root = getattr(request.app.state, "history_root", None)
                registry = getattr(request.app.state, "research_registry", None)
                found = workspaces[root] = CampaignWorkspaceV1(Path(root), None if history_root is None else Path(history_root),
                                                               None if registry is None else registry.path)
        except ImportError:
            raise _refusal(503, "analytics_missing") from None
        except OSError:
            raise _refusal(503, "storage_unavailable") from None
        return found

    def answered(action: Callable[[], Any]) -> Any:
        import sqlite3

        try:
            from .campaign_data_v1 import DataRefused
            from .campaign_definition_v1 import CampaignRefused
            from .campaign_runner_v1 import CampaignError
        except ImportError:
            raise _refusal(503, "analytics_missing") from None
        try:
            return action()
        except (CampaignRefused, DataRefused) as refused:
            raise _refusal(422, refused.code) from refused
        except CampaignError as error:
            status = {"campaign_unknown": 404, "no_such_setting": 404, "sort_unknown": 422, "group_unknown": 422, "filter_unreadable": 422}
            raise _refusal(status.get(error.code, 409), error.code) from error
        except (sqlite3.Error, OSError) as error:
            raise _refusal(503, "storage_unavailable") from error

    async def body_of(request: Request) -> dict[str, Any]:
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_DECLARATION_V1:
                raise _refusal(413, "declaration_too_large")
        try:
            body = json.loads(bytes(data))
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise _refusal(422, "declaration_incomplete")
        return body

    async def calculate(action: Callable[[], Any]) -> Any:
        return await run_in_threadpool(answered, action)

    @router.get("/research-campaigns")
    def listing(request: Request, _: None = Depends(operator)) -> Any:
        found = workspace(request)
        return answered(lambda: {"campaigns": found.listing()})

    @router.get("/research-campaigns/options")
    def options(request: Request, _: None = Depends(operator)) -> Any:
        found = workspace(request)

        def read() -> dict[str, Any]:
            from .campaign_data_v1 import coverage_v1

            return {**options_v1(), "recorded": coverage_v1(found.history_root)}

        return answered(read)

    @router.post("/research-campaigns/preview")
    async def preview(request: Request, _: None = Depends(writer)) -> Any:
        found, body = workspace(request), await body_of(request)

        def count() -> dict[str, Any]:
            from .campaign_definition_v1 import plan_v1
            from .campaign_runner_v1 import CampaignError, tasks_v1

            plan = plan_v1(body, found.history())
            counts, rate = plan.counts(), found.rate()
            try:
                state: str | None = found.status(plan.campaign_hash)["state"]
            except CampaignError:
                state = None
            estimate = None
            if rate is not None:
                estimate = {**rate, "seconds": plan.evaluations * (counts["bars"] / counts["datasets"]) / rate["bars_per_second"]}
            register: list[dict[str, Any]] = []
            if plan.recorded:
                from .campaign_data_v1 import standings_v1

                assert plan.history is not None  # nosec B101 - a recorded plan is built with its history
                register = standings_v1(plan.history, [d.recorded for d in plan.datasets if d.recorded is not None])
            return {"campaign_hash": plan.campaign_hash, "counts": counts, "parts": len(tasks_v1(plan)), "exact_checks": plan.exact_checks,
                    "state": state, "estimate": estimate, "data": plan.data, "register": register}

        return await calculate(count)

    @router.post("/research-campaigns")
    async def launch(request: Request, _: None = Depends(writer)) -> Any:
        found, body = workspace(request), await body_of(request)

        def start() -> dict[str, Any]:
            from .campaign_definition_v1 import plan_v1
            from .campaign_runner_v1 import CampaignError

            plan = plan_v1(body, found.history())
            with found.launch_lock:
                if found.busy(other_than=plan.campaign_hash):
                    raise CampaignError("another_campaign_is_running")
                return found.start(found.store.submit(plan))

        return await calculate(start)

    @router.get("/research-campaigns/{key}")
    def one(request: Request, key: str, _: None = Depends(operator)) -> Any:
        found = workspace(request)

        def read() -> dict[str, Any]:
            status = found.status(key)
            report = None
            if status["state"] == "COMPLETED":
                stored = found.store.ledger.report(found.plan(key))
                if stored is not None:
                    report = {name: stored.get(name) for name in ("content_hash", "data", "counts", "rejections", "exact_checks", "families",
                                                                  "datasets", "luck", "costs", "maintenance")}
            return {**status, "declaration": found.store.declaration(key), "events": found.store.events(key)[-50:], "report": report,
                    "verifications": found.store.verifications(key)}

        return answered(read)

    @router.post("/research-campaigns/{key}/{action}")
    async def act(request: Request, key: str, action: str, _: None = Depends(writer)) -> Any:
        found = workspace(request)
        if action not in ("pause", "resume", "cancel", "verify"):
            raise _refusal(404, "action_unknown")
        body = await body_of(request) if action == "verify" else {}

        def stop() -> dict[str, Any]:
            from .campaign_runner_v1 import CampaignError

            with found.launch_lock:
                if action == "resume":
                    return found.start(key)
                state = found.status(key)["state"]
                if action == "pause" and state == "STARTING":
                    raise CampaignError("campaign_is_starting")
                if action == "pause" and state not in ("RUNNING", "QUEUED"):
                    raise CampaignError("campaign_is_not_running")
                found.store.request(key, action.upper())
                return found.status(key)

        def verify() -> dict[str, Any]:
            from .campaign_runner_v1 import CampaignError, exact_v1, neighbourhood_v1, setting_v1

            names = ("market", "timeframe", "strategy_hash")
            if not all(isinstance(body.get(name), str) for name in names) or type(body.get("index")) is not int:
                raise CampaignError("no_such_setting")
            if not found.exact_lock.acquire(blocking=False):
                raise CampaignError("another_check_is_running")
            try:
                plan = found.plan(key)
                setting = setting_v1(found.store, plan, market=body["market"], timeframe=body["timeframe"],
                                     strategy_hash=body["strategy_hash"], index=body["index"])
                exact = exact_v1(plan, setting, detail=True)
                trades, equity, breakdown = exact.pop("trades"), exact.pop("equity"), exact.pop("breakdown")
                found.store.keep_verification(key, exact)
                return {"setting": setting, "exact": exact, "breakdown": breakdown, "data": plan.data, "neighbourhood": neighbourhood_v1(found.store, plan, setting),
                        "costs": plan.costs.payload(), "curve": _curve(equity), "bars": len(equity),
                        "trade_count": len(trades), "trades": trades[:TRADES_SHOWN_V1]}
            finally:
                found.exact_lock.release()

        return await calculate(verify if action == "verify" else stop)

    @router.get("/research-campaigns/{key}/results")
    def results(request: Request, key: str, sort: str = "return_over_drawdown", family: str | None = None, market: str | None = None,
                timeframe: str | None = None, outcome: str | None = None, offset: int = Query(default=0, ge=0, le=10_000_000),
                limit: int = Query(default=25, ge=1, le=PAGE_LIMIT_V1), _: None = Depends(operator)) -> Any:
        found = workspace(request)

        def read() -> dict[str, Any]:
            from .campaign_runner_v1 import ranked_v1

            return ranked_v1(found.store, found.plan(key), sort=sort, family=family, market=market, timeframe=timeframe,
                             outcome=outcome, offset=offset, limit=limit)

        return answered(read)

    @router.get("/research-campaigns/{key}/compare")
    def compare(request: Request, key: str, by: str = "family", _: None = Depends(operator)) -> Any:
        found = workspace(request)

        def read() -> dict[str, Any]:
            from .campaign_runner_v1 import compare_v1

            return {"by": by, "groups": compare_v1(found.store, found.plan(key), by=by)}

        return answered(read)

    @router.get("/research-campaigns/{key}/export")
    def export(request: Request, key: str, what: str = "settings", _: None = Depends(operator)) -> Response:
        found = workspace(request)

        def write() -> Response:
            from .campaign_runner_v1 import CampaignError, export_lines_v1

            found.store.job(key)
            if what == "declaration":
                return _attachment(found.store.declaration(key), f"campaign-{key[:12]}-declaration.json")
            if what == "report":
                report = found.store.ledger.report(found.plan(key))
                if report is None:
                    raise CampaignError("campaign_is_not_complete")
                return _attachment(report, f"campaign-{key[:12]}-report.json")
            if what != "settings":
                raise CampaignError("action_unknown")
            return StreamingResponse(export_lines_v1(found.store, found.plan(key)), media_type="application/x-ndjson",
                                     headers={"Content-Disposition": f'attachment; filename="campaign-{key[:12]}-settings.jsonl"'})

        answer: Response = answered(write)
        return answer

    return router


def _attachment(value: Any, name: str) -> Response:
    return Response(json.dumps(value, sort_keys=True), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
