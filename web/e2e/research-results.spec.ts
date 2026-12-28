import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results";
const fixtures = path.join(__dirname, "..", "..", "tests", "fixtures", "research_results");

async function look(page: Page, name: string) {
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${name} ${width}`).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/${name}-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

/** A history test is run from the form, research files are imported, and both can be read and compared. Prices are invented. */
test("history tests run and research results are imported, opened and compared", async ({ page }) => {
  const foreign = async (url: string) => (await page.request.post(url, { data: "{}", headers: { origin: "http://other.example" } })).status();
  expect(await foreign("/api/historical-backtest")).toBe(401);
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  expect(await foreign("/api/historical-backtest")).toBe(403);
  expect(await foreign("/api/research-results/import?name=a.json")).toBe(403);

  await page.goto("/strategy-lab/backtest");
  await expect(page.getByText("These are invented test files")).toBeVisible();
  await page.getByTestId("market-BTCUSDT").check();
  await page.getByTestId("market-ETHUSDT").check();
  await page.getByTestId("backtest-start").fill("2026-06-03");
  await page.getByTestId("backtest-end").fill("2026-07-20");
  await page.getByTestId("backtest-capital").fill("10000");
  await page.getByTestId("timeframe-1h").check();
  await page.getByTestId("backtest-strategy").selectOption("template:momentum");
  await page.getByTestId("backtest-length").fill("24");
  await page.getByTestId("backtest-fraction").fill("50");
  await page.getByTestId("backtest-stop").fill("5");
  await page.getByTestId("backtest-run").click(); // no costs typed: nothing is assumed
  await expect(page.getByRole("alert").filter({ hasText: "The test was not run" })).toBeVisible();
  await page.getByTestId("backtest-fee").fill("0.05");
  await page.getByTestId("backtest-spread").fill("0");
  await page.getByTestId("backtest-slippage").fill("0.02");
  await look(page, "history-test");
  await page.getByTestId("backtest-run").click();
  await expect(page).toHaveURL(/\/strategy-lab\/results\/[0-9a-f]{64}$/, { timeout: 30_000 });
  await expect(page.getByTestId("result-classes")).toContainText("Invented test data");
  await expect(page.getByTestId("research-limits")).toContainText("maintenance margin");
  await expect(page.getByTestId("account-chart")).toBeVisible();
  await expect(page.getByTestId("result-figures")).toContainText("Lowest margin ratio");
  await look(page, "history-result");

  await page.goto("/strategy-lab/results");
  const altered = readFileSync(path.join(fixtures, "fixed-rule-trial-v1.json"), "utf8").replace('"REJECTED"', '"CANDIDATE"');
  await page.getByTestId("result-file").setInputFiles({ name: "altered.json", mimeType: "application/json", buffer: Buffer.from(altered) });
  await expect(page.getByRole("alert").filter({ hasText: "changed after it was written" })).toBeVisible();
  for (const name of ["fixed-rule-trial-v1", "investment-trial-report-v1", "alpha-discovery-v1"]) {
    await page.getByTestId("result-file").setInputFiles(path.join(fixtures, `${name}.json`));
    await expect(page.getByTestId("import-answer")).toContainText("Left out: 0");
  }
  await expect(page.getByTestId("comparison-row").filter({ hasText: "Investment trial" })).toHaveCount(1);
  await page.getByTestId("results-search").fill("momentum-28-long");
  await expect(page.getByTestId("comparison-row")).toHaveCount(1);
  await expect(page.getByTestId("comparison-row")).toContainText("Rejected");
  await page.getByTestId("results-search").fill("");
  await page.getByTestId("results-sort").selectOption("trades");
  await look(page, "results");

  await page.getByTestId("comparison-row").filter({ hasText: "Investment trial" }).getByRole("link").click();
  await expect(page.getByTestId("benchmarks")).toContainText("The fund");
  await expect(page.getByTestId("result-missing")).toContainText("Single trades");
  await expect(page.getByText("Single trades were not recorded")).toBeVisible();
  await look(page, "investment-result");

  await page.request.post("/api/language", { form: { to: "tr" }, maxRedirects: 0 });
  await page.goto("/strategy-lab/results");
  await page.screenshot({ path: `${SHOTS}/results-turkish.png`, fullPage: true });
});
