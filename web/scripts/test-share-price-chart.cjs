/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the price chart answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { noChartText, splitText, validateSharePriceChart } = require(path.join(__dirname, "..", "app/lib/share-price-chart.ts"));

const good = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "e2e/support/fixtures/share-price-chart.json"), "utf8"));
const reason = (change, id = good.instrument_id) => { const result = validateSharePriceChart({ ...good, ...change }, id); return result.ok ? "ok" : result.reason; };
const bar = (change) => ({ bars: [{ ...good.bars[0], ...change }, ...good.bars.slice(1)] });
const none = { state: "UNAVAILABLE", reason: "SHARE_PRICES_NOT_CONNECTED", bars: [], ranges: [] };

assert.equal(reason({}), "ok");
assert.equal(reason(none), "ok");
for (const [change, expected] of [
  [{ version: "share-price-chart-v2" }, "PRICE_CHART_VERSION_UNSUPPORTED"], [{ bars: null }, "PRICE_CHART_BODY_INVALID"], [{ currency: null }, "PRICE_CHART_BODY_INVALID"],
  [{ ...none, reason: null }, "PRICE_CHART_WITHOUT_A_REASON"], [{ ...none, bars: good.bars }, "PRICE_CHART_WITHOUT_A_REASON"],
  [bar({ close: 1 }), "PRICE_BAR_INVALID"], [bar({ close: "9999" }), "PRICE_BAR_INVALID"], [bar({ low: "0" }), "PRICE_BAR_INVALID"], [bar({ volume: "-1" }), "PRICE_BAR_INVALID"],
  [bar({ day: good.bars[1].day }), "PRICE_BAR_INVALID"], [{ ranges: [] }, "PRICE_RANGE_INVALID"], [{ ranges: good.ranges.slice(0, 1) }, "PRICE_RANGE_INVALID"],
  [{ ranges: [{ ...good.ranges[0], start: "2020-01-01" }, good.ranges.at(-1)] }, "PRICE_RANGE_INVALID"], [{ missing: [good.bars[3].day] }, "PRICE_CHART_BODY_INVALID"],
]) assert.equal(reason(change), expected, JSON.stringify(change).slice(0, 90));
assert.equal(reason({}, "US:XNAS:OTHER"), "PRICES_OF_ANOTHER_INSTRUMENT");
assert.deepEqual(["2", "0.1", "0.33333333", "1.5", "1"].map(splitText), ["2 for 1", "1 for 10", "1 for 3", "1.5 for 1", "1 for 1"]);
assert.match(noChartText("SHARE_PRICES_NOT_CONNECTED"), /my_terminal/);
console.log("share price chart: ok");
