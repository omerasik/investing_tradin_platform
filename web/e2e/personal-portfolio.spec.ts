import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// One focused workflow against the real stack: create -> deposit -> buy -> buy -> sell -> reload -> price -> reconcile -> void.
// Expected figures are computed independently below from the typed inputs (weighted-average cost, fees capitalised).
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PORTFOLIO_SCREENSHOT_DIR ?? "test-results/portfolio-screens";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}
async function record(page: Page, f: Record<string, string>) {
  await page.getByTestId("tx-type").selectOption(f.type);
  await page.getByTestId("tx-date").fill(f.date);
  if (f.amount) await page.getByTestId("tx-amount").fill(f.amount);
  if (f.instrument) await page.getByTestId("tx-instrument").selectOption({ label: f.instrument });
  if (f.splitNew) {
    await page.getByTestId("tx-split-new").fill(f.splitNew);
    await page.getByTestId("tx-split-old").fill(f.splitOld);
  }
  if (f.qty) {
    await page.getByTestId("tx-quantity").fill(f.qty);
    await page.getByTestId("tx-price").fill(f.price);
    await page.getByTestId("tx-fee").fill(f.fee ?? "");
  }
  await page.getByTestId("tx-submit").click();
  await expect(page.getByTestId("tx-ok")).toBeVisible();
}

test("create portfolio, record purchases and a sale, reload, reconcile, value, void", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  // the write boundary refuses an unauthenticated browser session before anything reaches the API
  const anon = await page.request.post("/api/personal-portfolios", { data: { action: "create_portfolio", name: "x", base_currency: "USD", idempotency_key: "anon" }, headers: { origin: "http://127.0.0.1:3003" }, maxRedirects: 0 });
  expect([401, 403, 307, 302]).toContain(anon.status());
  await signIn(page);
  await page.goto("/portfolios");
  await expect(page.getByTestId("portfolio-empty")).toBeVisible();

  // currency must be explicit
  await page.getByTestId("portfolio-name").fill("Long-term");
  await page.getByTestId("create-portfolio").click();
  await expect(page.getByTestId("create-error")).toContainText("base currency");
  await page.getByTestId("portfolio-currency").fill("USD");
  await page.getByTestId("create-portfolio").click();
  await expect(page.getByTestId("overview")).toBeVisible();

  const day = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);
  await record(page, { type: "DEPOSIT", date: day(10), amount: "10000" });
  await record(page, { type: "BUY", date: day(9), instrument: "ZZSTK · COMMON_STOCK", qty: "10", price: "150.25", fee: "1.50" });
  await record(page, { type: "BUY", date: day(8), instrument: "ZZSTK · COMMON_STOCK", qty: "5", price: "160.10", fee: "1" });
  await record(page, { type: "BUY", date: day(7), instrument: "ZZETF · ETF", qty: "20", price: "50", fee: "0" });
  await record(page, { type: "SELL", date: day(6), instrument: "ZZSTK · COMMON_STOCK", qty: "7", price: "170.333", fee: "1.25" });

  // rejected: oversell leaves the ledger unchanged
  await page.getByTestId("tx-type").selectOption("SELL");
  await page.getByTestId("tx-instrument").selectOption({ label: "ZZSTK · COMMON_STOCK" });
  await page.getByTestId("tx-quantity").fill("9");
  await page.getByTestId("tx-price").fill("1");
  await page.getByTestId("tx-submit").click();
  await expect(page.getByTestId("tx-error")).toContainText("sell exceeds held quantity");

  // Independent reference: cost 1504 + 801.5 = 2305.5 for 15 sh; sell 7 removes 2305.5*7/15 = 1075.9; ZZSTK left 8 sh cost 1229.6
  await page.reload();
  const stk = page.getByTestId("holding-ZZSTK");
  await expect(stk).toContainText("8");
  await expect(stk).toContainText("1,229.60");
  await expect(page.getByTestId("holding-ZZETF")).toContainText("1,000.00");
  // value unavailable until every holding is user-priced
  await expect(page.getByTestId("overview")).toContainText("Unavailable");
  await expect(page.getByTestId("allocation-unavailable")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/partial.png`, fullPage: true });

  for (const [inst, price] of [["ZZSTK", "180"], ["ZZETF", "52"]]) {
    await page.getByTestId("val-instrument").selectOption({ label: inst });
    await page.getByTestId("val-price").fill(price);
    await page.getByTestId("val-submit").click();
    await expect(page.getByTestId("val-price")).toHaveValue("");
  }
  // cash = 10000 - 2305.5 - 1000 + (7*170.333 - 1.25 = 1191.081) = 7885.581; value = 8*180 + 20*52 = 2480
  await page.reload();
  await expect(page.getByTestId("overview")).toContainText("10,365.58");
  await expect(page.getByTestId("alloc-e2e_zzstk")).toBeVisible();
  await expect(page.getByTestId("concentration")).toBeVisible();
  await expect(page.getByTestId("evidence-note")).toContainText("not broker- or market-verified");
  await expect(stk).toContainText("unverified");
  const axe = await new AxeBuilder({ page }).analyze();
  expect(axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; localStorage.setItem("theme", t); }, theme);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.screenshot({ path: `${SHOTS}/desktop-${theme}.png`, fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${SHOTS}/mobile-${theme}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });

  // void the ETF buy -> holding disappears, row stays in history as voided
  await page.getByTestId("history-table").getByRole("row", { name: /BUY.*ZZETF/ }).getByRole("button", { name: "Void" }).click();
  await page.getByTestId("void-submit").click();
  await expect(page.getByText("A reason is required")).toBeVisible();
  await page.getByTestId("void-reason").fill("entered in error");
  await page.getByTestId("void-submit").click();
  await expect(page.getByTestId("holding-ZZETF")).toHaveCount(0);
  await expect(page.getByText("Voided: entered in error")).toBeVisible();

  // Income and a split. ZZSTK: 8 shares, cost 1229.6. Cash with the ETF buy voided = 8885.581.
  // + 2.55 dividend + 0.37 interest - 4 fee = 8884.501; split 3:1 -> 24 shares, cost unchanged; 180 was entered
  // today, the day of the split, so it is a price of new shares: 24 * 180 + 8884.501 = 13204.501.
  await record(page, { type: "DIVIDEND", date: day(3), instrument: "ZZSTK · COMMON_STOCK", amount: "2.55" });
  await record(page, { type: "INTEREST", date: day(3), amount: "0.37" });
  await record(page, { type: "FEE", date: day(3), amount: "4" });
  await record(page, { type: "SPLIT", date: day(0), instrument: "ZZSTK · COMMON_STOCK", splitNew: "3", splitOld: "1" });
  await page.reload();
  await expect(page.getByTestId("overview")).toContainText("8,884.50");
  await expect(page.getByTestId("overview")).toContainText("13,204.50");
  await expect(stk).toContainText("24");
  await expect(stk).toContainText("1,229.60");
  await expect(page.getByTestId("tx-SPLIT")).toContainText("SPLIT 3:1");
  await page.getByTestId("tx-type").selectOption("SPLIT");
  await page.screenshot({ path: `${SHOTS}/income.png`, fullPage: true });
});
