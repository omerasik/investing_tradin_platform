import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// The planner against the real API. Expected figures are worked out by hand from the typed inputs.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results/planner-screens";

async function open(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/trade-planner");
}

const VALUES: Record<string, string> = {
  entry_price: "100", stop_price: "95", "targets.0.price": "110", "targets.0.close_percent": "100", equity: "10000",
  entry_fee_percent: "0.1", exit_fee_percent: "0.2", slippage_percent: "0.05", quantity_step: "0.001", minimum_notional: "5", contract_multiplier: "1",
};

test("plan a trade from typed numbers, with refusals, keyboard and themes", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  const anonymous = await page.request.post("/api/trade-planner", { data: {}, headers: { origin: "http://127.0.0.1:3003" }, maxRedirects: 0 });
  expect(anonymous.status()).toBe(401);
  await open(page);
  const foreign = await page.request.post("/api/trade-planner", { data: {}, headers: { origin: "http://elsewhere.example" } });
  expect(foreign.status()).toBe(403);

  // Reachable from the navigation, and nothing is filled in.
  await expect(page.getByRole("link", { name: "Trade planner" }).first()).toBeVisible();
  for (const box of await page.locator("form[aria-label='Trade plan inputs'] input[type=text]").all()) await expect(box).toHaveValue("");
  await expect(page.locator("input[name=side]:checked")).toHaveCount(0);
  await expect(page.getByTestId("plan-missing")).toContainText("Side, Entry price, Stop price");
  await page.screenshot({ path: `${SHOTS}/empty-dark.png`, fullPage: true });

  await page.getByTestId("side-long").focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("Tab");
  await expect(page.getByTestId("entry_price")).toBeFocused();
  for (const [id, value] of Object.entries(VALUES)) await page.getByTestId(id).fill(value);
  await expect(page.getByTestId("plan-missing")).toHaveText("Risk per trade");
  await page.getByTestId("risk-mode-amount").check();
  await page.getByTestId("risk").fill("100");
  // 100 / (100.05 - 94.9525 + 0.10005 + 0.189905) = 18.561...
  await expect(page.getByTestId("plan-quantity")).toHaveText("18.561");
  await expect(page.getByTestId("plan-loss")).toHaveAttribute("title", "99.99655226");
  await expect(page.getByTestId("plan-gross-rr")).toHaveText("2.00");
  await expect(page.getByTestId("plan-net-rr")).toHaveText("1.7772");
  await expect(page.getByTestId("plan-limits")).toContainText("liquidation price is not calculated");
  await expect(page.getByTestId("plan-limits")).toContainText("gap");

  // Refusals name the input and remove the old result.
  await page.getByTestId("stop_price").fill("101");
  await expect(page.getByTestId("plan-refused")).toContainText("The stop of a long position must be below the entry.");
  await expect(page.getByTestId("plan-quantity")).toHaveCount(0);
  await expect(page.getByTestId("stop_price")).toHaveAttribute("aria-invalid", "true");
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${SHOTS}/refused-dark.png`, fullPage: true });
  await page.getByTestId("stop_price").fill("99.5");
  await expect(page.getByTestId("plan-refused")).toContainText("State the leverage");
  await page.getByTestId("leverage").fill("5");
  await expect(page.getByTestId("plan-margin")).toBeVisible();

  await page.getByTestId("stop_price").fill("95");
  await page.getByTestId("targets.0.close_percent").fill("60");
  await page.getByTestId("add-target").click();
  await page.getByTestId("targets.1.price").fill("120");
  await page.getByTestId("targets.1.close_percent").fill("30");
  await expect(page.locator("#targets-problem")).toContainText("add up to 90 percent");
  await page.getByTestId("targets.1.close_percent").fill("40");
  await expect(page.getByTestId("plan-targets").locator("tbody tr")).toHaveCount(2);

  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    // Buttons fade to the new theme's colors; contrast is judged on the settled ones.
    await page.evaluate(() => Promise.all(document.getAnimations().map((animation) => animation.finished)));
    const axe = await new AxeBuilder({ page }).analyze();
    expect(axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `${SHOTS}/desktop-${theme}.png`, fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await expect(page.getByTestId("plan-summary")).toContainText("Size 18.561");
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `${SHOTS}/mobile-${theme}-top.png` });
    await page.getByTestId("plan-summary").click();
    await expect(page.getByTestId("plan-quantity")).toBeInViewport();
    await page.screenshot({ path: `${SHOTS}/mobile-${theme}-plan.png` });
    await page.getByTestId("plan-costs").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/mobile-${theme}-tables.png` });
    await page.setViewportSize({ width: 1440, height: 1000 });
  }

  // The plan goes to the journal: contracts become units, and nothing is saved before the reader says so.
  await page.getByTestId("contract_multiplier").fill("10");
  await expect(page.getByTestId("plan-quantity")).toHaveText("1.856");
  await page.getByTestId("plan-to-journal").click();
  await expect(page.getByTestId("journal-from-plan")).toBeVisible();
  for (const [id, value] of Object.entries({ quantity: "18.56", entry_price: "100", stop_price: "95", instrument_name: "", entry_date: "", reason: "" }))
    await expect(page.getByTestId(id)).toHaveValue(value);
  await expect(page.getByTestId("direction-long")).toBeChecked();
  await page.screenshot({ path: `${SHOTS}/to-journal.png`, fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 1000 });
  for (const [id, value] of Object.entries({ instrument_name: "PLANNED", currency: "USD", entry_date: "2026-01-05", entry_price: "100.1", reason: "As planned" })) await page.getByTestId(id).fill(value);
  await page.getByTestId("journal-save").click();
  await expect(page.getByText("Trade saved.")).toBeVisible();
  await expect(page).toHaveURL(/\/trade-journal$/);
  await expect(page.getByTestId("trade-PLANNED")).toContainText("18.56");
  await page.getByTestId("journal-new").click();
  await expect(page.getByTestId("quantity")).toHaveValue("");
  await expect(page.getByTestId("journal-from-plan")).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId("journal-form")).toHaveCount(0);

  await page.goto("/trade-planner");
  // Nothing is kept: the planner starts empty.
  await expect(page.getByTestId("entry_price")).toHaveValue("");
});
