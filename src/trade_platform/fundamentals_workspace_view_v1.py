"""Read-only company fundamentals workspace view -- pure, offline, deterministic.

Presents what ``fundamentals_ratio_engine_v1`` already computes over admitted point-in-time filing facts
(``pit_fundamentals``). It defines no formula, no concept map and no default of its own:

* every ratio value, reason, input and limitation is the engine's ``RatioResultV1`` passed through;
* every statement line item is the engine's own resolution (``resolve_line_items_v1``), so the statement
  history reconciles with the ratios by construction;
* valuation ratios are computed only when the caller supplies an ``EquityMarketEvidenceV1`` (see
  ``fundamentals_market_evidence_v1``) and only for the latest period of each class; otherwise they stay
  UNAVAILABLE with the engine's ``MARKET_*`` reason. No price is read, invented or substituted.

Time model: one explicit ``as_of`` is applied to both clocks (``research_available_at <= as_of`` and
``ingested_at <= as_of``), the conservative choice. A filing the platform learned after ``as_of`` is invisible
even if it was public earlier; a restatement supersedes the original only for an ``as_of`` at or after it
became available. Nothing here reads a clock.

Source class is *declared* metadata (the filing's ``provenance_uri``); the platform stores a payload hash and
URI, not the raw payload, so it is never presented as independently verified real-source evidence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Final

from .fundamentals_market_evidence_v1 import EquityMarketEvidenceV1, period_binding_reason_v1
from .fundamentals_ratio_engine_v1 import (
    CALCULATION_VERSION,
    CONCEPT_MAP_VERSION,
    DEFAULT_MARKET_POLICY,
    RATIOS,
    DurationClassV1,
    LineItemResolutionV1,
    RatioInputV1,
    RatioResultV1,
    RatioStatusV1,
    compute_ratio_set_v1,
    resolve_line_items_v1,
)
from .pit_fundamentals import AvailableFilingFact, FundamentalFiling
from .provider_capability_v1 import PurposeV1
from .strategy_lab_study_v1 import identity_hash_v1

SCHEMA_VERSION: Final = "fundamentals-workspace-view-v1"
MAX_PERIODS_PER_CLASS: Final = 8
MAX_FILINGS_LISTED: Final = 60
#: Row bounds the reader applies; exceeding either refuses the view rather than showing a partial history.
MAX_FILINGS_READ: Final = 400
MAX_FACTS_READ: Final = 40_000
SEC_DECLARED_PREFIX: Final = "https://data.sec.gov/"

#: Presentation grouping only. Every ratio of the engine appears exactly once (asserted by the tests).
RATIO_GROUPS: Final[dict[str, tuple[str, ...]]] = {
    "growth": ("revenue_growth_yoy", "net_income_growth_yoy"),
    "profitability": (
        "gross_margin", "operating_margin", "net_margin", "roe_annual_ending_equity",
        "roic_annual_ending_capital"),
    "per_share": ("eps_diluted_reported", "net_income_per_basic_share_calculated"),
    "valuation": ("pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual"),
    "balance_sheet": ("current_ratio", "quick_ratio", "long_term_debt_to_equity", "interest_coverage"),
    "cash_flow": ("operating_cash_flow", "free_cash_flow"),
}
#: How a ratio value is rendered: a hint for the client, never a conversion of the stored value.
_DISPLAY: Final[dict[str, str]] = {
    "revenue_growth_yoy": "percent", "net_income_growth_yoy": "percent", "gross_margin": "percent",
    "operating_margin": "percent", "net_margin": "percent", "roe_annual_ending_equity": "percent",
    "roic_annual_ending_capital": "percent", "operating_cash_flow": "currency", "free_cash_flow": "currency",
    "eps_diluted_reported": "currency_per_share", "net_income_per_basic_share_calculated": "currency_per_share",
}
_FORM_CLASS: Final = {"10-K": DurationClassV1.ANNUAL, "10-Q": DurationClassV1.QUARTER}

_LIMITATIONS: Final = (
    "SOURCE_CLASS_IS_DECLARED_METADATA_ONLY_PAYLOAD_HASH_AND_URI_STORED_NOT_THE_RAW_PAYLOAD",
    "AVAILABILITY_IS_PLATFORM_DERIVED_NOT_SEC_PUBLISHED",
    "VALUES_AS_REPORTED_NO_SCALE_OR_SPLIT_ADJUSTMENT",
    "ONLY_ANNUAL_10_K_AND_QUARTERLY_10_Q_PERIODS_ARE_PRESENTED",
    "NO_TTM_OR_YEAR_TO_DATE_DIFFERENCING",
    "COMPANY_PROFILE_SECTOR_DESCRIPTION_AND_MARKET_CAPITALISATION_ARE_NOT_ADMITTED_EVIDENCE",
    "VALUATION_RATIOS_REQUIRE_VERIFIED_MARKET_EVIDENCE_NOT_WIRED_TO_THIS_VIEW",
    "RESEARCH_EVIDENCE_ONLY_NOT_EXECUTABLE_AUTHORITY",
)


@dataclass(frozen=True, slots=True)
class FilingEvidenceRowV1:
    """One visible filing with its source authorization and the number of its stored facts."""

    filing: FundamentalFiling
    fact_count: int
    provider: str
    terms_version: str
    authorization_reference: str


def _dec(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _source_class(uri: str) -> str:
    return "SEC_EDGAR_DECLARED" if uri.startswith(SEC_DECLARED_PREFIX) else "NOT_DECLARED_REAL_SOURCE"


def _input_view(item: RatioInputV1) -> dict[str, Any]:
    return {
        "concept": f"{item.namespace}:{item.concept}", "value": _dec(item.value),
        "unit": item.unit, "currency": item.currency, "filing_id": item.filing_id, "form_type": item.form_type,
        "revision": item.revision, "period_start": item.reporting_period_start.isoformat(),
        "period_end": item.reporting_period_end.isoformat(), "fiscal_year": item.fiscal_year,
        "fiscal_period": item.fiscal_period, "accepted_at": _iso(item.accepted_at),
        "research_available_at": _iso(item.research_available_at), "ingested_at": _iso(item.ingested_at),
        "agreeing_concepts": list(item.agreeing_concepts), "fact_count": len(item.fact_ids),
    }


def _line_item_view(res: LineItemResolutionV1) -> dict[str, Any]:
    base: dict[str, Any] = {"line_item": res.line_item.value, "statement": res.statement.value, "flow": res.flow}
    if res.resolved is None:
        return {**base, "state": "UNAVAILABLE", "reason": None if res.reason is None else res.reason.value}
    return {**base, "state": "AVAILABLE", "reason": None, **_input_view(res.resolved)}


def _ratio_view(result: RatioResultV1) -> dict[str, Any]:
    currency = next((i.currency for i in result.inputs if i.currency is not None), None)
    return {
        "ratio_id": result.ratio_id, "state": result.status.value, "value": _dec(result.value),
        "unit": result.unit, "display": _DISPLAY.get(result.ratio_id, "multiple"), "currency": currency,
        "origin": result.origin.value, "reasons": [r.value for r in result.reasons],
        "limitations": list(result.limitations), "evidence_tier": result.evidence_tier.value,
        "input_filings": sorted({f"{i.filing_id}#{i.revision}" for i in result.inputs}),
        "result_hash": result.result_hash,
    }


def _filing_view(row: FilingEvidenceRowV1) -> dict[str, Any]:
    f = row.filing
    return {
        "filing_id": f.filing_id, "form_type": f.form_type, "revision": f.revision,
        "fiscal_year": f.fiscal_year, "fiscal_period": f.fiscal_period,
        "period_start": f.reporting_period_start.isoformat(), "period_end": f.reporting_period_end.isoformat(),
        "filing_at": _iso(f.filing_at), "accepted_at": _iso(f.accepted_at),
        "research_available_at": _iso(f.research_available_at), "ingested_at": _iso(f.ingested_at),
        "availability_policy_version": f.availability_policy_version, "provenance_uri": f.provenance_uri,
        "raw_payload_sha256": f.raw_payload_sha256, "source_class": _source_class(f.provenance_uri),
        "provider": row.provider, "terms_version": row.terms_version,
        "authorization_reference": row.authorization_reference, "fact_count": row.fact_count,
    }


def _definitions() -> dict[str, dict[str, Any]]:
    return {
        r.ratio_id: {"formula": r.formula, "origin": r.origin.value, "annual_only": r.annual_only,
                     "needs_market": r.needs_market, "notes": list(r.notes)}
        for r in RATIOS
    }


def _market() -> dict[str, str]:
    return {
        "state": "UNAVAILABLE", "reason": "NO_VERIFIED_MARKET_EVIDENCE_WIRED_TO_THIS_VIEW",
        "note": "Valuation ratios need an admitted point-in-time price bound to its payload; none is read here.",
    }


_MARKET_ASSUMPTIONS: Final = (
    "The price is the last daily close that was known on the as-of date, as it was traded. Nothing later is used.",
    "It values only the most recent reporting period of each class; older periods stay unavailable.",
    "P/E divides by the filing's reported diluted EPS.",
    "P/S, P/B and EV/EBITDA use the number of shares at the end of the reporting period and value every share class at this price.",
    "EV/EBITDA also needs every part of debt from the filing. A missing input keeps the ratio unavailable.",
    "A split after the reporting period, or a price dated before it, refuses the valuation.",
    "Currency is the provider's published price currency and must equal the filing currency of every input.",
)


_READ_WHEN_SHOWN: Final = (
    "The price is read from the licensed price store when this page is shown. Neither it nor the ratios are saved.")


def _market_view(evidence: EquityMarketEvidenceV1 | None) -> dict[str, Any]:
    if evidence is None:
        return _market()
    if evidence.observation is None:
        return {
            "state": "UNAVAILABLE", "reason": evidence.reason, "detail": list(evidence.detail),
            "note": "No verified point-in-time price is available; valuation ratios stay unavailable.",
        }
    o = evidence.observation
    return {
        "state": "AVAILABLE", "reason": None, "price": _dec(o.price), "currency": o.currency,
        "adjustment": o.adjustment.value, "price_basis": "COMPLETED_DAILY_CLOSE_RAW",
        "bar_open_at": None if evidence.bar_open_at is None else _iso(evidence.bar_open_at), "observed_at": _iso(o.observed_at),
        "ingested_at": _iso(o.ingested_at), "source": dict(evidence.source or {}),
        "raw_payload_sha256": o.raw_payload_sha256, "content_sha256": o.content_sha256,
        "selection_hash": evidence.selection_hash, "policy_version": evidence.policy.version,
        "max_staleness_days": evidence.policy.max_staleness.days,
        "split_event_dates": [d.isoformat() for d in evidence.split_event_dates],
        "assumptions": [*_MARKET_ASSUMPTIONS, *([_READ_WHEN_SHOWN] if evidence.policy.purpose is PurposeV1.READ_WHEN_SHOWN else [])],
    }


def _hashed(body: dict[str, Any]) -> dict[str, Any]:
    return {**body, "content_hash": identity_hash_v1(body)}


def fundamentals_unavailable_view_v1(
    *, instrument_id: str, symbol: str | None, asset_class: str | None, as_of: datetime, reason: str,
    synthetic_demo: bool = False,
) -> dict[str, Any]:
    return _hashed({
        "schema_version": SCHEMA_VERSION, "state": "UNAVAILABLE", "reason": reason,
        "instrument_id": instrument_id, "symbol": symbol, "asset_class": asset_class,
        "synthetic_demo": synthetic_demo, "as_of": _iso(as_of), "evidence_classification": "NO_ADMITTED_FILINGS",
        "calculation_version": CALCULATION_VERSION, "concept_map_version": CONCEPT_MAP_VERSION,
        "coverage": {}, "filings": [], "periods": {"annual": [], "quarterly": []},
        "ratio_groups": {k: list(v) for k, v in RATIO_GROUPS.items()}, "definitions": _definitions(),
        "market": _market(), "truncated": {"filings": False, "periods": False},
        "limitations": list(_LIMITATIONS),
    })


def build_fundamentals_workspace_v1(
    *, instrument_id: str, symbol: str | None, asset_class: str | None, synthetic_demo: bool,
    as_of: datetime, filings: Sequence[FilingEvidenceRowV1], facts: Sequence[AvailableFilingFact],
    market: EquityMarketEvidenceV1 | None = None,
) -> dict[str, Any]:
    """The workspace payload for one instrument at one ``as_of`` (both clocks)."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of_must_be_timezone_aware")
    if not filings:
        return fundamentals_unavailable_view_v1(
            instrument_id=instrument_id, symbol=symbol, asset_class=asset_class, as_of=as_of,
            reason="NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF", synthetic_demo=synthetic_demo)
    ordered = sorted(
        filings, key=lambda r: (r.filing.research_available_at, r.filing.filing_id, r.filing.revision),
        reverse=True)
    by_key: dict[tuple[date, DurationClassV1], list[FilingEvidenceRowV1]] = {}
    unsupported_forms: set[str] = set()
    for row in ordered:
        cls = _FORM_CLASS.get(row.filing.form_type.removesuffix("/A"))
        if cls is None:
            unsupported_forms.add(row.filing.form_type)
            continue
        by_key.setdefault((row.filing.reporting_period_end, cls), []).append(row)

    pool = tuple(facts)
    periods: dict[str, list[dict[str, Any]]] = {"annual": [], "quarterly": []}
    truncated_periods = False
    for cls, bucket in ((DurationClassV1.ANNUAL, "annual"), (DurationClassV1.QUARTER, "quarterly")):
        ends = sorted((end for end, c in by_key if c is cls), reverse=True)
        truncated_periods = truncated_periods or len(ends) > MAX_PERIODS_PER_CLASS
        for index, end in enumerate(ends[:MAX_PERIODS_PER_CLASS]):
            rows = by_key[(end, cls)]
            binding_reason = (
                "VALUATION_PRICE_BOUND_TO_LATEST_PERIOD_ONLY" if index else
                ("NO_MARKET_EVIDENCE" if market is None else period_binding_reason_v1(market, end)))
            bound = market if binding_reason is None else None
            ratio_set = compute_ratio_set_v1(
                pool, instrument_id=instrument_id, period_end=end, duration_class=cls,
                effective_at=as_of, known_at=as_of,
                market_observation=bound.observation if bound else None,
                market_capability=bound.capability if bound else None,
                market_asset_class="equity" if bound else None,
                market_registry=bound.registry if bound else None,
                market_policy=bound.policy if bound else DEFAULT_MARKET_POLICY)
            items = resolve_line_items_v1(
                pool, instrument_id=instrument_id, period_end=end, duration_class=cls,
                effective_at=as_of, known_at=as_of)
            newest = max(rows, key=lambda r: (r.filing.revision, r.filing.research_available_at))
            currencies = sorted({i.resolved.currency for i in items if i.resolved and i.resolved.currency})
            revisions = [
                {"filing_id": r.filing.filing_id, "form_type": r.filing.form_type, "revision": r.filing.revision,
                 "research_available_at": _iso(r.filing.research_available_at)}
                for r in sorted(rows, key=lambda r: (r.filing.revision, r.filing.research_available_at))
            ]
            periods[bucket].append({
                "period_end": end.isoformat(), "period_start": newest.filing.reporting_period_start.isoformat(),
                "duration_class": cls.value, "fiscal_year": newest.filing.fiscal_year,
                "fiscal_period": newest.filing.fiscal_period, "currencies": currencies,
                "visible_revisions": revisions,
                "restated": len({(r["filing_id"], r["revision"]) for r in revisions}) > 1,
                "valuation_binding": {"state": "BOUND" if bound else "UNAVAILABLE", "reason": binding_reason},
                "line_items": [_line_item_view(i) for i in items],
                "ratios": [_ratio_view(r) for r in ratio_set.results],
                "available_ratio_count": sum(r.status is RatioStatusV1.AVAILABLE for r in ratio_set.results),
                "evidence_tier": ratio_set.evidence_tier.value, "set_hash": ratio_set.set_hash,
            })

    classes = {_source_class(r.filing.provenance_uri) for r in ordered}
    classification = (
        "REAL_SOURCE_DECLARED" if classes == {"SEC_EDGAR_DECLARED"}
        else "FIXTURE_OR_UNVERIFIED" if "SEC_EDGAR_DECLARED" not in classes else "MIXED_SOURCES")
    forms: dict[str, int] = {}
    for row in ordered:
        forms[row.filing.form_type] = forms.get(row.filing.form_type, 0) + 1
    coverage = {
        "filing_count": len(ordered), "fact_count": sum(r.fact_count for r in ordered),
        "forms": dict(sorted(forms.items())), "unsupported_forms": sorted(unsupported_forms),
        "first_period_end": min(r.filing.reporting_period_end for r in ordered).isoformat(),
        "last_period_end": max(r.filing.reporting_period_end for r in ordered).isoformat(),
        "latest_research_available_at": _iso(ordered[0].filing.research_available_at),
        "latest_ingested_at": _iso(max(r.filing.ingested_at for r in ordered)),
        "providers": sorted({f"{r.provider}/{r.terms_version}" for r in ordered}),
        "source_classes": sorted(classes),
    }
    return _hashed({
        "schema_version": SCHEMA_VERSION, "state": "AVAILABLE", "reason": None, "instrument_id": instrument_id,
        "symbol": symbol, "asset_class": asset_class, "synthetic_demo": synthetic_demo, "as_of": _iso(as_of),
        "evidence_classification": classification, "calculation_version": CALCULATION_VERSION,
        "concept_map_version": CONCEPT_MAP_VERSION, "coverage": coverage,
        "filings": [_filing_view(r) for r in ordered[:MAX_FILINGS_LISTED]], "periods": periods,
        "ratio_groups": {k: list(v) for k, v in RATIO_GROUPS.items()}, "definitions": _definitions(),
        "market": _market_view(market),
        "truncated": {"filings": len(ordered) > MAX_FILINGS_LISTED, "periods": truncated_periods},
        "limitations": list(_LIMITATIONS),
    })
