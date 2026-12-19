import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  contractProblem, heatStep, missingCount, orderedMetricNames, parsePerformanceQuery, performanceBackendQuery,
  performanceHref, reasonText, rollingPoints,
} from "../app/lib/performance-analytics.ts";

const ID = "00000000-0000-0000-0000-000000000001";
const fixture = (name) => JSON.parse(readFileSync(new URL(`../e2e/support/fixtures/trade-explorer.performance${name}.json`, import.meta.url), "utf8"));

// ---- assumptions are never defaulted ------------------------------------------------------------
{
  const { query, notices } = parsePerformanceQuery({});
  assert.deepEqual(query, { window_length: "", valuation_frequency: "", periods_per_year: "", risk_free_per_period: "", metric: "" });
  assert.deepEqual(notices, []);
  assert.equal(performanceBackendQuery(query), "", "no assumption is sent unless the operator supplied it");
  assert.equal(performanceHref(ID), `/backtests/${ID}/performance`);
}
{
  const { query, notices } = parsePerformanceQuery({
    window_length: "20", valuation_frequency: "DAILY", periods_per_year: "252", risk_free_per_period: "0.0001", metric: "sharpe",
  });
  assert.equal(notices.length, 0);
  assert.equal(performanceBackendQuery(query), "window_length=20&valuation_frequency=DAILY&periods_per_year=252&risk_free_per_period=0.0001");
  assert.equal(performanceHref(ID, query), `/backtests/${ID}/performance?window_length=20&valuation_frequency=DAILY&periods_per_year=252&risk_free_per_period=0.0001&metric=sharpe`);
}
for (const [raw, fragment] of [
  [{ window_length: "1" }, "Window length"], [{ window_length: "abc" }, "Window length"], [{ window_length: "100001" }, "Window length"],
  [{ valuation_frequency: "HOURLY" }, "Valuation frequency"], [{ periods_per_year: "0" }, "Periods per year"],
  [{ periods_per_year: "367" }, "Periods per year"], [{ risk_free_per_period: "-0.1" }, "Risk-free"],
  [{ risk_free_per_period: "1e-4" }, "Risk-free"], [{ risk_free_per_period: "0.1;x" }, "Risk-free"], [{ metric: "a b" }, "Metric"],
]) {
  const { query, notices } = parsePerformanceQuery(raw);
  assert.equal(notices.length, 1, JSON.stringify(raw));
  assert.ok(notices[0].includes(fragment), notices[0]);
  assert.equal(Object.values(query).join(""), "", "an invalid value is dropped, never repaired or defaulted");
}

// ---- contract guard -------------------------------------------------------------------------------
{
  const base = fixture("");
  assert.equal(contractProblem(base), null);
  assert.ok(contractProblem({ ...base, state: "GREAT" }));
  assert.ok(contractProblem({ ...base, drawdown: { state: "FINE" } }));
  assert.equal(contractProblem({ ...base, state: "UNAVAILABLE", reason: "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT", drawdown: {}, rolling: {}, calendar: {}, benchmark: {} }), null);
}

// ---- production-shaped fixtures: what the backend emits today ------------------------------------------
{
  const view = fixture("");
  assert.equal(view.state, "PARTIAL");
  assert.equal(view.axis, "BAR_INDEX");
  assert.equal(view.drawdown.state, "COMPLETE");
  assert.equal(view.rolling.state, "NOT_CONFIGURED");
  assert.equal(view.calendar.state, "UNAVAILABLE");
  assert.equal(view.benchmark.state, "UNAVAILABLE");
  assert.ok(!JSON.stringify(view.drawdown.episodes).includes("_date"), "no date is shown without a verified timeline");
  assert.ok(reasonText(view.calendar.reason).includes("No dates are guessed"));
  assert.equal(reasonText("SOMETHING_NEW"), "something new", "an unknown code is shown as written, never hidden");
}

// ---- rolling series ---------------------------------------------------------------------------------------
{
  const view = fixture(".rolling");
  const names = orderedMetricNames(view.rolling.metric_names);
  assert.deepEqual(names.slice(0, 5), ["total_return", "annualized_volatility", "sharpe", "sortino", "max_drawdown"]);
  const { points, undrawable } = rollingPoints(view.rolling.windows, "sharpe");
  assert.equal(points.length, view.rolling.window_count);
  assert.equal(undrawable, 0);
  for (const [index, point] of points.entries()) {
    assert.equal(point.index, view.rolling.windows[index].end_bar_index);
    assert.equal(point.exact, view.rolling.windows[index].metrics.sharpe.value, "the exact text is carried through");
  }
  // annualized return is unavailable below a year: the gap stays, with its reason, and is never drawn as zero
  const annual = rollingPoints(view.rolling.windows, "annualized_return");
  assert.equal(missingCount(annual.points), annual.points.length);
  assert.ok(annual.points.every((p) => p.value === null && p.reason === "WINDOW_BELOW_ONE_YEAR"));
  // a missing period makes the whole window a gap
  const gap = rollingPoints([{ start_bar_index: 1, end_bar_index: 5, complete: false, metrics: { sharpe: { value: null, reason: "MISSING_PORTFOLIO_PERIOD_IN_WINDOW" } } }], "sharpe");
  assert.deepEqual(gap.points[0], { index: 5, time: null, value: null, exact: null, reason: "MISSING_PORTFOLIO_PERIOD_IN_WINDOW" });
  const odd = rollingPoints([{ start_bar_index: 1, end_bar_index: 5, complete: true, metrics: { sharpe: { value: "1e3", reason: null } } }], "sharpe");
  assert.equal(odd.undrawable, 1);
  assert.equal(odd.points[0].value, null);
}

// ---- heat map shading ---------------------------------------------------------------------------------
{
  assert.deepEqual(heatStep(null), { sign: null, step: 0 });
  assert.deepEqual(heatStep("0"), { sign: "zero", step: 0 });
  assert.deepEqual(heatStep("0.001"), { sign: "positive", step: 1 });
  assert.deepEqual(heatStep("-0.026"), { sign: "negative", step: 2 });
  assert.deepEqual(heatStep("-0.9"), { sign: "negative", step: 4 });
  assert.deepEqual(heatStep("not a number"), { sign: null, step: 0 });
}

// ---- the verified-calendar contract fixture ----------------------------------------------------------------
{
  const view = fixture(".verified");
  assert.equal(view.axis, "CALENDAR_DATE");
  assert.equal(view.calendar.state, "PARTIAL");
  assert.equal(view.benchmark.state, "COMPLETE");
  assert.ok(view.calendar.heatmap[0].cells.length === 12);
  assert.ok(view.calendar.monthly.every((b) => ["COMPLETE", "PARTIAL", "UNAVAILABLE"].includes(b.status)));
  const names = new Set(view.definitions.map((d) => d.name));
  for (const name of view.rolling.metric_names) assert.ok(names.has(name), `${name} is defined`);
  for (const name of Object.keys(view.benchmark.metrics)) assert.ok(names.has(name), `${name} is defined`);
}
console.log("performance analytics contract: ok");
