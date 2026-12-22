import assert from "node:assert/strict";
import { buildPlanRequest, EMPTY_FORM, missingInputs, readPlanAnswer, reasonControl, validateTradePlan } from "../app/lib/trade-planner.ts";

const costs = { entry_fee: "0.00000000", exit_fee: "0.00000000", slippage: "0.00000000", total: "0.00000000" };
const target = { price: "110.00000000", close_percent: "100.00000000", quantity: "20.00000000", gross_gain: "200.00000000", net_gain: "200.00000000", net_reward_to_risk: "2.0000" };
const plan = (over = {}) => ({
  calculation_version: "trade-planner-v1", side: "LONG", quantity: "20.00000000", notional: "2000.00000000", margin: "2000.00000000", leverage: null,
  capital_needed: "2000.00000000", risk_amount: "100.00000000", risk_unused: "0.00000000", loss_at_stop: "100.00000000",
  loss_at_stop_percent_of_equity: "1.0000", gross_loss_at_stop: "100.00000000", gain_at_targets: "200.00000000", gross_gain_at_targets: "200.00000000",
  gross_reward_to_risk: "2.0000", net_reward_to_risk: "2.0000", break_even_win_rate_percent: "33.3334", break_even_price: "100.00000000",
  costs_at_stop: costs, costs_at_targets: costs, targets: [target], warnings: [], limitations: ["gap"], ...over,
});

assert.equal(validateTradePlan(plan()).ok, true);
assert.equal(validateTradePlan(plan({ gain_at_targets: "-5.00000000", net_reward_to_risk: "-0.0500", break_even_win_rate_percent: null })).ok, true, "a net loss at the target is a valid answer");
for (const [name, body, reason] of [
  ["not an object", null, "PLAN_BODY_NOT_AN_OBJECT"],
  ["version", plan({ calculation_version: "x" }), "PLAN_VERSION_UNSUPPORTED"],
  ["side", plan({ side: "BUY" }), "PLAN_SIDE_INVALID"],
  ["float size", plan({ quantity: 20 }), "PLAN_FIELD_INVALID:quantity"],
  ["exponent size", plan({ quantity: "2e1" }), "PLAN_FIELD_INVALID:quantity"],
  ["negative loss", plan({ loss_at_stop: "-1.00000000" }), "PLAN_FIELD_INVALID:loss_at_stop"],
  ["missing win rate", plan({ break_even_win_rate_percent: undefined }), "PLAN_FIELD_INVALID:break_even_win_rate_percent"],
  ["costs", plan({ costs_at_stop: { ...costs, total: null } }), "PLAN_COSTS_INVALID"],
  ["no targets", plan({ targets: [] }), "PLAN_TARGETS_MISSING"],
  ["target", plan({ targets: [{ ...target, quantity: 1 }] }), "PLAN_TARGET_INVALID"],
  ["warnings", plan({ warnings: ["x"] }), "PLAN_WARNINGS_INVALID"],
  ["no limits stated", plan({ limitations: [] }), "PLAN_LIMITATIONS_MISSING"],
]) {
  const checked = validateTradePlan(body);
  assert.equal(checked.ok, false, name);
  assert.equal(checked.reason, reason, name);
}

const reasons = [{ code: "zero_risk_distance", field: "stop_price", message: "m" }];
assert.equal(readPlanAnswer(200, plan()).kind, "PLAN");
assert.equal(readPlanAnswer(200, plan({ quantity: 1 })).kind, "FAILED", "an unreadable answer never shows a size");
assert.deepEqual(readPlanAnswer(422, { detail: { code: "TRADE_PLAN_REFUSED", reasons } }), { kind: "REFUSED", reasons });
for (const [status, body] of [[422, { detail: [{ msg: "x" }] }], [422, { detail: { code: "TRADE_PLAN_REFUSED", reasons: [] } }], [401, {}], [429, {}], [502, null], [500, plan()]])
  assert.equal(readPlanAnswer(status, body).kind, "FAILED", String(status));

// Nothing is filled in for the user, and nothing empty is sent as a value.
assert.deepEqual(missingInputs(EMPTY_FORM), ["Side", "Entry price", "Stop price", "Target 1 price", "Target 1 share", "Account equity", "Risk per trade",
  "Entry fee", "Exit fee", "Slippage", "Quantity step", "Minimum notional", "Contract multiplier"]);
assert.deepEqual(buildPlanRequest(EMPTY_FORM), { targets: [{}] });
const filled = { ...EMPTY_FORM, side: "SHORT", risk: " 25.50 ", targets: [{ price: "90", close_percent: "100" }], entry_price: "100", stop_price: "105", equity: "10000",
  entry_fee_percent: "0", exit_fee_percent: "0", slippage_percent: "0", quantity_step: "1", minimum_notional: "0", contract_multiplier: "1" };
assert.deepEqual(missingInputs(filled), [], "leverage is optional and a typed zero counts as an answer");
const sent = buildPlanRequest(filled);
assert.equal(sent.risk_percent, "25.50"); assert.ok(!("risk_amount" in sent) && !("leverage" in sent));
assert.equal(buildPlanRequest({ ...filled, risk_mode: "amount" }).risk_amount, "25.50");
assert.ok(Object.values(sent).every((value) => typeof value === "string" || Array.isArray(value)));
assert.equal(reasonControl("risk_amount"), "risk"); assert.equal(reasonControl("stop_price"), "stop_price"); assert.equal(reasonControl(null), null);
console.log("trade planner contract tests passed");
