import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// The rebalance planner on a real stored portfolio. Expected figures are worked out by hand from the entries below.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.REBALANCE_SCREENSHOT_DIR ?? "test-results/rebalance-screens";
const origin = "http://127.0.0.1:3003";

async function write(page: Page, body: Record<string, unknown>) {
  const response = await page.request.post("/api/personal-portfolios", { headers: { origin }, data: { ...body, idempotency_key: `rebalance-${Math.random().toString(36).slice(2)}-${Date.now()}` } });
  expect(response.ok(), await response.text()).toBe(true);
  return response.json();
}

test("plan trades toward the owner's targets, with and without sales", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  expect((await page.request.post("/api/rebalance", { data: {}, headers: { origin }, maxRedirects: 0 })).status()).toBe(401);
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  expect((await page.request.post("/api/rebalance", { data: {}, headers: { origin: "http://elsewhere.example" } })).status()).toBe(403);

  // 1000 paid in; 6 at 100 and 4 at 50 bought: 600, 200 and 200 in cash.
  const day = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);
  await write(page, { action: "create_portfolio", name: "Rebalance check", base_currency: "USD" });
  await page.goto("/portfolios");
  const id = await page.getByTestId("portfolio-select").locator("option", { hasText: "Rebalance check" }).getAttribute("value");
  await write(page, { action: "record_transaction", portfolio_id: id, transaction_type: "DEPOSIT", trade_date: day(5), amount: "1000" });
  for (const [instrument_id, quantity, price] of [["E2E:ZZSTK", "6", "100"], ["E2E:ZZETF", "4", "50"]])
    await write(page, { action: "record_transaction", portfolio_id: id, transaction_type: "BUY", trade_date: day(4), instrument_id, quantity, price, fee: "0" });
  await page.goto(`/portfolios/rebalance?selected=${id}`);
  await expect(page.getByTestId("rebalance-unpriced")).toContainText("ZZETF");
  for (const [instrument_id, price] of [["E2E:ZZSTK", "100"], ["E2E:ZZETF", "50"]])
    await write(page, { action: "record_valuation", portfolio_id: id, instrument_id, price, as_of: day(0) });

  // Reached from the portfolio itself. Nothing the owner must decide is filled in.
  await page.goto(`/portfolios?selected=${id}`);
  await page.getByTestId("plan-rebalance").click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Rebalance Rebalance check");
  await expect(page.getByTestId("rebalance-missing")).toContainText("New money, Trading cost");
  await expect(page.getByTestId("target-sum")).toContainText("0%");

  const names = await page.locator("fieldset legend").allTextContents();
  const target = (symbol: string) => page.getByTestId(`holdings.${names.indexOf(symbol)}.target_percent`);
  await page.getByTestId("new_money").fill("0");
  await page.getByTestId("cost_percent").fill("0");
  await page.getByTestId("cash_target_percent").fill("0");
  await target("ZZSTK").fill("50");
  await target("ZZETF").fill("40");
  await expect(page.getByTestId("rebalance-refused")).toContainText("add up to 90 percent");
  await target("ZZETF").fill("50");
  // Free cash only: all 200 buys 4 of the fund, 60% and 40%. With sales: 1 share goes, 6 of the fund come.
  await expect(page.getByTestId("plan-buy-ZZSTK")).toContainText("Nothing");
  await expect(page.getByTestId("plan-buy-ZZETF")).toContainText("Buy 4");
  await expect(page.getByTestId("plan-buy-summary")).toContainText("from 30.00% to 10.00%");
  await expect(page.getByTestId("plan-both-ZZSTK")).toContainText("Sell 1");
  await expect(page.getByTestId("plan-both-ZZETF")).toContainText("Buy 6");
  await expect(page.getByTestId("plan-both-summary")).toContainText("to 0.00%");

  // Something not held yet: 250 of a new fund at 30 in whole units is 8 units.
  await page.getByTestId("add-holding").click();
  await page.getByTestId("holdings.2.name").fill("NEWFUND");
  await page.getByTestId("holdings.2.price").fill("30");
  await page.getByTestId("holdings.2.target_percent").fill("25");
  await page.getByTestId("holdings.2.whole_units").check();
  await target("ZZETF").fill("25");
  await expect(page.getByTestId("plan-both-NEWFUND")).toContainText("Buy 8");

  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    await page.evaluate(() => Promise.all(document.getAnimations().map((animation) => animation.finished)));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(axe.violations).toEqual([]);
    for (const width of [1280, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await page.screenshot({ path: `${SHOTS}/${theme}-${width}.png`, fullPage: true });
    }
    await page.setViewportSize({ width: 1280, height: 900 });
  }
  await page.getByRole("button", { name: "Remove NEWFUND" }).click();
  await expect(page.getByTestId("rebalance-refused")).toContainText("add up to 75 percent");
  await page.goto("/portfolios/rebalance?selected=unknown");
  await expect(page.getByText("This portfolio could not be read")).toBeVisible();
});
