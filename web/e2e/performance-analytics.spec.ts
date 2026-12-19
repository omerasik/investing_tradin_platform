import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { EXPLORER_EXPERIMENT, EXPLORER_EXPERIMENT_NO_LEDGER, startStubApi, type StubApi } from "./support/review-stub-api";

// PERFORMANCE-ANALYTICS-1 against the deterministic stub API. The default fixtures are the exact output of
// build_performance_view_v1 for a ledger without a verified per-bar timeline (what the backend emits today);
// the "verified" fixture is a CONTRACT fixture for the day a hash-bound timeline and an aligned benchmark exist.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const PERF = `/backtests/${EXPLORER_EXPERIMENT}/performance`;
const ASSUMED = "window_length=12&valuation_frequency=DAILY&periods_per_year=252&risk_free_per_period=0.0001";
const SCREENSHOTS = "test-results/performance-screens";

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
  stub.setPerformanceVerified(false);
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

test("an unauthenticated visitor is sent to /login", async ({ page }) => {
  await page.goto(PERF);
  await expect(page).toHaveURL(/\/login/);
});

test("analytics are reached directly from the backtest and from the Trade Explorer, and both stay intact", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests?selected=${EXPLORER_EXPERIMENT}`);
  await page.getByTestId("open-performance-analytics").click();
  await expect(page).toHaveURL(new RegExp(`${PERF}$`));
  await expect(page.getByRole("heading", { name: "Performance Analytics", level: 1 })).toBeVisible();
  await page.getByTestId("open-trade-ledger").click();
  await expect(page.getByRole("heading", { name: "Trade Explorer", level: 1 })).toBeVisible();
  await expect(page.getByTestId("equity-chart")).toBeVisible();
  await expect(page.locator('[data-testid="ledger-section"] tbody tr')).toHaveCount(16);
  await page.getByTestId("open-performance-analytics").click();
  await expect(page).toHaveURL(new RegExp(`${PERF}$`));
});

test("without a verified timeline only drawdown is computed and each missing input disables only its own analysis", async ({ page }) => {
  await signIn(page);
  stub.requests.length = 0;
  await page.goto(PERF);
  await expect(page).toHaveTitle(/Performance Analytics/);
  const availability = page.getByTestId("availability");
  await expect(availability.locator('[data-section="drawdown"]')).toContainText("COMPLETE");
  await expect(availability.locator('[data-section="rolling"]')).toContainText("NOT CONFIGURED");
  await expect(availability.locator('[data-section="calendar"]')).toContainText("UNAVAILABLE");
  await expect(availability.locator('[data-section="benchmark"]')).toContainText("UNAVAILABLE");
  await expect(page.getByTestId("axis-badge")).toContainText("Bar index (no verified timeline)");
  await expect(page.getByTestId("tier-banner-tier")).toContainText("T0_SYNTHETIC");
  // drawdown works on its own evidence and shows no date
  const drawdown = page.getByTestId("drawdown-analysis");
  await expect(drawdown).toContainText("Max drawdown");
  await expect(drawdown.locator("tbody tr").first()).toBeVisible();
  await expect(drawdown).not.toContainText(/20\d\d-\d\d-\d\d/);
  // the reasons are in words and the stable code is shown
  const reasons = page.getByTestId("section-unavailable");
  await expect(reasons.filter({ hasText: "No dates are guessed" })).toContainText("BAR_TIMESTAMP_MAPPING_NOT_VERIFIED");
  await expect(reasons.filter({ hasText: "No benchmark series is recorded" })).toContainText("NO_ALIGNED_BENCHMARK_EVIDENCE_PERSISTED_FOR_THIS_EXPERIMENT");
  await expect(reasons.filter({ hasText: "Nothing is defaulted" })).toBeVisible();
  // nothing about rolling was requested: no assumption is sent unless supplied
  const performanceRequests = stub.requests.filter((r) => r.includes("/performance"));
  expect(performanceRequests.length).toBe(1);
  expect(performanceRequests[0]).toMatch(/\/performance$/);
  // every form field starts empty
  const form = page.getByTestId("assumptions-form");
  await expect(form.getByLabel("Window length (periods)")).toHaveValue("");
  await expect(form.getByLabel("Valuation frequency")).toHaveValue("");
  await expect(form.getByLabel("Periods per year")).toHaveValue("");
  await expect(form.getByLabel("Risk-free rate per period (fraction)")).toHaveValue("");
  await expect(page.getByText("Metric definitions and formulas")).toBeVisible();
  await expectAccessible(page);
});

test("rolling analytics are computed only from the assumptions the operator declares", async ({ page }) => {
  await signIn(page);
  await page.goto(PERF);
  stub.requests.length = 0;
  const form = page.getByTestId("assumptions-form");
  await form.getByLabel("Window length (periods)").fill("12");
  await form.getByLabel("Valuation frequency").selectOption("DAILY");
  await form.getByLabel("Periods per year").fill("252");
  await form.getByLabel("Risk-free rate per period (fraction)").fill("0.0001");
  await page.getByTestId("apply-assumptions").click();
  await expect(page).toHaveURL(new RegExp(`${PERF}\\?${ASSUMED}$`));
  const request = stub.requests.find((r) => r.includes("/performance"))!;
  expect(new URL(request, "http://x").searchParams.toString()).toBe(ASSUMED);
  await expect(page.getByText("Declared by you, not verified against the dataset")).toBeVisible();
  const chart = page.getByTestId("rolling-chart");
  await expect(chart).toBeVisible();
  await expect(chart.getByRole("img")).toHaveAttribute("aria-label", /Rolling Return, 12-period windows, 52 windows/);
  // the requested metric tabs
  for (const [metric, label] of [["total_return", "Return"], ["annualized_volatility", "Volatility (annualized)"], ["sharpe", "Sharpe"], ["sortino", "Sortino"], ["max_drawdown", "Max drawdown (window)"]]) {
    const tab = chart.locator(`[data-metric="${metric}"]`);
    await expect(tab).toHaveText(label);
    await tab.click();
    await expect(tab).toHaveAttribute("aria-pressed", "true");
    await expect(chart.getByRole("img")).toHaveAttribute("aria-label", new RegExp(`Rolling ${label.replace(/[()]/g, "\\$&")},`));
  }
  // exact values: the readout is formatted, the exact canonical text is on hover/in the table
  await chart.locator('[data-metric="sharpe"]').click();
  const slider = page.getByLabel("Inspect window");
  await slider.focus();
  await slider.press("End");
  const readout = page.getByTestId("rolling-value");
  await expect(readout).toHaveAttribute("title", /^Exact: -?\d+\.\d{8}$/);
  await chart.getByText(/Window values as a table/).click();
  await expect(chart.locator("tbody tr").first()).toBeVisible();
  // annualized return is unavailable below one year: a visible gap with its reason, never zero
  await chart.getByRole("button", { name: "Annualized return" }).click();
  await slider.focus();
  await slider.press("End");
  await expect(page.getByTestId("rolling-gap-reason")).toContainText("window below one year");
  await expect(page.getByTestId("rolling-value")).toHaveText("UNAVAILABLE");
  await expectAccessible(page);
});

test("incomplete or invalid assumptions are never completed for the operator", async ({ page }) => {
  await signIn(page);
  await page.goto(`${PERF}?window_length=12`);
  await expect(page.getByText("Rolling analytics unavailable")).toBeVisible();
  await expect(page.getByText("Missing: valuation_frequency, periods_per_year, risk_free_per_period")).toBeVisible();
  await page.goto(`${PERF}?window_length=1&valuation_frequency=HOURLY&risk_free_per_period=-1`);
  await expect(page.getByText("Some assumptions were ignored")).toBeVisible();
  await expect(page.getByText("Rolling analytics need your assumptions")).toBeVisible();
  await page.goto(`${PERF}?window_length=30&valuation_frequency=DAILY&periods_per_year=252&risk_free_per_period=0`);
  await expect(page.getByText("Rolling analytics unavailable")).toBeVisible(); // refused by the backend, reason shown
  await expect(page.getByTestId("drawdown-analysis")).toBeVisible(); // the other analyses are unaffected
});

test("an experiment without a ledger, or an unknown one, is stated plainly", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests/${EXPLORER_EXPERIMENT_NO_LEDGER}/performance`);
  await expect(page.getByText("Performance analytics unavailable")).toBeVisible();
  await expect(page.getByText("NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT")).toBeVisible();
  await page.goto("/backtests/99999999-9999-4999-8999-999999999999/performance");
  await expect(page.getByText("could not be found").first()).toBeVisible();
  stub.setMode("unavailable");
  await page.goto(PERF);
  await expect(page.getByText("Performance analytics unavailable")).toBeVisible();
  stub.setMode("invalid");
});

