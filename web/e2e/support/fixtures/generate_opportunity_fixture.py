"""Writes ``investment-opportunities.json``: real output over invented companies and prices.

Run from the repository root: ``PYTHONPATH=src:. python web/e2e/support/fixtures/generate_opportunity_fixture.py``."""
from pathlib import Path

from tests.test_investment_opportunities_v1 import FIVE, chart, row, view

LOSS = {"pe_annual": "NON_POSITIVE_DENOMINATOR"}
rows = [*FIVE, row("LOSS", None, "-0.1", "0.4", "0.9", "-7000000", reasons=LOSS), row("FEW", "8", None, None, None, "5"),
        row("OLD", "9", "0.3", "0.1", "0.1", "5", end="2024-12-31"), row("NONE", state="NO_ADMITTED_FILINGS")]
charts = [chart(symbol, wave=str(index), change=f"{0.3 - index / 10:.1f}") for index, symbol in enumerate(["A", "B", "C", "D", "E", "LOSS"], start=1)]
Path(__file__).with_name("investment-opportunities.json").write_text(view(rows, *charts).model_dump_json() + "\n", encoding="utf-8")
