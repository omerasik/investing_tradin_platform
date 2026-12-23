import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// One focused workflow against the real stack: create -> deposit -> buy -> buy -> sell -> reload -> price -> reconcile -> void.
// Expected figures are computed independently below from the typed inputs (weighted-average cost, fees capitalised).
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PORTFOLIO_SCREENSHOT_DIR ?? "test-results/portfolio-screens";

const day = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}
async function record(page: Page, f: Record<string, string>) {
  if (!(await page.getByTestId("transaction-form").isVisible())) await page.getByTestId("record-toggle").click();
  await page.getByTestId(`tx-type-${f.type}`).click();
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

  await record(page, { type: "DEPOSIT", date: day(10), amount: "10000" });
  await record(page, { type: "BUY", date: day(9), instrument: "ZZSTK (Common stock)", qty: "10", price: "150.25", fee: "1.50" });
  await record(page, { type: "BUY", date: day(8), instrument: "ZZSTK (Common stock)", qty: "5", price: "160.10", fee: "1" });
  await record(page, { type: "BUY", date: day(7), instrument: "ZZETF (ETF)", qty: "20", price: "50", fee: "0" });
  await record(page, { type: "SELL", date: day(6), instrument: "ZZSTK (Common stock)", qty: "7", price: "170.333", fee: "1.25" });

  // rejected: oversell leaves the ledger unchanged
  await page.getByTestId("tx-type-SELL").click();
  await page.getByTestId("tx-instrument").selectOption({ label: "ZZSTK (Common stock)" });
  await page.getByTestId("tx-quantity").fill("9");
  await page.getByTestId("tx-price").fill("1");
  await expect(page.getByTestId("tx-total")).toContainText("9.00 USD");
  await page.getByTestId("tx-submit").click();
  await expect(page.getByTestId("tx-error")).toContainText("did not hold that many");

  // Independent reference: cost 1504 + 801.5 = 2305.5 for 15 sh; sell 7 removes 2305.5*7/15 = 1075.9; ZZSTK left 8 sh cost 1229.6
  await page.reload();
  // the history shows what each trade cost or brought in, fee included
  await expect(page.getByTestId("history-table").getByRole("row", { name: /Sell.*ZZSTK/ })).toContainText("1,191.08");
  const stk = page.getByTestId("holding-ZZSTK");
  await expect(stk).toContainText("8");
  await expect(stk).toContainText("1,229.60");
  await expect(page.getByTestId("holding-ZZETF")).toContainText("1,000.00");
  // value unavailable until every holding is user-priced
  await expect(page.getByTestId("overview")).toContainText("Needs 2 more prices");
  await expect(page.getByTestId("allocation-unavailable")).toBeVisible();
  await expect(page.getByTestId("money-return")).toContainText("Enter a price for every holding");
  await page.screenshot({ path: `${SHOTS}/partial.png`, fullPage: true });

  for (const [inst, price] of [["ZZSTK", "180"], ["ZZETF", "52"]]) {
    await page.getByTestId(`price-${inst}`).click();
    await page.getByTestId("val-price").fill(price);
    await page.getByTestId("val-submit").click();
    await expect(page.getByTestId("val-price")).toHaveCount(0);
  }
  // cash = 10000 - 2305.5 - 1000 + (7*170.333 - 1.25 = 1191.081) = 7885.581; value = 8*180 + 20*52 = 2480
  await page.reload();
  await expect(page.getByTestId("overview")).toContainText("10,365.58");
  await expect(page.getByTestId("alloc-e2e_zzstk")).toBeVisible();
  await expect(page.getByTestId("concentration")).toBeVisible();
  await expect(page.getByTestId("evidence-note")).toContainText("not broker- or market-verified");
  await expect(stk.getByTitle(/unverified/)).toBeVisible();
  const axe = await new AxeBuilder({ page }).analyze();
  expect(axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; localStorage.setItem("theme", t); }, theme);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `${SHOTS}/desktop-${theme}.png`, fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `${SHOTS}/mobile-${theme}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });

  // voiding the deposit would leave the purchases unpaid: refused in words, ledger unchanged
  await page.getByTestId("tx-DEPOSIT").getByRole("button", { name: "Void" }).click();
  await page.getByTestId("void-reason").fill("wrong");
  await page.getByTestId("void-submit").click();
  await expect(page.getByText(/A later transaction depends on this one/)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  // void the ETF buy -> holding disappears, row stays in history as voided
  await page.getByTestId("history-table").getByRole("row", { name: /Buy.*ZZETF/ }).getByRole("button", { name: "Void" }).click();
  await page.getByTestId("void-submit").click();
  await expect(page.getByText("A reason is required")).toBeVisible();
  await page.getByTestId("void-reason").fill("entered in error");
  await page.getByTestId("void-submit").click();
  await expect(page.getByTestId("holding-ZZETF")).toHaveCount(0);
  await expect(page.getByTestId("history-table").getByRole("row", { name: /ZZETF.*Voided.*entered in error/ })).toBeVisible();

  // Income and a split. ZZSTK: 8 shares, cost 1229.6. Cash with the ETF buy voided = 8885.581.
  // + 2.55 dividend + 0.37 interest - 4 fee = 8884.501; split 3:1 -> 24 shares, cost unchanged; 180 was entered
  // today, the day of the split, so it is a price of new shares: 24 * 180 + 8884.501 = 13204.501.
  await record(page, { type: "DIVIDEND", date: day(3), instrument: "ZZSTK (Common stock)", amount: "2.55" });
  await record(page, { type: "INTEREST", date: day(3), amount: "0.37" });
  await record(page, { type: "FEE", date: day(3), amount: "4" });
  await record(page, { type: "SPLIT", date: day(0), instrument: "ZZSTK (Common stock)", splitNew: "3", splitOld: "1" });
  await page.reload();
  await expect(page.getByTestId("overview")).toContainText("8,884.50");
  await expect(page.getByTestId("overview")).toContainText("13,204.50");
  // one deposit of 10000, ten days ago: 13204.501 / 10000 - 1; too short for a yearly rate
  await expect(page.getByTestId("money-return")).toContainText("+32.05%");
  await expect(page.getByTestId("money-return")).not.toContainText("a year");
  await expect(stk).toContainText("24");
  await expect(stk).toContainText("1,229.60");
  await expect(page.getByTestId("tx-SPLIT")).toContainText("Split 3 for 1");
  await page.getByTestId("record-toggle").click();
  await page.getByTestId("tx-type-SPLIT").click();
  await page.screenshot({ path: `${SHOTS}/income.png`, fullPage: true });
});

test("add up portfolios of two currencies: a missing rate blocks the total, a typed rate completes it", async ({ page }) => {
  await signIn(page);
  await page.goto("/portfolios");
  // Runs after the workflow above, which leaves one USD portfolio behind.
  await page.getByRole("button", { name: "New portfolio" }).click();
  await page.getByTestId("portfolio-name").fill("Savings in lira");
  await page.getByTestId("portfolio-currency").fill("TRY");
  await page.getByTestId("create-portfolio").click();
  const today = new Date().toISOString().slice(0, 10);
  await page.getByTestId("tx-date").fill(today);
  await page.getByTestId("tx-amount").fill("8100");
  await page.getByTestId("tx-submit").click();
  await expect(page.getByTestId("tx-ok")).toBeVisible();

  await page.goto("/portfolios/total?currency=EUR");
  const total = page.getByTestId("combined-total");
  await expect(total).toContainText("Needs the rate for");
  await expect(total).toContainText("TRY");
  await page.getByTestId("rate-TRY").click();
  await page.getByTestId("rate-value").fill("0.0123456789");
  await page.getByTestId("rate-submit").click();
  await expect(page.getByTestId("rate-error")).toContainText("8 decimals");
  // 1 EUR = 40.5 TRY, so 8,100 TRY are 200 EUR.
  await page.getByTestId("rate-form").getByRole("combobox").selectOption({ label: "1 EUR in TRY" });
  await page.getByTestId("rate-value").fill("40.5");
  await page.getByTestId("rate-submit").click();
  await expect(page.getByTestId("rate-error")).toContainText("where you read");
  await page.getByTestId("rate-source").fill("Central bank");
  await page.getByTestId("rate-submit").click();
  const row = page.getByRole("row").filter({ hasText: "Savings in lira" });
  await expect(row).toContainText("200.00");
  await expect(row).toContainText("1 EUR = 40.5 TRY");
  await expect(row).toContainText("Central bank");
  await expect(total).toContainText("Needs the rate for USD");

  // 13,204.501 USD at 0.5 are 6,602.2505 EUR; with the 200 EUR that makes 6,802.2505.
  await page.getByTestId("rate-USD").click();
  await page.getByTestId("rate-value").fill("0.5");
  await page.getByTestId("rate-source").fill("Central bank");
  await page.getByTestId("rate-submit").click();
  await expect(total).toContainText("6,802.25 EUR");
  await expect(row).toContainText("2.94%");
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/total-${theme}-${width}.png`, fullPage: true });
    }
  }

  // In lira only the dollar portfolio needs a rate or prices; its own currency needs none.
  await page.goto("/portfolios/total?currency=TRY");
  await expect(page.getByRole("row").filter({ hasText: "Savings in lira" })).toContainText("Same currency");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
});

