import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The liquidation price against the real API: 2 at 100 with 20 of margin and 5% needed, so (200 - 20) / (2 * 0.95).
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

test("the liquidation price from typed numbers, the stop before and behind it, refusals and themes", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/trade-planner");
  await page.getByRole("link", { name: "Liquidation price" }).first().click();
  await expect(page).toHaveURL(/\/trade-planner\/liquidation/);
  for (const box of await page.locator("form[aria-label='Position inputs'] input[type=text]").all()) await expect(box).toHaveValue("");
  await page.getByTestId("calculate-liquidation").click();
  await expect(page.getByTestId("liquidation-refused")).toContainText("Margin is missing.");
  await expect(page.getByTestId("margin")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("stop_price")).toHaveAttribute("aria-invalid", "false");

  await page.getByTestId("side-long").check();
  for (const [id, value] of Object.entries({ entry_price: "100", quantity: "2", contract_multiplier: "1", margin: "20", maintenance_percent: "4", maintenance_deduction: "0", liquidation_fee_percent: "1", stop_price: "96" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("calculate-liquidation").click();
  const result = page.getByTestId("liquidation-result");
  await expect(page.getByTestId("liquidation-value")).toHaveAttribute("title", "Exact: 94.73684211");
  await expect(result).toContainText("Reached after a fall of 5.26% from the entry.");
  await expect(result).toContainText("Your stop comes before the liquidation");

  await page.getByTestId("stop_price").fill("90");
  await expect(result).toHaveCount(0);
  await page.getByTestId("calculate-liquidation").click();
  await expect(result).toContainText("The position is liquidated before your stop is reached");
  await expect(result).toContainText("the margin must be above 29.00");

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/liquidation-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
