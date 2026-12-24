import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { FUNDAMENTALS_CRYPTO, FUNDAMENTALS_EQUITY, FUNDAMENTALS_EQUITY_NO_FILINGS, FUNDAMENTALS_EQUITY_PRICED, startStubApi, type StubApi } from "./support/review-stub-api";

// Company fundamentals workspace against the stub of the protected API. The fixtures are real
// build_fundamentals_workspace_v1 output over the ratio engine's fictional test filings, so the browser exercises the real
// contract and every displayed value is compared with the server's exact text. Nothing here is real company data.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const FIXTURE = JSON.parse(readFileSync(join(__dirname, "support", "fixtures", "fundamentals.workspace.json"), "utf8"));
const CHART = JSON.parse(readFileSync(join(__dirname, "support", "fixtures", "share-price-chart.json"), "utf8"));
const BOARD = JSON.parse(readFileSync(join(__dirname, "support", "fixtures", "share-price-board.json"), "utf8"));
const SCREENSHOTS = "test-results/fundamentals-screens";
const url = (id: string, query = "") => `/instruments/${encodeURIComponent(id)}/fundamentals${query}`;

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

test("navigates from an equity instrument to its fundamentals; non-equities get no link", async ({ page }) => {
  await signIn(page);
  await page.goto(`/instruments?selected=${encodeURIComponent(FUNDAMENTALS_EQUITY)}`);
  await page.getByTestId("open-fundamentals").click();
  await expect(page.getByTestId("fundamentals-workspace")).toBeVisible();
  await expect(page).toHaveURL(new RegExp("/instruments/.+/fundamentals"));
  await page.goto(`/instruments?selected=${encodeURIComponent(FUNDAMENTALS_CRYPTO)}`);
  await expect(page.getByTestId("open-fundamentals")).toHaveCount(0);
  await expect(page.getByTestId("company-research")).toContainText("equities only");
});

test("values equal the server's exact text; fixture provenance is labelled, valuation is unavailable", async ({ page }) => {
  await signIn(page);
  await page.goto(url(FUNDAMENTALS_EQUITY));
  await expect(page.getByTestId("evidence-classification")).toHaveAttribute("data-classification", "FIXTURE_OR_UNVERIFIED");
  await expect(page.getByText("not real-company evidence")).toBeVisible();
  const annual = FIXTURE.current.periods.annual;
  const revenue = annual[0].line_items.find((i: { line_item: string }) => i.line_item === "REVENUE");
  const row = page.locator('[data-testid="statement-INCOME_STATEMENT"] tr[data-line-item="REVENUE"]');
  await expect(row.locator("td").first()).toHaveAttribute("data-exact", revenue.value);
  const margin = annual[0].ratios.find((r: { ratio_id: string }) => r.ratio_id === "operating_margin");
  await expect(page.locator('[data-testid="ratios-profitability"] tr[data-ratio="operating_margin"] td').first()).toHaveAttribute("data-exact", margin.value);
  for (const id of ["pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual"]) {
    const cells = page.locator(`[data-testid="ratios-valuation"] tr[data-ratio="${id}"] td`);
    await expect(cells).toHaveCount(annual.length);
    for (const cell of await cells.all()) await expect(cell).toContainText("Unavailable");
  }
  await expect(page.locator('[data-market-state="UNAVAILABLE"]').getByText("No verified price is available")).toBeVisible();
  await expect(page.getByTestId("provenance-table").getByText("Not a declared real source").first()).toBeVisible();
  await expect(page.getByTestId("filing-row")).toHaveCount(FIXTURE.current.filings.length);
});

test("the recorded prices are charted for the chosen range, and a missing chart says why", async ({ page }) => {
  await signIn(page);
  await page.goto(url(FUNDAMENTALS_EQUITY_PRICED));
  const panel = page.getByTestId("share-price-panel");
  await expect(panel.locator(".market-chart-canvas canvas").first()).toBeVisible();
  await expect(panel).toContainText("(invented)");
  const now = panel.getByTestId("share-price-now");
  const [newest, all, months] = [CHART.bars.at(-1), CHART.ranges.at(-1), CHART.ranges[0]];
  await expect(now.locator(`[title="Exact: ${newest.close} USD"]`)).toBeVisible();
  await expect(now.locator(`[title="Exact: ${all.change}"]`)).toBeVisible();
  await expect(panel.getByTestId("share-price-notes")).toContainText("Split 2 for 1 on 16 Nov 2026");
  await expect(panel.getByTestId("share-price-notes")).toContainText("No price is recorded for 11 Dec 2026");
  await panel.getByTestId("range-3M").click();
  await expect(now.locator(`[title="Exact: ${months.change}"]`)).toBeVisible();
  await expect(panel.getByTestId("chart-candle-slider")).toHaveAttribute("max", String(CHART.bars.filter((b: { day: string }) => b.day >= months.start).length - 1));
  // A trading day has no time of day.
  await expect(panel.locator(".market-chart-legend")).not.toContainText("UTC");
  await page.goto(url(FUNDAMENTALS_EQUITY_PRICED, "?as_of=2026-06-01"));
  await expect(page.getByTestId("share-price-reason")).toHaveAttribute("data-reason", "NO_PRICE_KNOWN_AT_THIS_DATE");
  await page.goto(url(FUNDAMENTALS_CRYPTO));
  await expect(page.getByTestId("fundamentals-unavailable")).toBeVisible();
  await expect(page.getByTestId("share-price-reason")).toHaveCount(0);
});

