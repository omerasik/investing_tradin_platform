import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { INDICATOR_CHART_HASH, setIndicatorStubMode } from "./support/chart-indicators-stub";
import { startStubApi, type StubApi } from "./support/review-stub-api";

// P1-7: indicators on the Market Chart, against a stub whose values are real builder output over synthetic bars.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const CHART = `/chart?series=${INDICATOR_CHART_HASH}`;
const EVERY = "&ind=sma&sma_n=20&ind=ema&ema_n=20&ind=bollinger&bb_n=20&bb_k=2&ind=vwap&ind=rsi&rsi_n=14&ind=macd&macd_fast=12&macd_slow=26&macd_signal=9&ind=atr&atr_n=14";
const SCREENSHOTS = process.env.CHART_INDICATOR_SCREENSHOTS ?? "test-results/chart-indicator-screens";

let stub: StubApi;
test.beforeAll(async () => {
  stub = await startStubApi();
  mkdirSync(SCREENSHOTS, { recursive: true });
});
test.afterAll(async () => {
  await stub.close();
});
test.beforeEach(async ({ page }) => {
  setIndicatorStubMode("ok");
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
});

const legend = (page: Page, kind: string) => page.getByTestId("indicator-legend").locator(`[data-indicator="${kind}"]`);
const drawn = (page: Page) => expect(page.locator(".market-chart-canvas")).toHaveAttribute("aria-busy", "false");

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
}

test("no indicator is calculated until the reader asks, then the keyboard alone applies one", async ({ page }) => {
  stub.requests.length = 0;
  await page.goto(`${CHART}&tf=1h`);
  await drawn(page);
  await expect(page.getByTestId("indicator-legend")).toHaveCount(0);
  expect(stub.requests.some((request) => request.includes("/indicators"))).toBe(false);

  const controls = page.getByTestId("indicator-controls");
  await controls.locator("summary").focus();
  await page.keyboard.press("Enter");
  const form = page.getByRole("form", { name: "Chart indicators" });
  await form.getByRole("checkbox", { name: "RSI" }).focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("Tab");
  await expect(form.getByRole("group", { name: "Relative strength index (Wilder)" }).getByLabel("period")).toBeFocused();
  await expect(page.locator(":focus")).toHaveValue("14");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/ind=rsi/);
  await expect(page).toHaveURL(/tf=1h/);
  await expect(legend(page, "rsi")).toContainText("RSI 14");
  expect(stub.requests.filter((request) => request.includes("/indicators")).every((request) => request.endsWith("indicator=rsi%3A14"))).toBe(true);
  // The selection survives a change of timeframe.
  await page.getByRole("navigation", { name: "Timeframe" }).getByRole("link", { name: "1d" }).click();
  await expect(page).toHaveURL(/tf=1d.*ind=rsi/);
});

test("values, warm-up and gaps are the server's, and each missing value says why", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  await page.setViewportSize({ width: 1440, height: 1200 });
  await page.goto(`${CHART}&tf=1h${EVERY}`);
  await drawn(page);
  for (const kind of ["sma", "ema", "bollinger", "vwap", "rsi", "macd", "atr"]) await expect(legend(page, kind).locator("strong").first()).toHaveText(/^[\u2212\d.,]+$/);
  await expect(page.getByTestId("indicator-legend")).not.toContainText("n/a");

  // Keyboard inspection: the first candle is warm-up, never zero and never a filled value.
  const slider = page.getByRole("slider", { name: "Inspect candle" });
  await slider.focus();
  await page.keyboard.press("Home");
  await expect(legend(page, "sma")).toContainText("n/a (Warming up: not enough candles yet)");
  await expect(legend(page, "vwap").locator("strong")).toHaveCount(1);
  await expect(slider).toHaveAttribute("aria-valuetext", /SMA 20 unavailable/);
  // Candle 80 is the first after the hole: averages restart and the session VWAP is withheld.
  await slider.fill("80");
  await expect(legend(page, "ema")).toContainText("Warming up again after a missing candle");
  await expect(legend(page, "vwap")).toContainText("A candle of this session is missing");

  const evidence = page.getByTestId("indicator-evidence");
  await expect(evidence).toHaveAttribute("data-synthetic", "true");
  await expect(evidence).toContainText("Calculated from SYNTHETIC bars, not market data");
  await expect(evidence.locator('[data-line="sma.sma"]')).toContainText("Warming up: not enough candles yet (19); Warming up again after a missing candle (19)");
  await evidence.getByText("How these values were calculated").click();
  await expect(evidence).toContainText("technical-indicators-v1");
  await expect(evidence).toContainText(INDICATOR_CHART_HASH);
  await expect(evidence).toContainText("1 partial candle(s) used as recorded");
  await expect(page.getByRole("button", { name: /buy|sell|trade/i })).toHaveCount(0);
  await expectAccessible(page);
  expect(errors).toEqual([]);
});

test("the series and indicator menus close with Escape and a click outside", async ({ page }) => {
  await page.goto(`${CHART}&tf=1h`);
  await drawn(page);
  const indicators = page.getByTestId("indicator-controls");
  await indicators.locator("summary").click();
  await indicators.getByRole("checkbox", { name: "SMA" }).focus();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("form", { name: "Chart indicators" })).toBeHidden();
  await expect(indicators.locator("summary")).toBeFocused();
  await page.locator("details[aria-label='Series'] summary").click();
  await expect(page.getByRole("link", { name: /Another dataset/ }).first()).toBeVisible();
  await page.getByRole("heading", { level: 1 }).click();
  await expect(page.locator("details[aria-label='Series']")).not.toHaveAttribute("open");
});

test("a daily chart states that a session VWAP is unavailable", async ({ page }) => {
  await page.goto(`${CHART}&tf=1d&ind=vwap`);
  await drawn(page);
  await expect(legend(page, "vwap")).toContainText("n/a (Needs candles shorter than one day)");
  await expect(page.getByTestId("indicator-evidence").locator('[data-line="vwap.vwap"]')).toContainText("None");
});

test("a bad period, a failed read and an answer for other candles each keep the candles and explain", async ({ page }) => {
  await page.goto(`${CHART}&tf=1h&ind=sma&sma_n=500`);
  await expect(page.getByTestId("indicator-notices")).toContainText("SMA not calculated: period must be a whole number from 2 to 200.");
  setIndicatorStubMode("down");
  await page.goto(`${CHART}&tf=1h&ind=sma&sma_n=20`);
  await expect(page.getByTestId("indicator-notices")).toContainText("Indicators not shown.");
  setIndicatorStubMode("tampered");
  await page.goto(`${CHART}&tf=1h&ind=sma&sma_n=20`);
  await expect(page.getByTestId("indicator-notices")).toContainText("INDICATORS_CANDLES_DIFFER_FROM_CHART");
  await expect(page.getByTestId("indicator-legend")).toHaveCount(0);
  await drawn(page);
});

test("dark, light and mobile: readable, accessible and without sideways scroll", async ({ page, context, baseURL }) => {
  for (const [name, theme, width, height] of [["dark", "dark", 1440, 1500], ["light", "light", 1440, 1500], ["mobile", "dark", 390, 844]] as const) {
    await page.setViewportSize({ width, height });
    await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
    await page.goto(`${CHART}&tf=1h${EVERY}`);
    await drawn(page);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await expectAccessible(page);
    await page.screenshot({ path: `${SCREENSHOTS}/${name}.png`, fullPage: true });
  }
});
