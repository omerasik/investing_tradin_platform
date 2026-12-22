import assert from "node:assert/strict";

import {
  assembleEquitySeries, chartIdentity, durationText, explorerHref, explorerSearch, explorerView, ledgerBackendQuery, ledgerHref, matchingChartSeries,
  parseExplorerQuery, plotNumber, tradeHref, tradeMarkers,
} from "../app/lib/trade-explorer.ts";

const ID = "00000000-0000-0000-0000-000000000001";

// ---- query validation -------------------------------------------------------------------------
{
  const { query, notices } = parseExplorerQuery({});
  assert.deepEqual(query, { order: "asc", limit: 25, offset: 0 });
  assert.deepEqual(notices, []);
}
{
  const { query, notices } = parseExplorerQuery({ direction: "SHORT", status: "CLOSED", q: " 12 ", order: "desc", limit: "50", offset: "100" });
  assert.deepEqual(query, { direction: "SHORT", status: "CLOSED", q: "12", order: "desc", limit: 50, offset: 100 });
  assert.deepEqual(notices, []);
}
for (const [raw, fragment] of [
  [{ direction: "BOTH" }, "direction"], [{ status: "OPEN" }, "status"], [{ q: "1;DROP" }, "search"], [{ q: "1234567890" }, "search"],
  [{ order: "up" }, "sort order"], [{ limit: "7" }, "page size"], [{ limit: "-1" }, "page size"], [{ offset: "-5" }, "offset"],
  [{ offset: "100001" }, "offset"], [{ offset: "1e3" }, "offset"],
]) {
  const { query, notices } = parseExplorerQuery(raw);
  assert.equal(notices.length, 1, JSON.stringify(raw));
  assert.ok(notices[0].includes(fragment), notices[0]);
  assert.deepEqual(query, { order: "asc", limit: 25, offset: 0 }, "an invalid value is dropped, never coerced");
}
assert.equal(parseExplorerQuery({ direction: ["LONG", "SHORT"] }).query.direction, "LONG");

// ---- canonical URLs; filters and page survive ledger <-> detail --------------------------------
{
  const { query } = parseExplorerQuery({ direction: "LONG", order: "desc", limit: "10", offset: "20" });
  assert.equal(explorerSearch(query), "direction=LONG&order=desc&limit=10&offset=20");
  assert.equal(explorerSearch({ order: "asc", limit: 25, offset: 0 }), "");
  assert.equal(ledgerHref(ID, query), `/backtests/${ID}/trades?view=trades&direction=LONG&order=desc&limit=10&offset=20`);
  assert.equal(ledgerHref(ID, query, { offset: 0 }), `/backtests/${ID}/trades?view=trades&direction=LONG&order=desc&limit=10`);
  const detail = tradeHref(ID, 3, query);
  assert.equal(detail, `/backtests/${ID}/trades/3?direction=LONG&order=desc&limit=10&offset=20`);
  const roundTrip = parseExplorerQuery(Object.fromEntries(new URL(detail, "http://x").searchParams)).query;
  assert.deepEqual(roundTrip, query);
  assert.equal(ledgerBackendQuery(query), "limit=10&offset=20&order=desc&direction=LONG");
}

// ---- the open part; addresses from before the page had parts still open what they showed ---------
assert.equal(explorerView({}), "result");
assert.equal(explorerView({ view: "trades" }), "trades");
assert.equal(explorerView({ view: "nonsense" }), "result");
assert.equal(explorerView({ view: "result", limit: "10" }), "result", "a stated part wins");
assert.equal(explorerView({ direction: "LONG" }), "trades");
assert.equal(explorerView({ direction: "", q: "" }), "result");
assert.equal(explorerView({ limit: "10", pa_window: "30" }), "time");
assert.equal(explorerHref(ID), `/backtests/${ID}/trades`);
assert.equal(explorerHref(ID, "time"), `/backtests/${ID}/trades?view=time`);
assert.deepEqual([172800, 86400, 7200, 90, 60, 0, 1].map(durationText), ["2 days", "1 day", "2 hours", "90 seconds", "1 minute", "0 seconds", "1 second"]);
assert.equal(durationText(-1), null);
assert.equal(durationText(1.5), null);

