"""Reports of automated strategy searches (``alpha_discovery_v1``), kept and shown in the terminal.

``RESEARCH_ONLY``. A search runs on the operator's own computer and ends with a report file. The operator adds that file
here. This module checks it, stores it unchanged and answers questions about it. It runs no search and opens no window, and
no signal, approval or order reads it.

What the check of a file proves
-------------------------------
* The file is complete and was not altered by accident: both hashes in it are calculated again, every field is known, and
  the counts, windows and verdicts agree with each other and with the declaration.
* It does **not** prove that the numbers are true. Whoever writes a file can also write its hashes. Every answer carries
  ``USER_PROVIDED_UNVERIFIED`` for that reason; running the same declaration again is the proof.

Prices that were used more often than a report knows
----------------------------------------------------
A search counts earlier uses of its prices in the ledger file it was run with. Two ledger files do not know each other.
:func:`uncounted_v1` finds pairs of stored reports that used the same prices of a market although each calls itself the
first. Their limits were too generous, and the pages say so. The rule has no false alarms, but it does not find every case.

Nothing is ever removed: a search that found nothing is the most important one to keep.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .alpha_hypotheses_v1 import compose_v1
from .persistence import PostgresDatabase
from .personal_portfolio_ledger_v1 import USER_PROVIDED_UNVERIFIED
from .personal_revision_log_v1 import (
    RevisionConflict,
    RevisionError,
    RevisionNotFound,
    answered,
)
from .rule_strategy_v1 import RULE_SLOTS_V1, RuleStrategyRefused, describe_rule_v1
from .strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1, identity_hash_v1

SEARCHES_VERSION: Final = "strategy-searches-v1"
#: ``DISCOVERY_VERSION_V1`` of ``alpha_discovery_v1``, which needs numpy; the server does not have it. A test compares both.
REPORT_SCHEMA: Final = "alpha-discovery-v1"
MAX_REPORT_CHARS: Final = 2_000_000
MAX_REPORTS: Final = 500
MAX_PAGE: Final = 100
_HASH: Final = r"^[0-9a-f]{64}$"
_CODE: Final = r"^[A-Z][A-Z_]{2,60}$"


class ReportRefused(RevisionError):
    """The file is not a complete, unaltered report. Nothing was stored."""


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Share = Field(ge=0, le=1)
Count = Field(ge=0)


class _Declaration(_Part):
    versions: list[str]
    market: str = Field(min_length=1, max_length=120)
    synthetic: bool
    bars: str = Field(pattern=_HASH)
    hypotheses: list[list[str]] = Field(min_length=1, max_length=5_000)
    costs: dict[str, str]
    gates: dict[str, str | int]
    search: list[int] = Field(min_length=2, max_length=2)
    validation: list[int] = Field(min_length=2, max_length=2)
    variants_per_hypothesis: int = Field(ge=1)
    seed: int
    draws: int = Field(ge=1)
    folds: int = Field(ge=1)
    chunk: int = Field(ge=1)
    incomplete_bars: int = Count
    funding: str | None = Field(default=None, pattern=_HASH)  # absent when a flat holding cost was used


class _Search(_Part):
    start: str = Field(alias="from")
    stop: str = Field(alias="to")
    bars: int = Field(ge=1)
    holes: int = Count
    use_of_this_window: int = Field(ge=1)
    campaigns_on_this_market: int = Field(ge=1)
    level: float = Share
    variants_tried: int = Count
    variants_judged: int = Count
    smallest_p: float = Share


class _Passive(_Part):
    net_return: float | None
    max_drawdown: float | None
    sharpe: float | None


class _Validation(_Part):
    opened: bool
    start: str | None = Field(default=None, alias="from")
    stop: str | None = Field(default=None, alias="to")
    bars: int | None = None
    holes: int | None = None
    use_of_this_window: int | None = Field(default=None, ge=1)
    level: float | None = None
    draws: int | None = None
    finalists: int | None = None
    buy_and_hold: _Passive | None = None


class _Confirmation(_Passive):
    trading_cost: float | None
    win_rate: float | None
    trades: int = Count
    above_the_market: float | None
    years: list[list[int | float | None]]
    p_value: float = Share


class _Result(_Part):
    hypothesis: str = Field(min_length=1, max_length=120)
    reason_to_expect_it: str = Field(min_length=1, max_length=1_000)
    strategy_hash: str = Field(pattern=_HASH)
    variants_tried: int = Count
    variants_judged: int = Count
    variants_with_a_profit: int = Count
    reasons: list[str]
    verdict: Literal["CANDIDATE", "REJECTED"]
    next: list[str]
    # The rest is missing when no variant had enough trades.
    parameters: dict[str, str] | None = None
    variant_hash: str | None = Field(default=None, pattern=_HASH)
    score: float | None = None
    p_search: float | None = Field(default=None, ge=0, le=1)
    net_return: float | None = None
    above_the_market: float | None = None
    max_drawdown: float | None = None
    sharpe: float | None = None
    trades: int | None = None
    trading_cost: float | None = None
    walk_forward: float | None = None
    deflated_sharpe: float | None = None
    at_the_edge: list[str] | None = None
    neighbours_above_the_market: float | None = None
    overfit_probability: float | None = None
    ambiguous_bars: int | None = None
    exits_at_holes: int | None = None
    validation: _Confirmation | None = None


class _Report(_Part):
    schema_: Literal["alpha-discovery-v1"] = Field(alias="schema")
    campaign_hash: str = Field(pattern=_HASH)
    authority: Literal["RESEARCH_ONLY"]
    promotable: Literal[False]
    market: str
    data: Literal["SYNTHETIC", "RECORDED"]
    declaration: _Declaration
    bars: int = Field(ge=1)
    incomplete_bars: int = Count
    search: _Search
    validation: _Validation
    candidates: int = Count
    results: list[_Result]
    content_hash: str = Field(pattern=_HASH)


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a_name_appears_twice")
    return found


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name}_is_not_a_number")


def _time(text: str | None) -> datetime:
    at = datetime.fromisoformat(text or "")
    if at.utcoffset() is None:
        raise ValueError("time_without_zone")
    return at.astimezone(UTC)


def parse_report_v1(text: str) -> dict[str, Any]:
    """The report in ``text``, or :class:`ReportRefused` with what is wrong with it."""
    if len(text) > MAX_REPORT_CHARS:
        raise ReportRefused("report_is_too_large")
    try:
        raw = json.loads(text, object_pairs_hook=_once, parse_constant=_no_constant)
        if "\\u0000" in json.dumps(raw, ensure_ascii=False).encode().decode():  # half a character fails here; no database keeps either
            raise ValueError("text_that_cannot_be_stored")
    except (ValueError, RecursionError) as error:
        raise ReportRefused("report_is_not_json") from error
    if isinstance(raw, dict) and raw.get("schema") == "fixed-rule-trial-v1":
        raise ReportRefused("report_of_a_trial")
    if not isinstance(raw, dict) or raw.get("schema") != REPORT_SCHEMA:
        raise ReportRefused("not_a_search_report")
    body = {key: value for key, value in raw.items() if key != "content_hash"}
    if sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != raw.get("content_hash"):
        raise ReportRefused("report_was_altered")
    try:
        report = _Report.model_validate(raw)
    except ValidationError as error:
        raise ReportRefused("report_has_unknown_or_missing_fields") from error
    try:
        agrees = _agrees(report, raw["declaration"])
    except ValueError as error:
        raise ReportRefused("report_contradicts_itself") from error
    if not agrees:
        raise ReportRefused("report_contradicts_itself")
    if _time(report.validation.stop if report.validation.opened else report.search.stop) > UNTOUCHED_HOLDOUT_BOUNDARY_V1:
        raise ReportRefused("report_reaches_into_the_untouched_holdout")
    return raw


def _agrees(report: _Report, declaration: Mapping[str, Any]) -> bool:
    declared, search, validation, results = report.declaration, report.search, report.validation, report.results
    given = [value for name, value in validation if name != "opened"]
    confirmed = sum(item.validation is not None for item in results)
    if validation.opened:
        # Every candidate, and nothing that failed the search, was looked at in the second window.
        second = (all(value is not None for value in given) and confirmed == validation.finalists
                  and all(item.validation is not None for item in results if item.verdict == "CANDIDATE")
                  and _time(search.stop) <= _time(validation.start) < _time(validation.stop))
    else:
        second = all(value is None for value in given) and confirmed == 0 and report.candidates == 0
    return (
        second and _time(search.start) < _time(search.stop)
        and identity_hash_v1(declaration) == report.campaign_hash
        and report.market == declared.market and report.data == ("SYNTHETIC" if declared.synthetic else "RECORDED")
        and sorted([item.hypothesis, item.strategy_hash] for item in results) == sorted(declared.hypotheses)
        and len({item.hypothesis for item in results}) == len(results)
        and search.variants_tried == sum(item.variants_tried for item in results)
        and search.variants_judged == sum(item.variants_judged for item in results)
        and all(item.variants_with_a_profit <= item.variants_judged <= item.variants_tried for item in results)
        and report.candidates == sum(item.verdict == "CANDIDATE" for item in results)
        and all((item.verdict == "CANDIDATE") == (not item.reasons) for item in results)
        and all(re.match(_CODE, code) for item in results for code in (*item.reasons, *item.next))
    )


# ---------------------------------------------------------------------------
# What several reports say together
# ---------------------------------------------------------------------------


def overview_v1(report: Mapping[str, Any]) -> dict[str, Any]:
    """The part of a report that a list shows and that :func:`uncounted_v1` compares."""
    return {**{key: report[key] for key in ("campaign_hash", "content_hash", "market", "data", "candidates", "search", "validation")},
            "hypotheses": len(report["results"])}


def _overlap(one: Mapping[str, Any], two: Mapping[str, Any]) -> bool:
    return _time(one["from"]) < _time(two["to"]) and _time(two["from"]) < _time(one["to"])


def _windows(item: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [item["search"], *([item["validation"]] if item["validation"]["opened"] else [])]


def share_prices_v1(one: Mapping[str, Any], two: Mapping[str, Any]) -> bool:
    """Two searches looked at overlapping time of the same market, in any role."""
    same = " ".join(one["market"].split()).casefold() == " ".join(two["market"].split()).casefold()
    return same and any(_overlap(a, b) for a in _windows(one) for b in _windows(two))


def uncounted_v1(one: Mapping[str, Any], two: Mapping[str, Any]) -> bool:
    """Both used the same prices and each calls itself the first to do so: they were run with different ledger files.

    In one ledger the later use of overlapping time always counts the earlier one, whatever the two were used for.
    """
    return share_prices_v1(one, two) and any(
        a["use_of_this_window"] == b["use_of_this_window"] == 1 and _overlap(a, b) for a in _windows(one) for b in _windows(two))


def rules_v1(result: Mapping[str, Any]) -> dict[str, Any] | None:
    """The rules and exits of the shown variant, when the hypothesis is still the one of the library; otherwise ``None``."""
    parts = result["hypothesis"].split(".")
    if result.get("parameters") is None or len(parts) != 4:
        return None
    try:
        found = compose_v1(*parts)
        if found is None or found.strategy.content_hash != result["strategy_hash"]:
            return None
        found.strategy.resolve(result["parameters"])
    except (KeyError, ValueError, RuleStrategyRefused):
        return None
    document, point = found.strategy.document, result["parameters"]

    def filled(text: str) -> str:
        return re.sub(r"\$([a-z_]+)", lambda name: str(point[name[1]]), text)

    return {"words": {slot: filled(describe_rule_v1(document, document[slot])) for slot in RULE_SLOTS_V1},
            "exits": {name: filled(value) for name, value in document["exits"].items() if value is not None}}


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StoredSearch:
    overview: dict[str, Any]
    added_at: datetime


class PostgresStrategySearchesV1:
    """One row per search. The database refuses every change of a row."""

    def __init__(self, database: PostgresDatabase, *, clock: Callable[[], datetime] | None = None) -> None:
        self._dsn, self._clock = database.dsn, clock or (lambda: datetime.now(UTC))

    @contextmanager
    def _session(self) -> Iterator[Any]:
        """One transaction on its own connection: the shared one cannot serve concurrent requests."""
        database = PostgresDatabase(self._dsn)
        try:
            with database.transaction() as connection, connection.cursor() as cursor:
                yield cursor
        finally:
            database.close()

    def add(self, text: str, *, actor: str) -> tuple[dict[str, Any], bool]:
        """Store a report; the flag is false when the same one was there already."""
        overview = overview_v1(parse_report_v1(text))
        with self._session() as cursor:
            cursor.execute("LOCK TABLE strategy_search_reports IN SHARE ROW EXCLUSIVE MODE")
            cursor.execute("SELECT content_hash FROM strategy_search_reports WHERE campaign_hash=%s", (overview["campaign_hash"],))
            row = cursor.fetchone()
            if row is not None:
                if row[0] != overview["content_hash"]:
                    raise RevisionConflict("another_report_of_this_search_is_stored")
                return overview, False
            cursor.execute("SELECT COUNT(*) FROM strategy_search_reports")
            if cursor.fetchone()[0] >= MAX_REPORTS:
                raise ReportRefused("no_room_for_more_reports")
            cursor.execute(
                "INSERT INTO strategy_search_reports (campaign_hash, content_hash, report, overview, source, recorded_by, recorded_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (overview["campaign_hash"], overview["content_hash"], text, Jsonb(overview), USER_PROVIDED_UNVERIFIED, actor, self._clock()))
        return overview, True

    def all(self) -> list[StoredSearch]:
        """What a list needs of every report, the last added first."""
        with self._session() as cursor:
            cursor.execute("SELECT overview, recorded_at FROM strategy_search_reports ORDER BY sequence DESC")
            return [StoredSearch(row[0], row[1]) for row in cursor.fetchall()]

    def report(self, campaign_hash: str) -> dict[str, Any]:
        with self._session() as cursor:
            cursor.execute("SELECT report FROM strategy_search_reports WHERE campaign_hash=%s", (campaign_hash,))
            row = cursor.fetchone()
        if row is None:
            raise RevisionNotFound("search_not_found")
        return parse_report_v1(row[0])


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


class AddReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    #: The file as text. A parsed object would come back with other hashes, because 1.0 and 1 are the same number in a browser.
    report: str = Field(min_length=1, max_length=MAX_REPORT_CHARS)


def strategy_searches_router_v1(*, operator: Callable[..., Any], writer: Callable[..., Any]) -> APIRouter:
    """The protected routes. Reading needs ``operator``, adding ``writer``; both are the app's own guards."""
    router = APIRouter()

    def store(request: Request) -> PostgresStrategySearchesV1:
        searches = request.app.state.strategy_searches
        if searches is None:
            raise HTTPException(status_code=503, detail="Strategy searches unavailable.")
        return searches

    def call(action: Callable[[], Any]) -> Any:
        return answered(action, unavailable="Strategy searches unavailable.")

    def described(item: StoredSearch, everything: list[StoredSearch]) -> dict[str, Any]:
        others = [other.overview for other in everything if other.overview["campaign_hash"] != item.overview["campaign_hash"]]
        return {**item.overview, "added_at": item.added_at.isoformat(),
                "same_prices": sum(share_prices_v1(item.overview, other) for other in others),
                "uncounted": sum(uncounted_v1(item.overview, other) for other in others)}

    def labelled(**body: Any) -> dict[str, Any]:
        return {"version": SEARCHES_VERSION, "authority": "RESEARCH_ONLY", "evidence_classification": USER_PROVIDED_UNVERIFIED, **body}

    @router.get("/strategy-searches")
    def read_all(_: None = Depends(operator), searches: PostgresStrategySearchesV1 = Depends(store)) -> dict[str, Any]:
        stored = call(searches.all)
        return labelled(searches=[described(item, stored) for item in stored])

    @router.get("/strategy-searches/{campaign_hash}")
    def read_one(campaign_hash: str = Path(pattern=_HASH), reason: str | None = Query(default=None, pattern=_CODE),
                 limit: int = Query(default=50, ge=1, le=MAX_PAGE), offset: int = Query(default=0, ge=0, le=5_000),
                 _: None = Depends(operator), searches: PostgresStrategySearchesV1 = Depends(store)) -> dict[str, Any]:
        report, stored = call(lambda: searches.report(campaign_hash)), call(searches.all)
        own = next(item for item in stored if item.overview["campaign_hash"] == campaign_hash)
        rejected = [item for item in report["results"] if item["verdict"] == "REJECTED"]
        shown = [item for item in rejected if reason is None or reason in item["reasons"]]
        related = [{**{key: item.overview[key] for key in ("campaign_hash", "market", "search", "validation", "candidates")},
                    "added_at": item.added_at.isoformat(), "uncounted": uncounted_v1(own.overview, item.overview)}
                   for item in stored if item is not own and share_prices_v1(own.overview, item.overview)]
        return labelled(
            search=described(own, stored), costs=report["declaration"]["costs"], gates=report["declaration"]["gates"],
            settings={key: report["declaration"][key] for key in ("variants_per_hypothesis", "seed", "draws", "folds", "versions", "bars")}
            | {"funding": report["declaration"].get("funding")},
            incomplete_bars=report["incomplete_bars"], related=related,
            reasons=dict(Counter(code for item in rejected for code in item["reasons"]).most_common()),
            candidates=[{**item, "rules": rules_v1(item)} for item in report["results"] if item["verdict"] == "CANDIDATE"],
            rejected={"total": len(shown), "offset": offset, "limit": limit, "reason": reason,
                      "results": [{**item, "rules": rules_v1(item)} for item in shown[offset:offset + limit]]})

    @router.post("/strategy-searches")
    def add(request: AddReportRequest, subject: str = Depends(writer),
            searches: PostgresStrategySearchesV1 = Depends(store)) -> dict[str, Any]:
        overview, added = call(lambda: searches.add(request.report, actor=subject))
        return labelled(campaign_hash=overview["campaign_hash"], candidates=overview["candidates"], added=added)

    return router


__all__ = [
    "MAX_REPORT_CHARS",
    "REPORT_SCHEMA",
    "SEARCHES_VERSION",
    "PostgresStrategySearchesV1",
    "ReportRefused",
    "overview_v1",
    "parse_report_v1",
    "rules_v1",
    "share_prices_v1",
    "strategy_searches_router_v1",
    "uncounted_v1",
]
