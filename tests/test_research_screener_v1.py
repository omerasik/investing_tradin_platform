"""Screener rows: pass-through of the workspace/engine values, unavailable never zero, no score or signal."""

from __future__ import annotations

import json
import unittest
from decimal import Decimal

from tests.test_fundamentals_ratio_engine_v1 import AVAIL24, AVAIL25, END24, END25, INSTR, full_year
from tests.test_fundamentals_workspace_view_v1 import AS_OF, build
from trade_platform.fundamentals_workspace_view_v1 import (
    RATIO_GROUPS,
    fundamentals_unavailable_view_v1,
)
from trade_platform.research_screener_v1 import (
    MAX_FILTERS,
    ScreenerSortV1,
    apply_screen_v1,
    build_screener_page_v1,
    incomparable_metrics_v1,
    metric_catalogue_v1,
    parse_filter_v1,
    parse_filters_v1,
    parse_sort_v1,
    screener_row_v1,
)

D = Decimal


def _row(view=None, **kw):
    return screener_row_v1(view or build(full_year(END24, AVAIL24, scale=1, fid="F24")
                                         + full_year(END25, AVAIL25, scale=2, fid="F25")), as_of=AS_OF, **kw)


def _with(row, instrument_id, symbol, **values):
    """A copy of ``row`` under another identity with given metric values (None -> unavailable)."""
    metrics = {k: dict(v) for k, v in row["metrics"].items()}
    for metric, value in values.items():
        metrics[metric] = {**metrics[metric], "state": "UNAVAILABLE" if value is None else "AVAILABLE",
                           "value": value, "reasons": ["X"] if value is None else []}
    return {**row, "instrument_id": instrument_id, "symbol": symbol, "metrics": metrics}


class ScreenerRowTests(unittest.TestCase):
    def test_row_passes_through_the_engines_latest_annual_values(self) -> None:
        view = build(full_year(END24, AVAIL24, scale=1, fid="F24") + full_year(END25, AVAIL25, scale=2, fid="F25"))
        period = next(p for p in view["periods"]["annual"] if p["period_end"] == END25.isoformat())
        row = screener_row_v1(view, as_of=AS_OF)
        self.assertEqual((row["state"], row["period"]["period_end"]), ("AVAILABLE", END25.isoformat()))
        self.assertEqual(row["period"]["set_hash"], period["set_hash"])
        self.assertEqual(row["workspace_content_hash"], view["content_hash"])
        for ratio in period["ratios"]:
            cell = row["metrics"][ratio["ratio_id"]]
            self.assertEqual(cell["value"], ratio["value"])
            self.assertEqual(cell["result_hash"], ratio["result_hash"])
        self.assertEqual(row["metrics"]["revenue_growth_yoy"]["value"], "1.00000000")

    def test_catalogue_is_exactly_the_engine_ratios_and_has_no_score(self) -> None:
        ids = [m["metric_id"] for m in metric_catalogue_v1()]
        self.assertEqual(sorted(ids), sorted(r for g in RATIO_GROUPS.values() for r in g))
        self.assertFalse([i for i in ids if any(w in i for w in ("score", "rank", "signal", "buy", "sell"))])
        blob = json.dumps(_row()).lower()
        for word in ("opportunity", "buy_signal", "sell_signal", "\"score\""):
            self.assertNotIn(word, blob)

    def test_unavailable_metric_carries_reasons_and_no_value(self) -> None:
        row = _row()
        cell = row["metrics"]["pe_annual"]  # no verified market evidence in this fixture
        self.assertEqual((cell["state"], cell["value"]), ("UNAVAILABLE", None))
        self.assertTrue(cell["reasons"])
        self.assertLess(row["available_metric_count"], row["metric_count"])
        self.assertEqual(row["freshness"]["period_age_days"], (AS_OF.date() - END25).days)

    def test_non_equity_and_empty_instruments_are_explicit_not_zero(self) -> None:
        etf = screener_row_v1(fundamentals_unavailable_view_v1(
            instrument_id="US:ARCX:ETF", symbol="ETF", asset_class="ETF", as_of=AS_OF,
            reason="COMPANY_FUNDAMENTALS_NOT_APPLICABLE_TO_ASSET_CLASS:ETF"), as_of=AS_OF)
        empty = screener_row_v1(fundamentals_unavailable_view_v1(
            instrument_id=INSTR, symbol="E", asset_class="EQUITY", as_of=AS_OF,
            reason="NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF"), as_of=AS_OF)
        self.assertEqual((etf["state"], empty["state"]), ("NOT_APPLICABLE", "NO_ADMITTED_FILINGS"))
        for row in (etf, empty):
            self.assertEqual(row["available_metric_count"], 0)
            self.assertTrue(all(c["value"] is None and c["state"] == "UNAVAILABLE" for c in row["metrics"].values()))

    def test_a_read_bound_refusal_is_not_reported_as_no_filings(self) -> None:
        row = screener_row_v1(fundamentals_unavailable_view_v1(
            instrument_id=INSTR, symbol="E", asset_class="EQUITY", as_of=AS_OF,
            reason="FACT_VOLUME_EXCEEDS_READ_BOUND"), as_of=AS_OF)
        self.assertEqual((row["state"], row["reason"]), ("FUNDAMENTALS_UNAVAILABLE", "FACT_VOLUME_EXCEEDS_READ_BOUND"))

    def test_naive_as_of_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            screener_row_v1(build(full_year(END25, AVAIL25, scale=1, fid="F")), as_of=AS_OF.replace(tzinfo=None))


