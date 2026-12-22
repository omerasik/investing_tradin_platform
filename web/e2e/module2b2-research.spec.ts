import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

test.describe("Module 2B-2 Professional Research, Backtest, Scorecard & Signal Workspaces", () => {
  test("/strategies workspace renders discovery, synthetic classification, the recorded rules, and no control that runs or trades anything", async ({
    browser,
  }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/strategies");
    await expect(page).toHaveURL(/\/strategies/);
    await expect(page.getByRole("heading", { name: "Strategies", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Strategy versions" })).toBeVisible();
    await expect(page.getByLabel("Strategy filters")).toBeVisible();
    await expect(page.getByText("Every one is for research only: none can trade.")).toBeVisible();

    // Module 1B seed data is entirely synthetic and no real market-data provider is
    // authorized on this platform: demo evidence must be marked synthetic, never real.
    await expect(page.locator('main [data-evidence-class="SYNTHETIC"]').first()).toBeVisible();
    await expect(page.locator('main [data-evidence-class="REAL"]')).toHaveCount(0);
    const record = page.getByRole("article", { name: "Strategy details" });
    await expect(record.getByRole("heading", { name: "When it should not work" })).toBeVisible();
    // The demo contract stores no rules, so the page says so instead of describing any.
    await expect(record).toContainText("recorded without its entry, exit and sizing rules");
    await expect(record.getByRole("link", { name: "Backtests" })).toHaveAttribute("href", /\/backtests\?strategy_id=/);
    await expect(page.locator("main form")).toHaveCount(1);

    await expect(page.getByRole("button", { name: /execute|trade|buy|sell|order/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/backtests workspace renders experiment discovery, dataset and cost model, validation state and links to the trades, without execution", async ({
    browser,
  }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/backtests");
    await expect(page).toHaveURL(/\/backtests/);
    await expect(page.getByRole("heading", { name: "Backtests", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Recorded tests" })).toBeVisible();
    await expect(page.getByLabel("Backtest filters")).toBeVisible();
    await expect(page.getByText("It is not a promise.")).toBeVisible();

    const record = page.getByRole("article", { name: "Backtest details" });
    await expect(record.getByRole("heading", { name: "Can it be trusted?" })).toBeVisible();
    await expect(record).toContainText("demo-cost-model-v1");
    await expect(record).toContainText("+3.00%");
    // The seed records no Sharpe ratio; a missing value is never shown as zero.
    await expect(record.locator("dt", { hasText: "Sharpe" }).locator("xpath=following-sibling::dd")).toHaveText("Not recorded");
    await expect(record.getByTestId("open-trade-explorer")).toHaveAttribute("href", /\/backtests\/[0-9a-f-]{36}\/trades/);

    // Module 1B seed data is entirely synthetic and no real market-data provider is
    // authorized on this platform: demo evidence must be marked synthetic, never real.
    await expect(page.locator('main [data-evidence-class="SYNTHETIC"]').first()).toBeVisible();
    await expect(page.locator('main [data-evidence-class="REAL"]')).toHaveCount(0);
    // The only form is the filter: no test can be started from here.
    await expect(page.locator("main form")).toHaveCount(1);

    await expect(page.getByRole("button", { name: /execute|trade|buy|sell|order|approve.*live/i })).toHaveCount(0);
    await expect(page.getByText("AUTO_APPROVED LIVE")).toHaveCount(0);

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/scorecards workspace renders all required metric groups and keeps measured, assumed and missing evidence apart", async ({
    browser,
  }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/scorecards");
    await expect(page).toHaveURL(/\/scorecards/);
    await expect(page.getByRole("heading", { name: "Scorecards", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Evaluations" })).toBeVisible();
    await expect(page.getByLabel("Scorecard filters")).toBeVisible();
    await expect(page.getByText("There is no overall score")).toBeVisible();

    const record = page.getByRole("article", { name: "Scorecard details" });
    await expect(record.getByRole("heading", { name: "How complete the evidence is" })).toBeVisible();
    await expect(record.getByRole("region", { name: "Performance", exact: true })).toBeVisible();
    await expect(record.locator('[data-evidence-state="MEASURED"]').first()).toBeVisible();
    // A group without any metric is named as an open question, never hidden.
    await expect(record.locator('[data-metric-group="ROBUSTNESS"]').first()).toBeVisible();

    // Module 1B seed data is entirely synthetic and no real market-data provider is
    // authorized on this platform: demo evidence must be marked synthetic, never real.
    await expect(page.locator('main [data-evidence-class="SYNTHETIC"]').first()).toBeVisible();
    await expect(page.locator('main [data-evidence-class="REAL"]')).toHaveCount(0);

    await expect(page.getByRole("button", { name: /execute|trade|buy|sell|order/i })).toHaveCount(0);

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/signals workspace renders signal list, lifecycle, contradictions, and the not-an-order boundary with no execution controls", async ({
    browser,
  }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/signals");
    await expect(page).toHaveURL(/\/signals/);
    await expect(page.getByRole("heading", { name: "Signals", level: 1 })).toBeVisible();
    await expect(page.getByText("A signal is not an order: nothing on this page can place one.")).toBeVisible();

    await expect(page.getByRole("region", { name: "Recorded signals" })).toBeVisible();
    await expect(page.getByLabel("Signal filters")).toBeVisible();
    const record = page.getByRole("article", { name: "Signal details" });
    await expect(record.getByRole("heading", { name: "What speaks against it" })).toBeVisible();
    await expect(record.getByRole("heading", { name: "History" })).toBeVisible();

    // Module 1B seed data is entirely synthetic and no real market-data provider is
    // authorized on this platform: demo evidence must be marked synthetic, never real.
    await expect(page.locator('main [data-evidence-class="REAL"]')).toHaveCount(0);
    // The newest signal may belong to another fixture in a shared database, so the demo's own is opened by its instrument.
    await page.goto("/signals?instrument=DEMO%3AXNAS%3ADEMO_EQ_A");
    await expect(record.locator('[data-evidence-class="SYNTHETIC"]')).toBeVisible();
    await expect(page.locator('main [data-evidence-class="REAL"]')).toHaveCount(0);
    // A validated signal is not the same claim as real data.
    await page.goto("/signals?status=VALIDATED&instrument=DEMO%3AXNAS%3ADEMO_EQ_A");
    await expect(record.locator('[data-evidence-class="SYNTHETIC"]')).toBeVisible();
    await expect(page.locator('main [data-evidence-class="REAL"]')).toHaveCount(0);

    await expect(page.getByRole("button", { name: /execute|trade|buy|sell|order/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });
});
