import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The odds against the real API. Two coin flips of 1% towards +2% or -2%: a quarter each, and half are still open.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

test("the odds of a challenge from typed rules and results, with refusals and themes", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/trade-planner");
  await page.getByRole("link", { name: "Challenge odds" }).first().click();
  await expect(page).toHaveURL(/\/trade-planner\/challenge/);
  for (const box of await page.locator("form[aria-label='Challenge inputs'] input[type=text]").all()) await expect(box).toHaveValue("");
  await page.getByTestId("calculate-odds").click();
  await expect(page.getByTestId("odds-refused")).toContainText("The profit target is missing.");
  await expect(page.getByTestId("target_percent")).toHaveAttribute("aria-invalid", "true");

  for (const [id, value] of Object.entries({ target_percent: "2", total_loss_percent: "2", days: "2", trades_per_day: "1", win_rate_percent: "50", gain_percent: "1", loss_percent: "1" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("floor-fixed").check();
  await page.getByTestId("daily-none").check();
  await page.getByTestId("calculate-odds").click();
  await expect(page.getByTestId("odds-target")).toHaveText("25.0%");
  const result = page.getByTestId("odds-result");
  await expect(result).toContainText("Still open at the end50.0%");
  await expect(result).toContainText("Half of these by trading day 2 of 2.");
  await expect(result).toContainText("do not gain money on average");
  await expect(page.getByTestId("odds-table").getByRole("row", { name: /^60\.0%/ })).toContainText("36.0%");

  // One loss of 1% now breaks the daily limit: half are out on the first day, a quarter on the second.
  await page.getByTestId("daily-percent").check();
  await expect(result).toHaveCount(0);
  await page.getByTestId("daily_loss_percent").fill("1");
  await page.getByTestId("calculate-odds").click();
  await expect(result).toContainText("Daily loss limit broken75.0%");

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/odds-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
