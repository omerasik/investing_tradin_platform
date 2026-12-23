/* eslint-disable @typescript-eslint/no-require-imports -- Pure-logic checks, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText, file);

const { buildValuationRequest, EMPTY_VALUATION, emptyScenario, filedInputs, missingValuationInputs, nextScenarioName, readValuationAnswer, validateValuation } = require(path.join(__dirname, "../app/lib/valuation-calculator.ts"));

const row = (over = {}) => ({
  name: "Base case", growth_percent: "-5.00000000", terminal_growth_percent: "0.00000000", required_return_percent: "10.00000000", value_per_share: "130.00000000",
  total_value: "1300.00000000", forecast_value: "300.00000000", value_after_forecast: "1000.00000000", after_forecast_percent: "76.9231",
  value_above_price_percent: "30.0000", growth_assumed_by_price_percent: "-2.1000", growth_assumed_reason: null,
  years: [{ year: 1, cash_flow: "110.00000000", present_value: "100.00000000" }], ...over,
});
const answer = (over = {}) => ({ calculation_version: "valuation-calculator-v1", free_cash_flow: "100.00000000", shares_outstanding: "10.00000000",
  forecast_years: 1, price: "100.00000000", scenarios: [row()], limitations: ["l"], ...over });
const unpriced = { value_above_price_percent: null, growth_assumed_by_price_percent: null, growth_assumed_reason: null };

assert.equal(validateValuation(answer()).ok, true);
assert.equal(validateValuation(answer({ price: null, scenarios: [row(unpriced)] })).ok, true);
assert.equal(validateValuation(answer({ scenarios: [row({ growth_assumed_by_price_percent: null, growth_assumed_reason: "PRICE_ABOVE_ANY_GROWTH" })] })).ok, true);
for (const [name, body, reason] of [
  ["not an object", [], "VALUATION_BODY_NOT_AN_OBJECT"],
  ["version", answer({ calculation_version: "v2" }), "VALUATION_VERSION_UNSUPPORTED"],
  ["float", answer({ free_cash_flow: 100 }), "VALUATION_FIELD_INVALID:free_cash_flow"],
  ["years", answer({ forecast_years: "1" }), "VALUATION_FIELD_INVALID:forecast_years"],
  ["no scenarios", answer({ scenarios: [] }), "VALUATION_SCENARIOS_MISSING"],
  ["exponent", answer({ scenarios: [row({ value_per_share: "1E2" })] }), "SCENARIO_FIELD_INVALID:value_per_share"],
  ["price without comparison", answer({ scenarios: [row(unpriced)] }), "SCENARIO_PRICE_FIELDS_INVALID"],
  ["comparison without price", answer({ price: null }), "SCENARIO_PRICE_FIELDS_INVALID"],
  ["unknown reason", answer({ scenarios: [row({ growth_assumed_by_price_percent: null, growth_assumed_reason: "X" })] }), "SCENARIO_PRICE_FIELDS_INVALID"],
  ["year missing", answer({ scenarios: [row({ years: [] })] }), "SCENARIO_YEARS_INVALID"],
  ["no limits stated", answer({ limitations: [] }), "VALUATION_LIMITATIONS_MISSING"],
]) assert.deepEqual(validateValuation(body), { ok: false, reason }, name);

const reasons = [{ code: "missing_input", field: "price", message: "m" }];
assert.equal(readValuationAnswer(200, answer()).kind, "VALUE");
assert.equal(readValuationAnswer(200, answer({ price: 1 })).kind, "FAILED", "an unreadable answer never shows a value");
assert.deepEqual(readValuationAnswer(422, { detail: { code: "VALUATION_REFUSED", reasons } }), { kind: "REFUSED", reasons });
for (const [status, body] of [[422, { detail: [{ msg: "x" }] }], [422, { detail: { code: "VALUATION_REFUSED", reasons: [] } }], [401, {}], [429, {}], [502, null], [500, answer()]])
  assert.equal(readValuationAnswer(status, body).kind, "FAILED", String(status));

// --- Nothing is filled in for the reader, and an empty field is never sent as a value. ---
assert.deepEqual(missingValuationInputs(EMPTY_VALUATION), ["Free cash flow", "Shares outstanding", "Forecast years",
  "Base case: growth per year", "Base case: growth after that", "Base case: required return"]);
assert.deepEqual(buildValuationRequest(EMPTY_VALUATION), { scenarios: [{ name: "Base case" }] });
const full = { free_cash_flow: " 100 ", shares_outstanding: "10", forecast_years: "3", price: "", scenarios: [{ name: "A", growth_percent: "1", terminal_growth_percent: "0", required_return_percent: "9" }] };
assert.deepEqual(missingValuationInputs(full), []);
assert.deepEqual(buildValuationRequest(full), { free_cash_flow: "100", shares_outstanding: "10", forecast_years: "3", scenarios: full.scenarios });
assert.equal(nextScenarioName([emptyScenario("Base case")]), "Scenario 2");
assert.equal(nextScenarioName([emptyScenario("Base case"), emptyScenario("scenario 3")]), "Scenario 4", "a name in use is skipped");

// --- Filed figures come from the latest annual report alone; a missing one keeps its reason. ---
const view = (flow, shares) => ({ instrument_id: "i", symbol: "S", synthetic_demo: false, periods: { quarterly: [], annual: [
  { period_end: "2025-12-31", ratios: [flow], line_items: [shares] },
  { period_end: "2024-12-31", ratios: [{ ratio_id: "free_cash_flow", state: "AVAILABLE", value: "7", reasons: [] }], line_items: [] }] } });
const flow = { ratio_id: "free_cash_flow", state: "AVAILABLE", value: "1200.5000", currency: "USD", reasons: [] };
const shares = { line_item: "WEIGHTED_SHARES_DILUTED", state: "AVAILABLE", value: "1000" };
assert.deepEqual(filedInputs(view(flow, shares)), { instrumentId: "i", name: "S", currency: "USD", synthetic: false,
  cashFlow: { value: "1200.5", period: "year to 2025-12-31" }, shares: { value: "1000", period: "year to 2025-12-31" } });
const lacking = filedInputs(view({ ...flow, state: "UNAVAILABLE", value: null, reasons: ["INPUT_MISSING"] }, { ...shares, state: "UNAVAILABLE", value: undefined, reason: "CONFLICTING_FACTS" }));
assert.deepEqual([lacking.cashFlow, lacking.shares], [{ value: null, reason: "INPUT_MISSING" }, { value: null, reason: "CONFLICTING_FACTS" }], "an older year is never used instead");
assert.equal(filedInputs({ ...view(flow, shares), periods: { annual: [], quarterly: [] } }).cashFlow.value, null);

console.log("valuation calculator contract tests passed");
