import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  LINE_ITEM_LABELS, SUBSTITUTE_TEXT, substitutesIn,
  asOfInstant, distinctReasons, fundamentalsBackendQuery, fundamentalsHref, parseFundamentalsQuery, reasonText, validateFundamentalsView,
} from "../app/lib/fundamentals-workspace.ts";

// query: basis is a view choice with a default; as_of has none and must be a real day
assert.deepEqual(parseFundamentalsQuery({}), { basis: "annual", asOfDay: null, notices: [] });
assert.equal(parseFundamentalsQuery({ basis: "quarterly" }).basis, "quarterly");
assert.equal(parseFundamentalsQuery({ basis: "ttm" }).notices.length, 1);
assert.equal(parseFundamentalsQuery({ as_of: "2026-02-30" }).asOfDay, null);
assert.equal(parseFundamentalsQuery({ as_of: "2026-02-30" }).notices.length, 1);
assert.equal(parseFundamentalsQuery({ as_of: "2026-06-01" }).asOfDay, "2026-06-01");
assert.equal(asOfInstant("2026-06-01"), "2026-06-01T23:59:59Z");
assert.equal(fundamentalsBackendQuery(null), "");
assert.equal(fundamentalsBackendQuery("2026-06-01"), "as_of=2026-06-01T23%3A59%3A59Z");
assert.equal(fundamentalsHref("US:XNAS:AAPL", { basis: "quarterly", asOfDay: "2026-06-01" }), "/instruments/US%3AXNAS%3AAAPL/fundamentals?basis=quarterly&as_of=2026-06-01");

const period = (over = {}) => ({ period_end: "2025-12-31", line_items: [], ratios: [], ...over });
const base = (over = {}) => ({
  schema_version: "fundamentals-workspace-view-v1", state: "AVAILABLE", evidence_classification: "FIXTURE_OR_UNVERIFIED",
  periods: { annual: [period()], quarterly: [] }, coverage: {}, definitions: {}, ratio_groups: { valuation: ["pe_annual"] },
  market: { state: "UNAVAILABLE" }, truncated: {}, filings: [], limitations: [], ...over,
});
assert.equal(validateFundamentalsView(base()).ok, true);
for (const [name, body, reason] of [
  ["not an object", null, "FUNDAMENTALS_BODY_NOT_AN_OBJECT"],
  ["wrong schema", base({ schema_version: "x" }), "FUNDAMENTALS_SCHEMA_VERSION_UNSUPPORTED"],
  ["bad state", base({ state: "READY" }), "FUNDAMENTALS_STATE_INVALID"],
  ["periods missing", base({ periods: { annual: [] } }), "FUNDAMENTALS_PERIODS_MISSING"],
  ["unavailable with periods", base({ state: "UNAVAILABLE" }), "FUNDAMENTALS_UNAVAILABLE_WITH_PERIODS"],
  ["available figure without exact decimal", base({ periods: { annual: [period({ ratios: [{ ratio_id: "gross_margin", state: "AVAILABLE", value: "0.4e0" }] })], quarterly: [] } }), "FUNDAMENTALS_PERIOD_INVALID"],
  ["valuation value without market evidence", base({ periods: { annual: [period({ ratios: [{ ratio_id: "pe_annual", state: "AVAILABLE", value: "12.5" }] })], quarterly: [] } }), "FUNDAMENTALS_VALUATION_WITHOUT_MARKET_EVIDENCE"],
]) {
  const checked = validateFundamentalsView(body);
  assert.equal(checked.ok, false, name);
  assert.equal(checked.reason, reason, name);
}
const sha = "a".repeat(64);
const verified = { state: "AVAILABLE", price: "24.000000000000", currency: "USD", observed_at: "2026-02-24T21:00:00+00:00",
  ingested_at: "2026-02-24T22:00:00+00:00", raw_payload_sha256: sha, content_sha256: sha, source: { provider: "p" }, assumptions: ["a"] };
const priced = { annual: [period({ ratios: [{ ratio_id: "pe_annual", state: "AVAILABLE", value: "12.5" }] })], quarterly: [] };
// a market block without full provenance, a non-positive or non-decimal price is refused
for (const bad of [{ state: "AVAILABLE" }, { ...verified, price: "0" }, { ...verified, price: "1e3" }, { ...verified, content_sha256: "" }, { ...verified, source: undefined }]) {
  assert.equal(validateFundamentalsView(base({ market: bad, periods: priced })).reason, "FUNDAMENTALS_MARKET_EVIDENCE_INCOMPLETE");
}
assert.equal(validateFundamentalsView(base({ market: verified, periods: priced })).ok, true);
// the same valuation value is accepted only when market evidence is AVAILABLE
assert.equal(validateFundamentalsView(base({ market: verified, periods: { annual: [period({ ratios: [{ ratio_id: "pe_annual", state: "AVAILABLE", value: "12.5" }] })], quarterly: [] } })).ok, true);

assert.equal(reasonText("ANNUAL_PERIOD_REQUIRED"), "Annual periods only");
assert.deepEqual(substitutesIn(["OTHER_CODE", "CAPEX_INCLUDES_SOFTWARE_AND_OTHER_INTANGIBLE_ASSETS"]), ["CAPEX_INCLUDES_SOFTWARE_AND_OTHER_INTANGIBLE_ASSETS"]);
assert.deepEqual(substitutesIn(undefined), []);
// every substitute and line item of the engine has its words here
const engine = readFileSync(new URL("../../src/trade_platform/fundamentals_ratio_engine_v1.py", import.meta.url), "utf8");
const block = (from, to) => engine.slice(engine.indexOf(from), engine.indexOf(to, engine.indexOf(from)));
assert.deepEqual([...block("SUBSTITUTES: Mapping", "\n}\n").matchAll(/^ +"([A-Z_]+)"\),$/gm)].map((m) => m[1]).sort(), Object.keys(SUBSTITUTE_TEXT).sort());
assert.deepEqual([...block("class LineItemV1", "\n\n\n").matchAll(/= "([A-Z_]+)"/g)].map((m) => m[1]).sort(), Object.keys(LINE_ITEM_LABELS).sort());
assert.equal(reasonText(null), "Unavailable");
assert.equal(reasonText("SOMETHING_NEW"), "something new");
const reasons = distinctReasons([
  { state: "UNAVAILABLE", reasons: ["MARKET_INPUT_MISSING"] }, { state: "UNAVAILABLE", reason: "INPUT_MISSING" },
  { state: "UNAVAILABLE", reasons: ["MARKET_INPUT_MISSING"] }, { state: "AVAILABLE" },
]);
assert.equal(reasons.get("MARKET_INPUT_MISSING"), 2);
assert.equal(reasons.get("INPUT_MISSING"), 1);
assert.equal(reasons.size, 2);
console.log("fundamentals workspace contract: ok");
