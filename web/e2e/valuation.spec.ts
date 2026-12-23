import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// The valuation calculator against the real API. Expected figures are worked out by hand from the typed inputs.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.VALUATION_SCREENSHOT_DIR ?? "test-results/valuation-screens";

async function open(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/valuation");
}

const VALUES: Record<string, string> = {
  free_cash_flow: "100", shares_outstanding: "10", forecast_years: "3",
  "scenarios.0.growth_percent": "10", "scenarios.0.terminal_growth_percent": "0", "scenarios.0.required_return_percent": "10",
};

test("value a share from typed assumptions, with a price, refusals and themes", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  const anonymous = await page.request.post("/api/valuation", { data: {}, headers: { origin: "http://127.0.0.1:3003" }, maxRedirects: 0 });
  expect(anonymous.status()).toBe(401);
  await open(page);
  const foreign = await page.request.post("/api/valuation", { data: {}, headers: { origin: "http://elsewhere.example" } });
  expect(foreign.status()).toBe(403);

  // Reachable from the navigation, and no assumption is filled in.
  await expect(page.getByRole("link", { name: "Valuation" }).first()).toBeVisible();
  for (const id of [...Object.keys(VALUES), "price"]) await expect(page.getByTestId(id)).toHaveValue("");
  await expect(page.getByTestId("value-missing")).toContainText("Free cash flow, Shares outstanding, Forecast years");

  // Growth equals the required return, so each of the 3 years is worth 100 today; after them 100 / 10% = 1000. 1300 / 10 shares.
  for (const [id, value] of Object.entries(VALUES)) await page.getByTestId(id).fill(value);
  await expect(page.getByTestId("value-per-share")).toHaveAttribute("title", "130.00000000");
  await expect(page.getByTestId("against-price")).toHaveCount(0);
  await expect(page.getByTestId("value-limits")).toContainText("debt is not subtracted");

  await page.getByTestId("price").fill("260");
  await expect(page.getByTestId("against-price")).toHaveText("50.00% lower");
  await page.getByTestId("price").fill("130");
  await expect(page.getByTestId("assumed-growth")).toHaveText("10.00%");

  await page.getByTestId("add-scenario").click();
  await expect(page.getByTestId("scenarios.1.name")).toHaveValue("Scenario 2");
  await expect(page.getByTestId("value-per-share")).toHaveCount(0);
  await page.getByTestId("scenarios.1.growth_percent").fill("0");
  await page.getByTestId("scenarios.1.terminal_growth_percent").fill("5");
  await page.getByTestId("scenarios.1.required_return_percent").fill("5");
  // Refusals name the input and remove the old result.
  await expect(page.getByTestId("value-refused")).toContainText("the required return must be above the growth after the forecast");
  await expect(page.getByTestId("scenarios.1.required_return_percent")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("value-per-share")).toHaveCount(0);
  await page.getByTestId("scenarios.1.terminal_growth_percent").fill("0");
  await expect(page.getByTestId("value-per-share")).toHaveCount(2);
  await expect(page.getByTestId("value-per-share").nth(1)).toHaveAttribute("title", "200.00000000"); // 100 / 5% / 10

  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    await page.evaluate(() => Promise.all(document.getAnimations().map((animation) => animation.finished)));
    const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(axe.violations).toEqual([]);
    for (const width of [1280, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: `${SHOTS}/${theme}-${width}.png`, fullPage: true });
    }
    await expect(page.getByTestId("value-summary")).toContainText("Base case: 130");
    await page.getByTestId("value-summary").click();
    await expect(page.getByTestId("value-per-share").first()).toBeInViewport();
    await page.setViewportSize({ width: 1280, height: 900 });
  }

  await page.getByRole("button", { name: "Remove Scenario 2" }).click();
  await expect(page.getByTestId("value-per-share")).toHaveCount(1);
  await page.getByTestId("free_cash_flow").fill("-1");
  await expect(page.getByTestId("value-refused")).toContainText("Free cash flow must be above zero");
});
