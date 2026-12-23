/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the challenge odds answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { buildOddsRequest, EMPTY_ODDS, validateOdds } = require(path.join(__dirname, "..", "app/lib/challenge-odds.ts"));
const row = (change = {}) => ({ win_rate_percent: "50", target_percent: "25", loss_percent: "25", typed: true, ...change });
const body = (change = {}) => ({ version: "v", target_reached_percent: "25", total_loss_percent: "20.5", daily_loss_percent: "4.5", open_percent: "50", half_of_targets_by_day: 2, days: 2,
  average_trade_percent: "-0.1", break_even_win_rate_percent: "50", win_rates: [row(), row({ typed: false })], limitations: ["Two results."], ...change });
const reason = (value) => { const result = validateOdds(value); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
assert.equal(reason(body({ half_of_targets_by_day: null })), "ok");
assert.equal(reason(body({ open_percent: "50.0001" })), "ODDS_DO_NOT_ADD_UP");
assert.equal(reason(body({ open_percent: "-1", target_reached_percent: "76" })), "ODDS_FIELD_INVALID");
assert.equal(reason(body({ open_percent: 50 })), "ODDS_FIELD_INVALID");
assert.equal(reason(body({ win_rates: [row({ typed: false })] })), "ODDS_ROW_INVALID");
assert.equal(reason(body({ limitations: [] })), "ODDS_LIMITATIONS_MISSING");
assert.equal(reason(null), "ODDS_BODY_INVALID");
assert.deepEqual(buildOddsRequest(EMPTY_ODDS), {});
assert.deepEqual(buildOddsRequest({ ...EMPTY_ODDS, days: " 30 ", daily_loss_kind: "NONE", daily_loss_percent: "5" }), { days: "30", daily_loss_kind: "NONE" }, "a hidden limit is not sent");
console.log("challenge odds: ok");
