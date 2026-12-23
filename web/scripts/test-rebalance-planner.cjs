/* eslint-disable @typescript-eslint/no-require-imports -- Pure-logic checks, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText, file);

const { buildRebalanceRequest, formFrom, missingRebalanceInputs, newHolding, readRebalanceAnswer, targetSum, validateRebalance } = require(path.join(__dirname, "../app/lib/rebalance-planner.ts"));

const row = (over = {}) => ({ name: "A", action: "BUY", units: "1.00000000", amount: "10.00000000", cost: "0.00000000", quantity_after: "2.00000000", value_after: "20.00000000", share_after_percent: "100.0000", ...over });
const plan = (over = {}) => ({ rows: [row()], trades: 1, total_cost: "0.00000000", cash_after: "0.00000000", cash_share_after_percent: "0.0000", total_after: "20.00000000", largest_gap_percent: "0.0000", ...over });
const answer = (over = {}) => ({ calculation_version: "rebalance-planner-v1", total_before: "20.00000000", free_cash: "10.00000000", free_cash_share_percent: "50.0000", cash_target_percent: "0.00000000", largest_gap_percent: "50.0000",
  holdings: [{ name: "A", value: "10.00000000", share_percent: "50.0000", target_percent: "100.00000000" }], new_money_only: plan(), buy_and_sell: plan(), limitations: ["l"], ...over });

assert.equal(validateRebalance(answer()).ok, true);
assert.equal(validateRebalance(answer({ buy_and_sell: plan({ rows: [row({ action: "SELL" })] }) })).ok, true);
for (const [name, body, reason] of [
  ["not an object", [], "REBALANCE_BODY_NOT_AN_OBJECT"],
  ["version", answer({ calculation_version: "v2" }), "REBALANCE_VERSION_UNSUPPORTED"],
  ["float", answer({ free_cash: 10 }), "REBALANCE_FIELD_INVALID"],
  ["negative cash", answer({ new_money_only: plan({ cash_after: "-1.00000000" }) }), "PLAN_INVALID"],
  ["a sale in the plan without sales", answer({ new_money_only: plan({ rows: [row({ action: "SELL" })] }) }), "PLAN_ACTION_INVALID"],
  ["row lost", answer({ buy_and_sell: plan({ rows: [] }) }), "PLAN_ROWS_INCOMPLETE"],
  ["row of another holding", answer({ buy_and_sell: plan({ rows: [row({ name: "B" })] }) }), "PLAN_ROW_INVALID"],
  ["no limits stated", answer({ limitations: [] }), "REBALANCE_LIMITATIONS_MISSING"],
]) assert.deepEqual(validateRebalance(body), { ok: false, reason }, name);
assert.equal(readRebalanceAnswer(422, { detail: { code: "REBALANCE_REFUSED", reasons: [{ code: "c", field: "cash", message: "m" }] } }).kind, "REFUSED");
assert.equal(readRebalanceAnswer(422, { detail: { code: "VALUATION_REFUSED", reasons: [{ code: "c", field: "cash", message: "m" }] } }).kind, "FAILED");

// The portfolio supplies quantity, price and cash. Targets, new money and cost start empty and are asked for by name.
const held = (over) => ({ symbol: "A", quantity: "10.00000000", price: "20.50000000", price_as_of: "2026-12-01", ...over });
const form = formFrom({ snapshot: { holdings: [held(), held({ symbol: "B", quantity: "0.25000000" })] } });
assert.deepEqual(form.holdings.map((h) => [h.name, h.quantity, h.price, h.whole_units, h.target_percent]), [["A", "10", "20.5", true, ""], ["B", "0.25", "20.5", false, ""]]);
assert.deepEqual(missingRebalanceInputs(form), ["New money", "Trading cost", "A: target percentage", "B: target percentage", "Cash: target percentage"]);
assert.deepEqual(missingRebalanceInputs({ ...form, holdings: [newHolding()] }).slice(2, 5), ["Holding 1: name", "Holding 1: price", "Holding 1: target percentage"]);
const request = buildRebalanceRequest({ ...form, new_money: " 5 " }, "200.00000000");
assert.deepEqual([request.cash, request.new_money, "cost_percent" in request, request.holdings[0]], ["200", "5", false, { name: "A", quantity: "10", price: "20.5", whole_units: true }]);

const typed = (...targets) => ({ ...form, cash_target_percent: targets.pop(), holdings: targets.map((target_percent) => ({ ...newHolding(), target_percent })) });
assert.equal(targetSum(typed("33.3", "33.4", "33.3")), "100");
assert.equal(targetSum(typed("0.1", "0.2", "")), "0.3");
assert.equal(targetSum(typed("", "", "")), "0");
assert.equal(targetSum(typed("1,5", "2", "")), null);
console.log("Rebalance planner: contract, prefill, missing inputs and target sum OK");