test("home and the watchlist show the recorded closes, the largest move first", async ({ page, context, baseURL }) => {
  const [fund, fell, priced] = BOARD.rows;
  await context.addCookies([{ name: "tip-watchlist", value: encodeURIComponent([fund.instrument_id, priced.instrument_id, FUNDAMENTALS_EQUITY_NO_FILINGS].join("|")), url: baseURL! }]);
  await signIn(page);
  const shares = page.getByRole("region", { name: "Shares and funds", exact: true });
  await expect(shares.locator("tbody tr")).toHaveCount(3);
  expect(await shares.locator("tbody tr").evaluateAll((rows) => rows.map((row) => row.getAttribute("data-symbol")))).toEqual([fell.symbol, priced.symbol, fund.symbol]);
  await expect(shares.locator(`tr[data-symbol="${fell.symbol}"] [title="${fell.day_change}"]`)).toBeVisible();
  await expect(shares.locator(`tr[data-symbol="${fund.symbol}"]`)).toContainText("No prior day");
  await expect(shares).toContainText("not live prices");
  await expect(page.getByLabel("Watchlist", { exact: true })).toContainText("49.70 USD");
  for (const [name, width, height] of [["mobile", 390, 844], ["desktop", 1440, 1000]] as const) for (const path of ["/dashboard", "/watchlist"]) {
    await page.setViewportSize({ width, height });
    await page.goto(path);
    await expect(page.getByTestId("share-price-table")).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(1);
    expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze()).violations).toEqual([]);
    await page.screenshot({ path: `${SCREENSHOTS}/shares-${path.slice(1)}-${name}.png` });
  }
  await expect(page.getByTestId("share-price-table").locator("tbody tr")).toHaveCount(2);
  await expect(page.getByTestId("watchlist-page")).toContainText("One starred company has no recorded price.");
  await page.getByTestId("share-price-table").getByRole("link", { name: priced.symbol }).click();
  await expect(page.getByTestId("share-price-panel")).toBeVisible();
  stub.setMode("unavailable");
  await page.goto("/dashboard");
  await expect(shares).toContainText("could not be read just now");
});

test("restatement is shown only from its availability date", async ({ page }) => {
  await signIn(page);
  const fy24 = (view: { periods: { annual: { period_end: string; line_items: { line_item: string; value: string }[] }[] } }) =>
    view.periods.annual.find((p) => p.period_end === "2024-12-31")!.line_items.find((i) => i.line_item === "REVENUE")!.value;
  const selector = '[data-testid="statement-INCOME_STATEMENT"] tr[data-line-item="REVENUE"] td';
  await page.goto(url(FUNDAMENTALS_EQUITY));
  await expect(page.locator(selector).nth(1)).toHaveAttribute("data-exact", fy24(FIXTURE.current));
  await expect(page.locator('[data-testid="statement-INCOME_STATEMENT"] th .fw-restated')).toHaveCount(1);
  await page.goto(url(FUNDAMENTALS_EQUITY, "?as_of=2025-08-01"));
  await expect(page.locator(selector).nth(0)).toHaveAttribute("data-exact", fy24(FIXTURE["before-restatement"]));
  expect(fy24(FIXTURE["before-restatement"])).not.toBe(fy24(FIXTURE.current));
  await expect(page.locator('[data-testid="statement-INCOME_STATEMENT"] th .fw-restated')).toHaveCount(0);
});

test("quarterly basis lists the 10-Q period and refuses annual-only ratios explicitly", async ({ page }) => {
  await signIn(page);
  await page.goto(url(FUNDAMENTALS_EQUITY, "?basis=quarterly"));
  await expect(page.getByTestId("basis-quarterly")).toHaveAttribute("aria-current", "true");
  const roe = page.locator('[data-testid="ratios-profitability"] tr[data-ratio="roe_annual_ending_equity"] td').first();
  await expect(roe).toContainText("Unavailable");
  await expect(roe.locator(".fw-na")).toHaveAttribute("title", /ANNUAL_PERIOD_REQUIRED/);
});

