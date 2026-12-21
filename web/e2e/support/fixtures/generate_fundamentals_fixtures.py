"""Regenerates fundamentals.workspace.json from the real Python view builder (fictional filings; run from the repo root).

    PYTHONPATH=src:. python web/e2e/support/fixtures/generate_fundamentals_fixtures.py

Fixtures are the exact output of ``build_fundamentals_workspace_v1`` over the ratio-engine test fixtures, so the
browser exercises the real contract. Provenance is ``fixture://``: the view classifies it as NOT a declared real source.
"""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from tests.test_fundamentals_ratio_engine_v1 import fact, filing, full_year
from trade_platform.fundamentals import StatementType
from trade_platform.fundamentals_workspace_view_v1 import (
    FilingEvidenceRowV1,
    build_fundamentals_workspace_v1,
    fundamentals_unavailable_view_v1,
)

INSTR = "US:XNAS:FICT"
OUT = Path(__file__).with_name("fundamentals.workspace.json")


def rows(facts):
    seen = {}
    for af in facts:
        seen.setdefault(af.filing.filing_record_id, [af.filing, 0])[1] += 1
    return [FilingEvidenceRowV1(f, n, "fixture-provider", "terms-v1", "auth://fixture") for f, n in seen.values()]


def facts_for(restated: bool):
    out = []
    for year, scale in ((2023, 1), (2024, 2), (2025, 3)):
        end = date(year, 12, 31)
        avail = datetime(year + 1, 2, 20, 14, 30, tzinfo=UTC)
        out += [a for a in full_year(end, avail, scale=scale, fid=f"FICT-{year}")]
    q = filing(date(2025, 3, 31), datetime(2025, 5, 5, tzinfo=UTC), fid="FICT-Q1-2025", form="10-Q", start=date(2025, 1, 1), fp="Q1")
    out.append(fact(q, "Revenues", 700, StatementType.INCOME_STATEMENT))
    if restated:
        amended = filing(date(2024, 12, 31), datetime(2025, 9, 1, 14, tzinfo=UTC), fid="FICT-2024-A", form="10-K/A", revision=1)
        out.append(fact(amended, "Revenues", 2100, StatementType.INCOME_STATEMENT))
    return out


def build(all_facts, as_of):
    # The reader selects what is visible at as_of on both clocks before the builder runs.
    facts = [a for a in all_facts if a.filing.research_available_at <= as_of and a.filing.ingested_at <= as_of]
    return build_fundamentals_workspace_v1(
        instrument_id="FICT.TEST", symbol="FICT", asset_class="EQUITY", synthetic_demo=False,
        as_of=as_of, filings=rows(facts), facts=facts)


def main() -> None:
    facts = facts_for(True)
    now = datetime(2026, 6, 1, tzinfo=UTC)
    current = build(facts, now)
    before = build(facts, datetime(2025, 8, 1, tzinfo=UTC))
    none = fundamentals_unavailable_view_v1(
        instrument_id="US:XNAS:NOFIL", symbol="NOFIL", asset_class="EQUITY", as_of=now,
        reason="NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF")
    crypto = fundamentals_unavailable_view_v1(
        instrument_id="CRYPTO:SPOT:FIXBTC", symbol="FIXBTC", asset_class="CRYPTO", as_of=now,
        reason="COMPANY_FUNDAMENTALS_NOT_APPLICABLE_TO_ASSET_CLASS:CRYPTO")
    for view in (current, before):
        view["instrument_id"] = INSTR
    OUT.write_text(json.dumps({"current": current, "before-restatement": before, "no-filings": none, "not-applicable": crypto},
                              indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
