/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the price board answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { largestMoves, validateSharePriceBoard } = require(path.join(__dirname, "..", "app/lib/share-price-board.ts"));

const good = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "e2e/support/fixtures/share-price-board.json"), "utf8"));
const reason = (change) => { const result = validateSharePriceBoard({ ...good, ...change }); return result.ok ? "ok" : result.reason; };
const row = (change) => ({ rows: [{ ...good.rows[0], ...change }, ...good.rows.slice(1)] });
const none = { state: "UNAVAILABLE", reason: "SHARE_PRICES_NOT_CONNECTED", rows: [] };

assert.equal(reason({}), "ok");
assert.equal(reason(none), "ok");
for (const [change, expected] of [
  [{ version: "x" }, "PRICE_BOARD_VERSION_UNSUPPORTED"], [{ rows: null }, "PRICE_BOARD_BODY_INVALID"], [{ rows: [] }, "PRICE_BOARD_BODY_INVALID"], [{ provider: null }, "PRICE_BOARD_BODY_INVALID"],
  [{ ...none, reason: null }, "PRICE_BOARD_WITHOUT_A_REASON"], [{ ...none, rows: good.rows }, "PRICE_BOARD_WITHOUT_A_REASON"],
  [row({ close: 5 }), "PRICE_ROW_INVALID"], [row({ close: "0" }), "PRICE_ROW_INVALID"], [row({ day_change: "much" }), "PRICE_ROW_INVALID"], [row({ trend: ["1"] }), "PRICE_ROW_INVALID"], [row({ trend: [] }), "PRICE_ROW_INVALID"],
  [row({ instrument_id: good.rows[1].instrument_id }), "PRICE_ROW_TWICE"], [{ newest: "2030-01-01" }, "PRICE_BOARD_DAY_INVALID"],
]) assert.equal(reason(change), expected, JSON.stringify(change).slice(0, 90));
const move = (symbol, day_change) => ({ symbol, day_change });
assert.deepEqual(largestMoves([move("C", null), move("B", "0.01"), move("A", null), move("D", "-0.05"), move("E", "-0.01")]).map((r) => r.symbol), ["D", "B", "E", "A", "C"]);
console.log("share price board: ok");
