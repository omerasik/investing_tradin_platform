import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";

import { startStubApi, type StubApi } from "./support/review-stub-api";

// The pages in Turkish and back in English, without an error in the browser, against the stub of the protected API.
const SCREENSHOTS = "test-results/language-screens";
let stub: StubApi;
test.beforeAll(async () => { stub = await startStubApi(); mkdirSync(SCREENSHOTS, { recursive: true }); });
test.afterAll(async () => { await stub.close(); });
test.beforeEach(() => stub.setMode("populated"));

test("the language button turns the pages into Turkish and back, and the choice is kept", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill("review-stub-view-token");
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.locator("html")).toHaveAttribute("lang", "en");

  await page.getByTestId("language-button").first().click();
  await expect(page.locator("html")).toHaveAttribute("lang", "tr");
  await expect(page.getByRole("link", { name: "Ana sayfa" }).first()).toBeVisible();
  await expect(page.getByText("Canlı işlem: kapalı").first()).toBeVisible();

  for (const [path, heading] of [["/instruments/screener", "Tarama"], ["/instruments/opportunities", "Fırsatlar"], ["/settings", "Ayarlar"]] as const) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await page.screenshot({ path: `${SCREENSHOTS}${path.replace(/\//g, "-")}.png`, fullPage: true });
    expect((await new AxeBuilder({ page }).analyze()).violations.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.html).join(" | ")}`)).toEqual([]);
  }

  await page.getByRole("radio", { name: "English" }).check();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
  expect(errors).toEqual([]);
});
