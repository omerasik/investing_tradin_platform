/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the answer about later trades, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

for (const extension of [".tsx", ".ts"]) require.extensions[extension] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText, file);

const { closedSetups, validateStrategyWatch, watchWords } = require(path.join(__dirname, "..", "app/lib/strategy-watch.ts"));
const row = (behind, change = {}) => ({ trade_id: "t", closed_on: "2026-12-24", instrument: "X", result_percent: "-1.00000000", behind_percent: behind, ...change });
const body = (change = {}) => ({ version: "strategy-watch-v1", authority: "RESEARCH_ONLY", setup: "S", saved_on: "2026-12-01", expected: { trades: 40, average_percent: "0.50000000", check_part_alone: true },
  watch: 40, limit_percent: "9.00000000", false_alarms_percent: "5.00", trades: [row("9.00000000"), row("8.5")], alarm_after: null, as_far_behind_percent: "6.5", noticed_percent: "30", noticed_after: 12,
  left_out: { before_the_test: 0, open: 1, after_the_watch: 0 }, notes: [], limitations: ["One."], ...change });
const reason = (value) => { const result = validateStrategyWatch(value); return result.ok ? "ok" : result.reason; };

for (const change of [{}, { trades: [], as_far_behind_percent: null }, { trades: [row("9"), row("9.00000001"), row("-3")], alarm_after: 2 }, { noticed_percent: null, noticed_after: null },
  { expected: { trades: 40, average_percent: "-0.1", check_part_alone: false } }]) assert.equal(reason(body(change)), "ok");
for (const [change, expected] of [
  [{ version: "strategy-watch-v2" }, "WATCH_VERSION_UNSUPPORTED"], [{ authority: "PAPER" }, "WATCH_VERSION_UNSUPPORTED"], [{ trades: null }, "WATCH_BODY_INVALID"], [{ left_out: null }, "WATCH_BODY_INVALID"],
  [{ limit_percent: 9 }, "WATCH_FIELD_INVALID"], [{ false_alarms_percent: "101" }, "WATCH_FIELD_INVALID"], [{ noticed_percent: "-1" }, "WATCH_FIELD_INVALID"], [{ left_out: { before_the_test: 0, open: -1, after_the_watch: 0 } }, "WATCH_FIELD_INVALID"],
  [{ trades: [row("x")] }, "WATCH_TRADE_INVALID"], [{ trades: [row("1", { instrument: null })] }, "WATCH_TRADE_INVALID"],
  [{ trades: [row("9.1")] }, "WATCH_CONTRADICTS_ITSELF"], [{ alarm_after: 1 }, "WATCH_CONTRADICTS_ITSELF"], [{ trades: [row("9.1"), row("9.2")], alarm_after: 2 }, "WATCH_CONTRADICTS_ITSELF"],
  [{ watch: 1 }, "WATCH_CONTRADICTS_ITSELF"], [{ as_far_behind_percent: null }, "WATCH_CONTRADICTS_ITSELF"], [{ trades: [] }, "WATCH_CONTRADICTS_ITSELF"], [{ limit_percent: "-1", trades: [row("-2")] }, "WATCH_CONTRADICTS_ITSELF"],
  [{ limitations: [] }, "WATCH_LIMITATIONS_MISSING"],
]) assert.equal(reason(body(change)), expected, JSON.stringify(change));
assert.equal(reason(null), "WATCH_VERSION_UNSUPPORTED");

const title = (change) => watchWords(body(change)).title;
assert.deepEqual([title(), title({ trades: [] }), title({ watch: 2 }), title({ trades: [row("10")], alarm_after: 1, watch: 1 })],
  ["Nothing unusual so far", "No trades to compare yet", "The watch is over without an alarm", "Stop and check this strategy"]);
assert.equal(watchWords(body({ alarm_after: 1 })).tone, "negative");
const lost = { expected: { trades: 40, average_percent: "0.00000000", check_part_alone: true } };
assert.equal(title(lost), "The test itself earned nothing");
assert.equal(title({ ...lost, alarm_after: 1 }), "Stop and check this strategy");
const group = (name) => ({ name });
assert.deepEqual(closedSetups({ statistics: [{ by_setup: [group("b"), group(null)] }, { by_setup: [group("a"), group("b")] }] }), ["a", "b"]);
console.log("strategy watch: ok");
