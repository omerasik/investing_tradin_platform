import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync } from "node:fs";

import {
  EXPLORER_CHART_HASH, EXPLORER_EXPERIMENT, EXPLORER_EXPERIMENT_NO_LEDGER, EXPLORER_OTHER_CHART_HASH,
  startStubApi, type StubApi,
} from "./support/review-stub-api";

// TRADE-EXPLORER-UX-1 against a deterministic stub of the protected API whose fixtures are real Python
// builder output: 16 trades over 64 bars, the last one still open at the end of the data.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const BASE = `/backtests/${EXPLORER_EXPERIMENT}/trades`;
const LIST = `${BASE}?view=trades`;
const TIME = `${BASE}?view=time`;
const SCREENSHOTS = "test-results/trade-explorer-screens";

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

const rows = (page: Page) => page.locator('[data-testid="ledger-section"] tbody tr');
const indexes = async (page: Page) => (await rows(page).evaluateAll((els) => els.map((el) => Number(el.getAttribute("data-trade-index")))));

test("an unauthenticated visitor is sent to /login", async ({ page }) => {
  await page.goto(BASE);
  await expect(page).toHaveURL(/\/login/);
});

test("Backtests reads the experiment from PostgreSQL (no 503) and opens the Trade Explorer", async ({ page }) => {
  await signIn(page);
  await page.goto(`/backtests?selected=${EXPLORER_EXPERIMENT}`);
  const record = page.getByRole("article", { name: "Backtest details" });
  await expect(page.getByText(/could not be read/)).toHaveCount(0);
  await expect(record.getByRole("heading", { name: "Result", exact: true })).toBeVisible();
  await page.getByTestId("open-trade-explorer").click();
  await expect(page).toHaveURL(new RegExp(`${BASE}$`));
  await expect(page.getByRole("heading", { name: "Trade Explorer", level: 1 })).toBeVisible();
});

test("tier banner, equity assembled from every page, and honest limitations", async ({ page }) => {
  await signIn(page);
  stub.requests.length = 0;
  const scriptErrors: string[] = [];
  page.on("pageerror", (error) => scriptErrors.push(error.message));
  await page.goto(BASE);
  const note = page.getByTestId("evidence-note");
  await expect(note).toHaveAttribute("data-tier", "T0_SYNTHETIC");
  await expect(note).toHaveAttribute("title", /ENGINEERING_ONLY_SYNTHETIC_FIXTURE_NOT_MARKET_DATA/);
  await expect(note).toContainText("Nobody could have traded exactly these returns. The prices are made up to test the software.");
  await expect(page.locator('[data-evidence-class="SYNTHETIC"]')).toBeVisible();
  // only the open part is read
  expect(stub.requests.some((r) => r.includes("/performance"))).toBe(false);
  // 64 points served 25 at a time: three requests, offsets advance by what was returned
  const equityRequests = stub.requests.filter((r) => r.includes("/equity-drawdown"));
  expect(equityRequests.map((r) => new URL(r, "http://x").searchParams.get("offset"))).toEqual(["0", "25", "50"]);
  const chart = page.getByTestId("equity-chart");
  await expect(chart).toBeVisible();
  await expect(chart.getByRole("img")).toHaveAttribute("aria-label", /64 bars/);
  await expect(page.getByTestId("equity-legend")).toContainText("Bar 63");
  // keyboard-reachable inspection shows exact decimal text, never a rounded or zero-filled value
  const slider = page.getByLabel("Inspect bar");
  await slider.focus();
  await slider.press("Home");
  await expect(page.getByTestId("equity-legend")).toContainText("Bar 0");
  await expect(page.getByTestId("equity-legend")).toContainText("Value 1.0000\u00d7");
  await expect(page.getByText("Falls inside a bar are not visible.")).toBeVisible();
  await expect(page.getByTestId("equity-legend")).toContainText("Closed trades only");
  await expect(page.getByTestId("equity-summary")).toContainText("Still open, counted at the last price");
  await page.getByText("Exact values, limits and checks").click();
  await expect(page.getByText("never execution authority").first()).toBeVisible();
  await expect(page.getByText("Realised balance excludes open exposure and is not mark-to-market.")).toBeVisible();
  await expectAccessible(page);
  expect(scriptErrors).toEqual([]); // the chart was drawn with colours the canvas can read
});

