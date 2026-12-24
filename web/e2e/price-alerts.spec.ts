import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Price alerts against the real API, PostgreSQL and an invented store of closes (playwright.portfolio.config.ts). The fund ZZFLAT never moves
// and is not registered; ZZHIST rises, so an alert set now waits. Reaching one is tested on the server, where time can be moved.
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const COMPANY = `/instruments/${encodeURIComponent("E2E:ZZHIST")}/fundamentals`;

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test("an alert is set on the company page, kept, shown on the watch list and removed", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("region", { name: "Shares and funds", exact: true })).toContainText("ZZHIST");
  await page.goto(COMPANY);
  const form = page.getByTestId("price-alert-form"), level = page.getByTestId("price-alert-level"), alerts = page.getByTestId("price-alert");
  await expect(page.getByTestId("share-price-panel")).toBeVisible();
  await expect(alerts).toHaveCount(0);

  for (const wrong of ["", "abc", "0", "1,500"]) {
    await level.fill(wrong);
    await form.getByRole("button").click();
    await expect(page.getByTestId("price-alert-problem")).toContainText("Enter a price above zero");
  }
  const title = await page.getByTestId("share-price-now").locator("[title^=Exact]").first().getAttribute("title");
  const close = /Exact: ([\d.]+)/.exec(title ?? "")?.[1] ?? "";
  await level.fill(close);
  await form.getByRole("button").click();
  await expect(page.getByTestId("price-alert-problem")).toContainText("the last close already");

  await level.fill("9000,5");
  await form.getByRole("button").click();
  await expect(alerts).toHaveCount(1);
  await expect(level).toHaveValue("");
  await level.fill("0.5");
  await form.getByRole("button").click();
  await expect(alerts).toHaveCount(2);
  await expect(alerts.nth(0)).toContainText("0.50 USD or lower");
  await expect(alerts.nth(1)).toContainText("9,000.50 USD or higher");
  await expect(alerts.nth(1)).toHaveAttribute("data-state", "WAITING");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/watchlist");
  await expect(alerts).toHaveCount(2);
  await expect(alerts.first().getByRole("link", { name: "ZZHIST" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze()).violations).toEqual([]);
  await page.getByTestId("price-alerts").screenshot({ path: "test-results/price-alerts-mobile.png" });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(COMPANY);
  expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze()).violations).toEqual([]);
  await page.getByTestId("price-alerts").screenshot({ path: "test-results/price-alerts.png" });

  // A failed removal is said and the alert stays.
  await page.route("**/api/personal-price-alerts", (route) => route.fulfill({ status: 503, body: "{}" }));
  await alerts.first().getByRole("button").click();
  await expect(alerts.first().getByRole("alert")).toContainText("Not saved");
  await page.unroute("**/api/personal-price-alerts");
  await alerts.first().getByRole("button").click();
  await expect(alerts).toHaveCount(1);
  await alerts.first().getByRole("button").click();
  await expect(alerts).toHaveCount(0);
});
