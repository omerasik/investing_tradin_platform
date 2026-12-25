import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results";

test("the automatic search shows its list, what luck could do and the rules of a strategy", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab/automatic");
  await expect(page.getByTestId("search-work")).toContainText("12");
  await expect(page.getByText("Invented prices", { exact: true })).toBeVisible();
  await expect(page.getByTestId("search-list").locator("tbody tr").first()).toContainText("in 100");
  await expect(page.getByText("it cannot place an order")).toBeVisible();
  const followed = page.getByTestId("follow-list").locator("tbody tr");
  await expect(followed).toHaveCount(2);
  await expect(followed.first()).toContainText("Running");
  await expect(followed.last()).toContainText("Not begun");
  const first = page.getByTestId("search-details").locator("details").first();
  await first.locator("summary").click();
  await expect(first).toContainText("Under the rules of FTMO, 20 days each");
  for (const [name, width] of [["wide", 1440], ["phone", 390]] as const) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `${SHOTS}/auto-search-${name}.png`, fullPage: true });
  }
  const found = await new AxeBuilder({ page }).analyze();
  expect(found.violations.map((item) => item.id)).toEqual([]);
});
