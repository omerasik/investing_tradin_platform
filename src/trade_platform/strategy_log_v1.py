"""The operator's log of strategy tests: what was tried on which prices, what came out and what they decided.

``RESEARCH_ONLY``. A saved test is a record of an attempt. It admits no strategy and is read by no signal, approval or
order. The name, the decision, its reason and the next question are typed by the operator; the result is not:

* Saving runs the test again on the server and stores that answer. The browser sends only the rules, the costs and the
  hash of the candles it showed. When the candles are no longer the same, nothing is saved.
* Rules and result never change afterwards. Every version of the decision stays (``personal_revision_log_v1``).
* A test holds one market (``strategy_builder_v1``) or several (``multi_market_builder_v1``). Both are in one log, because
  they use up the same prices.

What the log is for
-------------------
* *An idea is not tried twice by accident.* :func:`tried_rules_v1` fingerprints every version of a test by when it would
  trade. The same rules are found again under another name, inside a range of values or with other sizes and costs.
* *Prices wear out.* A check on prices that already served to choose rules is no check. ``earlier_tests_on_check`` counts
  the saved tests of other rules on the same market that had already used some part of the check period. Removed tests
  count too, because removing one does not unsee it. Tests that were never saved are unknown and cannot be counted.
* *The best of many tries looks skilled.* The luck test of a rotation or a pair is meant for one try.
  :func:`luck_with_tries_v1` multiplies its chance by the number of different ones saved on the same prices (Bonferroni):
  an upper limit that holds however alike the tries are. Rules for one market have no luck test and are not counted.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any, ClassVar, Final, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .multi_market_builder_v1 import MultiMarketTesterV1, MultiMarketTestRequest
from .multi_market_engine_v1 import MULTI_MARKET_SCHEMA_V1, parse_multi_market_strategy_v1
from .persistence import PostgresDatabase
from .personal_portfolio_ledger_v1 import USER_PROVIDED_UNVERIFIED
from .personal_revision_log_v1 import (
    PostgresRevisionLog,
    Revision,
    RevisionConflict,
    RevisionError,
    answered,
    typed_words,
)
from .rule_strategy_v1 import RuleStrategyRefused, RuleStrategyV1, parse_rule_strategy_v1
from .strategy_builder_v1 import (
    MAX_VERSIONS_V1,
    StrategyTesterV1,
    StrategyTestRequest,
    strategy_refusal_v1,
)

STRATEGY_LOG_VERSION: Final = "strategy-log-v1"
#: Every read loads all tests; the bound keeps that one request small.
MAX_TESTS: Final = 2_000
MAX_PAGE: Final = 100
MAX_FOUND: Final = 5
_RESULT_KEYS: Final = ("version", "engine", "authority", "strategy_hash", "variant_hash", "words", "chosen", "build", "build_hold",
                       "check", "check_hold", "notes")
_REQUEST_KEYS: Final = ("series", "timeframe", "costs", "capital", "check_percent", "chosen")
_MARKETS_RESULT_KEYS: Final = ("version", "engine", "authority", "strategy_hash", "kind", "words", "data", "build", "build_simple", "check",
                               "check_simple", "highest_exposure", "luck", "other_days", "notes")
_MARKETS_REQUEST_KEYS: Final = ("markets", "timeframe", "costs", "capital", "check_percent")
_MARKET_KEYS: Final = ("name", "series", "tier_ceiling", "net", "trades")

Verdict = Literal["REJECTED", "KEPT"]


@dataclass(frozen=True, slots=True)
class StrategyTestContent:
    """One test and what the operator says about it."""

    PLAN_FIELDS: ClassVar[tuple[str, ...]] = ()

    name: str
    request: dict[str, Any]
    result: dict[str, Any]
    verdict: Verdict | None = None
    reason: str | None = None
    next_question: str | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise RevisionError("name_required")
        if (self.verdict is None) != (self.reason is None):
            raise RevisionError("decision_needs_a_verdict_and_a_reason")

    @property
    def closed(self) -> bool:
        return self.verdict is not None

    def check(self, today: date) -> None:
        """Nothing here depends on the day."""


StrategyTestRevision = Revision[StrategyTestContent]


def tried_rules_v1(strategy: RuleStrategyV1) -> list[str]:
    """The fingerprint of every version this specification tries; empty when it has more versions than a test may have."""
    if strategy.cardinality > MAX_VERSIONS_V1:
        return []
    points = (strategy.point_at(index) for index in range(strategy.cardinality))
    return sorted({strategy.resolve(point).rules_hash for point in points if strategy.admissible(point)})


def tried_document_v1(raw: Mapping[str, Any]) -> list[str]:
    """The fingerprints of a declaration for one market or for several."""
    if raw.get("schema") == MULTI_MARKET_SCHEMA_V1:
        return [parse_multi_market_strategy_v1(raw).rules_hash]
    return tried_rules_v1(parse_rule_strategy_v1(raw))


def tested_content_v1(request: StrategyTestRequest, answer: Mapping[str, Any], **typed: Any) -> StrategyTestContent:
    """What is stored of a test: everything needed to run it again, and its figures without curve and trades."""
    strategy = parse_rule_strategy_v1(request.strategy or {})
    return StrategyTestContent(
        request={"strategy": strategy.canonical_document(), **{key: getattr(request, key) for key in _REQUEST_KEYS}},
        result={**{key: answer[key] for key in _RESULT_KEYS}, "data": answer["data"], "versions": len(answer["versions"]),
                "tried": tried_rules_v1(strategy)}, **typed)


def tested_markets_content_v1(request: MultiMarketTestRequest, answer: Mapping[str, Any], **typed: Any) -> StrategyTestContent:
    """The same for a test over several markets."""
    strategy = parse_multi_market_strategy_v1(request.strategy or {})
    document = {**strategy.document, "name": "", "note": ""}
    return StrategyTestContent(
        request={"strategy": document, **{key: getattr(request, key) for key in _MARKETS_REQUEST_KEYS}},
        result={**{key: answer[key] for key in _MARKETS_RESULT_KEYS}, "markets": [{key: item[key] for key in _MARKET_KEYS} for item in answer["markets"]],
                "tried": [strategy.rules_hash]}, **typed)


def _markets(result: Mapping[str, Any]) -> set[str]:
    return {item["name"] for item in result["markets"]} if "markets" in result else {result["data"]["market"]}


def _uses(result: Mapping[str, Any], markets: set[str], start: str, end: str) -> bool:
    """Whether a saved test used prices of one of these markets between two times, in either of its parts."""
    data = result["data"]
    # Stored times share one format in UTC, but the text of two of them is not a safe order.
    first, last, begin, stop = (datetime.fromisoformat(text) for text in (data["build_from"], data["check_to"] or data["build_to"], start, end))
    return not markets.isdisjoint(_markets(result)) and first < stop and last > begin


def earlier_tests_on_check(test: StrategyTestRevision, others: Iterable[StrategyTestRevision]) -> int | None:
    """Saved tests of other rules that had already used prices of this check period; ``None`` without a check."""
    result = test.content.result
    data, tried, markets = result["data"], set(result["tried"]), _markets(result)
    if data["check_from"] is None:
        return None
    return sum(other.recorded_at < test.recorded_at and _uses(other.content.result, markets, data["check_from"], data["check_to"])
               and not tried.issuperset(other.content.result["tried"]) for other in others if other.item_id != test.item_id)


def luck_with_tries_v1(test: StrategyTestRevision, everything: Iterable[StrategyTestRevision]) -> dict[str, Any] | None:
    """How likely the best of all rotations and pairs saved on these prices does this well by luck, at most; ``None`` without a luck test.

    Later tries count as well: whoever picks one of them has chosen from all.
    """
    result = test.content.result
    if result.get("luck") is None:
        return None
    data, tried = result["data"], set(result["tried"])
    for other in everything:
        theirs = other.content.result
        if theirs.get("luck") is not None and _uses(theirs, _markets(result), data["build_from"], data["build_to"]):
            tried.update(theirs["tried"])
    return {"tries": len(tried), "chance": str(min(Decimal(1), Decimal(result["luck"]["chance"]) * len(tried)))}


class PostgresStrategyLogV1(PostgresRevisionLog[StrategyTestContent]):
    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        super().__init__(
            database, table="personal_strategy_test_revisions", word="test", version=STRATEGY_LOG_VERSION,
            columns=("name", "request", "result", "verdict", "reason", "next_question"), build=StrategyTestContent, limit=MAX_TESTS,
            full="strategy_log_is_full", clock=clock)

    def first_versions(self) -> list[StrategyTestRevision]:
        """Every test as it was first saved, removed ones included, the latest first."""
        with self._session() as cursor:
            cursor.execute(f"SELECT {self._read} FROM {self._table} WHERE revision=1 ORDER BY sequence DESC")  # nosec B608
            return [self._revision(row) for row in cursor.fetchall()]

    def decide(self, test_id: UUID, *, expected_revision: int, idempotency_key: str, actor: str, **typed: Any) -> StrategyTestRevision:
        """Another name, decision or question. Rules and result are those of the first version."""
        content = replace(self.history(test_id)[0].content, **typed)
        return self.record(content, idempotency_key=idempotency_key, actor=actor, item_id=test_id, expected_revision=expected_revision)


class StrategyTestView(BaseModel):
    test_id: UUID
    revision: int
    status: str
    name: str
    verdict: str | None
    reason: str | None
    next_question: str | None
    void_reason: str | None
    recorded_at: datetime


class SavedStrategyTestView(StrategyTestView):
    tested_at: datetime
    request: dict[str, Any]
    result: dict[str, Any]
    earlier_tests_on_check: int | None
    luck_with_tries: dict[str, Any] | None


class StrategyLogView(BaseModel):
    version: str = STRATEGY_LOG_VERSION
    evidence_classification: str = USER_PROVIDED_UNVERIFIED
    total: int
    rejected: int
    kept: int
    offset: int
    limit: int
    tests: list[SavedStrategyTestView]


class StrategyTestHistoryView(BaseModel):
    version: str = STRATEGY_LOG_VERSION
    test: SavedStrategyTestView
    revisions: list[StrategyTestView]


class FoundTestsView(BaseModel):
    version: str = STRATEGY_LOG_VERSION
    total: int
    #: The latest ones, at most :data:`MAX_FOUND`.
    tests: list[SavedStrategyTestView]


def _fields(row: StrategyTestRevision) -> dict[str, Any]:
    content = row.content
    return {"test_id": row.item_id, "revision": row.revision, "status": row.status, "name": content.name, "verdict": content.verdict,
            "reason": content.reason, "next_question": content.next_question, "void_reason": row.void_reason, "recorded_at": row.recorded_at}


def _saved(current: StrategyTestRevision, first: StrategyTestRevision, everything: Sequence[StrategyTestRevision]) -> SavedStrategyTestView:
    result = {key: value for key, value in first.content.result.items() if key != "tried"}
    return SavedStrategyTestView(**_fields(current), tested_at=first.recorded_at, request=first.content.request, result=result,
                                 earlier_tests_on_check=earlier_tests_on_check(first, everything),
                                 luck_with_tries=luck_with_tries_v1(first, everything))


class _Typed(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    verdict: Verdict | None = None
    reason: str | None = Field(default=None, max_length=1000)
    next_question: str | None = Field(default=None, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=128)

    def typed(self) -> dict[str, Any]:
        return {"name": self.name.strip(), "verdict": self.verdict, "reason": typed_words(self.reason),
                "next_question": typed_words(self.next_question)}


class _Shown(_Typed):
    #: Of the answer the operator saw.
    candles_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SaveTestRequest(StrategyTestRequest, _Shown):
    """A test on one market."""


class SaveMarketsTestRequest(MultiMarketTestRequest, _Shown):
    """A test over several markets."""


class DecideTestRequest(_Typed):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)


class RemoveTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=1, max_length=128)


class FindTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    strategy: dict[str, Any]


def first_saved_version_v1(request: Request, test_id: UUID) -> StrategyTestRevision:
    """A saved test as it was stored first. A removed test is not found."""
    log = request.app.state.strategy_log
    if log is None:
        raise HTTPException(status_code=503, detail="Strategy log unavailable.")
    history: Sequence[StrategyTestRevision] = answered(lambda: log.history(test_id), unavailable="Strategy log unavailable.")
    if history[-1].status == "VOIDED":
        raise HTTPException(status_code=404, detail="test_was_removed")
    return history[0]


def saved_test_v1(request: Request, test_id: UUID) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    """Request and result of a saved test as they were stored."""
    first = first_saved_version_v1(request, test_id)
    return first.content.request, first.content.result


def strategy_log_router_v1(*, operator: Callable[..., Any], writer: Callable[..., Any], queries: Callable[..., Any],
                           tester: StrategyTesterV1, markets_tester: MultiMarketTesterV1) -> APIRouter:
    """The protected routes. Reading needs ``operator``, writing ``writer``; both are the app's own guards."""
    router = APIRouter()

    def store(request: Request) -> PostgresStrategyLogV1:
        log = request.app.state.strategy_log
        if log is None:
            raise HTTPException(status_code=503, detail="Strategy log unavailable.")
        return log

    def call(action: Callable[[], Any]) -> Any:
        return answered(action, unavailable="Strategy log unavailable.")

    def listed(log: PostgresStrategyLogV1) -> tuple[list[tuple[StrategyTestRevision, StrategyTestRevision]], list[StrategyTestRevision]]:
        """Current and first version of every test that was not removed, the latest first; and every first version."""
        items = sorted(call(log.items), key=lambda item: item.first.recorded_at, reverse=True)
        return [(item.current, item.first) for item in items], call(log.first_versions)

    @router.get("/strategy-log", response_model=StrategyLogView)
    def read_log(limit: int = Query(default=50, ge=1, le=MAX_PAGE), offset: int = Query(default=0, ge=0, le=MAX_TESTS),
                 _: None = Depends(operator), log: PostgresStrategyLogV1 = Depends(store)) -> StrategyLogView:
        tests, everything = listed(log)
        verdicts = [current.content.verdict for current, _ in tests]
        return StrategyLogView(total=len(tests), rejected=verdicts.count("REJECTED"), kept=verdicts.count("KEPT"), offset=offset, limit=limit,
                               tests=[_saved(current, first, everything) for current, first in tests[offset:offset + limit]])

    @router.get("/strategy-log/{test_id}", response_model=StrategyTestHistoryView)
    def read_test(test_id: UUID, _: None = Depends(operator), log: PostgresStrategyLogV1 = Depends(store)) -> StrategyTestHistoryView:
        history = call(lambda: log.history(test_id))
        return StrategyTestHistoryView(test=_saved(history[-1], history[0], call(log.first_versions)),
                                       revisions=[StrategyTestView(**_fields(row)) for row in history])

    @router.post("/strategy-log/find", response_model=FoundTestsView)
    def find(request: FindTestRequest, _: None = Depends(operator), log: PostgresStrategyLogV1 = Depends(store)) -> FoundTestsView:
        """Saved tests that already tried one of these versions. It stores nothing."""
        try:
            wanted = set(tried_document_v1(request.strategy))
        except RuleStrategyRefused as refused:
            raise strategy_refusal_v1(refused.reasons) from refused
        tests, everything = listed(log)
        found = [(current, first) for current, first in tests if wanted.intersection(first.content.result["tried"])]
        return FoundTestsView(total=len(found), tests=[_saved(current, first, everything) for current, first in found[:MAX_FOUND]])

    @router.post("/strategy-log", response_model=StrategyTestView)
    def save(request: SaveTestRequest | SaveMarketsTestRequest, subject: str = Depends(writer), dashboard: Any = Depends(queries),
             log: PostgresStrategyLogV1 = Depends(store)) -> StrategyTestView:
        answer = markets_tester(request, dashboard) if isinstance(request, SaveMarketsTestRequest) else tester(request, dashboard)

        def record() -> StrategyTestRevision:
            if answer["data"]["candles_sha256"] != request.candles_sha256:
                raise RevisionConflict("candles_changed_since_the_test")
            content = (tested_markets_content_v1(request, answer, **request.typed()) if isinstance(request, SaveMarketsTestRequest)
                       else tested_content_v1(request, answer, **request.typed()))
            return log.record(content, idempotency_key=request.idempotency_key, actor=subject)

        return StrategyTestView(**_fields(call(record)))

    @router.post("/strategy-log/{test_id}/revisions", response_model=StrategyTestView)
    def decide(test_id: UUID, request: DecideTestRequest, subject: str = Depends(writer),
               log: PostgresStrategyLogV1 = Depends(store)) -> StrategyTestView:
        return StrategyTestView(**_fields(call(lambda: log.decide(
            test_id, expected_revision=request.expected_revision, idempotency_key=request.idempotency_key, actor=subject, **request.typed()))))

    @router.post("/strategy-log/{test_id}/void", response_model=StrategyTestView)
    def remove(test_id: UUID, request: RemoveTestRequest, subject: str = Depends(writer),
               log: PostgresStrategyLogV1 = Depends(store)) -> StrategyTestView:
        return StrategyTestView(**_fields(call(lambda: log.void(
            test_id, expected_revision=request.expected_revision, reason=request.reason, idempotency_key=request.idempotency_key, actor=subject))))

    return router


__all__ = [
    "MAX_TESTS",
    "STRATEGY_LOG_VERSION",
    "PostgresStrategyLogV1",
    "StrategyTestContent",
    "earlier_tests_on_check",
    "luck_with_tries_v1",
    "saved_test_v1",
    "strategy_log_router_v1",
    "tested_content_v1",
    "tested_markets_content_v1",
    "tried_document_v1",
    "tried_rules_v1",
]
