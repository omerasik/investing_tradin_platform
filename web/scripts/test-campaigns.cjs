/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the campaign form, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS } }).outputText, file);
const lib = require(path.join(__dirname, "../app/lib/campaigns.ts"));

const values = (name) => ({ name, type: "integer", values: ["1", "2"] });
const part = (key, names) => ({ key, reason: "", parameters: names.map(values) });
const options = {
  data: "SYNTHETIC", processors: 4, measures: { memory: true, processor_time_of_workers: true },
  markets: [{ market: "SYN-A", seed: 1, persistence: "0" }, { market: "SYN-B", seed: 2, persistence: "0" }],
  datasets: [{ timeframe: "1d", bars: 2000, start: "2011-01-01T00:00:00+00:00", stop: "2015-01-01T00:00:00+00:00" }],
  signals: [part("trend", ["fast_length"])], conditions: [part("always", [])], exits: [part("signal", []), part("stop", ["stop"])],
  directions: ["long", "both"], sorts: [], rejections: [],
};

// Nothing with an economic meaning is filled in: no declaration is asked for before the person has typed it.
const empty = lib.emptyForm(options);
assert.deepEqual([empty.fee, empty.spread, empty.slippage, empty.carryLong, empty.carryShort, empty.minimumTrades], ["", "", "", "", "", ""]);
assert.deepEqual(lib.missing(empty), ["Enter all five costs.", "Enter the smallest number of trades a result needs."]);

const form = { ...empty, fee: "0.05", spread: "0", slippage: "0.02", carryLong: "0", carryShort: "0", minimumTrades: "5",
  ranges: { fast_length: "3:9:3", stop: " 2, 5 ", slow_length: "99" } };
assert.deepEqual(lib.missing(form), []);
const made = lib.declaration(options, form);
assert.equal(made.schema, "research-campaign-v1");
assert.equal(made.datasets.length, 2);
assert.deepEqual(made.datasets[0].source, { kind: "synthetic", seed: 1, bars: 2000, persistence: "0" });
// A list for a setting that no chosen part has is left out; from:to:step and commas are read.
assert.deepEqual(made.strategies[0].ranges, { fast_length: { from: "3", to: "9", step: "3" }, stop: ["2", "5"] });
assert.deepEqual([made.minimum_trades, made.sample_per_strategy, made.budget.workers, made.budget.max_seconds], [5, null, 3, null]);
// What is not a number is sent as typed, so that the server refuses it and nothing is guessed.
assert.equal(lib.declaration(options, { ...form, minimumTrades: "five" }).minimum_trades, "five");
assert.equal(lib.declaration(options, { ...form, minutes: "2" }).budget.max_seconds, 120);

assert.equal(lib.share(1e-12), "0.0000000000");
assert.equal(lib.share(null), null);
assert.equal(lib.duration(null), "Not measured yet");
assert.equal(lib.duration(3600), "60 minutes");
assert.match(lib.problemText("range_unused:x"), /no chosen strategy/);
console.log("campaign checks passed.");
