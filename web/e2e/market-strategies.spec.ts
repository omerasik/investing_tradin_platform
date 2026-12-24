import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// A rotation and a pair from the form to the exact engine and back, on generated histories that the API reads from its research store.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const NAME = `Rotation ${Date.now().toString(36)}`;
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
  await expect(page.getByTestId("markets-luck")).toContainText("the same price moves of both markets came in a random order.");
  await expect(page.getByTestId("markets-days")).toHaveCount(0);
  await expect(page.getByTestId("markets-table").getByRole("row")).toHaveCount(3);
  await look(page, "markets-pair");
});

test("a saved rotation is found again, counted and tried under evaluation rules", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/strategy-lab/markets");
  const result = page.getByTestId("markets-result");
  for (const box of await page.getByTestId("markets").getByRole("checkbox").all()) await box.check();
  await page.getByTestId("timeframe").selectOption("1h");
  for (const [id, value] of Object.entries({ capital: "10000", invested_percent: "100", check_percent: "30", fee_percent: "0.05", half_spread_percent: "0.01", slippage_percent: "0.02", long_carry_percent_per_year: "0", average_length: "50" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("run-test").click();
  await expect(result).toBeVisible();

  // Saved with the decision, and a second one makes the luck test of both worth less.
  await page.getByTestId("save-test").click();
  await expect(page.getByTestId("test_name")).toHaveValue("Price change (%), 30 candles, 2 of 4 markets");
  await page.getByTestId("test_name").fill(NAME);
  await page.getByTestId("verdict-rejected").check();
  await page.getByTestId("test_reason").fill("No better than luck");
  await page.getByTestId("decision-save").click();
  await expect(page.getByText("Test saved.")).toBeVisible();
  await page.getByTestId("run-test").click();
  await expect(page.getByRole("alert").filter({ hasText: "You rejected these rules before" })).toContainText(NAME);
  await page.getByTestId("test-anyway").click();
  await expect(result).toBeVisible();
  await page.getByTestId("score_length").fill("40");
  await page.getByTestId("run-test").click();
  await expect(result).toBeVisible();
  await page.getByTestId("save-test").click();
  await page.getByTestId("test_name").fill(`${NAME} second`);
  await page.getByTestId("decision-save").click();
  await expect(page.getByText("Test saved.")).toBeVisible();

  await page.goto("/strategy-lab/saved");
  await expect(page.getByTestId("saved-test").filter({ hasText: `${NAME} second` })).toContainText("Equal parts");
  await look(page, "markets-saved-list");
  await page.getByRole("link", { name: NAME, exact: true }).click();
  await expect(page.getByTestId("test-settings")).toContainText("Closing price is above Average price (50)");
  await expect(page.getByTestId("luck-worth")).toContainText(/You saved \d+ different rotations or pairs on these prices/);
  await expect(page.getByTestId("builder-comparison")).toContainText("Equal parts");
  await look(page, "markets-saved");
  await page.getByTestId("open-evaluation").click();
  await expect(page.getByTestId("test_id").locator("option:checked")).toContainText(NAME);
  await page.getByTestId("source-fictional_fixture").check();
  for (const [id, value] of Object.entries({ days: "5", initial_balance: "10000", currency: "usd", daily_reset_local_time: "00:00", time_zone: "UTC" })) await page.getByTestId(id).fill(value);
  for (const id of ["has_daily_loss-no", "has_drawdown-no", "touching-yes", "has_target-yes", "target_open-yes", "has_best_day-no", "has_minimum_days-no", "has_leverage-no", "has_markets-no"]) await page.getByTestId(id).check();
  await page.getByTestId("target_amount").fill("300");
  await page.getByTestId("news").selectOption("NOT_IN_RULEBOOK");
  await page.getByTestId("weekend").selectOption("NOT_IN_RULEBOOK");
  await page.getByTestId("run-rules").click();
  await expect(page.getByTestId("rules-build-target")).toContainText("of the first days");
  await expect(page.getByTestId("rules-limits")).toContainText("Markets that failed or were delisted are missing");

  // Back in the builder with the same rules, then off the list again.
  await page.goto("/strategy-lab/saved");
  for (const name of [`${NAME} second`, NAME]) {
    await page.getByRole("link", { name, exact: true }).click();
    if (name === NAME) {
      await page.getByTestId("open-in-builder").click();
      await expect(page.getByTestId("average_length")).toHaveValue("50");
      await expect(page.getByTestId("score_length")).toHaveValue("30");
      await expect(page.getByTestId("markets").getByRole("checkbox", { checked: true })).toHaveCount(4);
      await page.goBack();
    }
    await page.getByTestId("test-remove").click();
    await page.getByTestId("void_reason").fill("End of the check");
    await page.getByTestId("test-remove-confirm").click();
    await expect(page).toHaveURL(/\/strategy-lab\/saved$/);
  }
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
