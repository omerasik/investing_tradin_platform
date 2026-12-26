/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the automatic search answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { validateAutoSearch, inHundred, exitText, provenComplete, runWords } = require(path.join(__dirname, "..", "app/lib/auto-search.ts"));

const result = { net_return: "0.1", with_higher_costs: "-0.01", max_drawdown: "0.2", trades: 60, markets: [{ market: "BTCUSDT", net_return: "0.1", trades: 60, wins: 20 }], years: [{ year: 2021, net_return: "0.1" }] };
const row = { strategy_hash: "a".repeat(64), found_in_round: 1, chance_of_luck: 0.4, reason_to_expect_it: "x", rules: { long_entry: "a is above b" }, exits: { stop_loss_percent: "3" }, result, evaluations: [{ firm: "F", program: "P", days: 120, first_days: 4, separate_windows: 1, counts: { TARGET_REACHED: 4 } }] };
const report = { authority: "RESEARCH_ONLY", promotable: false, data: "RECORDED", made_at: "x", since: "x", complete: false, rounds: 1, strategies: 2, settings: 3, outcomes: { LISTED: 1 }, board: [row], plan: { window: ["a", "b"], risk_percent: "1", costs: {}, markets: [] } };
const body = (change = {}, top = {}) => ({ version: "auto-search-v1", authority: "RESEARCH_ONLY", connected: true, reasons: { NO_EDGE: "x" }, report: { ...report, ...change }, follow: null, ...top });
const followed = { number: 1, strategy_hash: "b".repeat(64), chosen_on: "2027-01-02", starts_on: "2027-01-05", judged_after: "2029-01-03", synthetic: false, past: result, state: "RUNNING", through: "2027-01-06", net_return: "0.1", with_higher_costs: "0.1", holding: "-0.1", max_drawdown: "0",
  markets: [{ market: "BTCUSDT", position: "LONG", trades: 0, net_return: "0.1" }], curve: [{ at: "x", own: "1", holding: "1" }] };
const waiting = { ...Object.fromEntries(Object.entries(followed).slice(0, 7)), state: "WAITING", through: null };
const follow = (rows, change = {}) => body({}, { follow: { schema: "auto-follow-v1", authority: "RESEARCH_ONLY", promotable: false, money: "VIRTUAL", made_at: "x", through: null, places: 5, first_day: "2027-01-01", drawdown_limit: "0.10", followed: rows, ...change } });
for (const [value, expected] of [
  [body(), "ok"], [body({}, { report: null }), "ok"], [body({ board: [] }), "ok"], [body({ board: [{ ...row, result: null, evaluations: [] }] }), "ok"],
  [follow([]), "ok"], [follow([waiting, followed]), "ok"], [follow([], { money: "REAL" }), "SEARCH_FOLLOW_INVALID"], [follow([{ ...waiting, net_return: "0.1" }]), "SEARCH_FOLLOW_INVALID"], [follow([{ ...followed, curve: [] }]), "SEARCH_FOLLOW_INVALID"], [follow([{ ...followed, state: "x" }]), "SEARCH_FOLLOW_INVALID"],
  [body({}, { authority: "LIVE" }), "SEARCH_LABEL_INVALID"], [body({ promotable: true }), "SEARCH_REPORT_INVALID"], [body({ data: "x" }), "SEARCH_REPORT_INVALID"], [body({ plan: null }), "SEARCH_PLAN_INVALID"],
  [body({ board: [{ ...row, chance_of_luck: 0 }] }), "SEARCH_LIST_INVALID"], [body({ board: [{ ...row, result: { ...result, net_return: 0.1 } }] }), "SEARCH_LIST_INVALID"],
  [body({ combinations: 37800, uncounted_settings: 5 }, { run: { state: "WORKING", at: "x", problem: null } }), "ok"], [body({}, { run: null }), "ok"], [body({ combinations: "x" }), "SEARCH_REPORT_INVALID"],
  [body({}, { run: { state: "FAILED", at: "x", problem: null } }), "SEARCH_RUN_INVALID"], [body({}, { run: { state: "toString", at: "x", problem: null } }), "SEARCH_RUN_INVALID"],
]) { const answer = validateAutoSearch(value); assert.equal(answer.ok ? "ok" : answer.reason, expected); }
assert.deepEqual([inHundred(0.4985), inHundred(0.0005), exitText("max_holding_bars", "24"), exitText("stop_loss_percent", "3")], ["50 in 100", "0.1 in 100", "Longest time: 24 hours", "Stop: 3%"]);
// "Every combination was tried" needs the proof; an older version said "complete" as soon as its draws found nothing new.
assert.deepEqual([provenComplete({ ...report, complete: true }), provenComplete({ ...report, complete: true, combinations: 37800 }), provenComplete({ ...report, combinations: 37800 })], [false, true, false]);
assert.deepEqual([runWords({ state: "FAILED" })[0], runWords({ state: "BUDGET_USED" })[0]], ["Ended with an error", "Paused"]);
console.log("automatic search: ok");
