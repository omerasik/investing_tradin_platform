"""Equity screener and comparison rows -- pure, offline, deterministic, read-only.

A screener row is a *projection* of the fundamentals workspace payload
(``fundamentals_workspace_view_v1``) of one instrument: the ratios of its most recent annual period, exactly as
``fundamentals_ratio_engine_v1`` computed them. This module defines no formula, no concept map and no default:

* a metric value is the engine's ``RatioResultV1`` value passed through; a metric the engine could not compute
  stays ``UNAVAILABLE`` with the engine's reasons and is **never** read as zero, filled, imputed or ranked;
* a filter compares only ``AVAILABLE`` values; every instrument it cannot evaluate is *excluded and counted*
  (never treated as passing, never as failing with a made-up value);
* a sort puts unavailable values last in both directions;
* monetary metrics are never compared across currencies: when the screened set holds more than one (or an
  unstated) currency for a metric, its filter evaluates nothing and its sort is not applied, and both say so;
* there is no score, rank, opportunity measure or buy/sell label, and no threshold that carries economic meaning
  (freshness is reported as an age in days, not judged);
* ETFs and non-equity classes have no company fundamentals and are listed as ``NOT_APPLICABLE``.

Research evidence only; nothing here is executable authority.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from .fundamentals_ratio_engine_v1 import SUBSTITUTES
from .fundamentals_workspace_view_v1 import RATIO_GROUPS
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION: Final = "research-screener-v1"
SCREENER_ASSET_CLASSES: Final = ("EQUITY", "ETF")
MAX_UNIVERSE: Final = 100
MAX_FILTERS: Final = 6
MAX_COMPARE: Final = 5
#: Largest explicit instrument set one request may name (a comparison or the owner's local watch list).
MAX_INSTRUMENT_IDS: Final = 25
FILTER_OPERATORS: Final = ("gte", "lte", "gt", "lt", "eq")
SORT_DIRECTIONS: Final = ("asc", "desc")
#: Largest magnitude a filter operand may have; rejects absurd input rather than comparing it.
_MAX_OPERAND: Final = Decimal("1e15")

_LABELS: Final[dict[str, str]] = {
    "revenue_growth_yoy": "Revenue growth YoY", "net_income_growth_yoy": "Net income growth YoY",
    "gross_margin": "Gross margin", "operating_margin": "Operating margin", "net_margin": "Net margin",
    "roe_annual_ending_equity": "ROE (ending equity)", "roic_annual_ending_capital": "ROIC (ending capital)",
    "eps_diluted_reported": "Diluted EPS (reported)",
    "net_income_per_basic_share_calculated": "Net income / basic share (calc.)",
    "pe_annual": "P/E", "ps_annual": "P/S", "pb_annual": "P/B", "ev_ebitda_annual": "EV/EBITDA",
    "current_ratio": "Current ratio", "quick_ratio": "Quick ratio",
    "long_term_debt_to_equity": "LT debt / equity", "interest_coverage": "Interest coverage",
    "operating_cash_flow": "Operating cash flow", "free_cash_flow": "Free cash flow",
}
_GROUP_LABELS: Final[dict[str, str]] = {
    "growth": "Growth", "profitability": "Profitability & margins", "per_share": "Per share",
    "valuation": "Valuation", "balance_sheet": "Leverage & liquidity", "cash_flow": "Cash flow",
}
_DISPLAY: Final[dict[str, str]] = {
    "revenue_growth_yoy": "percent", "net_income_growth_yoy": "percent", "gross_margin": "percent",
    "operating_margin": "percent", "net_margin": "percent", "roe_annual_ending_equity": "percent",
    "roic_annual_ending_capital": "percent", "operating_cash_flow": "currency", "free_cash_flow": "currency",
    "eps_diluted_reported": "currency_per_share", "net_income_per_basic_share_calculated": "currency_per_share",
}


@dataclass(frozen=True, slots=True)
class ScreenerFilterV1:
    metric_id: str
    operator: str
    operand: Decimal

    @property
    def text(self) -> str:
        return f"{self.metric_id}:{self.operator}:{format(self.operand, 'f')}"


@dataclass(frozen=True, slots=True)
class ScreenerSortV1:
    key: str  # a metric id or "symbol"
    direction: str


def metric_catalogue_v1() -> list[dict[str, str]]:
    """The metrics a screen may use: exactly the engine's ratios, grouped as the workspace groups them."""
    return [
        {"metric_id": metric, "label": _LABELS.get(metric, metric), "group": group,
         "group_label": _GROUP_LABELS.get(group, group), "display": _DISPLAY.get(metric, "multiple")}
        for group, metrics in RATIO_GROUPS.items() for metric in metrics
    ]


