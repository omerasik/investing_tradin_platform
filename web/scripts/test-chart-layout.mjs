import assert from "node:assert/strict";
import { freeTimeframe, layoutHref, MAX_PANELS, parseLayout, replacePanel } from "../app/lib/chart-layout.ts";

const a = "a".repeat(64); const b = "b".repeat(64);
assert.deepEqual(parseLayout(undefined), { panels: [], dropped: 0 });
assert.deepEqual(parseLayout(`${a}.1h`), { panels: [{ series: a, timeframe: "1h" }], dropped: 0 });
assert.deepEqual(parseLayout([`${a}.1h`, `${b}.1d`, `${a}.1h`, `${a}.2h`, "x", `${a}.1h&end=1`]).panels, [{ series: a, timeframe: "1h" }, { series: b, timeframe: "1d" }]);
assert.equal(parseLayout([`${a}.1h`, `${a}.1h`, "x"]).dropped, 2);
const many = [a, b].flatMap((series) => ["1m", "1h", "4h"].map((timeframe) => `${series}.${timeframe}`));
assert.equal(parseLayout(many).panels.length, MAX_PANELS); assert.equal(parseLayout(many).dropped, 2);

const panels = [{ series: a, timeframe: "1h" }, { series: b, timeframe: "1d" }];
assert.deepEqual(parseLayout(new URLSearchParams(layoutHref(panels).split("?")[1]).getAll("c")).panels, panels, "an address gives its own charts back");
assert.equal(layoutHref([panels[0], panels[0]]), `/chart/compare?c=${a}.1h`);
assert.equal(layoutHref([]), "/chart/compare");

assert.equal(freeTimeframe(b, ["1h", "1d"], panels, "1h"), "1h");
assert.equal(freeTimeframe(a, ["1h", "4h", "1d"], panels, "1h"), "1d", "the longest free one when the preferred one is shown");
assert.equal(freeTimeframe(a, ["1h"], panels, "1h"), null);
assert.equal(freeTimeframe(a, [], [], "1h"), null, "a series without a bar length has no candles to place here");
assert.deepEqual(replacePanel(panels, 0, { series: a, timeframe: "4h" }), [{ series: a, timeframe: "4h" }, panels[1]]);
assert.deepEqual(replacePanel(panels, 0, panels[1]), [panels[1], panels[0]], "a chart that is there already changes places");
assert.deepEqual(replacePanel(panels, 1, panels[1]), panels);
console.log("chart layout: ok");
