"""Routes of the research results (A-2) and of the bounded historical backtests (A-5).

``RESEARCH_ONLY``. Reading needs the operator, adding a file or running a backtest the writer. A backtest runs one at a time.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool

from .historical_backtest_v1 import (
    DIRECTIONS_V1,
    TEMPLATES_V1,
    BacktestRefused,
    history_status_v1,
    presets_v1,
    run_historical_backtest_v1,
)
from .research_evidence_v1 import EvidenceError
from .research_results_v1 import (
    FUTURES_LIMITS_V1,
    MAX_UPLOAD_V1,
    ResultsError,
    ResultsStoreV1,
    keep_report_v1,
)


def _store(request: Request) -> ResultsStoreV1:
    state = request.app.state
    if state.evidence_vault is None:
        raise HTTPException(status_code=503, detail="Research results are not connected.")
    live = {}
    for attribute, name in _live_files():
        root = getattr(state, attribute)
        if root is not None:
            live[f"{attribute}/{name}"] = Path(root) / name
    searches = state.strategy_searches

    def recorded() -> list[dict[str, Any]]:
        if searches is None:
            return []
        try:
            return [searches.report(item.overview["campaign_hash"]) for item in searches.all()]
        except Exception as error:  # the database being away must not hide the results in files
            raise HTTPException(status_code=503, detail="Recorded searches are unavailable.") from error

    return ResultsStoreV1(state.evidence_vault, live=live, recorded=recorded)


def _live_files() -> tuple[tuple[str, str], ...]:
    from .auto_follow_v1 import FOLLOW_REPORT_V1
    from .auto_search_v1 import REPORT_NAME_V1
    from .forward_tracking_v1 import REPORT_NAME_V1 as TRACKING_NAME

    return (("auto_search_root", REPORT_NAME_V1), ("auto_search_root", FOLLOW_REPORT_V1), ("forward_tracking_root", TRACKING_NAME))


#: A backtest request is a handful of fields; anything larger is not one.
MAX_REQUEST_V1 = 65_536


async def _limited(request: Request, limit: int) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(status_code=413, detail={"code": "file_too_large", "message": ""})
    return bytes(data)


def research_results_router_v1(*, operator: Callable[..., Any], writer: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    one_at_a_time = threading.Lock()

    def answered(action: Callable[[], Any]) -> Any:
        try:
            return action()
        except ResultsError as error:
            status = 404 if error.code == "result_not_found" else 422
            raise HTTPException(status_code=status, detail={"code": error.code, "message": error.detail}) from error
        except (EvidenceError, OSError) as error:
            code = getattr(error, "code", "vault_unreadable")
            raise HTTPException(status_code=503, detail={"code": code, "message": ""}) from error

    @router.get("/research-results")
    def read_all(request: Request, _: None = Depends(operator)) -> Any:
        return answered(lambda: _store(request).listing())

    @router.get("/research-results/{result_id}")
    def read_one(request: Request, result_id: str, _: None = Depends(operator)) -> Any:
        return answered(lambda: _store(request).get(result_id))

    @router.post("/research-results/import")
    async def add(request: Request, name: str = Query(min_length=1, max_length=200), _: None = Depends(writer)) -> Any:
        store = _store(request)
        data = await _limited(request, MAX_UPLOAD_V1)
        return await run_in_threadpool(answered, lambda: store.import_upload(name, data, now=datetime.now(UTC)))

    @router.get("/historical-backtest")
    def offer(request: Request, _: None = Depends(operator)) -> dict[str, Any]:
        state = request.app.state
        return {"authority": "RESEARCH_ONLY", **history_status_v1(state.history_root), "ready": state.evidence_vault is not None,
                "templates": [{"key": key, **value} for key, value in TEMPLATES_V1.items()], "directions": list(DIRECTIONS_V1),
                "presets": [{key: item[key] for key in ("key", "explanation", "timeframe")} for item in presets_v1()],
                "limitations": list(FUTURES_LIMITS_V1)}

    @router.post("/historical-backtest")
    async def run(request: Request, _: None = Depends(writer)) -> dict[str, Any]:
        try:
            body = json.loads(await _limited(request, MAX_REQUEST_V1))
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail={"code": "request_invalid", "message": "The request is not a backtest."})
        return await run_in_threadpool(calculate, request.app.state, body)

    def calculate(state: Any, body: dict[str, Any]) -> dict[str, Any]:
        if state.history_root is None or state.evidence_vault is None:
            raise HTTPException(status_code=503, detail={"code": "history_not_connected", "message": "No price history is connected."})
        if not one_at_a_time.acquire(blocking=False):
            raise HTTPException(status_code=429, detail={"code": "busy", "message": "Another backtest is running. Try again when it ends."})
        try:
            from .research_registry_v1 import RegistryError, default_registry_v1

            now = datetime.now(UTC)
            registry = state.research_registry or default_registry_v1(now)
            report, usage = run_historical_backtest_v1(body, history_root=state.history_root, registry=registry, now=now)
            return {"authority": "RESEARCH_ONLY", "id": keep_report_v1(state.evidence_vault, report, now=now), "experiment": report["experiment"], **usage}
        except BacktestRefused as refused:
            raise HTTPException(status_code=422, detail={"code": refused.code, "message": refused.message}) from refused
        except (ResultsError, EvidenceError, RegistryError, OSError) as error:
            raise HTTPException(status_code=503, detail={"code": getattr(error, "code", "storage_unavailable"), "message": ""}) from error
        finally:
            one_at_a_time.release()

    return router
