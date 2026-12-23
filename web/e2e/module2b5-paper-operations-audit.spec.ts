import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

async function login(page: import("@playwright/test").Page) {
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test.describe("Module 2B-5 Paper OMS, Operations & Audit Workspaces", () => {
  test("/paper workspace renders discovery, lifecycle inspector, fills, and truthful reconciliation with no broker control", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await login(page);
    await page.goto("/paper");
    await expect(page).toHaveURL(/\/paper/);
    await expect(page.getByRole("heading", { name: "Paper trading", level: 1 })).toBeVisible();

    // Safety boundary, always visible.
    await expect(page.getByText("No broker is connected, and nothing here can place, change or cancel a real order.")).toBeVisible();

    await expect(page.getByLabel("Paper order filters")).toBeVisible();
    await expect(page.getByRole("region", { name: "Paper orders" })).toContainText("DEMO_EQ_A");

    // Fills, what is still open (exact arithmetic) and the history.
    const record = page.getByRole("article", { name: "Paper order details" });
    await expect(record.getByText("Paper only", { exact: true })).toBeVisible();
    await expect(record.locator("dt", { hasText: "Still open" }).locator("xpath=following-sibling::dd")).toHaveText("0");
    await expect(record.getByRole("region", { name: "Paper fills" }).locator("tbody tr")).toHaveCount(2);
    await expect(record.getByRole("list", { name: "Order history" }).getByRole("listitem")).toHaveCount(4);

    // The account check is about the paper account, never a broker.
    await expect(record.getByRole("heading", { name: "Does the paper account agree?" })).toBeVisible();
    await expect(record).toContainText("No broker is involved.");
    await expect(page.getByText("BROKER RECONCILED", { exact: false })).toHaveCount(0);

    // No live/broker controls anywhere on this page.
    await expect(page.getByRole("button", { name: /submit order|cancel.*broker|switch to live|execute live|buy live|sell live/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/summary names what is open, how old the data is and what a day recorded", async ({ browser }) => {
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    await login(page);
    await page.goto("/dashboard");
    await page.getByRole("region", { name: "Needs attention" }).getByRole("link", { name: "Daily summary", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Daily summary", level: 1 })).toBeVisible();
    await expect(page.getByRole("table", { name: "Age of the data" }).getByRole("row")).toHaveCount(5);
    // Around midnight UTC the demo records belong to the day before, so either answer is right here.
    await expect(page.locator("#recorded")).toContainText(/Nothing was recorded\.|\d/);
    // Every open problem names the record that proves it.
    for (const entry of await page.locator("[data-attention]").all()) await expect(entry.locator("code")).toHaveText(/\S/);

    await page.getByRole("link", { name: "Day before" }).click();
    await expect(page).toHaveURL(/\/summary\?day=\d{4}-\d{2}-\d{2}$/);
    await expect(page.locator("#attention")).toContainText("What was open on an earlier day is not reconstructed.");
    await page.goto("/summary?day=yesterday");
    await expect(page.getByText("That is not a day")).toBeVisible();
    await page.goto("/summary?day=9999-01-01");
    await expect(page.getByText("The summary could not be read")).toBeVisible();
    await expect(page.getByRole("button", { name: /acknowledge|resolve|dismiss/i })).toHaveCount(0);
    await context.close();
  });

  test("/operations workspace renders service overview, dependency health, SLO target vs measured, incidents, drills, and kill switch with no mutation control", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await login(page);
    await page.goto("/operations");
    await expect(page).toHaveURL(/\/operations/);
    await expect(page.getByRole("heading", { name: "Operations", level: 1 })).toBeVisible();

    for (const name of ["Emergency stop", "Services", "Targets", "Incidents", "Recovery drills"]) {
      await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    }

    // A target is not a measurement: two columns, and the text says which one counts.
    await expect(page.getByText("Only the measured value shows what it did reach.", { exact: false })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "Target", exact: true })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "Measured", exact: true })).toBeVisible();

    await expect(page.locator('[data-state="RESOLVED"]').first()).toHaveText("Solved");
    await expect(page.getByText("They are not proof of how a real outage would go.", { exact: false })).toBeVisible();

    // A part without a recorded check is named, not shown as working.
    await expect(page.getByText(/^No check is recorded for: .*reconciliation/)).toBeVisible();
    // The stop is read from its own log. Other tests may have left one active, so either answer is right; "not known" is not.
    await expect(page.locator("#stop")).toContainText(/No stop is active\.|What is stopped/);

    // No mutation controls (acknowledge/resolve/override) anywhere on this page.
    await expect(page.getByRole("button", { name: /acknowledge|resolve|override|bypass/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/audit workspace keeps the log apart from the alerts, says entries cannot change, filters, and no mutation control", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await login(page);
    await page.goto("/audit");
    await expect(page).toHaveURL(/\/audit/);
    await expect(page.getByRole("heading", { name: "Audit log", level: 1 })).toBeVisible();

    await expect(page.getByText("Entries are only ever added: nothing here can change or remove one.", { exact: false })).toBeVisible();
    await expect(page.getByLabel("Filter entries")).toBeVisible();

    // The log and the alerts are two things.
    await expect(page.getByRole("heading", { name: "Entries", exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Alerts", exact: true })).toBeVisible();

    // The technical panel names the store that keeps the log, which is not PostgreSQL.
    await page.getByText("Authority Provenance & Verification").click();
    await expect(page.getByText("SQLITE_APPEND_ONLY_STORE", { exact: false }).first()).toBeVisible();

    // No secret text or mutation controls anywhere on this page.
    await expect(page.getByText(/authorization|bearer |api_key|password|dsn/i)).toHaveCount(0);
    await expect(page.getByRole("button", { name: /delete|edit|mutate|acknowledge|resolve/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("human flow: login through Paper OMS, Operations, and Audit workspaces with no console errors", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await login(page);
    await page.goto("/paper");
    await expect(page.getByRole("heading", { name: "Paper trading", level: 1 })).toBeVisible();
    await page.goto("/operations");
    await expect(page.getByRole("heading", { name: "Operations", level: 1 })).toBeVisible();
    await page.goto("/audit");
    await expect(page.getByRole("heading", { name: "Audit log", level: 1 })).toBeVisible();

    expect(consoleErrors).toEqual([]);
    await context.close();
  });
});
