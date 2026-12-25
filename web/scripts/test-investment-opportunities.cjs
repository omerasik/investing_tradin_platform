/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the company comparison, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { figureText, turningPoints, unknownText, validateOpportunities } = require(path.join(__dirname, "..", "app/lib/investment-opportunities.ts"));

const good = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "e2e/support/fixtures/investment-opportunities.json"), "utf8"));
const reason = (change) => { const body = structuredClone(good); change(body); const result = validateOpportunities(body); return result.ok ? "ok" : result.reason; };
const first = (body) => body.companies[0];

assert.equal(reason(() => {}), "ok");
assert.equal(reason((b) => Object.assign(b, { state: "UNAVAILABLE", reason: "NO_COMPANY_WITH_AN_ANNUAL_REPORT", companies: [], questions: [] })), "ok");
for (const [change, expected] of [
  [(b) => { b.version = "x"; }, "OPPORTUNITIES_VERSION_UNSUPPORTED"],
  [(b) => { b.companies = null; }, "OPPORTUNITIES_BODY_INVALID"],
  [(b) => { b.companies = []; }, "OPPORTUNITIES_BODY_INVALID"],
  [(b) => { b.state = "UNAVAILABLE"; b.reason = "X"; }, "OPPORTUNITIES_WITHOUT_A_REASON"],
  [(b) => { b.questions.pop(); }, "QUESTION_INVALID"],
  [(b) => { first(b).figures[0].verdict = "AGAINST"; }, "FIGURE_INVALID"],
  [(b) => { first(b).figures[0].value = "999"; }, "FIGURE_INVALID"],
  [(b) => { first(b).figures[0].value = null; }, "FIGURE_INVALID"],
  [(b) => { first(b).speaks_for += 1; }, "COUNT_INVALID"],
  [(b) => { first(b).place = null; }, "PLACE_INVALID"],
  [(b) => { b.companies.push(b.companies.shift()); }, "PLACE_INVALID"],
  [(b) => { first(b).expires_on = "soon"; }, "COMPANY_INVALID"],
  [(b) => { b.companies.at(-1).instrument_id = first(b).instrument_id; }, "COMPANY_TWICE"],
]) assert.equal(reason(change), expected, String(change));

assert.deepEqual([figureText("price", "24.123"), figureText("profit", "0.314"), figureText("growth", "0.1"), figureText("cash", "0"), figureText("cash", "7000000")], ["24.12", "31.4%", "+10.0%", "zero", "7.00M"]);
const turns = turningPoints(first(good), good.questions);
assert.equal(turns.length, first(good).speaks_for);
assert.ok(turns.includes("Free cash flow falls below zero") && turns.some((turn) => turn.startsWith("Price / earnings rises above ")), turns.join());
assert.equal(unknownText("MADE_A_LOSS"), "made a loss, so there is no price for its profit");
console.log("investment opportunities: ok");