test("plan the shares of a portfolio: every target is asked for, a plan adds up and nothing is saved", async ({ page }) => {
  await signIn(page);
  await page.goto("/portfolios/rebalance");
  await page.getByRole("combobox", { name: "Portfolio" }).selectOption({ label: "Long-term (USD)" });
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await page.waitForURL(/selected=/);
  // 24 ZZSTK at 180 are 4,320; with 8,884.501 cash the portfolio is worth 13,204.501.
  await expect(page.getByTestId("target-table")).toContainText("32.72%");
  const target = (name: string) => page.getByLabel(`Target for ${name} in percent`);
  const calculate = page.getByTestId("calculate-rebalance");
  await target("ZZSTK").fill("50");
  await calculate.click();
  await expect(page.getByTestId("rebalance-refused")).toContainText("The target for cash is missing.");
  await expect(target("cash")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("rebalance-refused")).toContainText("The trading cost is missing.");
  await page.getByTestId("cost-percent").fill("0");
  await page.getByTestId("add-instrument").selectOption({ label: "ZZETF" });
  await target("ZZETF").fill("30");
  await expect(page.getByTestId("target-sum")).toContainText("Adds up to 80%, 20% left.");
  await page.getByTestId("rest-in-cash").click();
  await expect(target("cash")).toHaveValue("20");
  await expect(page.getByTestId("target-sum")).toContainText("Adds up to 100%.");

  // 795.499 more make 14,000: 7,000 for ZZSTK is 2,680 more, 4,200 for ZZETF, and 2,800 stays in cash.
  await page.getByTestId("contribution").fill("795.499");
  await calculate.click();
  const plan = page.getByTestId("rebalance-plan");
  await expect(plan).toContainText("14,000.00");
  await expect(page.getByTestId("plan-ZZSTK")).toContainText("Buy for 2,680.00");
  await expect(page.getByTestId("plan-ZZSTK")).toContainText("14.88888888 at your price of 180");
  await expect(page.getByTestId("plan-ZZETF")).toContainText("Buy for 4,200.00");
  await expect(page.getByTestId("plan-ZZETF")).toContainText("Look up the price");
  await expect(page.getByTestId("plan-cash")).toContainText("20.00%");

  // 20% for ZZSTK is 2,800, so 1,520 too much. In whole units that is 9 x 180.
  await target("ZZSTK").fill("20");
  await expect(plan).toHaveCount(0);
  await target("ZZETF").fill("60");
  await page.getByLabel("Whole units of ZZSTK only").check();
  await calculate.click();
  await expect(page.getByTestId("plan-ZZSTK")).toContainText("Sell for 1,620.00");
  await expect(page.getByTestId("plan-ZZSTK")).toContainText("9 at your price");
  await page.getByTestId("selling-no").check();
  await calculate.click();
  await expect(plan).toContainText("Buying alone does not reach every target");
  await expect(page.getByTestId("plan-ZZSTK")).toContainText("Keep");
  await expect(page.getByTestId("plan-ZZETF")).toContainText("Buy for 6,880.00");
  // A cost of 1%: (9,680 - 2,800) / (1 + 0.01 - 0.2 x 0.01) buys, 1% of it is the cost.
  await page.getByTestId("cost-percent").fill("1");
  await calculate.click();
  await expect(page.getByTestId("plan-ZZETF")).toContainText("Buy for 6,825.40");
  await expect(plan).toContainText("68.25");

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/rebalance-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
  // Nothing was recorded.
  await page.goto("/portfolios");
  await page.getByTestId("history-table").first().waitFor();
  await page.goBack();
  await expect(page.getByTestId("target-table")).toContainText("32.72%");
});

