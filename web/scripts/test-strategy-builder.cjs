/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the strategy builder's request and answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const lib = require(path.join(__dirname, "..", "app/lib/strategy-builder.ts"));

// The form offers the server's signals with the same lengths, except the ones that read funding: the candles here carry none.
const source = fs.readFileSync(path.join(__dirname, "../../src/trade_platform/rule_strategy_v1.py"), "utf8");
const server = [...source.matchAll(/FeatureKindV1\("([a-z_]+)", "(?!funding")[a-z]+", \((.*?)\), "/g)].map(([, kind, lengths]) => [kind, [...lengths.matchAll(/"([a-z_]+)"/g)].map((m) => m[1])]);
assert.equal(server.length, 17);
const bars = ["open", "high", "low", "close", "volume"];
assert.deepEqual(Object.fromEntries(Object.entries(lib.SIGNALS).filter(([key]) => !bars.includes(key)).map(([key, s]) => [key, s.lengths])), Object.fromEntries(server));

assert.deepEqual(["100", "12.5", "5", "0.5", "0", "250", "x", "", "-5"].map(lib.partOfOne), ["1", "0.125", "0.05", "0.005", "0", "2.5", "x", "", "-5"]);

const form = lib.emptyBuilder("s", "1d");
const plain = lib.buildStrategyRequest(form).body;
assert.deepEqual(plain.strategy.features, { f1: { kind: "sma", length: "20" }, f2: { kind: "sma", length: "50" } }, "one feature for both rules");
assert.deepEqual([plain.strategy.short_entry, plain.capital, plain.costs.fee_percent, plain.strategy.sizing.fraction], [null, undefined, undefined, null], "nothing economic is filled in");
assert.equal(lib.buildStrategyRequest({ ...form, shorts: true }).body.costs.short_carry_percent_per_year, undefined, "a short needs its cost");

const swept = structuredClone(form);
swept.long_entry.conditions[0].left.first = "10, 20 ,30";
swept.stop_loss_percent = "2,4";
swept.share_percent = "50";
const request = lib.buildStrategyRequest(swept, { v1: "10", v2: "2" });
assert.deepEqual(request.body.strategy.parameters, { v1: { type: "integer", values: ["10", "20", "30"] }, v2: { type: "decimal", values: ["2", "4"] } });
assert.deepEqual([request.body.strategy.exits.stop_loss_percent, request.body.strategy.sizing.fraction, request.body.chosen.v1, request.words.v2], ["$v2", "0.5", "10", "Stop loss"]);
assert.equal(lib.readable("The length of f1 is missing. $v2 is odd.", request.words), "The length of “Average price” is missing. “Stop loss” is odd.");
assert.equal(lib.ruleWords("sma($v1) crosses above sma(50) and close is below weekday_utc", { v1: "10" }), "Average price (10) crosses above Average price (50) and Closing price is below Weekday");
const both = structuredClone(swept);
both.long_exit.conditions[0].left.first = "10,20,30";
const joined = lib.buildStrategyRequest(both).body.strategy;
assert.deepEqual([Object.keys(joined.parameters).length, joined.long_exit.left, joined.long_entry.left], [2, "f1", "f1"], "the same values in both rules move together");
const any = structuredClone(form);
any.long_entry = { join: "any", conditions: [lib.EMPTY_CONDITION, lib.EMPTY_CONDITION] };
assert.equal(lib.buildStrategyRequest(any).body.strategy.long_entry.any.length, 2);

// A stored request opens as the same form: building it again gives the same request, for every way a rule can be written.
assert.deepEqual(["1", "0.125", "0.05", "0.005", "0", "2.5", "x"].map(lib.percentOf), ["100", "12.5", "5", "0.5", "0", "250", "x"]);
const filled = { ...swept, series: "s", timeframe: "1h", capital: "1000", check_percent: "30", share_percent: "12.5, 50", fee_percent: "0.05", half_spread_percent: "0", slippage_percent: "0.02", long_carry_percent_per_year: "0" };
const ratio = structuredClone(filled);
Object.assign(ratio, { shorts: true, short_carry_percent_per_year: "3", sizing: "risk", share_percent: "", risk_percent: "1", max_holding_bars: "10, 20" });
ratio.long_entry = { join: "any", conditions: [{ left: { what: "volatility_ratio", first: "10", second: "50, 60" }, op: "<", right: { what: "number", first: "0.8", second: "" } }, lib.EXAMPLES[1].rules.long_entry.conditions[0]] };
for (const each of [filled, ratio, { ...filled, ...lib.EXAMPLES[2].rules }, { ...filled, long_exit: { join: "all", conditions: [] } }]) {
  const first = JSON.parse(JSON.stringify(lib.buildStrategyRequest(each).body));
  assert.deepEqual(JSON.parse(JSON.stringify(lib.buildStrategyRequest(lib.builderFormOf(first)).body)), first);
}
const stored = lib.buildStrategyRequest(filled).body;
const odd = (change) => lib.builderFormOf({ ...stored, strategy: { ...stored.strategy, ...change } });
assert.deepEqual([odd({ constraints: [["v1", "<", "v2"]] }), odd({ long_entry: { not: stored.strategy.long_entry } }), odd({ long_exit: { all: [{ any: [] }] } }), odd({ parameters: {} }), lib.builderFormOf(null)], [null, null, null, null, null], "rules the form cannot show are not opened half");

const m = (change = {}) => ({ net_return: "0.1", max_drawdown: "0.05", net_profit: "100", trades: 2, bars: 70, sharpe: null, ...change });
const body = (change = {}) => ({ authority: "RESEARCH_ONLY", data: {}, words: {}, chosen: { v1: "5" }, exits: { SIGNAL: 1, STOP_LOSS: 1 }, versions: [{ point: { v1: "5" }, net_return: "0.1", max_drawdown: "0.05" }],
  build: m(), build_hold: m({ trades: 1 }), check: null, check_hold: null, curve: [{ at: "x", strategy: "1", hold: "1" }], trades: [], notes: [], limitations: ["One."], ...change });
const reason = (value) => { const result = lib.validateStrategyTest(value); return result.ok ? "ok" : result.reason; };
assert.equal(reason(body()), "ok");
assert.equal(reason(body({ authority: "LIVE" })), "TEST_CLAIMS_AUTHORITY");
assert.equal(reason(body({ build_hold: m({ bars: 71 }) })), "TEST_RESULT_INVALID");
assert.equal(reason(body({ check: m() })), "TEST_CHECK_INVALID");
assert.equal(reason(body({ exits: { SIGNAL: 1 } })), "TEST_TRADES_DO_NOT_ADD_UP");
assert.equal(reason(body({ chosen: { v1: "6" } })), "TEST_VERSION_MISMATCH");
assert.equal(reason(body({ limitations: [] })), "TEST_LIMITATIONS_MISSING");
assert.equal(reason(null), "TEST_BODY_INVALID");
console.log("strategy builder: ok");
