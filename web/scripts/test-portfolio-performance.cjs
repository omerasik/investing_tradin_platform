/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the portfolio history, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const { problemWords, riskWords, unavailableWords, validatePerformance } = require(path.join(__dirname, "..", "app/lib/portfolio-performance.ts"));
const { PortfolioPerformancePanel } = require(path.join(__dirname, "..", "app/components/personal-portfolio/portfolio-performance.tsx"));

const { PortfolioRiskPanel } = require(path.join(__dirname, "..", "app/components/personal-portfolio/portfolio-risk.tsx"));

const day = (d, value, growth) => ({ day: d, value, growth });
const performance = (change = {}) => ({
  source: { provider: "MASSIVE", invented: false, fetched_at: "2026-12-14T12:00:00+00:00", first: "2026-11-23", last: "2026-12-11" }, problem: null,
  days: [day("2026-12-07", "1000.00000000", "1.00000000"), day("2026-12-08", null, null), day("2026-12-09", "900.00000000", "0.90000000"), day("2026-12-10", "1100.00000000", "1.10000000")],
  start: "2026-12-07", from_first_entry: true, end: "2026-12-10", period_return: "0.10000000", annual_return: null, deepest_fall: "0.10000000",
  funds: [{ symbol: "FUND", period_return: "0.12500000" }, { symbol: "GAPS", period_return: null }], entries_after_the_end: 0, dividends_entered: "0.00000000", dividends_listed: "0.00000000",
  holdings: [{ symbol: "ACME", quantity: "5.00000000", cost: "700.00000000", close: "121.50000000", value: "607.50000000", gain: "-92.50000000" }, { symbol: "GONE", quantity: "2.50000000", cost: "10.00000000", close: null, value: null, gain: null }], ...change });
const held = (change) => ({ holdings: [{ ...performance().holdings[0], ...change }] });
const holding = (symbol, weight, part) => ({ symbol, weight, volatility: "0.30000000", part });
const risk = (change = {}) => ({ problem: null, first: "2025-12-11", last: "2026-12-11", sessions: 250, sessions_needed: 60, left_out: 0, volatility: "0.18000000",
  rows: [holding("ACME", "0.33333333", "1.20000000"), holding("BETA", "0.33333333", "-0.20000001"), holding(null, "0.33333333", "0.00000000")],
  closest: { symbols: ["ACME", "BETA"], correlation: "-0.25000000" }, worst_day: "2026-03-03", worst_return: "-0.04000000", ...change });
const noRisk = { problem: { code: "NOTHING_HELD", symbol: null }, first: null, last: null, volatility: null, rows: [], closest: null, worst_day: null, worst_return: null };
const body = (change = {}, outer = {}) => ({ schema_version: "personal-portfolio-performance-v1", portfolio_id: "p", currency: "USD", unavailable_reason: null, performance: performance(change), risk: risk(), ...outer });
const reason = (value) => { const result = validatePerformance(value, "p"); return result.ok ? "ok" : result.reason; };
const stopped = { problem: { code: "NO_ENTRIES", symbol: null, day: null, ratio: null }, period_return: null, deepest_fall: null, funds: [] };

for (const value of [body(), body(stopped), body({ ...stopped, days: [], start: null, end: null }), body({}, { performance: null, risk: null, unavailable_reason: "SHARE_PRICES_NOT_CONNECTED" }), body({}, { risk: risk(noRisk) }), body({}, { risk: risk({ closest: null }) }),
  body({ days: [day("2025-12-10", "1", "1"), day("2026-12-10", "2", "1.1")], start: "2025-12-10", annual_return: "0.1" })]) assert.equal(reason(value), "ok");
