import assert from "node:assert/strict";

import { formatRatio } from "../app/lib/format-decimal.ts";
import {
  heatBin, parsePerformanceQuery, performanceBackendQuery, plotNumber, reasonText, rollingSeries, validatePerformanceView,
} from "../app/lib/performance-analytics.ts";

const M = "\u2212";

// ---- the viewer's assumptions have no defaults and are never partially applied ----------------------
assert.deepEqual(parsePerformanceQuery({}), { assumptions: null, notices: [] });
assert.deepEqual(parsePerformanceQuery({ pa_window: "30", pa_ppy: "365", pa_rf: "0.0001" }).assumptions, { window: 30, periodsPerYear: 365, riskFree: "0.0001" });
assert.deepEqual(parsePerformanceQuery({ pa_window: "30", pa_ppy: "365", pa_rf: "0" }).assumptions, { window: 30, periodsPerYear: 365, riskFree: "0" });
for (const raw of [
  { pa_window: "30" }, { pa_window: "30", pa_ppy: "365" },
  { pa_window: "1", pa_ppy: "365", pa_rf: "0" }, { pa_window: "1001", pa_ppy: "365", pa_rf: "0" }, { pa_window: "abc", pa_ppy: "365", pa_rf: "0" },
  { pa_window: "30", pa_ppy: "7", pa_rf: "0" }, { pa_window: "30", pa_ppy: "365", pa_rf: "1" }, { pa_window: "30", pa_ppy: "365", pa_rf: "0.1234567890123456789" },
  { pa_window: "30", pa_ppy: "365", pa_rf: "-0.1" }, { pa_window: "30", pa_ppy: "365", pa_rf: "1e-3" }, { pa_window: "30", pa_ppy: "365", pa_rf: "0," },
]) {
  const { assumptions, notices } = parsePerformanceQuery(raw);
  assert.equal(assumptions, null, JSON.stringify(raw));
  assert.equal(notices.length, 1, JSON.stringify(raw));
}
assert.equal(performanceBackendQuery(null), "");
assert.equal(
  performanceBackendQuery({ window: 30, periodsPerYear: 365, riskFree: "0.0001" }),
  "window_length=30&periods_per_year=365&risk_free_per_period=0.0001",
);

// ---- formatting: exact decimals, a real minus sign, never zero for a missing value --------------------
assert.equal(formatRatio("1.2345"), "1.23");
assert.equal(formatRatio("-1.2355"), `${M}1.24`);
assert.equal(formatRatio("-0.001"), "0.00");
assert.equal(formatRatio("0"), "0.00");
for (const bad of [null, undefined, "", "abc", "1e3", "NaN"]) assert.equal(formatRatio(bad), null, String(bad));

// ---- plotting helpers never turn a missing value into zero -------------------------------------------
assert.equal(plotNumber("0.5"), 0.5);
assert.equal(plotNumber("-2"), -2);
for (const bad of [null, undefined, "", "NaN", "1e3", "abc"]) assert.equal(plotNumber(bad), null, String(bad));
assert.equal(heatBin(null), null);
assert.deepEqual(["0.005", "0.02", "-0.04", "0.08", "-0.5"].map(heatBin), [0, 1, 2, 3, 4]);

// ---- rolling series: the server's text and reason per window, nothing derived ---------------------------
const windows = [
  { end_index: 4, end_bar_index: 5, start_date: "2026-01-01", end_date: "2026-01-05", complete: true, metrics: { sharpe: "1.5", sortino: null }, reasons: { sortino: "NO_DOWNSIDE" } },
  { end_index: 5, end_bar_index: 6, start_date: "2026-01-02", end_date: "2026-01-06", complete: true, metrics: { sharpe: null }, reasons: { sharpe: "ARITHMETIC_INVALID" } },
];
const series = rollingSeries(windows, "sharpe");
assert.deepEqual(series.map((p) => [p.endBar, p.date, p.value, p.reason]), [[5, "2026-01-05", "1.5", null], [6, "2026-01-06", null, "ARITHMETIC_INVALID"]]);
assert.equal(series[0].time, Date.parse("2026-01-05T00:00:00Z") / 1000);
assert.equal(rollingSeries(windows, "sortino")[0].value, null, "an absent or unavailable metric is null, never 0");
assert.equal(rollingSeries(windows, "beta")[0].value, null, "a metric the window does not carry is null");

