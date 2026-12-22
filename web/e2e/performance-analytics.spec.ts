import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import {
  EXPLORER_EXPERIMENT, EXPLORER_EXPERIMENT_BENCHMARK, EXPLORER_EXPERIMENT_BENCHMARK_MISALIGNED, EXPLORER_EXPERIMENT_NO_LEDGER, EXPLORER_EXPERIMENT_NO_TIMES, startStubApi, type StubApi,
} from "./support/review-stub-api";

// Performance Analytics inside the Trade Explorer against the stub of the protected API. The fixtures are real
// build_performance_view_v1 output (drawdown_analytics_v1, rolling_analytics_v1, calendar_analytics_v1), so the
// browser exercises the real contract and every displayed number is compared with the server's exact text.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const FIXTURE = JSON.parse(readFileSync(join(__dirname, "support", "fixtures", "trade-explorer.performance.json"), "utf8"));
const WITH = FIXTURE["30-365-0.0001"];
const PAGE = `/backtests/${EXPLORER_EXPERIMENT}/trades`;
const BASE = `${PAGE}?view=time`;
const RUN = "pa_window=30&pa_ppy=365&pa_rf=0.0001";
const SCREENSHOTS = "test-results/performance-analytics-screens";

let stub: StubApi;
test.beforeAll(async () => {
  stub = await startStubApi();
  mkdirSync(SCREENSHOTS, { recursive: true });
});
test.afterAll(async () => {
  await stub.close();
});
test.beforeEach(() => {
  stub.setMode("populated");
  stub.setChartMatches(true);
});

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
}

test("drawdown episodes, status and reconciliation with the equity view and the server's exact text", async ({ page }) => {
  await signIn(page);
  await page.goto(BASE);
  const workspace = page.getByTestId("performance-workspace");
  await expect(workspace).toBeVisible();
  await expect(page.getByText("No calendar dates for this backtest")).toHaveCount(0);
  await expect(page.getByTestId("rolling-reason")).toBeVisible();   // no assumptions were chosen
  await expect(page.getByTestId("benchmark-reason")).toBeVisible();
  // one row per C6 episode, exact depth text taken from the server
  const rows = page.getByTestId("episode-row");
  await expect(rows).toHaveCount(WITH.drawdown.episodes.length);
  const first = WITH.drawdown.episodes[0];
  await expect(rows.first().locator("[data-exact]").first()).toHaveAttribute("data-exact", first.depth);
  await expect(rows.first().locator("time").first()).toHaveAttribute("datetime", `${first.peak_date}T00:00:00Z`);
  expect(first.recovered).toBe(false);
  await expect(rows.first()).toContainText("Not yet");
  await expect(rows.first()).toContainText(`at least ${first.periods_underwater}`);
  // the performance max drawdown reconciles to the equity panel's within the reconciliation tolerance
  const performance = await page.getByTestId("drawdown-summary").locator("[data-exact]").first().getAttribute("data-exact");
  expect(performance).toBe(WITH.drawdown.summary.max_drawdown);
  await page.goto(PAGE);
  const equity = await page.getByTestId("equity-summary").locator("dl > div", { hasText: "Largest fall from a peak" }).locator("[data-exact]").getAttribute("data-exact");
  expect(Math.abs(Number(performance) - Number(equity))).toBeLessThanOrEqual(1e-8);
});

test("rolling analytics need the reader's assumptions and are never pre-selected", async ({ page }) => {
  await signIn(page);
  stub.requests.length = 0;
  await page.goto(BASE);
  expect(stub.requests.filter((r) => r.includes("/performance")).every((r) => !r.includes("?"))).toBe(true);
  await expect(page.getByTestId("rolling-reason")).toContainText("Not chosen yet");
  await expect(page.getByTestId("rolling-chart")).toHaveCount(0);
  await page.getByTestId("rolling-apply").click();
  await expect(page).toHaveURL(new RegExp(`pa_window=30&pa_ppy=365&pa_rf=0`));
  // the stub only has a fixture for the chosen sets; an unsupported one is a visible, honest failure, not a chart
  await expect(page.getByTestId("rolling-chart").or(page.getByTestId("evidence-problem")).first()).toBeVisible();
});

