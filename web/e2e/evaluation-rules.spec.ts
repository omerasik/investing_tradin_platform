import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// A test is saved in the builder and then tried under typed rules, on a generated history that the API reads from its research store.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const NAME = `Rules ${Date.now().toString(36)}`;
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

test("a saved test is tried under the rules of an evaluation", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.goto("/strategy-lab/builder");
  await page.getByTestId("series").selectOption({ label: await page.getByTestId("series").locator("option", { hasText: "ZZPERP" }).innerText() });
  await page.getByTestId("timeframe").selectOption("1h");
  for (const [id, value] of Object.entries({ capital: "1000", check_percent: "30", share_percent: "100", fee_percent: "0.05", half_spread_percent: "0.01", slippage_percent: "0.02", long_carry_percent_per_year: "0" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("run-test").click();
  await page.getByTestId("save-test").click();
  await page.getByTestId("test_name").fill(NAME);
  await page.getByTestId("decision-save").click();
  await expect(page.getByText("Test saved.")).toBeVisible();

  await page.goto("/strategy-lab/saved");
  await page.getByRole("link", { name: NAME }).click();
  await page.getByTestId("open-evaluation").click();
  await expect(page).toHaveURL(/\/strategy-lab\/evaluation\?test=/);
  await expect(page.getByTestId("test_id").locator("option:checked")).toContainText(NAME);

  // No rule has a default: every one is asked for.
  await page.getByTestId("run-rules").click();
  const refused = page.getByTestId("rules-refused");
  await expect(refused).toContainText("Where the rules come from is missing.");
  await expect(refused).toContainText("The profit target is missing.");
  await expect(refused).toContainText("The restriction around news is missing.");
  await expect(page.getByTestId("initial_balance")).toHaveAttribute("aria-invalid", "true");

  await page.getByTestId("source-firm_published_document").check();
  for (const [id, value] of Object.entries({ days: "5", firm: "Example Firm", program: "One step 10k", document_url: "https://example.com/rules", document_version: "December 2026", retrieved_on: "2026-01-02", initial_balance: "10000", currency: "usd", daily_reset_local_time: "00:00", time_zone: "UTC" })) await page.getByTestId(id).fill(value);
  for (const id of ["has_daily_loss-yes", "has_drawdown-yes", "touching-yes", "has_target-yes", "has_best_day-no", "has_minimum_days-yes", "has_leverage-no", "has_markets-no"]) await page.getByTestId(id).check();
  await page.getByTestId("daily_loss_amount").fill("300");
  await page.getByTestId("daily_loss_reference").selectOption("START_OF_DAY_BALANCE");
  await page.getByTestId("daily_loss_open-yes").check();
  await page.getByTestId("drawdown_amount").fill("400");
  await page.getByTestId("drawdown_kind").selectOption("TRAILING_END_OF_DAY");
  await page.getByTestId("drawdown_open-yes").check();
  await page.getByTestId("peak_open-no").check();
  await page.getByTestId("target_amount").fill("300");
  await page.getByTestId("target_open-no").check();
  await page.getByTestId("minimum_trading_days").fill("1");
  await page.getByTestId("news").selectOption("NO_FILLS_IN_WINDOW");
  await page.getByTestId("weekend").selectOption("NOT_IN_RULEBOOK");
  await page.getByTestId("run-rules").click();
  await expect(refused.getByRole("listitem")).toHaveText(["The total loss limit: whether it stops at the starting balance is missing."]);
  await page.getByTestId("drawdown_lock-yes").check();
  await page.getByTestId("run-rules").click();

  const result = page.getByTestId("rules-result");
  await expect(result).toContainText("Example Firm, One step 10k.");
  await expect(result.getByRole("link", { name: "the document you named" })).toHaveAttribute("href", "https://example.com/rules");
  await expect(page.getByTestId("rules-notes")).toContainText("The restriction around news was not checked.");
  await expect(page.getByTestId("rules-notes")).toContainText("So few can be luck");
  await expect(page.getByTestId("rules-build-target")).toContainText("of the first days");
  await expect(page.getByTestId("rules-check-table")).toContainText("Total loss limit broken");
  await expect(page.getByTestId("rules-limits")).toContainText("The rules of the strategy were chosen on the first part");
  await look(page, "evaluation-rules");

  // Saved rules come back in a new visit; a change is a new version and the old one stays.
  await page.getByTestId("rules_name").fill(NAME);
  await page.getByTestId("rules-save").click();
  await expect(page.getByText("Rules saved.")).toBeVisible();
  await expect(page.getByTestId("rules-save")).toBeDisabled();
  await page.getByTestId("daily_loss_amount").fill("250");
  await page.getByTestId("document_version").fill("January 2027");
  await page.getByTestId("rules-save").click();
  await expect(page.getByText("Saved as version 2.")).toBeVisible();
  await page.reload();
  await expect(page.getByTestId("initial_balance")).toHaveValue("");
  await page.getByTestId("saved_rules").selectOption({ label: NAME });
  await expect(page.getByTestId("daily_loss_amount")).toHaveValue("250");
  await page.getByTestId("saved_version").selectOption("1");
  await expect(page.getByTestId("daily_loss_amount")).toHaveValue("300");
  await expect(page.getByTestId("document_version")).toHaveValue("December 2026");
  await expect(page.getByTestId("rules-save")).toBeEnabled();
  await page.getByTestId("days").fill("5");
  await page.getByTestId("run-rules").click();
  await expect(result).toContainText("version December 2026");
  await look(page, "evaluation-rules-saved");

  // Incomplete rules are not saved.
  await page.getByTestId("saved_rules").selectOption("");
  await page.getByTestId("target_amount").fill("");
  await page.getByTestId("rules_name").fill("Incomplete");
  await page.getByTestId("rules-save").click();
  await expect(page.getByText("Only complete rules can be saved.")).toBeVisible();
  await expect(page.getByTestId("target_amount")).toHaveAttribute("aria-invalid", "true");
  await page.getByTestId("saved_rules").selectOption({ label: NAME });
  await page.getByTestId("rules-remove").click();
  await page.getByTestId("void_reason").fill("End of the check");
  await page.getByTestId("rules-remove-confirm").click();
  await expect(page.getByTestId("saved_rules").locator("option", { hasText: NAME })).toHaveCount(0);
  await page.getByTestId("run-rules").click();

  // One change removes the result. Made-up rules say so.
  await page.getByTestId("source-fictional_fixture").check();
  await expect(result).toHaveCount(0);
  await page.getByTestId("run-rules").click();
  await expect(result).toContainText("Made-up rules");

  // The rules of FTMO are filled in once the size is known; what its page does not say is still asked.
  await page.getByTestId("initial_balance").fill("");
  await page.getByTestId("ftmo_program").selectOption("1-step");
  await expect(page.getByTestId("ftmo-note")).toContainText("Type the size of the account first.");
  await page.getByTestId("initial_balance").fill("100000");
  await page.getByTestId("ftmo_program").selectOption("1-step");
  await expect(page.getByTestId("daily_loss_amount")).toHaveValue("3000");
  await expect(page.getByTestId("best_day_share_percent")).toHaveValue("50");
  await page.getByTestId("run-rules").click();
  await expect(refused.getByRole("listitem")).toHaveText(["The highest leverage is missing."]);
  await page.getByTestId("has_leverage-no").check();
  await page.getByTestId("run-rules").click();
  await expect(result).toContainText("FTMO, 1-Step, 100000.");
  await look(page, "evaluation-rules-ftmo");

  // Longer than the prices, then a day that begins inside a candle's hour.
  await page.getByTestId("days").fill("300");
  await page.getByTestId("run-rules").click();
  await expect(page.getByTestId("days")).toHaveAttribute("aria-invalid", "true");
  await page.getByTestId("days").fill("5");
  await page.getByTestId("daily_reset_local_time").fill("00:30");
  await page.getByTestId("run-rules").click();
  await expect(refused).toContainText("Choose a saved test with shorter candles.");

  // Off the list again, so that a repeated run starts from the same state.
  await page.goto("/strategy-lab/saved");
  await page.getByRole("link", { name: NAME }).click();
  await page.getByTestId("test-remove").click();
  await page.getByTestId("void_reason").fill("End of the check");
  await page.getByTestId("test-remove-confirm").click();
  await expect(page).toHaveURL(/\/strategy-lab\/saved$/);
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
