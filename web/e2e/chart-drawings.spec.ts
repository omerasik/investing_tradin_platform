import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { INDICATOR_CHART_HASH, setIndicatorStubMode } from "./support/chart-indicators-stub";
import { startStubApi, type StubApi } from "./support/review-stub-api";

// Lines the reader draws on the Market Chart, over the synthetic bars of the indicator stub.
const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const CHART = `/chart?series=${INDICATOR_CHART_HASH}&tf=1h&ind=rsi&rsi_n=14`;
const SCREENSHOTS = "test-results/chart-drawings-screens";

let stub: StubApi;
test.beforeAll(async () => { stub = await startStubApi(); mkdirSync(SCREENSHOTS, { recursive: true }); });
test.afterAll(async () => { await stub.close(); });
async function open(page: Page) {
  await page.goto(CHART);
  await expect(page.locator(".market-chart-canvas")).toHaveAttribute("aria-busy", "false");
}
test.beforeEach(async ({ page }) => {
  setIndicatorStubMode("ok");
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await open(page);
});

const list = (page: Page) => page.getByRole("list", { name: "Your lines" }).getByRole("listitem");
async function click(page: Page, x: number, y: number) {
  const box = (await page.locator(".market-chart-canvas").boundingBox())!;
  await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
}
const stored = (page: Page) => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? "[]"), `chart-drawings-v1:${INDICATOR_CHART_HASH}`);

test("draw with the mouse, find the lines again, and remove them", async ({ page }) => {
  // Without a tool a click draws nothing.
  await click(page, 0.4, 0.3);
  await page.getByTestId("draw-open").click();
  await expect(list(page)).toHaveCount(0);

  await page.getByTestId("draw-level").click();
  await click(page, 0.4, 0.3);
  await expect(list(page)).toHaveCount(1);
  await expect(list(page).first()).toContainText("Price line at");
  await expect(page.getByTestId("draw-level")).toHaveAttribute("aria-pressed", "false");

  // The clicks come in the wrong order; the line still runs from the earlier to the later candle.
  await page.getByTestId("draw-trend").click();
  await click(page, 0.7, 0.2);
  await expect(page.getByTestId("draw-hint")).toContainText("Click the second one.");
  await click(page, 0.7, 0.4);
  await expect(page.getByTestId("draw-hint")).toContainText("on another candle");
  await click(page, 0.2, 0.4);
  await expect(list(page)).toHaveCount(2);
  const [level, trend] = await stored(page);
  expect(trend.from.time).toBeLessThan(trend.to.time);
  expect(Number(trend.to.price)).toBeGreaterThan(Number(trend.from.price));
  expect(Number(level.price)).toBeGreaterThan(0);

  // A click into the RSI pane is not a price.
  await page.getByTestId("draw-level").click();
  await click(page, 0.5, 0.88);
  await expect(list(page)).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("draw-level")).toHaveAttribute("aria-pressed", "false");

  // The lines are still there after a reload and on another timeframe of the same series.
  await open(page);
  await page.getByTestId("draw-open").click();
  await expect(list(page)).toHaveCount(2);
  await list(page).first().getByRole("button").click();
  await expect(list(page)).toHaveCount(1);
  expect(await stored(page)).toEqual([trend]);
  await list(page).first().getByRole("button").click();
  await expect(page.getByTestId("draw-hint")).toContainText("Choose a line");
  expect(await stored(page)).toEqual([]);
});

test("the keyboard draws at the shown candle, and a damaged store does not break the chart", async ({ page }) => {
  await page.evaluate((key) => localStorage.setItem(key, "{broken"), `chart-drawings-v1:${INDICATOR_CHART_HASH}`);
  await open(page);
  await page.getByTestId("draw-open").press("Enter");
  await page.getByTestId("draw-trend").press("Enter");
  await page.getByTestId("chart-candle-slider").fill("20");
  await page.getByTestId("draw-candle").press("Enter");
  await page.getByTestId("chart-candle-slider").fill("60");
  await page.getByTestId("draw-candle").press("Enter");
  await expect(list(page)).toHaveCount(1);
  const [trend] = await stored(page);
  expect(trend.to.time - trend.from.time).toBe(40 * 3600);
});

test("the drawing bar fits a phone and is accessible in both themes", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.getByTestId("draw-open").click();
  await page.getByTestId("draw-level").click();
  await click(page, 0.4, 0.3);
  await page.getByTestId("draw-trend").click();
  await click(page, 0.2, 0.45);
  await click(page, 0.7, 0.15);
  await expect(list(page)).toHaveCount(2);
  await page.getByTestId("draw-trend").click();
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; window.dispatchEvent(new Event("tip:theme")); }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.waitForTimeout(250);
      await page.screenshot({ path: `${SCREENSHOTS}/drawings-${theme}-${width}.png` });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
