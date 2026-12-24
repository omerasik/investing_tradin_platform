import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// The ledger against an invented store of closing prices: 300 sessions, plus 1 % on every fifth, 2 for 1 on the 101st from the end.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/portfolio-performance";
let entry = 0;

async function write(page: Page, body: Record<string, unknown>) {
  const answer = await page.request.post("/api/personal-portfolios", { data: { ...body, idempotency_key: `performance-${Date.now()}-${entry++}` }, headers: { origin: "http://127.0.0.1:3003" } });
  expect(answer.ok(), await answer.text()).toBe(true);
  return answer.json();
}

test("a portfolio on recorded closing prices: refused split, return, fund, gaps", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  const { portfolio_id: id } = await write(page, { action: "create_portfolio", name: "Prices", base_currency: "USD" });
  const add = (transaction_type: string, trade_date: string, more: Record<string, string | number>) =>
    write(page, { action: "record_transaction", portfolio_id: id, transaction_type, trade_date, ...more });
  // Entries older than the prices: the return starts at the first recorded close.
  await add("DEPOSIT", "2024-01-02", { amount: "10000" });
  await add("BUY", "2024-01-02", { instrument_id: "E2E:ZZHIST", quantity: "100", price: "100", fee: "0" });
  await page.goto(`/portfolios?selected=${id}`);
  const panel = page.getByTestId("performance");
  await expect(panel.getByText("Invented prices")).toBeVisible();
  // The source knows a split that the ledger does not: no figure, and the entry to make.
  const problem = panel.getByTestId("performance-problem");
  await expect(problem).toContainText("ZZHIST was split on");
  await expect(problem).toContainText("2 new shares for each old one");
  await expect(panel.getByTestId("time-return")).toHaveCount(0);
  await expect(page.getByTestId("recorded-split")).toContainText("The recorded price of ZZHIST is not used");
  await expect(page.getByTestId("overview")).toContainText("Needs one more price");
  await panel.screenshot({ path: `${SHOTS}/performance-split.png` });

  const told = /split on (.+?) \(/.exec((await problem.textContent()) ?? "")?.[1] ?? "";
  const splitDay = new Date(`${told} UTC`).toISOString().slice(0, 10);
  await add("SPLIT", splitDay, { instrument_id: "E2E:ZZHIST", split_new: 2, split_old: 1 });
  await page.reload();
  // Nothing was typed: the portfolio is worth its newest recorded close.
  await expect(page.getByTestId("recorded-split")).toHaveCount(0);
  await expect(page.getByTestId("holding-ZZHIST")).toContainText("recorded");
  await expect(page.getByTestId("evidence-note")).toContainText("(invented), not live prices");
  // 59 rises of 1 % from the first close to the last.
  const growth = 1.01 ** 59;
  await expect(panel.getByTestId("time-return")).toContainText(`+${((growth - 1) * 100).toFixed(2)}%`);
  await expect(panel.getByTestId("time-return")).toContainText("a year");
  await expect(panel.getByTestId("deepest-fall")).toContainText("None");
  await expect(panel.getByTestId("funds-table").getByRole("row", { name: /ZZFLAT/ })).toContainText("0.00%");
  await expect(panel.getByTestId("performance-notes")).toContainText("Your entries began before the recorded prices.");
  await expect(panel.getByTestId("growth-line")).toBeVisible();
  await expect(panel.getByTestId("closes-table").getByRole("row", { name: /ZZHIST/ })).toContainText("200");
  await panel.getByText("Day by day").click();
  await expect(panel.getByTestId("days-table").getByRole("row")).toHaveCount(61);

  // One holding and no cash: it makes all of the movement.
  const risk = page.getByTestId("risk");
  await expect(risk.getByTestId("risk-table").getByRole("row")).toHaveCount(2);
  await expect(risk.getByTestId("risk-table").getByRole("row", { name: /ZZHIST/ })).toContainText("100.00%");
  await expect(risk.getByTestId("risk-volatility")).toContainText("%");
  await expect(risk.getByTestId("risk-worst")).toContainText("No losing day");

  // Money that stays in cash lowers what the portfolio earns from then on, and shows as a holding that does not move.
  const before = await panel.getByTestId("time-return").textContent();
  await add("DEPOSIT", splitDay, { amount: "5000" });
  await page.reload();
  await expect(panel.getByTestId("closing-value")).toContainText("USD");
  expect(await panel.getByTestId("time-return").textContent()).not.toBe(before);
  await expect(risk.getByTestId("risk-table").getByRole("row", { name: /Cash/ })).toContainText("0.00%");
  const audit = await new AxeBuilder({ page }).include('[data-testid="performance"]').include('[data-testid="risk"]').analyze();
  expect(audit.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
  await panel.screenshot({ path: `${SHOTS}/performance.png` });
  await risk.screenshot({ path: `${SHOTS}/risk.png` });
  await page.setViewportSize({ width: 390, height: 844 });
  await panel.screenshot({ path: `${SHOTS}/performance-narrow.png` });
  await risk.screenshot({ path: `${SHOTS}/risk-narrow.png` });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

  // A holding without recorded prices leaves the days empty from its purchase on.
  await add("BUY", splitDay, { instrument_id: "E2E:ZZSTK", quantity: "1", price: "10", fee: "0" });
  await page.reload();
  await expect(panel.getByTestId("performance-problem")).toContainText("no recorded price of ZZSTK");
  await expect(panel.getByTestId("closes-table").getByRole("row", { name: /ZZSTK/ })).toContainText("No price");
  await expect(risk.getByTestId("risk-problem")).toContainText("ZZSTK");
});