class ScreenAndSortTests(unittest.TestCase):
    def setUp(self) -> None:
        base = _row()
        self.rows = [
            _with(base, "I:A", "AAA", gross_margin="0.40000000", net_margin="0.10"),
            _with(base, "I:B", "BBB", gross_margin="0.55000000", net_margin=None),
            _with(base, "I:C", "CCC", gross_margin=None, net_margin="0.20"),
            _with(base, "I:D", "DDD", gross_margin="0.00000000", net_margin="0.05"),
        ]

    def test_filter_excludes_unavailable_and_counts_them_zero_is_a_real_value(self) -> None:
        f = parse_filters_v1(["gross_margin:gte:0"])
        kept, excluded = apply_screen_v1(self.rows, f, parse_sort_v1("symbol"))
        self.assertEqual([r["symbol"] for r in kept], ["AAA", "BBB", "DDD"])  # CCC (unavailable) is not zero
        self.assertEqual(excluded, {"gross_margin:gte:0": 1})
        kept, _ = apply_screen_v1(self.rows, parse_filters_v1(["gross_margin:lt:0.5"]), parse_sort_v1("symbol"))
        self.assertEqual([r["symbol"] for r in kept], ["AAA", "DDD"])

    def test_unevaluable_counts_do_not_depend_on_filter_order(self) -> None:
        texts = ["gross_margin:gt:0.5", "net_margin:gte:0"]  # AAA fails the first, BBB cannot answer the second
        _, forward = apply_screen_v1(self.rows, parse_filters_v1(texts), parse_sort_v1("symbol"))
        _, backward = apply_screen_v1(self.rows, parse_filters_v1(texts[::-1]), parse_sort_v1("symbol"))
        self.assertEqual(forward, backward)
        self.assertEqual(forward, {"gross_margin:gt:0.5": 1, "net_margin:gte:0": 1})

    def test_money_is_never_compared_across_currencies(self) -> None:
        def money(row, value, currency):
            out = _with(row, row["instrument_id"], row["symbol"], free_cash_flow=value)
            out["metrics"]["free_cash_flow"]["currency"] = currency
            return out

        for other in ("EUR", None):
            rows = [money(self.rows[0], "10", "USD"), money(self.rows[1], "900", other)]
            f = parse_filters_v1(["free_cash_flow:gt:1"])
            sort = parse_sort_v1("free_cash_flow:desc")
            kept, excluded = apply_screen_v1(rows, f, sort)
            self.assertEqual((kept, excluded), ([], {"free_cash_flow:gt:1": 2}))
            kept, _ = apply_screen_v1(rows, (), sort)
            self.assertEqual([r["symbol"] for r in kept], ["AAA", "BBB"])  # not ranked by amount
            self.assertEqual(incomparable_metrics_v1(rows, f, sort), ["free_cash_flow"])
        same = [money(self.rows[0], "10", "USD"), money(self.rows[1], "900", "USD")]
        kept, _ = apply_screen_v1(same, (), parse_sort_v1("free_cash_flow:desc"))
        self.assertEqual([r["symbol"] for r in kept], ["BBB", "AAA"])

    def test_multiple_filters_are_conjunctive(self) -> None:
        f = parse_filters_v1(["gross_margin:gt:0.3", "net_margin:gte:0.1"])
        kept, excluded = apply_screen_v1(self.rows, f, parse_sort_v1("symbol"))
        self.assertEqual([r["symbol"] for r in kept], ["AAA"])
        self.assertEqual(excluded["net_margin:gte:0.1"], 1)  # BBB cannot be evaluated

    def test_sort_puts_unavailable_last_in_both_directions(self) -> None:
        for direction, expected in (("desc", ["BBB", "AAA", "DDD", "CCC"]), ("asc", ["DDD", "AAA", "BBB", "CCC"])):
            kept, _ = apply_screen_v1(self.rows, (), ScreenerSortV1("gross_margin", direction))
            self.assertEqual([r["symbol"] for r in kept], expected)

    def test_sort_is_exact_decimal_not_lexical_or_float(self) -> None:
        rows = [_with(self.rows[0], "I:X", "X", gross_margin="9.5"), _with(self.rows[0], "I:Y", "Y", gross_margin="10.25")]
        kept, _ = apply_screen_v1(rows, (), ScreenerSortV1("gross_margin", "desc"))
        self.assertEqual([r["symbol"] for r in kept], ["Y", "X"])

    def test_parsers_fail_closed(self) -> None:
        for bad in ("gross_margin", "nope:gte:1", "gross_margin:between:1", "gross_margin:gte:abc",
                    "gross_margin:gte:NaN", "gross_margin:gte:Infinity", "gross_margin:gte:1e99", "a:b:c:d"):
            with self.assertRaises(ValueError, msg=bad):
                parse_filter_v1(bad)
        with self.assertRaises(ValueError):
            parse_filters_v1(["gross_margin:gte:0"] * (MAX_FILTERS + 1))
        with self.assertRaises(ValueError):
            parse_sort_v1("score:desc")
        with self.assertRaises(ValueError):
            parse_sort_v1("gross_margin:sideways")
        self.assertEqual(parse_sort_v1(None), ScreenerSortV1("symbol", "asc"))
        self.assertEqual(parse_sort_v1("gross_margin"), ScreenerSortV1("gross_margin", "desc"))

    def test_page_is_hashed_deterministic_and_bounded(self) -> None:
        args = {"as_of": AS_OF, "rows": self.rows, "universe_size": 4, "filters": (),
                "sort": ScreenerSortV1("symbol", "asc"), "limit": 2, "offset": 0, "query": None, "asset_class": None}
        page = build_screener_page_v1(**args)
        self.assertEqual(page, build_screener_page_v1(**args))
        self.assertEqual((page["matched"], page["page"]["returned"], page["page"]["has_more"]), (4, 2, True))
        second = build_screener_page_v1(**{**args, "offset": 2})
        self.assertFalse(second["page"]["has_more"])
        empty = build_screener_page_v1(**{**args, "rows": [], "universe_size": 0})
        self.assertEqual((empty["state"], empty["reason"]), ("UNAVAILABLE", "NO_INSTRUMENT_MATCHES"))
        self.assertEqual(D(page["rows"][0]["metrics"]["gross_margin"]["value"]), D("0.4"))


if __name__ == "__main__":
    unittest.main()
