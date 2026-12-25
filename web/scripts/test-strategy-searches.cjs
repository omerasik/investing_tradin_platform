/* eslint-disable @typescript-eslint/no-require-imports -- Checks of strategy search reports, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const lib = require(path.join(__dirname, "..", "app/lib/strategy-searches.ts"));
const id = "a".repeat(64);
const window = { from: "2020-01-01T00:00:00+00:00", to: "2020-06-01T00:00:00+00:00", bars: 100, holes: 0, use_of_this_window: 1, level: 0.05 };
const opened = { ...window, opened: true, finalists: 1, buy_and_hold: { net_return: 0.1, max_drawdown: 0.2, sharpe: 1 } };
const row = (change = {}) => ({ campaign_hash: id, content_hash: id, market: "M", data: "RECORDED", candidates: 0, hypotheses: 2, search: { ...window, variants_tried: 9, variants_judged: 8 }, validation: { opened: false }, added_at: "2026-01-01T00:00:00Z", same_prices: 0, uncounted: 0, ...change });
const label = { version: "strategy-searches-v1", authority: "RESEARCH_ONLY", evidence_classification: "USER_PROVIDED_UNVERIFIED" };
const reason = (answer) => (answer.ok ? "ok" : answer.reason);
for (const [body, expected] of [
  [{ ...label, searches: [row(), row({ candidates: 1, validation: opened })] }, "ok"], [{ ...label, searches: [] }, "ok"],
  [{ ...label, authority: "LIVE", searches: [] }, "SEARCHES_LABEL_INVALID"], [{ ...label, evidence_classification: undefined, searches: [] }, "SEARCHES_LABEL_INVALID"],
  [{ ...label, searches: [row({ candidates: 1 })] }, "SEARCH_CHECK_INVALID"], [{ ...label, searches: [row({ data: "OTHER" })] }, "SEARCH_BODY_INVALID"],
  [{ ...label, searches: [row({ search: { ...window, use_of_this_window: 0, variants_tried: 1, variants_judged: 1 } })] }, "SEARCH_BODY_INVALID"], [{ ...label, searches: [row({ campaign_hash: "x" })] }, "SEARCH_IDENTITY_INVALID"],
]) assert.equal(reason(lib.validateSearches(body)), expected);

const check = { net_return: 0.1, max_drawdown: 0.1, sharpe: 1, trades: 4, win_rate: 0.5, p_value: 0.01, above_the_market: 0.1, years: [] };
const result = (change = {}) => ({ hypothesis: "trend.calm.stop.long", reason_to_expect_it: "x", variants_tried: 1, variants_judged: 1, reasons: [], next: [], verdict: "CANDIDATE", net_return: 0.1, trades: 5, p_search: 0.01, validation: check, rules: null, ...change });
const rejected = (change = {}) => result({ verdict: "REJECTED", reasons: ["OVERFITTED"], validation: undefined, ...change });
const detail = (candidates, results, change = {}) => ({ ...label, search: row({ candidates: candidates.length, validation: candidates.length ? opened : { opened: false } }), costs: {}, gates: {}, settings: {}, incomplete_bars: 0, related: [], reasons: { OVERFITTED: 1 }, candidates, rejected: { total: results.length, offset: 0, limit: 50, reason: null, results }, ...change });
for (const [body, expected] of [
  [detail([result()], [rejected()]), "ok"], [detail([], [rejected({ net_return: undefined, trades: undefined, p_search: undefined })]), "ok"],
  [detail([result({ validation: undefined })], []), "RESULT_CHECK_INVALID"], [detail([result({ reasons: ["OVERFITTED"] })], []), "RESULT_VERDICT_INVALID"], [detail([], [rejected({ reasons: [] })]), "RESULT_VERDICT_INVALID"],
  [detail([], [result()]), "RESULT_VERDICT_INVALID"], [detail([], [rejected({ net_return: "0.1" })]), "RESULT_FIGURE_INVALID"], [detail([], [], { search: row({ candidates: 1, validation: opened }) }), "SEARCH_CANDIDATES_MISSING"],
]) assert.equal(reason(lib.validateSearch(body)), expected);

// Every name the search can write has words here. Its own source says which names exist.
const source = (name) => fs.readFileSync(path.join(__dirname, "..", "..", "src/trade_platform", name), "utf8");
const discovery = source("alpha_discovery_v1.py"); const library = source("alpha_hypotheses_v1.py");
const codes = [...discovery.matchAll(/(?:reasons|\["reasons"\])\.append\("([A-Z_]+)"\)/g)].map((found) => found[1]);
assert.ok(codes.length >= 12, "the reasons are found in the source");
for (const code of codes) assert.ok(code in lib.REASONS, code);
const questions = [...discovery.slice(discovery.indexOf("def _next_questions")).matchAll(/"([A-Z]+(?:_[A-Z]+){3,})"/g)].map((found) => found[1]).filter((code) => !(code in lib.REASONS));
assert.ok(questions.length >= 5);
for (const code of questions) assert.match(lib.questionWords(code), /\?$/, code);
const parts = (name) => [...library.slice(library.indexOf(`\n${name}: Final`)).split("\n}\n")[0].matchAll(/^ {4}"([a-z_]+)": PartV1/gm)].map((found) => found[1]);
for (const signal of parts("SIGNALS_V1")) for (const condition of parts("CONDITIONS_V1")) for (const exit of parts("EXITS_V1")) assert.doesNotMatch(lib.ideaWords(`${signal}.${condition}.${exit}.both`).title, /\./);
assert.equal(parts("SIGNALS_V1").length, 6);

assert.deepEqual(lib.ideaWords("breakout.heavy_volume.time.short"), { title: "Sell a new low, only on heavy volume, time limit", direction: "Bets on falling prices" });
assert.deepEqual([lib.ideaWords("x.y"), lib.ideaWords("a.b.c.d")], [{ title: "x.y", direction: "" }, { title: "a.b.c.d", direction: "" }]);
assert.equal(lib.reasonWords("SOMETHING_NEW"), "Something new");
assert.deepEqual([0.0444, 0.00001, 0, 1, null].map(lib.luck), ["4.4%", "below 0.1%", "below 0.1%", "100.0%", null]);
assert.deepEqual([2e-10, -0.5, null, undefined, NaN].map(lib.figure), ["0.000000", "-0.500000", null, null, null]);
assert.deepEqual(lib.ruleLines({ words: { long_entry: "close is above highest(40)", long_exit: "never", short_entry: "never", short_exit: "never" }, exits: { max_holding_bars: "5" } }), [["Buy when", "Closing price is above Highest price before (40)"], ["Longest holding time", "5 candles"]]);
assert.deepEqual([lib.searchHref(id), lib.searchHref(id, "OVERFITTED", 50)], [`/strategy-lab/searches/${id}`, `/strategy-lab/searches/${id}?reason=OVERFITTED&from=50`]);

(async () => {
  let sent = null;
  const answer = (status, body) => { globalThis.fetch = async (_, init) => { sent = JSON.parse(init.body); return new Response(JSON.stringify(body), { status }); }; return lib.addReport('{"a": 1.0}'); };
  assert.deepEqual(await answer(200, { campaign_hash: id }), { ok: true, id });
  assert.equal(sent.report, '{"a": 1.0}', "the file is sent as it is");
  assert.match((await answer(422, { detail: "report_was_altered" })).message, /was changed/);
  assert.match((await answer(422, { detail: [{ msg: "x" }] })).message, /not a search report/);
  assert.match((await answer(503, { detail: "x" })).message, /could not be stored/);
  assert.match((await lib.addReport("x".repeat(lib.MAX_REPORT_CHARS + 1))).message, /too large/);
  console.log("strategy searches: ok");
})();
