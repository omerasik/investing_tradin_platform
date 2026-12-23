/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the idea log's answers and form, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { buildIdea, EMPTY_IDEA_FORM, IDEA_WORDS, ideaChange, ideaFormOf, ideaNotes, ideaRefusal, validateIdeaHistory, validateIdeaLog, wasRight } = require(path.join(__dirname, "..", "app/lib/idea-log.ts"));

const open = { idea_id: "a", revision: 1, status: "OPEN", instrument_name: "ABC", currency: "USD", direction: "UP", start_date: "2026-01-05", start_price: "100.00000000", expires_on: "2026-03-31",
  thesis: "t", evidence: "e", risks: "r", invalidation: "i", benchmark_name: "Index", benchmark_start: "5000.00000000", end_date: null, end_price: null, end_reason: null, benchmark_end: null,
  acted: null, lesson: null, void_reason: null, recorded_at: "2026-01-05T10:00:00Z", move: null, against_benchmark: null };
const closed = { ...open, revision: 2, status: "CLOSED", end_date: "2026-03-31", end_price: "110.00000000", end_reason: "EXPIRED", benchmark_end: "5250.00000000", acted: false, move: "0.10000000", against_benchmark: "0.05000000" };
const listed = (row, change = {}) => ({ ...row, overdue: false, changed_plan_fields: [], entered_after_the_end: false, days_written_late: 0, ...change });
const group = { name: null, ideas: 1, right: 1, wrong: 0, share_right: "1.00000000", average_move: "0.10000000", average_against_benchmark: "0.05000000", with_benchmark: 1 };
const statistics = { ...group, share_right_low: "0.20654931", share_right_high: "1.00000000", average_right: "0.10000000", average_wrong: null, better_than_benchmark: 1,
  first_end: "2026-03-31", last_end: "2026-03-31", changed_later: 0, written_late: 0, by_acted: [{ ...group, name: "NOT_ACTED" }], by_end: [{ ...group, name: "EXPIRED" }] };
const body = (change = {}) => ({ version: "personal-idea-log-v1", evidence_classification: "USER_PROVIDED_UNVERIFIED", total: 2, open: 1, overdue: 1, offset: 0, limit: 50,
  ideas: [listed(open, { overdue: true }), listed(closed)], statistics, ...change });

assert.equal(validateIdeaLog(body()).ok, true);
assert.equal(validateIdeaLog(body({ total: 0, open: 0, overdue: 0, ideas: [], statistics: null })).ok, true);
for (const [change, reason] of [
  [{ version: "v2" }, "IDEA_LOG_VERSION_UNSUPPORTED"], [{ overdue: 2 }, "IDEA_LOG_BODY_INVALID"], [{ total: 3 }, "STATISTICS_DO_NOT_COVER_THE_LOG"], [{ statistics: null }, "STATISTICS_DO_NOT_COVER_THE_LOG"],
  [{ ideas: [listed({ ...open, move: "0.1" })] }, "IDEA_RESULT_WITHOUT_OUTCOME"], [{ ideas: [listed({ ...closed, benchmark_end: null })] }, "IDEA_BENCHMARK_INVALID"],
  [{ ideas: [listed({ ...open, risks: "" })] }, "IDEA_TEXT_INVALID"], [{ ideas: [listed(closed, { overdue: true })] }, "IDEA_STATE_INVALID"], [{ ideas: [listed({ ...open, start_price: 100 })] }, "IDEA_NUMBER_INVALID"],
  [{ statistics: { ...statistics, by_end: [] } }, "STATISTICS_DO_NOT_ADD_UP"], [{ statistics: { ...statistics, right: 2 } }, "STATISTICS_INVALID"],
  [{ statistics: { ...statistics, average_against_benchmark: null } }, "STATISTICS_INVALID"],
]) assert.deepEqual(validateIdeaLog(body(change)), { ok: false, reason });
assert.equal(validateIdeaHistory({ version: "personal-idea-log-v1", revisions: [open, closed] }).ok, true);
assert.equal(validateIdeaHistory({ version: "personal-idea-log-v1", revisions: [closed] }).reason, "HISTORY_HAS_A_GAP");

// A saved idea survives the form unchanged.
const form = ideaFormOf(closed);
assert.deepEqual([form.start_price, form.end_price, form.acted, form.state], ["100", "110", "NO", "CLOSED"]);
const built = buildIdea(form, "2026-04-01");
assert.deepEqual([built.payload.end_price, built.payload.acted, built.payload.benchmark_end, built.payload.lesson], ["110", false, "5250", null]);
assert.equal("end_date" in buildIdea(ideaFormOf(open), "2026-02-01").payload, false);
// A result typed before the reader went back to "still running" is not sent.
assert.equal("end_price" in buildIdea({ ...form, state: "OPEN" }, "2026-04-01").payload, false);

const empty = buildIdea(EMPTY_IDEA_FORM, "2026-02-01").problems;
assert.deepEqual(Object.keys(empty).sort(), ["currency", "direction", "evidence", "expires_on", "instrument_name", "invalidation", "risks", "start_date", "start_price", "thesis"]);
const problem = (change, today = "2026-04-01") => Object.keys(buildIdea({ ...form, ...change }, today).problems ?? {});
assert.deepEqual(problem({ expires_on: "2026-01-05", end_date: "2026-01-05" }), ["expires_on"]);
assert.deepEqual(problem({ end_date: "2026-04-01" }), ["end_date"]);
assert.deepEqual(problem({}, "2026-03-30"), ["end_reason", "end_date"]);
assert.deepEqual(problem({ benchmark_name: "" }), ["benchmark_name"]);
assert.deepEqual(problem({ benchmark_start: "", benchmark_end: "" }), ["benchmark_start"]);
assert.deepEqual(problem({ end_price: "0" }), [], "a price can fall to zero");
assert.deepEqual(problem({ start_price: "1,000" }), ["start_price"]);

assert.deepEqual([wasRight(open), wasRight(closed), wasRight({ ...closed, move: "-0.01000000" }), wasRight({ ...closed, move: "0.00000000" })], [null, "RIGHT", "WRONG", "UNCHANGED"]);
assert.equal(ideaChange(open), "Written down");
assert.equal(ideaChange(closed, open), "Outcome added");
assert.equal(ideaChange({ ...closed, thesis: "x" }, open), "Outcome added. Changed expectation");
assert.equal(ideaChange(open, closed), "Opened again");
assert.equal(ideaChange({ ...closed, lesson: "x" }, closed), "Changed lesson");
assert.deepEqual(ideaNotes(listed(closed, { days_written_late: 4, changed_plan_fields: ["expires_on"] })), ["Written down 4 days after its start", "Changed later: end date"]);
assert.deepEqual(ideaNotes(listed(closed, { days_written_late: 90, entered_after_the_end: true })), ["Written down after it had ended"]);
assert.match(ideaRefusal("idea_changed_since_it_was_read"), /another window/);
assert.equal(ideaRefusal("something_new"), "something new");

// Every field the server names as part of the plan has its words.
const source = fs.readFileSync(path.join(__dirname, "..", "..", "src/trade_platform/personal_idea_log_v1.py"), "utf8");
for (const field of source.match(/PLAN_FIELDS[^(]*\(([^)]*)\)/s)[1].match(/[a-z_]+/g)) assert.ok(IDEA_WORDS[field], field);
console.log("PASS idea log: answers checked, form, wording");
