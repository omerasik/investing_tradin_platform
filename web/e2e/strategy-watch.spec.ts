import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// A saved test against the trade journal, on the real API. The journal knows only days and refuses later ones, so a trade that
// counts cannot be written on the day of the test. The alarm is therefore shown from an answer in the server's own form.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const NAME = `Watch ${Date.now().toString(36)}`;
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

async function fill(page: Page, values: Record<string, string>) {
  for (const [id, value] of Object.entries(values)) await page.getByTestId(id).fill(value);
}

async function look(page: Page, name: string) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    await page.evaluate(() => Promise.all(document.getAnimations().map((animation) => animation.finished.catch(() => undefined))));
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.getByTestId("still-working").screenshot({ path: `${SHOTS}/${name}-${theme}-${width}.png` });
    }
    expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze()).violations).toEqual([]);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test("later trades of a setup are compared with a saved test", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.goto("/strategy-lab/builder");
  await page.getByTestId("series").selectOption({ label: await page.getByTestId("series").locator("option", { hasText: "ZZPERP" }).innerText() });
  await page.getByTestId("timeframe").selectOption("1h");
  await fill(page, { capital: "1000", check_percent: "30", share_percent: "100", fee_percent: "0.05", half_spread_percent: "0.01", slippage_percent: "0.02", long_carry_percent_per_year: "0" });
  // Short averages, because a test needs at least 20 trades before it can say what to expect.
  await fill(page, { "long_entry-0-left-length": "2", "long_entry-0-right-length": "5", "long_exit-0-left-length": "2", "long_exit-0-right-length": "5" });
  await page.getByTestId("run-test").click();
  await page.getByTestId("save-test").click();
  await page.getByTestId("test_name").fill(NAME);
  await page.getByTestId("decision-save").click();
  await expect(page.getByText("Test saved.")).toBeVisible();
  const open = async () => { await page.goto("/strategy-lab/saved"); await page.getByRole("link", { name: NAME }).click(); await expect(page.getByTestId("still-working")).toBeVisible(); };
  await open();
  const section = page.getByTestId("still-working");
  await expect(section).toContainText("Give every trade of this strategy the same setup");

  await page.goto("/trade-journal");
  await page.getByTestId("journal-new").click();
  await fill(page, { instrument_name: "ZZPERP", currency: "USD", quantity: "2", entry_date: "2026-01-05", entry_price: "50", setup: NAME, reason: "The rules said so" });
  await page.getByTestId("direction-long").check();
  await page.getByTestId("journal-save").click();
  await page.getByTestId("trade-ZZPERP").getByRole("link").click();
  await page.getByTestId("trade-close").click();
  await fill(page, { exit_date: "2026-01-06", exit_price: "51", fees: "1" });
  await page.getByTestId("followed_plan-yes").check();
  await page.getByTestId("journal-save").click();
  await expect(page.getByTestId("trade-result")).toHaveText("+1.00 USD");
  const trade = new URL(page.url()).pathname;

  await open();
  await expect(page.getByTestId("watch-setup")).toHaveValue(NAME); // the only one
  const answer = page.waitForResponse("**/api/strategy-watch");
  await page.getByTestId("watch-compare").click();
  const body = await (await answer).json();
  const result = page.getByTestId("watch-result");
  await expect(result).toContainText("The test itself earned nothing");
  await expect(result).toContainText("Not counted: 1 trade entered on or before the day of the test.");
  await expect(result).toContainText(`At any time within ${body.watch} trades`);
  await look(page, "watch-empty");

  const row = (result_percent: string, behind_percent: string, closed_on: string) => ({ trade_id: trade.split("/").at(-1), closed_on, instrument: "ZZPERP", result_percent, behind_percent });
  await page.route("**/api/strategy-watch", (route) => route.fulfill({ json: { ...body, limit_percent: "9.50000000", alarm_after: 2, as_far_behind_percent: "3.10", expected: { ...body.expected, average_percent: "0.20000000" }, trades: [
    { ...row("-4.00000000", "4.20000000", "2027-01-05"), trade_id: "1" }, { ...row("-6.00000000", "10.40000000", "2027-01-06"), trade_id: "2" }, { ...row("5.00000000", "5.60000000", "2027-01-08"), trade_id: "3" }] } }));
  await page.getByTestId("watch-setup").selectOption("");
  await expect(result).toHaveCount(0);
  await page.getByTestId("watch-setup").selectOption(NAME);
  await page.getByTestId("watch-compare").click();
  await expect(page.getByTestId("watch-words")).toContainText("After trade 2 your results were further behind");
  await expect(page.getByTestId("watch-trades").getByRole("row", { name: /2027-01-06/ })).toContainText("10.40% (alarm)");
  await look(page, "watch-alarm");
  await page.unroute("**/api/strategy-watch");
  await page.getByTestId("watch-setup").selectOption("");
  await page.getByTestId("watch-compare").click();
  await expect(page.getByTestId("watch-refused")).toContainText("Choose the setup");

  // Both removed again, so that other checks find an empty journal.
  await page.goto(trade);
  await page.getByTestId("trade-remove").click();
  await page.getByTestId("void_reason").fill("End of the check");
  await page.getByTestId("journal-remove-confirm").click();
  await expect(page).toHaveURL(/\/trade-journal$/);
  await open();
  await page.getByTestId("test-remove").click();
  await page.getByTestId("void_reason").fill("End of the check");
  await page.getByTestId("test-remove-confirm").click();
  await expect(page).toHaveURL(/\/strategy-lab\/saved$/);
});