for (const [value, expected] of [
  [null, "PERFORMANCE_VERSION_UNSUPPORTED"], [body({}, { schema_version: "personal-portfolio-performance-v9" }), "PERFORMANCE_VERSION_UNSUPPORTED"], [body({}, { portfolio_id: "q" }), "PERFORMANCE_OF_ANOTHER_PORTFOLIO"],
  [body({}, { performance: null }), "PERFORMANCE_WITHOUT_A_REASON"], [body({}, { performance: null, unavailable_reason: "X" }), "PERFORMANCE_WITHOUT_A_REASON"],
  [body({ holdings: null }), "PERFORMANCE_BODY_INVALID"], ...[{ symbol: "" }, { cost: 1 }, { quantity: null }, { close: null }, { value: null }, { gain: null }, { gain: "92.50000000" }].map((change) => [body(held(change)), "PERFORMANCE_HOLDING_INVALID"]),
  [body({}, { risk: null }), "RISK_BODY_INVALID"], [body({}, { risk: risk({ rows: null }) }), "RISK_BODY_INVALID"], [body({}, { risk: risk({ sessions: 1.5 }) }), "RISK_FIELD_INVALID"], [body({}, { risk: risk({ worst_day: "x" }) }), "RISK_FIELD_INVALID"],
  [body({}, { risk: risk({ volatility: 0.1 }) }), "RISK_FIELD_INVALID"], [body({}, { risk: risk({ problem: {} }) }), "RISK_FIELD_INVALID"], [body({}, { risk: risk({ closest: { symbols: ["A"], correlation: "0" } }) }), "RISK_FIELD_INVALID"],
  [body({}, { risk: risk({ closest: { symbols: ["A", "B"], correlation: "1.1" } }) }), "RISK_FIELD_INVALID"], [body({}, { risk: risk({ rows: [holding("A", "1", 1)] }) }), "RISK_ROW_INVALID"],
  [body({}, { risk: risk({ rows: [holding("A", "0.9", "1")] }) }), "RISK_CONTRADICTS_ITSELF"], [body({}, { risk: risk({ rows: [holding("A", "1", "1.1")] }) }), "RISK_CONTRADICTS_ITSELF"], [body({}, { risk: risk({ rows: [] }) }), "RISK_CONTRADICTS_ITSELF"],
  [body({}, { risk: risk({ sessions: 59 }) }), "RISK_CONTRADICTS_ITSELF"], [body({}, { risk: risk({ volatility: null }) }), "RISK_CONTRADICTS_ITSELF"], [body({}, { risk: risk({ ...noRisk, volatility: "0.1" }) }), "RISK_CONTRADICTS_ITSELF"],
  [body({}, { risk: risk({ ...noRisk, rows: risk().rows }) }), "RISK_CONTRADICTS_ITSELF"], [body({}, { risk: risk({ ...noRisk, closest: risk().closest }) }), "RISK_CONTRADICTS_ITSELF"], [body({}, { unavailable_reason: "X" }), "PERFORMANCE_BODY_INVALID"], [body({ days: null }), "PERFORMANCE_BODY_INVALID"],
  [body({ source: { ...performance().source, invented: undefined } }), "PERFORMANCE_SOURCE_INVALID"], [body({ source: { ...performance().source, last: "soon" } }), "PERFORMANCE_SOURCE_INVALID"],
  [body({ ...stopped, problem: { code: "X", symbol: 1, day: null, ratio: null } }), "PERFORMANCE_PROBLEM_INVALID"],
  [body({ days: [day("2026-12-08", "1", "1"), day("2026-12-07", "1", "1.1")] }), "PERFORMANCE_DAY_INVALID"], [body({ days: [day("2026-12-10", null, "1.1")] }), "PERFORMANCE_DAY_INVALID"], [body({ days: [day("2026-12-10", 1, "1.1")] }), "PERFORMANCE_DAY_INVALID"],
  [body({ period_return: 0.1 }), "PERFORMANCE_FIELD_INVALID"], [body({ entries_after_the_end: -1 }), "PERFORMANCE_FIELD_INVALID"], [body({ funds: [{ symbol: "", period_return: null }] }), "PERFORMANCE_FIELD_INVALID"], [body({ dividends_listed: null }), "PERFORMANCE_FIELD_INVALID"],
  [body({ problem: stopped.problem }), "PERFORMANCE_CONTRADICTS_ITSELF"], [body({ period_return: null }), "PERFORMANCE_CONTRADICTS_ITSELF"], [body({ deepest_fall: null }), "PERFORMANCE_CONTRADICTS_ITSELF"],
  [body({ ...stopped, annual_return: "0.1" }), "PERFORMANCE_CONTRADICTS_ITSELF"], [body({ ...stopped, funds: performance().funds }), "PERFORMANCE_CONTRADICTS_ITSELF"],
  [body({ period_return: "0.10000001" }), "PERFORMANCE_CONTRADICTS_ITSELF"], [body({ end: "2026-12-09" }), "PERFORMANCE_CONTRADICTS_ITSELF"], [body({ start: null }), "PERFORMANCE_CONTRADICTS_ITSELF"],
  [body({ annual_return: "0.2" }), "PERFORMANCE_CONTRADICTS_ITSELF"], [body({ start: "2025-12-10" }), "PERFORMANCE_CONTRADICTS_ITSELF"],
]) assert.equal(reason(value), expected, JSON.stringify(value));