test("empty, non-applicable and backend-failure states are explicit, never a blank or fixture page", async ({ page }) => {
  await signIn(page);
  await page.goto(url(FUNDAMENTALS_EQUITY_NO_FILINGS));
  await expect(page.getByTestId("unavailable-reason")).toHaveAttribute("data-reason", "NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF");
  await expect(page.getByText("The owner has to authorize that download first.", { exact: false })).toBeVisible();
  await expect(page.getByTestId("statement-INCOME_STATEMENT")).toHaveCount(0);
  await page.goto(url(FUNDAMENTALS_CRYPTO));
  await expect(page.getByTestId("unavailable-reason")).toContainText("equities only");
  await page.goto(url("US:XNAS:UNKNOWN"));
  await expect(page.getByTestId("evidence-problem")).toBeVisible();
  stub.setMode("unavailable");
  await page.goto(url(FUNDAMENTALS_EQUITY));
  await expect(page.getByTestId("evidence-problem")).toBeVisible();
  stub.setMode("invalid");
  await page.goto(url(FUNDAMENTALS_EQUITY));
  await expect(page.getByTestId("evidence-problem")).toContainText("refused");
});

test("verified synthetic price: valuation values, price timestamp, source, currency, period and assumptions are shown", async ({ page }) => {
  await signIn(page);
  await page.goto(url(FUNDAMENTALS_EQUITY_PRICED));
  const view = FIXTURE.priced;
  const latest = view.periods.annual[0];
  await expect(page.locator('[data-market-state="AVAILABLE"]')).toBeVisible();
  const evidence = page.getByTestId("market-evidence");
  await expect(evidence).toContainText(`Price used${view.market.price.replace(/\.?0+$/, "")} ${view.market.currency}`);
  await expect(evidence).toContainText(view.market.observed_at);
  await expect(evidence).toContainText(view.market.source.provider);
  await expect(evidence).toContainText(view.market.raw_payload_sha256);
  await expect(page.getByTestId("market-assumptions").locator("li")).toHaveCount(view.market.assumptions.length);
  for (const id of ["pe_annual", "ps_annual", "pb_annual", "ev_ebitda_annual"]) {
    const exact = latest.ratios.find((r: { ratio_id: string }) => r.ratio_id === id).value;
    await expect(page.locator(`[data-testid="ratios-valuation"] tr[data-ratio="${id}"] td`).first()).toHaveAttribute("data-exact", exact);
  }
  // older periods are never valued with this price
  const older = page.locator('[data-testid="ratios-valuation"] tr[data-ratio="pe_annual"] td').nth(1);
  await expect(older).toContainText("Unavailable");
});

for (const theme of ["dark", "light"] as const) {
  for (const [name, width, height] of [["desktop", 1440, 1000], ["mobile", 390, 844]] as const) {
    test(`workspace is usable and accessible: ${theme} ${name}`, async ({ page, context, baseURL }) => {
      await context.addCookies([{ name: "tip-theme", value: theme, url: baseURL! }]);
      await page.setViewportSize({ width, height });
      await signIn(page);
      for (const [shot, id] of [["fundamentals", FUNDAMENTALS_EQUITY], ["priced", FUNDAMENTALS_EQUITY_PRICED]]) {
        await page.goto(url(id));
        await expect(page.getByTestId("fundamentals-workspace")).toBeVisible();
        if (shot === "priced") await expect(page.locator(".market-chart-canvas[aria-busy=false] canvas").first()).toBeVisible();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow).toBeLessThanOrEqual(1); // wide tables scroll inside their own region, not the page
        const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
        expect(results.violations).toEqual([]);
        await page.screenshot({ path: `${SCREENSHOTS}/${shot}-${theme}-${name}.png`, fullPage: shot === "fundamentals" });
      }
    });
  }
}

test("a company's reported cash flow and share count start a valuation, and only on request", async ({ page }) => {
  await signIn(page);
  await page.goto(url(FUNDAMENTALS_EQUITY));
  await page.getByRole("link", { name: "Value this company" }).click();
  await expect(page).toHaveURL(/\/valuation\?instrument=/);
  await expect(page.getByTestId("free_cash_flow")).toHaveValue("");
  await page.getByTestId("use-filed").click();
  const latest = FIXTURE.current.periods.annual[0];
  const flow = latest.ratios.find((r: { ratio_id: string }) => r.ratio_id === "free_cash_flow").value;
  const shares = latest.line_items.find((i: { line_item: string }) => i.line_item === "WEIGHTED_SHARES_DILUTED").value;
  const plain = (v: string) => (v.includes(".") ? v.replace(/\.?0+$/, "") : v);
  await expect(page.getByTestId("free_cash_flow")).toHaveValue(plain(flow));
  await expect(page.getByTestId("shares_outstanding")).toHaveValue(plain(shares));
  await expect(page.getByTestId("value-missing")).toContainText("Forecast years, Base case: growth per year");
  // Without filings there is no such link, and an unknown company is said to be unknown.
  await page.goto(url(FUNDAMENTALS_EQUITY_NO_FILINGS));
  await expect(page.getByRole("link", { name: "Value this company" })).toHaveCount(0);
  await page.goto(`/valuation?instrument=${encodeURIComponent(FUNDAMENTALS_EQUITY_NO_FILINGS)}`);
  await expect(page.getByText("No company figures were found for this instrument")).toBeVisible();
  await expect(page.getByTestId("use-filed")).toHaveCount(0);
});
