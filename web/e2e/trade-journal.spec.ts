import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// The trade journal against the real API and PostgreSQL. Expected results are worked out by hand.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.JOURNAL_SCREENSHOT_DIR ?? "test-results/journal-screens";
const NAME = `J${Date.now().toString(36).toUpperCase()}`;

async function fill(page: Page, values: Record<string, string>) {
  for (const [id, value] of Object.entries(values)) await page.getByTestId(id).fill(value);
}
async function record(page: Page, values: Record<string, string>, direction: "long" | "short") {
  await page.getByTestId("journal-new").click();
  await fill(page, { currency: "USD", ...values });
  await page.getByTestId(`direction-${direction}`).check();
}
async function clean(page: Page) {
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
}
async function theme(page: Page, value: string) {
  await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, value);
  // Buttons fade to the new theme's colors; contrast is judged on the settled ones.
  await page.evaluate(() => Promise.all(document.getAnimations().map((animation) => animation.finished.catch(() => undefined))));
}

test("record a trade, close it, correct it, read the figures and remove it", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  const anonymous = await page.request.post("/api/personal-trade-journal", { data: {}, headers: { origin: "http://127.0.0.1:3003" }, maxRedirects: 0 });
  expect(anonymous.status()).toBe(401);
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  const foreign = await page.request.post("/api/personal-trade-journal", { data: {}, headers: { origin: "http://elsewhere.example" } });
  expect(foreign.status()).toBe(403);
  await page.getByRole("link", { name: "Trade journal" }).first().click();
  await expect(page.getByRole("heading", { name: "Your first trade" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/empty.png`, fullPage: true });

  // An empty form names every field it needs, and nothing is saved.
  await page.getByTestId("journal-new").click();
  await page.getByTestId("journal-save").click();
  await expect(page.getByTestId("journal-problems")).toBeVisible();
  await expect(page.getByTestId("instrument_name")).toBeFocused();
  await expect(page.getByTestId("reason")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("stop_price")).toHaveAttribute("aria-invalid", "false");
  await clean(page);
  await page.screenshot({ path: `${SHOTS}/form-problems.png`, fullPage: true });
  await page.getByRole("button", { name: "Cancel" }).click();

  await record(page, { instrument_name: NAME, quantity: "10", entry_date: "2026-01-05", entry_price: "100", stop_price: "101", setup: "Breakout", reason: "Closed above its range" }, "long");
  await page.getByTestId("journal-save").click();
  await expect(page.locator("#stop_price-problem")).toContainText("the stop is below the entry price");
  await page.getByTestId("stop_price").fill("95");
  await page.getByTestId("journal-save").click();
  await expect(page.getByText("Trade saved.")).toBeVisible();
  await expect(page.getByTestId(`trade-${NAME}`)).toContainText("Open");
  await expect(page.getByText("Results appear here once a trade is closed.")).toBeVisible();

  // Close it: (112.5 - 100) * 10 - 3 = 122, and 122 / 50 = 2.44 R.
  await page.getByRole("link", { name: NAME }).click();
  await page.getByTestId("trade-close").click();
  await fill(page, { exit_date: "2026-01-09", exit_price: "112.5" });
  await page.getByTestId("journal-save").click();
  await expect(page.locator("#fees-problem")).toContainText("Type 0 if there were none");
  await fill(page, { fees: "3", lesson: "Waiting for the close helped" });
  await page.getByTestId("followed_plan-yes").check();
  await page.getByTestId("journal-save").click();
  await expect(page.getByTestId("trade-result")).toHaveText("+122.00 USD");
  await expect(page.getByTestId("trade-facts")).toContainText("+2.44");

  // A stop moved afterwards is saved as a new version and stays visible.
  await page.getByTestId("trade-change").click();
  await page.getByTestId("stop_price").fill("90");
  await page.getByTestId("journal-save").click();
  await expect(page.getByTestId("trade-history")).toContainText("Changed stop");
  await expect(page.getByTestId("trade-history").getByRole("row")).toHaveCount(4);
  await theme(page, "dark");
  await clean(page);
  await page.screenshot({ path: `${SHOTS}/trade-dark.png`, fullPage: true });
  await theme(page, "light");
  await clean(page);
  await page.screenshot({ path: `${SHOTS}/trade-light.png`, fullPage: true });

  // A losing short, entered after it had ended: (50 - 54) * 20 - 2 = -82, and -82 / 40 = -2.05 R.
  await page.getByRole("link", { name: "All trades" }).click();
  await record(page, { instrument_name: `${NAME}S`, quantity: "20", entry_date: "2026-01-06", entry_price: "50", stop_price: "52", reason: "Failed at the high" }, "short");
  await page.getByTestId("state-closed").check();
  await fill(page, { exit_date: "2026-01-12", exit_price: "54", fees: "2" });
  await page.getByTestId("journal-save").click();
  const figures = page.getByTestId("figures-USD");
  await expect(figures.getByTestId("journal-net")).toHaveText("+40.00");
  // Two trades, one won: the Wilson interval is 9.45 % to 90.55 %.
  await expect(figures.getByTestId("win-range")).toContainText("between 9% and 91%");
  await expect(figures).toContainText("1 of 2 entered after the trade had ended; 1 of 2 with a stop, setup or reason changed later");
  await expect(page.getByTestId(`trade-${NAME}S`)).toContainText("Entered after it had ended");
  for (const value of ["light", "dark"]) {
    await page.goto("/trade-journal");
    await theme(page, value);
    for (const width of [390, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${SHOTS}/journal-${value}-${width}.png`, fullPage: true });
    }
    await clean(page);
  }

  // Two windows: the older one is told, and nothing is overwritten.
  await page.getByRole("link", { name: `${NAME}S` }).click();
  await expect(page.getByTestId("trade-change")).toBeVisible();
  const other = await page.context().newPage();
  await other.goto(page.url());
  await other.getByTestId("trade-change").click();
  await page.getByTestId("trade-change").click();
  await page.getByTestId("lesson").fill("Too early");
  await page.getByTestId("journal-save").click();
  await expect(page.getByTestId("trade-history")).toContainText("Changed lesson");
  await other.getByTestId("fees").fill("9");
  await other.getByTestId("journal-save").click();
  await expect(other.getByTestId("journal-failure")).toContainText("changed in another window");
  await other.close();

  // Removing takes a trade out of the list and the figures, not out of its history.
  for (const name of [`${NAME}S`, NAME]) {
    await page.goto("/trade-journal");
    await page.getByRole("link", { name, exact: true }).click();
    await page.getByTestId("trade-remove").click();
    const address = page.url();
    await page.getByTestId("void_reason").fill("Browser test");
    await page.getByTestId("journal-remove-confirm").click();
    await expect(page).toHaveURL(/\/trade-journal$/);
    await expect(page.getByTestId(`trade-${name}`)).toHaveCount(0);
    await page.goto(address);
    await expect(page.getByText("This trade was removed")).toBeVisible();
    await expect(page.getByTestId("trade-change")).toHaveCount(0);
  }
});
