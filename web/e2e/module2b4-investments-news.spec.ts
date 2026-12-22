import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

test.describe("Module 2B-4 Investment Research & News Intelligence Workspaces", () => {
  test("/investments workspace shows the case, what would prove it wrong and its reviews; portfolio reviews are separate; no trading control", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/investments");
    await expect(page.getByRole("heading", { name: "Theses", level: 1 })).toBeVisible();
    // The boundary is stated in the page's own introduction.
    await expect(page.getByText("For review only. Nothing here is a recommendation to buy or sell.")).toBeVisible();
    await expect(page.getByRole("form", { name: "Thesis filters" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Theses" }).getByRole("link", { name: /DEMO_EQ_A/ })).toBeVisible();

    const thesis = page.getByRole("article", { name: "Thesis details" });
    await expect(thesis.getByRole("heading", { name: "DEMO_EQ_A", level: 2 })).toBeVisible();
    await expect(thesis.locator('[data-evidence-class="SYNTHETIC"]').first()).toHaveAttribute("title", /SYNTHETIC_ENGINEERING_EVIDENCE_ONLY/);
    for (const name of ["Bear case", "Base case", "Bull case", "What would prove it wrong", "What could move it", "Risks", "Estimated value", "Company figures", "Reviews"]) {
      await expect(thesis.getByRole("heading", { name, exact: true })).toBeVisible();
    }
    await expect(thesis.getByText("finite-dcf-v1")).toBeVisible();
    await expect(thesis.getByText("two consecutive quarters of fictional revenue decline")).toBeVisible();
    // A recorded review date that lies in the past is stated, never hidden.
    await expect(thesis.locator('[data-review-passed="true"]')).toContainText("Date has passed");

    const noTrading = page.getByRole("button", { name: /buy|sell|execute|order|auto-trade|auto-promote|auto-invest|rebalance/i });
    await expect(noTrading).toHaveCount(0);
    await expect(page.getByRole("button", { name: /apply/i })).toHaveCount(1);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();
    const thesisA11y = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(thesisA11y.violations).toEqual([]);

    // Portfolio reviews are their own page.
    await page.getByRole("link", { name: "Portfolio reviews" }).click();
    await expect(page).toHaveURL(/\/investments\/portfolios$/);
    await expect(page.getByRole("heading", { name: "Portfolio reviews", level: 1 })).toBeVisible();
    const review = page.getByRole("article", { name: "Portfolio review details" });
    await expect(review.getByText("Outside its written limits")).toBeVisible();
    await expect(review.getByText("Investment single weight exceeded")).toBeVisible();
    await expect(review.getByRole("region", { name: "Holdings" })).toContainText("DEMO:XNAS:DEMO_EQ_A");
    await expect(review.getByRole("heading", { name: "Suggested changes" })).toBeVisible();
    await expect(review.getByText("No action is attached.", { exact: false })).toBeVisible();
    await expect(noTrading).toHaveCount(0);

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/news workspace marks withdrawn reports, states when each was known and offers no order control", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/news");
    await expect(page.getByRole("heading", { name: "News & events", level: 1 })).toBeVisible();
    await expect(page.getByText("This is not a live feed, and an event never creates an order.", { exact: false })).toBeVisible();
    await expect(page.locator('[data-state="EXTERNAL_BLOCKED"]').getByText("No news provider is connected")).toBeVisible();
    await expect(page.getByRole("form", { name: "News filters" })).toBeVisible();

    const events = page.getByRole("region", { name: "Events" });
    // The withdrawn first report is marked in the list, although its own revision kind is INITIAL.
    await expect(events.getByRole("link", { name: /publishes fictional guidance/ })).toContainText("Withdrawn");
    await expect(events.getByRole("link", { name: /retracts fictional guidance/ })).toContainText("Retraction");

    const event = page.getByRole("article", { name: "Event details" });
    await events.getByRole("link", { name: /retracts fictional guidance/ }).click();
    await expect(event.getByRole("heading", { level: 2 })).toContainText("retracts fictional guidance");
    await expect(event.getByText("This withdraws an earlier report")).toBeVisible();
    await expect(event.locator('[data-relation="RETRACTS"]')).toContainText("This report retracts:");
    await expect(event.getByRole("heading", { name: "When it was known" })).toBeVisible();
    await expect(event.getByText("Received here", { exact: true })).toBeVisible();

    await event.locator('[data-relation="RETRACTS"]').getByRole("link").click();
    await expect(event.getByText("This report was withdrawn")).toBeVisible();
    await expect(event.getByText("Do not treat the original claim as current.")).toBeVisible();

    await event.getByText("Source, rights and recorded scores").click();
    await expect(event.getByText("Provider connected")).toBeVisible();
    await expect(event.getByText("no recorded basis", { exact: false })).toBeVisible();

    await expect(page.getByRole("button", { name: /buy|sell|execute|order|auto-trade|trade/i })).toHaveCount(0);
    await expect(page.getByText("Live trading: disabled").first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("News event ambiguous entity link and cross-link to Investments render distinctly", async ({ browser }) => {
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();

    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/news?correction_state=INITIAL");
    const linked = page.getByRole("region", { name: "Linked instruments" });
    await expect(linked.getByText("Ambiguous, not exact").first()).toBeVisible();
    await linked.getByRole("link", { name: "Theses" }).first().click();
    await expect(page).toHaveURL(/\/investments\?instrument=/);
    await expect(page.getByRole("heading", { name: "Theses", level: 1 })).toBeVisible();
  });
});
