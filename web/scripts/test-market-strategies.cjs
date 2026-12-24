/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the request and answer of strategies over several markets, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const lib = require(path.join(__dirname, "..", "app/lib/market-strategies.ts"));
const read = (name) => fs.readFileSync(path.join(__dirname, "../../src/trade_platform", name), "utf8");

// The limits and signals are the server's: no signal with a price scale or of the calendar, and one length each.
assert.equal(lib.MAX_MARKETS, Number(/MAX_MARKETS_HERE_V1: Final = (\d+)/.exec(read("multi_market_builder_v1.py"))[1]));
const kinds = Object.fromEntries([...read("rule_strategy_v1.py").matchAll(/FeatureKindV1\("([a-z_]+)", "([a-z]+)", \((.*?)\), "([^"]*)"/g)].map(([, kind, group, lengths, unit]) => [kind, { group, unit, lengths: [...lengths.matchAll(/"[a-z_]+"/g)].length }]));
for (const score of lib.SCORES) assert.ok(kinds[score] && kinds[score].unit !== "price" && kinds[score].group !== "calendar" && kinds[score].lengths === 1, score);

const empty = lib.emptyMarketsForm();
const plain = lib.buildMarketsRequest(empty);
assert.deepEqual([plain.capital, plain.check_percent, plain.costs.fee_percent, plain.strategy.invested, plain.timeframe, plain.markets], [undefined, undefined, undefined, null, undefined, []], "nothing economic is filled in");
assert.deepEqual([plain.strategy.short, plain.costs.short_carry_percent_per_year, plain.strategy.long], [null, "0", { count: "2", keep: "3", only_if: null }]);
const full = lib.buildMarketsRequest({ ...empty, shorts: true, short_count: " 1 ", short_keep: "1", average_length: "50", invested_percent: "90", weighting: "inverse_volatility", volatility_length: "20" });
assert.equal(full.costs.short_carry_percent_per_year, undefined, "a short needs its cost");
assert.deepEqual([full.strategy.invested, full.strategy.short, full.strategy.long.only_if.op, full.strategy.features.average, full.strategy.weighting],
  ["0.9", { count: "1", keep: "1", only_if: { left: "close", op: "<", right: "average" } }, ">", { kind: "sma", length: "50" }, { kind: "inverse_volatility", length: "20" }]);
const pair = lib.buildMarketsRequest({ ...empty, kind: "pair", average_length: "50" });
assert.deepEqual([pair.strategy, pair.costs.short_carry_percent_per_year], [{ schema: "multi-market-strategy-v1", kind: "pair", name: "", note: "", invested: null, length: "30", enter_at: "2", leave_at: "0.5", give_up_at: null, max_holding_bars: null }, undefined]);
if (process.argv.includes("--print")) { // for a check of these requests against the server's own parser
  const filled = { invested_percent: "90" };
  console.log(JSON.stringify([{}, { shorts: true, short_count: "1", short_keep: "1", average_length: "50", weighting: "inverse_volatility", volatility_length: "20" }, { kind: "pair" }].map((change) => lib.buildMarketsRequest({ ...empty, ...filled, ...change }).strategy)));
  process.exit(0);
}

// A stored request comes back as the same form and the same request; what the form cannot say is not opened with a part missing.
const costs = { fee_percent: "0.05", half_spread_percent: "0", slippage_percent: "0.02", long_carry_percent_per_year: "1" };
const typed = { ...empty, ...costs, markets: ["a", "b"], timeframe: "1h", invested_percent: "90", capital: "1000", check_percent: "30" };
for (const change of [{}, { prefer: "lowest", weighting: "inverse_volatility", volatility_length: "20" }, { average_length: "50" }, { shorts: true, short_count: "1", short_keep: "2", average_length: "50", short_carry_percent_per_year: "2" }]) {
  const form = { ...typed, ...change };
  assert.deepEqual(lib.marketsFormOf(lib.buildMarketsRequest(form)), form);
}
const pairForm = { ...typed, kind: "pair", give_up_at: "4", max_holding_bars: "", short_carry_percent_per_year: "2" };
assert.deepEqual(lib.marketsFormOf(lib.buildMarketsRequest(pairForm)), pairForm);
const stored = lib.buildMarketsRequest(typed);
for (const change of [{ rebalance: { every_bars: "7", offset_bars: "2" } }, { long: null }, { long: { ...stored.strategy.long, only_if: { left: "close", op: ">", right: "5" } } }, { features: { score: { kind: "return_percent", length: "30" }, x: { kind: "sma", length: "3" } } }, { kind: "other" }])
  assert.equal(lib.marketsFormOf({ ...stored, strategy: { ...stored.strategy, ...change } }), null);
assert.equal(lib.marketsFormOf({ ...stored, markets: undefined }), null);

const m = (change = {}) => ({ net_return: "0.1", max_drawdown: "0.05", net_profit: "100", trades: 3, bars: 70, sharpe: null, ...change });
const body = (change = {}) => ({
  authority: "RESEARCH_ONLY", kind: "rotation", data: { candles_sha256: "0".repeat(64) }, words: {}, highest_exposure: "1", build: m(), build_simple: m({ trades: 9 }), check: m({ bars: 30 }), check_simple: m({ bars: 30 }),
  markets: [{ name: "A", series: "a", net: "60", trades: 2, notes: [] }, { name: "B", series: "b", net: "40", trades: 1, notes: [] }],
  luck: { runs: 99, as_good: 4, chance: "0.05", sharpe: "1", typical_sharpe: "0", typical_net_return: "0" }, other_days: [{ offset_bars: 0, net_return: "0.1", own: true }],
  curve: [{ at: "2026-01-01T00:00:00+00:00", strategy: "1", hold: "1" }], trades: [{ market: "A", net: "1" }], notes: [], limitations: ["x"], ...change });
const check = (change, asked = ["b", "a"]) => { const result = lib.validateMarketsTest(body(change), asked); return result.ok ? "ok" : result.reason; };
assert.equal(check({}), "ok");
assert.equal(check({ luck: { ...body().luck, sharpe: null, typical_sharpe: null } }), "ok");
assert.equal(check({ luck: null, other_days: [], check: null, check_simple: null }), "ok");
for (const [change, reason] of [
  [{ authority: "LIVE" }, "TEST_CLAIMS_AUTHORITY"], [{ kind: "other" }, "TEST_BODY_INVALID"], [{ data: {} }, "TEST_CANDLES_UNKNOWN"], [{ build_simple: m({ bars: 71 }) }, "TEST_RESULT_INVALID"], [{ check: null }, "TEST_CHECK_INVALID"],
  [{ markets: [{ name: "A", series: "a", net: "60", trades: 3, notes: [] }] }, "TEST_OF_OTHER_MARKETS"], [{ build: m({ trades: 4 }) }, "TEST_TRADES_DO_NOT_ADD_UP"],
  [{ luck: { ...body().luck, as_good: 100 } }, "TEST_LUCK_INVALID"], [{ other_days: [{}] }, "TEST_DAYS_INVALID"], [{ curve: [] }, "TEST_CURVE_INVALID"], [{ limitations: [] }, "TEST_LIMITATIONS_MISSING"],
]) assert.equal(check(change), reason);
assert.equal(check({}, ["a", "c"]), "TEST_OF_OTHER_MARKETS");
console.log("market strategies: request and answer ok");
