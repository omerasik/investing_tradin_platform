import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  INDICATOR_OPTIONS, INDICATOR_QUERY_KEYS, indicatorReason, indicatorTitle, lineReasonAt, parseIndicatorSelection, segmentLeavesPoint, validateChartIndicators,
} from "../app/lib/chart-indicators.ts";

// ---- the selection: nothing by default, complete and bounded parameters or nothing ----------------------
const none = parseIndicatorSelection(undefined);
assert.deepEqual([none.specs, none.selected, none.query, none.notices], [[], [], [], []]);
assert.deepEqual([none.fields.rsi_n, none.fields.macd_fast, none.fields.macd_slow, none.fields.macd_signal, none.fields.bb_n, none.fields.bb_k], ["14", "12", "26", "9", "20", "2"]);
const all = parseIndicatorSelection({
  ind: ["macd", "sma", "ema", "bollinger", "vwap", "rsi", "atr"], sma_n: "20", ema_n: "50", bb_n: "20", bb_k: "2.50", rsi_n: "14",
  macd_fast: "12", macd_slow: "26", macd_signal: "9", atr_n: "14",
});
assert.deepEqual(all.specs, ["sma:20", "ema:50", "bollinger:20,2.5", "vwap", "rsi:14", "macd:12,26,9", "atr:14"]);
assert.deepEqual(all.notices, []);
// The address round-trips, and it holds no key the form would also send as a hidden field.
const again = {};
for (const [name, value] of all.query) again[name] = name in again ? [again[name], value].flat() : value;
assert.deepEqual(parseIndicatorSelection(again).specs, all.specs);
assert.ok(all.query.every(([name]) => INDICATOR_QUERY_KEYS.has(name)));
assert.deepEqual(parseIndicatorSelection({ sma_n: "20" }).specs, [], "a period without a tick calculates nothing");
for (const raw of [
  { ind: "sma" }, { ind: "sma", sma_n: "1" }, { ind: "sma", sma_n: "201" }, { ind: "sma", sma_n: "2.5" }, { ind: "sma", sma_n: "-5" }, { ind: "sma", sma_n: "1e1" },
  { ind: "macd", macd_fast: "26", macd_slow: "12", macd_signal: "9" }, { ind: "macd", macd_fast: "12", macd_slow: "26" },
  { ind: "bollinger", bb_n: "20", bb_k: "0" }, { ind: "bollinger", bb_n: "20", bb_k: "10.01" }, { ind: "bollinger", bb_n: "20", bb_k: "1.234" }, { ind: "score" },
]) {
  const parsed = parseIndicatorSelection(raw);
  assert.deepEqual([parsed.specs.length, parsed.notices.length], [0, 1], JSON.stringify(raw));
}

// ---- the contract, on real builder output ------------------------------------------------------------------
const fixture = JSON.parse(readFileSync(new URL("../e2e/support/fixtures/chart-indicators.json", import.meta.url), "utf8"));
const page = () => structuredClone(fixture["1h"].indicators);
const expected = {
  manifestHash: "e".repeat(64), timeframe: "1h", openAt: fixture["1h"].candles.candles.map((c) => c.open_at), specs: page().indicators.map((item) => item.key),
};
for (const timeframe of ["1h", "1d"]) {
  const openAt = fixture[timeframe].candles.candles.map((c) => c.open_at);
  assert.equal(validateChartIndicators(fixture[timeframe].indicators, { ...expected, timeframe, openAt }).ok, true, timeframe);
}
const refused = {
  INDICATORS_BODY_NOT_AN_OBJECT: () => [],
  INDICATORS_VERSION_UNSUPPORTED: (b) => { b.indicator_version = "technical-indicators-v2"; },
  INDICATORS_FIELDS_UNEXPECTED: (b) => { b.score = "1"; },
  INDICATORS_SOURCE_DIFFERS_FROM_CHART: (b) => { b.series.manifest_hash = "f".repeat(64); },
  INDICATORS_CALCULATION_IDENTITY_INVALID: (b) => { b.calculation.candles_sha256 = "abc"; },
  INDICATORS_NOTES_MISSING: (b) => { b.limitations = null; },
  INDICATORS_CANDLES_DIFFER_FROM_CHART: (b) => { b.open_at.reverse(); },
  INDICATORS_STATE_INVALID: (b) => { b.indicators[0].state = "UNAVAILABLE"; },
  INDICATORS_DIFFER_FROM_REQUEST: (b) => { b.indicators[0].parameters.period = "21"; },
  INDICATOR_LINE_INVALID: (b) => { b.indicators[3].lines.pop(); },
  INDICATOR_LINE_LENGTH_DIFFERS_FROM_CANDLES: (b) => { b.indicators[0].lines[0].values.pop(); },
  INDICATOR_VALUE_NOT_A_DECIMAL: (b) => { b.indicators[0].lines[0].values[60] = 101.5; },
  INDICATOR_RANGE_INVALID: (b) => { b.indicators[0].lines[0].unavailable[0].reason = ""; },
  INDICATOR_RANGE_DOES_NOT_MATCH_CANDLES: (b) => { b.indicators[0].lines[0].unavailable[0].candles = 18; },
  INDICATOR_RANGE_COVERS_A_VALUE: (b) => { b.indicators[0].lines[0].values[5] = "0"; },
  INDICATOR_VALUE_MISSING_WITHOUT_A_REASON: (b) => { b.indicators[0].lines[0].values[146] = null; },
};
for (const [reason, change] of Object.entries(refused)) {
  const body = page();
  const replaced = change(body);
  assert.deepEqual(validateChartIndicators(replaced ?? body, expected), { ok: false, reason });
}
assert.equal(validateChartIndicators(page(), { ...expected, specs: [...expected.specs].reverse() }).ok, false);
const signal = page();
signal.indicators[0].signal = "BUY";
assert.equal(validateChartIndicators(signal, expected).ok, false, "no signal can ride along on an indicator");

// ---- a line is never drawn through a missing value or a missing candle --------------------------------------
const hours = ["00", "01", "02", "03", "06", "07"].map((hour) => `2026-05-01T${hour}:00:00Z`);
assert.deepEqual(segmentLeavesPoint([null, "1", "2", "3", "4", "5"], hours, 3600), [false, true, true, false, true, true]);
assert.deepEqual(segmentLeavesPoint(["1", null, "2", "3", null, null], hours, 3600), [false, false, true, false, false, true]);

// ---- presentation -----------------------------------------------------------------------------------------
const macd = page().indicators.find((item) => item.kind === "macd");
assert.equal(indicatorTitle(macd), "MACD 12, 26, 9");
assert.equal(indicatorTitle({ kind: "vwap", parameters: {} }), "VWAP");
assert.match(lineReasonAt(macd.lines[1], expected.openAt[0]), /Warming up: not enough candles yet/);
assert.match(lineReasonAt(macd.lines[1], expected.openAt[80]), /after a missing candle/);
assert.equal(lineReasonAt(macd.lines[1], expected.openAt[60]), null);
assert.equal(indicatorReason("SOMETHING_NEW"), "Unavailable (SOMETHING_NEW)");
assert.ok(INDICATOR_OPTIONS.every((option) => !/buy|sell|signal to|score/i.test(option.full)));

console.log("Chart indicators (selection, contract, unavailable reasons): ok");
