/* eslint-disable @typescript-eslint/no-require-imports -- Pure-logic checks for the application shell, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const app = path.join(__dirname, "..", "app");
const { SECTIONS, allPages, locate, pageMatches, routeMatches } = require(path.join(app, "lib/navigation.ts"));
const { resolveEnvironmentInfo } = require(path.join(app, "dashboard-config.ts"));
const { defaultChartSeries } = require(path.join(app, "lib/chart-selection.ts"));
const { statusMeaning, needsAttention, codeWords } = require(path.join(app, "lib/status-language.ts"));
const { parseTheme, parseRail, parseDensity, parseMarketColors, parseIntroHidden, preferenceCookie } = require(path.join(app, "lib/preferences.ts"));
const { INSTRUMENT_SEARCH_LIMIT, instrumentHits, searchInstruments } = require(path.join(app, "lib/instrument-search.ts"));
const { newsStanding } = require(path.join(app, "lib/news-standing.ts"));
const { GLOSSARY, GLOSSARY_GROUPS } = require(path.join(app, "lib/glossary.ts"));
const { readAllDatasets, paletteEntries, loadPaletteSeries } = require(path.join(app, "lib/palette-series.ts"));

// --- A report is judged by what was recorded about it later, not only by its own kind. ---
const report = (revision_kind, ...links) => ({ document_revision_id: "a", revision_kind,
  correction_chain: links.map(([predecessor_id, successor_id, relation]) => ({ predecessor_id, successor_id, relation })) });
assert.equal(newsStanding(report("INITIAL")), "CURRENT");
assert.equal(newsStanding(report("INITIAL", ["a", "b", "RETRACTS"])), "RETRACTED");
assert.equal(newsStanding(report("INITIAL", ["a", "b", "CORRECTS"])), "CORRECTED");
assert.equal(newsStanding(report("INITIAL", ["a", "b", "CORRECTS"], ["a", "c", "RETRACTS"])), "RETRACTED", "a retraction outweighs a correction");
assert.equal(newsStanding(report("CORRECTION", ["b", "a", "CORRECTS"])), "CORRECTS");
assert.equal(newsStanding(report("CORRECTION", ["b", "a", "CORRECTS"], ["a", "c", "RETRACTS"])), "RETRACTED");
assert.equal(newsStanding(report("RETRACTION", ["b", "a", "RETRACTS"])), "RETRACTS");
assert.equal(newsStanding(report("FOLLOW_UP", ["b", "a", "FOLLOWS_UP"])), "CURRENT");

// --- A code written as words keeps its meaning; anything that is not a code is left alone. ---
assert.equal(codeWords("COMMON_STOCK"), "Common stock");
assert.equal(codeWords("investment_single_weight_exceeded"), "Investment single weight exceeded");
assert.equal(codeWords("ETF"), "ETF");
assert.equal(codeWords("Reviewed by hand, twice."), "Reviewed by hand, twice.");

// --- Navigation: every protected route exactly once, in one area; nothing points nowhere. ---
const areas = SECTIONS.flatMap((section) => section.areas);
assert.deepEqual(areas.map((area) => area.label), ["Home", "Screener", "Instruments", "Valuation", "Charts", "News & events", "Theses", "Portfolios", "Watchlist", "Trade planner", "Trade journal",
  "Strategy lab", "Backtests", "Paper trading", "Risk", "Data", "Status", "Learn", "Settings"]);
const routes = [];
const walkRoutes = (dir, route) => { for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
  // A record's own page ([id]) is reached from its list, so it is not a navigation destination.
  if (!entry.isDirectory() || entry.name.startsWith("[")) continue;
  const next = path.join(dir, entry.name);
  if (fs.existsSync(path.join(next, "page.tsx"))) routes.push(`${route}/${entry.name}`);
  walkRoutes(next, `${route}/${entry.name}`);
} };
walkRoutes(path.join(app, "(protected)"), "");
const hrefs = allPages().map((page) => page.href);
assert.equal(new Set(hrefs).size, hrefs.length, "a destination is listed twice");
assert.deepEqual([...hrefs].sort(), routes.sort(), "navigation and protected routes differ");
assert.equal(locate("/").page.href, "/dashboard");
assert.equal(locate("/strategy-lab/trials/x").page.href, "/strategy-lab");
assert.equal(locate("/terminal").area.id, "strategy-lab");
assert.equal(locate("/instruments/screener").area.label, "Screener", "the longest match wins");
assert.equal(locate("/instruments/X/fundamentals").area.label, "Instruments");
assert.equal(locate("/nowhere"), undefined);
assert.equal(routeMatches("/strategies", "/strategy-lab"), false, "prefix is not a match");
assert.equal(routeMatches("/paper-x", "/paper"), false);
const page = (href) => allPages().find((item) => item.href === href);
assert.ok(pageMatches(page("/dashboard"), "command center"), "the old name still finds the page");
assert.ok(pageMatches(page("/watchlist"), "or-9"));
assert.ok(!pageMatches(page("/risk"), "risk chart"));

// --- Glossary: one definition per term, every group used, every <Term> resolves. ---
assert.equal(new Set(GLOSSARY.map((entry) => entry.id)).size, GLOSSARY.length);
for (const entry of GLOSSARY) assert.ok(GLOSSARY_GROUPS.includes(entry.group) && entry.definition.length > 20 && /\.$/.test(entry.definition), entry.id);

// --- Environment: established from server facts only; never guessed as LOCAL. ---
const run = { K_SERVICE: "trade-terminal", K_REVISION: "trade-terminal-00042-abc" };
assert.deepEqual(resolveEnvironmentInfo(undefined, run),
  { environment: "HOSTED", source: "Cloud Run runtime", detail: "Cloud Run service trade-terminal, revision trade-terminal-00042-abc" });
assert.equal(resolveEnvironmentInfo(undefined, {}).environment, "UNKNOWN", "no evidence must not read as LOCAL");
assert.equal(resolveEnvironmentInfo(undefined, { NODE_ENV: "production" }).environment, "UNKNOWN");
assert.equal(resolveEnvironmentInfo(undefined, { NODE_ENV: "development" }).environment, "LOCAL");
assert.equal(resolveEnvironmentInfo(undefined, { K_SERVICE: "trade-terminal" }).environment, "UNKNOWN", "service alone is not enough");
assert.equal(resolveEnvironmentInfo(undefined, { K_SERVICE: "<script>", K_REVISION: "r1" }).environment, "UNKNOWN", "malformed platform names are ignored");
assert.equal(resolveEnvironmentInfo("staging", run).environment, "STAGING", "an explicit declaration wins");
assert.equal(resolveEnvironmentInfo("production", run).environment, "HOSTED", "undeclared config values are ignored");
assert.equal(resolveEnvironmentInfo(undefined, { ...run, TRADE_PLATFORM_ENVIRONMENT: "PAPER" }).environment, "PAPER");
assert.equal(resolveEnvironmentInfo(undefined, { ...run, TRADE_PLATFORM_ENVIRONMENT: "LIVE" }).environment, "HOSTED", "LIVE is never a declarable environment");
assert.equal(resolveEnvironmentInfo(undefined, { CI: "true" }).environment, "CI");

// --- Chart default: one proven-real series first; several real -> ask; synthetic only as a last resort. ---
const series = (id, window = null) => ({ dataset_version_id: id, window, manifest_hash: id });
const real = (id) => ({ dataset_version_id: id, evidence_classification: "REAL_DATA_RESEARCH_EVIDENCE", synthetic_demo: false });
const synth = (id) => ({ dataset_version_id: id, evidence_classification: "SYNTHETIC_DEMO", synthetic_demo: true });
const syntheticIds = (...ids) => (item) => ids.includes(item.dataset_version_id);
assert.deepEqual(defaultChartSeries([], [], () => false), { kind: "EMPTY" });
let pick = defaultChartSeries([series("s", {}), series("r")], [synth("s"), real("r")], syntheticIds("s"));
assert.equal(pick.kind, "REAL"); assert.equal(pick.series.dataset_version_id, "r");
pick = defaultChartSeries([series("r1"), series("r2")], [real("r1"), real("r2")], () => false);
assert.equal(pick.kind, "AMBIGUOUS_REAL"); assert.equal(pick.candidates.length, 2);
pick = defaultChartSeries([series("r")], [real("r")], syntheticIds("r"));
assert.notEqual(pick.kind, "REAL", "a synthetic flag on a 'real' dataset is a conflict, never real");
pick = defaultChartSeries([series("s", {}), series("u")], [synth("s")], syntheticIds("s"));
assert.equal(pick.kind, "NON_SYNTHETIC"); assert.equal(pick.series.dataset_version_id, "u", "unclassified is not real, but is preferred to synthetic");
pick = defaultChartSeries([series("u")], [], () => false);
assert.equal(pick.kind, "NON_SYNTHETIC", "no lineage never promotes a series to REAL");
pick = defaultChartSeries([series("s1"), series("s2", {})], [synth("s1"), synth("s2")], syntheticIds("s1", "s2"));
assert.equal(pick.kind, "SYNTHETIC_ONLY"); assert.equal(pick.series.dataset_version_id, "s2", "catalogued windows first");
// The chart page resolves an explicit request before asking for a default.
const chartPage = fs.readFileSync(path.join(app, "(protected)/chart/page.tsx"), "utf8");
assert.match(chartPage, /defaultChartSeries\(/);
assert.ok(chartPage.indexOf("preferred.series") > chartPage.indexOf("params?.series"), "explicit series resolves first");

// --- Status language: readable label, canonical code kept, unknown codes untouched. ---
assert.deepEqual(statusMeaning("EXTERNAL_BLOCKED"), { label: "Awaiting authorization", tone: "blocked", kind: "blocked", code: "EXTERNAL_BLOCKED" });
assert.equal(statusMeaning("UNAVAILABLE").kind, "unavailable");
assert.equal(statusMeaning("ERROR").kind, "error");
assert.notEqual(statusMeaning("UNAVAILABLE").kind, statusMeaning("EMPTY").kind, "missing is not empty");
assert.doesNotMatch(statusMeaning("POSTGRES_CONFIGURED").label, /connected/i, "configuration is not a connectivity probe");
assert.equal(statusMeaning(null).code, "UNAVAILABLE", "absent state is unavailable, never ready");
assert.equal(statusMeaning("BLOCK_INSTRUMENT").kind, "error");
assert.deepEqual(statusMeaning("NO_TIMING_AUTHORITY"), { label: "NO_TIMING_AUTHORITY", tone: "neutral", kind: "unknown", code: "NO_TIMING_AUTHORITY" });
assert.ok(needsAttention("STALE") && needsAttention("ERROR") && !needsAttention("AVAILABLE") && !needsAttention("EXTERNAL_BLOCKED"));

// --- Preferences: display-only cookies with safe defaults. ---
assert.equal(parseTheme("light"), "light");
assert.equal(parseTheme("dark"), "dark");
assert.equal(parseTheme("<x>"), "system");
assert.equal(parseTheme(undefined), "system", "without a choice the device decides");
assert.equal(parseDensity("compact"), "compact");
assert.equal(parseDensity("x"), "comfortable");
assert.equal(parseMarketColors("blue-orange"), "blue-orange");
assert.equal(parseMarketColors(undefined), "green-red");
assert.equal(parseIntroHidden("hidden"), true);
assert.equal(parseIntroHidden(undefined), false);
assert.equal(parseRail("rail"), true);
assert.equal(parseRail("full"), false);
assert.equal(preferenceCookie("tip-theme", "light", true), "tip-theme=light; Path=/; Max-Age=31536000; SameSite=Lax; Secure");
assert.ok(!preferenceCookie("tip-theme", "light", false).includes("Secure"));

// --- Command palette: full dataset list (bounded like the server), incompleteness reported, fail closed. ---
(async () => {
  const pages = (count, last) => async (offset) => {
    const index = offset / 100;
    if (index >= count) return null;
    return { items: [{ dataset_version_id: `d${index}` }], page: { has_more: !(last && index === count - 1) } };
  };
  let read = await readAllDatasets(pages(3, true));
  assert.deepEqual(read, { datasets: [{ dataset_version_id: "d0" }, { dataset_version_id: "d1" }, { dataset_version_id: "d2" }], complete: true });
  read = await readAllDatasets(pages(2, false));
  assert.equal(read.complete, false, "a failed page is incomplete, never complete");
  let requests = 0;
  read = await readAllDatasets(async () => { requests += 1; return { items: [], page: { has_more: true } }; });
  assert.equal(read.complete, false, "hitting the 1000-row bound with more remaining is incomplete");
  assert.equal(requests, 10, "bounded like getAllHistoricalDatasets: 10 pages of 100");
  const catalog = [{ manifest_hash: "a".repeat(64), label: "L", dataset_version_id: "real-on-page-2", instrument: "BTCUSDT", tier_ceiling: "T", frame_kind: "F" }];
  assert.equal(paletteEntries(catalog, [], false)[0].evidence, "UNVERIFIED", "an unread dataset is unverified");
  assert.equal(paletteEntries(catalog, [{ dataset_version_id: "real-on-page-2", evidence_classification: "REAL_DATA_RESEARCH_EVIDENCE", synthetic_demo: false }], false)[0].evidence, "REAL");
  // The real dataset sits on page 2: the palette must still find it.
  const responses = {
    "/operator-dashboard/chart-series": { items: catalog },
    "/operator-dashboard/historical-datasets?limit=100&offset=0": { items: [], page: { has_more: true } },
    "/operator-dashboard/historical-datasets?limit=100&offset=100": { items: [{ dataset_version_id: "real-on-page-2", evidence_classification: "REAL_DATA_RESEARCH_EVIDENCE", synthetic_demo: false }], page: { has_more: false } },
  };
  const urls = [];
  const fetcher = async (url, init) => {
    urls.push(url);
    assert.equal(init.cache, "no-store");
    assert.ok(!init.method || init.method === "GET", "read only");
    const body = responses[decodeURIComponent(url.split("target=")[1])];
    return { ok: Boolean(body), json: async () => body };
  };
  const loaded = await loadPaletteSeries(false, fetcher);
  assert.equal(loaded.lineageComplete, true);
  assert.equal(loaded.entries[0].evidence, "REAL");
  assert.ok(urls.every((url) => url.startsWith("/api/authorities?target=")), "only the GET authority proxy");
  delete responses["/operator-dashboard/historical-datasets?limit=100&offset=100"];
  const partial = await loadPaletteSeries(false, fetcher);
  assert.equal(partial.lineageComplete, false);
  assert.equal(partial.entries[0].evidence, "UNVERIFIED");
  delete responses["/operator-dashboard/chart-series"];
  assert.equal(await loadPaletteSeries(false, fetcher), "UNAVAILABLE");
  // Refresh on reopen, never on a timer.
  const palette = fs.readFileSync(path.join(app, "components/shell/command-palette.tsx"), "utf8");
  assert.ok(!/setInterval|setTimeout/.test(palette), "the palette never polls");
  // Instrument search: GET through the authority proxy, bounded, and unavailable is never "no match".
  const signal = new AbortController().signal;
  const row = { instrument_id: "X:NASDAQ:ABC", canonical_symbol: "ABC", asset_class: "EQUITY", venue: "XNAS", lifecycle_status: "ACTIVE", synthetic_demo: false };
  let asked;
  const search = await searchInstruments("a&b", signal, async (url, init) => { asked = { url, init }; return { ok: true, json: async () => ({ items: [row] }) }; });
  assert.equal(decodeURIComponent(asked.url.split("target=")[1]), `/operator-dashboard/instruments?query=a%26b&limit=${INSTRUMENT_SEARCH_LIMIT}&offset=0`);
  assert.ok(!asked.init.method, "read only");
  assert.deepEqual(search.items[0], { id: "instrument:X:NASDAQ:ABC", href: "/instruments/X%3ANASDAQ%3AABC/fundamentals", title: "ABC", detail: "Equity · XNAS", synthetic: false });
  assert.equal((await searchInstruments("a", signal, async () => ({ ok: false }))).state, "UNAVAILABLE");
  assert.equal((await searchInstruments("a", signal, async () => ({ ok: true, json: async () => ({}) }))).state, "UNAVAILABLE", "an unexpected answer is not an empty one");
  assert.equal((await searchInstruments("a", signal, async () => ({ ok: true, json: async () => ({ items: [] }) }))).state, "READY");
  const [delisted] = instrumentHits([{ ...row, asset_class: "CRYPTO_PERPETUAL", lifecycle_status: "DELISTED" }]);
  assert.equal(delisted.href, "/instruments?query=ABC&selected=X%3ANASDAQ%3AABC");
  assert.equal(delisted.detail, "Crypto perpetual · XNAS · delisted", "a listing that ended says so");
  console.log("command palette catalogue and instrument search: ok");
})().catch((error) => { console.error(error); process.exitCode = 1; });

// --- Theme tokens: WCAG AA text contrast in both themes, computed from globals.css. ---
const css = fs.readFileSync(path.join(app, "globals.css"), "utf8");
/** Every ``--name: light-dark(<light>, <dark>)`` of one rule, split into its two themes. */
function pairs(selector) {
  const start = css.indexOf(`${selector} {`);
  assert.ok(start >= 0, `missing ${selector}`);
  const body = css.slice(start, css.indexOf("\n}", start));
  const colour = String.raw`#[0-9a-f]{6}|rgba\([^)]*\)`;
  const found = [...body.matchAll(new RegExp(String.raw`--([a-z0-9-]+):\s*light-dark\((${colour}),\s*(${colour})\);`, "gi"))];
  return { light: Object.fromEntries(found.map((m) => [m[1], m[2]])), dark: Object.fromEntries(found.map((m) => [m[1], m[3]])) };
}
function rgba(value) {
  const hex = /^#([0-9a-f]{6})$/i.exec(value ?? "");
  if (hex) return [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16)).concat(1);
  const fn = /^rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$/.exec(value ?? "");
  assert.ok(fn, `unparsed colour ${value}`);
  return fn.slice(1).map(Number);
}
const over = (top, base) => top.slice(0, 3).map((c, i) => c * top[3] + base[i] * (1 - top[3]));
const luminance = (rgb) => rgb.map((c) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; })
  .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const base = pairs(":root");
