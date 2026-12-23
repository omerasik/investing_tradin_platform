import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Rules from the form to the exact engine and back, on a generated history that the API reads from its research store.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

test("rules are built, refused, tested and compared", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab");
  await page.getByRole("link", { name: "Builder", exact: true }).first().click();
  await expect(page).toHaveURL(/\/strategy-lab\/builder/);

  await page.getByTestId("run-test").click();
  const refused = page.getByTestId("builder-refused");
  await expect(refused).toContainText("Choose the length of a candle.");
  await expect(refused).toContainText("The starting amount is missing.");
  await expect(page.getByTestId("fee_percent")).toHaveAttribute("aria-invalid", "true");

  await page.getByTestId("timeframe").selectOption("1h");
  for (const [id, value] of Object.entries({ capital: "10000", check_percent: "30", share_percent: "100", fee_percent: "0.05", half_spread_percent: "0.01", slippage_percent: "0.02", long_carry_percent_per_year: "0" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("run-test").click();
  const result = page.getByTestId("builder-result");
  await expect(result).toContainText("Average price (20) crosses above Average price (50)");
  await expect(page.getByTestId("builder-comparison")).toContainText("Check part");
  await expect(page.getByTestId("account-chart")).toBeVisible();
  await expect(page.getByTestId("builder-versions")).toHaveCount(0);

  // Several values are several versions; the count is stated, and any of them can be shown.
  await page.getByTestId("long_entry-0-left-length").fill("10, 20");
  await expect(result).toHaveCount(0);
  await page.getByTestId("stop_loss_percent").fill("2, 5");
  await page.getByTestId("run-test").click();
  await expect(page.getByTestId("builder-notes")).toContainText("You compared 4 versions.");
  await page.getByRole("button", { name: "Show 20, 5" }).click();
  await expect(result).toContainText("Average price (20) crosses above");

  await page.getByTestId("shorts").check();
  await page.getByTestId("run-test").click();
  await expect(refused).toContainText("short");
  await page.getByTestId("short_carry_percent_per_year").fill("0");
  await page.getByTestId("run-test").click();
  await expect(result).toContainText("Sell short when");

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/builder-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
