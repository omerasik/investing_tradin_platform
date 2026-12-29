import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results";

test("the forward tracking shows its result, its positions and what was fixed before", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab/forward");
  await expect(page.getByTestId("pilot-status")).toContainText("The 30 days are complete");
  await expect(page.getByTestId("pilot-actions")).toContainText("Opened long");
  await expect(page.getByTestId("tracking-result")).toContainText("Funding counted up to");
  const rows = page.getByTestId("tracking-markets").locator("tbody tr");
  await expect(rows).toHaveCount(3);
  await expect(rows.first()).toContainText("Short");
  await expect(page.getByText("No order is placed.")).toBeVisible();
  for (const [name, width] of [["wide", 1440], ["phone", 390]] as const) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `${SHOTS}/forward-tracking-${name}.png`, fullPage: true });
  }
  const found = await new AxeBuilder({ page }).analyze();
  expect(found.violations.map((item) => item.id)).toEqual([]);
});
