/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the saved screens, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { isChosen, readSavedScreens, saveProblem, screenHref, screenOf } = require(path.join(__dirname, "..", "app/lib/saved-screens.ts"));
const { parseScreenerQuery, SCREENER_METRICS } = require(path.join(__dirname, "..", "app/lib/research-screener.ts"));
const screen = (change = {}) => ({ query: "", asset_class: "", filters: [], sort: "symbol:asc", columns: "key", ...change });
const saved = (change = {}) => ({ screens: [{ name: "A", saved_at: "2026-01-01T00:00:00Z", screen: screen(change) }], maximum: 30 });

assert.equal(readSavedScreens(saved()).screens.length, 1);
assert.deepEqual(readSavedScreens({ screens: [], maximum: 30 }).screens, []);
for (const bad of [null, {}, { screens: [] }, saved({ filters: "x" }), saved({ sort: null }), { screens: [{ name: "" }], maximum: 30 }]) assert.equal(readSavedScreens(bad), null);
assert.equal(isChosen(screen()), false);
assert.equal(isChosen(screen({ asset_class: "ETF" })), true);
// The same conditions in another order are the same screen.
const a = "pe_annual:lte:15", b = "operating_margin:gte:0.1";
assert.equal(screenHref(screen({ filters: [a, b] })), screenHref(screen({ filters: [b, a] })));
assert.notEqual(screenHref(screen({ filters: [a] })), screenHref(screen({ filters: [b] })));
// A day, a comparison and a page number are not part of a screen.
const q = parseScreenerQuery({ filter: a, as_of_day: "2025-01-01", compare: "X:Y", offset: "25" }, SCREENER_METRICS);
assert.deepEqual(screenOf(q), screen({ filters: [a] }));
assert.match(saveProblem(422, { detail: "saved_screens_are_full" }, 30), /at most 30/);
assert.match(saveProblem(0, null, 30), /Try again/);
console.log("saved screens: ok");
