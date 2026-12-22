import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";

import { startStubApi, type StubApi } from "./support/review-stub-api";

// Stock screener workflow against the stub of the protected API. Rows are real screener_row_v1 output over fictional
// filings (generate_screener_fixtures.py), so every displayed value is compared with the server's exact text.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const FIXTURE = JSON.parse(readFileSync(join(__dirname, "support", "fixtures", "screener.rows.json"), "utf8"));
const SCREENSHOTS = "test-results/screener-screens";
const row = (symbol: string) => FIXTURE.rows.find((r: { symbol: string }) => r.symbol === symbol);

let stub: StubApi;
test.beforeAll(async () => {
  stub = await startStubApi();
  mkdirSync(SCREENSHOTS, { recursive: true });
});
test.afterAll(async () => {
  await stub.close();
});
test.beforeEach(() => stub.setMode("populated"));

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test("search, filter, sort, compare, watch and open fundamentals", async ({ page }) => {
  await signIn(page);
  await page.goto("/instruments");
  await page.getByTestId("open-screener").click();
  await expect(page.getByTestId("screener-table")).toBeVisible();
  await expect(page.getByTestId("screener-summary")).toContainText("of 5, 3 with company filings");

  // Missing data is words, never zero: the instrument without filings and the ETF carry no values.
  await expect(page.getByTestId("row-NOFIL")).toContainText("No metrics");
  await expect(page.getByTestId("row-FIXETF")).toContainText("equities only");
  await expect(page.getByTestId("row-NOFIL")).not.toContainText("0.00%");
  // Values equal the server's exact text.
  const growth = row("ALPH").metrics.revenue_growth_yoy.value;
  await expect(page.getByTestId("row-ALPH").locator(`td[data-exact="${growth}"]`).first()).toBeVisible();
  // No score, rank or signal anywhere on the page.
  await expect(page.getByTestId("screener-table")).not.toContainText(/\b(buy|sell|signal|score|rating)\b/i);

  // Filter on revenue growth: BETA has no growth (single period) and is excluded and counted, not treated as zero.
  await page.getByLabel("Filter metric").selectOption("revenue_growth_yoy");
  await page.getByLabel("Filter operator").selectOption("gte");
  await page.getByLabel(/Filter value/).fill("0.6");
  await page.getByTestId("screener-apply").click();
  await expect(page.getByTestId("active-filters")).toContainText("Revenue growth YoY");
  await expect(page.getByTestId("screener-summary")).toContainText("1 match");
  await expect(page.getByTestId("row-ALPH")).toBeVisible();
  await expect(page.getByTestId("row-FICT")).toHaveCount(0);
  await expect(page.getByTestId("active-filters")).toContainText("without data left out");
  await page.getByRole("link", { name: /Remove filter/ }).click();
  await expect(page.getByTestId("active-filters")).toHaveCount(0);
  await expect(page.getByTestId("screener-summary")).toContainText("5 matches");

  // Sort by growth: unavailable values last.
  await page.getByRole("link", { name: /^Revenue growth YoY/ }).click();
  await expect(page).toHaveURL(/sort=revenue_growth_yoy/);
  const symbols = await page.locator("[data-testid=screener-table] tbody tr th a strong").allTextContents();
  expect(symbols.slice(0, 3)).toEqual(["ALPH", "FICT", "BETA"]);

  // Compare two companies side by side. Wait for each column before going on: the second click must see the first.
  const compareHeads = page.getByTestId("compare-table").locator("thead th a.table-link");
  await page.getByTestId("compare-ALPH").click();
  await expect(compareHeads).toHaveText(["ALPH"]);
  await page.getByTestId("compare-FICT").click();
  await expect(compareHeads).toHaveText(["ALPH", "FICT"]);
  await expect(page.getByTestId("cmp-revenue_growth_yoy").locator("th")).toContainText("Revenue growth");
  const comparedCells = page.getByTestId("cmp-revenue_growth_yoy").locator("td");
  await expect(comparedCells.nth(0)).toHaveAttribute("data-exact", row("ALPH").metrics.revenue_growth_yoy.value);
  await expect(comparedCells.nth(1)).toHaveAttribute("data-exact", row("FICT").metrics.revenue_growth_yoy.value);
  await expect(page.getByTestId("compare-table")).toContainText("Ratio set hash");

  // Watch list: local cookie, survives reload, shows its own view.
  await page.getByTestId("watch-ALPH").click();
  await expect(page.getByTestId("tab-watchlist")).toContainText("(1)");
  await page.reload();
  await expect(page.getByTestId("watch-ALPH")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("tab-watchlist").click();
  await expect(page).toHaveURL(/\/watchlist(\?|$)/);
  await expect(page.getByRole("heading", { level: 1, name: "Watchlist" })).toBeVisible();
  await expect(page.getByTestId("row-ALPH")).toBeVisible();
  await expect(page.getByTestId("row-FICT")).toHaveCount(0);

  // Direct navigation to the instrument's Fundamentals Workspace.
  await page.getByTestId("open-ALPH").click();
  await expect(page).toHaveURL(/\/instruments\/US%3AXNAS%3AALPH\/fundamentals/);
});

test("the watch list page: empty, an id that is no longer on file, and the old screener link", async ({ page, context, baseURL }) => {
  await signIn(page);
  await page.goto("/watchlist");
  await expect(page.getByText("Your watchlist is empty")).toBeVisible();
  await context.addCookies([{ name: "tip-watchlist", value: encodeURIComponent("US:XNAS:ALPH|US:XNAS:GONE"), url: baseURL }]);
  // conditions set on the screener must not hide a starred company
  await page.goto("/instruments/screener?view=watchlist&query=BETA&filter=gross_margin:gte:0.99");
  await expect(page).toHaveURL(/\/watchlist$/);
  await expect(page.getByTestId("row-ALPH")).toBeVisible();
  await expect(page.getByText("Starred, but not found on file")).toBeVisible();
  const axe = await new AxeBuilder({ page }).analyze();
  expect(axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
  await page.getByTestId("watch-US:XNAS:GONE").click();
  await expect(page.getByText("Starred, but not found on file")).toHaveCount(0);
  await expect(page.getByTestId("row-ALPH")).toBeVisible();
});

test("the as-of day follows into the fundamentals workspace; search never drops a compared company", async ({ page }) => {
  await signIn(page);
  await page.goto("/instruments/screener?as_of_day=2026-06-01&query=BETA&compare=US%3AXNAS%3AALPH");
  await expect(page.getByTestId("compare-table").locator("thead th a.table-link")).toHaveText(["ALPH"]);
  await expect(page.getByTestId("cmp-price")).toContainText("Unavailable");
  await expect(page.getByTestId("open-BETA")).toHaveAttribute("href", /\/fundamentals\?.*as_of=2026-06-01/);
});

test("invalid input is refused visibly; a contract-breaking response is refused, not rendered", async ({ page }) => {
  await signIn(page);
  await page.goto("/instruments/screener?filter=bogus:gte:1&sort=score:desc&as_of_day=2026-02-30");
  await expect(page.getByText("Some options were ignored")).toBeVisible();
  await expect(page.getByTestId("screener-table")).toBeVisible();
  stub.setMode("invalid");
  await page.goto("/instruments/screener");
  await expect(page.getByText(/Screener unavailable/)).toBeVisible();
  await expect(page.getByTestId("screener-table")).toHaveCount(0);
  stub.setMode("unavailable");
  await page.goto("/instruments/screener");
  await expect(page.getByText(/Screener unavailable/)).toBeVisible();
});

for (const theme of ["dark", "light"] as const) {
  for (const [name, width, height] of [["desktop", 1440, 900], ["mobile", 390, 844]] as const) {
    test(`screener is usable and accessible: ${theme} ${name}`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
      await page.setViewportSize({ width, height });
      await signIn(page);
      await page.goto("/instruments/screener?compare=US%3AXNAS%3AALPH,US%3AXNAS%3AFICT&sort=revenue_growth_yoy%3Adesc");
      await expect(page.getByTestId("compare-table")).toBeVisible();
      const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      expect(axe.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(1);
      await page.screenshot({ path: `${SCREENSHOTS}/screener-${theme}-${name}.png`, fullPage: true });
    });
  }
}