test("the ledger is filtered, ordered and paged by the server with stable canonical URLs", async ({ page }) => {
  await signIn(page);
  await page.goto(BASE);
  await page.getByRole("navigation", { name: "Parts of this backtest" }).getByRole("link", { name: "Trades (16)" }).click();
  await expect(page).toHaveURL(/\?view=trades$/);
  await expect(rows(page).first()).toBeVisible();
  expect(await indexes(page)).toEqual(Array.from({ length: 16 }, (_, i) => i));
  await expect(page.getByTestId("ledger-range")).toContainText("of 16");

  await page.goto(`${BASE}?limit=10`);
  expect(await indexes(page)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  await page.getByRole("link", { name: "Next page" }).click();
  await expect(page).toHaveURL(/limit=10&offset=10/);
  await expect(page.getByTestId("ledger-range")).toContainText("Trades 11 to 16 of 16");
  expect(await indexes(page)).toEqual([10, 11, 12, 13, 14, 15]);
  await expect(page.getByRole("link", { name: "Next page" })).toHaveCount(0);
  await page.getByRole("link", { name: "Previous page" }).click();
  await expect(page).toHaveURL(new RegExp(`${BASE}\\?view=trades&limit=10$`));
  await expect(page.getByTestId("ledger-range")).toContainText("Trades 1 to 10 of 16");
  expect(await indexes(page)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);

  await page.goto(`${BASE}?order=desc&limit=10`);
  expect(await indexes(page)).toEqual([15, 14, 13, 12, 11, 10, 9, 8, 7, 6]);

  await page.goto(LIST);
  await page.getByLabel("Direction").selectOption("LONG");
  await page.getByLabel("Status").selectOption("CLOSED");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page).toHaveURL(/direction=LONG/);
  const longClosed = await rows(page).evaluateAll((els) => els.map((el) => ({ direction: el.getAttribute("data-direction"), status: el.getAttribute("data-status"), text: el.textContent ?? "" })));
  expect(longClosed.length).toBeGreaterThan(0);
  expect(longClosed.every((row) => row.direction === "LONG" && row.status === "CLOSED" && row.text.includes("Long") && !row.text.includes("Still open"))).toBe(true);

  await page.goto(LIST);
  await page.getByLabel("Trade or bar number").fill("3");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page).toHaveURL(/q=3/);
  await expect(page.getByLabel("Trade or bar number")).toHaveValue("3");
  expect(await indexes(page)).toContain(3);
  expect(await indexes(page)).not.toContain(10);

  await page.goto(`${BASE}?status=OPEN_AT_END_OF_DATA`);
  expect(await indexes(page)).toEqual([15]);
  await expect(rows(page).getByText("Still open")).toBeVisible();
  await expect(rows(page).getByText("None yet")).toBeVisible();

  await page.goto(`${BASE}?direction=LONG&q=99999`);
  await expect(page.getByText("No trade matches these filters")).toBeVisible();
  await expectAccessible(page);
});

test("invalid query parameters are reported and ignored, never guessed", async ({ page }) => {
  await signIn(page);
  stub.requests.length = 0;
  await page.goto(`${BASE}?direction=BOTH&q=1%3BDROP&limit=7&offset=-4&order=up`);
  await expect(page.getByText("Some settings were ignored")).toBeVisible();
  expect(await rows(page).count()).toBe(16);
  const ledgerRequest = stub.requests.find((r) => r.includes("/trade-ledger"));
  expect(ledgerRequest).toContain("limit=25&offset=0&order=asc");
  expect(ledgerRequest).not.toMatch(/direction=|q=/);
});

test("trade detail keeps filters and page, shows recorded values and honest NOT_RECORDED fields", async ({ page }) => {
  await signIn(page);
  await page.goto(`${BASE}?direction=SHORT&order=desc&limit=10`);
  const first = (await indexes(page))[0];
  await page.getByRole("link", { name: `Open trade #${first}` }).click();
  await expect(page).toHaveURL(new RegExp(`/trades/${first}\\?direction=SHORT&order=desc&limit=10$`));
  await expect(page.getByRole("heading", { name: `Trade #${first}`, level: 1 })).toBeVisible();
  await expect(page.getByTestId("not-recorded")).toContainText("it has none of these: stop-loss, take-profit, r-multiple, quantity, fills");
  await expect(page.getByTestId("not-recorded")).toContainText("They are not estimated");
  await expect(page.getByTestId("trade-legs")).toContainText("Sold short");
  await page.getByTestId("back-to-ledger").click();
  await expect(page).toHaveURL(new RegExp(`${BASE}\\?view=trades&direction=SHORT&order=desc&limit=10$`));
});

