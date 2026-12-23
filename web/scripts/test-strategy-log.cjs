/* eslint-disable @typescript-eslint/no-require-imports -- Checks of saved strategy tests, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const lib = require(path.join(__dirname, "..", "app/lib/strategy-log.ts"));
const id = "0b8f6f0e-1111-4222-8333-444455556666";
const m = { net_return: "0.1", max_drawdown: "0.05", net_profit: "100", trades: 2, bars: 70, sharpe: null };
const revision = (change = {}) => ({ test_id: id, revision: 1, status: "OPEN", name: "A", verdict: null, reason: null, next_question: null, void_reason: null, recorded_at: "2026-01-01T00:00:00Z", ...change });
const result = (change = {}) => ({ authority: "RESEARCH_ONLY", data: {}, words: {}, chosen: {}, build: m, build_hold: m, check: m, check_hold: m, notes: [], versions: 1, ...change });
const saved = (change = {}, inner = {}) => ({ ...revision(), tested_at: "2026-01-01T00:00:00Z", request: {}, result: result(inner), earlier_tests_on_check: 0, ...change });
const log = (tests, change = {}) => ({ version: "strategy-log-v1", total: tests.length, rejected: 0, kept: 0, offset: 0, limit: 50, tests, ...change });
const reason = (answer) => (answer.ok ? "ok" : answer.reason);

assert.equal(reason(lib.validateStrategyLog(log([saved(), saved({ status: "CLOSED", verdict: "REJECTED", reason: "x" })], { rejected: 1 }))), "ok");
assert.equal(reason(lib.validateStrategyLog(log([]))), "ok");
for (const [row, expected] of [
  [saved({}, { authority: "LIVE" }), "TEST_CLAIMS_AUTHORITY"], [saved({ verdict: "REJECTED" }), "TEST_DECISION_INVALID"], [saved({ verdict: "ADMITTED", reason: "x" }), "TEST_DECISION_INVALID"],
  [saved({ status: "CLOSED" }), "TEST_STATE_INVALID"], [saved({ earlier_tests_on_check: null }), "TEST_USE_INVALID"], [saved({}, { check: null }), "TEST_CHECK_INVALID"],
  [saved({ earlier_tests_on_check: null }, { check: null, check_hold: null }), "ok"], [saved({}, { build: {} }), "TEST_RESULT_INVALID"], [saved({ test_id: "x" }), "TEST_IDENTITY_INVALID"],
]) assert.equal(reason(lib.validateStrategyLog(log([row]))), expected);
assert.equal(reason(lib.validateStrategyLog(log([], { rejected: 1 }))), "LOG_BODY_INVALID");
assert.equal(reason(lib.validateSavedTest({ version: "strategy-log-v1", test: saved(), revisions: [revision(), revision({ revision: 3 })] })), "HISTORY_HAS_A_GAP");

const form = (change) => ({ name: "A", verdict: "", reason: "", next_question: "", ...change });
assert.deepEqual([lib.decisionProblems(form({})), Object.keys(lib.decisionProblems(form({ name: " ", verdict: "KEPT" }))), Object.keys(lib.decisionProblems(form({ reason: "x" })))], [{}, ["name", "reason"], ["verdict"]]);
assert.deepEqual(lib.decisionBody(form({ name: " A ", verdict: "REJECTED", reason: " x " })), { name: "A", verdict: "REJECTED", reason: "x", next_question: null });
assert.match(lib.checkWords(saved({ earlier_tests_on_check: 1 })), /^1 earlier saved test with other rules/);
assert.match(lib.checkWords(saved()), /Tests you did not save are not known/);

// The settings are those of the saved version, not of the range it came from; a cost of 0 is still named.
const request = { capital: "1000", check_percent: "30", costs: { fee_percent: "0.05", half_spread_percent: "0", slippage_percent: "0.02", long_carry_percent_per_year: "0", short_carry_percent_per_year: "0" },
  strategy: { short_entry: null, cooldown_bars: "0", exits: { stop_loss_percent: "$v2", take_profit_percent: null, trailing_stop_percent: null, max_holding_bars: null }, sizing: { kind: "fraction", fraction: "0.5" } } };
assert.deepEqual(lib.settingsOf(saved({ request }, { chosen: { v2: "5" } })), [["Stop loss", "5%"], ["Part of the account per trade", "50%"], ["Starting amount", "1000"], ["Kept for the check", "30%"],
  ["Fee per trade", "0.05%"], ["Half the spread", "0%"], ["Slippage", "0.02%"], ["Yearly cost of holding", "0%"]]);

// A log that cannot be read is never "no earlier test".
(async () => {
  const answer = (status, body) => { globalThis.fetch = async () => new Response(JSON.stringify(body), { status }); return lib.findSavedTests({}); };
  assert.equal(await answer(503, { detail: "x" }), "UNREADABLE");
  assert.equal(await answer(200, { total: 1, tests: [{}] }), "UNREADABLE");
  assert.deepEqual(await answer(422, {}), { total: 0, tests: [] });
  assert.equal((await answer(200, { total: 1, tests: [saved()] })).total, 1);
  console.log("strategy log: ok");
})();