test("what a fall in prices would cost: every change is asked for and the parts add up", async ({ page }) => {
  await signIn(page);
  // 10 ZZETF for 520, at the price of 52 entered before: the portfolio is still worth 13,204.501.
  await page.goto("/portfolios");
  await page.getByTestId("portfolio-select").selectOption({ label: "Long-term (USD)" });
  await expect(page.getByTestId("holding-ZZSTK")).toBeVisible();
  await record(page, { type: "BUY", date: day(1), instrument: "ZZETF (ETF)", qty: "10", price: "52", fee: "0" });
  await page.goto("/portfolios/stress");
  await page.getByRole("combobox", { name: "Portfolio" }).selectOption({ label: "Long-term (USD)" });
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await page.waitForURL(/selected=/);
  const change = page.getByLabel("Price change of ZZSTK in percent");
  await page.getByTestId("calculate-stress").click();
  await expect(page.getByTestId("stress-refused")).toContainText("The price change of ZZSTK is missing.");
  await expect(change).toHaveAttribute("aria-invalid", "true");

  // Half of 4,320 is 2,160: 16.36% of 13,204.501, and 2,160 / 11,044.501 is the way back.
  await page.getByLabel("Price change of ZZETF in percent").fill("0");
  await change.fill("-50");
  await page.getByTestId("calculate-stress").click();
  const result = page.getByTestId("stress-result");
  await expect(result).toContainText("You would lose2,160.00");
  await expect(result).toContainText("11,044.50");
  await expect(result).toContainText("a rise of 19.56%");
  await expect(page.getByTestId("stress-ZZSTK")).toContainText("16.36%");
  await change.fill("10");
  await expect(result).toHaveCount(0);
  await page.getByTestId("calculate-stress").click();
  await expect(result).toContainText("You would gain432.00");
  // Half of both is 2,420.
  await page.getByTestId("change-all").fill("-50");
  await page.getByTestId("fill-all").click();
  await page.getByTestId("calculate-stress").click();
  await expect(result).toContainText("You would lose2,420.00");
  await expect(page.getByTestId("stress-ZZETF")).toContainText("260.00");
  await expect(page.getByTestId("stress-table").getByRole("row").nth(1)).toContainText("ZZSTK");

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/stress-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
