import { expect, test } from "@playwright/test";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";

test("Module 1B synthetic demo auto-discovers every read-only workspace", async ({ browser }) => {
  const context = await browser.newContext({
    baseURL: process.env.DASHBOARD_URL ?? "http://127.0.0.1:3001",
    extraHTTPHeaders: {},
  });
  const page = await context.newPage();

  await page.goto("/");
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await expect(page.getByText("Live trading: disabled", { exact: true })).toBeVisible();
  await page.goto("/system");
  await expect(page.getByRole("heading", { name: "System status", level: 1 })).toBeVisible();
  for (const [part, state] of [
    ["provider-authorization", "Registered"], ["dataset", "Stored"], ["features", "Recorded"], ["signals", "Recorded"], ["scorecard", "Recorded"],
    ["regime", "Recorded"], ["portfolio-construction", "Recorded"], ["news", "Waits for permission"], ["live-trading", "Off"],
  ] as const) {
    await expect(page.locator(`[data-part="${part}"]`)).toContainText(state);
  }
  await expect(page.getByRole("button", { name: /execute|submit|buy|sell/i })).toHaveCount(0);

  // Every workspace opens on a recorded item without any setting. Where other tests may have written a newer record
  // into the same database, the demo record is found by a filter: being the newest is not a promise.
  for (const [path, record, text] of [
    ["/features", "Selected feature", "Recorded as demo_"], ["/strategies", "Strategy details", "Synthetic"], ["/backtests", "Backtest details", "module1b-demo-evidence-v1"],
    ["/scorecards", "Scorecard details", "Synthetic"], ["/regimes", "Regime details", "Synthetic"], ["/investments", "Thesis details", "Synthetic"],
    ["/signals?instrument=DEMO:XNAS:DEMO_EQ_A", "Signal details", "DEMO"], ["/risk", "Risk decision details", "The order was allowed"], ["/paper", "Paper order details", "Paper only"],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole("article", { name: record }), path).toContainText(text);
    await expect(page.getByRole("button", { name: /execute|buy|sell/i }), path).toHaveCount(0);
  }
  await page.goto("/news");
  await expect(page.getByRole("region", { name: "Events" })).toContainText("Demo issuer retracts fictional guidance");
  await expect(page.getByText("This is not a live feed", { exact: false })).toBeVisible();
  await page.goto("/operations");
  await expect(page.getByText("postgres-availability")).toBeVisible();
  await expect(page.getByText("Only the measured value shows what it did reach.", { exact: false })).toBeVisible();

  await page.goto("/portfolio");
  await expect(page.getByRole("region", { name: "Limits applied" }).getByText("Reduced to review limit")).toBeVisible();
  await expect(page.getByRole("button", { name: /execute|submit|buy|sell|apply.*portfolio|rebalance/i })).toHaveCount(0);

  await context.close();
});
