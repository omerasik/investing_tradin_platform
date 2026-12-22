/* eslint-disable @typescript-eslint/no-require-imports -- Checks for the shared table, Home and the System status page, loaded through the TypeScript transpiler. */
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

// --- Home: exact changes from consecutive complete days only; nothing is filled in. ---
const { marketDay, SPARK_DAYS } = require(path.join(app, "lib/home.ts"));
const { changeFraction } = require(path.join(app, "lib/format-decimal.ts"));
assert.equal(changeFraction("100", "101.5"), "0.0150000000");
assert.equal(changeFraction("30085.5", "29950.10"), "-0.0045005069");
assert.equal(changeFraction("3", "3.000"), "0.0000000000");
assert.equal(changeFraction("0.00000003", "0.00000001"), "-0.6666666667");
assert.equal(changeFraction("99999999999999999.99999999", "100000000000000000.00000000"), "0.0000000000", "exact beyond double precision");
assert.equal(changeFraction("8", "8.0000000004"), "0.0000000000", "a tie rounds to even");
assert.equal(changeFraction("8", "8.0000000012"), "0.0000000002", "a tie rounds to even");
for (const [from, to] of [["0", "1"], ["-1", "1"], [null, "1"], ["1", undefined], ["x", "1"]]) assert.equal(changeFraction(from, to), null);
const day = (n, close, complete = true) => ({
  open_at: new Date(Date.UTC(2026, 5, n)).toISOString(), close_at: new Date(Date.UTC(2026, 5, n + 1)).toISOString(), close, complete });
assert.deepEqual(marketDay([day(1, "100"), day(2, "110")]),
  { close: "110", closedAt: "2026-06-03T00:00:00.000Z", change: "0.1000000000", spark: [100, 110] });
const gap = marketDay([day(1, "100"), day(3, "110")]);
assert.equal(gap.change, null, "a missing day has no one-day change");
assert.deepEqual(gap.spark, [100, null, 110], "a missing day stays a gap");
assert.equal(marketDay([day(1, "100"), day(2, "90", false), day(3, "110")]).change, null, "an incomplete day is not a basis");
assert.equal(marketDay([day(1, "100"), day(2, "110"), day(3, "120", false)]).close, "110", "the unfinished day is not the last close");
assert.equal(marketDay([day(1, "100", false)]), null);
assert.equal(marketDay([]), null);
assert.equal(marketDay(Array.from({ length: 45 }, (_, i) => day(i + 1, "1"))).spark.length, SPARK_DAYS);
const { Sparkline } = require(path.join(app, "components/ui/sparkline.tsx"));
const line = (values) => renderToStaticMarkup(h(Sparkline, { values, label: "BTC" }));
assert.equal((line([1, null, 3, 4]).match(/M/g) ?? []).length, 2, "a gap breaks the line");
assert.match(line([1, null]), /Not enough history/);
const { Change } = require(path.join(app, "components/ui/change.tsx"));
assert.match(renderToStaticMarkup(h(Change, { fraction: "-0.0125" })), /<svg.*−1\.25%/s, "sign and arrow, not only colour");
assert.match(renderToStaticMarkup(h(Change, { fraction: null, missing: "No prior day" })), />No prior day</);

const home = read("(protected)/dashboard/page.tsx");
const place = (text, needle) => { const index = text.indexOf(needle); assert.ok(index > 0, `missing: ${needle}`); return index; };
assert.match(home, /Could not check \{unread/, "an unread source is named, so silence never reads as all clear");
assert.doesNotMatch(home, /\?\? 0[^-\w.]\)?<|\|\| 0\b/, "no missing count is shown as zero");

// --- System status: parts of the platform first, then counts, then every evidence panel (collapsed). ---
const system = read("(protected)/system/page.tsx");
['aria-label="Authoritative command summary"', 'aria-label="Recorded so far"', "<DomainEvidenceDisclosure", '<section className="evidence-grid" aria-label="Domain evidence">']
  .reduce((previous, needle) => { const index = place(system, needle); assert.ok(index > previous, `${needle} is out of order`); return index; }, 0);
for (const anchor of ["command", "data-sources", "data-health", "instrument", "features", "signals", "strategy", "backtest", "risk",
  "scorecard", "regime", "portfolio", "investment", "news", "paper-oms", "operations", "audit"]) {
  assert.ok(system.includes(`id="${anchor}"`), `anchor #${anchor} kept`);
  assert.ok(system.includes(`["${anchor}",`), `section link #${anchor} kept`);
}
assert.doesNotMatch(system, /\?\? 0\b|\|\| 0\b|: "0"/, "no missing count is turned into zero");

const disclosure = read("components/domain-evidence-disclosure.tsx");
assert.match(disclosure, /<details ref=\{ref\} id="domain-evidence"/);
assert.doesNotMatch(disclosure, /<details[^>]*\bopen[ =>]/, "collapsed by default");
assert.match(disclosure, /addEventListener\("hashchange", reveal\)/, "a fragment change opens it");
assert.match(disclosure, /details\.contains\(target\)/, "only fragments inside the disclosure open it");
assert.doesNotMatch(disclosure, /style=|dangerouslySetInnerHTML|setTimeout|setInterval/, "CSP-safe and no timers");

console.log("shared table, Home and System status: ok");
