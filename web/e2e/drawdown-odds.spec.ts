import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The falls against the real API. Two coin flips that risk 10%: three of four orders hold a loss, one holds two.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

test("falls of an account from typed trade figures, with refusals and themes", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/trade-planner");
  await page.getByRole("link", { name: "How deep can it fall" }).first().click();
  await expect(page).toHaveURL(/\/trade-planner\/drawdown/);
  for (const box of await page.locator("form[aria-label='Your trading'] input[type=text]").all()) await expect(box).toHaveValue("");
  await page.getByTestId("calculate-fall").click();
  await expect(page.getByTestId("fall-refused")).toContainText("The win rate is missing.");
  await expect(page.getByTestId("win_rate_percent")).toHaveAttribute("aria-invalid", "true");

  const result = page.getByTestId("fall-result");
  const type = async (values: Record<string, string>) => {
    for (const [id, value] of Object.entries(values)) await page.getByTestId(id).fill(value);
    await page.getByTestId("calculate-fall").click();
    await expect(result).toBeVisible();
  };
  await type({ win_rate_percent: "50", gain_per_risk: "1", risk_percent: "10", trades: "2", fall_percent: "10" });
  await expect(page.getByTestId("fall-chance")).toHaveText("75.0%");
  await expect(result).toContainText("do not gain money on average");
  await page.getByTestId("fall_percent").fill("19");
  await expect(result).toHaveCount(0);
  await page.getByTestId("calculate-fall").click();
  await expect(page.getByTestId("fall-chance")).toHaveText("25.0%");

  await type({ win_rate_percent: "45", gain_per_risk: "1.5", risk_percent: "1", trades: "200", fall_percent: "20" });
  await expect(page.getByTestId("fall-chance")).toHaveText("7.1%");
  await expect(page.getByTestId("fall-risks").getByRole("row", { name: /^2%/ })).toContainText("64.3%");
  await expect(page.getByTestId("fall-risks").getByRole("row", { name: /^0\.25%/ })).toContainText("under 0.1%");
  await expect(page.getByTestId("fall-rates").getByRole("row", { name: /^35\.0%/ })).toContainText("83.4%");

  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/fall-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
});
