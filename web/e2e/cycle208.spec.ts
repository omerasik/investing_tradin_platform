import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";

const apiUrl = process.env.CYCLE208_API_URL ?? "http://127.0.0.1:8766";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";
const configPath = process.env.TRADE_PLATFORM_DASHBOARD_CONFIG_PATH;

test.skip(!configPath, "Configured disposable PostgreSQL dashboard evidence is required");

test.beforeEach(async ({ page }) => {
  await page.goto("/system");
  await expect(page.getByRole("heading", { name: "System status", level: 1 })).toBeVisible();
});

test("authenticated system status and disabled execution boundary render", async ({ page, request }) => {
  await expect(page.getByText("Live trading: disabled", { exact: true })).toBeVisible();
  // The chosen database is a setting; the exact code stays readable beside the words.
  await expect(page.locator('[data-part="database-authority"]').locator('[data-state="POSTGRES_CONFIGURED"]')).toHaveText("PostgreSQL configured");
  const unauthenticated = await request.get(`${apiUrl}/operator-dashboard/command-center`);
  expect(unauthenticated.status()).toBe(401);
  const unauthenticatedPage = await fetch(dashboardUrl, { redirect: "manual" });
  expect([302, 307, 308]).toContain(unauthenticatedPage.status);
  expect(unauthenticatedPage.headers.get("location")).toContain("/login");
  const body = await page.locator("body").innerText();
  expect(body).not.toContain("fixture-token");
  expect(body).not.toContain("fixture-view-token");
  expect(body).not.toContain("postgresql://");
});

test("configured dashboard headers and WCAG A/AA scan pass", async ({ page }) => {
  const response = await page.goto("/system");
  expect(response?.headers()["x-content-type-options"]).toBe("nosniff");
  expect(response?.headers()["x-frame-options"]).toBe("DENY");
  const policy = response?.headers()["content-security-policy"] ?? "";
  expect(policy).toContain("frame-ancestors 'none'");
  expect(policy).not.toContain("'unsafe-inline'");
  expect(policy).toContain("'strict-dynamic'");
  const nonce = policy.match(/'nonce-([a-f0-9]{32})'/)?.[1];
  expect(nonce).toBeTruthy();
  const scriptNonces = await page.locator("script").evaluateAll((scripts) =>
    // Browsers deliberately hide nonce values from getAttribute("nonce"); the
    // reflected nonce property is the standards-defined inspection surface.
    scripts.map((script) => script.nonce),
  );
  expect(scriptNonces.length).toBeGreaterThan(0);
  expect(scriptNonces.every((value) => value === nonce)).toBe(true);
  const second = await page.request.get("/");
  const secondNonce = second.headers()["content-security-policy"]
    ?.match(/'nonce-([a-f0-9]{32})'/)?.[1];
  expect(secondNonce).toBeTruthy();
  expect(secondNonce).not.toBe(nonce);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
});

test("a feature shows its value, when it became known and where it came from", async ({ page }) => {
  await page.goto("/features");
  await page.getByRole("region", { name: "Features" }).getByRole("link", { name: /Cycle208 simple return/ }).first().click();
  const feature = page.getByRole("article", { name: "Selected feature" });
  await expect(feature.getByRole("heading", { name: "Cycle208 simple return" })).toBeVisible();
  await expect(feature).toContainText("version 1.0.0");
  const values = feature.getByRole("region", { name: "Stored values" });
  await expect(values.getByRole("columnheader", { name: "Known since" })).toBeVisible();
  await expect(values.getByRole("row", { name: /0\.02/ })).toHaveAttribute("title", /raw:revision/);
  // A value that is not available is words, never zero.
  await expect(values.getByRole("cell", { name: "0", exact: true })).toHaveCount(0);
});