// ---- the contract is validated; a body that breaks it is refused ---------------------------------------
const good = () => ({
  schema_version: "performance-analytics-view-v1", state: "AVAILABLE", drawdown: { state: "AVAILABLE" },
  rolling: { state: "UNAVAILABLE" }, calendar: { state: "UNAVAILABLE" }, benchmark: { state: "UNAVAILABLE", exposed_metrics: [] },
  time_mapping: {}, evidence: {}, definitions: {}, assumptions: [], limitations: [],
});
assert.equal(validatePerformanceView(good()).ok, true);
for (const [name, mutate] of Object.entries({
  "not an object": () => null, "wrong schema": (b) => ({ ...b, schema_version: "v2" }), "bad state": (b) => ({ ...b, state: "READY" }),
  "missing drawdown": (b) => ({ ...b, drawdown: undefined }), "bad section state": (b) => ({ ...b, rolling: { state: "OK" } }),
  "missing notes": (b) => ({ ...b, assumptions: undefined }),
  "benchmark metrics without evidence": (b) => ({ ...b, benchmark: { state: "UNAVAILABLE", exposed_metrics: ["beta"] } }),
  "rolling without windows": (b) => ({ ...b, rolling: { state: "AVAILABLE" } }),
  "calendar without heatmap": (b) => ({ ...b, calendar: { state: "AVAILABLE" } }),
})) {
  const result = validatePerformanceView(name === "not an object" ? null : mutate(good()));
  assert.equal(result.ok, false, name);
}

// ---- an AVAILABLE benchmark must carry its whole evidence; a partial one is refused -----------------------
const benchmarkOk = () => ({
  state: "AVAILABLE", exposed_metrics: ["beta"], association: { benchmark_label: "B" }, verification: { aligned_periods: 2 },
  metrics: { beta: { value: "1.0", unit: "ratio", reason: null } },
  chart: { basis: "GROWTH_OF_1_AT_FIRST_BAR", quantum: "0.000000000001", points: [
    { bar_index: 0, time: "2026-01-01T00:00:00Z", strategy: "1.000000000000", benchmark: "1.000000000000" },
    { bar_index: 1, time: "2026-01-02T00:00:00Z", strategy: "1.010000000000", benchmark: "0.990000000000" }] },
});
assert.equal(validatePerformanceView({ ...good(), benchmark: benchmarkOk() }).ok, true);
for (const [name, bad] of Object.entries({
  "no chart": { ...benchmarkOk(), chart: undefined },
  "one point": { ...benchmarkOk(), chart: { points: [benchmarkOk().chart.points[0]] } },
  "non-decimal point": { ...benchmarkOk(), chart: { points: [benchmarkOk().chart.points[0], { ...benchmarkOk().chart.points[1], benchmark: "NaN" }] } },
  "exposed metric missing": { ...benchmarkOk(), exposed_metrics: ["beta", "alpha_annualized"] },
  "no association": { ...benchmarkOk(), association: undefined },
})) {
  assert.equal(validatePerformanceView({ ...good(), benchmark: bad }).ok, false, name);
}
assert.equal(reasonText("BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT"), "The benchmark's bar times do not match the experiment's bars exactly");
assert.equal(reasonText("BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY"),
  "Needs a verified daily time mapping: Bars are not proven to be a gap-free daily grid");

// ---- reason codes read as words; unknown codes stay visible ----------------------------------------------
assert.equal(reasonText("PERIOD_STARTS_BEFORE_COVERAGE"), "Starts before the evidence begins");
assert.equal(reasonText("ASSUMPTIONS_NOT_SUPPLIED:window_length,periods_per_year"), "Not chosen yet: window length, periods per year");
assert.equal(reasonText("TIME_MAPPING_UNAVAILABLE:NO_SEALED_DATASET_BAR_TIMES_FOR_THIS_EXPERIMENT"), "The sealed dataset's bar times are not recorded for this experiment");
assert.equal(reasonText("SOME_NEW_CODE"), "some new code");
assert.equal(reasonText(null), "");

console.log("performance analytics contract: ok");
