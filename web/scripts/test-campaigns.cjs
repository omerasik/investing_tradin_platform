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

// Recorded prices: one common period for every market and candle length, no holding cost, percents moved without rounding.
const coverage = { connected: true, synthetic: false, timeframes: ["1h", "4h", "1d"], protected_from: "2026-08-01T00:00:00+00:00",
  markets: [{ symbol: "BTCUSDT", first: "2021-01", last: "2026-07", months: 67 }, { symbol: "ETHUSDT", first: "2022-03", last: "2026-09", months: 55 }] };
const withFiles = { ...options, recorded: coverage };
assert.deepEqual(["0.5", "5", "0.05", ".4", "50", "100", "", "x"].map(lib.percentFraction), ["0.005", "0.05", "0.0005", "0.004", "0.5", "1", "", "x"]);
assert.deepEqual(lib.commonPeriod(coverage, ["BTCUSDT", "ETHUSDT"]), { firstDay: "2022-05-01", lastDay: "2026-07-31" });
assert.equal(lib.commonPeriod(coverage, []), null);
const real = { ...form, source: "recorded", symbols: ["BTCUSDT", "ETHUSDT"], timeframes: ["4h", "1d"], firstDay: "2022-05-01", lastDay: "2026-07-31",
  draws: "999", level: "5", exploratory: false, carryLong: "", carryShort: "" };
assert.deepEqual(lib.missing(real), ["Confirm that the result is only exploratory."]);
assert.equal(lib.declaration(withFiles, real).research_use, "");
const declared = lib.declaration(withFiles, { ...real, exploratory: true });
assert.equal(declared.datasets.length, 4);
assert.deepEqual(declared.datasets[0], { market: "BTCUSDT", timeframe: "4h", source: { kind: "binance-vision-um" },
  window: { start: "2022-05-01T00:00:00+00:00", stop: "2026-08-01T00:00:00+00:00" } });
assert.deepEqual([declared.research_use, declared.luck, declared.maintenance], ["EXPLORATORY", { draws: 999, level: "0.05" }, null]);
assert.deepEqual([declared.costs.long_carry_percent_per_year, declared.costs.short_carry_percent_per_year], ["0", "0"]);
// A synthetic declaration carries none of the recorded keys, so its identity is what it was.
assert.deepEqual(["luck", "research_use", "maintenance"].filter((key) => key in made), []);
console.log("campaign checks passed.");