test("a signal shows its reasons and end without execution controls", async ({ page }) => {
  await page.goto("/signals");
  const signal = page.getByRole("article", { name: "Signal details" });
  await expect(signal.getByRole("heading", { name: "Reason", exact: true })).toBeVisible();
  await expect(signal.getByRole("list", { name: "Signal history" })).toBeVisible();
  await expect(page.getByText("A signal is not an order: nothing on this page can place one.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: /execute|activate|buy|sell|submit/i })).toHaveCount(0);
});

test("risk decisions are a record without override or execution controls", async ({ page }) => {
  await page.goto("/risk");
  await expect(page.getByRole("heading", { name: "Risk decisions", level: 1 })).toBeVisible();
  await expect(page.getByText("No decision can be overridden here", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: /override|execute|release/i })).toHaveCount(0);
});

test("a scorecard keeps measured, assumed and missing metrics apart", async ({ page }) => {
  const config = JSON.parse(readFileSync(configPath!, "utf8")) as Record<string, string>;
  await page.goto(`/scorecards?selected=${config.scorecard_id}`);
  const card = page.getByRole("article", { name: "Scorecard details" });
  for (const group of ["PERFORMANCE", "ROBUSTNESS", "EXECUTION", "RISK", "DATA_QUALITY"]) {
    await expect(card.locator(`[data-metric-group="${group}"]`)).toBeVisible();
  }
  // Complexity is a warning sign with its own section, never part of the performance.
  await expect(card.getByRole("heading", { name: "Complexity", exact: true })).toBeVisible();
  await expect(card.getByText("Complexity: 10. Transparent count")).toBeVisible();
  for (const state of ["MEASURED", "ASSUMED", "UNAVAILABLE"]) {
    await expect(card.locator(`[data-evidence-state="${state}"]`).first()).toBeVisible();
  }
  await expect(card.getByText("Synthetic", { exact: true })).toBeVisible();
  await expect(card).not.toContainText("proven alpha");
});

test("regime probabilities and uncertainty render without risk-increase control", async ({ page }) => {
  await page.goto("/regimes");
  const distribution = page.getByRole("group", { name: /probability distribution/ }).first();
  await expect(distribution).toContainText("Bull trend");
  await expect(distribution).toContainText("80.0%");
  await expect(page.getByText("It can never raise a risk limit.")).toBeVisible();
  await expect(page.getByRole("button", { name: /increase.*risk/i })).toHaveCount(0);
});

test("portfolio allocations and reductions are review-only with no execution action", async ({ page }) => {
  await page.goto("/portfolio");
  await expect(page.locator('[data-reason="capacity_reduction"]')).toBeVisible();
  await expect(page.locator('[data-reason="regime_reduction"]')).toBeVisible();
  await expect(page.locator("dt", { hasText: "Real provider data" }).locator("xpath=following-sibling::dd")).toHaveText("No");
  // The run recorded a risk budget but no requested weight, so no requested weight is shown.
  await expect(page.getByRole("img", { name: /^Asked for/ })).toHaveCount(0);
  await expect(page.getByText("For review only: nothing here can apply, rebalance or trade.")).toBeVisible();
  await expect(page.getByRole("button", { name: /apply.*portfolio|execute|rebalance/i })).toHaveCount(0);
});

test("news waits for permission, never appears live, and a retraction reads as one", async ({ page }) => {
  await expect(page.locator('[data-part="news"]')).toContainText("Waits for permission");
  await page.locator('[data-part="news"]').getByRole("link", { name: "News" }).click();
  await expect(page).toHaveURL(/\/news/);
  // The CI database also holds the retraction written by the PostgreSQL unit tests; any retraction must read as one.
  await page.getByRole("region", { name: "Events" }).getByRole("link", { name: /retracts guidance.*Retraction/ }).first().click();
  const event = page.getByRole("article", { name: "Event details" });
  await expect(event.getByText("This withdraws an earlier report")).toBeVisible();
  await expect(event.locator('[data-relation="RETRACTS"]')).toBeVisible();
  await expect(page.getByText("This is not a live feed", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: /execute|trade|buy|sell|order/i })).toHaveCount(0);
});

test("operations keeps the target apart from what was measured and names the parts without a check", async ({ page }) => {
  await page.locator('[data-part="operations"]').getByRole("link", { name: "Operations" }).click();
  await expect(page).toHaveURL(/\/operations/);
  const targets = page.getByRole("region", { name: "Targets" }).last();
  await expect(targets.getByRole("columnheader", { name: "Target" })).toBeVisible();
  await expect(targets.getByRole("columnheader", { name: "Measured", exact: true })).toBeVisible();
  await expect(targets).toContainText("99.00%");
  await expect(targets).toContainText("98.00%");
  await expect(targets.locator('[title^="0.98"]')).toBeVisible();
  await expect(page.getByText(/^No check is recorded for: /)).toBeVisible();
  await expect(page.getByRole("region", { name: "Recovery drills" }).last()).toContainText("Passed");
});

test("authority payload and DOM do not disclose credentials", async ({ page, request }) => {
  const config = configPath ? JSON.parse(readFileSync(configPath, "utf8")) as Record<string, string> : undefined;
  test.skip(!config, "Configured PostgreSQL browser fixture is required");
  if (!config) return;
  const response = await request.get(`${apiUrl}/operator-dashboard/sre-overview?service_version_id=${config.sre_service_version_id}`, {
    headers: { Authorization: "Bearer fixture-token" },
  });
  expect(response.status()).toBe(200);
  const payload = (await response.text()).toLowerCase();
  expect(payload).not.toContain("fixture-token");
  expect(payload).not.toContain("postgresql://");
  expect(payload).not.toContain("password");
  expect((await page.locator("html").innerHTML()).toLowerCase()).not.toContain("fixture-token");
});

test("backend outage renders a safe ERROR state", async ({ page }) => {
  test.skip(!configPath, "Mutable disposable dashboard config is required");
  const original = readFileSync(configPath!, "utf8");
  const config = JSON.parse(original) as Record<string, string>;
  try {
    writeFileSync(configPath!, JSON.stringify({ ...config, api_base_url: "http://127.0.0.1:1" }));
    await page.goto("/system");
    await expect(page.getByRole("heading", { name: "System status", level: 1 })).toBeVisible();
    await expect(page.getByText("The state of the platform could not be read")).toBeVisible();
    // Neither a part nor a count is filled in.
    await expect(page.locator("[data-part]")).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Recorded so far" })).not.toContainText(/\d/);
    await expect(page.getByText("Live trading: disabled", { exact: true })).toBeVisible();
  } finally {
    writeFileSync(configPath!, original);
  }
});

test("an unknown record is reported and no other record is shown in its place", async ({ page }) => {
  const response = await page.goto("/scorecards?selected=00000000-0000-0000-0000-000000000000");
  expect(response?.status()).toBe(200);
  await expect(page.getByText("This scorecard could not be read")).toBeVisible();
  await expect(page.getByText("Nothing is recorded under this reference.", { exact: false })).toBeVisible();
  await expect(page.getByRole("article", { name: "Scorecard details" })).toHaveCount(0);
});
