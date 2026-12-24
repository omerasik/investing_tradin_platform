/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the automatic search answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { validateAutoSearch, inHundred, exitText } = require(path.join(__dirname, "..", "app/lib/auto-search.ts"));

const result = { net_return: "0.1", with_higher_costs: "-0.01", max_drawdown: "0.2", trades: 60, markets: [{ market: "BTCUSDT", net_return: "0.1", trades: 60, wins: 20 }], years: [{ year: 2021, net_return: "0.1" }] };
const row = { strategy_hash: "a".repeat(64), found_in_round: 1, chance_of_luck: 0.4, reason_to_expect_it: "x", rules: { long_entry: "a is above b" }, exits: { stop_loss_percent: "3" }, result, evaluations: [{ firm: "F", program: "P", days: 120, first_days: 4, separate_windows: 1, counts: { TARGET_REACHED: 4 } }] };
const report = { authority: "RESEARCH_ONLY", promotable: false, data: "RECORDED", made_at: "x", since: "x", complete: false, rounds: 1, strategies: 2, settings: 3, outcomes: { LISTED: 1 }, board: [row], plan: { window: ["a", "b"], risk_percent: "1", costs: {}, markets: [] } };
const body = (change = {}, top = {}) => ({ version: "auto-search-v1", authority: "RESEARCH_ONLY", connected: true, reasons: { NO_EDGE: "x" }, report: { ...report, ...change }, ...top });
for (const [value, expected] of [
  [body(), "ok"], [body({}, { report: null }), "ok"], [body({ board: [] }), "ok"], [body({ board: [{ ...row, result: null, evaluations: [] }] }), "ok"],
  [body({}, { authority: "LIVE" }), "SEARCH_LABEL_INVALID"], [body({ promotable: true }), "SEARCH_REPORT_INVALID"], [body({ data: "x" }), "SEARCH_REPORT_INVALID"], [body({ plan: null }), "SEARCH_PLAN_INVALID"],
  [body({ board: [{ ...row, chance_of_luck: 0 }] }), "SEARCH_LIST_INVALID"], [body({ board: [{ ...row, result: { ...result, net_return: 0.1 } }] }), "SEARCH_LIST_INVALID"],
]) { const answer = validateAutoSearch(value); assert.equal(answer.ok ? "ok" : answer.reason, expected); }
assert.deepEqual([inHundred(0.4985), inHundred(0.0005), exitText("max_holding_bars", "24"), exitText("stop_loss_percent", "3")], ["50 in 100", "0.1 in 100", "Longest time: 24 hours", "Stop: 3%"]);
console.log("automatic search: ok");
