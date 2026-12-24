/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the answer about falls, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { buildFallRequest, chanceWords, EMPTY_FALL, validateFallOdds } = require(path.join(__dirname, "..", "app/lib/drawdown-odds.ts"));
const risk = (change = {}) => ({ risk_percent: "1", fall_chance_percent: "7", middle_result_percent: "-3", end_below_start_percent: "9", typed: true, ...change });
const rate = (change = {}) => ({ win_rate_percent: "45", fall_chance_percent: "7", typed: true, ...change });
const body = (change = {}) => ({ version: "v", trades: 200, fall_percent: "20", fall_chance_percent: "7", usual_fall_percent: "11.6", bad_fall_percent: "18.6", usual_losing_streak: 8,
  average_trade_in_risks: "-0.1", risks: [risk(), risk({ typed: false })], win_rates: [rate()], limitations: ["Two results."], ...change });
const reason = (value) => { const result = validateFallOdds(value); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
for (const [change, expected] of [
  [{ fall_chance_percent: "100.1" }, "FALL_FIELD_INVALID"], [{ fall_chance_percent: 7 }, "FALL_FIELD_INVALID"], [{ trades: 1.5 }, "FALL_FIELD_INVALID"],
  [{ bad_fall_percent: "11" }, "FALL_CONTRADICTS_ITSELF"], [{ usual_losing_streak: 201 }, "FALL_CONTRADICTS_ITSELF"],
  [{ risks: [risk({ typed: false })] }, "FALL_ROW_INVALID"], [{ risks: [risk({ middle_result_percent: null })] }, "FALL_ROW_INVALID"], [{ win_rates: [rate(), rate()] }, "FALL_ROW_INVALID"],
  [{ limitations: [] }, "FALL_LIMITATIONS_MISSING"], [{ risks: null }, "FALL_BODY_INVALID"],
]) assert.equal(reason(body(change)), expected);
assert.equal(reason(null), "FALL_BODY_INVALID");
assert.deepEqual(buildFallRequest({ ...EMPTY_FALL, trades: " 30 " }), { trades: "30" });
assert.deepEqual(["0", "0.0999", "0.1", "7.0861", "99.9", "99.95", "100"].map(chanceWords), ["under 0.1%", "under 0.1%", "0.1%", "7.1%", "99.9%", "over 99.9%", "over 99.9%"]);
console.log("drawdown odds: ok");
