import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

// UX-1 information architecture: eight workspaces, each route listed exactly once.
const WORKSPACES = [
  ["Overview", "/dashboard"],
  ["Markets", "/chart"],
  ["Research", "/terminal"],
  ["Opportunities", "/opportunities"],
  ["Investing", "/investments"],
  ["Portfolio & Risk", "/portfolio"],
  ["Paper Trading", "/paper"],
  ["Data & System", "/evidence"],
] as const;

async function axeClean(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
}

test.describe("UX-1 application shell and navigation", () => {
  test("workspaces, tabs, palette, theme, rail, mobile drawer, safety status and sign out", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => { if (msg.type() === "error") consoleErrors.push(msg.text()); });

    // 1. Unauthenticated visit redirects to /login; sign in.
    await page.goto("/");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { name: "Trade Investing Panel", level: 1 })).toBeVisible();
    await expect(page.getByText("LIVE TRADING: DISABLED")).toBeVisible();
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByRole("heading", { name: "Command Center", level: 1 })).toBeVisible();

    // 2. Sidebar: brand, research-only status and exactly the eight workspaces, Overview current.
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await expect(sidebar).toBeVisible();
    await expect(sidebar.getByText("Trade Investing Panel")).toBeVisible();
    await expect(sidebar.getByText("Research & paper only")).toBeVisible();
    const workspaces = sidebar.getByRole("navigation", { name: "Workspaces" });
    await expect(workspaces.getByRole("link")).toHaveCount(WORKSPACES.length);
    for (const [label, href] of WORKSPACES) {
      await expect(workspaces.getByRole("link", { name: label, exact: true })).toHaveAttribute("href", href);
    }
    await expect(workspaces.getByRole("link", { name: "Overview", exact: true })).toHaveAttribute("aria-current", "page");

    // 3. Top bar: live trading disabled, environment from server config, sign out.
    const topbar = page.getByRole("banner", { name: "Application top bar" });
    await expect(topbar.getByText("LIVE TRADING: DISABLED", { exact: true })).toBeVisible();
    await expect(topbar.locator("[data-environment]")).toBeVisible();
    await expect(topbar.locator("[data-environment]")).toHaveAttribute("data-environment", /^(HOSTED|STAGING|PAPER|CI|LOCAL|UNKNOWN)$/);
    await expect(topbar.getByRole("button", { name: "Sign Out" })).toBeVisible();

    // 4. Command Center: capability summary plus the domain evidence panels.
    await expect(page.getByRole("region", { name: "Authoritative command summary" })).toBeVisible();
    // UX-2: markets come first; the domain evidence panels are collapsed until asked for, then all visible.
    await expect(page.getByRole("region", { name: "Market overview panel" })).toBeVisible();
    await expect(page.locator("#domain-evidence")).not.toHaveAttribute("open", "");
    for (const id of ["#command", "#features", "#risk", "#operations"]) await expect(page.locator(id)).toBeHidden();
    await page.getByText(/Show all \d+ domain evidence sections/).click();
    for (const id of ["#command", "#features", "#risk", "#operations"]) await expect(page.locator(id)).toBeVisible();

    // 5. Workspace → tabs: Data & System opens Evidence; its tabs reach Features and Operations.
    await workspaces.getByRole("link", { name: "Data & System", exact: true }).click();
    await expect(page).toHaveURL(/\/evidence/);
    const dataTabs = page.getByRole("navigation", { name: "Data & System pages" });
    await dataTabs.getByRole("link", { name: "Features", exact: true }).click();
    await expect(page).toHaveURL(/\/features/);
    await expect(page.getByRole("heading", { name: /Feature/, level: 1 })).toBeVisible();
    await expect(dataTabs.getByRole("link", { name: "Features", exact: true })).toHaveAttribute("aria-current", "page");
    await expect(workspaces.getByRole("link", { name: "Data & System", exact: true })).toHaveAttribute("aria-current", "true");
    await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText("Features");

    await workspaces.getByRole("link", { name: "Portfolio & Risk", exact: true }).click();
    await page.getByRole("navigation", { name: "Portfolio & Risk pages" }).getByRole("link", { name: "Risk", exact: true }).click();
    await expect(page).toHaveURL(/\/risk/);
    await expect(page.getByRole("heading", { name: "Risk Workspace", level: 1 })).toBeVisible();
    await expect(page.getByText("NO RISK OVERRIDE")).toBeVisible();

    await workspaces.getByRole("link", { name: "Data & System", exact: true }).click();
    await page.getByRole("navigation", { name: "Data & System pages" }).getByRole("link", { name: "Operations", exact: true }).click();
    await expect(page).toHaveURL(/\/operations/);
    await expect(page.getByRole("heading", { name: "Operations & SRE", level: 1 })).toBeVisible();
    await expect(page.getByText("TARGET and MEASURED are distinct")).toBeVisible();

    // 6. Command palette: Ctrl+K, filter, Enter navigates; Escape closes.
    await page.keyboard.press("Control+k");
    const palette = page.getByRole("dialog", { name: "Command palette" });
    await expect(palette).toBeVisible();
    await palette.getByRole("combobox", { name: "Search pages and market series" }).fill("strategy lab");
    await expect(palette.getByRole("option").first()).toContainText("Strategy Lab");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/strategy-lab/);
    await expect(palette).toBeHidden();
    await page.keyboard.press("Control+k");
    await expect(palette).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(palette).toBeHidden();

    // 7. Back to the Command Center; accessibility in the dark (default) theme.
    await workspaces.getByRole("link", { name: "Overview", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Command Center", level: 1 })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await axeClean(page);

    // 8. Light theme: applied at once, remembered server-side across a reload, accessible.
    await topbar.getByRole("button", { name: "Switch to light theme" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await axeClean(page);
    await topbar.getByRole("button", { name: "Switch to dark theme" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    // 9. Collapsible rail: labels stay available to assistive technology.
    await sidebar.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(sidebar).toHaveAttribute("data-rail", "true");
    await expect(workspaces.getByRole("link", { name: "Markets", exact: true })).toBeVisible();
    await sidebar.getByRole("button", { name: "Expand sidebar" }).click();
    await expect(sidebar).toHaveAttribute("data-rail", "false");

    // 10. Mobile: the sidebar folds into a drawer that closes after navigating.
    await page.setViewportSize({ width: 375, height: 812 });
    await expect(sidebar).toBeHidden();
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole("navigation", { name: "Workspaces" }).getByRole("link")).toHaveCount(WORKSPACES.length);
    await drawer.getByRole("link", { name: "Markets", exact: true }).click();
    await expect(page).toHaveURL(/\/chart/);
    await expect(drawer).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);
    await page.setViewportSize({ width: 1280, height: 720 });

    // 11. No runtime errors, then sign out.
    expect(consoleErrors).toEqual([]);
    await topbar.getByRole("button", { name: "Sign Out" }).click();
    await expect(page).toHaveURL(/\/login/);
    await context.close();
  });

  test("UX-2 domain evidence stays collapsed by default and a direct anchor opens the matching panel", async ({ browser }) => {
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    // Collapsed by default: the disclosure is closed and no evidence panel is visible.
    const disclosure = page.locator("#domain-evidence");
    await expect(disclosure).not.toHaveAttribute("open", "");
    await expect(page.locator("#risk")).toBeHidden();

    // A direct anchor to a panel inside the disclosure opens it and shows that panel.
    await page.goto("about:blank");
    await page.goto("/dashboard#risk");
    await expect(disclosure).toHaveAttribute("open", "");
    await expect(page.locator("#risk")).toBeVisible();
    await expect(page.locator("#risk")).toBeInViewport();

    // A fragment change in the same document opens it for another panel.
    await page.goto("/dashboard");
    await expect(disclosure).not.toHaveAttribute("open", "");
    await page.evaluate(() => { window.location.hash = "features"; });
    await expect(disclosure).toHaveAttribute("open", "");
    await expect(page.locator("#features")).toBeVisible();

    // A section link in the disclosure heading opens it and lands on its panel.
    await page.goto("/dashboard");
    await page.getByRole("navigation", { name: "Domain evidence sections" }).getByRole("link", { name: /operations/i }).click();
    await expect(disclosure).toHaveAttribute("open", "");
    await expect(page.locator("#operations")).toBeVisible();

    // A fragment that names something outside the disclosure leaves it closed.
    await page.goto("about:blank"); // a hash-only goto would keep the previous, already opened document
    await page.goto("/dashboard#domain-evidence-heading");
    await expect(disclosure).not.toHaveAttribute("open", "");
    await context.close();
  });
});