test("rolling Sharpe, Sortino and volatility are interactive and equal the server's values", async ({ page }) => {
  await signIn(page);
  stub.requests.length = 0;
  await page.goto(`${BASE}&${RUN}`);
  expect(stub.requests.some((r) => r.includes("/performance?window_length=30&periods_per_year=365&risk_free_per_period=0.0001"))).toBe(true);
  const chart = page.getByTestId("rolling-chart");
  await expect(chart).toBeVisible();
  const windows = WITH.rolling.windows;
  const last = windows[windows.length - 1];
  await expect(page.getByTestId("rolling-legend")).toContainText(last.end_date);
  await expect(page.getByTestId("rolling-legend")).toContainText(`bar ${last.end_bar_index}`);
  const legendExact = () => page.getByTestId("rolling-legend").locator("strong[title]").last();
  for (const [metric, label] of [["sharpe", "Sharpe"], ["sortino", "Sortino"], ["annualized_volatility", "Volatility (annualized)"]] as const) {
    await page.getByTestId(`rolling-metric-${metric}`).click();
    await expect(page.getByTestId(`rolling-metric-${metric}`)).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByTestId("rolling-legend")).toContainText(label);
    await expect(legendExact()).toHaveAttribute("title", `Exact: ${last.metrics[metric] ?? "unavailable"}`);
  }
  // keyboard inspection of the first window
  const slider = page.getByLabel("Inspect window");
  await slider.focus();
  await slider.press("Home");
  await expect(page.getByTestId("rolling-legend")).toContainText(windows[0].end_date);
  await expect(chart.getByRole("img")).toHaveAttribute("aria-label", /your assumptions/);
  // latest-window cards reconcile with the server's text
  const latest = page.getByTestId("rolling-latest");
  await expect(latest.locator("[data-exact]").first()).toHaveAttribute("data-exact", last.metrics.annualized_volatility);
});

test("monthly heat map, quarterly, annual and year-to-date tables show partial results distinctly", async ({ page }) => {
  await signIn(page);
  await page.goto(BASE);
  const heat = page.getByTestId("calendar-heatmap");
  await expect(heat).toBeVisible();
  const cal = WITH.calendar;
  const february = page.getByTestId(`heat-${cal.heatmap[0].year}-2`);
  await expect(february).toHaveAttribute("data-status", "COMPLETE");
  await expect(february.locator("[data-exact]")).toHaveAttribute("data-exact", cal.monthly[1].value);
  const january = page.getByTestId(`heat-${cal.heatmap[0].year}-1`);
  await expect(january).toHaveAttribute("data-status", "PARTIAL");
  await expect(january).toContainText("partial");
  await expect(january.locator("[data-exact]")).toHaveAttribute("data-exact", cal.monthly[0].value);
  await expect(page.getByTestId("quarterly-table")).toContainText("Partial");
  await expect(page.getByTestId("quarterly-table")).toContainText("Starts before the evidence begins");
  await expect(page.getByTestId("annual-table")).toContainText(", up to the last day");
  await expect(page.getByText("A dashed outline marks a partial month.")).toBeVisible();
});

test("benchmark-relative metrics are explicitly unavailable and definitions are in context", async ({ page }) => {
  await signIn(page);
  await page.goto(BASE);
  await expect(page.getByTestId("benchmark-reason")).toContainText("No benchmark is persisted");
  await expect(page.getByText(/alpha|beta|tracking error/i).first()).toBeVisible();
  await page.getByText("Assumptions, definitions and checks").click();
  await expect(page.getByTestId("performance-assumptions")).toContainText("quantized to 18 decimals");
  await expect(page.getByTestId("def-rolling_sharpe")).toContainText("per-period risk-free rate");
});

test("a declared, verified benchmark shows the aligned chart and every relative statistic with the server's exact text", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests/${EXPLORER_EXPERIMENT_BENCHMARK}/trades?${RUN}`);
  const bench = FIXTURE["bench-30-365-0.0001"].benchmark;
  await expect(page.getByTestId("benchmark-available")).toBeVisible();
  for (const part of ["drawdown-summary", "rolling-chart", "calendar-heatmap", "benchmark-relative-table"]) await expect(page.getByTestId(part)).toBeVisible();
  await expect(page.getByTestId("benchmark-identity")).toContainText("Fictional benchmark");
  await expect(page.getByTestId("benchmark-identity")).toContainText("exact timestamp");
  await expect(page.getByTestId("benchmark-chart")).toBeVisible();
  const last = bench.chart.points[bench.chart.points.length - 1];
  await expect(page.getByTestId("benchmark-legend")).toContainText(`Bar ${last.bar_index}`);
  for (const name of ["alpha_annualized", "beta", "correlation", "tracking_error", "information_ratio", "mean_active_return_annualized", "up_capture", "down_capture"]) {
    const row = page.getByTestId(`benchmark-metric-${name}`);
    await expect(row).toBeVisible();
    const exact = bench.metrics[name].value;
    if (exact !== null) await expect(row.locator(`[data-exact="${exact}"], [title="Exact: ${exact}"]`).first()).toBeVisible();
  }
  for (const name of ["strategy_total_return", "benchmark_total_return", "excess_total_return"]) {
    await expect(page.getByTestId(`benchmark-metric-${name}`).locator("[data-exact]").first()).toHaveAttribute("data-exact", bench.metrics[name].value);
  }
  await page.locator("#benchmark-bar-slider").fill("3");
  await expect(page.getByTestId("benchmark-legend")).toContainText(`Strategy`);
  await expect(page.getByTestId("benchmark-legend")).toContainText("Bar 3");
});

test("without declared periods per year the benchmark keeps its totals but reports no relative statistics", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests/${EXPLORER_EXPERIMENT_BENCHMARK}/trades?view=time`);
  await expect(page.getByTestId("benchmark-relative-reason")).toContainText("periods per year");
  await expect(page.getByTestId("benchmark-relative-table")).toHaveCount(0);
  await expect(page.getByTestId("benchmark-metric-excess_total_return")).toBeVisible();
});

