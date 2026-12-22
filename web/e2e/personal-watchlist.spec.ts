import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The saved watch list against the real API and PostgreSQL (playwright.portfolio.config.ts).
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SCREENER = "/instruments/screener?query=ZZ";

async function openScreener(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto(SCREENER);
}

test("stars survive a new browser, and stars kept in this browser can be saved", async ({ browser }) => {
  const first = await browser.newContext();
  const page = await first.newPage();
  await openScreener(page);
  await expect(page.getByTestId("tab-watchlist")).toContainText("(0)");
  await page.getByTestId("watch-ZZSTK").click();
  await expect(page.getByTestId("tab-watchlist")).toContainText("(1)");
  await first.close();

  // A new browser has no cookie of the first one, but carries a star from before the list was saved.
  const second = await browser.newContext();
  await second.addCookies([{ name: "tip-watchlist", value: encodeURIComponent("E2E:ZZETF"), domain: "127.0.0.1", path: "/" }]);
  const other = await second.newPage();
  await openScreener(other);
  await expect(other.getByTestId("watch-ZZSTK")).toHaveAttribute("aria-pressed", "true");
  await expect(other.getByTestId("watch-ZZETF")).toHaveAttribute("aria-pressed", "false");
  await other.screenshot({ path: "test-results/watchlist.png" });
  // Home reads the same saved list.
  await other.goto("/dashboard");
  await expect(other.getByLabel("Watchlist", { exact: true }).getByText("ZZSTK")).toBeVisible();
  await other.goto("/watchlist");
  await expect(other.getByTestId("row-ZZSTK")).toBeVisible();
  await expect(other.getByTestId("move-stars")).toBeVisible();
  await other.goto(SCREENER);
  const axe = await new AxeBuilder({ page: other }).analyze();
  expect(axe.violations.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);
  await other.getByTestId("move-stars").click();
  await expect(other.getByTestId("tab-watchlist")).toContainText("(2)");
  await expect(other.getByTestId("move-stars")).toHaveCount(0);

  // A failed save is said, and the star stays as it was.
  await other.route("**/api/personal-watchlist", (route) => route.fulfill({ status: 503, body: "{}" }));
  await other.getByTestId("watch-ZZETF").click();
  await expect(other.getByRole("alert").filter({ hasText: "Not saved" })).toBeVisible();
  await expect(other.getByTestId("watch-ZZETF")).toHaveAttribute("aria-pressed", "true");
  await other.unroute("**/api/personal-watchlist");
  for (const symbol of ["ZZETF", "ZZSTK"]) {
    await other.getByTestId(`watch-${symbol}`).click();
    await expect(other.getByTestId(`watch-${symbol}`)).toHaveAttribute("aria-pressed", "false");
  }
  await second.close();
});
