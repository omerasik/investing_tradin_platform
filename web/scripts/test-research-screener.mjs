import assert from "node:assert/strict";
import {
  MAX_COMPARE, MAX_WATCHLIST, compareQuery, parseScreenerQuery, parseWatchlist, screenerBackendQuery, screenerHref, serializeWatchlist,
  savedWatchlist, toggleCompare, toggleWatch, validateScreenerView, validFilter, visibleMetrics, watchQuery,
} from "../app/lib/research-screener.ts";

const M = new Set(["gross_margin", "revenue_growth_yoy", "pe_annual"]);

// query parsing: invalid input is dropped with a notice, never guessed
const q = parseScreenerQuery({ filter: ["gross_margin:gte:0.3", "nope:gte:1", "gross_margin:gte:abc", "gross_margin:gte:1:2"], sort: "revenue_growth_yoy", asset_class: "CRYPTO", compare: "a:b,c,c", as_of_day: "2026-02-30" }, M);
assert.deepEqual(q.filters, ["gross_margin:gte:0.3"]);
assert.equal(q.sort, "revenue_growth_yoy:desc");
assert.equal(q.assetClass, "");
assert.deepEqual(q.compare, ["a:b", "c"]);
assert.equal(q.asOfDay, null);
assert.ok(q.notices.length >= 4);
assert.equal(parseScreenerQuery({ sort: "score:desc" }, M).sort, "symbol:asc");
assert.equal(parseScreenerQuery({ sort: "gross_margin:sideways" }, M).sort, "symbol:asc");
assert.equal(parseScreenerQuery({ sort: "symbol" }, M).sort, "symbol:asc");
assert.equal(parseScreenerQuery({ offset: "-3" }, M).offset, 0);
assert.equal(parseScreenerQuery({ view: "watchlist" }, M).view, "watchlist");
assert.equal(parseScreenerQuery({ filter: Array(9).fill("gross_margin:gte:0") }, M).filters.length, 6);
assert.equal(parseScreenerQuery({ compare: "a,b,c,d,e,f,g" }, M).compare.length, MAX_COMPARE);
assert.equal(validFilter("gross_margin:lt:-0.5", M), true);
assert.equal(validFilter("gross_margin:lt:NaN", M), false);
assert.equal(validFilter("gross_margin:lt:1e5", M), false);

// backend query: end-of-day as-of, repeated filter keys, explicit ids
const bq = new URLSearchParams(screenerBackendQuery({ ...q, asOfDay: "2026-06-01", offset: 25 }, ["US:XNAS:A"]));
assert.equal(bq.get("as_of"), "2026-06-01T23:59:59Z");
assert.deepEqual(bq.getAll("filter"), ["gross_margin:gte:0.3"]);
assert.deepEqual(bq.getAll("instrument_id"), ["US:XNAS:A"]);
assert.equal(bq.get("offset"), null); // explicit id sets are not paged
assert.equal(new URLSearchParams(screenerBackendQuery({ ...q, offset: 25 })).get("offset"), "25");
assert.equal(screenerHref({}), "/instruments/screener");

// columns: an unknown set falls back to the key figures; a metric that sorts or filters the list is always shown
assert.equal(parseScreenerQuery({ columns: "nope" }, M).columns, "key");
assert.equal(screenerHref({ columns: "valuation" }), "/instruments/screener?columns=valuation");
assert.equal(screenerHref({ columns: "key" }), "/instruments/screener");
const defs = [["revenue_growth_yoy", "growth"], ["gross_margin", "profitability"], ["pe_annual", "valuation"]].map(([metric_id, group]) => ({ metric_id, group, label: metric_id, group_label: group, display: "multiple" }));
const shown = (over) => visibleMetrics({ columns: "key", sort: "symbol:asc", filters: [], ...over }, defs).map((m) => m.metric_id);
assert.deepEqual(shown({}), ["revenue_growth_yoy", "pe_annual"]);
assert.deepEqual(shown({ columns: "valuation" }), ["pe_annual"]);
assert.deepEqual(shown({ columns: "valuation", sort: "revenue_growth_yoy:desc", filters: ["gross_margin:gte:0.3"] }), ["revenue_growth_yoy", "gross_margin", "pe_annual"]);
assert.deepEqual(shown({ columns: "valuation", sort: "pe_annual:asc" }), ["pe_annual"]);
assert.equal(screenerHref({ filters: ["gross_margin:gte:0.3"], compare: ["a", "b"], view: "watchlist" }), "/watchlist?filter=gross_margin%3Agte%3A0.3&compare=a%2Cb");
// conditions and a past date set on the screener do not follow to the watch list, where no control would show them
assert.equal(screenerHref(watchQuery(parseScreenerQuery({ filter: "gross_margin:gte:0.3", query: "x", as_of_day: "2026-01-02", compare: "a", columns: "growth" }, M))), "/watchlist?compare=a&columns=growth");