test("the chart is drawn only from a series with the ledger's dataset identity, with recorded markers", async ({ page }) => {
  await signIn(page);
  stub.requests.length = 0;
  await page.goto(`${BASE}/2`);
  await expect(page.locator(".market-chart")).toBeVisible();
  const chartRequests = stub.requests.filter((r) => r.includes("/chart-series/"));
  expect(chartRequests.every((r) => r.includes(EXPLORER_CHART_HASH))).toBe(true);
  expect(chartRequests.some((r) => r.includes(EXPLORER_OTHER_CHART_HASH))).toBe(false);
  await expect(page.getByRole("img", { name: /recorded opening and closing of trade 2,/ })).toBeVisible();
  await expectAccessible(page);

  // the open trade has no exit marker and says so in its title
  await page.goto(`${BASE}/15`);
  await expect(page.getByRole("img", { name: /recorded opening of trade 15,/ })).toBeVisible();
  await expect(page.getByTestId("trade-legs")).toContainText("Not closed");
  await expect(page.getByTestId("trade-legs")).toContainText("No closing cost yet");
  await expect(page.getByRole("link", { name: "Next trade" })).toHaveCount(0);
  await page.getByRole("link", { name: "Previous trade" }).click();
  await expect(page.getByRole("heading", { name: "Trade #14", level: 1 })).toBeVisible();
});

test("when no catalogued series has the dataset identity the chart is withheld with a reason", async ({ page }) => {
  await signIn(page);
  stub.setChartMatches(false);
  stub.requests.length = 0;
  await page.goto(`${BASE}/2`);
  await expect(page.getByTestId("chart-unavailable")).toContainText("No price series in the catalogue belongs to the dataset of this backtest");
  expect(stub.requests.some((r) => r.includes("/candles"))).toBe(false);
  await expect(page.locator(".market-chart")).toHaveCount(0);
  await expect(page.getByTestId("trade-legs")).toBeVisible();
});

test("an experiment without a ledger shows explicit unavailable states, not zeros", async ({ page }) => {
  await signIn(page);
  const path = `/backtests/${EXPLORER_EXPERIMENT_NO_LEDGER}/trades`;
  await page.goto(path);
  await expect(page.getByText("The value over time is not available")).toBeVisible();
  await expect(page.locator('[title="NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT"]')).toHaveText(/run without saving its trades/);
  await expect(page.getByTestId("equity-chart")).toHaveCount(0);
  await expectAccessible(page);
  await page.goto(`${path}?view=trades`);
  await expect(page.getByText("No trades are saved for this backtest")).toBeVisible();
  await expect(page.locator('[title="NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT"]')).toHaveText(/run without saving its trades/);
  await expect(rows(page)).toHaveCount(0);
  await expectAccessible(page);
});

test("a backend outage renders unavailable states with a working retry; an unknown experiment is a 404", async ({ page }) => {
  await signIn(page);
  stub.setMode("unavailable");
  await page.goto(BASE);
  await expect(page.getByTestId("evidence-problem").first()).toHaveAttribute("data-state", "ERROR");
  await expect(page.getByRole("link", { name: "Retry" }).first()).toBeVisible();
  stub.setMode("populated");
  await page.getByRole("link", { name: "Retry" }).first().click();
  await expect(page.getByTestId("equity-chart")).toBeVisible();
  // A streamed (loading boundary) response is already 200 when notFound() fires, so assert the rendered state.
  await page.goto("/backtests/99999999-9999-4999-8999-999999999999/trades");
  await expect(page.getByText("This page could not be found")).toBeVisible();
  await expect(page.getByTestId("equity-chart")).toHaveCount(0);
  await page.goto("/backtests/not-a-uuid/trades");
  await expect(page.getByText("This page could not be found")).toBeVisible();
});

test("no action control exists and live trading stays disabled", async ({ page }) => {
  await signIn(page);
  await page.goto(`${BASE}/2`);
  await expect(page.getByRole("main").getByRole("button", { name: /execute|trade now|buy|sell|place order|approve/i })).toHaveCount(0);
  await expect(page.getByText("Live trading: disabled").first()).toBeVisible();
});

for (const theme of ["dark", "light"] as const) {
  for (const width of [390, 768, 1280]) {
    test(`responsive layout without clipping: ${theme} at ${width}px`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
      await page.setViewportSize({ width, height: 900 });
      await signIn(page);
      const failures: string[] = [];
      for (const [name, path] of [["explorer", BASE], ["list", LIST], ["time", TIME], ["detail", `${BASE}/2`], ["backtests", `/backtests?selected=${EXPLORER_EXPERIMENT}`], ["command-center", "/dashboard"]] as const) {
        await page.goto(path);
        await page.waitForLoadState("networkidle");
        await page.screenshot({ path: `${SCREENSHOTS}/${name}-${theme}-${width}.png`, fullPage: true });
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (overflow > 0) failures.push(`${name}: ${overflow}px`);
      }
      expect(failures, "pages that overflow horizontally").toEqual([]);
    });
  }
}

// ---- presentation: readable numbers, exact canonical values preserved --------------------------------------
const ledgerFixture = JSON.parse(readFileSync("e2e/support/fixtures/trade-explorer.ledger.json", "utf8")) as {
  trades: { trade_index: number; net_return: string; entry_price: string; entry_at: string }[];
};

