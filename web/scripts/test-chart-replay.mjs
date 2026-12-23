import assert from "node:assert/strict";
import { replayStart, replayStep, upTo } from "../app/lib/chart-replay.ts";

assert.equal(replayStart(100, null), 50);
assert.equal(replayStart(100, 30), 30);
assert.equal(replayStart(100, 99), 98, "the last candle leaves nothing to reveal");
assert.equal(replayStart(1, null), 0);
assert.equal(replayStep(5, 1, 10), 6);
assert.equal(replayStep(9, 1, 10), 9);
assert.equal(replayStep(0, -1, 10), 0);
const items = [1, 2, 2, 5].map((time) => ({ time }));
assert.deepEqual(upTo(items, null), items);
assert.deepEqual(upTo(items, 0), []);
for (const cutoff of [1, 2, 3, 4, 5, 6]) assert.deepEqual(upTo(items, cutoff), items.filter((item) => item.time <= cutoff), "nothing later than the cutoff");
console.log("chart replay: ok");
