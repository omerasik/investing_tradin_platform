"""Regenerates screener.rows.json from the real builders (fictional filings; run from the repo root).

    PYTHONPATH=src:. python web/e2e/support/fixtures/generate_screener_fixtures.py

Each row is ``screener_row_v1`` over the exact ``build_fundamentals_workspace_v1`` output for fictional filings, so the
browser exercises the real contract. Nothing here is real company data.
"""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

from tests.test_fundamentals_ratio_engine_v1 import INSTR, full_year
from trade_platform.fundamentals_workspace_view_v1 import (
    FilingEvidenceRowV1,
    build_fundamentals_workspace_v1,
    fundamentals_unavailable_view_v1,
)
from trade_platform.research_screener_v1 import metric_catalogue_v1, screener_row_v1

OUT = Path(__file__).with_name("screener.rows.json")
NOW = datetime(2026, 6, 1, tzinfo=UTC)


def rows(facts):
    seen = {}
    for af in facts:
        seen.setdefault(af.filing.filing_record_id, [af.filing, 0])[1] += 1
    return [FilingEvidenceRowV1(f, n, "fixture-provider", "terms-v1", "auth://fixture") for f, n in seen.values()]


def company(instrument_id, symbol, scales, fid):
    facts = []
    for year, scale in scales:
        facts += full_year(date(year, 12, 31), datetime(year + 1, 2, 20, 14, 30, tzinfo=UTC), scale=scale, fid=f"{fid}-{year}")
    view = build_fundamentals_workspace_v1(
        instrument_id=INSTR, symbol=symbol, asset_class="EQUITY", synthetic_demo=False, as_of=NOW,
        filings=rows(facts), facts=facts)
    view["instrument_id"] = instrument_id  # the engine fixtures share one id; the fixture row is relabelled
    return screener_row_v1(view, as_of=NOW)


def main() -> None:
    out = [
        company("US:XNAS:FICT", "FICT", [(2023, 1), (2024, 2), (2025, 3)], "FICT"),
        company("US:XNAS:ALPH", "ALPH", [(2024, 1), (2025, 2)], "ALPH"),
        company("US:XNAS:BETA", "BETA", [(2025, 5)], "BETA"),  # one annual period: growth metrics unavailable
        screener_row_v1(fundamentals_unavailable_view_v1(
            instrument_id="US:XNAS:NOFIL", symbol="NOFIL", asset_class="EQUITY", as_of=NOW,
            reason="NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF"), as_of=NOW),
        screener_row_v1(fundamentals_unavailable_view_v1(
            instrument_id="US:ARCX:FIXETF", symbol="FIXETF", asset_class="ETF", as_of=NOW,
            reason="COMPANY_FUNDAMENTALS_NOT_APPLICABLE_TO_ASSET_CLASS:ETF"), as_of=NOW),
    ]
    OUT.write_text(json.dumps({"as_of": NOW.isoformat(), "metrics": metric_catalogue_v1(), "rows": out}, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
