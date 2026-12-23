import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { INDICATOR_CHART_HASH as HASH, setIndicatorStubMode } from "./support/chart-indicators-stub";
import { startStubApi, type StubApi } from "./support/review-stub-api";

// Several charts on one page, over the synthetic bars of the indicator stub.
const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const SCREENSHOTS = "test-results/chart-layout-screens";

let stub: StubApi;
test.beforeAll(async () => { stub = await startStubApi(); mkdirSync(SCREENSHOTS, { recursive: true }); });
test.afterAll(async () => { await stub.close(); });
test.beforeEach(async ({ page }) => {
  setIndicatorStubMode("ok");
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
});
const panels = (page: Page) => page.getByTestId("chart-panel");
async function drawn(page: Page, count: number) {
  await expect(panels(page)).toHaveCount(count);
  await expect(page.locator(".market-chart-canvas[aria-busy='false']")).toHaveCount(count);
}

test("change, remove and add charts; the address keeps them", async ({ page }) => {
  await page.goto(`/chart/compare?c=${HASH}.1h&c=${HASH}.1d`);
  await drawn(page, 2);
  await expect(panels(page).nth(0)).toHaveAccessibleName(/1-hour candles/);

  // Asking for a candle length that is shown already swaps the two instead of losing one.
  await panels(page).nth(0).getByRole("link", { name: "1d", exact: true }).click();
  await expect(panels(page).nth(0)).toHaveAccessibleName(/daily candles/);
  await expect(panels(page).nth(1)).toHaveAccessibleName(/1-hour candles/);
  await expect(page).toHaveURL(new RegExp(`c=${HASH}.1d&c=${HASH}.1h`));

  // A line drawn on one chart is on the other chart of the same series as well.
  await panels(page).nth(0).getByTestId("draw-open").click();
  await panels(page).nth(0).getByTestId("draw-level").click();
  await panels(page).nth(0).getByTestId("draw-candle").click();
  await panels(page).nth(1).getByTestId("draw-open").click();
  await expect(panels(page).nth(1).getByRole("list", { name: "Your lines" }).getByRole("listitem")).toHaveCount(1);

  await panels(page).nth(0).getByRole("link", { name: /^Remove:/ }).click();
  await drawn(page, 1);
  await expect(page.getByRole("link", { name: /^Remove:/ })).toHaveCount(0);
  await page.getByTestId("add-chart").getByText("Add a chart").click();
  await page.getByTestId("add-chart").getByRole("link", { name: /Fictional indicator bars/ }).click();
  await drawn(page, 2);
  await panels(page).nth(0).getByRole("link", { name: /^Open alone:/ }).click();
  await expect(page).toHaveURL(new RegExp(`/chart\\?series=${HASH}&tf=1h`));
});

test("an address with unknown charts says what is missing", async ({ page }) => {
  await page.goto(`/chart/compare?c=${HASH}.1h&c=${"f".repeat(64)}.1h&c=${HASH}.4h&c=nonsense`);
  await drawn(page, 1);
  await expect(page.getByText("3 charts of this address cannot be shown")).toBeVisible();
});

test("side by side fits a phone and is accessible in both themes", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/chart");
  await page.getByRole("link", { name: "Side by side" }).first().click();
  await expect(page).toHaveURL(/\/chart\/compare$/);
  await page.goto(`/chart/compare?c=${HASH}.1h&c=${HASH}.1d`);
  await drawn(page, 2);
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; window.dispatchEvent(new Event("tip:theme")); }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.waitForTimeout(250);
      await page.screenshot({ path: `${SCREENSHOTS}/layout-${theme}-${width}.png` });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