test("a misaligned benchmark is refused: no chart, no metric, the reason is stated", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests/${EXPLORER_EXPERIMENT_BENCHMARK_MISALIGNED}/trades?${RUN}`);
  await expect(page.getByTestId("benchmark-reason")).toContainText("do not match the experiment's bars exactly");
  await expect(page.getByTestId("benchmark-reason")).toContainText("Fictional benchmark");
  await expect(page.getByTestId("benchmark-chart")).toHaveCount(0);
  await expect(page.getByTestId("benchmark-relative-table")).toHaveCount(0);
  await expect(page.getByTestId("benchmark-available")).toHaveCount(0);
});

test("without recoverable bar times calendar and rolling are unavailable, drawdown stays index-based", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests/${EXPLORER_EXPERIMENT_NO_TIMES}/trades?${RUN}`);
  await expect(page.getByText("No calendar dates for this backtest")).toBeVisible();
  await expect(page.getByTestId("calendar-reason")).toContainText("bar times are not recorded");
  await expect(page.getByTestId("calendar-heatmap")).toHaveCount(0);
  await expect(page.getByTestId("rolling-chart")).toHaveCount(0);
  await expect(page.getByTestId("rolling-reason")).toContainText("bar times are not recorded");
  await expect(page.getByTestId("episode-row").first()).toContainText("bar ");
  await expect(page.getByText("Counted in bars, because no date is recorded for them.")).toBeVisible();
  await expect(page.getByTestId("trade-explorer")).toBeVisible();
  await page.getByRole("link", { name: /^Trades/ }).click();
  await expect(page.getByTestId("ledger-section")).toBeVisible();
});

test("an experiment without a ledger and an invalid or partial assumption set are handled honestly", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests/${EXPLORER_EXPERIMENT_NO_LEDGER}/trades?view=time`);
  await expect(page.getByText("Falls from a peak are not available")).toBeVisible();
  await expect(page.getByText(/no trade ledger materialized/i).first()).toBeVisible();
  await expect(page.getByText(/503|Dashboard evidence unavailable/)).toHaveCount(0);
  stub.requests.length = 0;
  await page.goto(`${BASE}&pa_window=3&pa_ppy=7&pa_rf=2`);
  await expect(page.getByText("Some settings were ignored")).toBeVisible();
  expect(stub.requests.filter((r) => r.includes("/performance")).every((r) => !r.includes("?"))).toBe(true);
  await page.goto(`${BASE}&pa_window=30`);
  await expect(page.getByText("need the window, periods per year and risk-free rate together")).toBeVisible();
  stub.setMode("unavailable");
  await page.goto(BASE);
  await expect(page.getByTestId("performance-workspace")).toHaveCount(0);
});

for (const theme of ["dark", "light"] as const) {
  for (const [name, width, height] of [["desktop", 1440, 1000], ["mobile", 390, 844]] as const) {
    test(`benchmark section is usable and accessible: ${theme} ${name}`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
      await page.setViewportSize({ width, height });
      await signIn(page);
      await page.goto(`/backtests/${EXPLORER_EXPERIMENT_BENCHMARK}/trades?${RUN}`);
      await expect(page.getByTestId("benchmark-chart")).toBeVisible();
      await expect(page.getByTestId("benchmark-relative-table")).toBeVisible();
      await page.waitForTimeout(400);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, "no horizontal page overflow").toBeLessThanOrEqual(1);
      await page.locator("#performance-benchmark").screenshot({ path: `${SCREENSHOTS}/benchmark-${theme}-${name}.png` });
      await expectAccessible(page);
    });

    test(`performance workspace is usable and accessible: ${theme} ${name}`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
      await page.setViewportSize({ width, height });
      await signIn(page);
      await page.goto(`${BASE}&${RUN}`);
      await expect(page.getByTestId("rolling-chart")).toBeVisible();
      await expect(page.getByTestId("calendar-heatmap")).toBeVisible();
      await page.waitForTimeout(400);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, "no horizontal page overflow").toBeLessThanOrEqual(1);
      await page.getByTestId("performance-workspace").screenshot({ path: `${SCREENSHOTS}/performance-${theme}-${name}.png` });
      await expectAccessible(page);
    });
  }
}
