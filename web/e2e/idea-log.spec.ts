import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

// The idea log against the real API and PostgreSQL. Expected results are worked out by hand.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.IDEA_SCREENSHOT_DIR ?? "test-results/idea-screens";
const NAME = `I${Date.now().toString(36).toUpperCase()}`;
const PLAN = { currency: "USD", start_date: "2026-01-05", start_price: "100", expires_on: "2026-03-31", thesis: "Margins recover after the price rise",
  evidence: "Annual report 2025, page 12, published 3 Feb 2026", risks: "Demand could fall faster than costs", invalidation: "Margin below 20 % in the next report" };

async function fill(page: Page, values: Record<string, string>) {
  for (const [id, value] of Object.entries(values)) await page.getByTestId(id).fill(value);
}
async function clean(page: Page) {
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
}
async function theme(page: Page, value: string) {
  await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, value);
  await page.evaluate(() => Promise.all(document.getAnimations().map((animation) => animation.finished.catch(() => undefined))));
}
async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
}

test("write an idea down, add its outcome, read how often you were right and remove it", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  const anonymous = await page.request.post("/api/personal-ideas", { data: {}, headers: { origin: "http://127.0.0.1:3003" }, maxRedirects: 0 });
  expect(anonymous.status()).toBe(401);
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  const foreign = await page.request.post("/api/personal-ideas", { data: {}, headers: { origin: "http://elsewhere.example" } });
  expect(foreign.status()).toBe(403);
  await page.goto("/investments/ideas");
  await expect(page.getByRole("heading", { name: "Your first idea" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/empty.png`, fullPage: true });

  await page.getByTestId("idea-new").click();
  await page.getByTestId("idea-save").click();
  await expect(page.getByTestId("idea-problems")).toBeVisible();
  await expect(page.getByTestId("instrument_name")).toBeFocused();
  await expect(page.locator("#risks-problem")).toContainText("strongest argument against");
  await clean(page);
  await page.screenshot({ path: `${SHOTS}/form-problems.png`, fullPage: true });

  // An idea whose last day has passed asks for its outcome.
  await fill(page, { instrument_name: NAME, ...PLAN, benchmark_name: "Index", benchmark_start: "5000" });
  await page.getByTestId("direction-up").check();
  await page.getByTestId("idea-save").click();
  await expect(page.getByText("Idea saved.")).toBeVisible();
  await expect(page.getByTestId(`idea-${NAME}`)).toContainText("Outcome missing");
  await expect(page.getByTestId("ideas-overdue")).toBeVisible();
  await expect(page.getByText("Figures appear here once an idea has an outcome.")).toBeVisible();

  // 110 / 100 - 1 = 10 %; the index rose 5 %, so 5 points more.
  await page.getByRole("link", { name: NAME, exact: true }).click();
  await page.getByTestId("idea-end").click();
  await page.getByTestId("idea-save").click();
  await expect(page.locator("#end_price-problem")).toBeVisible();
  await fill(page, { end_date: "2026-04-01", end_price: "110", benchmark_end: "5250", lesson: "The report was enough" });
  await page.getByTestId("end_reason-expired").check();
  await page.getByTestId("acted-no").check();
  await page.getByTestId("idea-save").click();
  await expect(page.locator("#end_date-problem")).toContainText("on or before the day the idea ends");
  await page.screenshot({ path: `${SHOTS}/outcome-form.png`, fullPage: true });
  await page.getByTestId("end_date").fill("2026-03-31");
  await page.getByTestId("idea-save").click();
  await expect(page.getByRole("heading", { name: "You were right" })).toBeVisible();
  await expect(page.getByTestId("idea-move")).toHaveText("+10.00%");
  await expect(page.getByTestId("idea-against")).toHaveText("+5.00%");

  // An expectation rewritten afterwards stays visible, with its first wording.
  await page.getByTestId("idea-change").click();
  await page.getByTestId("thesis").fill("It was obvious");
  await page.getByTestId("idea-save").click();
  await expect(page.getByTestId("idea-history")).toContainText("Changed expectation");
  await expect(page.getByTestId("idea-history")).toContainText(`Before: ${PLAN.thesis}`);
  for (const value of ["dark", "light"]) {
    await theme(page, value);
    await clean(page);
    await page.screenshot({ path: `${SHOTS}/idea-${value}.png`, fullPage: true });
  }

  // A fall expected from 50, but the price rose to 52: -4 %. Average (10 - 4) / 2 = 3 %.
  await page.getByRole("link", { name: "All ideas" }).click();
  await page.getByTestId("idea-new").click();
  await fill(page, { instrument_name: `${NAME}D`, ...PLAN, start_price: "50" });
  await page.getByTestId("direction-down").check();
  await page.getByTestId("state-closed").check();
  await page.getByTestId("end_reason-invalidated").check();
  await fill(page, { end_date: "2026-02-10", end_price: "52" });
  await page.getByTestId("idea-save").click();
  await expect(page.getByTestId("idea-share")).toHaveText("50%");
  // Two ideas, one right: the Wilson interval is 9.45 % to 90.55 %.
  await expect(page.getByTestId("idea-range")).toContainText("between 9% and 91%");
  await expect(page.getByTestId("idea-average")).toHaveText("+3.00%");
  await expect(page.getByTestId("idea-lead")).toHaveText("+5.00%");
  await expect(page.getByTestId("idea-figures")).toContainText("1 of 1");
  await expect(page.getByTestId("idea-hindsight")).toContainText("2 of 2 written down after the start; 1 of 2 changed later");
  await expect(page.getByTestId(`idea-${NAME}D`)).toContainText("Written down after it had ended");
  await expect(page.getByTestId("ideas-overdue")).toHaveCount(0);
  for (const value of ["light", "dark"]) {
    await page.goto("/investments/ideas");
    await theme(page, value);
    for (const width of [390, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await fits(page);
      await page.screenshot({ path: `${SHOTS}/ideas-${value}-${width}.png`, fullPage: true });
    }
    await clean(page);
  }

  // Two windows: the older one is told, and nothing is overwritten.
  await page.getByRole("link", { name: `${NAME}D`, exact: true }).click();
  await expect(page.getByTestId("idea-change")).toBeVisible();
  const other = await page.context().newPage();
  await other.goto(page.url());
  await other.getByTestId("idea-change").click();
  await page.getByTestId("idea-change").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await fits(page);
  await page.screenshot({ path: `${SHOTS}/form-390.png`, fullPage: true });
  await page.getByTestId("lesson").fill("Too early");
  await page.getByTestId("idea-save").click();
  await expect(page.getByTestId("idea-history")).toContainText("Changed lesson");
  await other.getByTestId("end_price").fill("53");
  await other.getByTestId("idea-save").click();
  await expect(other.getByTestId("idea-failure")).toContainText("changed in another window");
  await other.close();
  await page.setViewportSize({ width: 1440, height: 900 });

  for (const name of [`${NAME}D`, NAME]) {
    await page.goto("/investments/ideas");
    await page.getByRole("link", { name, exact: true }).click();
    await page.getByTestId("idea-remove").click();
    const address = page.url();
    await page.getByTestId("void_reason").fill("Browser test");
    await page.getByTestId("idea-remove-confirm").click();
    await expect(page).toHaveURL(/\/investments\/ideas$/);
    await expect(page.getByTestId(`idea-${name}`)).toHaveCount(0);
    await page.goto(address);
    await expect(page.getByText("This idea was removed")).toBeVisible();
    await expect(page.getByTestId("idea-change")).toHaveCount(0);
  }
});
