import assert from "node:assert/strict";
import { buildRebalanceRequest, percentSum, readRebalanceAnswer, validateRebalance } from "../app/lib/rebalance.ts";

const row = (change = {}) => ({ instrument_id: "a", symbol: "AAA", current_value: "600.00000000", current_percent: "60", target_percent: "50",
  trade_amount: "-100.00000000", trade_quantity: "-10.00000000", price: "10.00000000", value_after: "500.00000000", percent_after: "50", ...change });
const body = (change = {}) => ({ version: "v", currency: "USD", contribution: "0.00000000", total_after: "1000.00000000", total_bought: "0.00000000", total_sold: "100.00000000", cost_percent: "0", total_cost: "0.00000000",
  reaches_targets: true, oldest_price_day: "2026-01-05", newest_price_day: "2026-01-05", limitations: ["No fees."],
  cash: { before: "400.00000000", percent_before: "40", target_percent: "50", after: "500.00000000", percent_after: "50" }, rows: [row()], ...change });
const reason = (value, sell = true) => { const result = validateRebalance(value, sell); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
assert.equal(reason(body(), false), "PLAN_SELLS_UNASKED");
assert.equal(reason(body({ total_after: "1000.00000001" })), "PLAN_DOES_NOT_ADD_UP");
const costly = { total_after: "999.00000000", total_cost: "1.00000000", cost_percent: "1", cash: { ...body().cash, after: "499.00000000" } };
assert.equal(reason(body(costly)), "ok");
assert.equal(reason(body({ ...costly, total_cost: "2.00000000" })), "PLAN_DOES_NOT_ADD_UP", "the cost is the value that is gone");
assert.equal(reason(body({ total_cost: undefined })), "PLAN_FIELD_INVALID");
assert.equal(reason(body({ total_cost: "-1.00000000" })), "PLAN_COST_INVALID");
assert.equal(reason(body({ rows: [row({ value_after: "501.00000000" })] })), "PLAN_ROW_DOES_NOT_ADD_UP");
assert.equal(reason(body({ rows: [row({ trade_amount: -100 })] })), "PLAN_ROW_INVALID");
assert.equal(reason(body({ rows: [row({ trade_quantity: null, price: null })] })), "ok", "an instrument that is not held has no quantity");
assert.equal(reason(body({ cash: { ...body().cash, after: "-1.00000000" } })), "PLAN_SPENDS_TOO_MUCH");
assert.equal(reason(body({ limitations: [] })), "PLAN_LIMITATIONS_MISSING");
assert.equal(reason(null), "PLAN_BODY_INVALID");

const reasons = [{ code: "missing_price", field: null, message: "Enter a current price for AAA first." }];
assert.deepEqual(readRebalanceAnswer(422, { detail: { code: "REBALANCE_PLAN_REFUSED", reasons } }, true), { kind: "REFUSED", reasons });
for (const [status, words] of [[403, /signed in/], [404, /no longer exists/], [422, /not accepted/], [429, /Too many/], [503, /did not answer/]]) assert.match(readRebalanceAnswer(status, { detail: "x" }, true).message, words);
assert.match(readRebalanceAnswer(200, {}, true).message, /PLAN_BODY_INVALID/);

const form = { targets: [{ instrument_id: "a", percent: " 60 ", whole_units: true }, { instrument_id: "b", percent: "", whole_units: false }], cash_percent: "", contribution: " 500 ", cost_percent: " 0.1", allow_selling: false };
assert.equal(JSON.stringify(buildRebalanceRequest(form)), '{"targets":[{"instrument_id":"a","percent":"60","whole_units":true},{"instrument_id":"b","whole_units":false}],"contribution":"500","cost_percent":"0.1","allow_selling":false}');

assert.deepEqual(percentSum(["33.3", "33.3", ""]), { sum: "66.6", left: "33.4", over: null });
assert.deepEqual(percentSum(["60", "40.00000001"]), { sum: "100.00000001", left: null, over: "0.00000001" });
assert.deepEqual(percentSum(["0.1", "0.2", "99.7"]), { sum: "100", left: null, over: null });
assert.deepEqual(percentSum([]), { sum: "0", left: "100", over: null });
assert.equal(percentSum(["1e2"]), null);
console.log("rebalance: ok");
