import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results";
/** ``CAMPAIGN_E2E_LARGE=1`` chooses every strategy part, over 700,000 configurations, and pauses and continues the run. */
const LARGE = process.env.CAMPAIGN_E2E_LARGE === "1";

/** A window as tall as the page, so that the bars that stay on screen appear once. */
async function shot(page: Page, name: string) {
  const size = page.viewportSize()!;
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.setViewportSize({ width: size.width, height: Math.max(size.height, await page.evaluate(() => document.documentElement.scrollHeight)) });
  await page.screenshot({ path: `${SHOTS}/campaign-${name}.png` });
  await page.setViewportSize(size);
}

async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
}

test("a campaign is set up, counted, run and read, and its results are tested exactly", async ({ page }) => {
  test.setTimeout(LARGE ? 1_800_000 : 180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab/campaigns");

  await expect(page.getByTestId("campaign-count")).toBeDisabled();
  await page.getByTestId("campaign-example-costs").click();
  await page.getByTestId("campaign-minimumTrades").fill("5");
  if (LARGE) {
    for (const key of ["momentum", "breakout", "reversion", "pullback", "weekday"]) await page.getByTestId(`signal-${key}`).check();
    for (const key of ["with_the_trend", "calm"]) await page.getByTestId(`condition-${key}`).check();
    for (const key of ["trailing", "time"]) await page.getByTestId(`exit-${key}`).check();
  }
  await page.getByTestId("campaign-count").click();
  await expect(page.getByTestId("campaign-preview")).toContainText("Parameter configurations");
  await expect(page.getByTestId("campaign-estimate")).toContainText("no measured speed");
  await shot(page, "1-setup");
  await page.getByTestId("campaign-start").click();

  await expect(page).toHaveURL(/\/strategy-lab\/campaigns\/[0-9a-f]{64}$/);
  if (LARGE) {
    await expect(page.getByTestId("campaign-measured")).toContainText("a second", { timeout: 300_000 });
    await shot(page, "2-running");
    await page.getByTestId("campaign-pause").click();
    await expect(page.getByTestId("campaign-state")).toContainText("You paused it", { timeout: 120_000 });
    await shot(page, "3-paused");
    await page.reload();
    await page.getByTestId("campaign-resume").click();
  }
  await expect(page.getByTestId("campaign-state")).toContainText("Every evaluation was calculated once", { timeout: LARGE ? 1_500_000 : 120_000 });
  await expect(page.getByTestId("campaign-classes")).toContainText("Statistically accepted");
  await expect(page.getByTestId("results-table").locator("tbody tr").first()).toBeVisible({ timeout: 60_000 });
  await page.getByTestId("results-pick").nth(0).check();
  await page.getByTestId("results-pick").nth(1).check();
  await expect(page.getByTestId("results-compare")).toContainText("Deepest fall");
  await page.getByTestId("compare-family").click();
  await expect(page.getByTestId("results-groups")).toContainText("trend");
  await shot(page, "4-results");
  await page.getByTestId("results-exact").first().click();
  await expect(page.getByTestId("check-detail")).toContainText("The exact engine agrees", { timeout: 60_000 });
  await expect(page.getByTestId("check-equity")).toBeVisible();
  await page.getByText(/^Trades \(/).click();
  await expect(page.getByTestId("check-trades").locator("tbody tr").first()).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 2000 });
  await page.getByTestId("check-detail").screenshot({ path: `${SHOTS}/campaign-5-exact.png` });
  await page.setViewportSize({ width: 1440, height: 900 });
  const download = page.waitForEvent("download");
  await page.getByTestId("export-report").click();
  expect((await download).suggestedFilename()).toMatch(/report\.json$/);
  const found = await new AxeBuilder({ page }).analyze();
  expect(found.violations.map((item) => item.id)).toEqual([]);
  await fits(page);
  await page.setViewportSize({ width: 390, height: 900 });
  await fits(page);
  await shot(page, "6-phone");

  // What a restart of the browser and the site keeps: the stored campaign is listed and opens again.
  await page.goto("/strategy-lab/campaigns");
  await expect(page.getByTestId("campaign-list")).toContainText("Completed");
  await fits(page);

  // The same pages in Turkish and in the dark theme.
  await page.emulateMedia({ colorScheme: "dark" });
  await page.context().addCookies([{ name: "tip-language", value: "tr", url: page.url() }]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Araştırma kampanyaları");
  await page.getByTestId("campaign-list").getByRole("link").first().click();
  await expect(page.getByTestId("campaign-state")).toContainText("Her değerlendirme bir kez hesaplandı");
  await expect(page.getByTestId("results-table").locator("tbody tr").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.locator("main")).toContainText("Maliyet sonrası kazanç yok:");
  await expect(page.locator("main")).toContainText("saniye");
  await shot(page, "7-turkish-dark");
  const dark = await new AxeBuilder({ page }).analyze();
  expect(dark.violations.map((item) => item.id)).toEqual([]);
});

test("a campaign on stored price files is set up, run and read with its costs", async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab/campaigns");

  await page.getByRole("radio", { name: "Recorded prices" }).check();
  await expect(page.getByTestId("campaign-coverage")).toContainText("BTCUSDT");
  // The test files hold two months, so hourly candles: June warms the rules up and July is judged.
  await page.getByTestId("candle-4h").uncheck();
  await page.getByTestId("candle-1h").check();
  await page.getByTestId("campaign-firstDay").fill("2026-07-01");
  await page.getByTestId("campaign-lastDay").fill("2026-07-31");
  await page.getByTestId("campaign-example-costs").click();
  await page.getByTestId("campaign-minimumTrades").fill("2");
  await expect(page.getByTestId("campaign-count")).toBeDisabled();
  await page.getByTestId("campaign-exploratory").check();
  await page.getByTestId("campaign-count").click();
  await expect(page.getByTestId("campaign-preview")).toContainText("Parameter configurations");
  await shot(page, "8-recorded-setup");
  await page.getByTestId("campaign-start").click();

  await expect(page).toHaveURL(/\/strategy-lab\/campaigns\/[0-9a-f]{64}$/);
  await expect(page.getByTestId("campaign-state")).toContainText("Every evaluation was calculated once", { timeout: 150_000 });
  await expect(page.getByTestId("campaign-classes")).toContainText("Beyond luck in the campaign test");
  await expect(page.getByTestId("results-table")).toContainText("beyond luck", { ignoreCase: true, timeout: 60_000 });
  await page.getByTestId("results-exact").first().click();
  await expect(page.getByTestId("check-breakdown")).toContainText("Funding paid", { timeout: 60_000 });
  await shot(page, "9-recorded-results");
  const found = await new AxeBuilder({ page }).analyze();
  expect(found.violations.map((item) => item.id)).toEqual([]);
  await page.setViewportSize({ width: 390, height: 900 });
  await fits(page);
  await shot(page, "10-recorded-phone");

  await page.emulateMedia({ colorScheme: "dark" });
  await page.context().addCookies([{ name: "tip-language", value: "tr", url: page.url() }]);
  await page.reload();
  await expect(page.locator("main")).toContainText("Uydurma test dosyaları");
  await fits(page);
  await shot(page, "11-recorded-turkish-dark");
});
