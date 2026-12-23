/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the stress test answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { buildStressRequest, validateStress } = require(path.join(__dirname, "..", "app/lib/stress.ts"));
const row = (change = {}) => ({ instrument_id: "a", symbol: "AAA", value_before: "600.00000000", price_change_percent: "-50", change: "-300.00000000",
  value_after: "300.00000000", part_percent: "-30", percent_before: "60", percent_after: "42.8571", ...change });
const body = (change = {}) => ({ version: "v", currency: "USD", cash: "400.00000000", value_before: "1000.00000000", value_after: "700.00000000",
  change: "-300.00000000", change_percent: "-30", recovery_percent: "42.8571", limitations: ["Yours."], rows: [row()], ...change });
const reason = (value) => { const result = validateStress(value); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
assert.equal(reason(body({ recovery_percent: null })), "ok");
assert.equal(reason(body({ change: "-299.00000000" })), "STRESS_DOES_NOT_ADD_UP");
assert.equal(reason(body({ value_before: "1001.00000000" })), "STRESS_DOES_NOT_ADD_UP");
assert.equal(reason(body({ rows: [row({ value_after: "301.00000000" })] })), "STRESS_ROW_DOES_NOT_ADD_UP");
assert.equal(reason(body({ rows: [row({ change: "-700.00000000", value_after: "-100.00000000" })] })), "STRESS_ROW_DOES_NOT_ADD_UP");
assert.equal(reason(body({ rows: [row({ change: -300 })] })), "STRESS_ROW_INVALID");
assert.equal(reason(body({ rows: [] })), "STRESS_BODY_INVALID");
assert.equal(reason(body({ change_percent: undefined })), "STRESS_FIELD_INVALID");
assert.equal(reason(body({ limitations: [] })), "STRESS_LIMITATIONS_MISSING");
assert.equal(JSON.stringify(buildStressRequest([{ instrument_id: "a", percent: " -50 " }, { instrument_id: "b", percent: " " }])),
  '{"changes":[{"instrument_id":"a","percent":"-50"},{"instrument_id":"b"}]}');
console.log("stress: ok");
