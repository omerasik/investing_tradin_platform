/* eslint-disable @typescript-eslint/no-require-imports -- UX-2 checks for the shared table and the Command Center order, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const app = path.join(__dirname, "..", "app");
const read = (relative) => fs.readFileSync(path.join(app, relative), "utf8");
const { DataTable, IdText } = require(path.join(app, "components/data-table.tsx"));
const h = React.createElement;

// --- Shared table: one component on the workstation styles, a named scrollable region, pinned first column. ---
const table = renderToStaticMarkup(h(DataTable, { caption: "Registered studies", ariaLabel: "Studies" }, h("tbody", null)));
assert.match(table, /^<div class="[^"]*table-scroll[^"]*" tabindex="0" role="region" aria-label="Studies">/);
assert.match(table, /<table class="wt ui wt-pin">/);
assert.match(table, /<caption class="wt-caption">Registered studies<\/caption>/);
assert.match(renderToStaticMarkup(h(DataTable, { caption: "Plain" }, null)), /aria-label="Plain"/, "the caption names the region when no label is given");
assert.match(renderToStaticMarkup(h(DataTable, { pinFirstColumn: false }, null)), /<table class="wt ui">/);

// --- Identifiers: 12 visible characters, the whole value in the tooltip and for screen readers; missing stays a word. ---
const hash = "a".repeat(12) + "b".repeat(52);
const id = renderToStaticMarkup(h(IdText, { value: hash }));
assert.match(id, new RegExp(`title="${hash}"`));
assert.match(id, />a{12}<span aria-hidden="true">…<\/span><span class="sr-only">b{52}<\/span>/);
assert.doesNotMatch(renderToStaticMarkup(h(IdText, { value: "short-id" })), /…|sr-only/);
assert.match(renderToStaticMarkup(h(IdText, { value: null })), />UNAVAILABLE</, "a missing identifier is never blank");

// --- The legacy table system is retired: no stylesheet rule and no component class remains. ---
assert.doesNotMatch(read("styles.css"), /\.data-table\b/);
const sources = [];
const walk = (dir) => { for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
  const full = path.join(dir, entry.name);
  if (entry.isDirectory()) walk(full); else if (/\.tsx?$/.test(entry.name)) sources.push(full);
} };
walk(app);
for (const file of sources) assert.doesNotMatch(fs.readFileSync(file, "utf8"), /className="data-table"/, `${path.relative(app, file)} still uses .data-table`);
const users = sources.filter((file) => /<DataTable\b/.test(fs.readFileSync(file, "utf8")));
assert.ok(users.length >= 27, `every research/market table renders through DataTable (${users.length})`);

// --- Command Center: markets first, then research progress, then platform status, then evidence (collapsed). ---
const dashboard = read("(protected)/dashboard/page.tsx");
const at = (needle) => { const index = dashboard.indexOf(needle); assert.ok(index > 0, `missing: ${needle}`); return index; };
const order = ['aria-label="Market overview panel"', 'aria-label="Research pipeline"', 'aria-label="Authoritative command summary"', "<DomainEvidenceDisclosure"];
order.reduce((previous, needle) => { const index = at(needle); assert.ok(index > previous, `${needle} is out of order`); return index; }, 0);
assert.ok(at("<DomainEvidenceDisclosure") < at('<section className="evidence-grid" aria-label="Domain evidence">'), "every evidence panel stays inside the disclosure");
for (const anchor of ["command", "data-sources", "data-health", "instrument", "features", "signals", "strategy", "backtest", "risk",
  "scorecard", "regime", "portfolio", "investment", "news", "paper-oms", "operations", "audit"]) {
  assert.ok(dashboard.includes(`id="${anchor}"`), `anchor #${anchor} kept`);
  assert.ok(dashboard.includes(`["${anchor}",`), `section link #${anchor} kept`);
}
assert.doesNotMatch(dashboard, /grid-cols-3 gap-3 p-4/, "the old three-metric box is gone; the tally lives in the status strip");
assert.match(dashboard, /grid-cols-2 gap-2 p-0 md:grid-cols-4 xl:grid-cols-7/, "the capability strip wraps to two columns on phones");
assert.match(dashboard, /a missing source shows its state, never 0/);
assert.doesNotMatch(dashboard, /\?\? 0\b|\|\| 0\b/, "no missing count is turned into zero");

const disclosure = read("components/domain-evidence-disclosure.tsx");
assert.match(disclosure, /<details ref=\{ref\} id="domain-evidence"/);
assert.doesNotMatch(disclosure, /<details[^>]*\bopen[ =>]/, "collapsed by default");
assert.match(disclosure, /addEventListener\("hashchange", reveal\)/, "a fragment change opens it");
assert.match(disclosure, /details\.contains\(target\)/, "only fragments inside the disclosure open it");
assert.doesNotMatch(disclosure, /style=|dangerouslySetInnerHTML|setTimeout|setInterval/, "CSP-safe and no timers");

console.log("ux2 shared table and Command Center order: ok");
