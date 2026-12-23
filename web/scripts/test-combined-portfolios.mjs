import assert from "node:assert/strict";
import { buildRatePayload, usualCurrency, validateCombined } from "../app/lib/combined-portfolios.ts";

const rate = { rate_id: "r", currency: "USD", quote_currency: "TRY", rate: "40.50000000", as_of: "2026-05-04", source: "USER_PROVIDED_UNVERIFIED", source_note: "Central bank" };
const lira = { portfolio_id: "1", name: "A", currency: "TRY", own_value: "10.00000000", rate: null, value: "10.00000000", weight: "0.1", unavailable_reason: null };
const dollar = { portfolio_id: "2", name: "B", currency: "USD", own_value: "2.00000000", rate, value: "81.00000000", weight: "0.9", unavailable_reason: null };
const body = (change = {}) => ({ version: "v", currency: "TRY", total_value: "91.00000000", unavailable_reasons: [], missing_rates: [], oldest_day: "2026-05-04", newest_day: "2026-05-04", rows: [lira, dollar], ...change });
const reason = (value, currency = "TRY") => { const result = validateCombined(value, currency); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
const unknown = { ...dollar, rate: null, value: null, weight: null, unavailable_reason: "MISSING_EXCHANGE_RATE:USD" };
assert.equal(reason(body({ rows: [lira, unknown], total_value: null })), "ok");
assert.equal(reason(body({ rows: [lira, unknown] })), "COMBINED_TOTAL_WITHOUT_EVERY_PART", "a sum with a missing part is refused");
assert.equal(reason(body({ total_value: null })), "COMBINED_TOTAL_WITHOUT_EVERY_PART");
assert.equal(reason(body({ rows: [], total_value: "0" })), "COMBINED_TOTAL_WITHOUT_EVERY_PART");
assert.equal(reason(body({ rows: [lira, { ...dollar, rate: null }] })), "COMBINED_VALUE_WITHOUT_RATE", "two currencies are never added without a rate");
assert.equal(reason(body({ rows: [lira, { ...dollar, rate: null, own_value: "0.00000000", value: "0.00000000" }] })), "ok");
assert.equal(reason(body({ rows: [lira, { ...dollar, rate: { ...rate, currency: "EUR" } }] })), "COMBINED_RATE_INVALID");
assert.equal(reason(body({ rows: [lira, { ...dollar, rate: { ...rate, source: "VERIFIED" } }] })), "COMBINED_RATE_INVALID");
assert.equal(reason(body({ rows: [lira, { ...dollar, value: 81 }] })), "COMBINED_ROW_INVALID");
assert.equal(reason(body({ rows: [lira, { ...dollar, unavailable_reason: "X" }] })), "COMBINED_ROW_WITHOUT_REASON");
assert.equal(reason(body(), "USD"), "COMBINED_CURRENCY_MISMATCH");
assert.equal(reason(null), "COMBINED_BODY_INVALID");

assert.equal(usualCurrency(["USD", "TRY", "TRY"]), "TRY");
assert.equal(usualCurrency(["USD", "TRY"]), "USD");
assert.equal(usualCurrency([]), null);

const form = { currency: "USD", quote_currency: "TRY", rate: " 40.5 ", as_of: "2026-05-04", source_note: " Central bank " };
assert.deepEqual(buildRatePayload(form, "2026-05-04"), { payload: { ...form, rate: "40.5", source_note: "Central bank" } });
for (const [change, message] of [[{ rate: "0" }, /positive/], [{ rate: "-1" }, /positive/], [{ rate: "1e3" }, /positive/], [{ rate: "0.0000613245" }, /8 decimals/],
  [{ as_of: "2026-05-05" }, /future/], [{ as_of: "" }, /date/], [{ source_note: " " }, /where you read/]]) assert.match(buildRatePayload({ ...form, ...change }, "2026-05-04").error, message);
console.log("combined portfolios: ok");
