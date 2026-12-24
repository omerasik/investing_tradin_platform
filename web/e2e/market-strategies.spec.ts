import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// A rotation and a pair from the form to the exact engine and back, on generated histories that the API reads from its research store.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

test("a rotation and a pair are built, refused and tested", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab");
  await page.getByRole("link", { name: "Several markets", exact: true }).first().click();
  await expect(page).toHaveURL(/\/strategy-lab\/markets/);

  await page.getByTestId("run-test").click();
  const refused = page.getByTestId("markets-refused");
  await expect(refused).toContainText("Choose 2 to 12 markets.");
  await expect(refused).toContainText("Choose the length of a candle.");
  await expect(page.getByTestId("fee_percent")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("invested_percent")).toHaveAttribute("aria-invalid", "true");

  const markets = page.getByTestId("markets").getByRole("checkbox");
  await expect(markets).toHaveCount(4);
  for (const box of await markets.all()) await box.check();
  await page.getByTestId("timeframe").selectOption("1h");
  for (const [id, value] of Object.entries({ capital: "10000", invested_percent: "100", check_percent: "30", fee_percent: "0.05", half_spread_percent: "0.01", slippage_percent: "0.02", long_carry_percent_per_year: "0", score_length: "" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("run-test").click();
  await expect(page.getByTestId("score_length")).toHaveAttribute("aria-invalid", "true");
  await page.getByTestId("score_length").fill("30");
  await page.getByTestId("long_keep").fill("1");
  await page.getByTestId("run-test").click();
  await expect(page.getByTestId("long_keep")).toHaveAttribute("aria-invalid", "true");
  await page.getByTestId("long_keep").fill("3");

  await page.getByTestId("average_length").fill("50");
  await page.getByTestId("run-test").click();
  const result = page.getByTestId("markets-result");
  await expect(result).toContainText("Closing price is above Average price (50)");
  await expect(page.getByTestId("builder-comparison")).toContainText("Equal parts");
  await expect(page.getByTestId("builder-comparison")).toContainText("Check part");
  await expect(page.getByTestId("account-chart")).toBeVisible();
  await expect(page.getByTestId("markets-luck")).toContainText("In 99 runs every market got the scores of another market.");
  await expect(page.getByTestId("markets-days").getByRole("row")).toHaveCount(6);
  await expect(page.getByTestId("markets-table").getByRole("row")).toHaveCount(5);
  await expect(page.getByTestId("markets-limits")).toContainText("Markets that failed or were delisted are missing");
  await look(page, "markets-rotation");

  // One change removes the result; a short side asks for its own cost.
  await page.getByTestId("shorts").check();
  await expect(result).toHaveCount(0);
  await page.getByTestId("short_count").fill("1");
  await page.getByTestId("short_keep").fill("1");
  await page.getByTestId("run-test").click();
  await expect(page.getByTestId("short_carry_percent_per_year")).toHaveAttribute("aria-invalid", "true");
  await page.getByTestId("short_carry_percent_per_year").fill("0");
  await page.getByTestId("run-test").click();
  await expect(result).toContainText("Sells short only while");

  await page.getByTestId("kind-pair").check();
  await page.getByTestId("run-test").click();
  await expect(refused).toContainText("A pair needs exactly two markets.");
  await markets.nth(2).uncheck();
  await markets.nth(3).uncheck();
  await page.getByTestId("run-test").click();
  await expect(result).toBeVisible();
  await expect(page.getByTestId("markets-luck")).toHaveCount(0);
  await expect(page.getByTestId("markets-table").getByRole("row")).toHaveCount(3);
  await look(page, "markets-pair");
});

async function look(page: Page, name: string) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; window.dispatchEvent(new Event("tip:theme")); }, theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/${name}-${theme}-${width}.png`, fullPage: true });
    }
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}
