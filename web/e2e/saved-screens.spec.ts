import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Saved screens against the real API and PostgreSQL (playwright.portfolio.config.ts).
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const PATH = "/instruments/screener";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function save(page: Page, name: string) {
  await page.getByTestId("save-screen").click();
  await page.getByTestId("screen-name").fill(name);
  await page.getByTestId("screen-save").click();
}

test("name a screen, open it in a new browser, replace it and remove it", async ({ browser }) => {
  const first = await browser.newContext();
  const page = await first.newPage();
  await signIn(page);
  expect((await page.request.post("/api/personal-saved-screens", { data: {}, headers: { origin: "http://elsewhere.example" } })).status()).toBe(403);
  await page.goto(PATH);
  await expect(page.getByTestId("screener-form")).toBeVisible();
  await expect(page.getByTestId("saved-screens")).toHaveCount(0); // nothing chosen, nothing saved
  await page.goto(`${PATH}?query=ZZ&asset_class=ETF`);
  await save(page, "My funds");
  const bar = page.getByTestId("saved-screens");
  await expect(bar.getByRole("link", { name: "My funds" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("save-screen")).toHaveCount(0);

  // A used name asks first.
  await page.goto(`${PATH}?query=ZZ&asset_class=EQUITY&filter=pe_annual:lte:15`);
  await save(page, "my FUNDS");
  await expect(bar).toContainText('You already have a screen called "my FUNDS".');
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("save-screen")).toBeFocused();
  await expect(bar.getByRole("link", { name: "My funds" })).toHaveAttribute("href", `${PATH}?query=ZZ&asset_class=ETF`);
  await save(page, "Cheap stocks");
  await expect(bar.getByRole("link")).toHaveText(["Cheap stocks", "My funds"]);
  await first.close();

  const second = await browser.newContext();
  const other = await second.newPage();
  await signIn(other);
  await other.goto(PATH);
  const again = other.getByTestId("saved-screens");
  await again.getByRole("link", { name: "Cheap stocks" }).click();
  await expect(other.getByTestId("active-filters")).toContainText("P/E");
  await other.goto(`${PATH}?query=ZZ&sort=pe_annual:asc`);
  await save(other, "My funds");
  await other.getByTestId("screen-replace").click();
  await expect(again.getByRole("link", { name: "My funds" })).toHaveAttribute("aria-current", "page");

  await other.emulateMedia({ reducedMotion: "reduce" });
  await other.goto(`${PATH}?query=ZZ`);
  await other.getByTestId("save-screen").click();
  for (const theme of ["dark", "light"]) {
    await other.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    for (const width of [1440, 390]) {
      await other.setViewportSize({ width, height: 900 });
      expect(await other.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
      await other.screenshot({ path: `test-results/planner-screens/screens-${theme}-${width}.png` });
    }
    const axe = await new AxeBuilder({ page: other }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(axe.violations).toEqual([]);
  }

  // A failed removal is said and the screen stays.
  await other.route("**/api/personal-saved-screens", (route) => route.fulfill({ status: 503, body: "{}" }));
  await other.getByRole("button", { name: "Remove saved screen My funds" }).click();
  await other.getByTestId("screen-remove").click();
  await expect(again.getByRole("alert")).toHaveText("Not removed. Try again.");
  await other.unroute("**/api/personal-saved-screens");
  await other.getByTestId("screen-remove").click();
  await expect(again.getByRole("link")).toHaveText(["Cheap stocks"]);
  await other.getByRole("button", { name: "Remove saved screen Cheap stocks" }).click();
  await other.getByTestId("screen-remove").click();
  await expect(again.getByRole("link")).toHaveCount(0);
  await second.close();
});