const say = (d) => `<${d}>`;
const words = (code, change = {}) => problemWords({ code, symbol: "ACME", day: "2026-12-09", ratio: "2.00000000", ...change }, say);
assert.match(words("SPLIT_NOT_ENTERED"), /ACME was split on <2026-12-09> \(2 new shares for each old one\)/);
assert.match(words("SPLIT_NOT_ENTERED", { ratio: "0.10000000" }), /each share became 0\.1\)/);
assert.match(words("SPLIT_NOT_ENTERED", { ratio: "10.00000000" }), /\(10 new shares/);
for (const code of ["NO_ENTRIES", "NO_SESSIONS", "ENTRIES_AFTER_THE_LAST_SESSION", "NO_PRICE", "NO_PRICE_WHEN_MONEY_MOVED", "NO_TIME_HAS_PASSED", "VALUE_WITHOUT_MONEY",
  "SPLIT_NOT_ENTERED", "SPLIT_UNKNOWN_TO_THE_SOURCE", "SPLIT_ENTERED_DIFFERENTLY"]) assert.doesNotMatch(words(code), /_|undefined|null/, code);
assert.equal(words("SOMETHING_NEW"), "something new.");
for (const code of ["SHARE_PRICES_NOT_CONNECTED", "SHARE_PRICES_NOT_READABLE"]) assert.notEqual(unavailableWords(code).title, "Not available");

const shown = (value, problem = null) => renderToStaticMarkup(React.createElement(PortfolioPerformancePanel, { result: value, problem }));
const html = shown(body());
for (const text of ["+10.00%", "\u221210.00%", "1,100.00", "+12.50%", "\u22122.50</span> points", "A price is missing", "One day has no value", "What 100 at the start became", "MASSIVE"]) assert.ok(html.includes(text), text);
assert.equal((html.match(/<path d="M[^"]*M/) ?? []).length, 1, "a missing day has to break the line");
const closes = html.slice(html.indexOf("Holdings at the close of 11 Dec 2026"));
for (const text of ["ACME", "121.50", "607.50", "\u221292.50", "GONE", "2.5<", "No price"]) assert.ok(closes.includes(text), text);
assert.ok(!shown(body({ holdings: [] })).includes("Holdings at the close"));
assert.ok(!html.includes("Invented prices"));
assert.ok(shown(body({ source: { ...performance().source, invented: true } })).includes("Invented prices"));
const halted = shown(body(stopped));
assert.ok(halted.includes("Record a deposit first.") && !halted.includes("growth-line") && !halted.includes("time-return"));
assert.ok(shown(body({}, { performance: null, risk: null, unavailable_reason: "SHARE_PRICES_NOT_CONNECTED" })).includes("No closing prices are connected"));
assert.ok(shown(null, "It failed.").includes("It failed."));
assert.ok(shown(body({ dividends_listed: "12.00000000" })).includes("you recorded 0.00 USD, the price source lists 12.00 USD"));

const drawn = (value) => renderToStaticMarkup(React.createElement(PortfolioRiskPanel, { risk: value }));
const table = drawn(risk({ left_out: 2 }));
for (const text of ["18.00%", "\u22124.00%", "33.33%", "120.00%", "\u221220.00%", "Cash", "ACME and BETA", "\u22120.25", "250 daily returns", "2 are left out"]) assert.ok(table.includes(text), text);
assert.ok(drawn(risk({ worst_return: "0.00000000" })).includes("No losing day") && !table.includes("No losing day"));
assert.ok(!drawn(risk({ closest: null })).includes("Moved together most"));
for (const code of ["NOTHING_HELD", "NO_SESSIONS", "NO_PRICE", "TOO_FEW_SESSIONS", "NO_MOVEMENT", "NO_VALUE", "SPLIT_NOT_ENTERED", "SPLIT_UNKNOWN_TO_THE_SOURCE", "SPLIT_ENTERED_DIFFERENTLY"]) {
  const said = riskWords(risk({ ...noRisk, problem: { code, symbol: "ACME" }, sessions: 12 }));
  assert.doesNotMatch(said, /_|undefined|null/, code);
  assert.ok(drawn(risk({ ...noRisk, problem: { code, symbol: "ACME" } })).includes("risk-problem"));
}
assert.match(riskWords(risk({ ...noRisk, problem: { code: "TOO_FEW_SESSIONS", symbol: "ACME" }, sessions: 12 })), /Only 12 trading days.*ACME.*It takes 60/);
console.log("portfolio performance: ok");
