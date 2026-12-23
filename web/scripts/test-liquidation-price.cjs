/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the liquidation price answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { buildLiquidationRequest, EMPTY_LIQUIDATION, validateLiquidation } = require(path.join(__dirname, "..", "app/lib/liquidation-price.ts"));
const stop = (change = {}) => ({ price: "96", before_liquidation: true, room_percent: "1.3", margin_to_reach: "17.6", ...change });
const body = (change = {}) => ({ version: "v", side: "LONG", liquidation_price: "94.7", distance_percent: "5.2", position_value: "200", leverage: "10", needed_at_entry: "10", stop: stop(), limitations: ["One position."], ...change });
const reason = (value) => { const result = validateLiquidation(value); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
assert.equal(reason(body({ stop: null })), "ok");
assert.equal(reason(body({ liquidation_price: null, distance_percent: null })), "ok");
assert.equal(reason(body({ liquidation_price: null })), "LIQUIDATION_FIELD_INVALID");
assert.equal(reason(body({ margin: 1, leverage: 10 })), "LIQUIDATION_FIELD_INVALID");
assert.equal(reason(body({ stop: stop({ price: "90" }) })), "LIQUIDATION_STOP_CONTRADICTS", "a stop behind the liquidation is never called safe");
assert.equal(reason(body({ side: "SHORT", stop: stop({ before_liquidation: true }) })), "LIQUIDATION_STOP_CONTRADICTS");
assert.equal(reason(body({ stop: stop({ margin_to_reach: "-1" }) })), "LIQUIDATION_STOP_INVALID");
assert.equal(reason(body({ limitations: [] })), "LIQUIDATION_LIMITATIONS_MISSING");
assert.equal(reason(null), "LIQUIDATION_BODY_INVALID");
assert.deepEqual(buildLiquidationRequest(EMPTY_LIQUIDATION), {});
assert.deepEqual(buildLiquidationRequest({ ...EMPTY_LIQUIDATION, side: "LONG", margin: " 20 " }), { side: "LONG", margin: "20" });
console.log("liquidation price: ok");
