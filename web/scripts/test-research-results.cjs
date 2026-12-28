/* eslint-disable @typescript-eslint/no-require-imports -- Checks loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { fileName: file, compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText, file);
const lib = require(path.join(__dirname, "..", "app/lib/research-results.ts"));

assert.equal(lib.fractionOf("50"), "0.5");
assert.equal(lib.fractionOf("100"), "1");
assert.equal(lib.fractionOf("0.5"), "0.005");
assert.equal(lib.fractionOf("33.333"), "0.33333");
assert.equal(lib.fractionOf("abc"), "abc"); // the server refuses it; nothing is guessed

const preset = lib.backtestRequest({ ...lib.EMPTY_FORM, strategy: "preset:momentum-28-both", markets: ["BTCUSDT"] });
assert.deepEqual(preset.strategy, { preset: "momentum-28-both" });
assert.equal(preset.costs.fee_percent, ""); // nothing filled in unasked
assert.equal("maintenance" in preset, false);
const own = lib.backtestRequest({ ...lib.EMPTY_FORM, strategy: "template:momentum", length: "24", fraction: "25" });
assert.deepEqual(own.strategy.sizing, { kind: "fraction", fraction: "0.25" });
assert.deepEqual(lib.trialCosts("momentum-28-both"), { fee: "0.02", spread: "0", slippage: "0.02" });

const result = (id, cls, rows) => ({ id, classes: [cls], title: "Fixed-rule trial", strategies: rows.map(([name, net]) => ({ name, asset: "BTCUSDT", metrics: { net_return: net } })) });
const list = [result("a", "REJECTED", [["low", -0.5], ["unknown", null]]), result("b", "SYNTHETIC", [["high", 2]])];
const names = (rows) => rows.map((row) => row.name);
assert.deepEqual(names(lib.compareRows(list, "", "", "net_return", false)), ["high", "low", "unknown"]);
assert.deepEqual(names(lib.compareRows(list, "", "", "net_return", true)), ["low", "high", "unknown"]); // a missing value is never a zero
assert.deepEqual(names(lib.compareRows(list, "", "REJECTED", "name", true)), ["low", "unknown"]);
assert.deepEqual(names(lib.compareRows(list, "hig", "", "name", true)), ["high"]);
assert.equal(lib.percent(null), null);
assert.equal(lib.validateResult({ authority: "OTHER", strategies: [] }).ok, false);
console.log("research results: ok");
