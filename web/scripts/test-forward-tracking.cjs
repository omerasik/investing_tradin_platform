/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the forward tracking answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { validateTracking } = require(path.join(__dirname, "..", "app/lib/forward-tracking.ts"));

const declaration = { money: "VIRTUAL", hash: "a".repeat(64), declared_on: "2026-12-24", first_day: "2027-01-01", first_decision: "2027-01-29", markets: ["BTCUSDT"], costs: {}, judgement: { after: "2029-01-27" } };
const market = { symbol: "BTCUSDT", next_position: "LONG", missing_days: [], position: "LONG", since: "2027-01-30", closed_trades: 0, net_return: "0.1", max_drawdown: "0", holding: "-0.1" };
const together = { net_return: "0.1", with_double_costs: "0.09", max_drawdown: "0", holding: "-0.1", settled_net_return: null };
const curve = ["2027-01-29", "2027-01-30"].map((day) => ({ day, rule: "1.00000000", holding: "1" }));
const running = { state: "RUNNING", made_at: "x", through: "2027-01-30", settled: null, markets: [market], together, curve };
const collecting = { state: "COLLECTING", made_at: "x", through: null, settled: null, markets: [], together: null, curve: [] };
const pilotDeclaration = { money: "VIRTUAL", authority: "RESEARCH_ONLY", hash: "b".repeat(64), warm_up_first_day: "2027-01-01", first_decision: "2027-01-29", active_first_day: "2027-01-30", active_last_day: "2027-02-28", drawdown_limit: "0.10" };
const pilot = { version: "prospective-pilot-v1", status: "NOT_STARTED", declaration: pilotDeclaration, not_started: [{ account: "PROP_FIRM", needs: "OWNER_PROGRAM_AND_ACCOUNT_SIZE" }], report: null };
const event = { day: "2027-01-30", market: "BTCUSDT", action: "OPEN", side: "LONG", price: "1029", reason: "PRICE_HIGHER_THAN_BEFORE", evidence: { decided_on: "2027-01-29", close: "1029", compared_on: "2027-01-01", compared_close: "1001" } };
const pilotReport = { made_at: "x", problem: null, data_through: "2027-01-30", settled: null, account: null, days: [], events: [event] };
const body = (report, change = {}) => ({ version: "forward-tracking-v1", authority: "RESEARCH_ONLY", connected: true, declaration, report, pilot, ...change });
for (const [value, expected] of [
  [body(null), "ok"], [body(collecting), "ok"], [body(running), "ok"],
  [body(null, { authority: "LIVE" }), "TRACKING_LABEL_INVALID"], [body(null, { declaration: { ...declaration, money: "REAL" } }), "TRACKING_DECLARATION_INVALID"],
  [body({ ...collecting, together }), "TRACKING_RESULT_TOO_EARLY"], [body({ ...running, together: { ...together, net_return: 0.1 } }), "TRACKING_RESULT_INVALID"],
  [body(null, { pilot: { ...pilot, status: "RUNNING", report: pilotReport } }), "ok"],
  [body(null, { pilot: undefined }), "PILOT_INVALID"], [body(null, { pilot: { ...pilot, status: "PROFITABLE" } }), "PILOT_INVALID"],
  [body(null, { pilot: { ...pilot, declaration: { ...pilotDeclaration, money: "REAL" } } }), "PILOT_INVALID"],
  [body(null, { pilot: { ...pilot, report: { ...pilotReport, events: [{ ...event, evidence: undefined }] } } }), "PILOT_INVALID"],
  [body(null, { hosted: null }), "ok"], [body(null, { hosted: { sequence: 3, last_run_at: "2027-02-01T07:10:00+00:00", problem: null, stale: false } }), "ok"],
  [body(null, { hosted: { sequence: 3, last_run_at: null, problem: null, stale: "no" } }), "HOSTED_RUN_INVALID"],
  [body(null, { pilot: { ...pilot, observations: { contemporaneous: ["x"], recovered: [] } } }), "PILOT_INVALID"],
  [body({ ...running, markets: [{ ...market, position: "UP" }] }), "TRACKING_MARKET_INVALID"], [body({ ...running, curve: curve.slice(1) }), "TRACKING_CURVE_INVALID"],
]) { const answer = validateTracking(value); assert.equal(answer.ok ? "ok" : answer.reason, expected); }
console.log("forward tracking: ok");