_METRIC_IDS: Final = frozenset(m["metric_id"] for m in metric_catalogue_v1())


def parse_filter_v1(text: str) -> ScreenerFilterV1:
    """``metric:operator:value``; refuses unknown metrics/operators and non-finite or oversized operands."""
    parts = text.split(":")
    if len(parts) != 3:
        raise ValueError("screener_filter_must_be_metric_operator_value")
    metric, operator, raw = parts
    if metric not in _METRIC_IDS:
        raise ValueError("screener_filter_unknown_metric")
    if operator not in FILTER_OPERATORS:
        raise ValueError("screener_filter_unknown_operator")
    try:
        operand = Decimal(raw)
    except InvalidOperation as error:
        raise ValueError("screener_filter_operand_not_a_decimal") from error
    if not operand.is_finite() or abs(operand) > _MAX_OPERAND:
        raise ValueError("screener_filter_operand_out_of_range")
    return ScreenerFilterV1(metric, operator, operand)


def parse_filters_v1(texts: Sequence[str]) -> tuple[ScreenerFilterV1, ...]:
    if len(texts) > MAX_FILTERS:
        raise ValueError("screener_too_many_filters")
    return tuple(parse_filter_v1(t) for t in texts)


def parse_sort_v1(text: str | None) -> ScreenerSortV1:
    """``key`` or ``key:direction`` where key is ``symbol`` or a metric id. Default: symbol ascending."""
    if text is None or text == "":
        return ScreenerSortV1("symbol", "asc")
    key, _, direction = text.partition(":")
    direction = direction or ("asc" if key == "symbol" else "desc")
    if key != "symbol" and key not in _METRIC_IDS:
        raise ValueError("screener_sort_unknown_key")
    if direction not in SORT_DIRECTIONS:
        raise ValueError("screener_sort_unknown_direction")
    return ScreenerSortV1(key, direction)


_MONETARY: Final = frozenset(k for k, v in _DISPLAY.items() if v in ("currency", "currency_per_share"))


def incomparable_metrics_v1(
    rows: Sequence[Mapping[str, Any]], filters: Sequence[ScreenerFilterV1], sort: ScreenerSortV1,
) -> list[str]:
    """Monetary metrics a filter or sort names whose available values are not all in one stated currency."""
    named = {f.metric_id for f in filters} | {sort.key}
    refused: list[str] = []
    for metric in sorted(named & _MONETARY):
        currencies = {r["metrics"][metric]["currency"] for r in rows
                      if r["metrics"][metric]["state"] == "AVAILABLE"}
        if len(currencies) > 1 or None in currencies:
            refused.append(metric)
    return refused


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


#: Codes of the lines the engine calculated because the filer does not report them: shown next to the figure.
_SUBSTITUTE_CODES = frozenset(s.limitation for s in SUBSTITUTES.values())


def _metric_cell(ratio: Mapping[str, Any]) -> dict[str, Any]:
    available = ratio.get("state") == "AVAILABLE" and ratio.get("value") is not None
    return {
        "state": "AVAILABLE" if available else "UNAVAILABLE",
        "value": ratio["value"] if available else None,
        "unit": ratio.get("unit"), "currency": ratio.get("currency"),
        "reasons": [] if available else list(ratio.get("reasons") or [ratio.get("state") or "UNAVAILABLE"]),
        "origin": ratio.get("origin"), "result_hash": ratio.get("result_hash"),
        "substitutes": sorted(_SUBSTITUTE_CODES & set(ratio.get("limitations") or ())) if available else [],
    }


def _unavailable_row(
    *, instrument_id: str, symbol: str | None, asset_class: str | None, synthetic_demo: bool,
    state: str, reason: str,
) -> dict[str, Any]:
    return {
        "instrument_id": instrument_id, "symbol": symbol, "asset_class": asset_class,
        "synthetic_demo": synthetic_demo, "state": state, "reason": reason, "period": None,
        "metrics": {m: {"state": "UNAVAILABLE", "value": None, "unit": None, "currency": None,
                        "reasons": [reason], "origin": None, "result_hash": None, "substitutes": []} for m in sorted(_METRIC_IDS)},
        "available_metric_count": 0, "metric_count": len(_METRIC_IDS),
        "coverage": None, "freshness": None, "market": None, "workspace_content_hash": None,
    }