const alternative = pairs('[data-market-colors="blue-orange"]');
for (const name of ["light", "dark"]) {
  const tokens = base[name];
  const grounds = ["bg", "surface", "surface-2", "surface-inset"].map((key) => rgba(tokens[key]).slice(0, 3));
  const check = (colour, background, min, label) => {
    const ratio = contrast(rgba(colour).slice(0, 3), background);
    assert.ok(ratio >= min, `${name}: ${label} ${ratio.toFixed(2)} < ${min}`);
  };
  for (const ground of grounds) {
    check(tokens.fg, ground, 12, "fg");
    check(tokens["fg-muted"], ground, 6, "fg-muted");
    check(tokens["fg-subtle"], ground, 4.5, "fg-subtle");
    for (const tone of ["accent", "positive", "negative", "warning", "blocked"]) check(tokens[`${tone}-fg`], ground, 4.5, `${tone}-fg`);
    for (const set of [tokens, alternative[name]]) for (const key of ["up", "down"]) check(set[key], ground, 4.5, `${key} ${set[key]}`);
    // Status text on its own tinted badge, the tint composited over the surface it sits on.
    for (const tone of ["accent", "positive", "negative", "warning", "blocked", "neutral"]) {
      const tint = over(rgba(tokens[`${tone}-soft`]), ground);
      check(tokens[`${tone}-fg`], tint, 4.5, `${tone}-fg on ${tone}-soft`);
      check(tokens["fg-muted"], tint, 4.5, `fg-muted on ${tone}-soft`);
    }
  }
  // White label on the solid accent (primary buttons), at rest and on hover.
  for (const key of ["accent-solid", "accent-solid-hover"]) {
    const ratio = contrast([255, 255, 255], rgba(tokens[key]).slice(0, 3));
    assert.ok(ratio >= 4.5, `${name}: white on ${key} ${ratio.toFixed(2)} < 4.5`);
  }
}

console.log("shell (navigation, glossary, environment, chart default, status language, preferences, contrast): ok");
