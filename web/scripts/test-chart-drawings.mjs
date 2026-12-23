import assert from "node:assert/strict";
import { drawingsUpTo, drawnPrice, MAX_DRAWINGS, parseDrawings, slotOf, trendLine } from "../app/lib/chart-drawings.ts";

const level = { id: "a", kind: "LEVEL", price: "100.5" };
const trend = { id: "b", kind: "TREND", from: { time: 10, price: "1" }, to: { time: 30, price: "2" } };
assert.deepEqual(parseDrawings(JSON.stringify([level, trend])), [level, trend]);
// What is not a line is left out; the rest stays.
for (const bad of [null, 5, {}, { ...level, price: "-1" }, { ...level, price: 100 }, { ...level, price: "0" }, { ...level, price: "1e5" }, { ...trend, to: trend.from }, { ...trend, from: { time: 1.5, price: "1" } }, { ...level, id: "" }])
  assert.deepEqual(parseDrawings(JSON.stringify([bad, level])), [level], JSON.stringify(bad));
for (const text of [null, "", "{", "{}", "5"]) assert.deepEqual(parseDrawings(text), []);
assert.equal(parseDrawings(JSON.stringify(Array.from({ length: 99 }, () => level))).length, MAX_DRAWINGS);

assert.deepEqual(trendLine("b", trend.to, trend.from), trend, "the order of the clicks does not matter");
assert.equal(trendLine("b", trend.to, { time: 30, price: "9" }), null);
assert.deepEqual([drawnPrice(108000.456, 2), drawnPrice(0.00012345, 8), drawnPrice(-1, 2), drawnPrice(0.001, 2), drawnPrice(null, 2), drawnPrice(NaN, 2)], ["108000.46", "0.00012345", null, null, null, null]);

const times = [100, 200, 300, 600];
assert.deepEqual([100, 300, 600].map((time) => slotOf(times, time, 100)), [0, 2, 3]);
assert.equal(slotOf(times, 250, 100), 1.5, "a point of a smaller timeframe lies inside its candle");
assert.equal(slotOf(times, 450, 100), 2.5, "between two slots, also across a longer gap");
assert.deepEqual([slotOf(times, 0, 100), slotOf(times, 800, 100)], [-1, 5], "outside the loaded candles the width continues");
assert.deepEqual([slotOf(times, 250, null), slotOf(times, 200, null), slotOf([], 1, 100)], [null, 1, null]);

assert.deepEqual(drawingsUpTo([level, trend], null), [level, trend]);
assert.deepEqual(drawingsUpTo([level, trend], 29), [level], "a replay does not give a later point away");
assert.deepEqual(drawingsUpTo([level, trend], 30), [level, trend]);
console.log("chart drawings: ok");