test("returns are readable signed percentages; the exact canonical string is kept and copyable", async ({ page, context, baseURL }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: baseURL! });
  await signIn(page);
  await page.goto(LIST);
  let positive = 0;
  let negative = 0;
  for (const trade of ledgerFixture.trades.slice(0, 16)) {
    const row = page.locator(`[data-testid="ledger-section"] tr[data-trade-index="${trade.trade_index}"]`);
    if ((await row.count()) === 0) continue;
    const value = row.locator(".xv[data-exact]").last(); // net return is the last numeric column
    await expect(value).toHaveAttribute("data-exact", trade.net_return);
    const text = (await value.locator(".xv-text").innerText()).trim();
    expect(text, `trade ${trade.trade_index}`).toMatch(/^[+\u2212](<)?[\d,]+(\.\d+)?%$/);
    expect(text.length).toBeLessThanOrEqual(12);                        // readable, not 28 digits
    const sign = trade.net_return.startsWith("-") ? "negative" : "positive";
    await expect(value).toHaveAttribute("data-sign", sign);
    if (sign === "positive") positive += 1; else negative += 1;
    await expect(value.locator(".xv-text")).toHaveAttribute("title", `Exact: ${trade.net_return}`);
  }
  expect(positive).toBeGreaterThan(0);
  expect(negative).toBeGreaterThan(0);

  const first = ledgerFixture.trades[0];
  const copyButton = page.locator(`tr[data-trade-index="${first.trade_index}"] .xv[data-exact="${first.net_return}"] .xv-copy`);
  await copyButton.focus();
  await copyButton.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Copied exact net return" })).toHaveCount(1);
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(first.net_return);
});

test("prices keep sensible precision and timestamps are readable UTC with the original preserved", async ({ page }) => {
  await signIn(page);
  await page.goto(LIST);
  const trade = ledgerFixture.trades[0];
  const row = page.locator(`tr[data-trade-index="${trade.trade_index}"]`);
  const price = row.locator(`.xv[data-exact="${trade.entry_price}"] .xv-text`);
  const shown = (await price.innerText()).trim();
  expect(shown).toMatch(/^[\d,]+\.\d{2,8}$/);
  const time = row.locator(`time[datetime="${trade.entry_at}"]`);
  await expect(time).toHaveAttribute("title", `Recorded: ${trade.entry_at}`);
  expect((await time.innerText()).trim()).toMatch(/^\d{1,2} [A-Z][a-z]{2} \d{4}/);
});

test("trade detail lists every exact canonical value with a copy control", async ({ page }) => {
  await signIn(page);
  await page.goto(`${BASE}/2`);
  const details = page.locator("details", { hasText: "Exact recorded values" });
  await details.locator("summary").click();
  const trade = ledgerFixture.trades[2];
  await expect(details).toContainText(trade.net_return);
  await expect(details).toContainText(trade.entry_price);
  await expect(details).toContainText(trade.entry_at);
  expect(await details.getByRole("button", { name: /^Copy exact/ }).count()).toBeGreaterThanOrEqual(8);
});

test("the equity legend and summary use readable units with exact values on hover", async ({ page }) => {
  await signIn(page);
  await page.goto(BASE);
  const legend = page.getByTestId("equity-legend");
  await expect(legend).toContainText(/Value \d+\.\d{4}\u00d7/);
  await expect(legend).toContainText(/Below its peak [\u2212+]?[\d.]+%/);
  await expect(page.getByTestId("equity-summary").locator("dl > div", { hasText: "Largest fall from a peak" }).locator(".xv")).toHaveAttribute("data-sign", /^(negative|zero)$/);
});

test("pages have descriptive titles, unique landmarks and adequate target sizes (WCAG 2.2 AA)", async ({ page }) => {
  await signIn(page);
  await page.goto(BASE);
  await expect(page).toHaveTitle("Trade Explorer · Assay");
  for (const path of [BASE, TIME, LIST]) {
    await page.goto(path);
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa", "best-practice"]).analyze();
    expect(axe.violations.filter((v) => ["landmark-unique", "target-size"].includes(v.id)), path).toEqual([]);
  }
  await expect(rows(page).first()).toBeVisible();
  const short = await page.evaluate(() => [...document.querySelectorAll('[data-testid="ledger-section"] th a, main summary')]
    .map((e) => e.getBoundingClientRect().height).filter((h) => h < 24));
  expect(short).toEqual([]);
  await page.goto(`${BASE}/3`);
  await expect(page).toHaveTitle("Trade #3 · Assay");
});

for (const theme of ["dark", "light"] as const) {
  test(`explorer and trade detail pass accessibility checks (contrast included) in the ${theme} theme`, async ({ page, context, baseURL }) => {
    await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
    await signIn(page);
    for (const path of [BASE, LIST, TIME, `${BASE}/2`]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await expectAccessible(page);
    }
  });
}
