/* eslint-disable @typescript-eslint/no-require-imports -- Pure-logic checks of the daily summary, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const app = path.join(__dirname, "..", "app");
const { attentionText, ageText, neighbours, RECORDED_TEXT, DATA_AGE_TEXT } = require(path.join(app, "lib/daily-summary.ts"));

const item = (kind, subject, count = 1) => ({ key: `${kind}:${subject}`, kind, subject, severity: "WARNING", since: "2026-12-01T00:00:00Z", count, evidence_table: "t", evidence_id: "id 1" });
assert.deepEqual(attentionText(item("EMERGENCY_STOP", "GLOBAL")), { title: "The emergency stop is on", detail: "Every paper order", href: "/operations#stop" });
assert.equal(attentionText(item("INCIDENT_OPEN", "x")).href, "/operations?incident=id%201");
assert.equal(attentionText(item("JOB_FAILED", "nightly_import")).detail, "Nightly import failed once and has not succeeded since");
assert.match(attentionText(item("JOB_FAILED", "nightly-import", 3)).detail, /failed 3 times/);
assert.equal(attentionText(item("DATA_CHECK_BLOCKS", "GLOBAL")).detail, "It covers all data");
assert.equal(attentionText(item("DATA_CHECK_BLOCKS", "INSTRUMENT:US:XNYS:ABC")).detail, "It covers US:XNYS:ABC");
assert.deepEqual(attentionText(item("ALERT_OPEN", "PRETRADE_RISK_REJECTED", 2)), { title: "The risk check refused paper orders", detail: "2 alerts are open", href: "/audit#alerts" });
assert.equal(attentionText(item("ALERT_OPEN", "SOMETHING_NEW")).title, "Something new");

assert.equal(ageText("2026-12-01T00:00:00Z", "2026-12-01T00:01:59Z"), "1 minute");
assert.equal(ageText("2026-12-01T00:00:00Z", "2026-12-01T01:59:59Z"), "119 minutes");
assert.equal(ageText("2026-12-01T00:00:00Z", "2026-12-02T23:59:59Z"), "47 hours", "never rounded up to two days");
assert.equal(ageText("2026-12-01T00:00:00Z", "2026-12-03T00:00:00Z"), "2 days");
assert.equal(ageText("2026-12-02T00:00:00Z", "2026-12-01T00:00:00Z"), null, "a time in the future has no age");
assert.equal(ageText("not a time", "2026-12-01T00:00:00Z"), null);

assert.deepEqual(neighbours({ day: "2027-01-01", current: true }), { earlier: "2026-12-31", later: null });
assert.deepEqual(neighbours({ day: "2028-02-28", current: false }), { earlier: "2028-02-27", later: "2028-02-29" });

// Every id the server sends has words here.
const server = fs.readFileSync(path.join(__dirname, "..", "..", "src", "trade_platform", "daily_summary_v1.py"), "utf8");
const recorded = [...server.slice(server.indexOf("_RECORDED"), server.indexOf("class AttentionView")).matchAll(/^ {4}\("(\w+)", "/gm)].map((match) => match[1]);
const ages = [...server.slice(server.indexOf("def _data_age")).matchAll(/^ {8}\("(\w+)", "/gm)].map((match) => match[1]);
assert.deepEqual(recorded.sort(), Object.keys(RECORDED_TEXT).sort());
assert.deepEqual(ages.sort(), Object.keys(DATA_AGE_TEXT).sort());
console.log("daily summary: ok");