def _market_provenance(market: Mapping[str, Any]) -> dict[str, Any]:
    """Which price (if any) the valuation ratios used, as the workspace reports it."""
    keys = ("state", "reason", "currency", "price_basis", "bar_open_at", "observed_at", "source", "content_sha256")
    return {k: market.get(k) for k in keys}


def screener_row_v1(view: Mapping[str, Any], *, as_of: datetime) -> dict[str, Any]:
    """Project one fundamentals-workspace payload into a screener row (latest annual period)."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of_must_be_timezone_aware")
    base = {
        "instrument_id": view["instrument_id"], "symbol": view.get("symbol"),
        "asset_class": view.get("asset_class"), "synthetic_demo": bool(view.get("synthetic_demo")),
    }
    asset_class = view.get("asset_class")
    reason = str(view.get("reason") or "")
    if view.get("state") != "AVAILABLE":
        if asset_class != "EQUITY":
            state = "NOT_APPLICABLE"
        elif reason == "NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF":
            state = "NO_ADMITTED_FILINGS"
        else:  # e.g. a read bound was exceeded: filings exist, so never claim there are none
            state = "FUNDAMENTALS_UNAVAILABLE"
        return _unavailable_row(**base, state=state, reason=reason or "FUNDAMENTALS_UNAVAILABLE")
    annual = (view.get("periods") or {}).get("annual") or []
    if not annual:
        return _unavailable_row(**base, state="NO_ANNUAL_PERIOD", reason="NO_ANNUAL_10_K_PERIOD_VISIBLE_AT_AS_OF")
    period = annual[0]
    cells = {r["ratio_id"]: _metric_cell(r) for r in period["ratios"]}
    for metric in _METRIC_IDS - cells.keys():  # a metric the engine did not return is unavailable, not absent
        cells[metric] = {"state": "UNAVAILABLE", "value": None, "unit": None, "currency": None,
                         "reasons": ["METRIC_NOT_RETURNED_BY_ENGINE"], "origin": None, "result_hash": None, "substitutes": []}
    cells = {k: cells[k] for k in sorted(cells) if k in _METRIC_IDS}
    coverage = view.get("coverage") or {}
    period_end = datetime.fromisoformat(period["period_end"]).date()
    freshness = {
        "period_end": period["period_end"], "fiscal_year": period.get("fiscal_year"),
        "fiscal_period": period.get("fiscal_period"),
        "period_age_days": (as_of.astimezone(UTC).date() - period_end).days,
        "latest_research_available_at": coverage.get("latest_research_available_at"),
        "latest_ingested_at": coverage.get("latest_ingested_at"), "as_of": _iso(as_of),
    }
    return {
        **base, "state": "AVAILABLE", "reason": None,
        "period": {
            "period_end": period["period_end"], "fiscal_year": period.get("fiscal_year"),
            "fiscal_period": period.get("fiscal_period"), "currencies": period.get("currencies", []),
            "restated": bool(period.get("restated")), "set_hash": period.get("set_hash"),
            "valuation_binding": period.get("valuation_binding"),
        },
        "metrics": cells,
        "available_metric_count": sum(c["state"] == "AVAILABLE" for c in cells.values()),
        "metric_count": len(cells),
        "coverage": {
            "filing_count": coverage.get("filing_count"), "fact_count": coverage.get("fact_count"),
            "providers": coverage.get("providers", []), "source_classes": coverage.get("source_classes", []),
            "evidence_classification": view.get("evidence_classification"),
        },
        "freshness": freshness, "market": _market_provenance(view.get("market") or {}),
        "workspace_content_hash": view.get("content_hash"),
    }


def _passes(value: Decimal, f: ScreenerFilterV1) -> bool:
    return {"gte": value >= f.operand, "lte": value <= f.operand, "gt": value > f.operand,
            "lt": value < f.operand, "eq": value == f.operand}[f.operator]


def apply_screen_v1(
    rows: Sequence[Mapping[str, Any]], filters: Sequence[ScreenerFilterV1], sort: ScreenerSortV1,
) -> tuple[list[Mapping[str, Any]], dict[str, int]]:
    """Filter then sort. Returns the matching rows and, per filter, how many rows could not be evaluated."""
    refused = set(incomparable_metrics_v1(rows, filters, sort))
    excluded = {f.text: 0 for f in filters}
    kept: list[Mapping[str, Any]] = []
    for row in rows:
        ok = True
        for f in filters:  # every filter is evaluated, so the counts do not depend on filter order
            cell = row["metrics"].get(f.metric_id)
            if (f.metric_id in refused or cell is None or cell["state"] != "AVAILABLE"
                    or cell["value"] is None):
                excluded[f.text] += 1
                ok = False
            elif not _passes(Decimal(cell["value"]), f):
                ok = False
        if ok:
            kept.append(row)
    if sort.key in refused:
        sort = ScreenerSortV1("symbol", "asc")
    if sort.key == "symbol":
        kept.sort(key=lambda r: (r["symbol"] or "", r["instrument_id"]), reverse=sort.direction == "desc")
        return kept, excluded
    have = [r for r in kept if r["metrics"][sort.key]["state"] == "AVAILABLE"]
    missing = [r for r in kept if r["metrics"][sort.key]["state"] != "AVAILABLE"]
    have.sort(key=lambda r: (Decimal(r["metrics"][sort.key]["value"]), r["instrument_id"]),
              reverse=sort.direction == "desc")
    missing.sort(key=lambda r: (r["symbol"] or "", r["instrument_id"]))
    return have + missing, excluded


def build_screener_page_v1(
    *, as_of: datetime, rows: Sequence[Mapping[str, Any]], universe_size: int, filters: Sequence[ScreenerFilterV1],
    sort: ScreenerSortV1, limit: int, offset: int, query: str | None, asset_class: str | None,
) -> dict[str, Any]:
    matched, excluded = apply_screen_v1(rows, filters, sort)
    page = list(matched[offset: offset + limit])
    body: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "state": "AVAILABLE" if page else "UNAVAILABLE",
        "reason": None if page else "NO_INSTRUMENT_MATCHES",
        "as_of": _iso(as_of), "query": query, "asset_class": asset_class,
        "filters": [f.text for f in filters], "sort": f"{sort.key}:{sort.direction}",
        "universe_size": universe_size,
        "with_fundamentals": sum(r["state"] == "AVAILABLE" for r in rows),
        "matched": len(matched), "excluded_unavailable": excluded,
        "not_comparable": incomparable_metrics_v1(rows, filters, sort),
        "page": {"limit": limit, "offset": offset, "returned": len(page), "has_more": offset + limit < len(matched)},
        "metrics": metric_catalogue_v1(), "rows": page,
        "limitations": [
            "VALUES_ARE_THE_FUNDAMENTALS_RATIO_ENGINES_OWN_LATEST_ANNUAL_PERIOD_RESULTS",
            "UNAVAILABLE_METRICS_ARE_NEVER_ZERO_AND_ARE_EXCLUDED_FROM_FILTERS_AND_SORTED_LAST",
            "VALUATION_RATIOS_NEED_VERIFIED_POINT_IN_TIME_PRICE_EVIDENCE",
            "NO_SCORE_RANKING_OR_BUY_SELL_SIGNAL_IS_PRODUCED",
            "ETF_AND_NON_EQUITY_INSTRUMENTS_HAVE_NO_COMPANY_FUNDAMENTALS",
            "RESEARCH_EVIDENCE_ONLY_NOT_EXECUTABLE_AUTHORITY",
        ],
    }
    return {**body, "content_hash": identity_hash_v1(body)}


def screener_unavailable_v1(*, as_of: datetime, reason: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "state": "UNAVAILABLE", "reason": reason, "as_of": _iso(as_of),
        "query": None, "asset_class": None, "filters": [], "sort": "symbol:asc", "universe_size": 0,
        "with_fundamentals": 0, "matched": 0, "excluded_unavailable": {}, "not_comparable": [],
        "page": {"limit": 0, "offset": 0, "returned": 0, "has_more": False},
        "metrics": metric_catalogue_v1(), "rows": [], "limitations": [],
    }
    return {**body, "content_hash": identity_hash_v1(body)}
