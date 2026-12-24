/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the request and answer of the evaluation rules, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const lib = require(path.join(__dirname, "..", "app/lib/evaluation-rules.ts"));
const read = (name) => fs.readFileSync(path.join(__dirname, "../../src/trade_platform", name), "utf8");

// The rules and the ends are the server's own names.
const book = read("prop_firm_rulebook_v1.py");
const names = [.../_RULE_TYPES[^{]*\{([\s\S]*?)\n\}/.exec(book)[1].matchAll(/"([a-z_]+)":/g)].map(([, name]) => name);
const empty = lib.emptyRulesForm();
assert.deepEqual(Object.keys(lib.buildRulesRequest(empty).rules).sort(), [...names, /BEST_DAY_V1: Final = "([a-z_]+)"/.exec(book)[1]].sort());
const engine = read("prop_firm_simulation_v1.py");
const ends = [...engine.matchAll(/^(TARGET|DAILY|DRAWDOWN|LEVERAGE|LOST|OPEN|UNRESOLVED): Final = "([A-Z_]+)"/gm)].map(([, , value]) => value);
assert.deepEqual(lib.OUTCOMES.map(([name]) => name).sort(), ends.sort());

// Nothing is answered for the reader; only the smallest unit of money is stated.
const sent = JSON.parse(JSON.stringify(lib.buildRulesRequest(empty)));
assert.deepEqual(sent, { source: {}, rules: { money_quantum: "0.01" } });
assert.equal(lib.emptyRulesForm("x").test_id, "x");

const full = { ...empty, test_id: "t", days: " 30 ", source: "FICTIONAL_FIXTURE", firm: "ignored", initial_balance: "10000", currency: "usd", time_zone: "UTC", daily_reset_local_time: "00:00", touching: "YES",
  has_daily_loss: "YES", daily_loss_amount: "400", daily_loss_reference: "START_OF_DAY_BALANCE", daily_loss_open: "YES", has_drawdown: "YES", drawdown_amount: "600", drawdown_kind: "TRAILING_INTRADAY", drawdown_open: "NO",
  peak_open: "YES", drawdown_lock: "YES", has_target: "YES", target_amount: "800", target_open: "NO", has_best_day: "YES", best_day_share_percent: "50", has_minimum_days: "YES", minimum_trading_days: "3", has_leverage: "YES", maximum_leverage: "5", has_markets: "YES",
  allowed_instruments: "A, B ,", news: "NO_FILLS_IN_WINDOW", weekend: lib.NO_RULE };
const none = { has_daily_loss: "NO", has_drawdown: "NO", has_target: "NO", has_best_day: "NO", has_minimum_days: "NO", has_leverage: "NO", has_markets: "NO", news: lib.NO_RULE, touching: "NO" };
const document = { source: "FIRM_PUBLISHED_DOCUMENT", firm: "Example", program: "One", document_url: "https://example.com/r", document_version: "1", retrieved_on: "2026-01-02" };
if (process.argv.includes("--print")) { // for a check of these requests against the server's own reader
  const ftmo = require(path.join(__dirname, "..", "app/lib/ftmo-programs.ts"));
  const typed = { ...empty, test_id: "t", days: "30", initial_balance: "100000", currency: "USD" };
  console.log(JSON.stringify([...ftmo.FTMO_PROGRAMS.map((item) => ({ ...ftmo.withFtmo(typed, item.id), has_leverage: "NO" })), full, { ...full, ...none }, { ...full, ...document, drawdown_kind: "STATIC", peak_open: "", drawdown_lock: "" }].map(lib.buildRulesRequest)));
  process.exit(0);
}
// The automatic search tests against the same programs, without the one that has no target.
const { FTMO_PROGRAMS, withFtmo } = require(path.join(__dirname, "..", "app/lib/ftmo-programs.ts"));
const searched = FTMO_PROGRAMS.filter((item) => item.target !== null).map((item) => lib.buildRulesRequest({ ...withFtmo({ ...empty, initial_balance: "100000", currency: "USD" }, item.id), has_leverage: "NO" }));
assert.deepEqual(JSON.parse(fs.readFileSync(path.join(__dirname, "../../scripts/ftmo_programs.json"), "utf8")), JSON.parse(JSON.stringify(searched.map(({ rules, source }) => ({ rules, source })))));
const request = lib.buildRulesRequest(full);
assert.deepEqual([request.days, request.source, request.rules.currency], ["30", { kind: "FICTIONAL_FIXTURE" }, "USD"]);
assert.deepEqual(request.rules.maximum_drawdown, { amount: "600", kind: "TRAILING_INTRADAY", measured_on: "BALANCE", peak_basis: "EQUITY", lock: "LOCK_AT_INITIAL_BALANCE" });
assert.deepEqual([request.rules.allowed_instruments, request.rules.limit_comparison, request.rules.profit_target], [["A", "B"], "BREACH_AT_OR_BELOW_FLOOR", { amount: "800", measured_on: "BALANCE" }]);
const without = lib.buildRulesRequest({ ...full, ...none }).rules;
for (const name of ["best_day_share_percent", "daily_loss", "maximum_drawdown", "profit_target", "minimum_trading_days", "maximum_leverage", "allowed_instruments", "news_event_restriction"]) assert.equal(without[name], lib.NO_RULE, name);
assert.equal(without.limit_comparison, "BREACH_BELOW_FLOOR");
const fixed = lib.buildRulesRequest({ ...full, drawdown_kind: "STATIC", drawdown_lock: "YES" }).rules.maximum_drawdown;
assert.deepEqual([fixed.lock, fixed.peak_basis], ["NO_LOCK", "BALANCE"], "a limit that never moves");

const each = (value, change = {}) => ({ ...Object.fromEntries(ends.map((name) => [name, value])), ...change });
const reading = (reached) => ({ counts: each(0, { TARGET_REACHED: reached, STILL_OPEN: 10 - reached }), shares: each("0", { TARGET_REACHED: String(reached / 10), STILL_OPEN: String((10 - reached) / 10) }), typical_days: each(null) });
const end = { outcome: "STILL_OPEN", days: null };
const part = (name, change = {}) => ({ name, first_days: 10, separate_windows: 2, readings: { at_closes: reading(4), inside_candles: reading(3) }, attempts: [{ started_at: "2026-01-01T00:00:00+00:00", at_closes: end, inside_candles: end }], ...change });
const body = (change = {}) => ({ authority: "RESEARCH_ONLY", days: 30, every: 1, data: {}, parts: [part("build"), part("check")], notes: [], limitations: ["x"], rulebook: { fictional: false, source: { document_url: "https://example.com" } }, ...change });
const check = (change, asked = { days: "30", fictional: false }) => { const result = lib.validateRulesTest(body(change), asked); return result.ok ? "ok" : result.reason; };
assert.equal(check({}), "ok");
assert.equal(check({ parts: [part("build")], rulebook: { fictional: true, source: { document_url: null } } }, { days: "30", fictional: true }), "ok");
for (const [change, reason] of [
  [{ authority: "LIVE" }, "RULES_CLAIM_AUTHORITY"], [{ rulebook: null }, "RULES_BODY_INVALID"], [{ days: 20 }, "RULES_OF_ANOTHER_REQUEST"], [{ rulebook: { fictional: true, source: {} } }, "RULES_OF_ANOTHER_REQUEST"],
  [{ rulebook: { fictional: false, source: { document_url: "javascript:alert(1)" } } }, "RULES_WITHOUT_A_DOCUMENT"], [{ parts: [part("check")] }, "RULES_PARTS_INVALID"], [{ parts: [] }, "RULES_PARTS_INVALID"],
  [{ parts: [part("build", { first_days: 11 })] }, "RULES_RESULT_INVALID"], [{ parts: [part("build", { attempts: [{ started_at: "x", at_closes: end, inside_candles: { outcome: "PASSED", days: 1 } }] })] }, "RULES_DAYS_INVALID"],
  [{ limitations: [] }, "RULES_LIMITATIONS_MISSING"],
]) assert.equal(check(change), reason);
assert.deepEqual(lib.shareRange(part("build"), "TARGET_REACHED"), ["0.3", "0.4"]);
assert.deepEqual(lib.shareRange(part("build"), "DAILY_LOSS"), ["0"]);

// Saved rules fill the form in and give the same rules again; what the form cannot say exactly is refused.
const saved = require(path.join(__dirname, "..", "app/lib/saved-rules.ts"));
const id = "11111111-1111-4111-8111-111111111111";
const stored = (form, change = {}) => { const typed = saved.typedRules(form); return { rulebook_id: id, revision: 1, name: "Mine", recorded_at: "2026-01-01T00:00:00Z", ...typed, ...change }; };
for (const form of [full, { ...full, ...none }, { ...full, ...document, drawdown_kind: "STATIC" }]) {
  const back = saved.formOfSaved(stored(form), { test_id: "other", days: "7" });
  assert.deepEqual([back.test_id, back.days], ["other", "7"]);
  assert.deepEqual(saved.typedRules(back), saved.typedRules(form));
  assert.equal(saved.sameRules({ ...back, target_open: "YES", has_target: "YES", target_amount: "1" }, stored(form)), false);
}
const rules = stored(full).rules;
assert.ok(saved.formOfSaved(stored(full, { rules: { ...rules, minimum_trading_days: 3, allowed_instruments: ["B", "A"] } }), full), "a count may be a number");
for (const change of [{ money_quantum: "1" }, { limit_comparison: "OTHER" }, { consistency: "50" }, { profit_target: null }, { allowed_instruments: ["A,B"] }]) assert.equal(saved.formOfSaved(stored(full, { rules: { ...rules, ...change } }), full), null, JSON.stringify(change));
const listed = (books) => { const result = saved.validateRulebooks({ version: "prop-firm-rulebook-log-v1", rulebooks: books }); return result.ok ? "ok" : result.reason; };
const bookOf = (...revisions) => ({ rulebook_id: id, versions: revisions.map((revision) => stored(full, { revision })) });
assert.deepEqual([listed([]), listed([bookOf(3, 2, 1)]), listed([bookOf(12, 11)])], ["ok", "ok", "ok"]);
assert.deepEqual([listed([bookOf()]), listed([bookOf(3, 1)]), listed([bookOf(1, 2)]), listed([{ ...bookOf(1), rulebook_id: id.replace("1", "2") }])], ["RULEBOOK_INVALID", ...Array(3).fill("RULEBOOK_VERSIONS_INVALID")]);
assert.deepEqual(saved.withSaved([bookOf(1)], stored(full, { revision: 2 })), [bookOf(2, 1)]);
assert.deepEqual(saved.withSaved([bookOf(2, 1)], stored(full, { revision: 2 })), [bookOf(2, 1)], "already read");
assert.equal(saved.withSaved([], stored(full)).length, 1);
assert.equal(saved.validateRulebooks({ version: "x", rulebooks: [] }).ok, false);
assert.match(read("prop_firm_rulebook_log_v1.py"), new RegExp(`"${saved.RULEBOOK_LOG_VERSION}"`));
const older = { ...rules }; delete older.best_day_share_percent;
assert.equal(saved.formOfSaved(stored(full, { rules: older }), full).has_best_day, "", "a question that did not exist is asked");

// The programs of FTMO: percentages of its page as money, nothing the page does not say.
const ftmo = require(path.join(__dirname, "..", "app/lib/ftmo-programs.ts"));
const typed = { ...empty, test_id: "t", days: "60", initial_balance: "100000", currency: "EUR" };
const said = (id, size = "100000") => { const r = lib.buildRulesRequest(ftmo.withFtmo({ ...typed, initial_balance: size }, id)).rules; return [r.daily_loss.amount, r.maximum_drawdown.amount, r.maximum_drawdown.kind, r.profit_target.amount ?? r.profit_target, r.minimum_trading_days, r.best_day_share_percent]; };
assert.deepEqual(said("2-step-challenge"), ["5000", "10000", "STATIC", "10000", "4", lib.NO_RULE]);
assert.deepEqual(said("2-step-verification"), ["5000", "10000", "STATIC", "5000", "4", lib.NO_RULE]);
assert.deepEqual(said("2-step-swing-verification"), ["3000", "10000", "STATIC", "6000", "4", lib.NO_RULE]);
assert.deepEqual(said("1-step"), ["3000", "10000", "TRAILING_END_OF_DAY", "10000", lib.NO_RULE, "50"]);
assert.deepEqual(said("instant", " 0050001 "), ["1500.03", "5000.10", "TRAILING_INTRADAY", lib.NO_RULE, lib.NO_RULE, "30"]);
const one = ftmo.withFtmo(typed, "1-step");
assert.deepEqual([one.test_id, one.days, one.currency, one.time_zone, one.daily_reset_local_time, one.touching, one.peak_open, one.drawdown_lock, one.has_leverage], ["t", "60", "EUR", "Europe/Prague", "00:00", "NO", "NO", "NO", ""]);
for (const size of ["", "0", "-5", "1e5", "100.55", "abc"]) assert.equal(ftmo.withFtmo({ ...typed, initial_balance: size }, "1-step"), null, size);
assert.equal(ftmo.withFtmo(typed, "other"), null);
console.log("evaluation rules: request, answer and saved rules ok");
