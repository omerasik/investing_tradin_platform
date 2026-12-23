import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

// One sidebar entry per area, in order.
const AREAS: ReadonlyArray<readonly [string, string]> = [
  ["Home", "/dashboard"],
  ["Screener", "/instruments/screener"], ["Instruments", "/instruments"], ["Valuation", "/valuation"], ["Charts", "/chart"], ["News & events", "/news"], ["Theses", "/investments"],
  ["Portfolios", "/portfolios"], ["Watchlist", "/watchlist"], ["Trade planner", "/trade-planner"], ["Trade journal", "/trade-journal"],
  ["Strategy lab", "/strategy-lab"], ["Backtests", "/backtests"], ["Paper trading", "/paper"], ["Risk", "/risk"],
  ["Data", "/markets"], ["Status", "/system"],
  ["Learn", "/learn"], ["Settings", "/settings"],
];

async function axeClean(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
}

test.describe("Application shell and navigation", () => {
  test("areas, tabs, home, palette, theme, rail, mobile drawer, safety status and sign out", async ({ browser }) => {
    const consoleErrors: string[] = [];
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    page.on("console", (msg) => { if (msg.type() === "error") consoleErrors.push(msg.text()); });

    // 1. Unauthenticated visit redirects to /login; sign in.
    await page.goto("/");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { name: "Assay", level: 1 })).toBeVisible();
    await expect(page.getByText("Live trading: disabled")).toBeVisible();
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();

    // 2. Sidebar: brand and one entry per area, Home current.
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await expect(sidebar).toBeVisible();
    await expect(sidebar.getByText("Assay")).toBeVisible();
    const main = sidebar.getByRole("navigation", { name: "Main" });
    await expect(main.getByRole("link")).toHaveCount(AREAS.length);
    for (const [label, href] of AREAS) {
      await expect(main.getByRole("link", { name: label, exact: true })).toHaveAttribute("href", href);
    }
    await expect(main.getByRole("link", { name: "Home", exact: true })).toHaveAttribute("aria-current", "page");

    // 3. Top bar: live trading disabled, environment from server config, sign out.
    const topbar = page.getByRole("banner", { name: "Application top bar" });
    await expect(topbar.getByText("Live trading: disabled", { exact: true })).toBeVisible();
    await expect(topbar.locator("[data-environment]")).toHaveAttribute("data-environment", /^(HOSTED|STAGING|PAPER|CI|LOCAL|UNKNOWN)$/);
    await expect(topbar.getByRole("button", { name: "Sign Out" })).toBeVisible();

    // 4. Home: markets and the reader's own things. The introduction hides for good and Settings restores it.
    for (const name of ["Markets", "Recent research", "Your portfolios", "Watchlist", "Needs attention"]) {
      await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
    }
    const intro = page.getByRole("region", { name: "What would you like to do?" });
    await expect(intro.getByRole("link", { name: /Find companies worth a look/ })).toHaveAttribute("href", "/instruments/screener");
    await intro.getByRole("button", { name: "Hide this introduction" }).click();
    await expect(intro).toBeHidden();
    await page.reload();
    await expect(page.getByRole("region", { name: "Markets", exact: true })).toBeVisible();
    await expect(intro).toBeHidden();
    await main.getByRole("link", { name: "Settings", exact: true }).click();
    await page.getByRole("button", { name: "Show it again" }).click();
    await main.getByRole("link", { name: "Home", exact: true }).click();
    await expect(intro).toBeVisible();

    // 5. Area → tabs: Data reaches Features; Status reaches Operations.
    await main.getByRole("link", { name: "Data", exact: true }).click();
    await expect(page).toHaveURL(/\/markets/);
    const dataTabs = page.getByRole("navigation", { name: "Data pages" });
    await dataTabs.getByRole("link", { name: "Features", exact: true }).click();
    await expect(page).toHaveURL(/\/features/);
    await expect(page.getByRole("heading", { name: /Feature/, level: 1 })).toBeVisible();
    await expect(dataTabs.getByRole("link", { name: "Features", exact: true })).toHaveAttribute("aria-current", "page");
    await expect(main.getByRole("link", { name: "Data", exact: true })).toHaveAttribute("aria-current", "true");
    await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText("Features");

    await main.getByRole("link", { name: "Risk", exact: true }).click();
    await expect(page).toHaveURL(/\/risk/);
    await expect(page.getByRole("heading", { name: "Risk decisions", level: 1 })).toBeVisible();
    await expect(page.getByText("No decision can be overridden here.")).toBeVisible();

    await main.getByRole("link", { name: "Status", exact: true }).click();
    await expect(page).toHaveURL(/\/system/);
    await expect(page.getByRole("heading", { name: "System status", level: 1 })).toBeVisible();
    await page.getByRole("navigation", { name: "Status pages" }).getByRole("link", { name: "Operations", exact: true }).click();
    await expect(page).toHaveURL(/\/operations/);
    await expect(page.getByRole("heading", { name: "Operations", level: 1 })).toBeVisible();
    await expect(page.getByText("Only the measured value shows what it did reach.", { exact: false })).toBeVisible();

    // 6. Command palette: Ctrl+K or "/", filter, instruments by name, Enter navigates; Escape closes.
    await page.keyboard.press("Control+k");
    const palette = page.getByRole("dialog", { name: "Command palette" });
    await expect(palette).toBeVisible();
    await palette.getByRole("combobox", { name: "Search pages, instruments and market series" }).fill("strategy lab");
    await expect(palette.getByRole("option").first()).toContainText("Studies");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/strategy-lab/);
    await expect(palette).toBeHidden();
    await page.keyboard.press("/");
    await expect(palette).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(palette).toBeHidden();

    // 7. Back to Home. With no choice made the page follows the device, in either scheme, accessibly.
    await main.getByRole("link", { name: "Home", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
    await expect(page.locator("html")).not.toHaveAttribute("data-theme");
    const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    await page.emulateMedia({ colorScheme: "dark" });
    const dark = await background();
    await axeClean(page);
    await page.emulateMedia({ colorScheme: "light" });
    const light = await background();
    expect(light).not.toBe(dark);

    // 8. A chosen theme applies at once, outranks the device, survives a reload and is accessible.
    await page.emulateMedia({ colorScheme: "dark" });
    await topbar.getByRole("button", { name: /Switch to light/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    expect(await background()).toBe(light);
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    expect(await background()).toBe(light);
    await axeClean(page);
    await topbar.getByRole("button", { name: /Switch to dark/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    for (const path of ["/system", "/learn", "/settings"]) {
      await page.goto(path);
      await axeClean(page);
    }

    // 9. Collapsible rail: labels stay available to assistive technology.
    await sidebar.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(sidebar).toHaveAttribute("data-rail", "true");
    await expect(main.getByRole("link", { name: "Charts", exact: true })).toBeVisible();
    await sidebar.getByRole("button", { name: "Expand sidebar" }).click();
    await expect(sidebar).toHaveAttribute("data-rail", "false");

    // 10. Mobile: the sidebar folds into a drawer that closes after navigating.
    await page.setViewportSize({ width: 375, height: 812 });
    await expect(sidebar).toBeHidden();
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole("navigation", { name: "Main" }).getByRole("link")).toHaveCount(AREAS.length);
    await drawer.getByRole("link", { name: "Charts", exact: true }).click();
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

  test("System status leads to the page of every part", async ({ browser }) => {
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page.goto("/system");
    await expect(page.locator('[data-part="live-trading"]')).toContainText("Off");
    // A part without a source says so. It is never shown as working.
    await expect(page.locator('[data-part="ci-build"]')).toContainText("Not connected");
    await expect(page.locator('[data-part="kill-switch"]')).toContainText(/O(n|ff)/);
    const targets = await page.locator("[data-part] a").evaluateAll((links) => [...new Set(links.map((link) => link.getAttribute("href")!))]);
    expect(targets.length).toBeGreaterThanOrEqual(9);
    for (const target of targets) {
      const response = await page.goto(target);
      expect(response?.status(), target).toBe(200);
      await expect(page.getByRole("heading", { level: 1 }), target).toBeVisible();
    }
    await page.goto("/system");
    await page.locator('[data-part="critical-alerts"]').getByRole("link", { name: "Alerts" }).click();
    await expect(page).toHaveURL(/\/audit#alerts$/);
    await expect(page.locator("#alerts")).toBeInViewport();
    await context.close();
  });
});