// the comparison is an explicit id set: search and asset class never drop members; as_of is kept
const cq = new URLSearchParams(screenerBackendQuery(compareQuery({ ...q, query: "zz", assetClass: "ETF", asOfDay: "2026-06-01" }), ["a", "b"]));
assert.equal(cq.get("query"), null);
assert.equal(cq.get("asset_class"), null);
assert.deepEqual(cq.getAll("filter"), []);
assert.equal(cq.get("as_of"), "2026-06-01T23:59:59Z");

// compare and watch list are bounded sets
let c = [];
for (const id of ["a", "b", "c", "d", "e", "f"]) c = toggleCompare(c, id);
assert.equal(c.length, MAX_COMPARE);
assert.deepEqual(toggleCompare(["a", "b"], "a"), ["b"]);
let w = [];
for (let i = 0; i < MAX_WATCHLIST + 5; i++) w = toggleWatch(w, `US:XNAS:S${i}`);
assert.equal(w.length, MAX_WATCHLIST);
assert.deepEqual(toggleWatch(["x"], "x"), []);
assert.deepEqual(toggleWatch([], "bad id;"), []);
assert.deepEqual(parseWatchlist(serializeWatchlist(["US:XNAS:A", "US:XNAS:A", "CRYPTO:SPOT:B"])), ["US:XNAS:A", "CRYPTO:SPOT:B"]);
assert.deepEqual(parseWatchlist("%E0%A4%A"), []);
assert.deepEqual(parseWatchlist(undefined), []);
// The saved list: an answer that is not a list is "cannot be read", never "empty".
assert.deepEqual(savedWatchlist({ instrument_ids: ["US:XNAS:A"], maximum: 25 }), ["US:XNAS:A"]);
assert.deepEqual(savedWatchlist({ instrument_ids: [] }), []);
for (const bad of [null, {}, [], { instrument_ids: "US:XNAS:A" }, { instrument_ids: [1] }, { instrument_ids: Array(MAX_WATCHLIST + 1).fill("a") }]) assert.equal(savedWatchlist(bad), null);
assert.deepEqual(parseWatchlist(encodeURIComponent("ok|<script>|also:ok")), ["ok", "also:ok"]);

// contract: an unavailable metric may carry no value (never zero); an available one must be exact decimal text
const cell = (over = {}) => ({ state: "AVAILABLE", value: "0.4", unit: "ratio", currency: null, reasons: [], origin: "CALCULATED", result_hash: "h", ...over });
const view = (metrics) => ({
  schema_version: "research-screener-v1", state: "AVAILABLE", content_hash: "a".repeat(64), metrics: [{ metric_id: "gross_margin", label: "Gross margin" }],
  not_comparable: [], page: { limit: 25, offset: 0, returned: 1, has_more: false }, rows: [{ instrument_id: "I", state: "AVAILABLE", metrics }],
});
assert.equal(validateScreenerView(view({ gross_margin: cell() })).ok, true);
assert.equal(validateScreenerView(view({ gross_margin: cell({ state: "UNAVAILABLE", value: null }) })).ok, true);
for (const bad of [cell({ state: "UNAVAILABLE", value: "0" }), cell({ value: "NaN" }), cell({ value: null }), cell({ value: 0.4 }), cell({ state: "MAYBE" })]) {
  assert.equal(validateScreenerView(view({ gross_margin: bad })).ok, false, JSON.stringify(bad));
}
assert.equal(validateScreenerView({ ...view({}), schema_version: "x" }).ok, false);
assert.equal(validateScreenerView({ ...view({}), content_hash: "short" }).ok, false);
assert.equal(validateScreenerView(null).ok, false);
console.log("research screener contract tests passed");