// ---- equity assembly: missing, duplicated, reordered, mixed, incomplete -------------------------
const point = (i) => ({ bar_index: i, exposure: "0", strategy_equity: "1", drawdown: "0", realized_balance: "1" });
const page = (from, count, over = {}) => ({
  state: "AVAILABLE", experiment_id: ID, content_hash: "h1", bar_count: 6, reason: null,
  series: Array.from({ length: count }, (_, k) => point(from + k)),
  page: { limit: 3, offset: from, returned: count, has_more: from + count < 6 }, ...over,
});
{
  const ok = assembleEquitySeries([page(0, 3), page(3, 3)]);
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.points.map((p) => p.bar_index), [0, 1, 2, 3, 4, 5]);
}
const refuse = (pages, reason) => {
  const result = assembleEquitySeries(pages);
  assert.equal(result.ok, false);
  assert.equal(result.reason, reason);
};
refuse([], "NO_EQUITY_PAGE_RETURNED");
refuse([page(0, 3)], "EQUITY_SERIES_INCOMPLETE");
refuse([page(0, 3), page(2, 3)], "EQUITY_PAGE_OFFSET_DISCONTINUITY");
refuse([page(0, 3), page(4, 2, { page: { limit: 3, offset: 3, returned: 2, has_more: false } })], "EQUITY_POINT_MISSING_DUPLICATED_OR_OUT_OF_ORDER");
refuse([page(0, 3), page(3, 3, { content_hash: "h2" })], "EQUITY_PAGES_FROM_DIFFERENT_EVIDENCE_VERSIONS");
refuse([{ ...page(0, 3), series: [point(0), point(2), point(1)] }, page(3, 3)], "EQUITY_POINT_MISSING_DUPLICATED_OR_OUT_OF_ORDER");
refuse([{ ...page(0, 3), series: [point(0), point(0), point(1)] }, page(3, 3)], "EQUITY_POINT_MISSING_DUPLICATED_OR_OUT_OF_ORDER");
refuse([{ ...page(0, 3), page: { limit: 3, offset: 0, returned: 2, has_more: true } }, page(3, 3)], "EQUITY_PAGE_RETURNED_COUNT_MISMATCH");
refuse([page(0, 3, { bar_count: 7 }), page(3, 3, { bar_count: 7 })], "EQUITY_POINT_COUNT_DIFFERS_FROM_BAR_COUNT");
refuse([{ state: "UNAVAILABLE", reason: "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT", series: [], page: { limit: 1, offset: 0, returned: 0, has_more: false } }], "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT");
{ // a single full page
  const only = assembleEquitySeries([page(0, 6, { page: { limit: 1000, offset: 0, returned: 6, has_more: false } })]);
  assert.equal(only.ok, true);
}

// ---- chart identity and markers ----------------------------------------------------------------
const ledger = { dataset_version_id: "d1", instrument_id: "FICTIONAL-1" };
assert.equal(chartIdentity({ dataset_version_id: "d1", instrument: null }, ledger).ok, true);
assert.equal(chartIdentity({ dataset_version_id: "d1", instrument: "FICTIONAL-1" }, ledger).ok, true);
assert.equal(chartIdentity({ dataset_version_id: "d2", instrument: null }, ledger).reason, "CHART_DATASET_DIFFERS_FROM_LEDGER");
assert.equal(chartIdentity({ dataset_version_id: "d1", instrument: "OTHER" }, ledger).reason, "CHART_INSTRUMENT_DIFFERS_FROM_LEDGER");
assert.equal(chartIdentity({ dataset_version_id: "d1", instrument: null }, { dataset_version_id: null, instrument_id: null }).reason, "LEDGER_DATASET_IDENTITY_MISSING");
assert.equal(matchingChartSeries([{ dataset_version_id: "d1", instrument: null }, { dataset_version_id: "d2", instrument: null }], ledger).length, 1);

const day = (n) => `2026-01-0${n}T00:00:00Z`;
const candles = [1, 2, 3, 4].map((n) => ({ open_at: day(n), close_at: day(n + 1) }));
const trade = { entry_at: day(2), entry_price: "102", exit_at: day(4), exit_price: "105.50" };
{
  const [entry, exit] = tradeMarkers(trade, candles);
  assert.deepEqual([entry.kind, entry.candle, entry.price], ["ENTRY", 1, "102"]);
  assert.deepEqual([exit.kind, exit.candle, exit.price], ["EXIT", 3, "105.50"], "the recorded price text is carried exactly");
  const outside = tradeMarkers({ ...trade, entry_at: "2025-12-31T00:00:00Z" }, candles);
  assert.equal(outside[0].candle, null, "outside the loaded range is stated, not snapped to the nearest candle");
  const open = tradeMarkers({ ...trade, exit_at: null, exit_price: null }, candles);
  assert.deepEqual(open.map((m) => m.kind), ["ENTRY"], "an open trade has no exit marker");
  assert.equal(tradeMarkers({ ...trade, entry_at: "not-a-time" }, candles)[0].candle, null);
}

// ---- presentation-only numbers never become zero -------------------------------------------------
assert.equal(plotNumber("1.0123456789012345678901234567"), Number("1.0123456789012345678901234567"));
assert.equal(plotNumber("-0.25"), -0.25);
for (const bad of ["", "NaN", "Infinity", "1e5", "abc", " 1", "1,5", "UNAVAILABLE"]) assert.equal(plotNumber(bad), null, bad);

console.log("trade-explorer: OK");
