import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test.skip(Boolean(process.env.TRADE_PLATFORM_DASHBOARD_CONFIG_PATH), "Configured suite owns this deployment.");

test("unconfigured dashboard fails closed without losing safety boundaries", async ({ page, request }) => {
  const response = await page.goto("/system");
  expect(response?.headers()["x-frame-options"]).toBe("DENY");
  const policy = response?.headers()["content-security-policy"] ?? "";
  expect(policy).toContain("frame-ancestors 'none'");
  expect(policy).not.toContain("'unsafe-inline'");
  expect(policy).toMatch(/script-src 'self' 'nonce-[a-f0-9]{32}' 'strict-dynamic'/);
  await expect(page.getByRole("heading", { name: "System status", level: 1 })).toBeVisible();
  await expect(page.getByText("Live trading: disabled", { exact: true })).toBeVisible();
  // UX-2: domain evidence is collapsed by default; open it so these checks see every panel.
  await page.getByText(/Show all \d+ domain evidence sections/).click();
  await expect(page.locator("#domain-evidence")).toHaveAttribute("open", "");
  await expect(page.locator("#features")).toContainText("EXTERNAL_BLOCKED");
  await expect(page.locator("#news")).toContainText("EXTERNAL_BLOCKED");
  await expect(page.locator("#portfolio").getByRole("button")).toHaveCount(0);
  const proxy = await request.get(`/api/authorities?target=${encodeURIComponent("/operator-dashboard/sre-overview")}`);
  expect([502, 503]).toContain(proxy.status());
});

test("unconfigured dashboard has no automated WCAG A or AA violations", async ({ page }) => {
  await page.goto("/system");
  // UX-2: domain evidence is collapsed by default; open it so these checks see every panel.
  await page.getByText(/Show all \d+ domain evidence sections/).click();
  await expect(page.locator("#domain-evidence")).toHaveAttribute("open", "");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
});

test("unconfigured Home invents nothing and stays accessible", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
  await expect(page.getByRole("region", { name: "Markets", exact: true })).toContainText("could not be read");
  await expect(page.getByRole("region", { name: "Needs attention" })).toContainText("Could not check alerts or platform status.");
  await expect(page.getByRole("region", { name: "Needs attention" })).not.toContainText("Nothing needs you");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
});

test("unconfigured terminal distinguishes unavailable reads from empty evidence", async ({ page }) => {
  await page.goto("/terminal");
  await expect(page.getByRole("heading", { name: "Candidate review", level: 1 })).toBeVisible();
  await expect(page.getByRole("region", { name: "Activation readiness" })).toContainText("The steps could not be checked");
  await page.goto("/terminal?view=paper");
  const overview = page.getByRole("region", { name: "Paper overview" });
  await expect(overview).toContainText("Latest signalCould not be read");
  await expect(overview).toContainText("Paper tradesCould not be read");
  await expect(overview).not.toContainText("None recorded");
  await page.goto("/terminal?view=candidates");
  await expect(page.locator("main")).toContainText("The candidates could not be read");
  await expect(page.locator("main")).not.toContainText("There is no candidate yet");
  await page.goto("/terminal?view=compare");
  const comparison = page.getByRole("form", { name: "Candidate comparison selection" });
  await expect(comparison).toContainText("The studies could not be read");
  await expect(comparison).not.toContainText("No study is recorded yet");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
});
