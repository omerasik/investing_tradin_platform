import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { startStubApi, type StubApi } from "./support/review-stub-api";

// The order of the companies against the stub of the protected API: real output over invented companies (generate_opportunity_fixture.py).
const SCREENSHOTS = "test-results/opportunity-screens";
let stub: StubApi;
test.beforeAll(async () => { stub = await startStubApi(); mkdirSync(SCREENSHOTS, { recursive: true }); });
test.afterAll(async () => { await stub.close(); });
test.beforeEach(() => stub.setMode("populated"));

test("the companies in order, with both sides, what would weaken them and how the order is made", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill("review-stub-view-token");
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/instruments/screener");
  await page.getByRole("link", { name: "Opportunities", exact: true }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Opportunities" })).toBeVisible();

  const best = page.getByTestId("opportunity-A");
  await expect(best).toContainText("Speaks for it");
  await expect(best).toContainText("Price / earnings rises above");
  await expect(best).toContainText("Valid until 31 Mar 2027");
  await expect(best.getByRole("link", { name: "Company figures" })).toHaveAttribute("href", "/instruments/US%3AXNAS%3AA/fundamentals");
  await expect(page.getByText("never tested against what the shares did later")).toBeVisible();
  const loss = page.getByTestId("opportunity-LOSS");
  await loss.locator("summary").click();
  await expect(loss).toContainText("made a loss, so there is no price for its profit");
  await expect(page.getByRole("region", { name: "Too little known" }).getByTestId("opportunity-FEW")).toBeVisible();
  await expect(page.getByRole("region", { name: "Expired" }).getByTestId("opportunity-OLD")).toBeVisible();
  await expect(page.getByText("On file without an annual report: NONE.")).toBeVisible();
  for (const [name, width] of [["desktop", 1440], ["phone", 390]] as const) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `${SCREENSHOTS}/${name}.png`, fullPage: true });
  }
  expect((await new AxeBuilder({ page }).analyze()).violations.map((violation) => violation.id)).toEqual([]);

  stub.setMode("unavailable");
  await page.reload();
  await expect(page.getByText("The companies could not be compared")).toBeVisible();
});
