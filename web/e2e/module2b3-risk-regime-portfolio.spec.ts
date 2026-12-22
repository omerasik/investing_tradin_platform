import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

test.describe("Module 2B-3 Risk, Regime & Portfolio Workspaces", () => {
  test("/risk workspace renders the decision ledger, reservation evidence, policy limits, and no risk override", async ({ browser }) => {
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

    await page.goto("/risk");
    await expect(page).toHaveURL(/\/risk/);
    await expect(page.getByRole("heading", { name: "Risk decisions", level: 1 })).toBeVisible();
    await expect(page.getByLabel("Risk decision filters")).toBeVisible();

    // Module 1B demo evidence seeds one approved and one rejected risk decision.
    const list = page.getByRole("region", { name: "Decisions" });
    await expect(list.locator('[data-state="APPROVED"]').first()).toBeVisible();
    await expect(list.locator('[data-state="REJECTED"]').first()).toBeVisible();
    await expect(list).toContainText("paper-only approved");
    await expect(list).toContainText("synthetic blocked risk decision");

    const record = page.getByRole("article", { name: "Risk decision details" });
    await expect(record.getByRole("heading", { name: "Reasons" })).toBeVisible();
    await expect(record.getByRole("heading", { name: "Limits in force" })).toBeVisible();
    await expect(record).toContainText("Nothing was set aside.");

    const boundary = page.getByRole("status", { name: "Paper trading boundary" });
    await expect(boundary).toContainText("Paper only. No broker, no real order, no real money.");
    await expect(page.getByText("No decision can be overridden here.")).toBeVisible();

    // "Apply" is a GET-only discovery-filter submit, not a mutation control.
    await expect(page.getByRole("button", { name: /override|increase|release|reserve|approve|execute/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/regimes workspace renders discovery, probabilities, uncertainty, and risk effects with no risk-increase control", async ({ browser }) => {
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

    await page.goto("/regimes");
    await expect(page).toHaveURL(/\/regimes/);
    await expect(page.getByRole("heading", { name: "Market regimes", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Model runs" })).toBeVisible();
    await expect(page.getByLabel("Regime filters")).toBeVisible();

    const record = page.getByRole("article", { name: "Regime details" });
    await expect(record.getByRole("group", { name: /probability distribution/i }).first()).toBeVisible();
    await expect(record).toContainText("Uncertainty: 20%");
    const effect = record.getByRole("region", { name: "Effect on risk" });
    await expect(effect).toContainText("0.75×");
    await expect(effect).not.toContainText("Breaks the rule");
    await expect(page.getByText("may lower or block risk. It can never raise a risk limit.")).toBeVisible();
    // "Apply" is a GET-only discovery-filter submit, not a risk-increase control.
    await expect(page.getByRole("button", { name: /increase|override|execute/i })).toHaveCount(0);
    const regimeApplyButtons = page.getByRole("button", { name: /apply/i });
    await expect(regimeApplyButtons).toHaveCount(1);
    await expect(regimeApplyButtons.first()).toHaveText("Apply");

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/portfolio workspace renders requested-to-review allocation flow, constraints, and independent risk gate with no execution control", async ({ browser }) => {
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

    await page.goto("/portfolio");
    await expect(page).toHaveURL(/\/portfolio/);
    await expect(page.getByRole("heading", { name: "Portfolio construction", level: 1 })).toBeVisible();
    await expect(page.getByRole("region", { name: "Construction runs" })).toBeVisible();
    await expect(page.getByLabel("Portfolio construction filters")).toBeVisible();
    await expect(page.getByText("For review only: nothing here can apply, rebalance or trade.")).toBeVisible();

    const record = page.getByRole("article", { name: "Portfolio construction details" });
    const flow = record.getByRole("group", { name: /asked for and allowed/ }).first();
    await expect(flow).toContainText("60.00%");
    await expect(flow).toContainText("45.00%");
    await expect(record.getByRole("heading", { name: "Limits applied" })).toBeVisible();
    await expect(record.getByRole("heading", { name: "Separate risk gate" })).toBeVisible();
    await expect(record.getByText("May be reviewed").first()).toBeVisible();
    await expect(record).toContainText("It is never an approval to trade.");
    // Inputs this run never recorded stay missing; they are not shown as zero.
    await record.getByText("Inputs behind this").first().click();
    await expect(record.locator("dt", { hasText: "Risk budget" }).locator("xpath=following-sibling::dd")).toHaveText("Not recorded");

    // "Apply" is a GET-only discovery-filter submit, not an execution control.
    await expect(page.getByRole("button", { name: /execute|rebalance|buy|sell|order/i })).toHaveCount(0);
    const portfolioApplyButtons = page.getByRole("button", { name: /apply/i });
    await expect(portfolioApplyButtons).toHaveCount(1);
    await expect(portfolioApplyButtons.first()).toHaveText("Apply");
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });
});