test("verified-calendar contract: heat map, period tables, benchmark-relative metrics and dated drawdown", async ({ page }) => {
  stub.setPerformanceVerified(true);
  await signIn(page);
  await page.goto(`${PERF}?${ASSUMED}`);
  const availability = page.getByTestId("availability");
  await expect(availability.locator('[data-section="calendar"]')).toContainText("PARTIAL");
  await expect(availability.locator('[data-section="benchmark"]')).toContainText("COMPLETE");
  await expect(page.getByTestId("axis-badge")).toContainText("Verified dates");
  const heatmap = page.getByTestId("monthly-heatmap");
  await expect(heatmap).toBeVisible();
  await expect(heatmap.locator("tbody th")).toHaveText(["2026"]);
  const jan = heatmap.locator("tbody td").first();
  await expect(jan).toHaveAttribute("data-status", "PARTIAL"); // never COMPLETE when the month is not wholly covered
  await expect(jan).toHaveAttribute("data-exact", /^-?\d\.\d+$/);
  await expect(jan).toHaveAttribute("aria-label", /Jan|2026-01/);
  await expect(heatmap.locator("tbody td").nth(11)).toHaveText("–"); // December is outside the coverage
  for (const kind of ["quarterly", "annual", "ytd"]) await expect(page.getByTestId(`period-table-${kind}`)).toBeVisible();
  await expect(page.getByTestId("period-table-ytd")).toContainText("PARTIAL");
  await expect(page.getByTestId("period-table-ytd")).toContainText("2026");
  const benchmark = page.getByTestId("benchmark-metrics");
  for (const label of ["Tracking error", "Information ratio", "Beta", "Correlation", "Alpha (annualized)", "Up capture", "Down capture"]) {
    await expect(benchmark).toContainText(label);
  }
  await expect(page.getByTestId("drawdown-analysis")).toContainText(/2026-\d\d-\d\d → 2026-\d\d-\d\d/);
  await page.getByTestId("rolling-chart").locator('[data-metric="tracking_error"]').click();
  await expect(page.getByTestId("rolling-chart").getByRole("img")).toHaveAttribute("aria-label", /Rolling Tracking error/);
  await expectAccessible(page);
});

for (const theme of ["dark", "light"] as const) {
  for (const width of [390, 768, 1280]) {
    test(`responsive layout without clipping: ${theme} at ${width}px`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
      await page.setViewportSize({ width, height: 900 });
      await signIn(page);
      const failures: string[] = [];
      for (const [name, verified, query] of [["today", false, ASSUMED], ["verified-contract", true, ASSUMED], ["not-configured", false, ""]] as const) {
        stub.setPerformanceVerified(verified);
        await page.goto(`${PERF}${query ? `?${query}` : ""}`);
        await page.waitForLoadState("networkidle");
        await expect(page.getByTestId("drawdown-analysis")).toBeVisible();
        if (query) await expect(page.getByTestId("rolling-chart")).toBeVisible();
        await page.screenshot({ path: `${SCREENSHOTS}/${name}-${theme}-${width}.png`, fullPage: true });
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (overflow > 0) failures.push(`${name}: ${overflow}px`);
        await expectAccessible(page);
      }
      expect(failures, "pages that overflow horizontally").toEqual([]);
    });
  }
}
