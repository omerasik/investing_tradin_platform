import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { INDICATOR_CHART_HASH, setIndicatorStubMode } from "./support/chart-indicators-stub";
import { startStubApi, type StubApi } from "./support/review-stub-api";

// Replay of recorded candles on the Market Chart, over the synthetic bars of the indicator stub.
const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const CHART = `/chart?series=${INDICATOR_CHART_HASH}&tf=1h&ind=sma&sma_n=20&ind=rsi&rsi_n=14`;
const SCREENSHOTS = "test-results/chart-replay-screens";

let stub: StubApi;
test.beforeAll(async () => { stub = await startStubApi(); mkdirSync(SCREENSHOTS, { recursive: true }); });
test.afterAll(async () => { await stub.close(); });
test.beforeEach(async ({ page }) => {
  setIndicatorStubMode("ok");
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto(CHART);
  await expect(page.locator(".market-chart-canvas")).toHaveAttribute("aria-busy", "false");
});

const until = async (page: Page) => Number(await page.locator(".market-chart-canvas").getAttribute("data-drawn-until"));

test("later candles are hidden and come back one by one, by hand and by themselves", async ({ page }) => {
  const slider = page.getByTestId("chart-candle-slider");
  const end = await until(page);
  const count = Number(await slider.getAttribute("max")) + 1;
  await slider.fill("40");
  const inspected = await page.locator(".market-chart-legend").innerText();
  await page.getByTestId("replay-start").click();

  // It starts at the inspected candle and nothing later is drawn.
  const counter = page.getByTestId("replay-count");
  await expect(counter).toHaveText(`Candle 41 of ${count}. Later ones are hidden.`);
  await expect(page.getByTestId("replay-play")).toBeFocused();
  const start = await until(page);
  expect(start).toBeLessThan(end);
  expect((await page.locator(".market-chart-legend").innerText()).split("\n").slice(1)).toEqual(inspected.split("\n").slice(1));

  await page.getByRole("button", { name: "One candle forward" }).click();
  await expect(counter).toContainText("Candle 42 of");
  expect(await until(page)).toBe(start + 3600);
  await page.getByRole("button", { name: "One candle back" }).click();
  await page.getByRole("button", { name: "One candle back" }).click();
  await expect(counter).toContainText("Candle 40 of");

  await page.getByLabel("Speed").selectOption("10");
  await page.getByTestId("replay-play").click();
  await expect(counter).toContainText(/Candle (4[5-9]|[5-9]\d) of/);
  await page.getByRole("button", { name: "Pause" }).click();
  const paused = await counter.innerText();
  await page.waitForTimeout(400);
  await expect(counter).toHaveText(paused);

  // It stops at the last recorded candle.
  await slider.fill(String(count - 3));
  await page.getByTestId("replay-play").click();
  await expect(counter).toHaveText("All candles shown");
  await expect(page.getByRole("button", { name: "Play", exact: true })).toHaveAttribute("aria-disabled", "true");
  expect(await until(page)).toBe(end);

  await slider.fill("40");
  await page.getByTestId("replay-end").click();
  await expect(page.getByTestId("replay-bar")).toHaveCount(0);
  await expect(page.getByTestId("replay-start")).toBeFocused();
  expect(await until(page)).toBe(end);
});

test("the replay is usable on a phone and accessible in both themes", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.getByTestId("replay-start").click();
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; window.dispatchEvent(new Event("tip:theme")); }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.waitForTimeout(250);
      await page.screenshot({ path: `${SCREENSHOTS}/replay-${theme}-${width}.png` });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
